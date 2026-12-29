"""Offline pictures of real, unwarped triangles in a shared camera.

A separate RGBA layer deliberately lets the viewer see sherds through the
reference. An actual intersection plane is rendered beside each candidate.
No vertices from either mesh are embedded in the HTML.
"""

from concurrent.futures import ProcessPoolExecutor
import base64
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, features
from scipy.ndimage import distance_transform_edt, find_objects, maximum_filter

from .gallery import BACKGROUND, _encode
from .geometry import Mesh, move
from .render import camera, font, render
from .sections import _slice
from .vessel_recheck import repeated_footprints
from .vessel_regions import material_groups
from .vessel_search import ReferenceIndex, display_choices, wall_readings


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
    model, parts = material_groups(vessel)
    vv = (model.v*scale-origin) @ basis.T
    for selection, ink in zip(parts, ["#788795", "#d5912b", "#8452a5"]):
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


def _guide_contacts(guide, scale, xyz, flagged, samples):
    """Store accepted projections in authored axes for offline area previews.

    Three little-endian uint16 values per contact. Keep pooled counts, never
    a mesh or the sherd coordinates. Amber matches go last for a union test.
    The preview bounds quantisation at half a tick on each axis.
    """
    span = np.asarray(guide.info["extent_mm"])
    normal = np.divide(xyz/scale, span, out=np.zeros_like(xyz), where=span > 0.)+.5
    if not np.all(np.isfinite(normal)) or np.any((normal < -1.e-6) | (normal > 1.+1.e-6)):
        raise RuntimeError("a guide contact lies outside the original drawing")
    ticks = np.rint(np.clip(normal, 0., 1.)*65535.).astype("<u2")
    ordered = np.vstack((ticks[~flagged], ticks[flagged]))
    return dict(samples=int(samples), marked=int(flagged.sum()),
                xyz=base64.b64encode(ordered.tobytes()).decode("ascii"))


def _samples(index, checks, surfaces, scale, tolerance, contacts=None):
    observed = []
    for i, (key, (pose, reading)) in enumerate(checks.items(), 1):
        sample = surfaces[key].transformed(np.asarray(pose))
        _, hit, close, flag, _, xyz = wall_readings(index, scale, sample, tolerance, projections=True)
        if contacts is not None:
            contacts[key] = _guide_contacts(index.vessel, scale, xyz[hit], flag[hit], len(hit))
        if (abs(float(hit.mean()) - reading["fraction"]) > 1.e-8
                or abs(float(close.mean()) - reading["close"]) > 1.e-8
                or abs(float((hit & flag).mean()) - reading["on_guess"]) > 1.e-8):
            raise RuntimeError(f"wall samples do not reproduce the reported position for {key}")
        observed.append((i, sample, np.where(hit, np.where(flag, 2, 1), 3)))
    return observed


def _dots(observed, meta, eye, ppm):
    """Draw only front-facing points on the visible sherd, with no infilling."""
    projection = meta["projection"]
    labels = meta["labels"]
    z = meta["depth"]
    h, w = labels.shape
    mask = np.zeros((h, w), dtype=np.uint8)
    for label, cloud, values in observed:
        xy = np.rint(cloud.points @ projection[:, :3].T + projection[:, 3]).astype(int)
        x, y = xy.T
        valid = (x >= 0) & (y >= 0) & (x < w) & (y < h) & (cloud.normals @ eye > .05)
        x, y = x[valid], y[valid]
        visible = ((labels[y, x] == label)
                   & (np.abs(z[y, x]-cloud.points[valid] @ eye) <= min(1.3, 1.4/ppm)))
        mask[y[visible], x[visible]] = values[valid][visible]
    mask = maximum_filter(mask, size=3)
    mask[labels == 0] = 0
    image = Image.fromarray(mask).convert("P")
    image.putpalette([0, 0, 0, 0, 96, 83, 207, 137, 29, 172, 33, 70])
    buf = BytesIO()
    image.save(buf, format="PNG", transparency=0, bits=2)
    return "data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode("ascii")


def _init(vessel, meshes, cfg, dims, views, index, surfaces, tolerance, coverage=None):
    global _state, _coverage
    _coverage = coverage
    _state = vessel, meshes, cfg, dims, views, index, surfaces, tolerance


