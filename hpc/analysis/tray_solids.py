"""Paired check for overlapping clay in a previously exported example.

Inspect every same-source pair *within each fitted assembly*, including pairs
without a recorded link. Treat poses symmetrically. Search from both surfaces
with the same samples, then check the solid angle and distance to the actual
triangles. A positive result is a specific common ball. This search can miss
overlaps and cannot certify clearance. Strictly post-fit, never a solver input.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import combinations
from pathlib import Path

import numpy as np
import trimesh

from .tray_crosscheck import crosscheck
from .tray_replay import original_tray
from .tray_sections import _basis, _coarse, _depth, _interior, _section
from sherd_fit.geometry import Mesh, move
from sherd_fit.record import dump


RADIUS = .35  # mm, the pre-existing reference diagnostic's threshold


@lru_cache(maxsize=10)
def _solid(path, transform):
    m = Mesh.read(path)
    mesh = Mesh(move(np.array(transform).reshape(4, 4), m.v), m.f)
    surface = trimesh.Trimesh(mesh.v, mesh.f, process=False)
    closed = bool(surface.is_watertight and surface.is_winding_consistent)
    return mesh, _coarse(mesh), closed


def witness(left, right):
    a, x, ca = left
    b, y, cb = right
    if not (ca and cb):
        return {"status": "open or inconsistent"}
    # A common ball needs at least this span along each world axis.
    lo = np.maximum(a.v.min(axis=0), b.v.min(axis=0))
    hi = np.minimum(a.v.max(axis=0), b.v.max(axis=0))
    if np.any(hi-lo < 2*RADIUS):
        return {"status": "bounds"}
    depths = (2.4, 1.5, .8, .55, .4)
    proposals = [*_interior(x, y, depths), *_interior(y, x, depths)]
    best = None
    for _, p in proposals:
        if np.any(p < lo+RADIUS) or np.any(p > hi-RADIUS):
            continue
        hits = []
        radius = best["radius_mm"] if best else RADIUS
        for mesh in (a, b):
            hit = _depth(mesh, p)
            if abs(abs(hit["winding"])-1.) > .001 or hit["distance"] < radius:
                break
            hits.append(hit)
        if len(hits) == 2:
            best = dict(status="inside", point=p.tolist(), surfaces=hits,
                        radius_mm=min(h["distance"] for h in hits))
    return best or {"status": "no witness"}


def _check(spec):
    item, paths, poses = spec
    for field in ("reference", "fit"):
        left, right = (_solid(p, tuple(t.ravel())) for p, t in zip(paths, poses[field]))
        item[field] = witness(left, right)
    return item


def tasks(entries, record):
    scans = {p["id"]: p for p in record["pieces"]}
    for g in record["groups"]:
        links = {tuple(sorted((c["a"], c["b"]))) for c in g["contacts"]}
        for pair in combinations(sorted(g["members"]), 2):
            parts = [scans[i] for i in pair]
            ea, eb = [entries[p["file"]] for p in parts]
            if ea.source != eb.source:
                raise ValueError("no common reference coordinates for a mixed group")
            item = dict(group=g["id"], ids=pair, linked=pair in links,
                        source=ea.source, pieces=[ea.number, eb.number])
            poses = dict(reference=[np.loadtxt(e.reference) for e in (ea, eb)],
                         fit=[np.array(p["pose"]) @ e.transform
                              for p, e in zip(parts, (ea, eb))])
            yield item, (ea.mesh, eb.mesh), poses


def _examples(rows, specs, out):
    """One largest confirmed common sphere per source per side, if present."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle

    for field, label in (("fit", "Sherd Fit"), ("reference", "Supplied positions")):
        cases = {}
        for i, row in enumerate(rows):
            hit = row[field]
            if hit["status"] == "inside":
                tag = row["source"]
                if tag not in cases or hit["radius_mm"] > cases[tag][0]:
                    cases[tag] = (hit["radius_mm"], i)
        if not cases:
            continue
        selected = sorted(cases.values(), reverse=True)[:8]
        height = 3.35*len(selected)+1.2
        fig, axes = plt.subplots(len(selected), 2, squeeze=False, figsize=(12, height))
        fig.patch.set_facecolor("#f6f5f0")
        fig.subplots_adjust(left=.05, right=.98, bottom=.45/height,
                            top=1-1.12/height, hspace=.28, wspace=.1)
        fig.text(.05, 1-.29/height, "Supplied positions", fontsize=16, weight="bold")
        fig.text(.54, 1-.29/height, "Sherd Fit", fontsize=16, weight="bold")
        fig.text(.05, 1-.62/height, f"Circles mark overlaps found in {label}. "
                 "Each row holds the green sherd still. Distances in mm.", fontsize=10)
        for panels, (r, i) in zip(axes, selected):
            row = rows[i]
            _, paths, poses = specs[i]
            a, b = map(Mesh.read, paths)
            left = Mesh(move(poses[field][0], a.v), a.f)
            p = np.array(row[field]["point"])
            align = {s: poses[field][0] @ np.linalg.inv(t[0]) @ t[1]
                     for s, t in poses.items()}
            other = "fit" if field == "reference" else "reference"
            basis = _basis(left, p, align[other] @ np.linalg.inv(align[field]))
            for ax, s in zip(panels, ("reference", "fit")):
                right = Mesh(move(align[s], b.v), b.f)
                ax.set(xlim=(-14, 14), ylim=(-7, 7), aspect="equal")
                ax.grid(lw=.4, color="#deded6")
                ax.tick_params(labelsize=8, colors="#55655f")
                _section(ax, left, p, basis, "#126257")
                _section(ax, right, p, basis, "#bb562d")
                ax.add_patch(Circle((0, 0), r, facecolor="#85487222", edgecolor="#854872",
                                    ls="--", lw=1.4))
                source = row["source"]
                names = " and ".join(row["ids"])
                desc = f"{2*r:.2f} mm sphere" if field == s else "same cut"
                ax.set_title(f"{source}   /   {names}    ·    {desc}",
                             loc="left", fontsize=10, weight="bold", color="#233f36")
        fig.savefig(out/f"overlap-{field}.png", dpi=145)
        plt.close(fig)


def compare(example, out, workers):
    out.mkdir(parents=True, exist_ok=False)
    with original_tray(example, workers) as (_, entries, record):
        specs = list(tasks(entries, record))
        with ProcessPoolExecutor(workers) as pool:
            rows = list(pool.map(_check, specs, chunksize=12))
        rays = crosscheck(entries, record, rows)
        dump(out/"overlap.json", dict(tray=record["tray"], minimum_radius_mm=RADIUS, pairs=rows))
        dump(out/"rays.json", rays)
        _examples(rows, specs, out)
        for field in ("reference", "fit"):
            hits = [r for r in rows if r[field]["status"] == "inside"]
            opened = sum(r[field]["status"] == "open or inconsistent" for r in rows)
            print(field, len(rows), "pairs,", opened, "excluded,", len(hits),
                  "witnesses including", sum(r["linked"] for r in hits), "links")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    compare(args.example, args.out, args.workers)
