"""Use flow to find new starting poses, keeping geometry and review authoritative."""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from . import contact, flow_seats, openings
from .assembly import Group, compatible, first_collision, permitted
from .bridges import separate
from .geometry import angle, inverse, move
from .validation import keyed, usable, validate_partition


@dataclass(frozen=True)
class Start:
    i: int
    j: int
    pose: np.ndarray


def difference(left, right, a, b):
    """Symmetric RMS movement of *material*, in mm, plus relative degrees.

    A translation vector by itself is meaningless when the scanner origin
    changes. Rotating a large sherd a little can open its far edge a lot.
    """
    def rms(t, u, points):
        d = move(t, points) - move(u, points)
        return float(np.sqrt(np.mean(np.sum(d*d, axis=1))))

    return (max(rms(left, right, b), rms(inverse(left), inverse(right), a)),
            float(angle(left[:3, :3].T @ right[:3, :3])))


def near(error):
    return error[0] <= 5. and error[1] <= 10.


def _screen(left, right, pose):
    """Prefer several opposed edge samples with compatible wall thickness."""
    i, j, p, _, _ = contact.correspond(left, right, pose, 12., .60)
    if min(len(j), len(np.unique(i))) < 6:
        return 0.
    d = np.linalg.norm(left.edge.p[i]-p, axis=1)
    return float(np.sum(1./(1. + (d/3.)**2)))


def _measure(start, indices):
    """Widen the capture radius, then apply the ordinary high-resolution test."""
    i, j, pose = start.i, start.j, start.pose
    left, right = indices[i], indices[j]
    direct = contact.measure(start, indices)
    if usable(direct) and direct.independent:
        return direct
    for distance in (12., 10., 9., 8., 7., 6., 5., 4., 4., 3.):
        a, b, y, ny, wy = contact.correspond(left, right, pose, distance, .67)
        if len(a) < 6:
            return direct
        e = left.edge
        step, _ = contact._update(e.p[a], y, e.normal[a], ny, e.wall[a], wy, distance*.32)
        pose = step @ pose
    wider = contact.measure(Start(i, j, pose), indices)
    fits = [f for f in (direct, wider) if f is not None]
    return max(fits, key=lambda f: (usable(f), f.score), default=None)


