"""Small, self-contained 3D inspection copies for disconnected review.

Only the display geometry is simplified. The separate full-detail export
has already been re-read against every source triangle.
"""

import base64
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import struct

import numpy as np
from PIL import Image, ImageColor
from scipy.spatial import cKDTree
import trimesh

from .geometry import Mesh, move
from .intake import digest
from .models import _TO_GLTF, _error, _load
from .reduction import reduce_mesh, triangle_budgets
from .render import render


LIMIT = 4_500_000
GUIDE = "Reference_guide"


def _normals(mesh):
    a, b, c = mesh.v[mesh.f].transpose(1, 0, 2)
    normal = np.cross(b-a, c-a)
    sums = np.zeros_like(mesh.v, dtype=float)
    for index in mesh.f.T:
        np.add.at(sums, index, normal)
    length = np.linalg.norm(sums, axis=1)
    sums[length == 0] = [0., 0., 1.]
    return sums / np.where(length > 0, length, 1.)[:, None]


def _rounded(data, pad):
    return data+pad*((-len(data)) % 4)


def _glb(objects, record):
    """Write a small subset of glTF 2.0 which the offline viewer can also read.

    One indexed triangle primitive per named node. No transforms, external
    URIs, textures or compression libraries. Colours in baseColorFactor
    are linear. The independently removable guide is the last node.
    """
    meshes, nodes, views, accessors, colours = [], [], [], [], []
    binary = bytearray()

    def array(values, vector=True, bounds=False):
        index = len(views)
        code = 5126 if vector else (5123 if values.max() < 65535 else 5125)
        data = np.asarray(values, dtype={5126: "<f4", 5123: "<u2", 5125: "<u4"}[code])
        views.append(dict(buffer=0, byteOffset=len(binary), byteLength=data.nbytes,
                          target=34962 if vector else 34963))
        binary.extend(_rounded(data.tobytes(), b"\0"))
        spec = dict(bufferView=index, componentType=code, count=len(data) if vector else data.size,
                    type="VEC3" if vector else "SCALAR")
        if bounds:
            spec.update(min=data.min(axis=0).tolist(), max=data.max(axis=0).tolist())
        accessors.append(spec)
        return index

    for n, (key, mesh, colour, group) in enumerate(objects):
        guide = key == GUIDE
        rgb = np.array(ImageColor.getrgb(colour), float)/255.
        linear = np.where(rgb < .04045, rgb/12.92, ((rgb+.055)/1.055)**2.4)
        pbr = dict(baseColorFactor=[*linear.tolist(), .22 if guide else 1.],
                   metallicFactor=0., roughnessFactor=.86)
        colours.append(dict(name="Hypothetical guide" if guide else key, doubleSided=True,
                            alphaMode="BLEND" if guide else "OPAQUE", pbrMetallicRoughness=pbr))
        attributes = dict(POSITION=array(mesh.v @ _TO_GLTF.T / 1000., bounds=True),
                          NORMAL=array(_normals(mesh) @ _TO_GLTF.T))
        primitive = dict(attributes=attributes, indices=array(mesh.f, False), material=n, mode=4)
        meshes.append(dict(name=key, primitives=[primitive]))
        extra = dict(role="hypothesis" if guide else "display copy", colour=colour)
        if group:
            extra["section"] = group
        nodes.append(dict(name=key, mesh=n, extras=extra))
    scene = dict(name=record["description"], nodes=list(range(len(nodes))))
    history = dict(tray=record["tray"], units="metres", purpose="Visual inspection only",
                   placement_sha256=record["placements_sha256"], layout=record["layout"]["key"],
                   meaning=record["meaning"])
    if record["layout"]["trial"] is not None:
        history.update(study_sha256=record["vessel_sha256"], guide_scale=record["layout"]["scale"])
    root = dict(asset=dict(version="2.0", generator="Sherd Fit · reduced inspection copy",
                           extras=history),
                scene=0, scenes=[scene], nodes=nodes, meshes=meshes, accessors=accessors,
                materials=colours, bufferViews=views, buffers=[dict(byteLength=len(binary))])
    doc = _rounded(json.dumps(root, allow_nan=False, separators=(",", ":")).encode("utf8"), b" ")
    return (struct.pack("<4sIII4s", b"glTF", 2, 28+len(doc)+len(binary), len(doc), b"JSON")+doc
            + struct.pack("<I4s", len(binary), b"BIN\0")+binary)


