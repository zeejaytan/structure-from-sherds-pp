"""Bounded visual copies, never used for fitting or measurement.

Accumulate plane quadrics (Garland & Heckbert, 1997), then contract short
low-error edges in independent batches. The candidate lies on its own edge.
No edge can be introduced between different accessions. Keep open borders
fixed and refuse contractions which turn a triangle over.
"""

import numpy as np

from .geometry import Mesh, dot


def _cross(v, f):
    a, b, c = v[f].transpose(1, 0, 2)
    return np.cross(b-a, c-a)


def _compact(v, f, q=None):
    keep, remap = np.unique(f.ravel(), return_inverse=True)
    return v[keep], remap.reshape(f.shape).astype(np.int32), q[keep] if q is not None else None


def _planes(v, f):
    normal = _cross(v, f)
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    plane = np.column_stack((normal, -dot(normal, v[f[:, 0]])))
    q = np.empty((len(v), 4, 4))
    # Scatter just the ten distinct entries.
    for i in range(4):
        for j in range(i+1):
            value = plane[:, i]*plane[:, j]
            q[:, j, i] = q[:, i, j] = sum(np.bincount(k, value, minlength=len(v)) for k in f.T)
    return q


def _edges(n, faces):
    a, b, c = faces.astype(np.int64).T
    i = np.concatenate((a, b, c))
    j = np.concatenate((b, c, a))
    key, count = np.unique(np.minimum(i, j)*n+np.maximum(i, j), return_counts=True)
    return (key//n).astype(np.int32), (key % n).astype(np.int32), count


def _candidates(v, f, q):
    """Local minima among incident edges, with an exact two-neighbour check."""
    n = len(v)
    a, b, count = _edges(n, f)
    locked = np.zeros(n, bool)
    locked[a[count != 2]] = locked[b[count != 2]] = True
    active = ~(locked[a] | locked[b])
    i, j = a[active], b[active]
    if not len(i):
        return None
    # Minimise (x+t*d)' Q (x+t*d) subject to 0 <= t <= 1.
    x = np.column_stack((v[i], np.ones(len(i))))
    d = np.column_stack((v[j]-v[i], np.zeros(len(i))))
    quad = q[i]+q[j]
    qd = np.einsum("ijk,ik->ij", quad, d)
    den = dot(d, qd)
    t = np.divide(-dot(x, qd), den, out=np.full_like(den, .5), where=den > 1.e-14)
    x += np.clip(t, 0., 1.)[:, None]*d
    cost = np.maximum(0., dot(x, np.einsum("ijk,ik->ij", quad, x))) + .001*dot(d, d)
    # Deterministic ties, including regular planar grids.
    rank = np.empty(len(i), np.int32)
    rank[np.argsort(cost, kind="stable")] = np.arange(len(i))
    from scipy.sparse import csr_matrix
    adj = csr_matrix((np.ones(2*len(a), np.int8), (np.r_[a, b], np.r_[b, a])), shape=(n, n))
    # A cheap invalid edge must not keep winning every surrounding vote.
    # Try other neighbours on the same surface before accepting a sparse batch.
    for _ in range(24):
        pick = _independent(n, a, b, i, j, rank)
        if not len(pick):
            return None
        valid = _valid(v, f, adj, i[pick], j[pick], x[pick, :3])
        rank[pick[~valid]] = len(i)
        take = pick[valid]
        if len(take) >= max(1, n//45) or valid.all():
            break
    take = take[np.argsort(rank[take])]
    return i[take], j[take], x[take, :3]


def _independent(n, a, b, i, j, rank):
    best = np.full(n, len(i), np.int32)
    np.minimum.at(best, i, rank)
    np.minimum.at(best, j, rank)
    local = np.flatnonzero((rank < len(i)) & (rank == best[i]) & (rank == best[j]))
    # Avoid choosing two adjacent edges even when they share no endpoint.
    # This makes the face checks below independent of contraction order.
    start = np.full(n, len(i), np.int32)
    start[i[local]] = start[j[local]] = rank[local]
    near = start.copy()
    np.minimum.at(near, a, start[b])
    np.minimum.at(near, b, start[a])
    return local[(near[i[local]] == rank[local]) & (near[j[local]] == rank[local])]


def _valid(v, f, adj, a, b, xyz):
    # The two opposite vertices must be the only common neighbours. Do
    # not collapse a tetrahedron. A single degree-three vertex is common
    # in a scan and may collapse safely even if its neighbours are linked.
    left, right = adj[a], adj[b]
    valid = np.diff(left.multiply(right).indptr) == 2
    valid &= (np.diff(left.indptr) > 3) | (np.diff(right.indptr) > 3)
    # Reject a collapse in full if any surviving incident face would flip
    # or flatten. Each affected face belongs to at most one pair.
    owner = np.full(len(v), -1, np.int32)
    owner[a] = owner[b] = np.arange(len(a))
    affected = owner[f]
    keep = np.count_nonzero(affected >= 0, axis=1) == 1
    test = f[keep]
    shifted = v.copy()
    shifted[a] = shifted[b] = xyz
    before, after = _cross(v, test), _cross(shifted, test)
    bad = dot(before, after) <= 1.e-6*dot(before, before)
    valid[affected[keep][bad].max(axis=1)] = False
    return valid


def _contract(v, f, q, wanted):
    options = _candidates(v, f, q)
    if options is None or not len(options[0]):
        return None
    # Re-rank neighbours often. Accepting every local minimum in one
    # pass spends detail too quickly along rolled rims and thin edges.
    limit = min(wanted, max(1, int(len(options[0])*.35)))
    a, b, xyz = (item[:limit] for item in options)
    v[a] = xyz
    q[a] += q[b]
    link = np.arange(len(v), dtype=np.int32)
    link[b] = a
    f = link[f]
    i, j, k = f.T
    return _compact(v, f[(i != j) & (j != k) & (k != i)], q)


def reduce_mesh(mesh, target):
    """Reduce one scan in its own frame. Return the achieved count honestly."""
    if target < 4:
        raise ValueError("a display budget needs at least four triangles")
    if len(mesh.f) <= target:
        return Mesh(mesh.v.copy(), mesh.f.copy())
    # Exact duplicate coordinates are common at OBJ material breaks and
    # unindexed STL corners. No distance tolerance or hole filling.
    v, index = np.unique(mesh.v, axis=0, return_inverse=True)
    f = index.ravel()[mesh.f].astype(np.int32)
    normal = _cross(v, f)
    f = f[dot(normal, normal) > 0]
    if not len(f):
        raise ValueError("cannot display a scan with no measurable surface")
    v, f, _ = _compact(v, f)
    centre = v.mean(axis=0)
    v -= centre
    q = _planes(v, f)
    while len(f) > target+1:
        step = _contract(v, f, q, (len(f)-target)//2)
        if step is None:
            break
        v, f, q = step
    return Mesh(v+centre, f)


def triangle_budgets(pieces, budget=94000):
    """Allocate by physical area with a floor for small and narrow sherds."""
    if not pieces:
        return {}
    areas = np.array([p["area_mm2"] for p in pieces], float)
    if not np.isfinite(areas).all() or min(areas) <= 0:
        raise ValueError("missing measured scan area")
    shares = .65*areas/areas.sum()+.35/len(pieces)
    return {p["id"]: max(64, int(budget*s)) for p, s in zip(pieces, shares, strict=True)}
