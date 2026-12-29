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
from .vessel_clay import clay_check
from .vessel_span import span_check, span_columns
from .vessel_layout import compatible, footprint, outcome, paired_witnesses, place, qualified
from .vessel_options import DEFAULT_SIZES, sizes_to_scales
from .vessel_search import ReferenceIndex, search
from .vessel_recheck import recheck, size_shifts
from .vessel_surface import internal_crossings
from .vessel_turns import direction_check
from .workbench import _check_placements


STATES = {"loose", "insufficient edge", "placed", "possible repeat", "set aside"}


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
    meshes: dict
    diagnostics: dict
    held: set
    pieces: dict


def prepare_tray(source, data, workers, progress=print):
    cfg = {p["id"]: p for p in data["pieces"] if p["status"] not in ("possible repeat", "set aside")}
    if not cfg:
        raise ValueError("there are no distinct active sherds in this tray")
    tasks = [(Path(source)/p["file"], data["mm_per_unit"], p) for p in cfg.values()]
    progress(f"Measuring the walls and surface limits of {len(cfg)} scans")
    if workers > 1:
        with ProcessPoolExecutor(min(workers, len(tasks))) as pool:
            parts = list(pool.map(prepare_skin, tasks))
    else:
        parts = list(map(prepare_skin, tasks))
    groups = sections(data, parts)
    # Every surface participates in the crossing test. Edge closure permits
    # a winding check but cannot by itself establish a valid solid.
    meshes, placed, pieces = {}, [], {}
    for g in groups:
        for p in g.parts:
            item = cfg[p.key]
            m = Mesh.read(Path(source)/item["file"], data["mm_per_unit"])
            mesh = Mesh(move(np.array(item["pose"]), m.v), m.f) if item["group"] else m
            meshes[p.key] = mesh
            placed.append((p.key, g.key, mesh, p.stats["closed"]))
            pieces[p.key] = dict(section=g.key, skin_mm2=float(p.area), **p.stats)
    progress("Checking for overlaps inside existing sections")
    diagnostics = section_screen(placed, pieces)
    held = {hit["units"][0] for hit in diagnostics["found"]+diagnostics["suspected"]}
    return Tray(data, groups, meshes, diagnostics, held, pieces)


def section_screen(placed, pieces):
    """Check within each rigid section, including sherds with no direct join."""
    diagnostics = paired_witnesses(placed, False)
    diagnostics["crossings"], diagnostics["suspected"] = internal_crossings(placed)
    classify_overlaps(diagnostics, pieces)
    return diagnostics


def classify_overlaps(diagnostics, pieces):
    """Keep a local winding warning on a folded mesh without certifying a solid."""
    solids = []
    for hit in diagnostics["found"]:
        affected = [k for k in (hit["first"], hit["second"]) if pieces[k].get("self_crossing_mm") is not None]
        if affected:
            warning = dict(hit, status="suspected", self_crossing=affected)
            warning["clearance_mm"] = warning.pop("radius_mm")
            diagnostics["suspected"].append(warning)
        else:
            solids.append(hit)
    diagnostics["found"] = solids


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
    arrangement = place(tray.groups, offers, tray.held, tray.meshes)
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


def sensitivity(trial):
    """Two fixed-position checks. Neither one reruns or edits the layout.

    Withhold only support attributed to reconstructed faces. All measured
    samples stay in the denominator, including those outside the drawing.
    """
    result = {}
    for name in ("without_marked", "at_2mm"):
        groups = []
        count = 0
        for key, choice in trial["selected"].items():
            row = trial["offers"][key][choice]
            if name == "without_marked":
                support = row["support"]-row["guessed"]
                members = {k: {"fraction": v["fraction"]-v["on_guess"]} for k, v in row["members"].items()}
            else:
                support = row["close"]
                members = {k: {"fraction": v["close"]} for k, v in row["members"].items()}
            if compatible(dict(support=support, members=members)):
                groups.append(key)
                count += len(members)
        result[name] = dict(count=count, sections=groups)
    result["marked_share"] = (trial["on_guess"]/trial["observed_support"]
                              if trial["observed_support"] else None)
    return result


def _layout(tray, trial):
    data = tray.record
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
    return layout, scans


