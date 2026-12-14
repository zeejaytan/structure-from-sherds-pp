"""Fit opposing break sections, then inspect unsmoothed surface contact."""

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from .geometry import dot, inverse, move, rigid, unit
from . import lips
from .walls import Scan


class Index:
    """Keep point indices separate from the portable scan arrays."""

    def __init__(self, scan: Scan):
        self.scan = scan
        self.edge = scan.edge
        self.tree = cKDTree(self.edge.p)
        self.core = cKDTree(scan.core)

    @cached_property
    def surface(self):
        return cKDTree(self.scan.surface)

    @cached_property
    def lips(self):
        return lips.estimate(self)


@dataclass
class Contact:
    i: int
    j: int
    pose: np.ndarray
    a: np.ndarray
    b: np.ndarray
    span: float
    length: float
    position: float
    tilt: float
    bend: float
    taper: float
    clash: int = 0
    gap: float = 99
    roughness: float = 99
    disagreement: float = 99
    coverage: float = 0


def correspond(left, right, pose, distance, limit):
    """Match the centre sections only where the clay faces the other way."""
    a, b = left.edge, right.edge
    rot = pose[:3, :3]
    p = move(pose, b.p)
    dist, nearest = left.tree.query(p, distance_upper_bound=distance)
    j = np.flatnonzero(dist < distance)
    i = nearest[j]
    nq = b.normal[j] @ rot.T
    wq = b.wall[j] @ rot.T
    side = dot(a.wall[i], wq)
    ok = ((dot(a.normal[i], nq) < -limit)
          & (np.abs(side) > limit)
          & (np.abs(a.width[i] - b.width[j]) < 2.8))
    return i[ok], j[ok], p[j[ok]], nq[ok], wq[ok] * np.sign(side[ok])[:, None]


def _update(x, y, nx, ny, wx, wy, scale):
    # Linearised point-to-plane ICP with two normals per sample: the exposed
    # face and the middle sheet. The roll around a nearly straight seam is
    # stabilised by the direction of the finished walls.
    origin = y.mean(axis=0)
    p = y - origin
    n = unit(nx - ny)
    w = unit(wx + wy)
    delta = x - y
    err_n = dot(n, delta)
    err_w = dot(w, delta)
    weight = 1 / (1 + (err_n / scale)**2 + (err_w / (scale + .14))**2
                  + dot(nx + ny, nx + ny) * 12 + dot(wx - wy, wx - wy) * 8)
    g = np.column_stack((np.cross(p, n), n))
    h = np.column_stack((np.cross(p, w), w))
    gt = g.T * weight
    ht = h.T * (weight * .53)
    mat = gt @ g + ht @ h
    vec = gt @ err_n + ht @ err_w
    for source, target, lever in ((ny, -nx, 1.7), (wy, wx, 1.7)):
        mat[:3, :3] += lever**2 * (np.eye(3) * weight.sum()
                                  - (source.T * weight) @ source)
        vec[:3] += lever**2 * (weight @ np.cross(source, target))
    mat += np.diag([.8, .8, .8, .012, .012, .012]) * weight.sum()
    step = np.linalg.solve(mat, vec)
    step /= max(1., np.linalg.norm(step[:3])/.12, np.linalg.norm(step[3:])/1.4)
    r = Rotation.from_rotvec(step[:3]).as_matrix()
    return rigid(r, step[3:] + origin - r @ origin), np.linalg.norm(step)


def align(left, right, pose, iterations=12):
    for k in range(iterations):
        wide = k < 4
        i, j, y, ny, wy = correspond(left, right, pose, 3. if wide else 1.6,
                                      .74 if wide else .88)
        if len(i) < 6:
            return None
        a = left.edge
        step, change = _update(a.p[i], y, a.normal[i], ny, a.wall[i], wy,
                                .8 if wide else .29)
        pose = step @ pose
        if not wide and change < .001:
            break
    return pose


def _rms(x):
    return float(np.sqrt(np.mean(x**2)))


def describe(left, right, i, j, pose):
    a, b = left.edge, right.edge
    u, v, p, n, w = correspond(left, right, pose, 1.26, .91)
    if len(u) < 5:
        return None
    # A single accidental contact can otherwise make a span the size of a
    # sherd. Ignore isolated points and don't count a many-to-one match twice.
    connected = cKDTree(p).query_ball_point(p, 2.75, return_length=True) >= 3
    u, v, p, n, w = (arr[connected] for arr in (u, v, p, n, w))
    if len(u) < 5:
        return None
    delta = a.p[u] - p
    span = 2 * np.percentile(np.linalg.norm(p - p.mean(axis=0), axis=1), 85)
    length = min(len(np.unique(u)), len(v)) * .76
    return Contact(i, j, pose, u, v, float(span), length,
                   _rms(dot(delta, unit(a.normal[u] - n))),
                   _rms(np.linalg.norm(n + a.normal[u], axis=1)),
                   _rms(np.linalg.norm(w - a.wall[u], axis=1)),
                   _rms(a.width[u] - b.width[v]))


def clashes(left, right, pose):
    # Only the material *inside* the two sherds matters here. Shared points
    # on the exposed surfaces are expected. Reject duplicate occupied cores.
    if len(right.scan.core) > len(left.scan.core):
        left, right, pose = right, left, inverse(pose)
    p = move(pose, right.scan.core)
    d, _ = left.core.query(p, distance_upper_bound=1.1)
    return int(np.sum(d < 1.1))


def _sample(index, probe):
    d, idx = index.surface.query(probe)
    return index.scan.surface[idx], index.scan.normals[idx], d


def inspect(left, right, fit):
    # Probe *both* scanned triangles at five depths across the proposed
    # contact. A rounded intact lip can follow the same arc as another lip,
    # but the surfaces peel apart either side of the middle.
    a = left.edge.take(fit.a)
    b = right.edge.take(fit.b)
    r = fit.pose[:3, :3]
    mid = .5 * (a.p + move(fit.pose, b.p))
    wall = b.wall @ r.T
    z = unit(a.wall + np.sign(dot(a.wall, wall))[:, None] * wall)
    n = unit(a.normal - b.normal @ r.T)
    slope = dot(n, z)
    through = z - n * slope[:, None]
    through /= np.maximum(1 - slope**2, .33)[:, None]
    through *= np.minimum(a.width, b.width)[:, None]
    grid = np.linspace(-.35, .35, 5)
    probe = (mid[:, None] + grid[None, :, None] * through[:, None]).reshape(-1, 3)
    x, nx, dx = _sample(left, probe)
    y, ny, dy = _sample(right, move(inverse(fit.pose), probe))
    y = move(fit.pose, y)
    ny = ny @ r.T
    normal = np.repeat(n, len(grid), axis=0)
    ok = ((dot(nx, normal) > .45) & (dot(ny, normal) < -.45)
          & (dx < 1.4) & (dy < 1.4))
    if ok.sum() < 5:
        return
    gap = dot(y - x, unit(nx - ny))[ok]
    fit.coverage = float(ok.mean())
    fit.gap = float(np.median(gap))
    fit.roughness = _rms(gap - fit.gap)
    fit.disagreement = _rms(np.linalg.norm((nx + ny)[ok], axis=1))


def measure(pair, indices):
    left = indices[pair.i]
    right = indices[pair.j]
    pose = align(left, right, pair.pose)
    if pose is None:
        return None
    fit = describe(left, right, pair.i, pair.j, pose)
    if fit is None:
        return None
    fit.clash = clashes(left, right, pose)
    inspect(left, right, fit)
    return fit
