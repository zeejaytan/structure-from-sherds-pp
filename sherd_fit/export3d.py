"""Turn saved positions into models, with no matching or placement search."""

from dataclasses import asdict
import json
from pathlib import Path

import numpy as np

from . import __version__
from .geometry import checked_pose
from .inspection import inspect_sections
from .intake import digest
from .layouts import BOARDS, SPLIT, choose, held_links, separated_sections, unresolved_flags
from .mapping import _export, load_placement
from .models import _load, write_models
from .record import dump
from .vessel import read_vessel
from .workbench import _check_source, _destination, _staging


def _board(bounds):
    """Pack axis-aligned boxes on open shelves. Translate only, never rotate."""
    sizes = {k: hi-lo for k, (lo, hi) in bounds.items()}
    gap = max(15., .055*max(max(size[:2]) for size in sizes.values()))
    width = max(max(v[0] for v in sizes.values()),
                np.sqrt(1.55*sum((v[0]+gap)*(v[1]+gap) for v in sizes.values())))
    # Keep a deterministic order while reducing wasted space in each row.
    order = sorted(sizes, key=lambda k: (-sizes[k][1], -sizes[k][0], k))
    x = y = row = right = 0.
    offsets = {}
    for k in order:
        w, h, _ = sizes[k]
        if x and x+w > width:
            y += row+gap
            x = row = 0.
        offsets[k] = np.array([x, y, 0.])-bounds[k][0]
        row, right = max(row, h), max(right, x+w)
        x += w+gap
    centre = np.array([right, y+row, 0.])/2.
    return {k: (d-centre).tolist() for k, d in offsets.items()}, float(gap)


def _assemblies(source, data, option):
    board = option.key in BOARDS
    placed = [p.copy() for p in data["pieces"] if p["group"] and (board or p["group"] == option.key)]
    if not board:
        return placed, {}, None
    if option.key in SPLIT:
        slots = separated_sections(data, option.key)
        if set(slots) != {p["id"] for p in placed}:
            raise ValueError("different sherds in the separated layout")
        for p in placed:
            slot = slots[p["id"]]
            p["group"] = None if slot == p["id"] else slot
    boxes = {}
    for p in placed:
        v = _load(source, p, data["mm_per_unit"]).v
        k = p["group"] or p["id"]
        lo, hi = boxes.get(k, (np.inf, -np.inf))
        boxes[k] = (np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0)))
    offsets, gap = _board(boxes)
    for p in placed:
        pose = np.array(p["pose"])
        pose[:3, 3] += offsets[p["group"] or p["id"]]
        p["pose"] = pose.tolist()
    return placed, offsets, gap


def _positions(study, option):
    i = option.trial
    trial = study["trials"][i]
    if option.repeat is not None:
        return study["stability"][str(i)]["repeats"][option.repeat]["poses"], None
    selected = trial["selected"]
    saved = study["layouts"][i] if "layouts" in study else None
    if option.key in ("map", "turns"):
        part = study if option.key == "map" else study["alternative"]
        poses = {}
        for section in part["sections"]:
            k, j = section["id"], section["choice"]
            if (j != selected.get(k) or (j is None) != (section["pose"] is None)
                    or (j is not None and (type(j) is not int or j < 0
                        or section["pose"] != section["offers"][j]["pose"]))):
                raise ValueError("the saved section choices disagree with the vessel map")
            if j is not None:
                poses[k] = section["pose"]
        if saved is not None and poses != saved:
            raise ValueError("the stored guide positions disagree")
        scans = part["scans"]
    else:
        poses, scans = saved, None
    if set(poses) != set(selected):
        raise ValueError("missing or extra section in the guide layout")
    return poses, scans


def _mapped(data, study, option):
    poses, scans = _positions(study, option)
    groups = {g["id"]: g["members"] for g in data["groups"]}
    active = {p["id"]: p for p in data["pieces"] if p["status"] not in ("set aside", "possible repeat")}
    groups.update({k: [k] for k, p in active.items() if not p["group"]})
    primary = study["sections"]
    if (len(primary) != len(groups) or {s["id"]: s["members"] for s in primary} != groups
            or set(poses)-groups.keys() or study["mm_per_unit"] != data["mm_per_unit"]
            or len(active) != study["eligible"]):
        raise ValueError("the vessel map has different sections or units")
    transforms = {k: checked_pose(t, k) for k, t in poses.items()}
    placed = []
    for p in data["pieces"]:
        k = p["id"]
        owner = p["group"] or k
        saved = (scans if scans is not None else study["scans"])[k]
        if saved["sha256"] != p["sha256"] or saved["file"] != p["file"]:
            raise ValueError(f"the scan inventory changed for {k}")
        if scans is not None and ("pose" in saved) != (owner in transforms):
            raise ValueError("placed scans differ from the saved sections")
        if owner in transforms:
            if k not in active or saved["section"] != owner:
                raise ValueError(f"inactive or misplaced scan {k}")
            pose = transforms[owner]
            if p["group"]:
                pose = pose @ np.asarray(p["pose"])
            # Re-evaluate the motion of every member, even in an exact export.
            if scans is not None:
                actual = checked_pose(saved["pose"], k)
                if not np.allclose(pose, actual, rtol=0., atol=1.e-8):
                    raise ValueError(f"the scan position disagrees with its section for {k}")
                pose = actual
            placed.append(dict(p, pose=pose.tolist()))
    return placed


