"""Offline pictures of real, unwarped triangles in a shared camera.

A separate RGBA layer deliberately lets the viewer see sherds through the
reference. An actual intersection plane is rendered beside each candidate.
No vertices from either mesh are embedded in the HTML.
"""

from concurrent.futures import ProcessPoolExecutor
import base64
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, features
from scipy.ndimage import distance_transform_edt, find_objects

from .gallery import BACKGROUND, _encode
from .geometry import Mesh, move, unit
from .render import camera, font, render
from .sections import _slice


def _rgba(rgb, mask):
    rgba = rgb.convert("RGBA")
    rgba.putalpha(Image.fromarray(np.uint8(mask > 0)*255))
    buf = BytesIO()
    fmt = "webp" if features.check("webp") else "png"
    rgba.save(buf, format=fmt.upper(), quality=88)
    return f"data:image/{fmt};base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _anchors(labels, names):
    """A visible disk per scan, on the projected material itself."""
    positions = []
    for i, box in enumerate(find_objects(labels), 1):
        if box is None:
            continue
        small = (labels[box] == i)
        dist = distance_transform_edt(np.pad(small, 1))[1:-1, 1:-1]
        y, x = np.unravel_index(np.argmax(dist), dist.shape)
        if dist[y, x] < 7:
            continue
        positions.append([names[i-1], int(box[1].start+x), int(box[0].start+y)])
    return positions


def _profile(scene, vessel, scale):
    """Vertical cut along the dominant in-plan direction of the section.

    Work in the reference's own XYZ orientation. Use a plane at the
    median transverse coordinate, and fit the crop to the observed material.
    """
    xyz = [move(t, m.v) for m, t, _ in scene]
    cloud = np.vstack(xyz)
    pivot = np.median(cloud, axis=0)
    _, vectors = np.linalg.eigh(np.cov(cloud[:, :2].T))
    u = np.r_[vectors[:, -1], 0.]
    if u[np.argmax(np.abs(u))] < 0:
        u = -u
    axis = np.array([0., 0., 1.])
    basis = np.stack([u, np.cross(axis, u), axis])
    vertices = (cloud-pivot) @ basis.T
    offset = np.median(vertices[:, 1])
    origin = pivot+offset*basis[1]
    window = np.max(np.abs(vertices))*1.25+12.
    measured = []
    for x, (mesh, _, _) in zip(xyz, scene):
        local = Mesh((x-origin) @ basis.T, mesh.f)
        lines, _ = _slice(local, 0., window)
        if len(lines):
            measured.append(lines)
    if not measured:
        return None
    points = np.vstack(measured).reshape(-1, 2)
    lo, hi = points.min(axis=0), points.max(axis=0)
    size = np.array([1550, 510])
    ppm = min((size-90)/np.maximum(hi-lo+20., 20.))
    mid = (lo+hi)*.5
    margin = int(np.ceil(size.max()/ppm))
    canvas = Image.new("RGB", tuple(size), "#fcfbf8")
    pen = ImageDraw.Draw(canvas)
    step = 10 if ppm >= 2. else 25
    def project(xz):
        return (xz-mid)*[ppm, -ppm]+size*.5
    for value in range(-margin, margin+step, step):
        x, y = project(mid+value)
        pen.line((x, 0, x, size[1]), fill="#e3e5dc", width=2)
        pen.line((0, y, size[0], y), fill="#e3e5dc", width=2)
    def trace(lines, colour, width):
        for line in project(lines):
            pen.line(tuple(line.ravel()), fill=colour, width=width)
    model = vessel.mesh
    vv = (model.v*scale-origin) @ basis.T
    for selection, ink in [(~vessel.flagged, "#788795"), (vessel.flagged, "#d5912b")]:
        if selection.any():
            mm = Mesh(vv, model.f[selection])
            trace(_slice(mm, 0., window)[0], ink, 8)
    for lines in measured:
        trace(lines, "#005d54", 4)
    x1 = 32+round(ppm*step)
    pen.rectangle((17, 450, x1+128, 503), fill="#fcfbf8")
    pen.line((32, 477, x1, 477), fill="#183933", width=4)
    for x in (32, x1):
        pen.line((x, 466, x, 488), fill="#183933", width=3)
    pen.text((x1+12, 477), f"{step} mm", font=font(26, True), fill="#183933", anchor="lm")
    return dict(image=_encode(canvas), grid=step, origin_mm=origin.tolist(), axes=basis.tolist())


def _init(vessel, meshes, cfg, dims, views):
    global _state
    _state = vessel, meshes, cfg, dims, views


def _frames(job):
    vessel, meshes, cfg, dims, cameras = _state
    key, scale, positions, angles, detail = job
    result = {}
    scene = [(meshes[k], np.array(positions[k]), cfg[k]["colour"]) for k in positions]
    if detail:
        result["section"] = _profile(scene, vessel, scale)
    layers = {}
    for k in angles:
        az, el, ppm, focus = cameras[k]
        meta = {}
        if scene:
            rgb, _ = render(scene, dims, az, el, BACKGROUND, scale=ppm/scale,
                            focus=np.array(focus)*scale, samples=1, capture=meta)
            mask = meta["labels"]
            # Keep the edge of a bolder alternative in frame as well.
            points = np.vstack([move(t, mesh.v) for mesh, t, _ in scene])
            xy = points @ meta["projection"][:, :3].T + meta["projection"][:, 3]
            clipped = bool((xy < 0).any() or (xy >= np.asarray(dims)).any())
            layers[k] = dict(image=_rgba(rgb, mask), labels=_anchors(mask, list(positions)),
                             clipped=clipped)
        else:
            layers[k] = None
    result["views"] = layers
    return key, result


