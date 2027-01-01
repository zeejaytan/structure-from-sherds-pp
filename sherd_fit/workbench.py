"""One folder in, one complete and reproducible review package out."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
from tempfile import mkdtemp
import time

from .comparison import compare
from .engine import inventory_id, solve
from .gallery import PRESETS, pictures, thumbnail
from .geometry import checked_pose
from .intake import UNITS, digest, paths_in
from .models import write_models
from .record import dump, manifest, read_review, save_records
from .report import page


def _destination(source, out):
    destination = Path(out).absolute()
    if os.path.lexists(destination):
        raise FileExistsError(f"choose a new output folder, already exists: {destination}")
    if destination.resolve().is_relative_to(Path(source).resolve()):
        raise ValueError("put the output folder outside the scan directory")
    return destination


@contextmanager
def _staging(out, progress):
    """Publish a whole folder or leave a named, inspectable working directory."""
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = Path(mkdtemp(prefix=f".{out.name}.incomplete-", dir=out.parent))
    try:
        yield partial
        if os.path.lexists(out):
            raise FileExistsError(f"output already exists: {out}")
        partial.rename(out)
    except BaseException:
        progress(f"Stopped before publication. Unfinished files are in {partial}")
        raise


def instructions(data, *, models="models/"):
    c = data["counts"]
    noun = "assembly" if c["groups"] == 1 else "assemblies"
    text = f"""SHERD FIT    /    {data["title"]}

Open review.html in a recent browser. Everything in that file works offline.
The proposed groups contain {c["placed"]} of {c["tray"]} scans. {c["loose"]} are unplaced.
The tray has {c["groups"]} proposed {noun}. Missing material stays missing.
A group can be part of a vessel. A connection can be wrong.
Review the priority joins first, especially a join holding two sections together.
Colours distinguish neighbouring pieces. They are not the colour of the clay.

IN THIS FOLDER
inventory.csv lists every scan, its group or status and its identifier.
joins.csv lists measured contacts in the proposed assemblies.
placements.json records the original file digests and poses in millimetres.
review.json contains the decisions already applied in this run.
"""
    if "flow" in data:
        text += """
flow.csv compares predicted movements with measured contacts. Review pairs
stay outside the models. Supply the same --flow files again when revising.
"""
    if data.get("delivery") == "example":
        text += """
This is an example tray. Its full 3D files were checked and discarded.
key.csv lists the hidden sources, revealed only after the fit was recorded.
"""
    elif c["groups"] and not models:
        text += """
This is a preview. To recreate the models from these placements, use
Make models under Recent trays in Sherd Fit.
"""
    elif c["groups"]:
        text += f"""
Open the 3D models on the processing machine in
{models}
OBJ and its adjacent MTL use millimetres with Z up. GLB, if written, uses metres
with Y up. Each object is a scan ID from the inventory. The cameras in the
report are separate from the poses. Every assembly has its own coordinate frame.
"""
    else:
        text += """
No join survived the checks, so there is no models folder. Look for insufficient
edges, possible repeats or excluded scans. Check that the scale is correct and
that the scans include both walls and the break surfaces.
"""
    return text + f"""
CORRECTIONS
Save review in the browser to download your decisions. Run on the same scans
and units with --review and a new output folder. Replace SCANS and SAVED.json.

sherd-fit assemble SCANS --units {data["input_units"]} --review SAVED.json --out revised

REBUILD
Keep placements.json with the unchanged original scans to recreate the models.

sherd-fit rebuild SCANS --placements placements.json --out rebuilt

