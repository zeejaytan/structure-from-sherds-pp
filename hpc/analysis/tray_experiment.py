"""Repeatable blind trials of Sherd Fit. Only the evaluator sees the key.

Use mode=trial cases=full100,gap40 with hpc/sbatch/tray.sbatch. Each job
includes a separate eight-piece control. All geometry is node-local.
"""

import csv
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
    # Within a draw, stage() takes successive prefixes of one permutation.
    # A survivor has exactly the same scan, name and pose at all larger sizes.
    **{f"thin{k}": ("A,B,C,D,E,F,G,H,I,J", 593179, k,
                    f"Surviving sections · {k} scans") for k in (40, 70, 100)},
    "sim40": (40, 641803, None, "Simulated · one 40-piece vessel"),
    "sim100": (100, 124465, None, "Simulated · one 100-piece vessel"),
    "worn80": (112, 892032, 80, "Simulated · wear and missing pieces"),
    "twins100": (50, 2871661, None, "Two identical forms · 50 pieces each"),
    "twins80": (56, 3299824, 40, "Two worn copies · 40 of 56 pieces each"),
    "irregular70": ("class_1_20,class_2_39,class_3_22,class_4_43,class_5_57",
                    239077, None, "Five digitally broken vessels"),
    "unrelated": ("singles", 48216, None, "One piece from each breakage"),
    "independent": ("singles", 82014, None, "Different pieces from the same breakages"),
    # One breakage per form, excluding the five from irregular70. The
    # objects recur, the breakages do not. Keep each tray separate.
    "forms1": ("class_1_01,class_2_01,class_3_02,class_4_06,class_5_03",
               145038, None, "Digital breakages · set 1"),
    "forms2": ("class_1_03,class_2_02,class_3_53,class_4_11,class_5_12",
               145739, None, "Digital breakages · set 2"),
    "forms3": ("class_1_13,class_2_20,class_3_14,class_4_12,class_5_18",
               146440, None, "Digital breakages · set 3"),
    "forms4": ("class_1_21,class_2_24,class_3_25,class_4_19,class_5_19",
               147141, None, "Digital breakages · set 4"),
    "forms5": ("class_1_34,class_2_25,class_3_26,class_4_20,class_5_24",
               147842, None, "Digital breakages · set 5"),
    "forms6": ("class_1_36,class_2_42,class_3_44,class_4_23,class_5_29",
               148543, None, "Digital breakages · set 6"),
    "forms7": ("class_1_49,class_2_44,class_3_45,class_4_26,class_5_43",
               149244, None, "Digital breakages · set 7"),
    "forms8": ("class_1_50,class_2_52,class_3_04,class_4_56,class_5_50",
               149945, None, "Digital breakages · set 8"),
    "forms9": ("class_1_54,class_2_60,class_3_54,class_4_59,class_5_54",
               150646, None, "Digital breakages · set 9"),
    "extra": ("A,B,C,E,G,H,I,Juglet", 875414, 86, "Mixed tray · fourteen unrelated sherds"),
    "similar": ("forms1", 989574, None, "Five groups with similar loose pieces"),
    "copies": ("forms1,forms2", 167617, None, "Two breakages of each of five forms"),
}


def _build(folder, name, workers, seed):
    tags, default, limit, _ = CASES[name]
    if seed is None:
        seed = default
    if isinstance(tags, int):
        from hpc.analysis.tray_simulated import make_tray
        loss = dict(erosion=.21, noise=.03) if name in ("worn80", "twins80") else {}
        copies = 2 if name in ("twins100", "twins80") else 1
        return make_tray(folder, tags, seed, workers, limit, copies=copies, **loss)
    skip = []
    if name in ("extra", "similar"):
        # Add a single sherd from each of several unrelated breakages.
        # For similar, the distractors have the very same underlying forms.
        names = (CASES[tags][0] if name == "similar" else tags).split(",")
        rng = np.random.default_rng(20674)
        others = [p.name for p in sorted(BARONE.glob("class_*"))
                  if p.is_dir() and p.name not in names]
        chosen = [others[i] for i in rng.permutation(len(others))[:14]]
        for tag in chosen:
            pieces = load_pot(tag)[0]
            pick = rng.integers(len(pieces))
            skip.extend(f"{tag}/{i}" for k, (i, _, _) in enumerate(pieces) if k != pick)
        if limit is not None:
            available = [f"{t}/{i}" for t in names for i, _, _ in load_pot(t)[0]]
            skip.extend(available[i] for i in rng.permutation(len(available))[limit:])
            limit = None
        names.extend(chosen)
    elif name == "copies":
        names = [s for case in tags.split(",") for s in CASES[case][0].split(",")]
    elif tags == "singles":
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
        if name.startswith("thin"):
            # Two files for one physical sherd. Use the capture whose
            # recorded position agrees with the surviving neighbours.
            skip.append("D/26")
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
                           quality=quality, delivery="example")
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
        if name.startswith("thin"):
            # Track missing partners separately from missed connections.
            # This list is evidence about the supplied graph only. A scan
            # with no listed neighbour can still have a real contact.
            outcome["surviving_neighbours"] = {
                a: sorted(b for b, right in entries.items()
                          if a != b and left.source == right.source
                          and graphs[left.source][left.number-1, right.number-1])
                for a, left in entries.items()
            }
        dump(here/"score.json", outcome)
        with (here/"key.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["id", "file", "source", "piece"])
            for k, file in enumerate(sorted(entries), 1):
                writer.writerow([f"S{k:03}", file, *outcome["answer"][file]])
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
