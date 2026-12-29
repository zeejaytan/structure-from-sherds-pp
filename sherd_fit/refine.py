"""Fit one rigid pose per sherd to all accepted joins simultaneously."""

import numpy as np
from scipy.spatial.transform import Rotation

from .geometry import dot, move, rigid, unit
from .lips import compare


def _rows(x, n):
    return np.column_stack((np.cross(x, n), n))


def _constraints(indices, fit, left, right, common=None):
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
    if common is not None:
        separation = common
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
    if common is not None:
        weights = [1., .035, .06, 1.1]
    weight = np.repeat(weights, [len(x), len(x), len(x), len(lp)])
    weight *= np.minimum(1., .26 / np.maximum(abs(diff), .01))
    hess = (mat.T * weight) @ mat
    rhs = (mat.T * weight) @ diff
    # Normal alignment contributes only to the rotational block.
    face, wall = (2., .75) if common is None else (1.2, 1.8)
    for first, second, strength in ((nx, ny, face),
                                    (lnx[usable] @ left[:3, :3].T,
                                     lny[usable] @ left[:3, :3].T, wall)):
        direct = unit(first + second)
        robust = strength / (1 + dot(first-second, first-second)*25.)
        hess[:3, :3] += np.eye(3)*robust.sum() - (direct.T*robust) @ direct
        rhs[:3] += robust @ np.cross(first, second)
    # Only the first block measures separation across the actual break.
    # A joint estimate uses the other sherds to constrain rotation about
    # a narrow contact, where losing clay can mimic a turn of the fragment.
    c = weight[:len(x)]
    return hess, rhs, mat[:len(x)].T @ c, c.sum(), c @ diff[:len(x)]


def refine(group, indices, iterations=12, estimate_gap=False, *, fixed=()):
    # Hold one sherd fixed to remove the six unconstrained motions of the
    # pot. Estimate increments about the group, never the scanner origin.
    if fixed:
        free = sorted(group.poses.keys() - set(fixed))
        if not free:
            return
        centre = free[0]
    else:
        centre = max(group.poses, key=lambda i: indices[i].scan.area)
        free = sorted(i for i in group.poses if i != centre)
    origin = move(group.poses[centre], indices[centre].edge.p.mean(axis=0))
    shift = rigid(np.eye(3), -origin)
    poses = {i: shift @ pose for i, pose in group.poses.items()}
    blocks = {i: slice(6*k, 6*k+6) for k, i in enumerate(free)}
    common = .12 if estimate_gap else None
    for _ in range(iterations):
        h = np.eye(6*len(free)+int(estimate_gap)) * .001
        v = np.zeros(len(h))
        for f in group.joins:
            b, c, cross, mass, residual = _constraints(indices, f, poses[f.i], poses[f.j], common)
            weight = np.clip(f.score/10, .3, 1)
            if estimate_gap:
                # Weak prior for almost parallel faces. Never infer loss
                # as a material property or change the actual mesh.
                h[-1, -1] += mass * weight * 1.002
                v[-1] += (residual + mass*.002*(.12-common))*weight
            for i, sign in ((f.i, 1), (f.j, -1)):
                if i not in blocks:
                    continue
                h[blocks[i], blocks[i]] += b * weight
                v[blocks[i]] += sign * c * weight
                if estimate_gap:
                    h[blocks[i], -1] += sign * cross * weight
                    h[-1, blocks[i]] += sign * cross * weight
                other = f.j if i == f.i else f.i
                if other in blocks:
                    h[blocks[i], blocks[other]] -= b * weight
        step = np.linalg.solve(h, v)
        if estimate_gap:
            adj = np.clip(common + step[-1], .05, .60) - common
            if abs(step[-1] - adj) > 1.e-6:
                step[:-1] = np.linalg.solve(h[:-1, :-1], v[:-1]-h[:-1, -1]*adj)
                step[-1] = adj
            common += adj
        for i in free:
            r = step[blocks[i]]
            inc = Rotation.from_rotvec(r[:3]).as_matrix()
            poses[i] = rigid(inc, r[3:]) @ poses[i]
        if np.max(abs(step)) < .0005:
            break
    for i in poses:
        if i in fixed:
            poses[i] = group.poses[i]
        else:
            poses[i][:3, 3] += origin
    group.poses = poses