def _guide(reference, study):
    info = study["reference"]
    if digest(reference) != info["sha256"]:
        raise ValueError("select the unchanged guide used for this study")
    vessel = read_vessel(reference, info["units"])
    if (vessel.info["sha256"] != info["sha256"] or vessel.info["mm_per_unit"] != info["mm_per_unit"]
            or vessel.info["centre_mm"] != info["centre_mm"]):
        raise ValueError("the guide or its coordinate frame changed")
    return vessel


def _models(source, folder, data, option, placed, guide, workers, progress):
    """Use exactly the same triangle round trip as a fresh assembly or map."""
    keys = [p["id"] for p in placed]
    name = "Surviving" if option.trial is not None else (
        "Sections" if option.key in BOARDS else option.key)
    if guide is not None:
        scans = {p["id"]: {} for p in data["pieces"]}
        scans.update({p["id"]: p for p in placed})
        report = dict(preferred=0, trials=[dict(scale=option.scale, count=len(keys))], scans=scans)
        _export(source, folder, data, guide, report, workers, True, progress)
        return report["models"], max(report[k+"_error_mm"] for k in ("scan", "study", "guide"))
    group = dict(id=name, members=keys)
    write_models(source, folder, dict(pieces=placed, groups=[group], mm_per_unit=data["mm_per_unit"]),
                 workers, True, progress)
    return group["models"], group["max_export_error_mm"]


def instructions(record):
    text = [record["title"], "", record["description"], record["meaning"], "",
            "Full detail on the compute host in models/",
            *["  "+path for path in record["models"]], "",
            "GLB uses metres, with Y up. OBJ uses millimetres, with Z up.",
            "Keep each full OBJ with its matching MTL. Colours identify pieces.",
            "Only measured scans belong to the surviving object. Empty areas stay open."]
    if record.get("unchecked_links"):
        held = record["held_links"]
        if held:
            text.append("Shown apart   "+", ".join(held))
        retained = [k for k in record["unchecked_links"] if k not in held]
        if retained:
            text.append("Check these joins   "+", ".join(retained))
    screen = record.get("overlaps")
    if screen:
        text.extend(["", "Possible overlaps within sections"])
        for hit in screen["warnings"]:
            text.append("  "+hit["section"]+"   "+hit["first"]+" and "+hit["second"])
        text.append("A warning is a point to inspect. Gaps, holes and folds limit the check.")
        text.append("Absence of a warning does not establish clearance.")
    if record["guide"]:
        text.append("Reference_guide is a separate hypothesis. It is never measured clay.")
    if record["portable"]:
        text.extend(["", "Open review.html to rotate and save a display copy.",
                     "Sherds.glb is a reduced inspection model. Use the original scans for measurement."])
    elif record.get("notice"):
        text.extend(["", record["notice"]])
    return "\n".join(text)+"\n"


def _size_note(study, option):
    """The size comparison uses the main saved layouts, never repeat poses."""
    if option.trial is None or option.repeat is not None or "size_shifts" not in study:
        return ""
    check = study["size_shifts"]
    index = option.trial
    if index == check["baseline"]:
        comparisons = [(i, t) for i, t in enumerate(check["trials"]) if t["comparable"]]
    else:
        comparisons = [(check["baseline"], check["trials"][index])]
    moved = [(r["shift_mm"], i, k, r) for i, t in comparisons
             for k, r in t["groups"].items() if k in t["changed"]]
    if not moved:
        return ""
    shift, other, name, reading = max(moved)
    size = 100*study["trials"][other]["scale"]
    detail = "a similar score" if index == check["baseline"] else "the wall fit"
    return (f" Compared with {size:g}% ({detail}), {name} differs by {shift:.1f} mm "
            f"beyond resizing and turns {reading['rotation_deg']:.1f}°.")


