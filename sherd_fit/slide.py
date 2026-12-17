"""A last pass along unused, nearly straight stretches of a fracture.

On gently curved walls the pairwise fit can slide several millimetres and
still look convincing. Reposition the same sections along their chord,
following its curvature, and demand matching fine relief across the break.
"""

from itertools import chain

import numpy as np
from scipy.spatial import cKDTree

from .contact import align, at_pose, polish
from .geometry import rigid
from .proposals import closest_rotation


def exposed(groups, indices, margin=1.65):
    """Mask the occupied break sections and their immediate neighbours."""
    available = [np.ones(len(ix.edge), bool) for ix in indices]
    for f in chain.from_iterable(g.joins for g in groups):
        available[f.i][f.a] = False
        available[f.j][f.b] = False
    for ix, ok in zip(indices, available):
        if not ok.all():
            ok[:] = cKDTree(ix.edge.p[~ok]).query(ix.edge.p)[0] > margin
    return available


def unresolved(groups, indices, fits, apart):
    assigned = {i: k for k, g in enumerate(groups) for i in g.poses}
    available = exposed(groups, indices)
    seeds = {}
    for f in fits:
        i, j = f.i, f.j
        if (i, j) in apart or i in assigned and assigned[i] == assigned.get(j):
            continue
        if f.length <= 14 or f.coverage <= .82 or f.tilt >= .18 or f.roughness >= .30:
            continue
        free = available[i][f.a] & available[j][f.b]
        if free.sum() < max(.58*len(f.a), 14):
            continue
        priority = f.length / (1 + (f.roughness/.24)**2 + (f.tilt/.14)**2
                               + (f.wall_step/.36)**2)
        if (i, j) not in seeds or priority > seeds[i, j][0]:
            seeds[i, j] = priority, f

    # Bound the cost on a tray of similar intact rims. Give every piece
    # the same opportunity to nominate its best remaining neighbours.
    counts = np.zeros(len(indices), int)
    chosen = []
    for _, f in sorted(seeds.values(), key=lambda s: -s[0]):
        if min(counts[f.i], counts[f.j]) < 6:
            chosen.append(f)
            counts[f.i] += 1
            counts[f.j] += 1
    return chosen


def _supported(fit):
    """A sweep over many offsets can find coincident heights on a smooth arc.

    Require some matching changes of slope on the fracture, at either
    scale, or close continuation of the finished surfaces on both sides.
    Apply this before picking the peak so a weaker true peak can still win.
    """
    if (fit is None or fit.scatter is None or fit.texture_score < 9.
            or fit.scatter > .11 or fit.length < 12 or fit.coverage < .82):
        return False
    return (fit.normal_corr > .14 or fit.agreement > .40
            or (fit.wall_coverage >= .85 and fit.wall_step < .10 and fit.wall_angle < .06))


def slide(f, indices):
    a, b = indices[f.i], indices[f.j]
    x = a.edge.p[f.a]
    tangent = np.linalg.eigh(np.cov(x.T))[1][:, -1]
    along = x @ tangent
    best = None
    for shift in np.arange(-10, 10.1, 1.25):
        dist = np.abs(along[:, None] - along[None, :] + shift)
        j = np.argmin(dist, axis=1)
        use = np.flatnonzero(dist[np.arange(len(j)), j] < 1.6)
        if len(use) < 6:
            continue
        source, target = x[use], x[j[use]]
        moment = (target - target.mean(axis=0)).T @ (source - source.mean(axis=0))
        r = closest_rotation(moment + np.eye(3)*10.)
        t = rigid(r, target.mean(axis=0) - r @ source.mean(axis=0))
        pose = align(a, b, t @ f.pose, 8)
        if pose is None:
            continue
        trial = at_pose(f.i, f.j, pose, indices, detail=False)
        if trial is None or trial.coverage < .65:
            continue
        fine = polish(trial, indices, iterations=12)
        if not _supported(fine):
            continue
        if best is None or fine.texture_score > best.texture_score:
            best = fine
    return best
