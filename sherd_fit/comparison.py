"""Draw a revised fit against its predecessor, only after fitting is over.

A group can split, merge, disappear or change number. Compare by accession,
never by group number. A shared scan defines the entire rigid alignment.
Earlier poses do not enter registration, decision checking or model export.
"""

from concurrent.futures import ProcessPoolExecutor
import re

import numpy as np

from .gallery import BACKGROUND, _encode
from .geometry import Mesh, checked_pose, inverse, move
from .render import camera, render


def _groups(snapshot, ids):
    if not isinstance(snapshot, dict) or snapshot.keys() != ids:
        raise ValueError("comparison inventory does not match the tray")
    groups = {}
    for key, row in sorted(snapshot.items()):
        if row is None:
            continue
        if (not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], str)
                or not re.fullmatch("A[0-9]{2,6}", row[0])):
            raise ValueError(f"invalid earlier assembly for {key}")
        pose = checked_pose(row[1], key)
        if np.max(np.abs(pose[:3, 3])) > 1.e12:
            raise ValueError("earlier display coordinates are out of range")
        groups.setdefault(row[0], {})[key] = pose
    return groups


def _links(old, current):
    # Each shared sherd belongs to one comparison. Show every overlap
    # explicitly rather than choosing a successor for a split assembly.
    matched = set()
    for a, before in sorted(old.items()):
        matches = [b for b, after in current.items() if before.keys() & after.keys()]
        for b in matches or [None]:
            matched.add(b)
            yield a, b
    for b in sorted(current.keys()-matched):
        yield None, b


def _frames(before, after):
    size = (744, 518)
    frames = []
    for az, el in ((24, 18), (205, 18), (24, 85), (24, -85)):
        axes = camera(az, el)
        # Use the combined bounds. An independently fitted crop can disguise
        # the loss of a rim, the angle of a spout or a change in wall height.
        low, high = [], []
        for mesh, pose, _ in before+after:
            xyz = move(pose, mesh.v) @ axes.T
            low.append(xyz.min(axis=0))
            high.append(xyz.max(axis=0))
        lo, hi = np.min(low, axis=0), np.max(high, axis=0)
        focus = axes.T @ ((lo+hi)/2.)
        scale = .92 * min(size/np.maximum((hi-lo)[:2], .01))
        frames.append([_encode(render(scene, size, az, el, BACKGROUND,
                                      scale=scale, focus=focus, samples=2)[0])
                       if scene else None for scene in (before, after)])
    return frames


def _pair(task):
    source, factor, pieces, a, b, old, current = task
    shared = old.keys() & current.keys()
    anchor = max(sorted(shared), key=lambda i: pieces[i]["area_mm2"], default=None)
    align = current[anchor] @ inverse(old[anchor]) if anchor else np.eye(4)
    left, right = [], []
    motion = {}
    for key in sorted(old.keys() | current.keys()):
        p = pieces[key]
        mesh = Mesh.read(source/p["file"], factor)
        if key in old:
            left.append((mesh, align @ old[key], "#cabfab" if key in shared else "#c7683c"))
        if key in current:
            right.append((mesh, current[key], "#cabfab" if key in shared else "#278877"))
        if key in shared:
            delta = move(align @ old[key], mesh.v)-move(current[key], mesh.v)
            motion[key] = float(np.linalg.norm(delta, axis=1).max())
    before_only = sorted(old.keys()-shared)
    after_only = sorted(current.keys()-shared)
    if not before_only and not after_only and max(motion.values()) < .01:
        return {"before": a, "after": b}
    return dict(before=a, after=b, anchor=anchor, shared=len(shared),
                before_only=before_only, after_only=after_only,
                motion={k: round(v, 4) for k, v in motion.items() if k != anchor},
                views=_frames(left, right))


def compare(source, data, snapshot, workers, progress):
    pieces = {p["id"]: p for p in data["pieces"]}
    old = _groups(snapshot, pieces.keys())
    current = {g["id"]: {i: np.array(pieces[i]["pose"]) for i in g["members"]}
               for g in data["groups"]}
    tasks = [(source, data["mm_per_unit"], pieces, a, b, old.get(a, {}), current.get(b, {}))
             for a, b in _links(old, current)]
    progress("Comparing the two fits with a shared scale")
    if len(tasks) > 1 and workers > 1:
        with ProcessPoolExecutor(min(len(tasks), workers, 4)) as pool:
            pairs = list(pool.map(_pair, tasks))
    else:
        pairs = list(map(_pair, tasks))
    # Count each scan once even when several panels show the same split
    # or merge. A newly delivered scan was never loose on the earlier tray.
    released = [k for k, p in pieces.items() if snapshot[k] and not p["group"]]
    seated = [k for k, p in pieces.items()
              if not snapshot[k] and p["group"] and not p.get("added")]
    return dict(earlier=len(old), current=len(current), released=released, seated=seated,
                changed=[p for p in pairs if "views" in p],
                same=[p for p in pairs if "views" not in p])