def export_model(source, out, *, placements, vessel=None, layout=None, reference=None,
                 workers=1, portable=True, progress=print):
    """Reconstruct exactly one saved layout and publish only verified models."""
    if workers < 1:
        raise ValueError("use at least one worker")
    source, placements = Path(source), Path(placements)
    out = _destination(source, out)
    if vessel is not None:
        vessel = Path(vessel)
    if reference is not None:
        reference = Path(reference)
    signature = digest(placements)
    progress("Checking the original scans against the saved assembly")
    data = load_placement(source, placements)
    study = None
    study_hash = None
    guide = None
    offsets, gap = {}, None
    try:
        if vessel is not None:
            study_hash = digest(vessel)
            study = json.loads(Path(vessel).read_text(encoding="utf-8-sig"))
            if study.get("placements_sha256") != signature:
                raise ValueError("choose the original placements saved with this map")
        option = choose(data, study, layout)
        proposal = option.key.startswith("flow-")
        if proposal:
            from .flow_export import inspection_layout
            if reference is not None or vessel is not None:
                raise ValueError("a model proposal cannot include a vessel map or guide")
            placed, meaning = inspection_layout(data, option)
        elif option.trial is None:
            if reference is not None:
                raise ValueError("only a saved vessel layout can include a guide")
            placed, offsets, gap = _assemblies(source, data, option)
            meaning = ("Sections have been spaced apart for display. Their relative locations are unknown."
                       if offsets else "The proposed joins are shown in their saved assembly frame.")
        else:
            placed = _mapped(data, study, option)
            if reference is not None:
                guide = _guide(Path(reference), study)
            meaning = ("One possible position on a hypothetical vessel. Gaps are left open. "
                       "A position on this guide is not evidence of a join.")
            meaning += _size_note(study, option)
        if not placed or len(placed) != option.count:
            raise ValueError("the number of sherds differs from the saved layout")
        keys = {p["id"] for p in placed}
        if len(keys) != len(placed):
            raise ValueError("duplicate accession in model")
        flags = [] if proposal else [k for k in unresolved_flags(data) if set(k.split("-")) <= keys]
        held = held_links(data, option.key)
        if option.key in SPLIT:
            n = len(held)
            singles = sum(p["group"] is None for p in placed)
            what = f"{n} unchecked unusual " + ("join is" if n == 1 else "joins are")
            meaning = (what + " shown apart. The spacing is for inspection. "
                       "The saved assembly is unchanged.")
            retained = len(flags)-n
            if retained:
                noun = "pair stays" if retained == 1 else "pairs stay"
                meaning += f" {retained} flagged {noun} together for review."
            if singles:
                meaning += f" {singles} " + ("sherd now stands" if singles == 1 else
                                            "sherds now stand") + " alone."
        elif flags:
            what = "join" if len(flags) == 1 else "joins"
            meaning += f" Includes {len(flags)} unchecked unusual {what}."
    except (IndexError, KeyError, AttributeError, TypeError, OverflowError) as exc:
        raise ValueError("incomplete or unreadable model record") from exc
    screen = None
    if option.trial is None:
        # For a trial the assembly graph and the old poses do not describe
        # what the conservator will actually see. Test the displayed pieces.
        visible = data
        if proposal:
            visible = dict(data, pieces=placed, groups=[dict(id=option.key, members=sorted(keys))])
        screen = inspect_sections(source, visible, placed, offsets, workers, progress)
        n = len(screen["warnings"])
        if n:
            what = "overlap" if n == 1 else "overlaps"
            scope = "this trial" if proposal else "the saved sections"
            meaning += f" Check {n} possible {what} in {scope}."
    with _staging(out, progress) as folder:
        files, error = _models(source, folder, data, option, placed, guide, workers, progress)
        info = dict(schema="sherd-fit/export-1", version=__version__, tray=data["tray"], title=data["title"],
                    placements_sha256=signature, vessel_sha256=study_hash,
                    layout=asdict(option), description=option.description, meaning=meaning,
                    reference=study["reference"] if option.trial is not None else None, guide=guide is not None,
                    coordinates="Column-vector rigid poses from scan millimetres to OBJ millimetres (Z up). "
                                "GLB metres (Y up) = [x, z, -y] / 1000.",
                    offsets_mm=offsets, display_gap_mm=gap, overlaps=screen,
                    unchecked_links=flags, links_separated=option.key in SPLIT, held_links=held,
                    pieces=[{k: p[k] for k in ("id", "file", "group", "pose", "sha256", "colour")}
                            for p in placed],
                    omitted=[dict(id=p["id"], file=p["file"], status=p["status"]) for p in data["pieces"]
                             if p["id"] not in keys],
                    eligible=study["eligible"] if option.trial is not None else None,
                    models={path: digest(folder/path) for path in files}, max_export_error_mm=error,
                    portable={})
        if portable:
            from .portable import create_preview
            create_preview(source, folder, data["mm_per_unit"], placed, guide, info, workers, progress)
        (folder/"placements.json").write_bytes(placements.read_bytes())
        if (digest(folder/"placements.json") != signature or (vessel and digest(vessel) != study_hash)
                or (reference and digest(reference) != guide.info["sha256"])):
            raise ValueError("a source record changed during export")
        _check_source(source, data)
        dump(folder/"export.json", info)
        (folder/"START-HERE.txt").write_text(instructions(info), encoding="utf8")
    progress(f"Verified {len(placed)} sherds in {out/'models'}")
    return info
