"""Exclude selected regions from fitting while preserving the entire drawing.

Partition only boundary triangles. Keep every fragment in the guide's
original frame. Parent IDs supply the unsplit normals and author markings.
"""
from dataclasses import dataclass, replace

import numpy as np

from .geometry import Mesh


@dataclass
class Partition:
    mesh: Mesh
    parent: np.ndarray
    hidden: np.ndarray

    def reorder(self, order):
        # A repeat permutes the uncut drawing. Keep each child associated
        # with the same physical parent, in the new enumeration.
        inverse = np.empty_like(order)
        inverse[order] = np.arange(len(order))
        remap = inverse[self.parent]
        idx = np.argsort(remap, kind="stable")
        return Partition(Mesh(self.mesh.v, self.mesh.f[idx]), remap[idx], self.hidden[idx])


def _divide(polygon, axis, bound, sign):
    """Split one convex polygon at a plane, retaining the winding on both sides."""
    inside, outside = [], []
    a = polygon[-1]
    da = (a[axis]-bound)*sign
    for b in polygon:
        db = (b[axis]-bound)*sign
        if da*db < 0.:
            p = a + (da/(da-db))*(b-a)
            p[axis] = bound
            inside.append(p)
            outside.append(p)
        if db >= 0.:
            inside.append(b)
        if db <= 0.:
            outside.append(b)
        a, da = b, db
    # An entire face coincident with a boundary belongs to the selection.
    if all(v[axis] == bound for v in polygon):
        return polygon, []
    return inside, outside


def _cut(polygon, lo, hi):
    """Convex window clipping. Save offcuts to form the complementary surface."""
    keep = []
    active = polygon
    for side, direction in ((lo, 1.), (hi, -1.)):
        for axis, limit in enumerate(side):
            # Allow the clipping planes to coincide with vertices or edges.
            active, part = _divide(active, axis, limit, direction)
            if len(active) < 3:
                return [polygon], []
            if len(part) > 2:
                keep.append(part)
    return keep, active


def _divide_boundary(triangle, boxes):
    retained = [list(triangle)]
    removed = []
    for lo, hi in boxes:
        next_parts = []
        for piece in retained:
            keep, inside = _cut(piece, lo, hi)
            if len(inside):
                removed.append(inside)
            next_parts.extend(keep)
        retained = next_parts
    for hidden, polygons in [(False, retained), (True, removed)]:
        for polygon in polygons:
            for i in range(1, len(polygon)-1):
                yield hidden, (polygon[0], polygon[i], polygon[i+1])


def partition(mesh, boxes):
    low, high = mesh.v.min(axis=0), mesh.v.max(axis=0)
    boxes = np.asarray(sorted(boxes), dtype=float)
    # Interpolate from both limits so either extreme is reproduced exactly.
    boxes = low*(1.-boxes) + high*boxes
    xyz = mesh.v[mesh.f]
    mins, maxs = xyz.min(axis=1), xyz.max(axis=1)
    inside = np.zeros(len(xyz), bool)
    boundary = np.zeros(len(xyz), bool)
    for lo, hi in boxes:
        inside |= np.all((mins >= lo) & (maxs <= hi), axis=1)
        boundary |= np.all((maxs >= lo) & (mins <= hi), axis=1)
    boundary &= ~inside
    parent = np.flatnonzero(~boundary)
    hidden = inside[parent]
    extra, ids, flags = [], [], []
    for i in np.flatnonzero(boundary):
        for selected, triangle in _divide_boundary(xyz[i], boxes):
            extra.append(triangle)
            ids.append(i)
            flags.append(selected)
    vertices = mesh.v
    faces = mesh.f[parent]
    if extra:
        v = np.asarray(extra)
        area = np.linalg.norm(np.cross(v[:, 1]-v[:, 0], v[:, 2]-v[:, 0]), axis=1)
        positive = area > 0.
        vertices = np.vstack((vertices, v[positive].reshape(-1, 3)))
        faces = np.vstack((faces, np.arange(len(mesh.v), len(vertices)).reshape(-1, 3)))
        parent = np.r_[parent, np.array(ids)[positive]]
        hidden = np.r_[hidden, np.array(flags)[positive]]
    return Partition(Mesh(vertices, faces), parent, hidden)


def for_search(vessel):
    """Project only onto the portion left after clipping. Never use this for volume."""
    split = vessel.partition
    if split is None:
        return vessel
    keep = ~split.hidden
    parent = split.parent[keep]
    return replace(vessel, mesh=Mesh(split.mesh.v, split.mesh.f[keep]),
                   normals=vessel.normals[parent], flagged=vessel.flagged[parent], partition=None)


def material_groups(vessel):
    """Show drawing, author reconstruction and excluded patches in separate inks."""
    split = vessel.partition
    if split is None:
        return vessel.mesh, (~vessel.flagged, vessel.flagged)
    marked = vessel.flagged[split.parent]
    return split.mesh, (~marked & ~split.hidden, marked & ~split.hidden, split.hidden)