def _probes(indices):
    return [ix.scan.surface[::max(1, len(ix.scan.surface)//128)] for ix in indices]


def _best(options, reference, a, b):
    """One movement per noise seed, however many overlapping windows showed it."""
    best = {}
    for seed, pose in options:
        mm, deg = difference(pose, reference, a, b)
        value = (max(mm, deg*.5), mm, deg)
        if seed not in best or value < best[seed]:
            best[seed] = value
    return {seed: v[1:] for seed, v in best.items()}


@dataclass
class Search:
    frames: list
    samples: list
    observed: dict
    offered: dict
    fits: dict
    blocked: set

    def support(self, i, j, pose, methods, *, show=False):
        result = {}
        for method in methods:
            options = self.observed[method].get((i, j), [])
            by_seed = _best(options, pose, self.samples[i], self.samples[j])
            closest = min(by_seed.values(), default=None, key=lambda e: max(e[0], e[1]*.5))
            result[method] = dict(seen=len(by_seed), near=sum(map(near, by_seed.values())),
                                  mm=round(closest[0], 2) if closest else None,
                                  degrees=round(closest[1], 2) if closest else None)
            if show and by_seed:
                key = min(by_seed, key=lambda k: max(by_seed[k][0], by_seed[k][1]*.5))
                def cost(item):
                    mm, deg = difference(item, pose, self.samples[i], self.samples[j])
                    return max(mm, deg*.5)
                best = min((t for k, t in options if k == key), key=cost)
                result[method].update(seed=key, pose=best.tolist())
        return result


def search(groups, indices, active, apart, separations, frames, workers, progress):
    from .engine import _evaluate
    from .flow_sections import check_control

    check_control(frames, groups, active)

    methods = sorted({f.method for f in frames})
    observed = {m: defaultdict(list) for m in methods}
    blocked = set(apart) | {tuple(sorted((r["i"], r["j"]))) for r in separations}
    allowed = set(active)
    samples = _probes(indices)
    fixed = {i: group for group in groups for i in group.poses}
    for frame in frames:
        for i, j, pose in frame.pairs():
            if i in allowed and j in allowed and (i, j) not in blocked:
                observed[frame.method][i, j].append((frame.seed, pose))

    fits, offered = {}, {}
    for method in methods:
        starts = []
        for (i, j), options in sorted(observed[method].items()):
            if i in fixed and fixed[i] is fixed.get(j):
                continue
            a, b = indices[i], indices[j]
            if min(len(a.edge), len(b.edge)) < 6:
                continue
            ranked = [(_screen(a, b, pose), pose) for _, pose in options]
            selected = []
            for score, pose in sorted(ranked, key=lambda x: -x[0]):
                if score <= 0 or len(selected) == 3:
                    break
                if all(difference(q, pose, samples[i], samples[j])[0] > 1. for q in selected):
                    selected.append(pose)
                    starts.append(Start(i, j, pose))
        offered[method] = len(starts)
        progress(f"{method.upper()} · rechecking {len(starts)} movements against the scans")
        fits[method] = _evaluate(starts, indices, workers, progress, function=_measure)
    return Search(frames, samples, observed, offered, fits, blocked)


def _motion(fit):
    return fit.pose if fit.i < fit.j else inverse(fit.pose)


def _votes(trial, i, j, pose, methods):
    # Reusing a seed after adapting a model is not an independent vote.
    # A TORA draw using GARF's centre estimate cannot corroborate that
    # same GARF draw independently. Merge both families for linked seeds.
    coupled = {f.seed for f in trial.frames
               if f.method in methods and f.context.endswith("-garf-centred")}
    votes = set()
    for method in methods:
        options = trial.observed[method].get((i, j), [])
        family = method.removesuffix("-lora")
        for seed, err in _best(options, pose, trial.samples[i], trial.samples[j]).items():
            if near(err):
                related = seed in coupled and family in ("garf", "tora")
                votes.add(("garf" if related else family, seed))
    return len(votes)


def _direct(fit, votes):
    """A single new edge needs both distinct relief and repeatable position."""
    return (votes >= 2 and fit.independent and fit.score >= 6. and fit.length >= 10.
            and fit.coverage >= .8 and fit.roughness <= .35 and fit.wall_step < .35)


def _extend(groups, indices, active, trial, methods):
    """Try a single rigid movement of a whole section. No original link may move."""
    membership = {i: Group({i: np.eye(4)}, []) for i in active}
    for g in groups:
        membership.update({i: g for i in g.poses})
    candidates = [f for m in methods for f in trial.fits[m] if usable(f)]
    ranked = []
    for f in candidates:
        support = trial.support(f.i, f.j, f.pose, methods)
        votes = _votes(trial, f.i, f.j, f.pose, methods)
        if not any(r["mm"] is not None and r["mm"] <= 12 and r["degrees"] <= 20
                   for r in support.values()):
            continue
        ranked.append((f, votes))
    changed = True
    while changed:
        changed = False
        for f, votes in sorted(ranked, key=lambda x: (-x[0].score, -x[1], x[0].i, x[0].j)):
            a, b = membership[f.i], membership[f.j]
            if a is b or not permitted(a, b, trial.blocked):
                continue
            motion = a.poses[f.i] @ f.pose @ inverse(b.poses[f.j])
            if len(a.poses) < len(b.poses):
                a, b, motion = b, a, inverse(motion)
            if not compatible(a, b, motion, indices):
                continue
            links = []
            if len(a.poses) > 1:
                links = openings._cross(openings.Boundary(a, indices),
                                        openings.Boundary(b, indices), motion, indices)
            if not openings._strength(links):
                # Never bridge two existing sections on one break.
                if len(b.poses) > 1 or not _direct(f, votes):
                    continue
                check = contact.at_pose(f.i, f.j, f.pose, indices)
                if not usable(check) or not _direct(check, votes):
                    continue
                links = [check]
            moved = {i: motion @ p for i, p in b.poses.items()}
            candidate = Group({**a.poses, **moved}, [*a.joins, *b.joins, *links])
            _, cut = separate([candidate], indices)
            if cut:
                continue
            for i in candidate.poses:
                membership[i] = candidate
            changed = True
    unique = {id(g): g for g in membership.values() if g.joins}
    return sorted(unique.values(), key=lambda g: (-len(g.poses), min(g.poses)))


def finish(groups, indices, active, trial, *, methods=None, audit=False):
    """Can also replay a subset of methods on exactly the same baseline."""
    methods = sorted(trial.observed if methods is None else methods)
    original = {keyed(f): f for g in groups for f in g.joins}
    result = list(groups) if audit else _extend(groups, indices, active, trial, methods)
    final = {keyed(f): f for g in result for f in g.joins}
    if not all(final.get(k) is f for k, f in original.items()):
        raise RuntimeError("flow extension disturbed an existing contact")
    if len(final) == len(original):
        result = list(groups)
    validate_partition(result, len(indices), trial.blocked)

    def describe(f, state):
        i, j = keyed(f)
        support = trial.support(i, j, _motion(f), methods, show=True)
        return dict(i=i, j=j, state=state, support=support)

    contacts = [describe(f, "control" if k in original else "added")
                for k, f in sorted(final.items())]
    sections = {i: g for g in result for i in g.poses}
    for i in active:
        if i not in sections:
            sections[i] = Group({i: np.eye(4)}, [])
    pool = [f for m in methods for f in trial.fits[m]
            if usable(f) and f.length >= 5. and f.wall_step <= .55]
    held, candidates, rejected = [], {}, {}
    for f in sorted(pool, key=lambda f: -f.score):
        i, j = key = keyed(f)
        a, b = sections[i], sections[j]
        if key in candidates or a is b or not permitted(a, b, trial.blocked):
            continue
        row = describe(f, "review")
        if not any(v["near"] for v in row["support"].values()):
            continue
        # A pair can meet while a neighbour on the far side cuts through it.
        # Apply the same rigid motion to *all* members before offering a trial.
        motion = a.poses[i] @ _motion(f) @ inverse(b.poses[j])
        clash = first_collision(a, b, motion, indices)
        if clash is not None:
            x, y, _ = clash
            rejected.setdefault(key, dict(pair=key, collision=(x, y)))
            continue
        row.update(pose=_motion(f).tolist(), length_mm=round(f.length, 2),
                   gap_mm=round(f.gap, 3), step_mm=round(f.wall_step, 3))
        candidates[key] = f
        held.append(row)
    conflicts = [r for key, r in rejected.items() if key not in candidates]
    seats = flow_seats.propose(result, indices, candidates, held, trial)
    models = {}
    for m in methods:
        frames = [f for f in trial.frames if f.method == m]
        models[m] = dict(seeds=sorted({f.seed for f in frames}), windows=len(frames),
                         checkpoints=sorted({f.checkpoint for f in frames}),
                         adapters=sorted({f.adapter for f in frames if f.adapter}),
                         contexts=sorted({f.context for f in frames}),
                         pairs=len(trial.observed[m]), starts=trial.offered[m],
                         matched=sum(bool(c["support"][m]["near"]) for c in contacts
                                     if c["state"] == "control"))
        if frames and all(f.blocks for f in frames):
            models[m]["fixed_units"] = len(frames[0].blocks)
    observations = []
    allowed = set(active)
    for frame in trial.frames:
        if frame.method in methods:
            for group in frame.groups:
                shown = {i: p.tolist() for i, p in group.items() if i in allowed}
                if shown:
                    observations.append(dict(method=frame.method, seed=frame.seed,
                                             context=frame.context, poses=shown))
    clusters = []
    if "moca" in methods:
        for f in trial.frames:
            if f.method == "moca":
                parts = [sorted(set(g) & allowed) for g in f.groups]
                clusters.append(dict(seed=f.seed, groups=[p for p in parts if p]))
    report = dict(seats=seats, conflicts=conflicts, observations=observations,
                  mode="audit" if audit else "assist", models=models, clusters=clusters,
                  initial_placed=sum(len(g.poses) for g in groups), initial_joins=len(original),
                  added_joins=len(final)-len(original), contacts=contacts, held=held)
    return result, report


def by_accession(report, ids):
    def pair(row):
        rest = {k: v for k, v in row.items() if k not in ("i", "j")}
        a, b = ids[row["i"]], ids[row["j"]]
        if a > b:
            a, b = b, a
            rest["support"] = {m: (dict(v, pose=inverse(np.asarray(v["pose"])).tolist())
                                   if "pose" in v else v) for m, v in rest["support"].items()}
            if "pose" in rest:
                rest["pose"] = inverse(np.asarray(rest["pose"])).tolist()
        return dict(a=a, b=b, **rest)

    return dict(report, seats=flow_seats.by_accession(report["seats"], ids),
                contacts=[pair(r) for r in report["contacts"]],
                held=[pair(r) for r in report["held"]],
                conflicts=[{k: sorted(ids[i] for i in v) for k, v in row.items()}
                           for row in report["conflicts"]],
                observations=[dict(row, poses={ids[k]: p for k, p in row["poses"].items()})
                              for row in report["observations"]],
                clusters=[dict(seed=row["seed"],
                               groups=[sorted(ids[i] for i in group) for group in row["groups"]])
                          for row in report["clusters"]])