def _check(path, objects, *, file_type=None):
    scene = trimesh.load(path, file_type=file_type, force="scene", process=False)
    if sorted(scene.graph.nodes_geometry) != sorted(k for k, *_ in objects):
        raise RuntimeError("wrong object list in inspection copy")
    for key, mesh, *_ in objects:
        t, geom = scene.graph[key]
        model = scene.geometry[geom]
        xyz = move(t, np.asarray(model.vertices)) @ _TO_GLTF * 1000.
        _error(mesh, xyz, model.faces)


def _distances(source, target):
    """Upper bounds on point to surface distance at fixed area samples."""
    points = source.sample(2048, 374)[0]
    faces = target.v[target.f]
    k = min(len(faces), 24)
    near = cKDTree(faces.mean(axis=1)).query(points, k=k)[1]
    sample = np.repeat(points, k, axis=0)
    p = trimesh.triangles.closest_point(faces[near.ravel()], sample)
    delta = np.linalg.norm(sample-p, axis=1).reshape(-1, k).min(axis=1)
    return dict(p95_mm=float(np.percentile(delta, 95)), max_mm=float(delta.max()))


def _reduce(mesh, target):
    small = reduce_mesh(mesh, max(4, min(target, len(mesh.f)//2)))
    return small, dict(source_faces=len(mesh.f), display_faces=len(small.f),
                       source_to_copy=_distances(mesh, small), copy_to_source=_distances(small, mesh))


def _scan(task):
    source, piece, factor, target = task
    return _reduce(_load(source, piece, factor), target)


def _viewer():
    base = Path(__file__).parent/"review"
    text = (base/"model.html").read_text(encoding="utf8")
    return (text.replace("/*STYLE*/", (base/"model.css").read_text(encoding="utf8"))
            .replace("/*SCRIPT*/", (base/"model.js").read_text(encoding="utf8")))


def _page(folder, record, binary):
    data = json.dumps(record, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    page = (_viewer().replace("/*GLB*/", base64.b64encode(binary).decode("ascii"))
            .replace("/*RECORD*/", data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")))
    (folder/"review.html").write_text(page, encoding="utf8")


def create_preview(source, folder, factor, pieces, guide, info, workers, progress):
    progress("Preparing an inspection copy of each sherd")
    budgets = triangle_budgets(pieces)
    tasks = [(source, p, factor, budgets[p["id"]]) for p in pieces]
    count = min(4, workers, len(tasks))
    if count > 1:
        with ProcessPoolExecutor(count) as pool:
            scans = list(pool.map(_scan, tasks))
    else:
        scans = list(map(_scan, tasks))
    objects = []
    checks = {}
    for piece, (mesh, result) in zip(pieces, scans, strict=True):
        key = piece["id"]
        objects.append((key, mesh, piece["colour"], piece["group"]))
        checks[key] = result
    scene = [(m, np.eye(4), c) for _, m, c, _ in objects]
    image, _ = render(scene, (760, 470), 14., 42., samples=2)
    image.thumbnail((118, 96), Image.Resampling.LANCZOS)
    image.save(folder/"preview.png")
    info["display_check"] = dict(samples_each_way=2048, method="24 closest face centres, then points on "
                                 "those triangles. Sampled upper bounds, not a tolerance.", objects=checks)
    packs = {"Sherds.glb": list(objects)}
    if guide is not None:
        progress("Keeping the guide separate from all measured pieces")
        ref = Mesh(guide.mesh.v * info["layout"]["scale"], guide.mesh.f)
        reduced, checks[GUIDE] = _reduce(ref, 25000)
        objects.append((GUIDE, reduced, "#6f9caa", None))
        packs["With-guide.glb"] = objects
    # Border-heavy sheets may resist contraction. Never silently return a
    # full model to a desktop client in place of the requested visual copy.
    payload = b""
    for name, items in packs.items():
        if sum(24*len(m.v)+6*len(m.f) for _, m, *_ in items) <= LIMIT:
            candidate = _glb(items, info)
            if len(candidate) <= LIMIT:
                (folder/name).write_bytes(candidate)
                _check(folder/name, items)
                info["portable"][name] = dict(sha256=digest(folder/name), bytes=len(candidate))
                payload = candidate
                continue
        info["notice"] = ("Too many protected edges for a compact guide overlay." if payload else
                          "Too many protected edges for a compact model. Use the full models instead.")
        break
    _page(folder, info, payload)
    progress("Verified the display objects" if payload else info["notice"])
