"""Choose one reference size and a non-competing set of rigid placements.

The objective is supported *observed* area. Reference area is never a
target. A missing floor or wall does not incur a cost. Interior conflicts
in a rigid unit put that unit on hold, without silently breaking a join.
"""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix
from scipy.spatial import cKDTree

from .geometry import dot, move
from .overlap import _coarse, witness
from .vessel import combine, sample_vessel
from .vessel_search import MAX_ANGLE_DEG, compatible, quality
from .vessel_surface import PlacementChecks


@dataclass
class Occupancy:
    points: np.ndarray
    clearance: np.ndarray
    tree: cKDTree
    low: np.ndarray
    high: np.ndarray

    @classmethod
    def at(cls, group, row):
        pose = np.asarray(row["pose"])
        middle = move(pose, np.vstack([part.core for part in group.parts]))
        radii = np.hstack([p.clearance for p in group.parts])
        return cls(middle, radii, cKDTree(middle), (middle-radii[:, None]).min(axis=0),
                   (middle+radii[:, None]).max(axis=0))


def competing(a, b):
    """Keep two units from claiming the same wall. A screen, not a proof."""
    if (a.low > b.high).any() or (b.low > a.high).any():
        return False
    if len(b.points) < len(a.points):
        a, b = b, a
    use = np.all((a.points >= b.low-a.clearance[:, None])
                 & (a.points <= b.high+a.clearance[:, None]), axis=1)
    if not use.any():
        return False
    d, i = b.tree.query(a.points[use])
    return np.count_nonzero(d < b.clearance[i]+a.clearance[use]) >= 3


def packing(group_ids, benefit, incompatible):
    """Maximum-weight independent set with a finite time limit.

    A deterministic feasible solution is retained if HiGHS times out.
    The reported status distinguishes a bound from a proven optimum on
    this finite list. Neither is a claim about all possible movements.
    """
    if not benefit:
        return [], "empty"
    same = defaultdict(list)
    for i, key in enumerate(group_ids):
        same[key].append(i)
    rows = [*same.values(), *sorted(incompatible)]
    r = np.repeat(np.arange(len(rows)), [len(x) for x in rows])
    j = np.concatenate(rows)
    matrix = coo_matrix((np.ones(len(j)), (r, j)), shape=(len(rows), len(benefit))).tocsc()
    solution = milp(-np.asarray(benefit), integrality=np.ones(len(benefit)),
                    bounds=Bounds(0., 1.), constraints=LinearConstraint(matrix, 0., 1.),
                    options={"time_limit": 3., "mip_rel_gap": 0.})
    if solution.x is not None and np.all(matrix @ (solution.x > .5) <= 1.):
        return np.flatnonzero(solution.x > .5).tolist(), ("optimal" if solution.success else "limited")
    chosen = []
    taken = set()
    for i in np.argsort(-np.array(benefit), kind="stable"):
        if group_ids[i] in taken or (i, i) in incompatible:
            continue
        if not any((min(i, j), max(i, j)) in incompatible for j in chosen):
            chosen.append(int(i))
            taken.add(group_ids[i])
    return chosen, "greedy"


def paired_witnesses(placed, cross_only):
    """Use the same closed-mesh test as the assembly benchmark.

    Each item has a scan, its rigid unit, the final mesh and a closure flag.
    The last two counts make it explicit when a test could not be made.
    """
    coarse = {}
    bounds = {i: (m.v.min(0), m.v.max(0)) for i, _, m, closed in placed if closed}
    hits, skipped, checked = [], 0, 0
    for (i, a, left, ca), (j, b, right, cb) in combinations(placed, 2):
        if (a != b) != cross_only:
            continue
        if not (ca and cb):
            skipped += 1
            continue
        checked += 1
        if np.any(bounds[i][1] < bounds[j][0]) or np.any(bounds[j][1] < bounds[i][0]):
            continue
        if i not in coarse:
            coarse[i] = _coarse(left)
        if j not in coarse:
            coarse[j] = _coarse(right)
        hit = witness((left, coarse[i], True), (right, coarse[j], True))
        if hit["status"] == "inside":
            hits.append(dict(first=i, second=j, units=[a, b], **hit))
    return dict(found=hits, tested=checked, skipped=skipped)


def qualified(row):
    """A display rule. Never convert a support fraction into confidence."""
    return row["support"] >= 2./3. and row["weakest"] >= .5


