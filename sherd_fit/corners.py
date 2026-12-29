"""Seat a loose sherd across a corner made by two different neighbours.

A pair of short breaks may never generate a strong single-break proposal.
Here an oriented point pair straddles the two neighbours in the established
frame. It can suggest a rigid pose, never count as evidence for a join.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .assembly import Group, compatible, permitted
from .contact import align, clashes, correspond
from .geometry import dot, inverse, move, rigid, unit
from .openings import Boundary, _cross, _strength
from .proposals import closest_rotation
from .refine import refine
from .slide import exposed
from .walls import Edge


@dataclass
class Chords:
    centre: np.ndarray
    axes: np.ndarray
    normals: np.ndarray
    measures: np.ndarray

    def features(self, sense):
        directions = (self.normals * sense).reshape(-1, 6)
        return np.column_stack((directions, self.measures))


def _chords(edge, owners=None):
    """Chord, wall and opposing break directions in a local rigid frame."""
    if len(edge) < 12:
        return None
    # Bound both the spatial search and its output on dense or repetitive
    # scans. The loose sherd tries each chord in both directions.
    target = owners is not None
    step = max(2, int(np.ceil(len(edge) / (4000 if target else 360))))
    tree = cKDTree(edge.p[::step])
    i, j = (tree.query_pairs(23., output_type="ndarray") * step).T
    delta = edge.p[j] - edge.p[i]
    ok = (dot(delta, delta) >= 36) & (abs(dot(edge.normal[i], edge.normal[j])) < .95)
    if target:
        ok &= owners[i] != owners[j]
    i, j = i[ok], j[ok]
    step = max(1, int(np.ceil(len(i) / (60000 if target else 2000))))
    i, j = i[::step], j[::step]
    if not target:
        i, j = np.r_[i, j], np.r_[j, i]
    delta = edge.p[j] - edge.p[i]
    x = unit(delta)
    sign = np.where(dot(edge.wall[i], edge.wall[j]) < 0, -1., 1.)
    wall = edge.wall[i] + sign[:, None] * edge.wall[j]
    y = np.cross(wall, x)
    ok = np.linalg.norm(y, axis=1) > 1.3
    if not ok.any():
        return None
    i, j, x, y = i[ok], j[ok], x[ok], unit(y[ok])
    basis = np.stack((x, y, np.cross(x, y)), axis=2)
    normals = np.stack((edge.normal[i], edge.normal[j]), axis=1) @ basis
    length = np.linalg.norm(delta[ok], axis=1)
    features = np.column_stack((length/.7, edge.width[i]/.68, edge.width[j]/.68))
    return Chords((edge.p[i] + edge.p[j]) / 2, basis, normals/.13, features)


class Opening:
    """Align against free edges only. Verify against the entire section."""

    def __init__(self, group, indices, masks):
        self.boundary = Boundary(group, indices)
        parts = [(i, t, indices[i].edge.take(masks[i])) for i, t in group.poses.items()]
        self.ids = np.concatenate([np.full(len(e), i) for i, _, e in parts])
        self.edge = Edge(np.concatenate([move(t, e.p) for _, t, e in parts]),
                         np.concatenate([e.normal @ t[:3, :3].T for _, t, e in parts]),
                         np.concatenate([e.wall @ t[:3, :3].T for _, t, e in parts]),
                         np.concatenate([e.width for _, _, e in parts]))
        self.tree = cKDTree(self.edge.p)
        self.chords = _chords(self.edge, self.ids)
        if self.chords is not None:
            self.lookup = cKDTree(self.chords.features(1))

    def seeds(self, source, centre):
        if self.chords is None or source is None:
            return
        pairs = []
        for side in (1, -1):
            # Flip the two transverse axes together. Try either wall sense
            # while keeping a proper rotation and opposing break normals.
            sense = np.array([1, side, side])
            dist, match = self.lookup.query(source.features(-sense), k=6, distance_upper_bound=2.8)
            j, col = np.nonzero(np.isfinite(dist))
            i = match[j, col]
            rotation = (self.chords.axes[i] * sense) @ source.axes[j].transpose(0, 2, 1)
            offset = self.chords.centre[i] - np.einsum("ijk,ik->ij", rotation, source.centre[j])
            pairs.append((rotation, offset, dist[j, col]))
        r, t, d = (np.concatenate(f) for f in zip(*pairs))
        if len(r) < 3:
            return
        # Count agreements where the sherd sits, independent of scan origin.
        step = max(1, int(np.ceil(len(r) / 12000)))
        r, t, d = r[::step], t[::step], d[::step]
        loc = np.column_stack((r @ centre + t, 10*r.reshape(-1, 9)))
        tree = cKDTree(loc)
        votes = tree.query_ball_point(loc, 2.8, return_length=True)
        rank = votes / (1 + d*d*.10)
        remaining = 64
        for k in np.argsort(-rank, kind="stable"):
            if rank[k] <= 0 or votes[k] < 3:
                continue
            pick = tree.query_ball_point(loc[k], 2.8)
            rank[tree.query_ball_point(loc[k], 4.)] = 0
            rot = closest_rotation(r[pick].mean(axis=0))
            yield rigid(rot, loc[pick, :3].mean(axis=0) - rot @ centre)
            remaining -= 1
            if not remaining:
                break


def _distinctive(f):
    return (f.independent and f.texture_score >= 5.5 and f.fine_corr > .30
            and f.normal_corr > .35 and f.coverage >= .90 and not f.clash
            and f.tilt < .21 and f.wall_step < .26 and f.roughness < .22)


def _fits(opening, i, source, indices, apart):
    group = opening.boundary.group
    loose = Group({i: np.eye(4)}, [])
    if not permitted(group, loose, apart):
        return
    b = Boundary(loose, indices)
    for seed in opening.seeds(source, b.p.mean(axis=0)):
        at, _, *_ = correspond(opening, indices[i], seed, 2., .80)
        if len(at) < 13 or len(np.unique(opening.ids[at])) < 2:
            continue
        pose = align(opening, indices[i], seed)
        if pose is None:
            continue
        cross = _cross(opening.boundary, b, pose, indices)
        if not _strength(cross):
            continue
        # Only the new sherd may move. Do not disturb existing joins to
        # make room or propagate a small local error through the section.
        attempt = Group({**group.poses, i: pose}, cross)
        refine(attempt, indices, iterations=8, fixed=group.poses)
        pose = attempt.poses[i]
        links = [f for f in _cross(opening.boundary, b, pose, indices) if _distinctive(f)]
        if len(links) >= 2 and _strength(links) and compatible(group, loose, pose, indices):
            yield sum(f.texture_score for f in links), i, group, pose, links


def _unique(options, edge):
    if not options:
        return
    best = max(options, key=lambda x: x[0])
    points = move(best[3], edge.p)
    for _, _, group, pose, _ in options:
        if group is not best[2]:
            return
        if np.max(np.linalg.norm(points - move(pose, edge.p), axis=1)) > 1.:
            return
    return best


def _accept(candidates, indices, apart):
    kept = 0
    for _, i, group, pose, links in candidates:
        # Two occupants of the same space are ambiguous even if one
        # fracture has more fine detail. Leave both for inspection.
        if any(i != j and group is other
               and clashes(indices[i], indices[j], inverse(pose) @ t) > 8
               for _, j, other, t, _ in candidates):
            continue
        loose = Group({i: np.eye(4)}, [])
        if not permitted(group, loose, apart) or not compatible(group, loose, pose, indices):
            continue
        group.poses[i] = pose
        group.joins.extend(links)
        kept += 1
    return kept


def attach(groups, indices, active, apart, workers, progress):
    placed = {i for g in groups for i in g.poses}
    remaining = [i for i in sorted(set(active) - placed) if len(indices[i].edge) >= 18]
    targets = [g for g in groups if len(g.poses) >= 3]
    if not remaining or not targets:
        return 0
    progress("Testing loose sherds across breaks on different neighbours")
    masks = exposed(targets, indices, margin=1.1)
    choices = {i: [] for i in remaining}
    sources = {i: _chords(indices[i].edge) for i in remaining}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for group in targets:
            target = Opening(group, indices, masks)
            if target.chords is None:
                continue

            def test(i):
                return list(_fits(target, i, sources[i], indices, apart))

            for i, options in zip(remaining, pool.map(test, remaining)):
                choices[i].extend(options)
    candidates = [_unique(choices[i], indices[i].edge) for i in remaining]
    return _accept([o for o in candidates if o], indices, apart)
