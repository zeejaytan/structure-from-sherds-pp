"""Propose poses for pieces without two traceable vessel walls.

This is an optional last pass for sharply broken, nearly planar faces.
An outline can start a search, never authorise a join. The actual test
is against the entire seated group, including its other sherds.
"""

from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from .geometry import inverse, move, rigid, unit


@dataclass
class Patch:
    frame: np.ndarray
    points: np.ndarray
    area: float
    span: np.ndarray


def _segments(p, normal):
    x = unit(np.cross(np.eye(3)[abs(normal).argmin()], normal))
    xy = p @ np.column_stack((x, np.cross(normal, x)))
    ij = np.floor((xy-xy.min(axis=0))/1.05).astype(int)
    size = ij.max(axis=0)+1
    if size.max() > 720:
        return
    mask = np.zeros(size, bool)
    mask[tuple(ij.T)] = True
    labels, _ = ndimage.label(mask, structure=np.ones((3, 3), bool))
    keys = labels[tuple(ij.T)]
    for k in np.flatnonzero(np.bincount(keys) >= 30):
        yield np.flatnonzero(keys == k)


def _has_border(index, patch, pitch):
    # Look around the outline for a transition from the plane to another
    # surface. This suppresses patches sampled from a continuous curved wall.
    p, s = patch.points, index.scan
    xy = (p-patch.frame[:3, 3]) @ patch.frame[:3, :2] / np.maximum(patch.span, .5)
    theta = np.arange(32)*np.pi/16
    extreme = (xy @ np.stack((np.cos(theta), np.sin(theta)))).argmax(axis=0)
    d, k = index.surface.query(p[extreme], k=int(np.clip(12/pitch**2, 3, 250)),
                               distance_upper_bound=2.1)
    dot = s.normals[k.clip(0, len(s.surface)-1)] @ patch.frame[:3, 2]
    border = (d < 2.1) & (dot < .86) & (dot > -.85)
    return (border.sum(axis=1) >= 3).mean() >= .36


def _outline(p, normal, weight):
    values, axes = np.linalg.eigh(np.cov(p.T))
    if values[1] < .4 or values[0] > .35**2:
        return
    z = axes[:, 0] * np.sign(axes[:, 0] @ normal)
    if z @ normal < .985:
        return
    x = axes[:, 2]
    r = np.column_stack((x, np.cross(z, x), z))
    c = p.mean(axis=0)
    lo, hi = np.percentile((p-c) @ r[:, :2], [.7, 99.3], axis=0)
    c += r[:, :2] @ ((lo+hi)*.5)
    return Patch(rigid(r, c), p, len(p)*weight, hi-lo)


def extract(index):
    """Detect parallel, dense regions. Keep distinct islands on a plane."""
    s = index.scan
    p, n = s.surface, s.normals
    step = max(1, len(n)//60000)
    ns = n[::step]
    tree = cKDTree(ns)
    probe = ns[::max(1, len(ns)//4600)]
    support = tree.query_ball_point(probe, .015, return_length=True)
    weight = s.area/len(n)
    out = []
    for _ in range(24):
        k = np.argmax(support)
        if support[k] < max(20, 6/(weight*step)):
            break
        m = probe[k]
        support[probe @ m > .995] = 0
        z = unit(ns[tree.query_ball_point(m, .02)].mean(axis=0))
        sel = n @ z > .972
        cloud = p[sel]
        projection = cloud @ z
        flat = n[sel] @ z > .99975
        use = np.ones(len(cloud), bool)
        for _ in range(4):
            ids = np.flatnonzero(use & flat)
            if len(ids)*weight < 6:
                break
            bins = np.rint(projection[ids]/.32).astype(np.int64)
            heights, counts = np.unique(bins, return_counts=True)
            if counts.max()*weight < 4:
                break
            h = .32*heights[counts.argmax()]
            current = use & (abs(projection-h) < .83)
            use[current] = False
            for part in _segments(cloud[current], z):
                if len(part)*weight < 15 or flat[current][part].sum()*weight < 5:
                    continue
                patch = _outline(cloud[current][part], z, weight)
                if patch and _has_border(index, patch, np.sqrt(weight)):
                    out.append(patch)
    return sorted(out, key=lambda a: -a.area)


def exposed(i, group, patches, indices):
    if not patches:
        return []
    clouds = [move(group.poses[i], a.points[::max(1, len(a.points)//64)]) for a in patches]
    p = np.concatenate(clouds)
    blocked = np.zeros(len(p), bool)
    for j, t in group.poses.items():
        if j != i:
            d, _ = indices[j].surface.query(move(inverse(t), p), distance_upper_bound=1.75)
            blocked |= d < 1.75
    chunks = np.split(blocked, np.cumsum(list(map(len, clouds)))[:-1])
    return [a for a, mask in zip(patches, chunks) if mask.mean() < .5]


def seeds(loose, fixed):
    """Both directions of the long axis are possible on each footprint."""
    if not loose or not fixed:
        return []
    x = np.asarray([a.span for a in loose])[:, None, :]
    y = np.asarray([a.span for _, a in fixed])[None, :, :]
    dx = np.abs(x-y)
    ok = (dx < 3+np.minimum(x, y)*[.22, .20]).all(axis=2)
    ratio = np.asarray([a.area for a in loose])[:, None] / [a.area for _, a in fixed]
    i, j = np.nonzero(ok & (ratio > .46) & (ratio < 2.2))
    if not len(i):
        return []
    shape = np.log(ratio[i, j])**2 + .5*((dx[i, j]/(1+.08*x[i, 0]))**2).sum(axis=1)
    area = np.array([loose[k].area for k in i])
    order = np.argsort(shape / np.maximum(1., area/45))[:120]
    left = np.array([fixed[k][0] for k in j[order]])
    right = np.array([inverse(loose[k].frame) for k in i[order]])
    return np.concatenate([left @ rigid(np.diag([s, -s, -1]), [0., 0., .58]) @ right
                           for s in [1, -1]])
