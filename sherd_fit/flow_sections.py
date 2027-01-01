"""Give a flow model rigid sections and loose sherds as its moving units.

Only a point sample is pooled. Coordinates of the source triangles and
motions within the measured sections never change.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .geometry import inverse, move


@dataclass(frozen=True)
class Unit:
    area: float
    extent: float
    thickness: float | None


@dataclass(frozen=True)
class Offer:
    i: int
    j: int
    quality: float
    span: float


@dataclass
class Blocks:
    members: list[list[int]]
    units: list[Unit]
    frames: list
    arrays: dict
    offers: list[Offer]
    apart: set

    def expand(self, row, job):
        """Give each member the one movement predicted for its section."""
        ids = job["ids"]
        poses, groups = row["poses"], row["groups"]
        if len(poses) != len(ids) or len(groups) != len(ids) or any(
                type(label) is not int or label != 0 for label in groups):
            raise ValueError("invalid per-section model output")
        expanded = [k for j in ids for k in self.members[j]]
        moves = [p for j, p in zip(ids, poses) for _ in self.members[j]]
        return dict(poses=moves, groups=[0]*len(expanded)), dict(job, ids=expanded)

    def names(self, pieces, active):
        return [[pieces[active[k]].name for k in group] for group in self.members]


def _outside(samples, areas):
    """Thin opposed faces at a joint only for the network's surface sample."""
    keep = []
    for j, points in enumerate(samples):
        other = np.vstack([p for k, p in enumerate(samples) if k != j])
        mm, near = cKDTree(other[:, :3]).query(points[:, :3])
        opposing = np.sum(points[:, 3:]*other[near, 3:], axis=1)
        exposed = (mm > 1.5) | (opposing > -.7)
        # Do not erase thin walls if another surface covers most of a side.
        if exposed.mean() < .65:
            exposed[:] = True
        areas[j] *= float(exposed.mean())
        keep.append(points[exposed])
    return keep


def _sample_group(group, pieces, active, arrays, frames, moves, rng):
    samples, areas, widths = [], [], []
    for j in group:
        piece = pieces[active[j]]
        points = arrays[f"s{j}"]
        if j != group[0]:
            t = moves[j] @ inverse(frames[j])
            points = np.column_stack([move(t, points[:, :3]), points[:, 3:] @ t[:3, :3].T])
        samples.append(points)
        areas.append(piece.area)
        if piece.thickness:
            widths.append(piece.thickness)
    if len(group) == 1:
        return samples[0], Unit(piece.area, piece.extent, piece.thickness)
    keep = _outside(samples, areas)
    area = sum(areas)
    source = rng.choice(len(group), size=5000, p=np.asarray(areas)/area)
    xyz = np.empty((5000, 6))
    for j, points in enumerate(keep):
        count = (source == j).sum()
        xyz[source == j] = points[rng.choice(len(points), count, replace=count > len(points))]
    relative = xyz[:, :3]-xyz[:, :3].mean(0)
    extent = float(2*np.max(np.linalg.norm(relative, axis=1)))
    return xyz, Unit(area, extent, float(np.median(widths)) if widths else None)


def pool(pieces, active, groups, proposals, apart, frames, arrays, seed):
    """Use geometry alone to build sections, with the largest member's random axes."""
    owner = {i: min(group.poses) for group in groups for i in group.poses}
    poses = {i: p for group in groups for i, p in group.poses.items()}
    ordered = {}
    for j, i in enumerate(active):
        ordered.setdefault(owner.get(i, i), []).append(j)
    members = list(ordered.values())
    if len(members) == 1:
        return None
    rng = np.random.default_rng(seed)
    moves = list(frames)
    packed, units = {}, []
    for k, group in enumerate(members):
        first = group[0]
        for j in group[1:]:
            moves[j] = frames[first] @ inverse(poses[active[first]]) @ poses[active[j]]
        xyz, part = _sample_group(group, pieces, active, arrays, frames, moves, rng)
        packed[f"s{k}"] = xyz
        units.append(part)
    packed["areas"] = np.asarray([p.area for p in units])
    slot = {active[i]: j for j, block in enumerate(members) for i in block}
    offers = [Offer(slot[p.i], slot[p.j], p.quality, p.span) for p in proposals
              if slot[p.i] != slot[p.j]]
    blocked = {tuple(sorted((slot[i], slot[j]))) for i, j in apart if i in slot and j in slot}
    return Blocks(members, units, moves, packed, offers, blocked)


def check_control(frames, groups, active):
    """A reused prediction may only build on the geometry it came from."""
    poses = {i: p for group in groups for i, p in group.poses.items()}
    expected = {frozenset(g.poses) for g in groups}
    expected.update(frozenset([i]) for i in active if i not in poses)
    for frame in frames:
        if not frame.blocks:
            continue
        if set(frame.blocks) != expected:
            raise ValueError("the fitted sections changed. Predict with --sections again")
        observed = frame.groups[0]
        for block in frame.blocks:
            first = min(block)
            if len(block) < 2 or first not in observed:
                continue
            align = observed[first] @ inverse(poses[first])
            for j in block:
                if not np.allclose(align @ poses[j], observed[j], atol=1.e-5, rtol=0):
                    raise ValueError("a predicted section moved internally. Predict with --sections again")