def _frames(job):
    vessel, meshes, cfg, dims, cameras, index, surfaces, tolerance = _state
    key, scale, positions, angles, detail, checks = job
    contacts = {} if key.startswith("size") else None
    observed = _samples(index, checks, surfaces, scale, tolerance, contacts) if checks else []
    if checks and list(checks) != list(positions):
        raise RuntimeError("sample labels do not follow the order of rendered meshes")
    result = {} if contacts is None else {"contacts": contacts}
    scene = [(meshes[k], np.array(positions[k]), cfg[k]["colour"]) for k in positions]
    if detail:
        result["section"] = _profile(scene, vessel, scale)
    layers = {}
    if scene:
        points = np.vstack([move(t, mesh.v) for mesh, t, _ in scene])
    for k in angles:
        az, el, ppm, focus = cameras[k]
        meta = dict(want_depth=bool(observed))
        if scene:
            # A wall can extend beyond a hypothetical rim. Widen both
            # registered layers, retaining a margin for the numbers.
            basis = camera(az, el)
            offset = (points/scale - np.array(focus)) @ basis[:2].T
            spread = np.maximum(np.max(np.abs(offset), axis=0), .01)
            limit = float(.45*np.min(dims/spread))
            extra = {}
            if limit < ppm:
                ppm = limit
                extra = dict(ppm=ppm, background=_draw_guide(vessel, dims, az, el, ppm, focus))
            rgb, _ = render(scene, dims, az, el, BACKGROUND, scale=ppm/scale,
                            focus=np.array(focus)*scale, samples=1, capture=meta)
            mask = meta["labels"]
            # Save the projected bounds to zoom in without changing the pose.
            xy = offset*ppm + np.asarray(dims)/2
            if (xy < 0).any() or (xy >= np.asarray(dims)).any():
                raise RuntimeError(f"incomplete projection for {key} in view {k}")
            layers[k] = dict(image=_rgba(rgb, mask), labels=_anchors(mask, list(positions)),
                             dots=_dots(observed, meta, basis[2], ppm/scale) if observed else None,
                             bounds=[(xy.min(0)/dims).tolist(), (xy.max(0)/dims).tolist()],
                             **extra)
        else:
            layers[k] = None
    result["views"] = layers
    return key, result


