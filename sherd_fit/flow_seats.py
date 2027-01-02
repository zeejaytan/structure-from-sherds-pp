"""Look for a review position where one loose sherd meets multiple neighbours.

This is a separate inspection layout. Nothing in the control or the lists
of accepted joins is modified, even when the trial looks convincing.
"""

from collections import defaultdict
from itertools import combinations

import numpy as np

from .assembly import Group, compatible, permitted
from .contact import at_pose
from .geometry import inverse, move, angle
from .refine import refine
from .validation import usable


def _disagreement(left, right, points):
    delta = move(left, points)-move(right, points)
    mm = float(np.sqrt(np.mean(np.sum(delta*delta, axis=1))))
    return mm, float(angle(left[:3, :3].T @ right[:3, :3]))


def _spread(poses, points):
    errors = [_disagreement(a, b, points) for a, b in combinations(poses, 2)]
    return max(e[0] for e in errors), max(e[1] for e in errors)


def _joint(group, loose, fits, indices, points):
    starts = []
    for f in fits:
        if f.i == loose:
            starts.append(group.poses[f.j] @ inverse(f.pose))
        else:
            starts.append(group.poses[f.i] @ f.pose)
    mm, degrees = _spread(starts, points)
    if mm > 5. or degrees > 10.:
        return None

    # Start once at each contact. One starting pose can easily slide onto
    # a different part of a smooth edge, even with a good initial vote.
    solutions = []
    for start in starts:
        trial = Group({**group.poses, loose: start}, list(fits))
        refine(trial, indices, fixed=group.poses)
        solutions.append(trial.poses[loose])
    spread, turn = _spread(solutions, points)
    if spread > 1. or turn > 2.:
        return None
    tests = []
    for pose in solutions:
        if not compatible(group, Group({loose: np.eye(4)}, []), pose, indices):
            return None
        poses = {**group.poses, loose: pose}
        contacts = []
        for f in fits:
            verified = at_pose(f.i, f.j, inverse(poses[f.i]) @ poses[f.j], indices)
            if (not usable(verified) or verified.length < 6 or verified.coverage < .8
                    or verified.roughness > .45 or verified.agreement < .35):
                return None
            contacts.append(verified)
        tests.append((sum(f.roughness + f.wall_step for f in contacts), pose, contacts))
    error, pose, contacts = min(tests, key=lambda entry: entry[0])
    length = sum(f.length for f in contacts)
    if length < 24.:
        return None
    links = [dict(neighbour=f.j if f.i == loose else f.i, length_mm=round(f.length, 2),
                  gap_mm=round(f.gap, 3), spread_mm=round(f.roughness, 3),
                  wall_step_mm=round(f.wall_step, 3), coverage=round(f.coverage, 3))
             for f in contacts]
    return length/(1.+error), dict(piece=loose, section=sorted(group.poses), pose=pose.tolist(),
                                  starts_mm=round(mm, 3), convergence_mm=round(spread, 3),
                                  convergence_deg=round(turn, 3), contacts=links)


def propose(groups, indices, candidates, held, trial):
    membership = {i: g for g in groups for i in g.poses}
    pairs = defaultdict(list)
    for row in held:
        i, j = key = row["i"], row["j"]
        if (i in membership) == (j in membership):
            continue
        parent, loose = (i, j) if i in membership else (j, i)
        group = membership[parent]
        if permitted(group, Group({loose: np.eye(4)}, []), trial.blocked):
            pairs[loose, min(group.poses)].append(candidates[key])
    proposals = []
    for (loose, parent), choices in sorted(pairs.items()):
        best = None
        # A third break may remove a clash left by either pair in isolation.
        # Prefer the most measured neighbours that agree from every start.
        ranked = sorted(choices, key=lambda f: -f.score)[:6]
        for size in range(len(ranked), 1, -1):
            for fits in combinations(ranked, size):
                trial_fit = _joint(membership[parent], loose, fits, indices, trial.samples[loose])
                if trial_fit is not None and (best is None or trial_fit[0] > best[0]):
                    best = trial_fit
            if best is not None:
                break
        if best is not None:
            proposals.append(best[1])
    return proposals


def by_accession(seats, ids):
    return [dict(r, piece=ids[r["piece"]], section=sorted(ids[i] for i in r["section"]),
                 contacts=[dict(c, neighbour=ids[c["neighbour"]]) for c in r["contacts"]])
            for r in seats]
