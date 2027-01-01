"""Fit an axis to surface samples. The display step uses it to rotate an
entire group rigidly. Its fallback directions are only for display.
"""

import numpy as np
from scipy.spatial import cKDTree
from .geometry import dot, move, rigid, unit


def fitted_axis(p, n):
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
        # A cylinder admits both rotation around the axis and translation
        # along it. The first eigenvector alone may be pure translation.
        # Among the two null directions choose the strongest rotation.
        zero = 1.e-10*values[-1]
        if values[1] <= zero < values[2]:
            basis = vectors[:, :2]
            _, turn = np.linalg.eigh(basis[:3].T @ basis[:3])
            candidate = basis @ turn[:, -1]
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
    return None


def _axis(p, n):
    result = fitted_axis(p, n)
    if result is not None:
        return result
    # Flat, badly worn or very incomplete group. Prefer its broadest view.
    q = p / np.sqrt(np.mean(dot(p, p)))
    values, vectors = np.linalg.eigh(q.T @ q)
    return vectors[:, 0 if values[1] - values[0] > values[2] - values[1] else 2], np.zeros(3)


def _support_plane(p, n, axis, origin):
    # A nearly spherical belly is compatible with many rotation axes. Look
    # for a concentrated plane (typically the base) before using a handle
    # or a spout as an accidental axis. Reject isolated flat fracture faces.
    # On a partial bowl a broad flat fracture can outvote a missing
    # foot. Preserve an axis supported by most of the surviving wall.
    tangent = unit(np.cross(axis, p-origin))
    if np.mean(abs(dot(n, tangent)) < .12) > .72:
        return axis
    normals = np.vstack((n, -n))
    tree = cKDTree(normals)
    sample = n[::max(1, len(n)//1800)]
    counts = tree.query_ball_point(sample, .095, return_length=True)
    peak = np.argmax(counts)
    if counts[peak] < .022*len(n):
        return axis
    plane = unit(normals[tree.query_ball_point(sample[peak], .095)].mean(axis=0))
    if abs(plane @ axis) > .99:
        return axis
    h = p @ plane
    hits = np.abs(n @ plane) > .991
    hist = np.histogram(h[hits], bins=np.linspace(h.min(), h.max(), 101))[0]
    if hist.max() >= .012*len(n) and (hist.argmax() < 18 or hist.argmax() >= 82):
        return plane
    return axis


def surfaces(group, indices):
    points, normals = [], []
    for i, pose in group.poses.items():
        s = indices[i].scan
        n = min(len(s.surface), max(500, int(s.area*.25)))
        points.append(move(pose, s.surface[:n]))
        normals.append(s.normals[:n] @ pose[:3, :3].T)
    return np.concatenate(points), np.concatenate(normals)


def upright(group, indices):
    p, n = surfaces(group, indices)
    centre = p.mean(axis=0)
    z, origin = _axis(p-centre, n)
    z = _support_plane(p-centre, n, z, origin)
    q = p - centre - origin
    h = q @ z
    planar = q - h[:, None]*z
    radius = np.linalg.norm(planar, axis=1)
    # A broad flat patch facing along the axis suggests a base. An open
    # edge usually occupies a narrow ring instead. Both tests are heuristic.
    lo, hi = np.percentile(h, [.2, 99.8])
    horizontal = np.abs(n @ z) > .96
    flat = np.abs(n @ z) > .992
    spread = np.percentile(radius, 94)

    def base(mask):
        # For shallow dishes a rim is usually much wider than the foot.
        # On tall vessels a neck can be narrower than the base.
        if hi-lo < .70*spread:
            return -np.median(radius[mask])
        return (np.sum(mask & horizontal) + 4*np.sum(mask & flat)
                + .8*np.sum(mask & (radius < .24*spread)))

    flip = base(h > hi - .15*(hi-lo)) > base(h < lo + .15*(hi-lo))
    ends = [radius[h < lo + .045*(hi-lo)], radius[h > hi - .045*(hi-lo)]]
    if hi-lo < 1.6*spread and min(map(len, ends)) > 30:
        # Sparse feet give less support than a broad flat rim. On a
        # squat vessel, look for a terminal ring at the widest point.
        widths = [np.median(end) for end in ends]
        if max(widths) > .91*spread and max(widths) > 1.18*min(widths):
            flip = widths[0] > widths[1]
    elif hi-lo > 2.*spread:
        # A missing foot can leave the lip of a bottle as the only flat
        # surface. Prefer a small terminal ring as its neck in this case.
        if min(map(len, ends)) > 30:
            widths = [np.percentile(end, 85) for end in ends]
            if min(widths) < .36*spread and max(widths) > .48*spread:
                flip = widths[0] < widths[1]
            elif np.mean(flat & ((h < lo+.15*(hi-lo)) | (h > hi-.15*(hi-lo)))) < .005:
                # A broken bottle can have lost almost its entire base.
                # Compare bands behind the ends to find a sustained neck,
                # even when its flared mouth is as wide as the other end.
                bands = [radius[(d > .05*(hi-lo)) & (d < .25*(hi-lo))]
                         for d in (h-lo, hi-h)]
                if min(map(len, bands)) > .025*len(p):
                    widths = [np.median(band) for band in bands]
                    if min(widths) < .60*spread and max(widths) > 1.4*min(widths):
                        flip = widths[0] < widths[1]
    if flip:
        z = -z
    x = np.linalg.eigh(planar.T @ planar)[1][:, -1]
    y = unit(np.cross(z, x))
    x = np.cross(y, z)
    r = np.vstack((x, y, z))
    bounds = p @ r.T
    display = rigid(r, -.5*(bounds.max(axis=0) + bounds.min(axis=0)))
    group.poses = {i: display @ pose for i, pose in group.poses.items()}
    return display
