"""Find probable repeated scans before they can compete for two openings.

The error here is deviation over the entire rigidly aligned surface, in
both directions. A matching edge, a shared vessel profile or matching
dimensions alone are insufficient.
"""

from dataclasses import dataclass
from itertools import permutations, product

import numpy as np
from scipy.spatial.transform import Rotation

from .geometry import dot, inverse, move, rigid


@dataclass(frozen=True)
class Repeat:
    retained: int
    withheld: int
    normal_p95: float
    distance_p95: float
    identical: bool


def _frame(scan):
    points = scan.surface
    centre = np.mean(points, axis=0)
    values, vectors = np.linalg.eigh(np.cov(points.T))
    vectors[:, 2] = np.cross(vectors[:, 0], vectors[:, 1])
    return np.sqrt(np.maximum(0., values)), rigid(vectors.T, -vectors.T @ centre)


def _refine(a, b, pose):
    x, n = a.scan.surface, a.scan.normals
    y = b.scan.surface[::max(1, len(b.scan.surface)//5000)]
    for _ in range(14):
        p = move(pose, y)
        _, j = a.surface.query(p)
        c = p.mean(axis=0)
        mat = np.column_stack((np.cross(p-c, n[j]), n[j]))
        err = dot(x[j]-p, n[j])
        w = 1/(1+(err/.4)**2)
        delta = np.linalg.solve((mat.T*w) @ mat + np.eye(6)*1.e-6, (mat.T*w) @ err)
        rot = Rotation.from_rotvec(delta[:3]).as_matrix()
        pose = rigid(rot, delta[3:]+c-rot @ c) @ pose
        if np.linalg.norm(delta) < .0001:
            break
    return pose


def _residuals(a, b, pose):
    p = move(pose, b.scan.surface)
    d, k = a.surface.query(p)
    normal = a.scan.normals[k]
    h = np.abs(dot(p - a.scan.surface[k], normal))
    alignment = dot(b.scan.normals @ pose[:3, :3].T, normal)
    return np.array([np.percentile(h, 95), np.percentile(d, 95),
                     np.percentile(h, 99), np.mean(alignment < .8)])


def _match(a, b, fa, fb):
    first, left = fa
    second, right = fb
    tolerance = np.maximum(.18, .022*first)
    if np.any(abs(first-second) > tolerance):
        return None
    # Try proper signed permutations to tolerate nearly equal principal
    # dimensions. An inside-out reflection is never a valid placement.
    best, initial = np.inf, None
    for axes in permutations(range(3)):
        if np.any(abs(first-second[list(axes)]) > tolerance):
            continue
        for sign in product((-1, 1), repeat=3):
            r = np.eye(3)[list(axes)] * np.array(sign)[:, None]
            if np.linalg.det(r) < 0:
                continue
            t = inverse(left) @ rigid(r, np.zeros(3)) @ right
            d, _ = a.surface.query(move(t, b.scan.surface[:1600]), distance_upper_bound=1.5)
            cost = np.mean(np.minimum(d, 1.5))
            if cost < best:
                best, initial = cost, t
    if best > .70:
        return None
    t = _refine(a, b, initial)
    errors = np.maximum(_residuals(a, b, t), _residuals(b, a, inverse(t)))
    if np.all(errors <= [.12, .60, .24, .08]):
        return float(errors[0]), float(errors[1])
    return None


def detect(pieces, indices, active, distinct=()):
    """Keep the finer tessellation and record the alternative. The user
    may override this by setting a scan aside or confirming separate items.
    """
    frames = {i: _frame(indices[i].scan) for i in active}
    order = sorted(active, key=lambda i: (-pieces[i].faces / pieces[i].area,
                                          pieces[i].digest))
    keep, repeats = [], []
    for i in order:
        for j in keep:
            if (min(i, j), max(i, j)) in distinct:
                continue
            exact = pieces[i].digest == pieces[j].digest
            if abs(pieces[i].area / pieces[j].area - 1.) > .025:
                continue
            bounds = (0., 0.) if exact else _match(indices[j], indices[i], frames[j], frames[i])
            if bounds is not None:
                repeats.append(Repeat(j, i, *bounds, exact))
                break
        else:
            keep.append(i)
    return sorted(keep), repeats
