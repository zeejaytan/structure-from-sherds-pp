"""Rigid size checks before consulting any position on a drawing.

The distance between any two measured tips survives a rigid motion. It
can rule out an exact shell, even for incomplete scans. Missing areas of
either mesh, an extra handle, scan spikes or a wrong join matter here.
No result in this module enters the search.
"""

from heapq import heappop, heappush
from itertools import count
from math import sqrt

import numpy as np
from scipy.spatial.distance import cdist


class _Box:
    def __init__(self, points, ids):
        self.ids = ids
        v = points[ids]
        self.low = v.min(axis=0)
        self.high = v.max(axis=0)
        span = self.high - self.low
        self.axis = int(span.argmax())
        self.width = span[self.axis]
        self.children = None

    def split(self, points):
        if self.children is None:
            a = points[self.ids, self.axis]
            # A median split also bounds the depth for highly uneven clouds.
            n = len(a)//2
            order = np.argpartition(a, n)
            self.children = (_Box(points, self.ids[order[:n]]),
                             _Box(points, self.ids[order[n:]]))
        return self.children

    def upper_squared(self, other):
        gaps = np.maximum(self.high-other.low, other.high-self.low)
        return float(gaps @ gaps)


def diameter(vertices, budget=4096):
    """Return a measured vertex pair and a conservative 3D diameter ceiling.

    The diameter of triangles is attained at vertices by convexity. Search
    box pairs in decreasing order of their maximum possible separation.
    Unresolved pairs keep their upper bound even on a very large round mesh.
    No random sampling, hull accuracy or face orientation is required.
    """
    v = np.asarray(vertices, dtype=float)
    if v.ndim != 2 or v.shape[1] != 3 or not len(v) or not np.all(np.isfinite(v)):
        raise ValueError("expected finite 3D vertices")
    root = _Box(v, np.arange(len(v)))
    start = int(v[:, root.axis].argmin())
    best, pair = -1., (0, 0)
    for _ in range(4):
        # A real pair gives a lower bound, irrespective of how it was found.
        d = v - v[start]
        lengths = np.einsum("ij,ij->i", d, d)
        end = int(lengths.argmax())
        if lengths[end] <= best:
            break
        best, pair, start = float(lengths[end]), (start, end), end
    centre = (v[pair[0]] + v[pair[1]])*.5
    d = v - centre
    sphere = 4.*float(np.einsum("ij,ij->i", d, d).max())
    pending = []
    sequence = count()

    def push(a, b):
        hi = min(sphere, a.upper_squared(b))
        if hi > best:
            heappush(pending, (-hi, next(sequence), a, b))

    push(root, root)
    for _ in range(budget):
        if not pending or -pending[0][0] <= best:
            break
        _, _, a, b = heappop(pending)
        if len(a.ids)*len(b.ids) <= 8192:
            values = cdist(v[a.ids], v[b.ids], "sqeuclidean")
            i, j = np.unravel_index(values.argmax(), values.shape)
            if values[i, j] > best:
                best, pair = float(values[i, j]), (int(a.ids[i]), int(b.ids[j]))
        elif a is b:
            left, right = a.split(v)
            push(left, left)
            push(left, right)
            push(right, right)
        else:
            if len(a.ids) == 1 or (len(b.ids) > 1 and a.width < b.width):
                a, b = b, a
            for child in a.split(v):
                push(child, b)
    largest = max(best, -pending[0][0]) if pending else best
    return dict(measured_mm=sqrt(best), upper_mm=sqrt(largest), vertices=list(pair))


def span_check(tray, vessel):
    """Measure scans first, then allow joined sections except those on hold."""
    scans = {}
    for k, mesh in tray.meshes.items():
        witness = diameter(mesh.v)
        scans[k] = dict(id=k, members=[k], tips=[k, k], **witness)
    joined = {}
    for group in tray.groups:
        if group.key in tray.held or len(group.parts) < 2:
            continue
        members = [p.key for p in group.parts]
        points = [tray.meshes[k].v for k in members]
        stops = np.cumsum([len(q) for q in points])
        witness = diameter(np.vstack(points))
        tips = [members[i] for i in np.searchsorted(stops, witness["vertices"], side="right")]
        joined[group.key] = dict(id=group.key, members=members, tips=tips, **witness)
    single = max(scans.values(), key=lambda x: x["measured_mm"])
    strongest = max([single, *joined.values()], key=lambda x: x["measured_mm"])
    return dict(guide=diameter(vessel.mesh.v), single=single["id"], strongest=strongest["id"],
                measurements={**scans, **joined}, held=sorted(tray.held))


def span_columns(report, scale):
    info = report["span"]
    upper = info["guide"]["upper_mm"]*scale
    result = [upper]
    for k in ("single", "strongest"):
        row = info["measurements"][info[k]]
        value = row["measured_mm"]
        result.extend([row["id"], value, value > upper+1.e-8*max(1., upper, value)])
    return result
