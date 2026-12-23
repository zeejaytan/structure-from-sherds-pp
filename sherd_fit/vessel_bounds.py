"""Conditional material limits for scans that can have open or folded surfaces.

Assume every physical boundary point lies within d mm of a measured triangle.
The independent whole-hull test in vessel_clay makes a different assumption.
These budgets affect neither placement nor ranking.
"""

from math import fsum, isfinite, pi

import numpy as np
from scipy.spatial import ConvexHull, QhullError


MARGINS = (0., .1, .25, .5, .75, 1., 1.5, 2.)
BANDS = 128


def _area(points, d):
    """Area of a planar convex hull enlarged by a disc of radius d."""
    if not len(points):
        return 0.
    try:
        hull = ConvexHull(points)
    except QhullError:
        # Collinear, tiny or ill-conditioned. A padded rectangle also
        # contains the full offset, even if a line or a single point remains.
        a, b = np.ptp(points, axis=0)
        return (a+2*d)*(b+2*d)
    # In two dimensions SciPy reports area as volume, perimeter as area.
    return hull.volume + d*hull.area + pi*d*d


def _bands(p, a, b, d, count):
    """Enclose all parallel sections in a band using one padded projection.

    A line in a section through any interior point ends on the boundary in
    that same section. Its endpoints project into the padded convex polygon.
    So does the whole segment. This argument needs no triangle orientation.
    """
    x, y, z = p[:, 0], a[:, 0], b[:, 0]
    cuts = np.linspace(x[0]-d, x[-1]+d, count+1)
    # A band may contain points within d of a triangle outside it. Clip to
    # the enlarged band. Retain all vertices AND the edge-plane intersections.
    lefts, rights = cuts[:-1]-d-1.e-9, cuts[1:]+d+1.e-9
    starts = np.searchsorted(x, lefts)
    stops = np.searchsorted(x, rights, side="right")
    areas = []
    for start, stop, lo, hi in zip(starts, stops, lefts, rights, strict=True):
        pieces = [p[start:stop, 1:]]
        for plane in (lo, hi):
            hit = np.flatnonzero((y < plane) & (plane < z))
            if len(hit):
                f = ((plane-y[hit])/(z[hit]-y[hit]))[:, None]
                pieces.append((1.-f)*a[hit, 1:] + f*b[hit, 1:])
        areas.append(_area(np.vstack(pieces), d))
    return fsum(h*area for h, area in zip(np.diff(cuts), areas, strict=True))


def boundary_limits(mesh, margins=MARGINS, count=BANDS):
    """Each axis gives a valid upper limit. Keep the tightest for each distance."""
    vertices, index = np.unique(mesh.v, axis=0, return_inverse=True)
    if len(vertices) < 4:
        return None
    faces = index.reshape(-1)[mesh.f]
    edges = np.vstack([faces[:, pair] for pair in ((0, 1), (1, 2), (2, 0))])
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    axes = np.linalg.eigh(np.cov(vertices.T))[1][:, ::-1].T
    if np.linalg.det(axes) < 0:
        axes[2] *= -1
    p = (vertices-vertices.mean(axis=0)) @ axes.T
    answers = []
    for k in range(3):
        v = np.roll(p, -k, axis=1)
        i, j = edges.T
        increasing = v[i, 0] < v[j, 0]
        a, b = v[np.where(increasing, i, j)], v[np.where(increasing, j, i)]
        ascending = v[np.argsort(v[:, 0])]
        answers.append([_bands(ascending, a, b, d, count) for d in margins])
    limits = np.min(answers, axis=0)
    if not all(isfinite(v) and v > 0. for v in limits):
        return None
    # Changing the domain moves the bands. An upper limit valid for a larger
    # margin also holds for any smaller one, even when cuts happen to move.
    return np.minimum.accumulate(limits[::-1])[::-1].tolist()
