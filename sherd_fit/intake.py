"""Read each sherd independently. File names are only for the inventory."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np

from .contact import Index
from .geometry import Mesh
from .walls import trace

UNITS = {"mm": 1., "cm": 10., "m": 1000., "in": 25.4}
EXTENSIONS = (".obj", ".ply", ".stl")


@dataclass(frozen=True)
class Piece:
    path: Path
    digest: str
    vertices: int
    faces: int
    extent: float
    area: float
    thickness: float | None
    section_count: int

    @property
    def name(self):
        return self.path.name


def paths_in(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise ValueError(f"input directory does not exist: {folder}")
    files = sorted((f for f in folder.iterdir() if f.is_file()
                    and f.suffix.lower() in EXTENSIONS and not f.name.startswith(".")),
                   key=lambda p: (p.name.casefold(), p.name))
    if not files:
        raise ValueError(f"no OBJ, PLY or STL meshes directly in {folder}")
    return files


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(1024*1024), b""):
            h.update(data)
    return h.hexdigest()


def _process(task):
    path, factor = task
    try:
        fingerprint = digest(path)
        mesh = Mesh.read(path, factor)
        centre = mesh.v.mean(axis=0)
        # Diameter of the bounding sphere about the sampled vertex mean.
        extent = float(2*np.max(np.linalg.norm(mesh.v - centre, axis=1)))
        if extent < 1. or extent > 3000.:
            raise ValueError(f"extent about {extent:.4g} mm. Check --units and mesh outliers")
        scan = trace(mesh)
        n = len(scan.edge)
        width = float(np.median(scan.edge.width)) if n else None
        piece = Piece(path, fingerprint, len(mesh.v), len(mesh.f), extent, float(scan.area), width, n)
        return piece, scan, Index(scan).lips
    except Exception as exc:
        raise ValueError(f"cannot prepare {path.name}: {exc}") from exc


def prepare(paths, factor, workers, progress):
    if not paths:
        raise ValueError("empty tray")
    jobs = [(Path(p), factor) for p in paths]
    if len({p.name for p, _ in jobs}) < len(jobs):
        raise ValueError("input filenames must be unique")
    tasks = min(workers, len(jobs))
    pool = ProcessPoolExecutor(tasks) if tasks > 1 else None
    rows, seen = [], {}
    try:
        results = pool.map(_process, jobs) if pool else map(_process, jobs)
        for n, (piece, scan, lips) in enumerate(results, 1):
            duplicate = seen.get(piece.digest)
            if duplicate is not None:
                raise ValueError(f"identical files: {duplicate} and {piece.name}. "
                                 "Keep one scan per sherd")
            seen[piece.digest] = piece.name
            rows.append((piece, scan, lips))
            if n % 5 == 0 or n == len(jobs):
                progress(f"Read {n}/{len(jobs)} sherds")
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)

    # Fix the direction of pairwise sampling independently of the incoming
    # names or tray order. A tie in measured area is resolved by content.
    rows.sort(key=lambda row: (-round(row[0].area, 4), row[0].digest))
    pieces, indices = [], []
    for piece, scan, lips in rows:
        ix = Index(scan)
        ix.lips = lips
        pieces.append(piece)
        indices.append(ix)
    return pieces, indices
