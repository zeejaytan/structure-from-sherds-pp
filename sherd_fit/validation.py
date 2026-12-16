"""Validate contacts on the actual set of output poses.

A pair's individually best fit is only a hypothesis. The constraints that
move its neighbours can open it, close it or cause a collision away from it.
"""

from itertools import combinations

import numpy as np

from .assembly import Group
from .contact import FaceContact, at_pose, clashes
from .geometry import inverse
from .refine import refine


def keyed(f):
    return (min(f.i, f.j), max(f.i, f.j))


def usable(f):
    if isinstance(f, FaceContact):
        return f.verified
    return bool(f and f.length >= 3.8 and f.clash <= 8
                and f.coverage >= .66 and -.45 <= f.gap <= .90
                and f.roughness < .60 and f.tilt < .37
                and (f.wall_step < .75 or f.texture_score >= 5.5))


def components(ids, joins):
    adjacent = {i: set() for i in ids}
    for f in joins:
        adjacent[f.i].add(f.j)
        adjacent[f.j].add(f.i)
    seen = set()
    for i in sorted(ids):
        if i in seen:
            continue
        todo = [i]
        component = set()
        while todo:
            j = todo.pop()
            if j not in seen:
                seen.add(j)
                component.add(j)
                todo.extend(adjacent[j] - seen)
        yield component


def check(group, indices):
    """Remeasure each accepted pair and search for corroborating seams."""
    poses = group.poses
    expected = {keyed(f): f for f in group.joins}
    valid, added = [], []
    for i, j in combinations(sorted(poses), 2):
        pose = inverse(poses[i]) @ poses[j]
        if clashes(indices[i], indices[j], pose) > 8:
            return []
        f = at_pose(i, j, pose, indices)
        if not usable(f):
            continue
        if (i, j) in expected:
            valid.append(f)
        elif f.length >= 6 and f.score >= 1.2:
            added.append(f)
    # An initially corroborated connection can lose its witness when a
    # different join fails. It may not survive as a single unsupported link.
    supported = []
    for f in valid:
        if not (f.independent or expected[keyed(f)].independent):
            other = [g for g in valid if g is not f]
            if not any(f.i in part and f.j in part for part in components(poses, other)):
                continue
        supported.append(f)
    result = []
    for ids in components(poses, supported):
        if len(ids) > 1:
            joins = [f for f in supported + added if f.i in ids and f.j in ids]
            result.append(Group({i: poses[i] for i in sorted(ids)}, joins))
    return result


def settle(group, indices):
    initial = Group(dict(group.poses), list(group.joins))
    refine(group, indices)
    updated = check(group, indices)
    if len(updated) == 1 and len(updated[0].poses) == len(initial.poses):
        return updated
    # Prefer the jointly adjusted solution unless it ruptured an assembly.
    # The initial placement passed the whole-group collision check at merge.
    previous = check(initial, indices)

    def retained(parts):
        return (sum(len(g.poses) for g in parts), -len(parts), sum(len(g.joins) for g in parts))

    return max((updated, previous), key=retained)


def validate_partition(groups, n, apart):
    assigned = set()
    for g in groups:
        if assigned.intersection(g.poses) or not set(g.poses).issubset(range(n)):
            raise RuntimeError("invalid or repeated inventory position")
        assigned.update(g.poses)
        if any(i in g.poses and j in g.poses for i, j in apart):
            raise RuntimeError("a separation decision was violated")
        if (len(g.poses) < 2 or not all(usable(f) for f in g.joins)
                or len(list(components(g.poses, g.joins))) != 1):
            raise RuntimeError("disconnected or unverified group")
        for t in g.poses.values():
            r = t[:3, :3]
            if (not np.isfinite(t).all() or not np.allclose(t[3], [0, 0, 0, 1])
                    or not np.allclose(r.T @ r, np.eye(3), atol=1.e-6)
                    or not np.isclose(np.linalg.det(r), 1.)):
                raise RuntimeError("invalid rigid transform")
        for f in g.joins:
            if isinstance(f, FaceContact):
                neighbours = {link.i for link in g.joins
                              if isinstance(link, FaceContact) and link.j == f.j}
                if len(neighbours) < 2:
                    raise RuntimeError("surface placement lost its second neighbour")
            if not np.allclose(g.poses[f.i] @ f.pose, g.poses[f.j], atol=1.e-6):
                raise RuntimeError("reported contact no longer matches exported poses")
