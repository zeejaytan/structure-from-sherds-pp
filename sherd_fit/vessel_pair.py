"""Test two intact sections together without changing any saved layout.

A pose omitted from a complete layout can be useful next to a pose from
another search. Compare positions only within one drawing at one size.
Do not mix placements when reporting stability or put them in a model.
"""

from functools import lru_cache
from itertools import product

import numpy as np

from .geometry import checked_pose, inverse, move
from .vessel_layout import Occupancy, compatible, competing, qualified
from .vessel_search import measure, quality
from .vessel_surface import PlacementChecks


# Per comparison. A triangle check can involve every scan in both sections.
MAX_SURFACE_TESTS = 64


def focus_sections(tray, population):
    """Select a pair before looking at the fit to the drawing."""
    choices = [g for g in tray.groups if g.key not in tray.held and g.eligible and len(g.parts) > 1]
    choices.sort(key=lambda g: (-g.area*population[g.key], -g.area, g.key))
    return choices[:2] if len(choices) >= 2 else []


def _candidates(index, group, searches, scale, tolerance):
    """Remeasure eligible proposals against the same guide sample index.

    Identical poses keep all their sources. A pair available in any one
    search must never be credited as a discovery across searches.
    """
    distinct = {}
    for number, search in enumerate(searches):
        for choice, row in enumerate(search[group.key]):
            if not compatible(row):
                continue
            pose = checked_pose(row["pose"], group.key)
            key = tuple(pose.ravel())
            if key not in distinct:
                sample = measure(index, scale, group, pose, tolerance)
                distinct[key] = dict(sample, sources=[])
            distinct[key]["sources"].append([number, choice])
    return [row for row in distinct.values() if compatible(row)]


def _ranked(a, b):
    lanes = {"same": [], "mixed": []}
    for (i, left), (j, right) in product(enumerate(a), enumerate(b)):
        together = {k for k, _ in left["sources"]} & {k for k, _ in right["sources"]}
        rank = (-min(left["weakest"], right["weakest"]),
                -min(left["support"], right["support"]),
                -(quality(left)+quality(right)), i, j)
        lanes["same" if together else "mixed"].append(rank)
    return {name: [(i, j) for *_, i, j in sorted(order)] for name, order in lanes.items()}


def _check_lane(order, groups, offers, occupied, checks):
    left, right = [g.key for g in groups]
    result = dict(count=len(order), wall_conflicts=0, surface_conflicts=0, tested=0,
                  status="exhausted", choice=None)
    for i, j in order:
        if competing(occupied(left, i), occupied(right, j)):
            result["wall_conflicts"] += 1
            continue
        if result["tested"] == MAX_SURFACE_TESTS:
            result["status"] = "limited"
            break
        result["tested"] += 1
        audit = checks.inspect({left: i, right: j})
        if audit["found"]:
            result["surface_conflicts"] += 1
            continue
        a, b = offers[left][i], offers[right][j]
        result.update(status="found", choice={left: a, right: b}, checks=audit,
                      all_members=qualified(a) and qualified(b))
        break
    return result


def _relative(groups, layouts):
    """Measure the second section with the first held still in each layout."""
    a, b = groups
    points = np.vstack([p.test.points for p in b.parts])
    values = []
    anchor = None
    for poses in layouts:
        if a.key not in poses or b.key not in poses:
            values.append(None)
            continue
        local = inverse(np.asarray(poses[a.key])) @ np.asarray(poses[b.key])
        placed = move(local, points)
        if anchor is None:
            anchor = placed
        values.append(float(np.sqrt(np.mean(np.sum((placed-anchor)**2, axis=1)))))
    return values


def share_guide(groups, meshes, searches, layouts, index, scale, tolerance):
    """Return two ranked alternatives. A finite search can be inconclusive."""
    if len(groups) != 2 or len(layouts) != len(searches):
        raise ValueError("need two sections and matching searches and layouts")
    offers = {g.key: _candidates(index, g, searches, scale, tolerance) for g in groups}
    by_key = {g.key: g for g in groups}
    checks = PlacementChecks(groups, meshes, offers)

    @lru_cache(maxsize=90)
    def occupied(key, i):
        return Occupancy.at(by_key[key], offers[key][i])

    result = dict(sections=list(offers), counts={k: len(v) for k, v in offers.items()},
                  relative_mm=_relative(groups, layouts), surface_limit=MAX_SURFACE_TESTS)
    for name, order in _ranked(*offers.values()).items():
        result[name] = _check_lane(order, groups, offers, occupied, checks)
    return result
