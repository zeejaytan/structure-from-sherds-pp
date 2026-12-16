"""Find the break ribbon from local pairs of walls, without a vessel axis.

At a break, clay stops *between* two smooth, nearly opposed sheets. Trace
the cross-section through the middle of that band. This also finds intact
rims. The matching stage must discriminate by actual contact geometry.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .geometry import Mesh, dot, unit


@dataclass
class Edge:
    p: np.ndarray        # centre of ribbon
    normal: np.ndarray   # outward-facing break normal
    wall: np.ndarray     # wall normal, sign is arbitrary
    width: np.ndarray    # local wall thickness

    def __len__(self):
        return len(self.p)

    def take(self, i):
        return Edge(self.p[i], self.normal[i], self.wall[i], self.width[i])


@dataclass
class Scan:
    edge: Edge
    surface: np.ndarray
    normals: np.ndarray
    core: np.ndarray
    area: float


def _walls(points, normals, tree, pitch):
    # Probe inwards from smooth patches. Project the opposite tangent plane
    # onto the ray, so sample spacing does not directly quantise thickness.
    anchors = np.arange(0, len(points), max(1, round(.8 / pitch**2)))
    _, idx = tree.query(points[anchors], k=26)
    average = normals[idx].mean(axis=1)
    smooth = np.linalg.norm(average, axis=1) > .975
    p = points[anchors[smooth]]
    n = unit(average[smooth])
    midpoints, axes, widths = [], [], []
    for depth in np.arange(1.5, 16.1, 1.):
        if not len(p):
            break
        dist, hit = tree.query(p - depth * n, distance_upper_bound=.81)
        ok = np.flatnonzero(dist < .81)
        if not len(ok):
            continue
        idx = tree.query(points[hit[ok]], k=16)[1]
        far = normals[idx].mean(axis=1)
        valid = (dot(n[ok], far) < -.86) & (dot(far, far) > .93)
        other = unit(far[valid])
        use = ok[valid]
        opposite = points[idx[valid]].mean(axis=1)
        height = dot(p[use] - opposite, other) / dot(n[use], other)
        wall = unit(n[use] - other)
        midpoints.append(p[use] - (.5 * height)[:, None] * n[use])
        axes.append(wall)
        widths.append(height * dot(wall, n[use]))
        remain = np.ones(len(p), bool)
        remain[use] = False
        p, n = p[remain], n[remain]
    if not midpoints:
        return np.empty((0, 3)), np.empty((0, 3)), np.empty(0)
    return np.vstack(midpoints), np.vstack(axes), np.concatenate(widths)


def _section(points, normals, tree, core, wall, width):
    # Extrapolate the mid-surface over the last few millimetres before
    # the break, keeping the normal's sign local (no inside/outside guess).
    empty = np.empty((0, 3))
    if len(core) < 12:
        return Edge(empty, empty, empty, np.empty(0))
    centres = cKDTree(core)
    d, j = centres.query(points)
    delta = points - core[j]
    offset = dot(delta, wall[j])
    pick = ((np.abs(offset) < np.minimum(.44 * width[j], 1.6))
            & (np.abs(dot(normals, wall[j])) < .87) & (d < 9))
    q = points[pick]
    if not len(q):
        return Edge(empty, empty, empty, np.empty(0))
    _, ids = centres.query(q, k=12)
    w = wall[ids]
    w *= np.sign(dot(w, w[:, :1]))[..., None]
    axis = unit(w.mean(axis=1))
    t = np.median(width[ids], axis=1)
    away = q - core[ids].mean(axis=1)
    h = dot(away, axis)
    b = unit(normals[tree.query(q, k=12)[1]].mean(axis=1))
    direction = unit(away - h[:, None] * axis)
    by = dot(b, direction)
    bz = dot(b, axis)
    valid = ((np.abs(h) < np.minimum(.34 * t, 1.2)) & (by > .38)
             & (np.abs(bz) < .84) & (t > 1.))
    # Slide along the local fracture plane to the middle of the clay.
    across = unit(b - bz[:, None] * axis)
    slope = bz / np.maximum(dot(across, b), .2)
    mid = q - h[:, None] * (axis - slope[:, None] * across)
    return Edge(mid[valid], b[valid], axis[valid], t[valid])


def _thin(edge, step=.58):
    if len(edge) < 4:
        return edge
    # Suppress multiple hits on the same short section regardless of sherd
    # orientation. Retain an averaged normal and the local face inclination.
    tree = cKDTree(edge.p)
    groups = tree.query_ball_point(edge.p, step)
    keep = np.ones(len(edge), bool)
    for i in np.argsort([len(x) for x in groups], kind="stable")[::-1]:
        if keep[i]:
            keep[groups[i]] = False
            keep[i] = True
    ids = np.flatnonzero(keep)
    dist, j = tree.query(edge.p[ids], k=min(14, len(edge)))
    weight = np.exp(-.5 * (dist / .42)**2)
    weight /= weight.sum(axis=1, keepdims=True)
    return Edge(np.einsum("ik,ikj->ij", weight, edge.p[j]),
                unit(np.einsum("ik,ikj->ij", weight, edge.normal[j])),
                edge.wall[ids], edge.width[ids])


def trace(mesh: Mesh, seed=0):
    points, normals, area = mesh.sample(
        lambda a: np.clip(round(a / .32**2), 6000, 260000), seed)
    pitch = np.sqrt(area / len(points))
    tree = cKDTree(points)
    core, wall, width = _walls(points, normals, tree, pitch)
    edge = _thin(_section(points, normals, tree, core, wall, width))
    return Scan(edge, points, normals, core, area)