def _coverage_dots(coverage, meta, az, el, ppm):
    """Show the original samples through a depth-tested overlay on the guide."""
    cloud, classes = coverage
    p = meta["projection"]
    eye = camera(az, el)[2]
    h, w = meta["labels"].shape
    x, y = np.rint(cloud.points @ p[:, :3].T + p[:, 3]).astype(int).T
    ok = (x >= 0) & (x < w) & (y >= 0) & (y < h) & (cloud.normals @ eye > .05)
    x, y = x[ok], y[ok]
    visible = np.abs(meta["depth"][y, x]-cloud.points[ok] @ eye) <= min(1.3, 1.4/ppm)
    layers = {}
    # Separate transparent layers let the reader hide the intermittent
    # points. A dot spans at most three pixels. Never fill between samples.
    colours = [(1, [110, 85, 153]), (2, [186, 72, 19]), (3, [0, 95, 79])]
    for key, values in classes.items():
        rows = []
        for category, rgb in colours:
            shown = visible & (values[ok] == category)
            mask = np.zeros((h, w), np.uint8)
            mask[y[shown], x[shown]] = 1
            dots = maximum_filter(mask, size=3)
            dots[meta["labels"] == 0] = 0
            image = Image.fromarray(dots).convert("P")
            image.putpalette([0, 0, 0] + rgb)
            buf = BytesIO()
            image.save(buf, format="PNG", transparency=0, bits=1)
            rows.append("data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode("ascii"))
        layers[key] = rows
    return layers


def _background(task):
    vessel, _, _, dims, cameras = _state[:5]
    capture = dict(want_depth=True) if _coverage and not task.startswith("r") else None
    img = _draw_guide(vessel, dims, *cameras[task], capture=capture)
    layers = _coverage_dots(_coverage, capture, *cameras[task][:3]) if capture else {}
    return task, img, layers


def _draw_guide(vessel, dims, az, el, ppm, focus, capture=None):
    model, parts = material_groups(vessel)
    scene = [(Mesh(model.v, model.f[indices]), np.eye(4), colour) for indices, colour in
             zip(parts, ["#aab9bd", "#efc48a", "#af91ce"]) if indices.any()]
    img = render(scene, dims, az, el, BACKGROUND, scale=ppm, focus=np.array(focus),
                 samples=2, capture=capture)[0]
    return _encode(img)


def _area_views(vessel):
    """Calibrate three straight-on views in the authored guide frame.

    The editor needs only a raster and the projected limits. A saved box
    follows those coordinates at any fitted size. Always start from the
    uncut drawing so existing exclusions can be revised.
    """
    output = []
    span = np.ptp(vessel.mesh.v, axis=0)
    for name, axes, az, el in [("Top", [0, 1], 0, 90), ("Side", [0, 2], 0, 0),
                                ("End", [1, 2], 90, 0)]:
        extent = span[axes]
        if min(extent) < 1.e-7:
            continue
        ppm = float(min(np.array([1030., 650.])/extent))
        pixels = extent*ppm
        size = tuple(max(60, int(np.ceil(k))+36) for k in pixels)
        frame = _draw_guide(replace(vessel, partition=None), size, az, el, ppm, np.zeros(3))
        output.append(dict(name=name, axes=axes, dims=size, ppm=ppm, image=frame))
    return output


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


def _checks(row, pose):
    return {key: (pose["pose"], pose["members"][key]) for key in row["members"]}


def build_gallery(source, data, vessel, trials, record, workers, quality, progress, groups):
    dims = {"quick": (700, 540), "standard": (920, 700), "fine": (1160, 870)}[quality]
    cfg = {p["id"]: p for p in data["pieces"]}
    meshes = {k: Mesh.read(Path(source)/p["file"], data["mm_per_unit"]) for k, p in cfg.items()
              if p["status"] not in ("possible repeat", "set aside")}
    cameras = _cameras(vessel, quality, dims)
    basic = ["angle", "plan", "side", "end", "base"]
    jobs = []
    detailed = [record] + ([record["alternative"]] if record["alternative"] else [])
    full = {r["preferred"] for r in detailed}
    for i, trial in enumerate(trials):
        positions, checks = {}, {}
        for row in record["sections"]:
            key = row["id"]
            if key in trial["selected"]:
                pose = trial["offers"][key][trial["selected"][key]]
                positions.update(_poses(row, pose, cfg))
                checks.update(_checks(row, pose))
        angles = list(cameras) if i in full else basic
        jobs.append((f"size{i}", trial["scale"], positions, angles, False, checks))
    proposals = {}
    for entry in detailed:
        preferred = entry["preferred"]
        for row in entry["sections"]:
            key = f'{preferred}:{row["id"]}'
            proposals[key] = display_choices(row["offers"], row["choice"])
            for j in proposals[key]:
                poses = _poses(row, row["offers"][j], cfg)
                jobs.append((f"{key}-{j}", trials[preferred]["scale"], poses, basic, True,
                             _checks(row, row["offers"][j])))

    for i, check in record.get("stability", {}).items():
        for j, test in enumerate(check["repeats"]):
            positions = {}
            for row in record["sections"]:
                pose = test["poses"].get(row["id"])
                if pose is not None:
                    positions.update(_poses(row, {"pose": pose}, cfg))
            jobs.append((f"repeat{i}-{j}", trials[int(i)]["scale"], positions, ["plan"], False, None))
        pair = check.get("pair")
        if pair:
            for lane in ("same", "mixed"):
                choice = pair[lane]["choice"]
                if not choice:
                    continue
                positions, checks = {}, {}
                for row in record["sections"]:
                    if row["id"] in choice:
                        pose = choice[row["id"]]
                        positions.update(_poses(row, pose, cfg))
                        checks.update(_checks(row, pose))
                jobs.append((f"pair{i}-{lane}", trials[int(i)]["scale"], positions, basic, False, checks))
    progress(f"Drawing {len(trials)} layouts, alternatives and cuts through the original triangles")
    surfaces = {p.key: p.test for group in groups for p in group.parts}
    coverage = repeated_footprints(groups, vessel, record)
    args = vessel, meshes, cfg, dims, cameras, ReferenceIndex(vessel), surfaces, record["tolerance_mm"], coverage
    pool = ProcessPoolExecutor(min(workers, 8), initializer=_init, initargs=args) if workers > 1 else None
    if not pool:
        _init(*args)
    try:
        run = pool.map if pool else map
        backgrounds, areas = {}, {}
        for view, background, layers in run(_background, cameras):
            backgrounds[view] = background
            if layers:
                areas[view] = layers
        frames = {}
        for i, (name, frame) in enumerate(run(_frames, jobs), 1):
            frames[name] = frame
            if i % 10 == 0 or i == len(jobs):
                progress(f"Measured views {i}/{len(jobs)}")
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    contacts = [frames[f"size{i}"].pop("contacts") for i in range(len(trials))]
    return dict(dims=dims, cameras=cameras, backgrounds=backgrounds, frames=frames, areas=areas,
                contacts=contacts,
                proposals=proposals, basic=basic, region_views=_area_views(vessel))


def _span_picture(scene, measurement):
    """Rotate the two witnessed tips into the image plane at true length."""
    v = np.vstack([m.v for m, _ in scene])
    a, b = v[measurement["vertices"]]
    width = measurement["measured_mm"]
    if width <= 0.:
        return None
    side = (b-a)/width
    centre = v.mean(axis=0)
    # Look across the measured line. Use the larger remaining variation
    # for the vertical axis to show a face rather than an edge if possible.
    planar = (v-centre) @ (np.eye(3) - np.outer(side, side))
    up = np.linalg.eigh(planar.T @ planar)[1][:, -1]
    if abs(up @ side) > .99:
        up = np.eye(3)[np.argmin(np.abs(side))]
    if up[np.abs(up).argmax()] < 0.:
        up = -up
    depth = np.cross(up, side)
    depth /= np.linalg.norm(depth)
    rotation = np.stack((side, depth, np.cross(side, depth)))
    pose = np.eye(4)
    pose[:3, :3] = rotation
    pose[:3, 3] = -rotation @ centre
    dims = (980, 490)
    capture = {}
    rendered, ppm = render([(m, pose, colour) for m, colour in scene],
                           dims, 0., 0., BACKGROUND, samples=2, capture=capture)
    tips = np.column_stack((move(pose, np.array([a, b])), np.ones(2)))
    xy = tips @ capture["projection"].T
    if not np.isclose(np.linalg.norm(xy[0]-xy[1])/ppm, width):
        raise ValueError("measured tips are out of the projection plane")
    return dict(image=_encode(rendered), ppm=ppm, tips=(xy/dims).tolist())


def span_pictures(tray, vessel, span):
    """Use real survey and guide triangles. Each image has its own scale."""
    colours = {p["id"]: p["colour"] for p in tray.record["pieces"]}
    photos = {"guide": _span_picture([(vessel.mesh, "#99aeae")], span["guide"])}
    for key in dict.fromkeys([span["single"], span["strongest"]]):
        test = span["measurements"][key]
        scene = [(tray.meshes[k], colours[k]) for k in test["members"]]
        photos[key] = _span_picture(scene, test)
    return photos


def write_page(folder, record, gallery):
    assets = Path(__file__).parent/"review"
    value = json.dumps({"record": record, "gallery": gallery}, ensure_ascii=False,
                       allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    text = ((assets/"vessel.html").read_text(encoding="utf-8")
            .replace("/*STYLES*/", (assets/"vessel.css").read_text(encoding="utf-8"))
            .replace("/*SCRIPT*/", (assets/"vessel.js").read_text(encoding="utf-8"))
            .replace("/*MOTION_SCRIPT*/", (assets/"movement.js").read_text(encoding="utf-8"))
            .replace("/*MODEL_SCRIPT*/", (assets/"study_models.js").read_text(encoding="utf-8"))
            .replace("/*CREDIT_SCRIPT*/", (assets/"credits.js").read_text(encoding="utf-8"))
            .replace("/*AREA_SCRIPT*/", (assets/"regions.js").read_text(encoding="utf-8"))
            .replace("/*PAYLOAD*/", value))
    (folder/"review.html").write_text(text, encoding="utf-8")
    key = f"size{record['preferred']}"
    def layer(uri):
        return Image.open(BytesIO(base64.b64decode(uri.split(",", 1)[1]))).convert("RGBA")
    foreground = gallery["frames"][key]["views"]["angle"]
    image = layer((foreground or {}).get("background", gallery["backgrounds"]["angle"]))
    if foreground:
        image.alpha_composite(layer(foreground["image"]))
    image.thumbnail((102, 79), Image.Resampling.LANCZOS)
    image.convert("RGB").save(folder/"preview.png")
