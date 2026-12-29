"""Fit opposing break sections, then inspect unsmoothed surface contact."""

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from .geometry import dot, inverse, move, rigid, unit
from . import lips, relief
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

    @cached_property
    def facets(self):
        from .facets import extract
        return extract(self)


@dataclass
class FaceContact:
    """Terminal area measurement on a piece without two identifiable walls."""

    i: int
    j: int
    pose: np.ndarray
    area: float
    gap: float
    roughness: float
    clash: int
    centre: np.ndarray
    frame: np.ndarray
    thickness: float
    offsets: np.ndarray

    @property
    def verified(self):
        return (self.area >= 24 and .02 <= self.gap <= 1.15 and self.roughness <= .36
                and self.clash <= 8 and self.thickness >= 1.)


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
    wall_step: float = 99
    wall_angle: float = 99
    wall_coverage: float = 0
    variation: float = 0
    agreement: float = 0
    relief_score: float = 0
    wall_score: float = 0
    texture_score: float = 0
    fine_corr: float = 0
    normal_corr: float = 0
    scatter: float | None = None
    centre: np.ndarray | None = None
    face_score: float = 0.
    overlap: float = 0.
    thickness_delta_mm: float | None = None
    fracture_angle_deg: float | None = None
    frame: np.ndarray | None = None
    thickness: float = 0.
    offsets: np.ndarray | None = None

    @property
    def score(self):
        # Long smooth arcs recur on different pots. They can corroborate
        # several neighbours, but cannot alone outrank a distinctive break.
        return max(self.texture_score, self.relief_score, self.face_score*2.2,
                   min(self.wall_score, 12.))

    @property
    def independent(self):
        return bool((self.texture_score >= 5.5 and self.fine_corr > .14)
                    or (self.relief_score >= 6. and self.agreement > .40
                        and (self.scatter is None or self.fine_corr > -.20))
                    or (self.face_score >= 6 and self.overlap >= .90
                        and self.wall_step <= .019 and self.wall_angle <= .050))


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
    grid = relief.ribbon(a, b, fit.pose, across=.35)
    mid, probe, normal = grid.centre, grid.probes, grid.normal
    k = np.argmin(np.linalg.norm(mid - np.median(mid, axis=0), axis=1))
    fit.centre = mid[k]
    # Right, up and viewing direction for physical sections through the
    # join. Anchor on an actual station, even for a curved or split seam.
    z = grid.wall[k]
    y = unit(np.cross(z, normal[5*k]))
    x = np.cross(y, z)
    fit.frame = np.vstack((x, y, z))
    fit.thickness = float(np.median(.5*(a.width+b.width)))
    fit.offsets = np.percentile((mid-fit.centre) @ y, [23, 77])
    x, nx, dx = _sample(left, probe)
    y, ny, dy = _sample(right, move(inverse(fit.pose), probe))
    y = move(fit.pose, y)
    ny = ny @ r.T
    ok = ((dot(nx, normal) > .45) & (dot(ny, normal) < -.45)
          & (dx < 1.4) & (dy < 1.4))
    if ok.sum() < 5:
        return
    gap = dot(y - x, unit(nx - ny))[ok]
    fit.coverage = float(ok.mean())
    fit.gap = float(np.median(gap))
    fit.roughness = _rms(gap - fit.gap)
    fit.disagreement = _rms(np.linalg.norm((nx + ny)[ok], axis=1))

    x, y, nx, ny, ok = lips.compare(left, right, fit.a, fit.b, fit.pose)
    if ok.any():
        fit.wall_step = float(np.median(np.abs(dot(x-y, unit(nx+ny))[ok])))
        fit.wall_angle = float(np.median(np.linalg.norm(nx-ny, axis=2)[ok]))
        fit.wall_coverage = float(ok.mean())

    # Correlate local changes in the exposed surface normal. Subtracting
    # the local trend prevents two smooth circular rims scoring as a match.
    w = np.exp(-np.square(mid[:, None] - mid[None, :]).sum(axis=2) / 50)
    w /= w.sum(axis=1, keepdims=True)
    m = -b.normal @ r.T
    v1, v2 = a.normal - w @ a.normal, m - w @ m
    power = np.mean(dot(v1, v1) + dot(v2, v2)) / 2
    fit.variation = float(np.sqrt(power))
    fit.agreement = float(np.mean(dot(v1, v2)) / (power + .001))
    evidence(fit)


def evidence(fit):
    """Ranking weights, not probabilities. Reward distinctive irregular
    breaks. On very smooth cuts require exceptional continuity of both walls.
    The two kinds of evidence are alternatives, not independent trials.
    """
    if fit.clash > 8 or fit.coverage < .65:
        return
    extent = fit.length * min(1., fit.coverage/.94)**4 / (1 + fit.clash/3)
    mismatch = ((fit.roughness/.16)**2 + (fit.tilt/.17)**2 + (fit.bend/.16)**2
                + (fit.taper/.83)**2 + (fit.position/.22)**2)
    fit.relief_score = (extent * max(fit.agreement, 0.)**.9 * min(1., fit.variation/.07)
                        / (.6 + mismatch**1.5) / (1 + (fit.wall_step/.18)**2))
    fit.wall_score = (extent * min(1., fit.wall_coverage/.85)**2
                      / (1 + (fit.wall_step/.047)**2 + (fit.wall_angle/.023)**2))


def at_pose(i, j, pose, indices, detail=True):
    left, right = indices[i], indices[j]
    fit = describe(left, right, i, j, pose)
    if fit is None:
        return None
    fit.clash = clashes(left, right, pose)
    if fit.clash <= 8:
        inspect(left, right, fit)
        if detail and fit.coverage >= .62:
            relief.compare(left, right, fit)
            from .facets import inspect as inspect_outline
            inspect_outline(left, right, fit)
    return fit


def polish(fit, indices, iterations=10, worn=False):
    left, right = indices[fit.i], indices[fit.j]
    pose = fit.pose
    gap = np.clip(fit.gap, .02, .25)
    if worn:
        pose = fit.pose.copy()
        gap = .39
        pose[:3, 3] += unit(left.edge.normal[fit.a].mean(axis=0)) * (gap-fit.gap)
    for k in range(iterations):
        if k % 4 == 0:
            u, v = correspond(left, right, pose, 1.34 if worn else 1.24, .88)[:2]
        update = relief.step(left, right, pose, u, v, gap, worn)
        if update is None:
            break
        pose, gap, change = update
        if change < .001:
            break
    return at_pose(fit.i, fit.j, pose, indices)


def measure(pair, indices):
    pose = align(indices[pair.i], indices[pair.j], pair.pose)
    if pose is None:
        return None
    fit = at_pose(pair.i, pair.j, pose, indices, detail=False)
    if fit is None or fit.coverage < .65:
        return None
    if fit.agreement > .26 or fit.relief_score > .85:
        fine = polish(fit, indices)
        if fine is not None and fine.score > fit.score:
            return fine
    return fit
