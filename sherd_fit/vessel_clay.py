"""A necessary volume check, independent of every proposed placement.

A convex hull contains the scan's triangles and also the empty space
across hollows. Summing per-piece hull volumes is deliberately generous.
It only bounds the *physical* pieces if the scans cover their full extents.
"""

from math import fsum, isfinite

import numpy as np
from scipy.spatial import ConvexHull, QhullError

from .vessel_bounds import BANDS, MARGINS


def enclosure(points):
    """Use the unperturbed coordinates. Flat/degenerate scans give no bound."""
    if len(points) < 4:
        return None
    # Subtract the local centre before computing a volume. The scanner's
    # coordinate origin may be far away from the object.
    local = points - points.mean(axis=0)
    try:
        value = float(ConvexHull(local).volume)
    except QhullError:
        return None
    return value if isfinite(value) and value > 0. else None


def _exceeds(volume, limit):
    # Treat numerical ties as unresolved, including unit conversion.
    return volume > limit + 1.e-8*max(volume, limit, 1.)


def clay_check(meshes, reference, trials, pieces=None):
    """Keep all active scans, including loose and held ones, exactly once.

    This screen cannot increase or decrease the score. An open guide
    has no reliable solid volume. One unbounded scan makes the whole
    comparison unavailable, rather than silently reducing the inventory.
    """
    per_piece = {k: enclosure(m.v) for k, m in meshes.items()}
    missing = [k for k, v in per_piece.items() if v is None]
    limit = fsum(per_piece.values()) if per_piece and not missing else None
    volume = reference["volume_mm3"]
    usable = bool(reference["closed"] and reference.get("self_crossing_mm") is None
                  and isfinite(volume) and volume > 0.)
    bands = []
    if limit is not None and pieces is not None and all(
            pieces[k].get("boundary_limits_mm3") is not None for k in per_piece):
        for index, d in enumerate(MARGINS):
            value = fsum(pieces[k]["boundary_limits_mm3"][index] for k in per_piece)
            bands.append(dict(margin_mm=d, upper_mm3=value))
    rows = []
    for trial in trials:
        v = trial["volume_mm3"]
        excess = None
        if limit is not None and usable:
            excess = _exceeds(v, limit)
        crosses = [_exceeds(v, entry["upper_mm3"]) if usable else None for entry in bands]
        rows.append(dict(scale=trial["scale"], exceeds_enclosures=excess, exceeds_bands=crosses))
    return dict(hulls_mm3=per_piece, unavailable=missing, total_mm3=limit, bands=BANDS, margins=bands,
                guide_usable=usable, sizes=rows)
