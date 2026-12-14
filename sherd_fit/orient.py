"""Choose a useful display frame *after* assembly. This rotates a whole
group rigidly and has no say in membership or relative placement.
"""

import numpy as np
from .geometry import dot, move, rigid, unit


def _axis(p, n):
    # Infinitesimal rotation about u through c has tangent
    # u cross p + c cross u. On a surface of revolution this is perpendicular
    # to the surface normal. Downweight breaks, feet and handles.
    span = np.sqrt(np.mean(dot(p, p)))
    q = p / span
    design = np.column_stack((np.cross(q, n), n))
    weight = np.ones(len(q))
    for _ in range(8):
        values, vectors = np.linalg.eigh((design.T * weight) @ design)
        candidate = vectors[:, 0]
        scale = np.linalg.norm(candidate[:3])
        if scale < .25:
            break
        u = candidate[:3] / scale
        c = np.cross(u, candidate[3:]/scale)
        tangent = unit(np.cross(u, q-c))
        err = np.abs(dot(n, tangent))
        weight = 1 / (1 + (err/.075)**2)
    if scale >= .25 and np.mean(err < .12) > .6 and np.linalg.norm(c) < 2.8:
        return u, c*span
    # Flat, badly worn or very incomplete group. Prefer its broadest view.
    values, vectors = np.linalg.eigh(q.T @ q)
    return vectors[:, 0 if values[1] - values[0] > values[2] - values[1] else 2], np.zeros(3)


def upright(group, indices):
    points, normals = [], []
    for i, pose in group.poses.items():
        s = indices[i].scan
        n = min(len(s.surface), max(250, int(s.area*.2)))
        points.append(move(pose, s.surface[:n]))
        normals.append(s.normals[:n] @ pose[:3, :3].T)
    p, n = np.concatenate(points), np.concatenate(normals)
    centre = p.mean(axis=0)
    z, origin = _axis(p-centre, n)
    q = p - centre - origin
    h = q @ z
    planar = q - h[:, None]*z
    radius = np.linalg.norm(planar, axis=1)
    # A broad flat patch facing along the axis suggests a base. An open
    # edge usually occupies a narrow ring instead. Both tests are heuristic.
    lo, hi = np.percentile(h, [.2, 99.8])
    horizontal = np.abs(n @ z) > .94

    def base(mask):
        return (np.sum(mask & horizontal)
                + 2*np.sum(mask & (radius < np.percentile(radius, 15))))

    if base(h > hi - .15*(hi-lo)) > base(h < lo + .15*(hi-lo)):
        z = -z
    x = np.linalg.eigh(planar.T @ planar)[1][:, -1]
    y = unit(np.cross(z, x))
    x = np.cross(y, z)
    r = np.vstack((x, y, z))
    bounds = p @ r.T
    display = rigid(r, -.5*(bounds.max(axis=0) + bounds.min(axis=0)))
    group.poses = {i: display @ pose for i, pose in group.poses.items()}
