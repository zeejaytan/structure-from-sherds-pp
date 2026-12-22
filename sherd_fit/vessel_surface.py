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


def _edge_hits(p, q, triangles):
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
    if valid.any():
        i = np.argmax(valid)
        return (p[i] + d[i]*t[i]).tolist()
    return None


def _paired(left, right):
    for a, b in ((left, right), (right, left)):
        for i, j in ((0, 1), (1, 2), (2, 0)):
            p = _edge_hits(a[:, i], a[:, j], b)
            if p is not None:
                return p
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


def internal_crossings(groups, meshes):
    """Record small crossings at existing joins. Hold deeper open-scan conflicts."""
    warnings, hits = [], []
    for group in groups:
        bodies = [Surface(p.key, meshes[p.key], p.stats["closed"]) for p in group.parts]
        for a, b in combinations(bodies, 2):
            point = crossing(a, b)
            if point is None:
                continue
            names = dict(first=a.key, second=b.key, units=[group.key, group.key])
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
