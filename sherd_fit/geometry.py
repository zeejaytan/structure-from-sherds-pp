"""Geometry shared by intake, rigid registration and export.

Transforms use column vectors: T_ab takes points in b into frame a. Arrays of
points have one point per row. Lengths throughout fitting are millimetres.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh


def dot(a, b):
    return np.einsum("...i,...i->...", a, b)


def unit(v):
    return v / np.maximum(1.e-12, np.linalg.norm(v, axis=-1, keepdims=True))


def rigid(r, t):
    out = np.eye(4)
    out[:3, :3] = r
    out[:3, 3] = t
    return out


def inverse(t):
    r = t[:3, :3].T
    return rigid(r, -r @ t[:3, 3])


def checked_pose(raw, name):
    """Validate a rigid transform supplied by an offline record."""
    try:
        t = np.asarray(raw, dtype=float)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid pose for {name}") from exc
    if (t.shape != (4, 4) or not np.all(np.isfinite(t))
            or not np.allclose(t[3], [0, 0, 0, 1], rtol=0, atol=1.e-8)
            or np.max(np.abs(t[:3, :3])) > 1.000001
            or not np.allclose(t[:3, :3].T @ t[:3, :3], np.eye(3), rtol=0, atol=1.e-7)
            or np.linalg.det(t[:3, :3]) < 0):
        raise ValueError(f"pose is not a rigid movement for {name}")
    return t


def move(t, p):
    return p @ t[:3, :3].T + t[:3, 3]


def angle(r):
    return np.degrees(np.arccos(np.clip((np.trace(r) - 1) / 2, -1, 1)))


@dataclass
class Mesh:
    v: np.ndarray
    f: np.ndarray

    @classmethod
    def read(cls, path: Path, mm_per_unit=1.0):
        # A file is one accession, even when a scanner split the mesh by
        # material. The geometry never needs external textures or links.
        obj = trimesh.load(path, process=False, skip_materials=True,
                           maintain_order=True, allow_remote=False)
        if isinstance(obj, trimesh.Scene):
            obj = obj.to_geometry()
        if not isinstance(obj, trimesh.Trimesh) or len(obj.faces) < 1:
            raise ValueError(f"{path.name} has no triangle surface")
        v = np.array(obj.vertices, float) * mm_per_unit
        f = np.array(obj.faces, np.int32)
        if (not np.isfinite(v).all() or f.min() < 0 or f.max() >= len(v)
                or not np.isfinite(mm_per_unit) or mm_per_unit <= 0):
            raise ValueError(f"{path.name} has invalid coordinates, units or face indices")
        keep, remap = np.unique(f.ravel(), return_inverse=True)
        return cls(v[keep], remap.reshape(f.shape).astype(np.int32))

    def sample(self, count, seed=0):
        """Stratified by triangle area. A change of incoming pose does not
        change the draw. Do not use scanner vertex density as area."""
        tris = self.v[self.f]
        a = tris[:, 0]
        b = tris[:, 1] - a
        c = tris[:, 2] - a
        n = np.cross(b, c)
        cumulative = np.cumsum(np.linalg.norm(n, axis=1) * .5)
        area = cumulative[-1]
        if not np.isfinite(area) or area <= 0:
            raise ValueError("mesh has no measurable surface area")
        if dot(n, a - self.v.mean(axis=0)).sum() < 0:
            n *= -1
        size = int(count(area) if callable(count) else count)
        rng = np.random.default_rng(seed)
        i = np.searchsorted(cumulative, (np.arange(size) + rng.random(size)) * (area / size))
        rng.shuffle(i)
        u, v = rng.random((2, size, 1))
        u = np.sqrt(u)
        p = a[i] + (b[i] * (1 - v) + c[i] * v) * u
        return p, unit(n[i]), area
