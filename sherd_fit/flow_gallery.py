"""One reusable display mesh per active scan for offline neural pose review."""

import base64
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import io
import json

import numpy as np

from .flow_export import context_poses, pair_poses, seat_poses
from .geometry import checked_pose
from .models import _load
from .portable import _check, _glb, _viewer, LIMIT
from .reduction import triangle_budgets
from .study_models import _display, _transform


def _build(task):
    source, p, factor, budget = task
    # The saved display is in the original scan frame, before assembly.
    mesh = _load(source, dict(p, pose=np.eye(4)), factor)
    return _display((p["id"], mesh, budget))


def _layouts(data, centres):
    pieces = {p["id"]: p for p in data["pieces"]}
    audit = data["flow"]

    def convert(poses):
        return {i: _transform(t, centres[i]) for i, t in poses.items()}

    pairs = {}
    for row in audit["contacts"] + audit["held"]:
        a, b = row["a"], row["b"]
        if a not in centres or b not in centres:
            continue
        if row["state"] == "review":
            placed = pair_poses(row, pieces)
            left, right = placed[a], placed[b]
        else:
            left = checked_pose(pieces[a]["pose"], a)
            right = checked_pose(pieces[b]["pose"], b)
        views = {"fit": convert({a: left, b: right})}
        if row["state"] == "review" and "conflicts" in audit:
            whole = context_poses(data, row, pieces)
            if len(whole) > 2 and whole.keys() <= centres.keys():
                views["neighbours"] = convert(whole)
        for name, support in row["support"].items():
            if "pose" in support:
                views[name] = convert({a: left, b: left @ checked_pose(support["pose"], b)})
        pairs[a + "-" + b] = views
    frames = [convert(row["poses"]) for row in audit["observations"]]
    seats = []
    for seat in audit["seats"]:
        group = {i: pieces[i]["pose"] for i in seat["section"]}
        seats.append([convert(group), convert(seat_poses(seat, pieces, data["groups"]))])
    combinations = []
    for row in audit.get("combinations", []):
        poses = row["poses"]
        combinations.append([convert({i: poses[i] for i in row["start"]}), convert(poses)])
    return dict(pairs=pairs, frames=frames, seats=seats, combinations=combinations)


def prepare(source, data, workers, progress):
    audit = data["flow"]
    ids = {i for row in audit["observations"] for i in row["poses"]}
    ids.update(i for row in audit["contacts"] for i in (row["a"], row["b"]))
    inventory = [p for p in data["pieces"] if p["id"] in ids]
    if not inventory:
        return dict(notice="No active sherds to show in 3D.")
    progress("Building a rotatable copy for model comparisons")
    budgets = triangle_budgets(inventory)
    tasks = [(source, p, data["mm_per_unit"], budgets[p["id"]]) for p in inventory]
    if workers > 1:
        with ProcessPoolExecutor(min(workers, 4, len(tasks))) as pool:
            parts = list(pool.map(_build, tasks))
    else:
        parts = list(map(_build, tasks))
    objects, centres, checks = [], {}, {}
    for p, (key, mesh, centre, quality) in zip(inventory, parts, strict=True):
        centres[key], checks[key] = centre, quality
        objects.append((key, mesh, p["colour"], None))
    signature = sha256(json.dumps(audit, sort_keys=True, allow_nan=False).encode()).hexdigest()
    info = dict(tray=data["tray"], placements_sha256=signature, layout=dict(key="flow", trial=None),
                description="Sherd Fit · comparison",
                meaning="Centred inspection meshes for comparing predicted and measured positions.")
    raw = _glb(objects, info)
    if len(raw) > LIMIT:
        return dict(notice="These display meshes exceed the portable viewer budget. "
                           "The movement table and original scan measurements are available.")
    _check(io.BytesIO(raw), objects, file_type="glb")
    progress(f"Verified {len(parts)} rotatable comparison meshes")
    return dict(binary=base64.b64encode(raw).decode("ascii"), viewer=_viewer(), checks=checks,
                **_layouts(data, centres))
