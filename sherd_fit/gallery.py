"""Offline inspection using orthographic views and per-pixel piece IDs.

The review travels without mesh files, a server, or client-side libraries.
A catalogue image is a view of an actual scan. Each rotation is rendered
from the original triangles with a common scale, never warped from another.
"""

import base64
from concurrent.futures import ProcessPoolExecutor
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image, features

from .geometry import Mesh, move, rigid
from .render import render
from .sections import detail


BACKGROUND = "#f6f5f0"
PRESETS = {
    "quick": (8, (624, 520), 1),
    "standard": (16, (912, 760), 2),
    "fine": (24, (1200, 1000), 2),
}


def _encode(image, label=False):
    data = BytesIO()
    if label:
        image.save(data, format="PNG")
        fmt = "png"
    elif features.check("webp"):
        image.save(data, format="WEBP", quality=86, method=4)
        fmt = "webp"
    else:
        image.save(data, format="JPEG", quality=90, optimize=True)
        fmt = "jpeg"
    return f"data:image/{fmt};base64," + base64.b64encode(data.getvalue()).decode("ascii")


def _thumbnail(task):
    source, piece, scale = task
    m = Mesh.read(source/piece["file"], scale)
    c = m.v.mean(axis=0)
    rotation = np.linalg.eigh(np.cov(m.v.T))[1][:, ::-1].T
    rotation[2] = np.cross(rotation[0], rotation[1])
    image, _ = render([(m, rigid(rotation, -rotation @ c), piece["colour"])],
                      (216, 162), 5, 72, background=BACKGROUND, samples=1)
    return piece["id"], _encode(image)


def _visibility(group, labels, projection, scale):
    # Prefer a view that sees both pieces close to the measured seam, not
    # simply the largest silhouette. A pixel map contains only visible clay.
    ids = {name: k for k, name in enumerate(group["members"], 1)}
    size = np.bincount(labels.ravel(), minlength=len(ids)+1)
    height, width = labels.shape
    region = int(np.clip(scale*8, 14, 90))
    visibility = {}
    for c in group["contacts"]:
        x, y = np.rint(projection @ np.r_[c["centre_mm"], 1.]).astype(int)
        local = labels[max(y-region, 0):min(y+region, height),
                       max(x-region, 0):min(x+region, width)]
        q = np.bincount(local.ravel(), minlength=len(ids)+1)
        a, b = ids[c["a"]], ids[c["b"]]
        visibility[c["id"]] = float(min(q[a], q[b]) + .0005*min(size[a], size[b]))
    return {name: int(size[k]) for name, k in ids.items()}, visibility


