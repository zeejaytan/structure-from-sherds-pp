"""Compare an existing Sherd Fit assembly with a conservator's vessel model."""

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
import json
from multiprocessing import get_context
from pathlib import Path
import sys
import threading
import time

import numpy as np

from . import __version__
from .geometry import Mesh, move
from .intake import digest, paths_in
from .vessel import prepare_skin, read_vessel, sections
from .vessel_layout import footprint, outcome, paired_witnesses, place, qualified
from .vessel_search import ReferenceIndex, search
from .workbench import _check_placements


DEFAULT_SIZES = (80, 90, 100, 110, 120)
STATES = {"loose", "insufficient edge", "placed", "possible repeat", "set aside"}


def sizes_to_scales(sizes):
    """Accept percentages and retain the authored size as a comparison."""
    if isinstance(sizes, str):
        sizes = sizes.split(",")
    try:
        numbers = [float(value) for value in sizes]
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("enter model sizes as percentages, for example 80,90,100,110,120") from error
    if (not numbers or not all(25 <= v <= 400 for v in numbers)
            or len(set(numbers) | {100}) > 21):
        raise ValueError("choose up to 21 sizes including 100%, from 25 to 400 percent")
    return [v/100 for v in sorted(set(numbers) | {100.})]


def load_placement(source, placements):
    try:
        data = json.loads(Path(placements).read_text(encoding="utf-8-sig"))
        _check_placements(source, data)
        valid = (isinstance(data["title"], str) and data["pieces"]
                 and len({p["file"] for p in data["pieces"]}) == len(data["pieces"])
                 and all(p["status"] in STATES and (p["status"] == "placed") == bool(p["group"])
                         for p in data["pieces"]))
        if not valid:
            raise ValueError("invalid group or piece status in placements.json")
        return data
    except (AttributeError, TypeError, KeyError, IndexError, OverflowError) as error:
        raise ValueError("invalid placements.json for this inventory") from error


@dataclass
class Tray:
    record: dict
    groups: list
    solids: dict
    diagnostics: dict
    held: set
    pieces: dict


def prepare_tray(source, data, workers, progress=print):
    cfg = {p["id"]: p for p in data["pieces"] if p["status"] not in ("possible repeat", "set aside")}
    if not cfg:
        raise ValueError("there are no distinct active sherds in this tray")
    tasks = [(Path(source)/p["file"], data["mm_per_unit"], p) for p in cfg.values()]
    progress(f"Measuring the surviving walls on {len(cfg)} scans")
    if workers > 1:
        with ProcessPoolExecutor(min(workers, len(tasks))) as pool:
            parts = list(pool.map(prepare_skin, tasks))
    else:
        parts = list(map(prepare_skin, tasks))
    groups = sections(data, parts)
    # Read only closed scans for the stronger intersection check. Preserve
    # every original pose, including any position awaiting physical review.
    solids, placed, pieces = {}, [], {}
    for g in groups:
        for p in g.parts:
            item = cfg[p.key]
            mesh = None
            if p.stats["closed"]:
                m = Mesh.read(Path(source)/item["file"], data["mm_per_unit"])
                mesh = Mesh(move(np.array(item["pose"]), m.v), m.f) if item["group"] else m
                solids[p.key] = mesh
            placed.append((p.key, g.key, mesh, p.stats["closed"]))
            pieces[p.key] = dict(section=g.key, skin_mm2=float(p.area), **p.stats)
    progress("Checking for overlaps inside existing sections")
    diagnostics = paired_witnesses(placed, False)
    held = {hit["units"][0] for hit in diagnostics["found"]}
    return Tray(data, groups, solids, diagnostics, held, pieces)


def _init(index, groups, tolerance):
    global _shared
    _shared = index, groups, tolerance


def _search(args):
    scale, i = args
    index, groups, tolerance = _shared
    return search(index, groups[i], scale, tolerance)


def _pool(index, groups, tolerance, workers):
    # A large immutable index is cheap to share via copy-on-write on the
    # cluster. Avoid replicating it in each spawn-only process elsewhere.
    if sys.platform.startswith("linux") and threading.current_thread() is threading.main_thread():
        return ProcessPoolExecutor(workers, initializer=_init, initargs=(index, groups, tolerance),
                                   mp_context=get_context("fork"))
    return ThreadPoolExecutor(workers)


