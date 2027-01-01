"""From possible joins to disjoint sets of sherds with consistent poses."""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from .contact import Contact, FaceContact, clashes
from .geometry import angle, inverse, move


@dataclass
class Group:
    poses: dict[int, np.ndarray]
    joins: list[Contact | FaceContact]


def _other(fit, a):
    return fit.j if fit.i == a else fit.i


def _map(fit, a):
    return fit.pose if fit.i == a else inverse(fit.pose)


def _at_seam(indices, fit):
    return indices[fit.j].edge.p[fit.b].mean(axis=0)


def _difference(pose, fit, centre):
    # The distance between scanner origins is arbitrary. Test the discrepancy
    # where the two pieces actually meet and on a rotation lever.
    err = inverse(pose) @ fit.pose
    offset = np.linalg.norm(move(err, centre) - centre)
    return float(np.hypot(offset, angle(err[:3, :3]) * .4))


def shortlist(fits, indices):
    pairs = defaultdict(list)
    for f in sorted(fits, key=lambda x: -x.score):
        if f.score < 1.2:
            break
        options = pairs[f.i, f.j]
        if len(options) >= 3:
            continue
        centre = _at_seam(indices, f)
        if all(_difference(other.pose, f, centre) > 3 for other in options):
            options.append(f)
    return [f for options in pairs.values() for f in options]


def support(fits, indices):
    """A confirming path must go through a third sherd, with a different
    patch of each break. Count each witness once, however many poses it has.
    """
    links = defaultdict(lambda: defaultdict(list))
    for f in fits:
        links[f.i][f.j].append(f)
        links[f.j][f.i].append(f)
    witnesses = {}
    for f in fits:
        agree = {}
        x = _at_seam(indices, f)
        for k in links[f.i].keys() & links[f.j].keys():
            best = 0.
            for a in links[f.i][k]:
                for b in links[f.j][k]:
                    loop = _map(a, f.i) @ _map(b, k)
                    error = _difference(loop, f, x)
                    value = min(a.score, b.score) / (1 + (error / 3.5)**2)
                    if error < 7. and value > best:
                        best = value
            if best > 1.:
                agree[k] = best
        witnesses[id(f)] = sum(min(x, 24.) for x in agree.values())
    return witnesses


def permitted(group_a, group_b, apart):
    return not any((i in group_a.poses and j in group_b.poses)
                   or (j in group_a.poses and i in group_b.poses) for i, j in apart)


def first_collision(group_a, group_b, motion, indices):
    for i, a in group_a.poses.items():
        for j, b in group_b.poses.items():
            trans = inverse(a) @ motion @ b
            count = clashes(indices[i], indices[j], trans)
            if count > 8:
                return i, j, count
    return None


def compatible(group_a, group_b, motion, indices):
    return first_collision(group_a, group_b, motion, indices) is None


def assemble(indices, fits, apart=()):
    """Build the strongest compatible groups. A weak fit cannot bridge two
    vessels on its own. Pieces that do not clear the threshold stay loose.
    """
    offers = shortlist(fits, indices)
    evidence = support(offers, indices)

    def priority(f):
        return f.score + min(f.score * 2., evidence[id(f)] * 1.5)

    offers.sort(key=lambda f: -priority(f))
    active = {i: Group({i: np.eye(4)}, []) for i in range(len(indices))}
    for f in offers:
        a, b = active[f.i], active[f.j]
        if a is b:
            continue
        witness = evidence[id(f)]
        if not f.independent and not (witness >= 2. and priority(f) >= 8.):
            continue
        # Keep the larger group's frame and map the smaller one into it.
        motion = a.poses[f.i] @ f.pose @ inverse(b.poses[f.j])
        if len(a.poses) < len(b.poses):
            a, b = b, a
            motion = inverse(motion)
        if not permitted(a, b, apart) or not compatible(a, b, motion, indices):
            continue
        a.joins.extend([f, *b.joins])
        for j, pose in b.poses.items():
            a.poses[j] = motion @ pose
            active[j] = a
    groups = list({id(g): g for g in active.values() if len(g.poses) > 1}.values())
    for g in groups:
        pairs = {(f.i, f.j) for f in g.joins}
        for f in offers:
            if (f.i, f.j) in pairs or f.i not in g.poses or f.j not in g.poses:
                continue
            implied = inverse(g.poses[f.i]) @ g.poses[f.j]
            if _difference(implied, f, _at_seam(indices, f)) < 7.:
                g.joins.append(f)
                pairs.add((f.i, f.j))
    return sorted(groups, key=lambda g: (-len(g.poses), min(g.poses)))
