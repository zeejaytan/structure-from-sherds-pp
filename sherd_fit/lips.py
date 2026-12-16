"""Local extensions of the two finished surfaces to a proposed break.

A pair of smooth fracture faces can fit in many ways. The inside and
outside of the pot must each carry on across the break. No assumption that
the two walls are parallel, that a sherd is upright, or that the whole pot
is a body of revolution is needed for this test.
"""

from dataclasses import dataclass

import numpy as np

from .geometry import dot, move, unit


@dataclass
class Lips:
    points: np.ndarray
    normals: np.ndarray
    usable: np.ndarray


def _plane(index, origin, x, y, z):
    # Use the neighbourhood on the finished face, skipping the rounding
    # immediately at the lip. Interpolate each wall independently so that a
    # thick foot tapering into a thin bowl is allowed.
    d, k = index.surface.query(origin, k=min(192, len(index.scan.surface)))
    normal = index.scan.normals[k]
    points = index.scan.surface[k] - origin[:, None]
    u, v, h = (dot(points, axis[:, None]) for axis in (x, y, z))
    cos = dot(normal, z[:, None])
    weights = np.clip((cos - .80)*7., 0, 1) * np.exp(-.14*d*d)
    weights *= np.clip((np.max(np.where(cos > .82, v, -100), axis=1)[:, None]
                        - v - .24) / .45, 0, 1)
    design = np.stack((np.ones_like(h), u, v, .5*u*u, u*v, .5*v*v), axis=2)
    # Local quadratic height field with shrinkage on high curvatures.
    prior = np.diag([.001, .06, .06, 1.3, 1.3, 1.3])
    left = (design * weights[..., None]).transpose(0, 2, 1)
    sol = np.linalg.solve(left @ design + prior, left @ h[..., None])[..., 0]
    height, dx, dy = sol[:, :3].T
    usable = (weights.sum(axis=1) > 4) & (abs(height) < 1.8) & (dx*dx + dy*dy < .8)
    p = origin + height[:, None]*z
    n = unit(z - dx[:, None]*x - dy[:, None]*y)
    return p, n, usable


def estimate(index):
    edge = index.edge
    z = edge.wall
    x = unit(np.cross(edge.normal, z))
    y = np.cross(z, x)
    slope = dot(edge.normal, z) / np.maximum(dot(edge.normal, y), .48)
    offset = (z - slope[:, None]*y) * edge.width[:, None] / 2
    upper = _plane(index, edge.p + offset, x, y, z)
    lower = _plane(index, edge.p - offset, x, y, -z)
    return Lips(*(np.stack((a, b), axis=1) for a, b in zip(upper, lower)))


def compare(left, right, a, b, pose):
    """Coordinates and normals of the like walls, in left's frame."""
    rot = pose[:3, :3]
    flip = dot(left.edge.wall[a], right.edge.wall[b] @ rot.T) < 0
    side = np.array([0, 1]) ^ flip[:, None]
    li, ri = left.lips, right.lips
    x, nx, ok = li.points[a], li.normals[a], li.usable[a]
    y = move(pose, ri.points[b[:, None], side])
    ny = ri.normals[b[:, None], side] @ rot.T
    ok = ok & ri.usable[b[:, None], side]
    return x, y, nx, ny, ok