def report_record(tray, vessel, trials, tolerance, seconds):
    data = tray.record
    # Prefer the native scale in an exact tie. Empty space incurs no penalty.
    best = max(range(len(trials)), key=lambda i: (trials[i]["objective"], -abs(trials[i]["scale"]-1.)))
    trial = trials[best]
    separate = max(range(len(trials)), key=lambda i: (trials[i]["separate_fit"], trials[i]["objective"],
                                                       -abs(trials[i]["scale"]-1.)))
    if not trials[separate]["separate_fit"]:
        separate = None
    others = [x for i, x in enumerate(trials) if i != best and trial["objective"] > 0
              and x["objective"] >= .95*trial["objective"]]
    turns, checks = direction_check(tray.groups, vessel, trials, tolerance)
    layout, scans = _layout(tray, trial)
    alternative = None
    if turns["preferred"] not in (best, None):
        index = turns["preferred"]
        second, poses = _layout(tray, trials[index])
        alternative = dict(preferred=index, sections=second, scans=poses)
    results = []
    for t, check in zip(trials, checks):
        result = {k: v for k, v in t.items() if k != "offers"}
        results.append(dict(result, sensitivity=sensitivity(t), turns=check))
    return dict(schema="sherd-fit/vessel-1", version=__version__, title=data["title"], tray=data["tray"],
                input_units=data["input_units"], mm_per_unit=data["mm_per_unit"], reference=vessel.info,
                convention="Scan coordinates in mm. Column-vector poses in the scaled, centred reference frame. "
                           "Reference point in mm = scale * (original point in mm - centre_mm).",
                scans=scans, sections=layout, internal=tray.diagnostics, preferred=best, separate_preferred=separate,
                comparable=[t["scale"] for t in others],
                scale_edge=bool(trial["count"] and len(trials) > 1 and best in (0, len(trials)-1)),
                tolerance_mm=tolerance, trials=results, turn_check=turns, alternative=alternative,
                span=span_check(tray, vessel),
                clay=clay_check(tray.meshes, vessel.info, trials, tray.pieces),
                scan_volume_mm3=sum(p["volume_mm3"] for p in tray.pieces.values()),
                unclosed=sum(not p["closed"] for p in tray.pieces.values()), eligible=len(tray.pieces),
                seconds=round(seconds, 3))


def _transparent_guide(tree):
    """glTF ignores vertex alpha on an opaque material. Only blend the guide."""
    nodes = [n for n in tree["nodes"] if n.get("name") == "Reference_guide"]
    if len(nodes) != 1:
        raise RuntimeError("missing reference node in the study")
    materials = tree.setdefault("materials", [])
    index = len(materials)
    materials.append(dict(name="Hypothetical guide", alphaMode="BLEND", doubleSided=True,
                          pbrMetallicRoughness=dict(metallicFactor=0., roughnessFactor=1.)))
    for part in tree["meshes"][nodes[0]["mesh"]]["primitives"]:
        if "COLOR_0" not in part["attributes"]:
            raise RuntimeError("missing reference colours in the study")
        part["material"] = index