def _frames(task):
    source, group, pieces, factor, profile, frames, contacts = task
    ring, size, samples = PRESETS[profile]
    scene = []
    for p in pieces:
        mesh = Mesh.read(source/p["file"], factor)
        posed = Mesh(move(np.asarray(p["pose"]), mesh.v), mesh.f)
        scene.append((posed, np.eye(4), p["colour"]))
    lo = np.min([m.v.min(axis=0) for m, _, _ in scene], axis=0)
    hi = np.max([m.v.max(axis=0) for m, _, _ in scene], axis=0)
    focus = .5*(lo+hi)
    radius = max(np.linalg.norm(m.v[:, :2] - focus[:2], axis=1).max() for m, _, _ in scene)
    elevation = np.deg2rad(16.)
    height = (hi[2]-lo[2])*np.cos(elevation) + 2*radius*np.sin(elevation)
    fixed = .93 * min(size[0]/max(2*radius, .01), size[1]/max(height, .01))
    results = []
    for k in frames:
        top = k >= ring
        az = 24.+360*k/ring if not top else 24.
        el = 16. if not top else (86. if k == ring else -86.)
        info = {}
        pic, scale = render(scene, size, az, el, background=BACKGROUND, samples=samples,
                            scale=None if top else fixed, focus=None if top else focus, capture=info)
        index = info["labels"]
        # IDs are local to the group and are one-based. 0 means background.
        if len(pieces) <= 255:
            mask = Image.fromarray(index.astype(np.uint8))
        else:
            mask = Image.fromarray(np.stack([index % 256, index//256, index*0], axis=2)
                                   .astype(np.uint8))
        frame = dict(picture=_encode(pic), mask=_encode(mask, True),
                     projection=info["projection"].round(7).tolist(), scale=float(scale))
        results.append((group["id"], k, frame, _visibility(group, index, info["projection"], scale)))
    # Reuse the posed meshes that are already here for a turntable batch.
    by_id = {p["id"]: item for p, item in zip(pieces, scene)}
    details = {c["id"]: detail(c, by_id, profile, BACKGROUND, _encode) for c in contacts}
    return results, details


def pictures(source, data, workers, profile="standard", progress=print):
    ring, size, _ = PRESETS[profile]
    factor = data["mm_per_unit"]
    by_id = {p["id"]: p for p in data["pieces"]}
    views = {g["id"]: [None]*(ring+2) for g in data["groups"]}
    visible = {g["id"]: [None]*(ring+2) for g in data["groups"]}
    batches = []
    closeups = {}
    for group in data["groups"]:
        members = [by_id[k] for k in group["members"]]
        # Spread even a single large pot over the available workers.
        step = max(1, min(4, (ring+1+workers)//workers))
        starts = range(0, ring+2, step)
        for k, j in enumerate(starts):
            contacts = group["contacts"][k::len(starts)]
            batches.append((source, group, members, factor, profile,
                            range(j, min(j+step, ring+2)), contacts))
    batches.sort(key=lambda t: -sum(p["triangles"] for p in t[2]))
    tasks = [(source, p, factor) for p in data["pieces"]]
    pool = ProcessPoolExecutor(workers) if workers > 1 else None
    try:
        run = pool.map if pool else map
        progress("Rendering the scan inventory")
        thumbs = dict(run(_thumbnail, tasks))
        for ix, (batch, details) in enumerate(run(_frames, batches), 1):
            closeups.update(details)
            for group, k, frame, scores in batch:
                views[group][k] = frame
                visible[group][k] = scores
            if ix % 4 == 0 or ix == len(batches):
                progress(f"Rendered view sets {ix}/{len(batches)}")
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    best = {}
    for group, scores in visible.items():
        best[group] = {kind: {key: max(range(len(scores)), key=lambda k: scores[k][j][key])
                              for key in scores[0][j]}
                       for j, kind in enumerate(("members", "joins"))}
    return dict(size=size, ring=ring, thumbs=thumbs, views=views, best=best, pairs=closeups)


def thumbnail(gallery, dest):
    """Small lossless PNG for the native Windows result list."""
    if gallery["views"]:
        src = next(iter(gallery["views"].values()))[0]["picture"]
    else:
        src = next(iter(gallery["thumbs"].values()))
    im = Image.open(BytesIO(base64.b64decode(src.split(",", 1)[1])))
    im.thumbnail((118, 96), Image.Resampling.LANCZOS)
    im.save(dest)


def page(data, gallery):
    assets = Path(__file__).parent / "review"
    template = (assets / "index.html").read_text(encoding="utf-8")
    # No untrusted string becomes script, markup, a path or a fetched URL.
    payload = json.dumps(dict(record=data, gallery=gallery), ensure_ascii=True,
                         allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return (template.replace("/*STYLES*/", (assets/"style.css").read_text(encoding="utf-8"))
            .replace("/*SCRIPT*/", (assets/"app.js").read_text(encoding="utf-8"))
            .replace("/*SECTION_SCRIPT*/", (assets/"section.js").read_text(encoding="utf-8"))
            .replace("/*SHEET_SCRIPT*/", (assets/"sheet.js").read_text(encoding="utf-8"))
            .replace("/*PAYLOAD*/", payload))