def _trial(tray, vessel, scale, offers, tolerance):
    arrangement = place(tray.groups, offers, tray.held, tray.solids)
    selection = arrangement["selected"]
    states = {g.key: outcome(g.key, offers, arrangement, tray.held) for g in tray.groups}
    area = sum(g.area for g in tray.groups)
    selected = [g for g in tray.groups if g.key in selection]
    local = {}
    for key, pick in selection.items():
        row = offers[key][pick]
        if not qualified(row):
            local[key] = [k for k, p in row["members"].items() if p["fraction"] < .5]
    mask = footprint(vessel, scale, tray.groups, offers, selection, tolerance)
    def weighted(field):
        return sum(g.area*offers[g.key][selection[g.key]][field] for g in selected) / max(1., area)
    return dict(scale=scale, extent_mm=[x*scale for x in vessel.info["extent_mm"]],
                volume_mm3=vessel.info["volume_mm3"]*scale**3, reference_area_mm2=vessel.info["area_mm2"]*scale**2,
                footprint=mask, departures=local, count=sum(len(g.parts) for g in selected), states=states,
                observed_support=weighted("support"), close_support=weighted("close"),
                ambiguous_count=sum(len(g.parts) for g in selected if states[g.key] == "ambiguous"),
                on_guess=weighted("guessed"), offers=offers, **arrangement)


def compare_vessel(tray, vessel, scales, tolerance=4., workers=1, progress=print):
    """Search independently, then choose one size shared by the whole tray."""
    if workers < 1 or not .25 <= tolerance <= 15.:
        raise ValueError("use positive workers and a distance tolerance from 0.25 to 15 mm")
    progress(f"Indexing {vessel.info['file']} at its original size")
    index = ReferenceIndex(vessel)
    keys = [g.key for g in tray.groups]
    pool = _pool(index, tray.groups, tolerance, min(workers, len(keys))) if workers > 1 else None
    try:
        trials = []
        for n, scale in enumerate(scales, 1):
            progress(f"Size {n}/{len(scales)}  |  {100*scale:g}% of the reference")
            if isinstance(pool, ProcessPoolExecutor):
                results = pool.map(_search, [(scale, i) for i in range(len(keys))])
            elif pool:
                results = pool.map(lambda g: search(index, g, scale, tolerance), tray.groups)
            else:
                results = (search(index, g, scale, tolerance) for g in tray.groups)
            offers = dict(zip(keys, results))
            trials.append(_trial(tray, vessel, scale, offers, tolerance))
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    return trials


def report_record(tray, vessel, trials, tolerance, seconds):
    data = tray.record
    # Prefer the native scale in an exact tie. Empty space incurs no penalty.
    best = max(range(len(trials)), key=lambda i: (trials[i]["objective"], -abs(trials[i]["scale"]-1.)))
    trial = trials[best]
    others = [x for i, x in enumerate(trials) if i != best and x["objective"] >= .95*trial["objective"]]
    layout = []
    for g in tray.groups:
        alternatives = trial["offers"][g.key]
        pick = trial["selected"].get(g.key)
        choice = alternatives[pick] if pick is not None else None
        layout.append(dict(id=g.key, members=[p.key for p in g.parts], skin_mm2=float(g.area),
                           status=trial["states"][g.key], choice=pick,
                           pose=choice["pose"] if choice else None, offers=alternatives))
    scans = {p["id"]: dict(file=p["file"], status=p["status"], sha256=p["sha256"],
                            **tray.pieces.get(p["id"], {})) for p in data["pieces"]}
    for row in layout:
        for k in row["members"]:
            p = scans[k]
            item = data["pieces"][int(k[1:])-1]
            if row["pose"] is not None:
                transform = np.asarray(row["pose"])
                if item["pose"] is not None:
                    transform = transform @ np.asarray(item["pose"])
                p["pose"] = transform.tolist()
    return dict(schema="sherd-fit/vessel-1", version=__version__, title=data["title"], tray=data["tray"],
                input_units=data["input_units"], mm_per_unit=data["mm_per_unit"], reference=vessel.info,
                convention="Scan coordinates in mm. Column-vector poses in the scaled, centred reference frame. "
                           "Reference point in mm = scale * (original point in mm - centre_mm).",
                scans=scans, sections=layout, internal=tray.diagnostics, preferred=best,
                comparable=[t["scale"] for t in others],
                scale_edge=len(trials) > 1 and best in (0, len(trials)-1),
                tolerance_mm=tolerance, trials=[{k: v for k, v in r.items() if k != "offers"} for r in trials],
                scan_volume_mm3=sum(p["volume_mm3"] for p in tray.pieces.values()),
                unclosed=sum(not p["closed"] for p in tray.pieces.values()), eligible=len(tray.pieces),
                seconds=round(seconds, 3))
