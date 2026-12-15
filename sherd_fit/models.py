"""Lossless triangle membership and per-shard model export.

OBJ uses the millimetre display frame. GLB uses metres and the right-handed
Y-up glTF convention. Colours show scan identity, not recorded pigmentation.
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import ImageColor
import trimesh

from .geometry import Mesh, move
from .intake import digest

_TO_GLTF = np.array([[1., 0., 0.], [0., 0., 1.], [0., -1., 0.]])


def _load(source, piece, factor):
    path = source / piece["file"]
    if path.name != piece["file"] or digest(path) != piece["sha256"]:
        raise ValueError(f"scan changed during assembly: {path.name}")
    mesh = Mesh.read(path, factor)
    return Mesh(move(np.array(piece["pose"]), mesh.v), mesh.f)


def _obj_header(material, name, rgb):
    values = " ".join(f"{v/255.:.6f}" for v in rgb)
    material.write(f"newmtl {name}\nKd {values}\nKs 0.05 0.05 0.05\nNs 8\nd 1\n\n")


def _read_obj(path):
    """Read back the exact subset emitted below without welding vertices."""
    offset = 0
    with path.open(encoding="ascii") as stream:
        name, v, f = None, [], []
        for line in stream:
            if line.startswith("o "):
                if name:
                    yield name, _arrays(v, f, offset)
                    offset += len(v)
                name, v, f = line[2:].strip(), [], []
            elif line.startswith("v "):
                v.append(line[2:])
            elif line.startswith("f "):
                f.append(line[2:])
        if name:
            yield name, _arrays(v, f, offset)


def _arrays(v, f, offset):
    points = np.fromstring("".join(v), dtype=float, sep=" ").reshape(-1, 3)
    faces = np.fromstring("".join(f), dtype=int, sep=" ").reshape(-1, 3)
    return Mesh(points, faces - (offset+1))


def _error(reference, vertices, faces):
    if not np.array_equal(reference.f, faces) or reference.v.shape != vertices.shape:
        raise RuntimeError("triangle membership changed during export")
    delta = float(np.max(np.linalg.norm(reference.v - vertices, axis=1)))
    if not np.isfinite(delta) or delta > .0002:
        raise RuntimeError(f"export failed coordinate check: {delta:.6g} mm")
    return delta


def _verify(folder, expected, name, glb):
    maximum = 0.
    found = set()
    for key, m in _read_obj(folder / (name + ".obj")):
        if key in found or key not in expected:
            raise RuntimeError(f"unexpected OBJ object {key}")
        maximum = max(maximum, _error(expected[key], m.v, m.f))
        found.add(key)
    if found != set(expected):
        raise RuntimeError(f"missing OBJ objects in {name}")
    if glb:
        scene = trimesh.load(folder / (name + ".glb"), force="scene", process=False)
        if set(scene.graph.nodes_geometry) != set(expected):
            raise RuntimeError(f"GLB nodes do not match inventory in {name}")
        for key, reference in expected.items():
            transform, geom = scene.graph[key]
            m = scene.geometry[geom]
            xyz = move(transform, np.asarray(m.vertices)) @ _TO_GLTF * 1000
            maximum = max(maximum, _error(reference, xyz, m.faces))
    return maximum


def _write(task):
    source, folder, group, pieces, factor, glb = task
    name = group["id"]
    expected = {}
    files = [f"models/{name}.obj", f"models/{name}.mtl"]
    scene = trimesh.Scene()
    with (folder/(name+".obj")).open("w", encoding="ascii", newline="\n") as obj, \
            (folder/(name+".mtl")).open("w", encoding="ascii", newline="\n") as mtl:
        obj.write(f"# Sherd Fit. Millimetres, Z up. One object per accession.\nmtllib {name}.mtl\n")
        offset = 1
        for p in pieces:
            key = p["id"]
            m = _load(source, p, factor)
            expected[key] = m
            rgb = ImageColor.getrgb(p["colour"])
            _obj_header(mtl, key, rgb)
            obj.write(f"o {key}\ng {key}\nusemtl {key}\n")
            np.savetxt(obj, m.v, fmt="v %.9f %.9f %.9f")
            np.savetxt(obj, m.f + offset, fmt="f %d %d %d")
            offset += len(m.v)
            if glb:
                model = trimesh.Trimesh(vertices=m.v @ _TO_GLTF.T / 1000, faces=m.f,
                                        process=False)
                model.visual.vertex_colors = np.array((*rgb, 255), dtype=np.uint8)
                scene.add_geometry(model, node_name=key, geom_name=key)
    if glb:
        files.append(f"models/{name}.glb")
        payload = trimesh.exchange.gltf.export_glb(scene, include_normals=True)
        (folder/(name+".glb")).write_bytes(payload)
    maximum = _verify(folder, expected, name, glb)
    lo = np.min([m.v.min(axis=0) for m in expected.values()], axis=0)
    hi = np.max([m.v.max(axis=0) for m in expected.values()], axis=0)
    return files, maximum, (hi-lo).round(3).tolist()


def write_models(source, directory, data, workers, glb=True, progress=print):
    if not data["groups"]:
        return
    folder = directory / "models"
    folder.mkdir()
    by_id = {p["id"]: p for p in data["pieces"]}
    tasks = [(Path(source), folder, g, [by_id[i] for i in g["members"]],
              data["mm_per_unit"], glb) for g in data["groups"]]
    count = min(workers, len(tasks), 4)
    pool = ProcessPoolExecutor(count) if count > 1 else None
    try:
        results = pool.map(_write, tasks) if pool else map(_write, tasks)
        for g, (files, maximum, spans) in zip(data["groups"], results):
            g.update(models=files, max_export_error_mm=maximum, extents_mm=spans)
            progress(f"Verified {g['id']} against all original triangles")
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
