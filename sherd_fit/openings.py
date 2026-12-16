"""Revisit unconfirmed poses against whole groups.

A short worn break that is inconclusive alone can locate a sherd when
two other breaks also line up. Test both the vacant space and the contact
with *different* neighbours before allowing such a placement.
"""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .assembly import Group, compatible, permitted
from .contact import at_pose
from .geometry import dot, inverse, move
from .validation import settle, usable


class Boundary:
    """A cheap screen in the common group frame, prior to full validation."""

    def __init__(self, group, indices):
        self.group = group
        parts = [(i, t, indices[i].scan) for i, t in group.poses.items()]
        self.p = np.concatenate([move(t, s.edge.p) for _, t, s in parts])
        self.n = np.concatenate([s.edge.normal @ t[:3, :3].T for _, t, s in parts])
        self.ids = np.concatenate([np.full(len(s.edge), i) for i, _, s in parts])
        self.tree = cKDTree(self.p)
        self.core = np.concatenate([move(t, s.core) for _, t, s in parts])
        self.inside = cKDTree(self.core)

    def near(self, other, motion):
        d, k = self.tree.query(move(motion, other.p), distance_upper_bound=1.4)
        use = np.flatnonzero(d < 1.4)
        if len(use) < 18:
            return []
        ok = dot(self.n[k[use]], other.n[use] @ motion[:3, :3].T) < -.87
        use = use[ok]
        pairs, count = np.unique(np.column_stack((self.ids[k[use]], other.ids[use])),
                                 axis=0, return_counts=True)
        pairs = pairs[count >= 6]
        if len(pairs) < 2:
            return []
        d, _ = self.inside.query(move(motion, other.core[::7]), distance_upper_bound=1.1)
        return [] if (d < 1.1).sum() > 8 else pairs


@dataclass
class Option:
    score: float
    a: Boundary
    b: Boundary
    motion: np.ndarray
    joins: list


def _cross(a, b, motion, indices):
    fits = []
    for i, j in a.near(b, motion):
        i, j = int(i), int(j)
        pose = inverse(a.group.poses[i]) @ motion @ b.group.poses[j]
        f = at_pose(i, j, pose, indices) if i < j else at_pose(j, i, inverse(pose), indices)
        if usable(f) and f.coverage >= .78 and f.length >= 5.3 and f.wall_step < .40:
            fits.append(f)
    return fits


def _strength(fits):
    # Require multiple distinct contact patches. Reward distinctive fracture
    # relief, or very smooth continuation of both walls over longer cuts.
    rough = [f for f in fits if f.agreement > .46 and f.variation > .075
             and f.roughness < .32 and f.tilt < .29 and f.wall_step < .34]
    fine = [f for f in fits if f.texture_score >= 2.5 or f.relief_score >= 3.]
    smooth = [f for f in fits if f.wall_score >= 5 and f.wall_step < .085]
    best = 0.
    if len(rough) >= 2 and sum(f.length for f in rough) >= 24:
        if len(rough) >= 3 or len(fine) >= 1:
            best = sum(f.agreement*f.length/(1 + f.roughness*4) for f in rough)
    if len(fine) >= 2:
        best = max(best, sum(f.score for f in fine))
    if len(smooth) >= 2 and sum(f.wall_score for f in smooth) >= 22:
        best = max(best, sum(f.wall_score for f in smooth)*.5)
    return best


def _rank(a, b, candidates, indices):
    options = []
    seen = []
    centre = b.p.mean(axis=0)
    for f in candidates:
        # Assemble only in a temporary common frame until the whole
        # placement, including every other sherd, has passed the tests.
        if f.i in a.group.poses:
            t = a.group.poses[f.i] @ f.pose @ inverse(b.group.poses[f.j])
        else:
            t = a.group.poses[f.j] @ inverse(f.pose) @ inverse(b.group.poses[f.i])
        sample = np.r_[move(t, centre), t[:3, :3].ravel()*12]
        if seen and np.min(np.linalg.norm(np.array(seen) - sample, axis=1)) < 1.:
            continue
        seen.append(sample)
        cross = _cross(a, b, t, indices)
        value = _strength(cross)
        if value > 0 and compatible(a.group, b.group, t, indices):
            options.append(Option(value, a, b, t, cross))
    return options


def complete(groups, fits, indices, apart=()):
    active = {i: g for g in groups for i in g.poses}
    active.update((i, Group({i: np.eye(4)}, [])) for i in range(len(indices)) if i not in active)
    seeds = [f for f in sorted(fits, key=lambda f: -f.score)
             if f.length >= 6 and f.score >= .42 and f.coverage >= .76 and f.wall_step < .5]
    # Only reconsider pairs involving a changed component after each round.
    changed = set(active)
    while changed:
        buckets = defaultdict(list)
        edges = {}
        for f in seeds:
            a, b = active[f.i], active[f.j]
            if a is b or len(a.poses) + len(b.poses) < 3:
                continue
            i, j = min(a.poses), min(b.poses)
            if i not in changed and j not in changed:
                continue
            if (len(a.poses), i) < (len(b.poses), j):
                a, b, i, j = b, a, j, i
            if not permitted(a, b, apart):
                continue
            buckets[i, j].append(f)
        options = []
        for (i, j), offers in buckets.items():
            for k in (i, j):
                if k not in edges:
                    edges[k] = Boundary(active[k], indices)
            options.extend(_rank(edges[i], edges[j], offers, indices))
        changed = set()
        for option in sorted(options, key=lambda o: -o.score):
            a, b = option.a.group, option.b.group
            if changed.intersection(a.poses) or changed.intersection(b.poses):
                continue
            poses = {**a.poses, **{i: option.motion @ t for i, t in b.poses.items()}}
            candidate = Group(poses, a.joins + b.joins + option.joins)
            result = settle(candidate, indices)
            if len(result) != 1 or len(result[0].poses) < len(poses):
                continue
            surviving = [f for f in result[0].joins if (f.i in a.poses) != (f.j in a.poses)]
            if _strength(surviving) == 0:
                continue
            changed.update(poses)
            for i in poses:
                active[i] = result[0]
    result = {id(g): g for g in active.values() if len(g.poses) > 1}
    return sorted(result.values(), key=lambda g: (-len(g.poses), min(g.poses)))
