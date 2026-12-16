"""Match short sections of the ribbon across the whole tray.

Each section votes for a rigid map. Both senses of the wall normal are
tried, but only rotations that make the two broken faces oppose one another
are legal. Signatures are local. No shared scanner frame, bottom, vessel
count, file order, or precomputed symmetry axis is needed.
"""

from dataclasses import dataclass

import numpy as np
from scipy.fft import dct
from scipy.spatial import cKDTree

from .geometry import dot, unit


@dataclass
class Sections:
    idx: np.ndarray
    p: np.ndarray
    frame: np.ndarray
    signal: np.ndarray


def sections(edge, radius):
    """Estimate a tangent frame on the chord, then sample a small profile.

    The first axis follows the chord, the second points out of the break,
    the third runs across the wall. Using a chord instead of the point's
    own normal avoids rotating a whole hypothesis on one grain of clay.
    """
    if len(edge) < 8:
        return None
    d, j = cKDTree(edge.p).query(edge.p, k=min(110, len(edge)))
    delta = edge.p[j] - edge.p[:, None]
    n = edge.normal[j]
    w = edge.wall[j]
    align = dot(w, edge.wall[:, None])
    w = w * np.sign(align)[..., None]
    agree = dot(n, edge.normal[:, None])
    proximity = np.clip((np.abs(align) - .55) * 3, 0, 1) * np.clip((agree + .15) * 2, 0, 1)
    weight = proximity * np.clip(1.35 - d / radius, 0, 1)
    x = unit(np.cross(edge.normal, edge.wall))
    up = np.einsum("ik,ikj->ij", weight, w)
    for _ in range(2):
        u = dot(delta, x[:, None])
        x = unit(np.einsum("ik,ikj->ij", weight * np.tanh(3 * u / radius), delta))
    y = unit(np.cross(up, x))
    z = np.cross(x, y)
    frame = np.stack((x, y, z), axis=2)
    local = delta @ frame
    u = local[:, :, 0]
    mask = (proximity > .2) & (d < 1.4 * radius)
    enough = (np.max(np.where(mask, u, 0), axis=1) > .76 * radius)
    enough &= (np.min(np.where(mask, u, 0), axis=1) < -.76 * radius)
    enough &= (dot(y, edge.normal) > .4) & (np.abs(dot(z, edge.wall)) > .72)
    idx = np.flatnonzero(enough)
    if not len(idx):
        return None
    # Average each sample over a narrow band. Get shape, changes of break
    # inclination, wall thickness and twist, without walking a noisy outline.
    bands = np.linspace(-radius, radius, 9)
    dx = (u[idx, None, :] - bands[None, :, None]) / (.14 * radius)
    a = np.exp(-.5 * dx**2) * proximity[idx, None] * (d[idx, None] < radius * 1.43)
    a /= np.maximum(a.sum(axis=2, keepdims=True), 1.e-9)
    f = frame[idx]
    shape = a @ local[idx]
    direction = unit((a @ n[idx]) @ f)
    axis = unit((a @ w[idx]) @ f)
    width = (a @ edge.width[j[idx], None])[:, :, 0]
    signal = np.stack((shape[:, :, 1], shape[:, :, 2], direction[:, :, 0],
                       direction[:, :, 2], width, axis[:, :, 0], axis[:, :, 1]), axis=2)
    return Sections(idx, edge.p[idx], f, signal)


def _descriptor(signal):
    # Low-frequency cosine coefficients. Constant and linear offsets along
    # the chord should not carry votes. Thickness is allowed to taper.
    c = dct(signal, type=2, norm="ortho", axis=1) / np.sqrt(signal.shape[1])
    return np.column_stack((c[:, 2:6, 0] / [.29, .20, .15, .12],
                            c[:, 2:4, 1] / [.35, .22],
                            c[:, 1:6, 2] / .065,
                            c[:, :5, 3] / [.115, .07, .06, .06, .06],
                            c[:, :3, 4] / [.64, .37, .24],
                            c[:, 1, 5] / .055, c[:, 1, 6] / .07))


@dataclass
class Votes:
    i: np.ndarray
    j: np.ndarray
    a: np.ndarray
    b: np.ndarray
    r: np.ndarray
    distance: np.ndarray


def votes(edges, radius, workers=1, neighbors=20):
    parts = [(i, sections(e, radius)) for i, e in enumerate(edges)]
    parts = [(i, s) for i, s in parts if s is not None]
    if len(parts) < 2:
        return []
    which = np.concatenate([np.full(len(s.p), i) for i, s in parts])
    index = np.concatenate([s.idx for _, s in parts])
    signal = np.concatenate([s.signal for _, s in parts])
    frame = np.concatenate([s.frame for _, s in parts])
    tree = cKDTree(_descriptor(signal), leafsize=32)
    results = []
    for side in (1, -1):
        # Target x is reversed on like walls, preserved on unlike walls.
        # Normals of the break must oppose, wall normals must agree up to sign.
        transform = np.array([-side, -1, side])
        dual = signal[:, ::-side] * [-1, side, side, -side, 1, -1, -side]
        d, match = tree.query(_descriptor(dual), k=neighbors, workers=workers,
                              distance_upper_bound=7., eps=.15)
        src, rank = np.nonzero(np.isfinite(d))
        dst = match[src, rank]
        diff = which[src] != which[dst]
        src, dst, rank = src[diff], dst[diff], rank[diff]
        a = np.where(which[src] < which[dst], src, dst)
        b = np.where(which[src] < which[dst], dst, src)
        r = (frame[a] * transform) @ frame[b].transpose(0, 2, 1)
        results.append(Votes(which[a], which[b], index[a], index[b], r, d[src, rank]))
    return results
