"""Prepare anonymous neural inputs and bring suggestions back into the scan frames."""

import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from . import flow
from .geometry import Mesh, checked_pose, move, rigid
from .intake import UNITS, digest, paths_in, prepare
from .record import dump, read_decisions
from .repeats import detect
from .workbench import _destination, _staging


def windows(active, pieces, size, seed, affinity=None):
    """Cover the whole tray. Change overlapping contexts, never partition vessels."""
    if len(active) <= size:
        return [list(active)]
    rng = np.random.default_rng(seed)
    widths = np.array([p.thickness or np.nan for p in pieces])
    unseen = set(active)
    batches = []
    while unseen:
        anchor = int(rng.choice(sorted(unseen)))
        diff = np.nan_to_num(np.abs(widths-widths[anchor]), nan=1.)
        cost = np.minimum(diff, 4.) + rng.random(len(pieces))*1.5
        if affinity is not None:
            cost += 4.*(1.-affinity[anchor])
        order = sorted(active, key=lambda i: (cost[i], i))
        primary = [anchor] + [i for i in order if i in unseen and i != anchor]
        # Leave context slots for a neighbouring window, including the last
        # few sherds even when the tray size is not a multiple of the limit.
        core = primary[:max(2, size*3//4)]
        unseen.difference_update(core)
        group = core + [i for i in order if i not in core][:size-len(core)]
        batches.append(sorted(group))
    return batches


def neighbourhoods(active, pieces, size, seed, proposals, apart, affinity=None):
    """Give each sherd a local window. No fitted pose is passed to the model.

    Start with the most plausible break, then include likely neighbours of
    either piece. Broad, repeated matches dominate. Thickness and optional
    MOCA co-membership break ties. Deduplicate identical contexts.
    """
    rng = np.random.default_rng(seed)
    weights = np.zeros((len(pieces), len(pieces)))
    for p in proposals:
        h = np.log1p(max(0., p.quality))*min(1., p.span/8.)
        if h > weights[p.i, p.j]:
            weights[p.i, p.j] = weights[p.j, p.i] = h
    widths = np.array([p.thickness or np.nan for p in pieces])
    contexts = set()
    for root in active:
        related = np.maximum(weights[root], 0.)
        diff = np.nan_to_num(np.abs(widths-widths[root]), nan=1.)
        tie = .4/(1.+diff) + rng.random(len(pieces))*.5
        if affinity is not None:
            tie += .7*affinity[root]
        chosen = [root]
        while len(chosen) < size:
            eligible = [i for i in active if i not in chosen and
                        all(tuple(sorted((i, j))) not in apart for j in chosen)]
            if not eligible:
                break
            rank = .45*weights[root] + .55*related + tie
            best = max(eligible, key=lambda i: (rank[i], -i))
            chosen.append(best)
            related = np.maximum(related, weights[best])
        if len(chosen) >= 2:
            contexts.add(tuple(sorted(chosen)))
    if not contexts:
        raise ValueError("no eligible pairs remain for local windows")
    return [list(c) for c in sorted(contexts)]


def _unit(method, pieces, batch, span_mm):
    if method == "moca":
        return None
    largest = max(pieces[i].extent for i in batch)
    # GARF's loose-mesh path scales by a long fragment dimension. TORA
    # uses a half span. A two-faced disc gives a rough scale when unknown.
    if method == "garf":
        return span_mm or largest
    disc = np.sqrt(2*sum(pieces[i].area for i in batch)/np.pi)
    return .5 * (span_mm or float(np.clip(disc, largest, 2.5*largest)))


def _samples(pieces, active, factor, method, seed):
    rng = np.random.default_rng(seed)
    frames, arrays = [], {"areas": np.array([pieces[i].area for i in active])}
    for j, i in enumerate(active):
        piece = pieces[i]
        mesh = Mesh.read(piece.path, factor)
        r = Rotation.random(random_state=rng).as_matrix()
        frame = rigid(r, -r @ mesh.v.mean(0))
        frames.append(frame)
        if method == "moca":
            arrays[f"v{j}"] = move(frame, mesh.v)
            arrays[f"f{j}"] = mesh.f
        else:
            p, n, _ = mesh.sample(5000, seed=int(rng.integers(2**31)))
            arrays[f"s{j}"] = np.column_stack([move(frame, p), n @ r.T])
    return frames, arrays


def _pack(file, pieces, active, factor, method, seed):
    frames, arrays = _samples(pieces, active, factor, method, seed)
    np.savez(file, **arrays)
    return frames


def _restore(row, job, frames, files):
    if (len(row["poses"]) != len(job["ids"]) or len(row["groups"]) != len(job["ids"])
            or not all(type(k) is int and k >= 0 for k in row["groups"])):
        raise ValueError("model output has missing or invalid pieces")
    groups, poses = {}, {}
    for j, raw, label in zip(job["ids"], row["poses"], row["groups"]):
        name = files[j]
        groups.setdefault(label, []).append(name)
        poses[name] = (checked_pose(raw, name) @ frames[j]).tolist()
    restored = dict(seed=job["seed"], unit_mm=job["unit_mm"], groups=list(groups.values()),
                    poses=poses)
    if "anchor_offset_mm" in job:
        restored["anchor_offset_mm"] = job["anchor_offset_mm"]
    return restored


def _assign_offsets(path, predictions, jobs, active, frames):
    """Locate TORA's fixed piece relative to the clay observed by GARF.

    A common rigid transform of a GARF window cancels. Only the estimated
    shift of the largest sample in its own axes goes to the TORA worker.
    """
    from ._flow_worker import _clouds
    from .geometry import inverse

    references = {}
    for f in predictions:
        if f.blocks or f.method not in ("garf", "garf-lora") or len(f.groups) != 1:
            raise ValueError("--anchor-from needs GARF predictions on individual sherds")
        group = f.groups[0]
        key = f.seed, tuple(sorted(group))
        if key in references:
            raise ValueError("more than one reference for the same seed and window")
        references[key] = group
    with np.load(path, allow_pickle=False) as arrays:
        for job in jobs:
            ids = job["ids"]
            chosen = [active[j] for j in ids]
            group = references.get((job["seed"], tuple(sorted(chosen))))
            if group is None:
                raise ValueError("match the GARF seeds, review, window size and context options")
            counts, _, centres, _ = _clouds(arrays, ids)
            transforms = [group[i] @ inverse(frames[j]) for i, j in zip(chosen, ids)]
            predicted = [move(t, c) for t, c in zip(transforms, centres)]
            centre = np.average(predicted, weights=counts, axis=0)
            k = int(counts.argmax())
            shift = (predicted[k]-centre) @ transforms[k][:3, :3]
            if not np.isfinite(shift).all() or np.linalg.norm(shift) > 10000:
                raise ValueError("invalid GARF estimate of the object centre")
            job["anchor_offset_mm"] = shift.tolist()


def _search_jobs(method, active, pieces, seed, draws, proposals, apart, blocks, span):
    """Use the same sample in three settings. Identical loose windows cost one call."""
    jobs, seen = [], set()
    slots = {i: k for k, i in enumerate(active)}

    def collect(s, kind, parts, batches):
        pooled = kind == "local-sections"
        for group in batches:
            # The worker sees one anonymous array with the pooled samples at the end.
            ids = [len(active)+i if pooled else slots[i] for i in group]
            key = s, tuple(ids)
            if key not in seen:
                jobs.append(dict(seed=s, ids=ids, context=kind, free_anchor=False,
                                 unit_mm=_unit(method, parts, group, span)))
                seen.add(key)

    for s in range(seed, seed+draws):
        collect(s, "standard", pieces, windows(active, pieces, 16, s))
        collect(s, "local", pieces, neighbourhoods(active, pieces, 5, s, proposals, apart))
        if blocks is not None:
            units = list(range(len(blocks.units)))
            # Entire sections can be kept apart even if some loose pairs are allowed.
            if len(blocks.apart) < len(units)*(len(units)-1)//2:
                collect(s, "local-sections", blocks.units,
                        neighbourhoods(units, blocks.units, 5, s, blocks.offers, blocks.apart))
    return jobs


def _search_samples(loose, blocks):
    if blocks is None:
        return loose
    offset = len(loose["areas"])
    joined = dict(loose, areas=np.concatenate([loose["areas"], blocks.arrays["areas"]]))
    for j in range(len(blocks.units)):
        joined[f"s{offset+j}"] = blocks.arrays[f"s{j}"]
    return joined


def _return_motion(result, job, frames, names, blocks):
    """A model call uses either loose or pooled coordinates, never both."""
    mode = job.get("context")
    if blocks is not None and mode in (None, "local-sections"):
        if mode:
            ids = [k-len(names) for k in job["ids"]]
            if any(k < 0 or k >= len(blocks.units) for k in ids):
                raise ValueError("invalid pooled sample in the search")
            job = dict(job, ids=ids)
        result, job = blocks.expand(result, job)
        frames = blocks.frames
    row = _restore(result, job, frames, names)
    if mode:
        row["context"] = mode
    return row


def _run(python, repo, checkpoint, method, jobs, pieces, active, units, seed, device, workers,
         adapter=None, references=None, blocks=None, loose=None):
    entry = Path(__file__).with_name("_flow_worker.py").resolve()
    with TemporaryDirectory(prefix="sherd-fit-") as tmp:
        path = Path(tmp).resolve()
        spec, result = path / "input.json", path / "output.jsonl"
        if loose is not None:
            frames, arrays = loose
            np.savez(spec.with_suffix(".npz"), **_search_samples(arrays, blocks))
        elif blocks is None:
            frames = _pack(spec.with_suffix(".npz"), pieces, active, UNITS[units], method, seed)
        else:
            np.savez(spec.with_suffix(".npz"), **blocks.arrays)
            frames = blocks.frames
        if references is not None:
            _assign_offsets(spec.with_suffix(".npz"), references, jobs, active, frames)
        dump(spec, dict(method=method, jobs=jobs, device=device, adapter=str(adapter) if adapter else None))
        cmd = [python, entry, repo, checkpoint, spec, result]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", WANDB_MODE="disabled",
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        if device == "cpu":
            env.update(TORCH_COMPILE_DISABLE="1", OMP_NUM_THREADS=str(workers),
                       MKL_NUM_THREADS=str(workers), CUDA_VISIBLE_DEVICES="")
        run = subprocess.run(cmd, cwd=path, env=env)
        if run.returncode:
            raise RuntimeError(f"{method.upper()} exited with status {run.returncode}. "
                               "Check its Python environment, repository, weights and device selection.")
        rows = result.read_text(encoding="utf8").splitlines()
        if len(rows) != len(jobs):
            raise RuntimeError("incomplete prediction run")
        names = [pieces[i].name for i in active]
        restored = []
        for line, job in zip(rows, jobs):
            restored.append(_return_motion(json.loads(line), job, frames, names, blocks))
        return restored


def predict(source, out, *, units, method, python, repo, checkpoint, review=None, workers=1,
            seed=17, draws=3, window=16, span_mm=None, sort_with=None, device="cuda",
            free_anchor=False, neighbours=False, adapter=None, anchor_from=None,
            sections=False, explore=False, progress=print):
    """Generate a portable suggestion file. No change to the assembly or inputs."""
    from .engine import Decisions, _decisions, _match_inventory

    target = _destination(source, out)
    if (method not in flow.METHODS or units not in UNITS or not 1 <= draws <= 100
            or not 0 <= seed <= 2**32-draws or workers < 1 or not 2 <= window <= 100):
        raise ValueError("use a known model, 1–100 draws, valid seed and window of 2–100 sherds")
    if span_mm is not None and (not np.isfinite(span_mm) or not 1 <= span_mm <= 10000):
        raise ValueError("the model span must be between 1 and 10000 mm")
    if explore and (method == "moca" or free_anchor or anchor_from or sort_with or sections
                    or neighbours or window != 16):
        raise ValueError("--explore sets its own windows, sections and anchor. "
                         "Use GARF or TORA with the default window settings")
    if sections and (method == "moca" or anchor_from is not None or sort_with is not None):
        raise ValueError("--sections requires GARF or TORA without --anchor-from or --sort-with")
    if anchor_from is not None and (method != "tora" or free_anchor):
        raise ValueError("--anchor-from needs TORA with its reference piece fixed")
    if free_anchor and method != "tora":
        raise ValueError("--free-anchor is only available for TORA")
    if method == "moca" and (span_mm is not None or sort_with is not None or neighbours):
        raise ValueError("MOCA uses the whole pile at actual scale. Omit --span-mm, --neighbours and --sort-with")
    if device not in ("cpu", "cuda"):
        raise ValueError("choose cpu or cuda")
    repo, checkpoint = Path(repo).resolve(), Path(checkpoint).resolve()
    marker = {"moca": "demo.py", "tora": "config/sample.yaml", "garf": "configs/app.yaml"}
    if not (repo / marker[method]).is_file() or not checkpoint.is_file():
        raise ValueError(f"check the {method.upper()} repository and checkpoint")
    if adapter is not None:
        adapter = Path(adapter).resolve()
        if method == "moca" or not adapter.is_file() or checkpoint == adapter:
            raise ValueError("--adapter needs distinct local LoRA weights for GARF or TORA")
    exe = shutil.which(str(python))
    if not exe:
        raise ValueError("cannot find the model Python interpreter")
    # Preserve venv symlinks. Resolving them can silently run system Python.
    exe = Path(exe).absolute()
    choices = read_decisions(review) if review else Decisions()
    paths = paths_in(source)
    blocks, proposals, loose = None, [], None
    if sections or explore:
        from .engine import solve
        from .flow_sections import pool

        progress("Fitting the ordinary sections before model prediction")
        control = solve(paths, units, workers, choices, progress,
                        capture_offers=proposals.extend if neighbours or explore else None)
        pieces, repeats = control.pieces, control.repeats
        selected, apart, _ = _decisions(pieces, choices)
        inactive = {r.withheld for r in repeats}
        active = [i for i in selected if i not in inactive]
        if len(active) >= 2:
            frames, arrays = _samples(pieces, active, UNITS[units], method, seed)
            if explore:
                loose = frames, arrays
            if control.groups or not explore:
                blocks = pool(pieces, active, control.groups, proposals, apart, frames, arrays, seed)
            del arrays
            if blocks is None and control.groups:
                progress("One complete section. Checking the scans independently instead")
    else:
        pieces, indices = prepare(paths, UNITS[units], workers, progress)
        _match_inventory(pieces, units, choices, progress)
        active, apart, distinct = _decisions(pieces, choices)
        active, repeats = detect(pieces, indices, active, distinct)
        if neighbours:
            from .engine import _proposals
            progress("Choosing local windows from break profiles")
            proposals = _proposals(indices, active, workers)
        del indices
    if len(active) < 2:
        raise ValueError("at least two distinct active scans are needed")
    if explore:
        jobs = _search_jobs(method, active, pieces, seed, draws, proposals, apart, blocks, span_mm)
        if not any(j["context"] == "local-sections" for j in jobs):
            blocks = None
        for kind in ("standard", "local", "local-sections"):
            count = sum(j["context"] == kind for j in jobs)
            progress(f"Extended search · {kind} · {count} distinct windows")
    else:
        targets, parts = active, pieces
        if blocks is not None:
            targets, parts = list(range(len(blocks.units))), blocks.units
            proposals, apart = blocks.offers, blocks.apart
            progress(f"Testing {len(parts)} moving units. Internal joins cannot count as predictions")
        affinity = (flow.affinities(flow.load([sort_with], pieces, units), len(pieces))
                    if sort_with else None)
        jobs = []
        for s in range(seed, seed+draws):
            if neighbours:
                groups = neighbourhoods(targets, parts, window, s, proposals, apart, affinity)
            else:
                groups = [active] if method == "moca" else windows(targets, parts, window, s, affinity)
            for group in groups:
                jobs.append(dict(seed=s, free_anchor=free_anchor, ids=[targets.index(i) for i in group],
                                 unit_mm=_unit(method, parts, group, span_mm)))
    progress(f"{method.upper()} · {len(active)} scans · {len(repeats)} repeats held · "
             f"{draws} draws · {len(jobs)} model calls")
    fingerprint = digest(checkpoint)
    adaptation = digest(adapter) if adapter else None
    anchor_hash = digest(Path(anchor_from)) if anchor_from is not None else None
    references = flow.load([anchor_from], pieces, units) if anchor_hash else None
    rows = _run(exe, repo, checkpoint, method, jobs, pieces, active, units, seed, device,
                workers, adapter, references, blocks, loose)
    data = dict(schema=flow.SCHEMA, method=method, units=units, pose_units="mm",
                inventory=flow.inventory(pieces), checkpoint_sha256=fingerprint,
                adapter_sha256=adaptation,
                preparation_seed=seed, device=device, span_mm=span_mm,
                window=None if method == "moca" else window, neighbours=neighbours,
                free_anchor=free_anchor,
                sort_sha256=digest(Path(sort_with)) if sort_with else None, predictions=rows)
    if blocks is not None:
        data.update(schema=flow.SECTION_SCHEMA, fixed_blocks=blocks.names(pieces, active))
    if explore:
        data.update(schema=flow.SEARCH_SCHEMA, local_window=5)
    if anchor_hash:
        if digest(Path(anchor_from)) != anchor_hash:
            raise ValueError("GARF reference changed during prediction")
        data["anchor_sha256"] = anchor_hash
    flow.decode(data, pieces, units)
    if (paths != paths_in(source) or any(digest(p.path) != p.digest for p in pieces)
            or digest(checkpoint) != fingerprint or (adapter and digest(adapter) != adaptation)):
        raise ValueError("scans or model changed during prediction")
    with _staging(target, progress) as folder:
        dump(folder / "flow.json", data)
    progress(f"Saved {target / 'flow.json'}")
    return data
