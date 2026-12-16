"""Blind, reproducible tray construction. The solver gets only an anonymous folder.

Reference pose files are not opened until after the result has been frozen.
The release membership list and eligible file existence are fixed in advance.
All intermediate meshes belong to the node's temporary volume.
"""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
import time

import numpy as np

from hpc.analysis.tray_benchmark import load_pot, scramble
from sherd_fit.geometry import Mesh, angle, inverse, move
from sherd_fit.engine import solve
from sherd_fit.intake import paths_in


@dataclass
class Entry:
    source: str
    number: int
    mesh: Path
    reference: Path
    anonymous: str
    transform: np.ndarray | None = None


def write_ply(path, mesh):
    """Preserve both winding and point precision. No comments, original
    filenames, textures, IDs or matrices travel with a test scan.
    """
    n, m = len(mesh.v), len(mesh.f)
    header = ("ply\nformat binary_little_endian 1.0\n"
              f"element vertex {n}\nproperty double x\nproperty double y\nproperty double z\n"
              f"element face {m}\nproperty list uchar int vertex_indices\nend_header\n")
    faces = np.empty(m, dtype=[("count", "u1"), ("face", "<i4", (3,))])
    faces["count"] = 3
    faces["face"] = mesh.f
    with path.open("wb") as stream:
        stream.write(header.encode("ascii"))
        mesh.v.astype("<f8").tofile(stream)
        faces.tofile(stream)


def _anonymous(task):
    item, path, seed = task
    mesh, item.transform = scramble(Mesh.read(item.mesh), np.random.default_rng(seed))
    write_ply(path / item.anonymous, mesh)
    return item


def stage(path, tags, seed, workers, limit=None, omit=()):
    rows, graphs = [], {}
    if not tags or len(set(tags)) != len(tags):
        raise ValueError("use one entry per source vessel")
    for tag in tags:
        pieces, graphs[tag] = load_pot(tag)
        rows.extend((tag, i, mesh, gt) for i, mesh, gt in pieces if f"{tag}/{i}" not in omit)
    rng = np.random.default_rng(seed)
    if limit is not None and not 1 <= limit <= len(rows):
        raise ValueError(f"cannot draw {limit} pieces from {len(rows)}")
    selected = rng.permutation(len(rows))[:limit]
    tasks = [(Entry(*rows[ix], f"scan-{k:03}.ply"), path, int(rng.integers(2**62)))
             for k, ix in enumerate(selected, 1)]
    path.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(workers) as pool:
        entries = list(pool.map(_anonymous, tasks))
    return {e.anonymous: e for e in entries}, graphs


def freeze(result):
    """Small, independent readout also usable for solver-only experiments."""
    return dict(groups=[dict(
        members={result.pieces[i].name: t.tolist() for i, t in g.poses.items()},
        links=[[result.pieces[f.i].name, result.pieces[f.j].name] for f in g.joins]
    ) for g in result.groups], loose=[result.pieces[i].name for i in result.loose],
        counts=result.counts, timings=result.timings)
