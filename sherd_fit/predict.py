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


def _pack(file, pieces, active, factor, method, seed):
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
    return dict(seed=job["seed"], unit_mm=job["unit_mm"], groups=list(groups.values()),
                poses=poses)


def _run(python, repo, checkpoint, method, jobs, pieces, active, units, seed, device, workers, adapter=None):
    entry = Path(__file__).with_name("_flow_worker.py").resolve()
    with TemporaryDirectory(prefix="sherd-fit-") as tmp:
        path = Path(tmp).resolve()
        spec, result = path / "input.json", path / "output.jsonl"
        frames = _pack(spec.with_suffix(".npz"), pieces, active, UNITS[units], method, seed)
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
        return [_restore(json.loads(line), job, frames, names) for line, job in zip(rows, jobs)]


def predict(source, out, *, units, method, python, repo, checkpoint, review=None, workers=1,
            seed=17, draws=3, window=16, span_mm=None, sort_with=None, device="cuda",
            free_anchor=False, neighbours=False, adapter=None, progress=print):
    """Generate a portable suggestion file. No change to the assembly or inputs."""
    from .engine import Decisions, _decisions, _match_inventory

    target = _destination(source, out)
    if (method not in flow.METHODS or units not in UNITS or not 1 <= draws <= 100
            or not 0 <= seed <= 2**32-draws or workers < 1 or not 2 <= window <= 100):
        raise ValueError("use a known model, 1–100 draws, valid seed and window of 2–100 sherds")
    if span_mm is not None and (not np.isfinite(span_mm) or not 1 <= span_mm <= 10000):
        raise ValueError("the model span must be between 1 and 10000 mm")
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
    pieces, indices = prepare(paths, UNITS[units], workers, progress)
    _match_inventory(pieces, units, choices, progress)
    active, apart, distinct = _decisions(pieces, choices)
    active, repeats = detect(pieces, indices, active, distinct)
    if len(active) < 2:
        raise ValueError("at least two distinct active scans are needed")
    if neighbours:
        from .engine import _proposals
        progress("Choosing local windows from break profiles")
        proposals = _proposals(indices, active, workers)
    del indices
    affinity = (flow.affinities(flow.load([sort_with], pieces, units), len(pieces))
                if sort_with else None)
    jobs = []
    for s in range(seed, seed+draws):
        if neighbours:
            groups = neighbourhoods(active, pieces, window, s, proposals, apart, affinity)
        else:
            groups = [active] if method == "moca" else windows(active, pieces, window, s, affinity)
        for group in groups:
            jobs.append(dict(seed=s, free_anchor=free_anchor, ids=[active.index(i) for i in group],
                             unit_mm=_unit(method, pieces, group, span_mm)))
    progress(f"{method.upper()} · {len(active)} scans · {len(repeats)} repeats held · "
             f"{draws} draws · {len(jobs)} model calls")
    fingerprint = digest(checkpoint)
    adaptation = digest(adapter) if adapter else None
    rows = _run(exe, repo, checkpoint, method, jobs, pieces, active, units, seed, device, workers, adapter)
    data = dict(schema=flow.SCHEMA, method=method, units=units, pose_units="mm",
                inventory=flow.inventory(pieces), checkpoint_sha256=fingerprint,
                adapter_sha256=adaptation,
                preparation_seed=seed, device=device, span_mm=span_mm,
                window=None if method == "moca" else window, neighbours=neighbours,
                free_anchor=free_anchor,
                sort_sha256=digest(Path(sort_with)) if sort_with else None, predictions=rows)
    flow.decode(data, pieces, units)
    if (paths != paths_in(source) or any(digest(p.path) != p.digest for p in pieces)
            or digest(checkpoint) != fingerprint or (adapter and digest(adapter) != adaptation)):
        raise ValueError("scans or model changed during prediction")
    with _staging(target, progress) as folder:
        dump(folder / "flow.json", data)
    progress(f"Saved {target / 'flow.json'}")
    return data