Use an allocated compute node for processing on Spartan. Exports and reviews
are proposals for inspection. Do not use them alone to decide a physical join.
"""


def _check_source(source, data):
    actual = [(p.name, digest(p)) for p in paths_in(source)]
    expected = [(p["file"], p["sha256"]) for p in data["pieces"]]
    if sorted(actual) != sorted(expected):
        raise ValueError("scan contents or filenames differ from the recorded tray")
    if inventory_id(expected, data["input_units"]) != data["tray"]:
        raise ValueError("tray and units do not match the recorded fingerprint")


def publish(result, source, out, *, title=None, workers=1, quality="standard", glb=True,
            progress=print, delivery="models", baseline=None):
    source = Path(source)
    out = _destination(source, out)
    if quality not in PRESETS or workers < 1:
        raise ValueError("invalid report quality or number of workers")
    data = manifest(result, (title or "").strip() or source.resolve().name or "Tray")
    if delivery not in ("models", "preview", "example"):
        raise ValueError("unknown delivery option")
    data["delivery"] = delivery
    start = time.perf_counter()
    with _staging(out, progress) as work:
        write_models(source, work, data, workers, glb, progress)
        exported = time.perf_counter()
        gallery = pictures(source, data, workers, quality, progress)
        if data.get("flow"):
            from .flow_gallery import prepare
            from .flow_inspection import inspect_trials
            inspect_trials(source, data, workers, progress)
            gallery["flow"] = prepare(source, data, workers, progress)
        if baseline is not None:
            if any(p.get("added") for p in data["pieces"]):
                earlier = {p["id"] for p in data["pieces"] if not p.get("added")}
                if not isinstance(baseline, dict) or baseline.keys() != earlier:
                    raise ValueError("comparison inventory does not match the earlier tray")
                baseline = {p["id"]: baseline.get(p["id"]) for p in data["pieces"]}
            gallery["comparison"] = compare(source, data, baseline, workers, progress)
        thumbnail(gallery, work/"preview.png")
        _check_source(source, data)
        finish = time.perf_counter()
        data["seconds"].update(models=round(exported-start, 3), views=round(finish-exported, 3))
        data["views"] = quality
        if delivery != "models":
            for group in data["groups"]:
                group["models"] = []
        save_records(work, data)
        (work/"review.html").write_text(page(data, gallery), encoding="utf-8")
        models = "models/" if delivery == "models" else None
        (work/"START-HERE.txt").write_text(instructions(data, models=models), encoding="utf-8")
    progress(f"Open {out/'review.html'}")
    return data


def assemble(source, out, *, units, review=None, workers=1, title=None, quality="standard",
             glb=True, progress=print, delivery="models", flow=(), audit_only=False):
    """Take only the scan directory, scale and optional review into fitting."""
    _destination(source, out)
    if quality not in PRESETS:
        raise ValueError("invalid report quality")
    decisions, baseline = read_review(review) if review else (None, None)
    result = solve(paths_in(source), units, workers, decisions, progress,
                   flow=flow, audit_only=audit_only)
    return publish(result, source, out, title=title, workers=workers, quality=quality,
                   glb=glb, progress=progress, delivery=delivery, baseline=baseline)


def _check_placements(source, data):
    # Never use arbitrary JSON values as paths, object names, colours or poses.
    if data["schema"] != "sherd-fit/tray-1" or UNITS[data["input_units"]] != data["mm_per_unit"]:
        raise ValueError("unrecognised placements or units")
    _check_source(source, data)
    groups = {}
    for k, group in enumerate(data["groups"], 1):
        name = f"A{k:02}"
        if group["id"] != name:
            raise ValueError("invalid assembly ID")
        groups[name] = []
    for k, p in enumerate(data["pieces"], 1):
        if p["id"] != f"S{k:03}" or not re.fullmatch(r"#[0-9a-fA-F]{6}", p["colour"]):
            raise ValueError("invalid scan identifier or colour")
        if p["group"] is None:
            if p["pose"] is not None:
                raise ValueError("an unplaced sherd must not have a pose")
            continue
        groups[p["group"]].append(p["id"])
        p["pose"] = checked_pose(p["pose"], p["id"]).tolist()
    for g in data["groups"]:
        if groups[g["id"]] != g["members"] or len(g["members"]) < 2:
            raise ValueError("assembly membership does not match the inventory")


def rebuild(source, out, *, placements, workers=1, glb=True, progress=print):
    """Recreate full geometry from recorded placements, without a new solve."""
    out = _destination(source, out)
    if workers < 1:
        raise ValueError("use at least one worker")
    data = json.loads(Path(placements).read_text(encoding="utf-8-sig"))
    try:
        _check_placements(source, data)
    except (KeyError, IndexError, TypeError, OverflowError) as exc:
        raise ValueError("invalid placements.json") from exc
    if not data["groups"]:
        raise ValueError("there are no assemblies to rebuild in this tray")
    with _staging(out, progress) as work:
        write_models(Path(source), work, data, workers, glb, progress)
        data["delivery"] = "models"
        dump(work/"placements.json", data)
    progress(f"Rebuilt models in {out/'models'}")
    return data
