"""Physical conflicts in a vessel layout, including incomplete scan surfaces.

A proper crossing requires a segment interior to pass through a triangle
interior. This test works for open scans as well. Tangencies, coplanar
contact and vertex-on-edge degeneracies are deliberately inconclusive.
"""

from functools import cached_property
from itertools import combinations

import numpy as np
from scipy.spatial import cKDTree

from .geometry import Mesh, dot, move
from .overlap import RADIUS, _coarse, _depth, _interior, witness


class Surface:
    """World-space scan with lazily computed bounds and samples."""

    def __init__(self, key, mesh, closed):
        self.key = key
        self.mesh = mesh
        self.closed = closed
        self.low, self.high = mesh.v.min(0), mesh.v.max(0)

    @cached_property
    def coarse(self):
        return _coarse(self.mesh)

    @cached_property
    def limits(self):
        a, b, c = self.mesh.v[self.mesh.f].transpose(1, 0, 2)
        return np.minimum(a, np.minimum(b, c)), np.maximum(a, np.maximum(b, c))

    def inside(self, low, high):
        left, right = self.limits
        # Most non-overlapping triangles are outside in the first dimension.
        mask = (right[:, 0] >= low[0]) & (left[:, 0] <= high[0])
        for i in (1, 2):
            mask &= (right[:, i] >= low[i]) & (left[:, i] <= high[i])
        return self.mesh.v[self.mesh.f[mask]]


