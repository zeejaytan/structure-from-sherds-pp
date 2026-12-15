"""Repeatable blind trials of Sherd Fit. Only the evaluator sees the key.

Use mode=trial cases=full100,gap40 with hpc/sbatch/tray.sbatch. Each job
includes a separate eight-piece control. All geometry is node-local.
"""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import numpy as np

from hpc.analysis.tray_benchmark import BARONE, load_pot
from hpc.analysis.tray_evidence import evidence
from hpc.analysis.tray_score import audit
from hpc.analysis.tray_trials import freeze, stage
from sherd_fit.engine import solve
from sherd_fit.intake import paths_in
from sherd_fit.record import dump
from sherd_fit.workbench import publish


# Sources, independent pose seed, maximum pieces, display caption.
CASES = {
    "control": ("A", 501032, None, "Eight-sherd control"),
    "full100": ("A,B,C,E,F,G,H,I", 1776506, 100, "Mixed tray · 100 scans"),
    "gap40": ("E,I", 849110, 40, "Two incomplete vessels"),
    "fresh99": ("D,E,F,G,I", 213053, None, "Repeat-scan check"),
    "small51": ("A,B,C,H,J,Juglet", 810543, None, "Small forms and spouts"),
    "gap52": ("D,E,I", 278913, 52, "Three incomplete vessels"),
    "sim40": (40, 641803, None, "Simulated · one 40-piece vessel"),
    "sim100": (100, 124465, None, "Simulated · one 100-piece vessel"),
    "worn80": (112, 892032, 80, "Simulated · wear and missing pieces"),
    "irregular70": ("class_1_20,class_2_39,class_3_22,class_4_43,class_5_57",
                    239077, None, "Five digitally broken vessels"),
    "unrelated": ("singles", 48216, None, "One piece from each breakage"),
    "independent": ("singles", 82014, None, "Different pieces from the same breakages"),
}


def _build(folder, name, workers, seed):
    tags, default, limit, _ = CASES[name]
    if seed is None:
        seed = default
    if isinstance(tags, int):
        from hpc.analysis.tray_simulated import make_tray
        loss = dict(erosion=.21, noise=.03) if name == "worn80" else {}
        return make_tray(folder, tags, seed, workers, limit, **loss)
    skip = []
    if tags == "singles":
        names = list("ABCDEFGHIJ") + ["Juglet"]
        names += [p.name for p in sorted(BARONE.glob("class_*")) if p.is_dir()]
        rng = np.random.default_rng(157983)
        second = np.random.default_rng(734011)
        for tag in names:
            pieces = load_pot(tag)[0]
            pick = rng.integers(len(pieces))
            if name == "independent":
                pick = (pick + second.integers(1, len(pieces))) % len(pieces)
            skip.extend(f"{tag}/{i}" for k, (i, _, _) in enumerate(pieces) if k != pick)
    else:
        names = tags.split(",")
    return stage(folder, names, seed, workers, limit, skip)


def trial(name, keep, workers, seed=None, quality="standard"):
    here = keep / name
    here.mkdir()
    with TemporaryDirectory(prefix="sherd-") as tmp:
        start = time.monotonic()
        base = Path(tmp)
        folder = base / "scans"
        entries, graphs = _build(folder, name, workers, seed)
        print(f"Trial {name} with {len(entries)} scrambled scans", flush=True)
        result = solve(paths_in(folder), workers=workers, progress=print)
        snapshot = here / "frozen.json"
        dump(snapshot, freeze(result))
        title = CASES[name][-1]
        if quality != "none":
            data = publish(result, folder, base/"result", title=title, workers=workers,
                           quality=quality)
            for path in (base/"result").iterdir():
                if path.is_file():
                    (here/path.name).write_bytes(path.read_bytes())
            # The review and pose records must describe precisely the fit
            # that goes into scoring. Never rank candidate fits by the key.
            recorded = json.loads((here/"placements.json").read_text())
            certain = {p["file"]: p["pose"] for p in recorded["pieces"]}
            for group in json.loads(snapshot.read_text())["groups"]:
                for file, t in group["members"].items():
                    if certain[file] != t:
                        raise RuntimeError("viewer and scorer disagree")
            print("Read-back errors (mm)", [g["max_export_error_mm"] for g in data["groups"]])
        # No placements or review assets are changed beyond this boundary.
        evidence(result, entries, here/"tray", workers)
        outcome = audit(snapshot, entries, graphs)
        dump(here/"score.json", outcome)
        if name == "full100":
            from hpc.analysis.tray_sections import inspect_references
            inspect_references(snapshot, entries, here)
        status = dict(name=name, seed=CASES[name][1] if seed is None else seed,
                      counts=result.counts, totals=outcome["totals"],
                      seconds_including_audit=round(time.monotonic()-start, 2))
        dump(here/"trial.json", status)
        return status


def batch(params, out, workers):
    labels = [n for n in params["cases"].split(",") if n != "control"]
    if not set(labels) <= CASES.keys() or len(set(labels)) != len(labels):
        raise ValueError("unknown or repeated trial")
    title = ["control", *labels]
    items = []
    for k, name in enumerate(title, 1):
        seed = None if "seed" not in params or k == 1 else int(params["seed"])
        quality = "quick" if k == 1 else params.get("quality", "standard")
        report = trial(name, out, workers, seed=seed, quality=quality)
        items.append(report)
        dump(out/"batch.json", items)
        print(f"PROGRESS {k}/{len(title)} {name}", flush=True)
        if k == 1 and (report["totals"]["oriented_30"], report["totals"]["paper_edges"]) != (8, 15):
            raise RuntimeError("invalid batch, control failed")
