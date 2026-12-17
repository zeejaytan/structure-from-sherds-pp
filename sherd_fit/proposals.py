"""Turn section votes into a small set of pairwise rigid poses."""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .geometry import dot, rigid
from .signatures import votes


@dataclass
class Proposal:
    i: int
    j: int
    pose: np.ndarray
    votes: int
    span: float
    quality: float


def closest_rotation(m):
    u, _, v = np.linalg.svd(m)
    if np.linalg.det(u @ v) < 0:
        u[:, -1] *= -1
    return u @ v


def _modes(i, j, edges, ai, bj, r, d, *, revisit=False):
    # Compare maps by how far they move both sherd centres and by rotation
    # on a 25 mm lever. Translations alone depend on the scanner's origin.
    a, b = edges[i], edges[j]
    x, y = a.p[ai], b.p[bj]
    ca, cb = a.p.mean(axis=0), b.p.mean(axis=0)
    pa = x - ca
    pb = y - cb
    forward = pa - np.einsum("ijk,ik->ij", r, pb)
    reverse = pb - np.einsum("ikj,ik->ij", r, pa)
    location = np.column_stack((r.reshape(-1, 9) * 12, .48 * forward, .48 * reverse))
    # A vote found in both directions or at two scales is still one vote.
    # Bound the neighbourhood search on repetitive rims.
    limit = 3.6
    tree = cKDTree(location)
    counts = tree.query_ball_point(location, limit, return_length=True)
    ranking = counts / (1 + .08*d*d)
    # Four convincing offsets on a repetitive rim can hide a shorter
    # contact elsewhere on the same pair. Reuse the existing votes for
    # loose sherds, with a higher minimum for lower-ranked hypotheses.
    for rank in range(12 if revisit else 4):
        k = int(ranking.argmax())
        if ranking[k] <= 0 or counts[k] < 4:
            break
        dist2 = np.sum((location - location[k])**2, axis=1)
        group = np.flatnonzero(dist2 <= limit**2)
        ranking[dist2 <= (2 * limit)**2] = 0
        support = min(len(np.unique(ai[group])), len(np.unique(bj[group])))
        if support < (6 if rank >= 4 else 3):
            continue
        w = 1 / (1 + .08*d[group]**2 + dist2[group] / limit**2)
        w /= w.sum()
        rotation = closest_rotation(np.einsum("i,ijk->jk", w, r[group]))
        t = w @ x[group] - rotation @ (w @ y[group])
        spread = np.linalg.norm(x[group] - (w @ x[group]), axis=1)
        span = float(2 * np.percentile(spread, 90))
        if rank >= 4 and span < 5.:
            continue
        quality = support * min(1., span/12.) / (1 + .08 * np.min(d[group])**2)
        yield Proposal(i, j, rigid(rotation, t), support, span, float(quality))


def propose(edges, workers=1, radii=(8., 15.), neighbors=12, *, loose=()):
    n = len(edges)
    stacks = [s for radius in radii for s in votes(edges, radius, workers, neighbors)
              if len(s.i)]
    if not stacks:
        return []
    keys = np.concatenate([s.i * n + s.j for s in stacks])
    order = np.argsort(keys, kind="stable")
    fields = [np.concatenate([getattr(s, name) for s in stacks])[order]
              for name in ("a", "b", "r", "distance")]
    cuts = np.r_[0, 1 + np.flatnonzero(np.diff(keys[order])), len(order)]
    del stacks
    result = []
    for start, end in zip(cuts, cuts[1:]):
        if end - start < 4:
            continue
        i, j = divmod(int(keys[order[start]]), n)
        result.extend(_modes(i, j, edges, *(x[start:end] for x in fields),
                             revisit=i in loose or j in loose))
    return sorted(result, key=lambda p: -p.quality)
