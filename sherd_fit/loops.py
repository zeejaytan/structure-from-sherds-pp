"""Recover exposed contacts that can close long chains of sherds.

The first pass needs long, distinctive breaks to sort an unknown mixture.
Here the search space has shrunk. Revisit shorter sections, including
within a pot whose ends can drift apart even with locally good contacts.
"""

import numpy as np

from .assembly import Group, _at_seam, _difference, compatible, permitted
from .contact import polish
from .geometry import inverse
from .proposals import propose
from .refine import refine
from .slide import exposed
from .validation import check, keyed, usable


def search(groups, indices, active, apart, workers):
    if not groups or len(groups[0].poses) < 4:
        return []
    owner = {i: g for g in groups for i in g.poses}
    paired = {keyed(f) for g in groups for f in g.joins}
    masks = exposed(groups, indices, margin=1.5)
    ids = [i for i in active if masks[i].sum() >= 8]
    if len(ids) < 2:
        return []
    edges = [indices[i].edge.take(masks[i]) for i in ids]
    # Bound the candidate volume on large, predominantly unplaced trays.
    n = sum(map(len, edges))
    neighbors = int(np.clip(300000 // n, 8, 36))
    offers = []
    loose = {k for k, i in enumerate(ids) if i not in owner}
    for p in propose(edges, workers, (4., 6., 10.), neighbors, loose=loose):
        p.i, p.j = i, j = ids[p.i], ids[p.j]
        if (i, j) in apart or (i, j) in paired:
            continue
        if i in owner and owner[i] is owner.get(j):
            poses = owner[i].poses
            expected = inverse(poses[i]) @ poses[j]
            if _difference(expected, p, indices[j].edge.p.mean(axis=0)) > 30.:
                continue
        offers.append(p)
    return offers


def wear_seeds(groups, fits):
    owner = {i: g for g in groups for i in g.poses}
    choices = [f for f in fits if not (f.i in owner and owner[f.i] is owner.get(f.j))
               and f.agreement > .26 and f.tilt < .24 and f.roughness < .23
               and f.coverage > .82 and f.wall_step < .6 and f.length >= 8]
    return choices


def allow_loss(fit, indices):
    return polish(fit, indices, iterations=14, worn=True)


def _strong(f):
    # A short section can support a second route more easily than it
    # can attach an otherwise unconnected sherd. Require both kinds of
    # local detail, or a clear break profile with excellent wall alignment.
    if not f.independent or not usable(f) or f.coverage < .9 or f.clash:
        return False
    relief = (f.texture_score > 7 and f.fine_corr > .30 and f.normal_corr > .35
              and f.agreement > .45 and f.tilt < .16 and f.wall_step < .26)
    profile = (f.relief_score >= 6. and f.length > 13 and f.agreement > .58
               and f.tilt < .13 and f.wall_step < .10)
    return relief or profile


def _join(groups, extra, indices, apart):
    # Keep the established sections together. Do not let a fresh candidate
    # take an occupied sherd away from a previously checked assembly.
    owner = {i: g for g in groups for i in g.poses}
    for f in sorted(filter(_strong, extra), key=lambda v: -v.score):
        a = owner.get(f.i, Group({f.i: np.eye(4)}, []))
        b = owner.get(f.j, Group({f.j: np.eye(4)}, []))
        if a is b or not permitted(a, b, apart):
            continue
        t = a.poses[f.i] @ f.pose @ inverse(b.poses[f.j])
        if len(b.poses) > len(a.poses):
            a, b, t = b, a, inverse(t)
        if not compatible(a, b, t, indices):
            continue
        poses = {**a.poses, **{i: t @ p for i, p in b.poses.items()}}
        group = Group(poses, a.joins + b.joins + [f])
        owner.update((i, group) for i in poses)
    return list({id(g): g for g in owner.values()}.values())


def _additional(group, fits, indices):
    poses = group.poses
    paired = {keyed(f) for f in group.joins}
    for f in fits:
        i, j = f.i, f.j
        if i not in poses or j not in poses or (i, j) in paired:
            continue
        if not usable(f) or f.score < 3.5 or f.agreement < .35 or f.coverage < .82:
            continue
        delta = _difference(inverse(poses[i]) @ poses[j], f, _at_seam(indices, f))
        if delta < (18. if _strong(f) else 6.):
            paired.add((i, j))
            yield f


def _support(group):
    # A closer fit has to earn its place with the measured sections at its
    # new coordinates. Reward contact length, penalise steps and penetration.
    return sum(f.length*f.coverage / (1 + (f.wall_step/.25)**2
               + (f.roughness/.22)**2 + (min(f.gap, 0.)/.15)**2) for f in group.joins)


def close(group, fits, indices):
    if len(group.poses) < 4 or sum(f.face_score >= 3 for f in group.joins) > len(group.joins)*.3:
        return group
    extra = list(_additional(group, fits, indices))
    attempt = Group(dict(group.poses), group.joins + extra)
    best = group
    for iterations in (12, 8):
        refine(attempt, indices, iterations=iterations, estimate_gap=True)
        parts = check(attempt, indices)
        if len(parts) != 1 or len(parts[0].poses) != len(group.poses):
            break
        attempt = parts[0]
        if len(attempt.joins) >= .95*len(group.joins) and _support(attempt) > _support(best):
            best = attempt
        # Work on a separate dictionary. A failed second step must not
        # mutate the best poses or the inventory of the previous assembly.
        attempt = Group(dict(attempt.poses), list(attempt.joins))
    return best


def tighten(groups, extra, indices, apart):
    proposals = sorted(extra, key=lambda f: -f.score)
    joined = _join(groups, proposals, indices, apart)
    return [close(g, proposals, indices) for g in joined]
