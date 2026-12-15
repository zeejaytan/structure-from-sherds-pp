"""Blind mixed-tray experiments. All reference access lives outside sherd_fit."""

import csv
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from sherd_fit.geometry import Mesh, inverse, move, rigid
from sherd_fit.walls import trace

ROOT = Path("/data/gpfs/projects/punim2657")
SAMPLES = ROOT / "sfs_main/original_samples/SfS_pp"
BARONE = ROOT / "SfSpp/runs/20261210-1312_5a55b2a_barone-s4-s2-prep50/out/stage2"


def load_pot(tag):
    if tag.startswith("class_"):
        root = BARONE / tag
        names = json.loads((root / "breakage_meta.json").read_text())["uuids"]
        graph = np.loadtxt(root / "contact_graph.txt", dtype=int)
        rows = [(i, root / "rep_01/Mesh" / f"{stem}_Mesh.obj",
                 root / "rep_01/GT" / f"{stem}_T.txt") for i, stem in enumerate(names, 1)]
    else:
        if tag == "Juglet":
            base = ROOT / "sfs_preprocessing/Dataset"
            gt = base / "Juglet_GT"
            mesh_dir = base / "Mesh/Juglet"
            prefix = "Juglet"
            ids = range(1, 10)
        else:
            prefix = f"Pot_{tag}"
            gt = SAMPLES / "Ground Truth"
            mesh_dir = SAMPLES / "Mesh"
            with (SAMPLES / "Point/MANIFEST_released.tsv").open() as f:
                ids = [int(r["piece"].split("_")[-1]) for r in csv.DictReader(f, delimiter="\t")
                       if r["pot"] == prefix]
        graph = np.loadtxt(gt / f"{prefix}_simple_graph.txt", dtype=int)
        rows = []
        for i in ids:
            path = list(mesh_dir.glob(f"{prefix}_Piece_{i:02}_Mesh*.obj"))
            pose = gt / f"{prefix}_Piece_{i}_T.txt"
            if not pose.exists():
                print(f"EXCLUDED missing reference {tag}/{i}")
                continue
            if len(path) != 1:
                raise ValueError(f"ambiguous mesh {path} at {tag}/{i}")
            rows.append((i, path[0], pose))
    return rows, graph


def scramble(mesh, rng):
    r = Rotation.random(random_state=rng).as_matrix()
    t = rigid(r, rng.uniform(-300, 300, 3) - r @ mesh.v.mean(axis=0))
    return Mesh(move(t, mesh.v), mesh.f), t


def inspect_piece(row):
    i, path, gt = row
    start = time.perf_counter()
    mesh, t = scramble(Mesh.read(path), np.random.default_rng(7130 + i))
    answer = np.loadtxt(gt) @ inverse(t)
    part = trace(mesh)
    elapsed = time.perf_counter() - start
    e = part.edge
    print(f"{path.name} area={part.area:.0f} n={len(part.surface)} "
          f"core={len(part.core)} edge={len(e)} width={np.median(e.width) if len(e) else 0:.2f} "
          f"t={elapsed:.2f}s", flush=True)
    return (move(answer, part.surface[::12]), move(answer, e.p),
            e.normal @ answer[:3, :3].T, e.wall @ answer[:3, :3].T, e.width)


def inspect_pot(tag, out, workers):
    import matplotlib.pyplot as plt
    rows, graph = load_pot(tag)
    with ProcessPoolExecutor(workers) as pool:
        data = list(pool.map(inspect_piece, rows))
    fig, axes = plt.subplots(1, 3, figsize=(18, 6))
    details = []
    for a, (xyz, p, n, w, width) in enumerate(data):
        i = rows[a][0]
        for ax, (x, y) in zip(axes, [(0, 1), (0, 2), (1, 2)]):
            ax.scatter(xyz[:, x], xyz[:, y], s=.15, c="#8b8d92", alpha=.28)
            ax.scatter(p[:, x], p[:, y], s=1)
            ax.axis("equal")
        for b, (_, q, m, v, height) in enumerate(data):
            j = rows[b][0]
            if j <= i or not graph[i-1, j-1] or not len(q):
                continue
            d, k = cKDTree(q).query(p)
            close = d < 1.25
            stat = {"pair": [i, j], "near": int(close.sum())}
            if close.any():
                def med(x):
                    return round(float(np.median(x[close])), 3)
                stat.update(distance=med(d), opposed=med(-np.sum(n*m[k], axis=1)),
                            parallel=med(abs(np.sum(w*v[k], axis=1))),
                            difference=med(abs(width-height[k])))
            details.append(stat)
    print(f"{tag} support at reference: {sum(x['near'] >= 10 for x in details)}/{len(details)}")
    (out / f"{tag}_probe.json").write_text(json.dumps(details, indent=1))
    fig.suptitle(f"{tag} • local wall sections at reference only (mm)")
    fig.tight_layout()
    fig.savefig(out / f"{tag}_probe.png", dpi=125)
    plt.close(fig)


def main(run):
    params = json.loads((run / "run.json").read_text())["params"]
    out = run / "keep"
    workers = int(os.environ.get("SLURM_CPUS_PER_TASK", 1))
    print(params["mode"], workers, "cores", sys.version, np.__version__)
    if params["mode"] == "probe":
        names = params["pots"].split(",")
        for i, tag in enumerate(names, 1):
            inspect_pot(tag, out, workers)
            print(f"PROGRESS {i}/{len(names)} {tag}", flush=True)
    elif params["mode"] == "trial":
        from hpc.analysis.tray_experiment import batch
        batch(params, out, workers)
    elif params["mode"] == "fit":
        from hpc.analysis.tray_job import run_job
        run_job(run, params, workers)
    else:
        raise ValueError("unknown mode")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