def candidates(groups, offers, held):
    unit_ids, occupancy, alternatives, benefit = [], [], [], []
    for g in groups:
        if g.key in held:
            continue
        count = 0
        for i, r in enumerate(offers[g.key]):
            if not compatible(r):
                continue
            unit_ids.append(g.key)
            alternatives.append(i)
            occupancy.append(Occupancy.at(g, r))
            benefit.append(g.area*quality(r))
            count += 1
            if count == 9:
                break
    conflict = set()
    for i, j in combinations(range(len(unit_ids)), 2):
        if unit_ids[i] != unit_ids[j] and competing(occupancy[i], occupancy[j]):
            conflict.add((i, j))
    return unit_ids, alternatives, benefit, conflict


def separate_fit(ids, benefit, total):
    """Best eligible benefit per section, before requiring shared space.

    Use exactly the weighted candidates considered by the layout solver.
    Held or unsupported sections have no candidates but still contribute
    to the denominator. The poses here cannot be exported together.
    """
    by_section = {}
    for key, value in zip(ids, benefit, strict=True):
        by_section[key] = max(by_section.get(key, 0.), value)
    return sum(by_section.values()) / max(1., total)


def place(groups, offers, held, meshes):
    """Select a layout. Exclude demonstrated cross-unit overlaps and refit."""
    ids, alternatives, benefit, conflict = candidates(groups, offers, held)
    screens = len(conflict)
    vetoes = []
    checks = PlacementChecks(groups, meshes, offers)
    for attempt in range(12):
        included, status = packing(ids, benefit, conflict)
        chosen = {ids[i]: alternatives[i] for i in included}
        picked = {ids[i]: i for i in included}
        test = checks.inspect(chosen)
        if not test["found"]:
            break
        for hit in test["found"]:
            a, b = sorted(picked[k] for k in hit["units"])
            vetoes.append(dict(choices=[alternatives[picked[k]] for k in hit["units"]], **hit))
            conflict.add((a, b))
    else:
        # A bounded fallback on the last finite set. Keep each accepted
        # choice fixed, rejecting any weaker conflicting member of the set.
        kept = []
        for i in sorted(included, key=lambda x: -benefit[x]):
            if all(tuple(sorted((i, j))) not in conflict for j in kept):
                kept.append(i)
        included = kept
        chosen = {ids[i]: alternatives[i] for i in included}
        test = checks.inspect(chosen)
        status = "filtered"
    if test["found"]:
        raise RuntimeError("could not resolve conflicting positions. No model was exported")
    total = sum(g.area for g in groups)
    return dict(selected=chosen, separate_fit=separate_fit(ids, benefit, total),
                optimisation=status, screens=screens,
                overlap=test, vetoes=vetoes, objective=sum(benefit[i] for i in included)/max(total, 1.))


def footprint_samples(vessel):
    """A shared draw on the whole guide, including any reconstructed areas."""
    return sample_vessel(vessel, 75000, 80565)


def footprint_owners(reference, scale, groups, poses, tolerance):
    """Nearest wall matching distance and orientation, or zero for no match.

    The index of a sherd must be stable when a group is omitted. Reuse
    the same sample order and nearest-point rule as the single map.
    """
    skin, owners = [], []
    index = 0
    for group in groups:
        for part in group.parts:
            index += 1
            if group.key in poses and len(part.train):
                skin.append(part.train.transformed(np.asarray(poses[group.key])))
                owners.append(np.full(len(part.train), index, np.int32))
    if not skin:
        return np.zeros(len(reference), np.int32)
    surface = combine(skin)
    d, k = cKDTree(surface.points).query(reference.points*scale)
    mask = (d <= tolerance) & (dot(reference.normals, surface.normals[k]) >= np.cos(np.deg2rad(MAX_ANGLE_DEG)))
    return np.where(mask, np.concatenate(owners)[k], 0)


def footprint(vessel, scale, groups, offers, selected, tolerance):
    """One count per reference sample. Nothing is filled across a gap."""
    reference, face = footprint_samples(vessel)
    poses = {key: offers[key][i]["pose"] for key, i in selected.items()}
    mask = footprint_owners(reference, scale, groups, poses, tolerance) != 0
    guessed = vessel.flagged[face]
    return dict(fraction=float(mask.mean()), close_to_guesses=float((mask & guessed).mean()),
                samples=len(mask), covered=int(mask.sum()))


def outcome(key, offers, layout, held):
    poses = offers[key]
    if key in held:
        return "overlap"
    if not poses:
        return "insufficient"
    if key not in layout["selected"]:
        return "competing" if any(compatible(r) for r in poses) else "weak"
    selected = layout["selected"][key]
    value = quality(poses[selected])
    same = set(poses[selected]["nearby"]) | {selected}
    if any(compatible(x) and quality(x) >= value-.06 for i, x in enumerate(poses) if i not in same):
        return "ambiguous"
    return "proposed"