def _background(task):
    vessel, _, _, dims, cameras = _state
    az, el, ppm, focus = cameras[task]
    model = vessel.mesh
    scene = [(Mesh(model.v, model.f[indices]), np.eye(4), colour) for indices, colour in (
        (~vessel.flagged, "#aab9bd"), (vessel.flagged, "#efc48a")) if indices.any()]
    img = render(scene, dims, az, el, BACKGROUND, scale=ppm, focus=np.array(focus), samples=2)[0]
    return task, _encode(img)


def _cameras(vessel, quality, dims):
    result = {}
    count = {"quick": 8, "standard": 16, "fine": 24}[quality]
    for name, az, el in [("plan", 0, 90), ("base", 0, -90), ("side", 0, 2),
                         ("end", 90, 2), ("angle", -24, 27),
                         *[(f"r{i}", -24+i*360/count, 27) for i in range(1, count)]]:
        r = camera(az, el)
        points = vessel.mesh.v @ r.T
        low, high = points.min(axis=0), points.max(axis=0)
        centre = r.T @ (.5*(low+high))
        ppm = .86*min(dims/np.maximum(1., (high-low)[:2]))
        result[name] = (az, el, float(ppm), centre.tolist())
    return result


def _poses(group, row, cfg):
    transform = np.asarray(row["pose"])
    return {k: (transform @ (np.asarray(cfg[k]["pose"]) if cfg[k]["group"] else np.eye(4)))
            for k in group["members"]}


def build_gallery(source, data, vessel, trials, record, workers, quality, progress):
    dims = {"quick": (700, 540), "standard": (920, 700), "fine": (1160, 870)}[quality]
    cfg = {p["id"]: p for p in data["pieces"]}
    meshes = {k: Mesh.read(Path(source)/p["file"], data["mm_per_unit"]) for k, p in cfg.items()
              if p["status"] not in ("possible repeat", "set aside")}
    cameras = _cameras(vessel, quality, dims)
    basic = ["angle", "plan", "side", "end", "base"]
    jobs = []
    preferred = record["preferred"]
    for i, trial in enumerate(trials):
        positions = {}
        for row in record["sections"]:
            key = row["id"]
            if key in trial["selected"]:
                pose = trial["offers"][key][trial["selected"][key]]
                positions.update(_poses(row, pose, cfg))
        angles = list(cameras) if i == preferred else basic
        jobs.append((f"size{i}", trial["scale"], positions, angles, False))
    proposals = {}
    for row in record["sections"]:
        key = row["id"]
        first = row["choice"] if row["choice"] is not None else 0
        order = sorted(range(len(row["offers"])), key=lambda i: (i != first, i))
        proposals[key] = order[:3]
        for j in proposals[key]:
            poses = _poses(row, row["offers"][j], cfg)
            jobs.append((f"{key}-{j}", trials[preferred]["scale"], poses, basic, True))

    progress(f"Drawing {len(trials)} layouts, alternatives and cuts through the original triangles")
    args = vessel, meshes, cfg, dims, cameras
    pool = ProcessPoolExecutor(min(workers, 8), initializer=_init, initargs=args) if workers > 1 else None
    if not pool:
        _init(*args)
    try:
        run = pool.map if pool else map
        backgrounds = dict(run(_background, cameras))
        frames = {}
        for i, (name, frame) in enumerate(run(_frames, jobs), 1):
            frames[name] = frame
            if i % 10 == 0 or i == len(jobs):
                progress(f"Measured views {i}/{len(jobs)}")
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    return dict(dims=dims, cameras=cameras, backgrounds=backgrounds, frames=frames,
                proposals=proposals, basic=basic)


def write_page(folder, record, gallery):
    assets = Path(__file__).parent/"review"
    value = json.dumps({"record": record, "gallery": gallery}, ensure_ascii=False,
                       allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    text = ((assets/"vessel.html").read_text(encoding="utf-8")
            .replace("/*STYLES*/", (assets/"vessel.css").read_text(encoding="utf-8"))
            .replace("/*SCRIPT*/", (assets/"vessel.js").read_text(encoding="utf-8"))
            .replace("/*PAYLOAD*/", value))
    (folder/"review.html").write_text(text, encoding="utf-8")
    key = f"size{record['preferred']}"
    def layer(uri):
        return Image.open(BytesIO(base64.b64decode(uri.split(",", 1)[1]))).convert("RGBA")
    image = layer(gallery["backgrounds"]["angle"])
    foreground = gallery["frames"][key]["views"]["angle"]
    if foreground:
        image.alpha_composite(layer(foreground["image"]))
    image.thumbnail((102, 79), Image.Resampling.LANCZOS)
    image.convert("RGB").save(folder/"preview.png")
