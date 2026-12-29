"""Localise potential interpenetrations in an exported assembly.

The section check uses the same points, triangle thresholds and winding
tests as the guide study. No guide is needed. Use the saved section frame
for the test and add any display translation only to the reported pin.
"""

from collections import deque
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby
import numpy as np
from trimesh.triangles import closest_point

from .geometry import Mesh
from .mapping import section_screen
from .models import _load
from .overlap import RADIUS
from .sections import plane
from .vessel import measures


def _check(args):
    path, factor = args
    return measures(Mesh.read(path, factor))


def _foot(mesh, point, distance):
    """Locate a closest point, checking the result against the independent distance."""
    tri = mesh.v[mesh.f]-point
    # No triangle outside this cube can attain the known minimum.
    lim = distance+1.e-7
    near = tri[((tri.min(1) <= lim) & (tri.max(1) >= -lim)).all(1)]
    if not len(near):
        return None
    with np.errstate(divide="ignore", invalid="ignore"):
        q = closest_point(near, np.zeros((len(near), 3)))
    # A degenerate triangle may only contribute a segment or a single point.
    edge = np.roll(near, -1, axis=1)-near
    t = -(edge*near).sum(2)/np.maximum((edge*edge).sum(2), 1.e-30)
    segments = near+np.clip(t, 0, 1)[:, :, None]*edge
    candidates = np.vstack((q, segments.reshape(-1, 3)))
    err = abs(np.linalg.norm(candidates, axis=1)-distance)
    ok = np.flatnonzero(err < 1.e-7)
    if not len(ok):
        return None
    return candidates[ok[err[ok].argmin()]]


def _cuts(meshes, hit):
    """One plane through both closest points plus a perpendicular view.

    In the collinear case use a deterministic perpendicular. A missing
    closest point suppresses the figure only, never its warning.
    """
    point = np.array(hit["point"])
    feet = [_foot(m, point, r["distance"]) for m, r in zip(meshes, hit["surfaces"])]
    if any(f is None for f in feet):
        return None
    a, b = feet
    x = a/np.linalg.norm(a)
    y = np.cross(b, x)
    if np.linalg.norm(y) < 1.e-9:
        y = np.cross(np.eye(3)[np.argmin(abs(x))], x)
    y /= np.linalg.norm(y)
    z = np.cross(x, y)
    radius = float(max(6, np.ceil(1.6*max(s["distance"] for s in hit["surfaces"]))))
    views = []
    for basis in (np.array([x, y, z]), np.array([x, z, -y])):
        lines = [plane(Mesh((m.v-point) @ basis.T, m.f), 0., radius) for m in meshes]
        views.append(dict(basis=basis.tolist(), lines=lines))
    xy = np.array(feet) @ np.array([x, z]).T
    return dict(radius_mm=radius, feet_mm=xy.tolist(), views=views)


def _path(start, end, graph):
    """Shortest chain of saved joins, with deterministic ties."""
    todo = deque([[start]])
    seen = {start}
    while todo:
        path = todo.popleft()
        if path[-1] == end:
            return path
        for k in sorted(graph[path[-1]]-seen):
            seen.add(k)
            todo.append(path+[k])
    return []


def inspect_sections(source, data, placed, offsets, workers, progress):
    """Test pairs within exported sections only. Preserve every saved pose."""
    progress("Checking possible overlaps within the exported sections")
    records = {p["id"]: p for p in data["pieces"]}
    graph = {p["id"]: set() for p in placed}
    slots = {p["id"]: p["group"] for p in placed if p["group"]}
    for group in data["groups"]:
        for c in group.get("contacts", []):
            a, b = c["a"], c["b"]
            if a in slots and slots.get(b) == slots[a]:
                graph[a].add(b)
                graph[b].add(a)
    order = {k: i for g in data["groups"] for i, k in enumerate(g["members"])}
    active = sorted(slots, key=lambda k: (slots[k], order[k]))
    factor = data["mm_per_unit"]
    tasks = [(source/records[k]["file"], factor) for k in active]
    if workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(min(workers, len(tasks))) as pool:
            pieces = dict(zip(active, pool.map(_check, tasks)))
    else:
        pieces = dict(zip(active, map(_check, tasks)))
    notes = []
    counts = dict(tested=0, skipped=0, crossings=0)
    for slot, keys in groupby(active, key=slots.__getitem__):
        meshes = {k: _load(source, records[k], factor) for k in keys}
        items = [(k, slot, m, pieces[k]["closed"]) for k, m in meshes.items()]
        result = section_screen(items, pieces)
        counts["tested"] += result["tested"]
        counts["skipped"] += result["skipped"]
        counts["crossings"] += len(result["crossings"])
        for hit in result["found"]+result["suspected"]:
            a, b = hit["first"], hit["second"]
            point = np.array(hit["point"])+np.asarray(offsets.get(slot, [0., 0., 0.]))
            notes.append(dict(**hit, section=slot, path=_path(a, b, graph),
                              open_scans=[k for k in (a, b) if not pieces[k]["closed"]],
                              model_point_mm=point.tolist(), cut=_cuts([meshes[a], meshes[b]], hit)))
    notes.sort(key=lambda h: (h["section"], h["first"], h["second"]))
    progress(f"Found {len(notes)} possible overlaps for review")
    return dict(**counts, minimum_mm=RADIUS, warnings=notes)
