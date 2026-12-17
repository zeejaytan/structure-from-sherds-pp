"""Keep two independently curved walls from being joined by one false match.

Use only as a veto. A shared centre line is never evidence of a contact,
and many small or irregular sections do not determine an axis at all.
"""

import numpy as np
from scipy.spatial import cKDTree

from .assembly import Group
from .geometry import dot, unit
from .orient import fitted_axis, surfaces
from .validation import components


def _angle(u, v):
    return float(np.degrees(np.arccos(np.clip(abs(u @ v), 0., 1.))))


def _wall_axis(group, indices):
    points, normals = surfaces(group, indices)
    centre = points.mean(axis=0)
    p = points-centre
    fit = fitted_axis(p, normals)
    if fit is None:
        return
    u, c = fit
    arm = p-c
    radial = arm-np.outer(arm @ u, u)
    r = np.linalg.norm(radial, axis=1)
    radius = float(np.percentile(r, 95))
    # A flat base fits many axes, as does an isolated strip of wall.
    # Require sloping walls spread widely around the candidate axis.
    good = ((r > .4*radius) & (np.abs(normals @ u) < .90)
            & (abs(dot(normals, unit(np.cross(u, radial)))) < .12))
    if np.mean(good) < .30:
        return
    directions = unit(radial[good])
    if (np.linalg.norm(directions.mean(axis=0)) > .55 or
            np.linalg.eigvalsh(directions.T @ directions/len(directions))[1] < .2):
        return
    # A near sphere can look rotationally symmetric about an arbitrary
    # line. Require repeatability on disjoint subsets of the samples.
    for k in (0, 1):
        half = fitted_axis(p[k::2], normals[k::2])
        if half is None or _angle(u, half[0]) > 10:
            return
        if np.linalg.norm(np.cross(u, c-half[1])) > .15*radius:
            return
    return u, centre+c, radius


def _profile(part, indices, axis):
    u, origin, _ = axis
    p, n = surfaces(part, indices)
    arm = p-origin
    height = arm @ u
    radius = np.linalg.norm(arm-np.outer(height, u), axis=1)
    tangent = unit(np.cross(u, arm))
    aligned = np.mean(abs(dot(n, tangent)) < .12)
    return np.column_stack((height, radius)), aligned, n


def _outside(main, branch, link, indices, axis):
    """Reject a broad wall sticking out sideways at already observed heights.

    Small sections have no reliable centre line. Compare them with the
    larger body's observed profile. Avoid cutting a good join farther down
    a bad branch by checking the supporting sherd at this junction itself.
    """
    body, aligned, _ = _profile(main, indices, axis)
    arm, alignment, normals = _profile(branch, indices, axis)
    if aligned < .6 or alignment > .3:
        return
    # A broad sheet has a dominant normal direction. Round handles and
    # spouts can extend well outside the body and need separate evidence.
    if np.linalg.eigvalsh(normals.T @ normals/len(normals))[-1] < .60:
        return
    k = link.i if link.i in main.poses else link.j
    if _profile(Group({k: main.poses[k]}, []), indices, axis)[1] < .5:
        return
    lo, hi = np.percentile(body[:, 0], [1, 99])
    overlap = (arm[:, 0] >= lo) & (arm[:, 0] <= hi)
    radius = axis[2]
    if overlap.mean() < .75 or np.mean(arm[:, 1] > 1.1*radius) < .5:
        return
    # Use every sampled point on the body, including handles, as a
    # possible explanation for the projection. Never extrapolate the rim.
    gap = cKDTree(body).query(arm)[0]
    if np.mean((gap > .15*radius) & overlap) > .5:
        return round(float(np.median(gap[overlap])), 2)


def _cut(group, indices):
    if len(group.poses) < 8 or len(group.joins) < len(group.poses):
        return
    for link in group.joins:
        edges = [f for f in group.joins if f is not link]
        parts = list(components(group.poses, edges))
        if len(parts) != 2 or min(map(len, parts)) < 2:
            continue
        sides = [Group({i: group.poses[i] for i in sorted(ids)},
                       [f for f in edges if f.i in ids]) for ids in parts]
        main, branch = sorted(sides, key=lambda g: -len(g.poses))
        if len(main.joins) < len(main.poses):
            continue
        left = _wall_axis(main, indices)
        if left is None:
            continue
        if len(main.poses) >= max(6, 2*len(branch.poses)):
            excess = _outside(main, branch, link, indices, left)
            if excess is not None:
                return sides, dict(i=link.i, j=link.j, profile_mm=excess)
        if len(branch.poses) < 4 or len(branch.joins) < len(branch.poses):
            continue
        right = _wall_axis(branch, indices)
        if right is None:
            continue
        u, a, r = left
        v, b, s = right
        angle = _angle(u, v)
        # Measure how far each section's estimated centre lies off the
        # other centre line, at the section, not at a distant intersection.
        offset = min(np.linalg.norm(np.cross(u, a-b)), np.linalg.norm(np.cross(v, a-b)))
        ratio = offset/max(r, s)
        if ratio > 1. or (angle > 20. and ratio > .5):
            return sides, dict(i=link.i, j=link.j, degrees=round(angle, 2),
                               offset_mm=round(float(offset), 2))


def separate(groups, indices):
    """Cut contradictory single links without moving either section."""
    todo, kept, rejected = list(reversed(groups)), [], []
    while todo:
        group = todo.pop()
        result = _cut(group, indices)
        if result is None:
            kept.append(group)
        else:
            sides, record = result
            rejected.append(record)
            todo.extend(reversed(sides))
    return kept, rejected