def _export(source, folder, data, vessel, report, workers, glb, progress):
    """Measured triangles and the scaled hypothesis are separate objects."""
    from .models import _TO_GLTF, _verify, _obj_header, write_models
    import trimesh
    chosen = report["trials"][report["preferred"]]
    placed = [dict(p, pose=report["scans"][p["id"]]["pose"]) for p in data["pieces"]
              if "pose" in report["scans"][p["id"]]]
    expected = [p["id"] for p in placed]
    if len(expected) != chosen["count"]:
        raise RuntimeError("mapped scan count does not match the selected positions")
    if expected:
        pieces = dict(pieces=placed, mm_per_unit=data["mm_per_unit"],
                      groups=[dict(id="Surviving", members=expected)])
        write_models(source, folder, pieces, workers, glb, progress)
        report["models"] = list(pieces["groups"][0]["models"])
        report["scan_error_mm"] = pieces["groups"][0]["max_export_error_mm"]
    else:
        report["models"] = []
    dest = folder/"models"
    dest.mkdir(exist_ok=True)
    mesh = Mesh(vessel.mesh.v*chosen["scale"], vessel.mesh.f)
    with (dest/"Guide.obj").open("w", encoding="ascii", newline="\n") as obj, \
            (dest/"Guide.mtl").open("w", encoding="ascii", newline="\n") as mat:
        obj.write("# Hypothetical guide, in mm. No measured sherds here.\n")
        obj.write("mtllib Guide.mtl\no Reference_guide\n")
        _obj_header(mat, "Model", (166, 183, 190))
        _obj_header(mat, "Reconstructed", (233, 166, 78))
        np.savetxt(obj, mesh.v, fmt="v %.9f %.9f %.9f")
        # Preserve face order and therefore the original PLY flag indexing.
        flags = vessel.flagged
        changes = np.r_[0, np.where(flags[1:] != flags[:-1])[0]+1, len(flags)]
        for a, b in zip(changes, changes[1:]):
            obj.write("usemtl Reconstructed\n" if flags[a] else "usemtl Model\n")
            np.savetxt(obj, mesh.f[a:b]+1, fmt="f %d %d %d")
    report["models"] += ["models/Guide.obj", "models/Guide.mtl"]
    if glb:
        scene = (trimesh.load(dest/"Surviving.glb", force="scene", process=False)
                 if expected else trimesh.Scene())
        model = trimesh.Trimesh(vertices=(mesh.v @ _TO_GLTF.T)*.001, faces=mesh.f, process=False)
        model.visual.face_colors = np.where(vessel.flagged[:, None],
                                            [234, 171, 85, 97], [146, 171, 180, 80]).astype(np.uint8)
        scene.add_geometry(model, node_name="Reference_guide", geom_name="Reference_guide")
        payload = trimesh.exchange.gltf.export_glb(scene, tree_postprocessor=_transparent_guide)
        (dest/"Study.glb").write_bytes(payload)
        checked = trimesh.load(dest/"Study.glb", force="scene", process=False)
        if set(checked.graph.nodes_geometry) != set([*expected, "Reference_guide"]):
            raise RuntimeError("missing or repeated object in the reference study")
        largest = 0.
        for key in checked.graph.nodes_geometry:
            t, name = checked.graph[key]
            geometry = checked.geometry[name]
            vertices = move(t, np.asarray(geometry.vertices)) @ _TO_GLTF * 1000.
            if key == "Reference_guide":
                reference = mesh
            else:
                scan = report["scans"][key]
                raw = Mesh.read(Path(source)/scan["file"], data["mm_per_unit"])
                reference = Mesh(move(np.asarray(scan["pose"]), raw.v), raw.f)
            if not np.array_equal(geometry.faces, reference.f) or len(vertices) != len(reference.v):
                raise RuntimeError(f"study export changed the triangles of {key}")
            error = float(np.max(np.linalg.norm(vertices-reference.v, axis=1)))
            if not np.isfinite(error) or error > .002:
                raise RuntimeError(f"study export changed the coordinates of {key}")
            largest = max(largest, error)
        report["study_error_mm"] = largest
        report["models"].append("models/Study.glb")
    report["guide_error_mm"] = _verify(dest, {"Reference_guide": mesh}, "Guide", False)
    progress("Verified the study against the source meshes")


def _write_positions(path, report):
    import csv
    rows = {r["id"]: r for r in report["sections"]}
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["scan", "section", "status", "in_layout", "local_difference", "wall_support",
                         "within_2mm", "median_distance_mm", "p90_distance_mm", "on_flagged_surface"])
        for key, scan in report["scans"].items():
            row = rows.get(scan.get("section"))
            if not row:
                writer.writerow([key, "", scan["status"], False]+[""]*6)
                continue
            idx = row["choice"]
            values = []
            if idx is not None:
                part = row["offers"][idx]["members"][key]
                values = [part["fraction"] < .5, part["fraction"], part["close"], part["distance_mm"],
                          part["p90_mm"], part["on_guess"]]
            writer.writerow([key, row["id"], row["status"], idx is not None]+(values or [""]*6))


