"""Fit one rigid pose per sherd to all accepted joins simultaneously."""

import numpy as np
from scipy.spatial.transform import Rotation

from .geometry import dot, move, rigid, unit
from .lips import compare


def _rows(x, n):
    return np.column_stack((np.cross(x, n), n))


def _constraints(indices, fit, left, right):
    """Relative linear system about the group's common origin.

    A rotation dR acts on point x as dR cross x. Its displacement along
    n is therefore dR dot (x cross n). The two sherds get opposite updates.
    """
    a, b = indices[fit.i], indices[fit.j]
    e = a.edge.take(fit.a)
    f = b.edge.take(fit.b)
    x, y = move(left, e.p), move(right, f.p)
    nx = e.normal @ left[:3, :3].T
    ny = -f.normal @ right[:3, :3].T
    n = unit(nx + ny)
    centre = .5 * (x + y)
    w = unit(e.wall @ left[:3, :3].T)
    t = unit(np.cross(n, w))
    # Allow a little air between the scans. The actual amount lost in the
    # break is unknown. Never scale, trim or fill sherds to close a gap.
    flat = fit.face_score >= 3
    separation = np.clip(fit.gap, .06, .72 if flat else .22)
    err = y - x
    # Evaluate the two lip continuations at the *current* relative pose.
    from .geometry import inverse
    lx, ly, lnx, lny, usable = compare(a, b, fit.a, fit.b, inverse(left) @ right)
    lp = move(left, (lx + ly)[usable] * .5)
    ln = unit(lnx + lny)[usable] @ left[:3, :3].T
    ld = (ly - lx)[usable] @ left[:3, :3].T
    # Weak tangential ties resist sliding along nearly straight cuts. Huber
    # weights retain long-baseline constraints even across a drifting loop.
    mat = np.vstack((_rows(centre, n), _rows(centre, t), _rows(centre, w),
                     _rows(lp, ln)))
    diff = np.concatenate((dot(err, n) - separation, dot(err, t), dot(err, w),
                           dot(ld, ln)))
    weights = [.24, .028, .02, 3.2] if flat else [1., .08, .11, .59]
    weight = np.repeat(weights, [len(x), len(x), len(x), len(lp)])
    weight *= np.minimum(1., .26 / np.maximum(abs(diff), .01))
    hess = (mat.T * weight) @ mat
    rhs = (mat.T * weight) @ diff
    # Normal alignment contributes only to the rotational block.
    for first, second, strength in ((nx, ny, 2.),
                                    (lnx[usable] @ left[:3, :3].T,
                                     lny[usable] @ left[:3, :3].T, .75)):
        direct = unit(first + second)
        robust = strength / (1 + dot(first-second, first-second)*25.)
        hess[:3, :3] += np.eye(3)*robust.sum() - (direct.T*robust) @ direct
        rhs[:3] += robust @ np.cross(first, second)
    return hess, rhs


def refine(group, indices, iterations=12):
    # Hold one sherd fixed to remove the six unconstrained motions of the
    # pot. Estimate increments about the group, never the scanner origin.
    anchor = max(group.poses, key=lambda i: indices[i].scan.area)
    origin = move(group.poses[anchor], indices[anchor].edge.p.mean(axis=0))
    shift = rigid(np.eye(3), -origin)
    poses = {i: shift @ pose for i, pose in group.poses.items()}
    free = sorted(i for i in poses if i != anchor)
    blocks = {i: slice(6*k, 6*k+6) for k, i in enumerate(free)}
    for _ in range(iterations):
        h = np.eye(6*len(free)) * .001
        v = np.zeros(len(h))
        for f in group.joins:
            b, c = _constraints(indices, f, poses[f.i], poses[f.j])
            weight = np.clip(f.score/10, .3, 1)
            for i, sign in ((f.i, 1), (f.j, -1)):
                if i == anchor:
                    continue
                h[blocks[i], blocks[i]] += b * weight
                v[blocks[i]] += sign * c * weight
                other = f.j if i == f.i else f.i
                if other != anchor:
                    h[blocks[i], blocks[other]] -= b * weight
        step = np.linalg.solve(h, v)
        for i in free:
            r = step[blocks[i]]
            inc = Rotation.from_rotvec(r[:3]).as_matrix()
            poses[i] = rigid(inc, r[3:]) @ poses[i]
        if np.max(abs(step)) < .0005:
            break
    for i in poses:
        poses[i][:3, 3] += origin
    group.poses = poses
