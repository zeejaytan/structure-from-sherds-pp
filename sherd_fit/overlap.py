"""Post-fit overlap witness for a pair of closed, consistently wound scans.

A positive result gives a ball contained in both solids, with a radius in
millimetres. A failed search does not establish clearance. The same check
is used in the offline assembly benchmarks and for vessel maps.
"""

import numpy as np
from scipy.spatial import cKDTree

from .geometry import dot, unit


RADIUS = .35  # mm, the pre-existing reference diagnostic's threshold


def _clearance(tri, p):
    """Shortest distance even with collapsed triangles in the release."""
    a, b, c = tri.transpose(1, 0, 2)
    normal = np.cross(b-a, c-a)
    nn = dot(normal, normal)
    inside = nn > 1.e-25
    best = np.inf
    for left, right in ((a, b), (b, c), (c, a)):
        edge = right-left
        inside &= dot(np.cross(edge, p-left), normal) >= 0.
        fraction = np.clip(dot(p-left, edge) / np.maximum(dot(edge, edge), 1.e-30), 0., 1.)
        q = left + fraction[:, None]*edge - p
        best = min(best, np.min(dot(q, q)))
    if inside.any():
        height = dot((p-a)[inside], normal[inside])
        best = min(best, np.min(height**2 / nn[inside]))
    return float(np.sqrt(best))


def _depth(m, p):
    # Signed solid angle, summed in double precision. Also check the exact
    # closest triangle for this point, independently of the coarse screen.
    tri = m.v[m.f]
    a, b, c = unit(tri-p).transpose(1, 0, 2)
    w = np.arctan2(dot(a, np.cross(b, c)), 1+dot(a, b)+dot(b, c)+dot(c, a))
    return dict(winding=float(w.sum()/(2*np.pi)),
                distance=_clearance(tri, p))


def _coarse(mesh):
    points, normals, _ = mesh.sample(26000, seed=875329)
    return points, normals, cKDTree(points)


def _interior(a, b, depths=(2.4, 1.5, .8)):
    x, nx, _ = a
    y, ny, tree = b
    # Propose samples a little inside the first piece. The orientation
    # screen is cheap and imperfect. It never establishes a witness.
    d, _ = tree.query(x, distance_upper_bound=12.)
    keep = d < 12.
    x, nx = x[keep], nx[keep]
    for depth in depths:
        p = x - nx*depth
        d, k = tree.query(p)
        height = dot(y[k]-p, ny[k])
        if len(p):
            i = np.argmax(height)
            if height[i] > .25:
                yield min(height[i], depth), p[i]


def witness(left, right):
    a, x, ca = left
    b, y, cb = right
    if not (ca and cb):
        return {"status": "open or inconsistent"}
    # A common ball needs at least this span along each world axis.
    lo = np.maximum(a.v.min(axis=0), b.v.min(axis=0))
    hi = np.minimum(a.v.max(axis=0), b.v.max(axis=0))
    if np.any(hi-lo < 2*RADIUS):
        return {"status": "bounds"}
    depths = (2.4, 1.5, .8, .55, .4)
    proposals = [*_interior(x, y, depths), *_interior(y, x, depths)]
    best = None
    for _, p in proposals:
        if np.any(p < lo+RADIUS) or np.any(p > hi-RADIUS):
            continue
        hits = []
        radius = best["radius_mm"] if best else RADIUS
        for mesh in (a, b):
            hit = _depth(mesh, p)
            if abs(abs(hit["winding"])-1.) > .001 or hit["distance"] < radius:
                break
            hits.append(hit)
        if len(hits) == 2:
            best = dict(status="inside", point=p.tolist(), surfaces=hits,
                        radius_mm=min(h["distance"] for h in hits))
    return best or {"status": "no witness"}