def _exact_hit(edge, triangle):
    """Confirm a candidate with exact signs on the stored floating point vertices.

    Doubles have power-of-two denominators, so a common integer scale preserves
    every sign. Cramer's rule needs no division for the strict interior tests.
    """
    def diff(a, b):
        return tuple(x-y for x, y in zip(a, b))

    def det(a, b, c):
        return (a[0]*(b[1]*c[2] - b[2]*c[1]) - a[1]*(b[0]*c[2] - b[2]*c[0])
                + a[2]*(b[0]*c[1] - b[1]*c[0]))

    rows = [[float(x).as_integer_ratio() for x in v] for v in (*triangle, *edge)]
    scale = max(d for row in rows for _, d in row)
    a, b, c, p, q = [tuple(n*(scale//d) for n, d in row) for row in rows]
    direction, e, f, h = diff(q, p), diff(b, a), diff(c, a), diff(a, p)
    den = det(direction, e, f)
    if not den:
        return False
    t = det(h, e, f)
    u = -det(direction, h, f)
    v = -det(direction, e, h)
    if den < 0:
        den, t, u, v = -den, -t, -u, -v
    return 0 < t < den and u > 0 and v > 0 and u + v < den


def _edge_hits(p, q, triangles, confirm=False):
    """Barycentric segment/triangle test for a batch of corresponding pairs."""
    a, b, c = triangles.transpose(1, 0, 2)
    d, u, v = q-p, b-a, c-a
    h = np.cross(d, v)
    det = dot(u, h)
    valid = np.abs(det) > 1.e-10
    if not valid.any():
        return None
    inv = 1./np.where(valid, det, 1.)
    s = p-a
    r = np.cross(s, u)
    x, y, t = dot(s, h)*inv, dot(d, r)*inv, dot(v, r)*inv
    eps = 1.e-7
    valid &= (x > eps) & (y > eps) & (x+y < 1.-eps) & (t > eps) & (t < 1.-eps)
    for i in np.flatnonzero(valid):
        if not confirm or _exact_hit((p[i], q[i]), triangles[i]):
            return (p[i] + d[i]*t[i]).tolist()
    return None


def _paired(left, right, confirm=False):
    for a, b in ((left, right), (right, left)):
        for i, j in ((0, 1), (1, 2), (2, 0)):
            p = _edge_hits(a[:, i], a[:, j], b, confirm)
            if p is not None:
                return p
    return None


def self_crossing(mesh):
    """Find one strict piercing within a scan or guide, in its own mm frame.

    Bounding balls cover the triangles, including very unequal face sizes.
    Query larger faces against smaller buckets. Within a bucket each pair is
    tested only once. A shared edge or vertex alone is not a piercing.
    """
    triangles = mesh.v[mesh.f]
    centres = triangles.mean(axis=1)
    radii = np.linalg.norm(triangles-centres[:, None, :], axis=2).max(axis=1)
    lo, hi = triangles.min(axis=1), triangles.max(axis=1)
    levels = np.ceil(np.log2(np.maximum(radii, .1))).astype(int)
    for level in np.unique(levels):
        ids = np.flatnonzero(levels == level)
        tree = cKDTree(centres[ids])
        larger = np.flatnonzero(levels >= level)
        for start in range(0, len(larger), 2048):
            block = larger[start:start+2048]
            lengths = tree.query_ball_point(centres[block], radii[block] + 2.**level, return_length=True)
            # Keep peak memory bounded on unusually dense or coincident meshes.
            step = max(1, 200000//max(1, int(lengths.max())))
            for offset in range(0, len(block), step):
                ix = block[offset:offset+step]
                counts = lengths[offset:offset+step]
                if not counts.sum():
                    continue
                near = tree.query_ball_point(centres[ix], radii[ix] + 2.**level)
                i = np.repeat(ix, counts)
                j = ids[np.concatenate([v for v in near if v])]
                mask = (levels[i] > level) | (i < j)
                for k in range(3):
                    mask &= (hi[i, k] >= lo[j, k]) & (lo[i, k] <= hi[j, k])
                i, j = i[mask], j[mask]
                for n in range(0, len(i), 12000):
                    hit = _paired(triangles[i[n:n+12000]], triangles[j[n:n+12000]], confirm=True)
                    if hit is not None:
                        return hit
    return None


def crossing(first, second):
    """Find a proper crossing without forming a full triangle product.

    Bounding spheres are conservative. Radius buckets stop a single large
    triangle from forcing all other triangles into the same query.
    """
    lo = np.maximum(first.low, second.low)
    hi = np.minimum(first.high, second.high)
    if (lo > hi).any():
        return None
    left, right = first.inside(lo, hi), second.inside(lo, hi)
    if not len(left) or not len(right):
        return None
    if len(right) < len(left):
        left, right = right, left
    a, b = left.mean(1), right.mean(1)
    ra = np.linalg.norm(left-a[:, None, :], axis=2).max(1)
    rb = np.linalg.norm(right-b[:, None, :], axis=2).max(1)
    levels = np.ceil(np.log2(np.maximum(rb, .1))).astype(int)
    for level in np.unique(levels):
        ids = np.flatnonzero(levels == level)
        tree = cKDTree(b[ids])
        # Limit candidate pairs even on extremely dense, near-identical surfaces.
        chunk = max(1, min(512, 250000//len(ids)))
        for start in range(0, len(a), chunk):
            stop = min(len(a), start+chunk)
            neighbours = tree.query_ball_point(a[start:stop], ra[start:stop]+2.**level)
            lengths = np.fromiter((len(t) for t in neighbours), int)
            if not lengths.sum():
                continue
            i = start+np.repeat(np.arange(len(neighbours)), lengths)
            j = ids[np.concatenate([t for t in neighbours if t])]
            for n in range(0, len(i), 12000):
                hit = _paired(left[i[n:n+12000]], right[j[n:n+12000]])
                if hit is not None:
                    return hit
    return None


def conflicts(a, b):
    """Across independently placed sections even open-surface crossings veto."""
    if (a.low > b.high).any() or (b.low > a.high).any():
        return None
    point = crossing(a, b)
    if point is not None:
        return dict(status="crossing", point=point)
    if a.closed and b.closed:
        common = witness((a.mesh, a.coarse, True), (b.mesh, b.coarse, True))
        if common["status"] == "inside":
            return common
    return None


def _suspect(a, b):
    """A review screen, never a contained ball claim on an open mesh."""
    depths = (3., 2., 1.3, .75, .45)
    proposals = [*_interior(a.coarse, b.coarse, depths), *_interior(b.coarse, a.coarse, depths)]
    best = None
    for _, p in proposals:
        minimum = best["clearance_mm"] if best else RADIUS
        values = []
        for surface in (a, b):
            sample = _depth(surface.mesh, p)
            if abs(abs(sample["winding"])-1.) > .005 or sample["distance"] < minimum:
                break
            values.append(sample)
        if len(values) == 2:
            best = dict(status="suspected", point=p.tolist(), surfaces=values,
                        clearance_mm=min(v["distance"] for v in values))
    return best


def internal_crossings(placed):
    """Record small crossings at existing joins. Hold deeper open-scan conflicts."""
    warnings, hits = [], []
    groups = {}
    for key, group, mesh, closed in placed:
        groups.setdefault(group, []).append(Surface(key, mesh, closed))
    for group, bodies in groups.items():
        for a, b in combinations(bodies, 2):
            point = crossing(a, b)
            if point is None:
                continue
            names = dict(first=a.key, second=b.key, units=[group, group])
            hits.append(dict(point=point, **names))
            if not (a.closed and b.closed):
                note = _suspect(a, b)
                if note:
                    warnings.append(dict(**names, **note))
    return hits, warnings


class PlacementChecks:
    """Cache pair decisions while the discrete solver tries alternatives."""

    def __init__(self, groups, meshes, offers):
        self.groups = {g.key: g for g in groups}
        self.meshes = meshes
        self.offers = offers
        self.decisions = {}
        self.active = {}

    def _bodies(self, key, index):
        choice = (key, index)
        if choice not in self.active:
            transform = np.asarray(self.offers[key][index]["pose"])
            bodies = []
            for part in self.groups[key].parts:
                mesh = self.meshes[part.key]
                moved = Mesh(move(transform, mesh.v), mesh.f)
                bodies.append(Surface(part.key, moved, part.stats["closed"]))
            self.active[choice] = bodies
        return self.active[choice]

    def compare(self, first, second):
        pair = (first, second)
        if pair not in self.decisions:
            self.decisions[pair] = None
            for a in self._bodies(*first):
                for b in self._bodies(*second):
                    hit = conflicts(a, b)
                    if hit is not None:
                        self.decisions[pair] = dict(first=a.key, second=b.key,
                                                    units=[first[0], second[0]], **hit)
                        return self.decisions[pair]
        return self.decisions[pair]

    def inspect(self, chosen):
        # Keep memory bounded by the current layout, not the proposal list.
        self.active = {k: value for k, value in self.active.items() if chosen.get(k[0]) == k[1]}
        hits = []
        closed, pairs = 0, 0
        for left, right in combinations(sorted(chosen.items()), 2):
            a, b = self.groups[left[0]].parts, self.groups[right[0]].parts
            pairs += len(a)*len(b)
            closed += sum(p.stats["closed"] for p in a)*sum(p.stats["closed"] for p in b)
            result = self.compare(left, right)
            if result:
                hits.append(result)
        return dict(found=hits, tested=closed, skipped=pairs-closed, surface_pairs=pairs)
