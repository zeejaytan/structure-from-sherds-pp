"""Compare two fracture surfaces at five depths across the wall.

A nearly circular rim can follow another for a long distance. Independent
observations along and through the break help tell such arcs apart from
complementary relief. This module has no concept of pot shape or identity.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from .geometry import dot, inverse, move, rigid, unit


@dataclass
class Ribbon:
    centre: np.ndarray
    wall: np.ndarray
    probes: np.ndarray
    normal: np.ndarray


def ribbon(a, b, pose, across=.33):
    r = pose[:3, :3]
    mid = (a.p + move(pose, b.p)) * .5
    w = b.wall @ r.T
    z = unit(a.wall + np.sign(dot(a.wall, w))[:, None]*w)
    n = unit(a.normal - b.normal @ r.T)
    slope = dot(n, z)
    through = (z - n*slope[:, None]) / np.maximum(1 - slope**2, .33)[:, None]
    through *= np.minimum(a.width, b.width)[:, None]
    grid = np.linspace(-across, across, 5)
    probe = mid[:, None] + grid[None, :, None]*through[:, None]
    return Ribbon(mid, z, probe.reshape(-1, 3), np.repeat(n, len(grid), axis=0))


def _patch(index, x, normal):
    # Estimate a local surface from the observed surface samples closest to
    # this station. Downweight the glaze and the rounding at the lip.
    d, k = index.surface.query(x, k=10)
    raw = index.scan.normals[k]
    w = np.maximum(0., dot(raw, normal[:, None]) - .35) * np.exp(-d*d/.26)
    mass = w.sum(axis=1)
    w /= np.maximum(mass, 1.e-10)[:, None]
    n = unit(np.einsum("ij,ijk->ik", w, raw))
    return np.einsum("ij,ijk->ik", w, index.scan.surface[k]), n, mass


def _pairs(left, right, pose, u, v):
    grid = ribbon(left.edge.take(u), right.edge.take(v), pose)
    r = pose[:3, :3]
    probe, n = grid.probes, grid.normal
    x, nx, mx = _patch(left, probe, n)
    y, ny, my = _patch(right, move(inverse(pose), probe), -n @ r)
    y = move(pose, y)
    ny = -ny @ r.T
    ok = (mx > .05) & (my > .05) & (dot(nx, n) > .5) & (dot(ny, n) > .5)
    return grid, ok, x, nx, y, ny


def step(left, right, pose, u, v, gap, worn=False):
    """Linearised symmetric point-to-plane fit. A seventh unknown lets the
    clay loss vary between joins. Neither sherd changes size or shape.
    """
    _, ok, x, nx, y, ny = _pairs(left, right, pose, u, v)
    if ok.sum() < 16:
        return None
    x, nx, y, ny = (a[ok] for a in (x, nx, y, ny))
    normal = unit(nx + ny)
    origin = .5 * (x+y).mean(axis=0)
    err = dot(y-x, normal) - gap
    w = 1 / (1 + (err/.14)**2 + dot(nx-ny, nx-ny)*24.)
    mat = np.column_stack((np.cross(.5*(x+y) - origin, normal), normal, -np.ones(len(y))))
    h = (mat.T*w) @ mat
    rhs = -(mat.T*w) @ err
    h += np.diag([.7, .7, .7, .003, .003, .003, .01]) * w.sum()
    prior = .39 if worn else .09
    rhs[6] += (prior-gap) * w.sum() * .01
    h[:3, :3] += (np.eye(3)*w.sum() - (ny.T*w) @ ny) * .58**2
    rhs[:3] += w @ np.cross(ny, nx) * .58**2
    if worn:
        # Loss can leave a wider gap. Constrain the same movement by
        # continuations of the finished walls on both sides of the break.
        from . import lips
        lx, ly, lnx, lny, good = lips.compare(left, right, u, v, pose)
        ln = unit(lnx+lny)[good]
        ld = dot((ly-lx)[good], ln)
        weight = .32 / (1 + (ld/.115)**2)
        mat = np.column_stack((np.cross(((lx+ly)*.5)[good] - origin, ln), ln))
        h[:6, :6] += (mat.T*weight) @ mat
        rhs[:6] -= (mat.T*weight) @ ld
    delta = np.linalg.solve(h, rhs)
    delta /= max(1., np.linalg.norm(delta[:3])/.08, np.linalg.norm(delta[3:6])/.55)
    rot = Rotation.from_rotvec(delta[:3]).as_matrix()
    updated = rigid(rot, delta[3:6] + origin - rot @ origin) @ pose
    limits = (.04, .62) if worn else (-.02, .36)
    return updated, np.clip(gap+delta[-1], *limits), np.linalg.norm(delta)


def _detrend(grid, ok, data):
    # Subtract the local trend at each depth separately. The sign of the
    # wall normal is arbitrary at every station, so exchange inner and outer
    # levels wherever the local convention changes.
    d, j = cKDTree(grid.centre).query(grid.centre, k=min(28, len(grid.centre)))
    flip = dot(grid.wall[:, None], grid.wall[j]) < 0
    depths = np.arange(5)
    idx = j[:, :, None]*5 + np.where(flip[:, :, None], 4-depths, depths)
    w = np.exp(-d*d/18)[:, :, None]*ok[idx]
    w /= np.maximum(w.sum(axis=1, keepdims=True), .001)
    smooth = np.einsum("ijk,ijkd->ikd", w, data[idx])
    return (data - smooth.reshape(data.shape))[ok]


def _agreement(x, y, target):
    power = .5 * np.mean(dot(x, x) + dot(y, y))
    corr = np.mean(dot(x, y)) / (power + 1.e-4)
    return float(corr), min(1., np.sqrt(power)/target)


def compare(left, right, fit):
    """Score the shared relief in both height and direction. A flat or
    repetitive section requires independent support for acceptance.
    """
    grid, ok, x, nx, y, ny = _pairs(left, right, fit.pose, fit.a, fit.b)
    if ok.sum() < 15 or ok.mean() < .80 or fit.clash > 8:
        return
    z = unit(nx+ny)
    gap = dot(y-x, z)[ok]
    da = np.abs(gap - np.median(gap))
    dd = np.linalg.norm(nx[ok]-ny[ok], axis=1)
    strong = np.clip(1-(dd/.26)**2, 0, 1) * np.clip(1-(da/.24)**2, 0, 1)
    height = np.column_stack((dot(x-grid.probes, z), dot(y-grid.probes, z)))
    matrix = _detrend(grid, ok, np.column_stack((nx, ny, height)))
    nc, ns = _agreement(matrix[:, :3], matrix[:, 3:6], .085)
    hc, hs = _agreement(matrix[:, 6:7], matrix[:, 7:], .03)
    fit.fine_corr = hc
    fit.normal_corr = nc
    fit.scatter = float(np.median(da))
    fit.texture_score = float(
        fit.length * (max(0., hc+.26)*hs)**1.4 * (max(0., nc+.30)*ns)**.75
        * (.4 + strong.sum()/len(ok))**1.5 * min(1., fit.coverage/.92)**3
        / (1 + (fit.wall_step/.34)**2 + (fit.scatter/.15)**2))


def review_geometry(left, right, fit):
    """Measure two discrepancies at the final placement for review only.

    Across the thickness, the two wall normals have opposite signs. A
    translation through both walls largely cancels when summing the two
    signed steps. Use only stations where both sides have valid readings.
    """
    from . import lips
    x, y, nx, ny, good = lips.compare(left, right, fit.a, fit.b, fit.pose)
    complete = good.all(axis=1)
    if complete.sum() >= 6:
        steps = dot(y-x, unit(nx+ny))
        delta = np.abs(steps[complete].sum(axis=1))
        fit.thickness_delta_mm = round(float(np.median(delta)), 4)
    # _pairs already opposes the second normal in the first sherd's frame.
    _, valid, _, a, _, b = _pairs(left, right, fit.pose, fit.a, fit.b)
    if valid.sum() >= 15 and valid.mean() >= .8:
        angle = np.arccos(np.clip(dot(a[valid], b[valid]), -1., 1.))
        fit.fracture_angle_deg = round(float(np.degrees(np.median(angle))), 4)