def _tables(folder, report):
    import csv
    _write_positions(folder/"map.csv", report)
    if report["alternative"]:
        _write_positions(folder/"turns.csv", report["alternative"])
    with (folder/"sizes.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        margins = report["clay"].get("margins", [])
        writer.writerow(["size_percent", "x_mm", "y_mm", "z_mm", "mapped", "ambiguous",
                         "supported_scan_fraction", "close_scan_fraction", "guide_footprint_fraction",
                         "guide_volume_cm3", "score", "optimisation", "share_of_support_on_flagged_faces",
                         "mapped_without_flagged_support", "mapped_at_2mm", "turn_pair_support",
                         "turn_pair_support_unmarked", "turn_pair_support_2mm",
                         "sum_of_scan_hulls_cm3", "guide_exceeds_scan_hulls",
                         *[f"upper_at_{x['margin_mm']:g}mm_cm3" for x in margins],
                         *[f"guide_exceeds_upper_at_{x['margin_mm']:g}mm" for x in margins],
                         "ignore_marked_in_search", "separate_wall_score", "turn_score",
                         "guide_3d_span_ceiling_mm", "single_witness", "single_span_mm", "too_short_single",
                         "rigid_witness", "rigid_span_mm", "too_short_rigid",
                         "region_fraction", "guide_fraction_available_for_fit",
                         "mapped_at_both_sizes", "newly_mapped", "no_longer_mapped",
                         "shifted_sherds", "shift_limit_mm", "max_shift_mm", "max_rotation_deg"])
        ref = report["reference"]
        default = 1.-ref["flagged_share"] if ref.get("ignore_marked") else 1.
        limit = report["clay"]["total_mm3"]
        movement = report["size_shifts"]
        for t, test, change in zip(report["trials"], report["clay"]["sizes"], movement["trials"], strict=True):
            values = change["groups"].values()
            writer.writerow([round(100*t["scale"], 6), *t["extent_mm"], t["count"], t["ambiguous_count"],
                             t["observed_support"], t["close_support"], t["footprint"]["fraction"],
                             t["volume_mm3"]/1000. if report["clay"]["guide_usable"] else "",
                             t["objective"], t["optimisation"], t["sensitivity"]["marked_share"],
                             t["sensitivity"]["without_marked"]["count"], t["sensitivity"]["at_2mm"]["count"],
                             t["turns"]["fraction"], t["turns"]["unmarked"], t["turns"]["close"],
                             limit/1000. if limit is not None else "", test["exceeds_enclosures"],
                             *[x["upper_mm3"]/1000. for x in margins], *test.get("exceeds_bands", []),
                             report["reference"].get("ignore_marked", False),
                             t["separate_fit"], t["turns"]["score"], *span_columns(report, t["scale"]),
                             ref.get("region_share", 0.), ref.get("fit_share", default),
                             change["shared_count"], change["added_count"], change["missing_count"],
                             change["changed_count"], movement["radius_mm"],
                             max((v["shift_mm"] for v in values), default=None),
                             max((v["rotation_deg"] for v in values), default=None)])


def export_studies(source, folder, data, vessel, report, workers, glb, progress):
    """Keep two labelled exports when the two checks favour different sizes."""
    _export(source, folder, data, vessel, report, workers, glb, progress)
    other = report["alternative"]
    if other:
        (folder/"turns").mkdir()
        merged = dict(other, trials=report["trials"])
        _export(source, folder/"turns", data, vessel, merged, workers, glb, progress)
        other["models"] = ["turns/"+f for f in merged["models"]]
        for field in ("study_error_mm", "scan_error_mm", "guide_error_mm"):
            if field in merged:
                other[field] = merged[field]


def instructions(report):
    t = report["trials"][report["preferred"]]
    note = ""
    if report["alternative"]:
        turn = report["trials"][report["alternative"]["preferred"]]
        note = (f"Wall turns favours {100*turn['scale']:g}% with {turn['count']} mapped sherds. "
                "See turns.csv and turns/models/ for this second layout.\n")
    if report["reference"].get("ignore_marked"):
        note += ("The search uses only unmarked triangles. Amber areas remain visible.\n"
                 "The guide dimensions, footprint and clay check use the full drawing.\n")
    if report["reference"].get("regions"):
        note += ("Violet marks the regions you excluded from fitting. The exported guide keeps its\n"
                 "original triangles. The region selection is saved in vessel.json under reference.\n")
    return f"""SHERD FIT    /    VESSEL STUDY

Open review.html offline. Wall fit favours {100*t['scale']:g}% of native size.
{note}Pick a section to see alternative positions, wall checks and a cut.
Open Repeat check to see whether the same geometry leads to the same
positions. When two joined sections are eligible, compare their alternative
placements together. These examples leave the original layout unchanged.
A position can repeat at the wrong size or on the wrong side of a guide.
Compare sizes shows movement from the wall fit after accounting for guide
resizing at the centre of each section. The measured sherds stay rigid.
In Compare sizes, check the straight distance between measured tips with
and without proposed joins. The span and clay checks never veto a layout.
Compare the wall scores before and after fitting the pieces together.
The turn score gives more weight to closer matches at both ends.
{t['count']} of {report['eligible']} active sherds are shown in one possible layout.
{t['ambiguous_count']} of those have competing positions. A physical join
cannot be confirmed by this comparison. No scan or original join was changed.

placements.json is the unchanged assembly used as input. Only vessel.json
contains the new positions, as millimetre transforms applied to the original
scans after unit conversion. map.csv accounts for every scan. sizes.csv
compares model sizes. Fractions run from 0 to 1. Missing regions remain open.

The clay check compares a solid guide against a generous upper estimate
using the convex hull of each active scan. It assumes each scan captures
the full extent of its sherd. Blank comparisons are unavailable. The
check cannot measure the fraction of pottery missing or establish origin.
Change Scan assumption to test a distance between the scan and the real
surface, including every break. The scan margin is not the wall distance
used to fit a guide. Read Method before interpreting a shortfall.

In models/ the guide is hypothetical and separate from measured material.
Guide.obj and Surviving.obj share millimetres and the same reference frame.
Study.glb combines separate objects in metres when GLB export was requested.
If no section qualifies only the guide is present. No surface was invented
to connect sherds. Original scans are required to repeat the comparison.
"""


def map_vessel(source, out, *, placements, reference, reference_units, sizes=DEFAULT_SIZES,
               tolerance=4., workers=1, quality="standard", glb=True, progress=print,
               reference_name=None, ignore_marked=False, regions=None):
    """Apply a guide after assembly. Input order, review and geometry stay intact."""
    from .record import dump
    from .vessel_gallery import build_gallery, span_pictures, write_page
    from .workbench import _destination, _staging, _check_source
    source = Path(source)
    out = _destination(source, out)
    reference, placements = Path(reference), Path(placements)
    if workers < 1 or quality not in ("quick", "standard", "fine") or not .25 <= tolerance <= 15.:
        raise ValueError("invalid workers, report quality or distance tolerance")
    scales = sizes_to_scales(sizes)
    if any(reference.resolve() == f.resolve() for f in paths_in(source)):
        raise ValueError("keep the vessel guide outside the sherd inventory")
    started = time.monotonic()
    saved = digest(placements)
    data = load_placement(source, placements)
    vessel = read_vessel(reference, reference_units, ignore_marked=ignore_marked, regions=regions)
    if reference_name is not None:
        if (not isinstance(reference_name, str) or not reference_name.strip()
                or any(c in reference_name for c in "/\\\n\r\x00")):
            raise ValueError("invalid display name for reference")
        vessel.info["file"] = reference_name
    if any(p["sha256"] == vessel.info["sha256"] for p in data["pieces"]):
        raise ValueError("the reference duplicates a scan in the tray")
    with _staging(out, progress) as folder:
        tray = prepare_tray(source, data, workers, progress)
        trials = compare_vessel(tray, vessel, scales, tolerance, workers, progress)
        record = report_record(tray, vessel, trials, tolerance, time.monotonic()-started)
        # The selected rank alone cannot recover a body pose at another
        # size. Preserve all accepted rigid motions, including empty maps.
        record["layouts"] = [{k: t["offers"][k][j]["pose"] for k, j in t["selected"].items()}
                             for t in trials]
        record["size_shifts"] = size_shifts(tray.groups, record)
        record["placements_sha256"] = saved
        record["stability"] = recheck(tray, vessel, trials, record, workers, progress)
        export_studies(source, folder, data, vessel, record, workers, glb, progress)
        gallery = build_gallery(source, data, vessel, trials, record, workers, quality, progress, tray.groups)
        gallery["spans"] = span_pictures(tray, vessel, record["span"])
        (folder/"placements.json").write_bytes(placements.read_bytes())
        if digest(reference) != vessel.info["sha256"] or digest(folder/"placements.json") != saved:
            raise ValueError("reference or saved placements changed during the comparison")
        _check_source(source, data)
        record["elapsed_seconds"] = round(time.monotonic()-started, 3)
        dump(folder/"vessel.json", record)
        _tables(folder, record)
        if glb:
            from .study_models import study_models
            gallery["models"] = study_models(tray, vessel, record, digest(folder/"vessel.json"),
                                             workers, progress)
        write_page(folder, record, gallery)
        (folder/"START-HERE.txt").write_text(instructions(record), encoding="utf-8")
    progress(f"Open {out/'review.html'}")
    return record
