"""Check wall changes of direction within a rigid section.

A plane has two opposite normal directions. If two measured normals are
more than twice the angular tolerance apart, even after reversing one,
they cannot both agree with that plane. Edges, damage, and bad joins can
also cause such turns. This is a diagnostic on existing layouts, never a
new join or a claim that a model is the surviving vessel.
"""

import numpy as np

from .geometry import dot
from .vessel import combine
from .vessel_search import ReferenceIndex, wall_readings, MAX_ANGLE_DEG


DRAWS = 65536
MIN_MM = 20.
ANGLE_DEG = MAX_ANGLE_DEG*2


def _pairs(group):
    """Area-weighted pair draws, reused across sizes and placements."""
    parts = [p for p in group.parts if len(p.test) and p.area > 0.]
    if not parts or group.area <= 0.:
        return None
    cloud = combine([p.test for p in parts])
    w = np.hstack([np.full(len(p.test), p.area/len(p.test)/group.area) for p in parts])
    rng = np.random.default_rng(28490)
    a, b = rng.choice(len(w), size=(2, DRAWS), p=w)
    separation = np.linalg.norm(cloud.points[a]-cloud.points[b], axis=1)
    cosine = np.abs(dot(cloud.normals[a], cloud.normals[b]))
    use = (separation >= MIN_MM) & (cosine < np.cos(np.deg2rad(ANGLE_DEG)))
    return cloud, a[use], b[use]


def turn_agreement(a, b, passes, merit):
    """Retain the existing count and weight a pair by its weaker endpoint."""
    both = passes[a] & passes[b]
    return both, float(np.minimum(merit[a[both]], merit[b[both]]).sum())


def direction_check(groups, vessel, trials, tolerance):
    """Keep every position fixed. Count support for both ends of each pair.

    Weight each section by its measured skin area and the fraction of its
    pairs that turn. Unplaced and held sections remain in the denominator.
    The measurements are repeated draws, not independent observations.
    """
    samples = {}
    population = {}
    for group in groups:
        row = _pairs(group)
        count = len(row[1]) if row else 0
        population[group.key] = count
        if count:
            samples[group.key] = (*row, group.area)
    total = sum(len(a)*weight for _, a, _, weight in samples.values())
    area = sum(g.area for g in groups)
    index = ReferenceIndex(vessel) if total else None
    results = []
    for trial in trials:
        values = np.zeros(4)
        by_section = {}
        for key, i in trial["selected"].items():
            if key not in samples:
                continue
            cloud, a, b, weight = samples[key]
            pose = np.asarray(trial["offers"][key][i]["pose"])
            _, hit, near, flagged, merit = wall_readings(
                index, trial["scale"], cloud.transformed(pose), tolerance)
            both, score = turn_agreement(a, b, hit, merit)
            n = int(both.sum())
            outside = int((both & ~flagged[a] & ~flagged[b]).sum())
            close = int((near[a] & near[b]).sum())
            values += weight*np.array([n, outside, close, score])
            by_section[key] = dict(agrees=n, unmarked=outside, close=close, share=float(weight*n/total))
        ratios = (values/total).tolist() if total else [None]*4
        results.append(dict(fraction=ratios[0], unmarked=ratios[1], close=ratios[2],
                            score=ratios[3], sections=by_section))
    preferred, comparable = None, []
    if total and any(r["score"] for r in results):
        preferred = max(range(len(trials)), key=lambda i: (results[i]["score"], trials[i]["objective"],
                                                            -abs(trials[i]["scale"]-1.)))
        comparable = [t["scale"] for i, t in enumerate(trials) if i != preferred
                      and results[i]["score"] >= .95*results[preferred]["score"]]
    summary = dict(preferred=preferred, comparable=comparable, min_mm=MIN_MM, angle_deg=ANGLE_DEG,
                   draws=DRAWS, population=population, prevalence=float(total/max(area*DRAWS, 1.)))
    return summary, results
