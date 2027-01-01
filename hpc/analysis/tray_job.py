"""Spartan application job. Inputs stay in place. Only small records travel."""

import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from sherd_fit.intake import digest, paths_in
from sherd_fit.record import dump
from sherd_fit.workbench import assemble, instructions, rebuild


def run_job(run, params, workers):
    key = params["request"]
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("invalid tray request")
    folder = run.parents[1]/"inputs"/"sherd-fit"/key
    config = json.loads((folder/"request.json").read_text(encoding="utf8"))
    source = Path(config["source"])
    if not source.is_absolute() or not source.is_dir():
        raise ValueError(f"choose an existing absolute scan folder on Spartan, received {source}")
    if config.get("input_sizes"):
        actual = {p.name: p.stat().st_size for p in paths_in(source)}
        if config["input_sizes"] != actual:
            raise ValueError("The uploaded scans differ from the selected inventory. Check the scan folder.")
    keep = run/"keep"
    preview = config.get("preview", False)

    def update(message):
        print(message, flush=True)
        (run/"logs/progress.txt").write_text(message+"\n", encoding="utf8")

    guide = config.get("guide")
    if config.get("placements_sha256") and digest(folder/"placements.json") != config["placements_sha256"]:
        raise ValueError("The uploaded placements have changed. Select the assembly again.")
    with TemporaryDirectory(prefix="sherd-fit-") as tmp:
        product = (Path(tmp) if preview else run/"out")/"fit"
        export = config.get("export")
        request = config.get("prediction")
        if request and (export or guide or config.get("rebuild")):
            raise ValueError("predictions require a new assembly")
        if export:
            from sherd_fit.export3d import export_model
            if guide or config.get("review") or config.get("rebuild") or preview:
                raise ValueError("an export uses saved positions only")
            positions = folder/"placements.json"
            record = json.loads(positions.read_text(encoding="utf-8-sig"))
            if config["units"] != record["input_units"]:
                raise ValueError("Use the original scan units for this export.")
            study = folder/"vessel.json" if export["vessel_sha256"] else None
            if study and digest(study) != export["vessel_sha256"]:
                raise ValueError("The saved map has changed. Choose it again.")
            ref = Path(export["overlay"]) if export["overlay"] else None
            if ref and (not ref.is_absolute() or not ref.is_file() or digest(ref) != export["reference_sha256"]):
                raise ValueError("The guide changed. Export the scans alone or use the original guide.")
            model = export_model(source, product, placements=positions, vessel=study, reference=ref,
                                 layout=export["key"], workers=workers, progress=update)
            if (sorted(p["id"] for p in model["pieces"]) != export["ids"]
                    or model["placements_sha256"] != config["placements_sha256"]
                    or model["vessel_sha256"] != export["vessel_sha256"]):
                raise ValueError("The model inventory does not match the export request.")
        elif guide:
            from sherd_fit.mapping import map_vessel, instructions as study_instructions
            if config.get("rebuild") or config.get("review") or preview:
                raise ValueError("a comparison requires a saved assembly and a separate guide")
            if guide.get("regions") is not None and not isinstance(guide["regions"], dict):
                raise ValueError("Expected a region selection in the guide request.")
            ref = Path(guide["path"])
            if (not ref.is_absolute() or not ref.is_file()
                    or (guide.get("sha256") and digest(ref) != guide["sha256"])):
                raise ValueError("The guide is missing or has changed. Select the reference again.")
            record = json.loads((folder/"placements.json").read_text(encoding="utf-8-sig"))
            if config["units"] != record["input_units"]:
                raise ValueError("Use the original scan units for this assembly.")
            update("Checking the original assembly and the vessel guide")
            study = map_vessel(source, product, placements=folder/"placements.json", reference=ref,
                               reference_units=guide["units"], reference_name=guide["file"],
                               sizes=guide["sizes"], tolerance=guide["tolerance_mm"],
                               ignore_marked=guide.get("ignore_marked", False), regions=guide.get("regions"),
                               workers=workers, quality=config["quality"], progress=update)
            if guide.get("sha256") and study["reference"]["sha256"] != guide["sha256"]:
                raise ValueError("The uploaded guide changed during comparison.")
        elif config.get("rebuild"):
            update("Checking the source scans against the saved placements")
            record = rebuild(source, product, placements=folder/"placements.json",
                             workers=workers, progress=update)
        else:
            decision = folder/"review.json" if config.get("review") else None
            paths = []
            if request:
                from .tray_flow import run_predictions
                paths = run_predictions(run, request, source, config["units"], decision, workers, update)
            update("Preparing the scan inventory")
            record = assemble(source, product, units=config["units"], title=config["title"],
                              quality=config["quality"], review=decision,
                              delivery="preview" if preview else "models",
                              flow=paths, audit_only=bool(request and not request["extend"]),
                              workers=workers, progress=update)
        for name in ("review.html", "preview.png", "placements.json", "inventory.csv",
                     "joins.csv", "flow.csv", "review.json", "vessel.json", "map.csv", "sizes.csv", "turns.csv"):
            file = product/name
            if file.is_file():
                (keep/name).write_bytes(file.read_bytes())
        models = None if preview or not (guide or export or record["groups"]) else str(product/"models")
        if export:
            for name in ("export.json", *model["portable"]):
                if name not in ("export.json", "Sherds.glb", "With-guide.glb"):
                    raise ValueError("Unexpected 3D display file")
                (keep/name).write_bytes((product/name).read_bytes())
            text = (product/"START-HERE.txt").read_text(encoding="utf8")
            (keep/"START-HERE.txt").write_text(text+f"\nFull detail on Spartan\n{models}\n", encoding="utf8")
        elif guide:
            text = study_instructions(study) + f"\nThe model files remain on Spartan in\n{models}\n"
            if study["alternative"]:
                text += f"Wall turns models are in\n{product/'turns'/'models'}\n"
            (keep/"START-HERE.txt").write_text(text, encoding="utf8")
        elif not config.get("rebuild"):
            (keep/"START-HERE.txt").write_text(instructions(record, models=models), encoding="utf8")
        hashes = {p.name: digest(p) for p in keep.iterdir() if p.is_file() and p.name != "spartan.json"}
        info = dict(title=record["title"], run=run.name, input=str(source), sha256=hashes,
                    units=record["input_units"], models=models, preview=preview,
                    counts=record["counts"], tray=record["tray"], thumbnail=not config.get("rebuild"),
                    commit=json.loads((run/"run.json").read_text())["commit"])
        if export:
            info["exported"] = dict(portable=model["portable"], description=model["description"],
                                    notice=model.get("notice"), guide=model["guide"])
        elif guide:
            trial = study["trials"][study["preferred"]]
            alternate = study["alternative"]
            if alternate:
                option = study["trials"][alternate["preferred"]]
                info["turn_models"] = str(product/"turns"/"models")
                info["turn_map"] = dict(scale=option["scale"], count=option["count"],
                                        ambiguous=option["ambiguous_count"])
            info.update(mapped=True, surface_checks=True, mapping=dict(reference=study["reference"]["file"],
                        ignore_marked=study["reference"].get("ignore_marked", False),
                        regions=study["reference"].get("regions"),
                        sha256=study["reference"]["sha256"], count=trial["count"],
                        eligible=study["eligible"], ambiguous=trial["ambiguous_count"], scale=trial["scale"]))
        dump(keep/"spartan.json", info)
        if export:
            update(f"Finished. Verified the 3D export of {len(model['pieces'])} sherds")
        elif guide:
            update(f"Finished. {trial['count']} of {study['eligible']} active sherds on the guide")
        else:
            update(f"Finished. {info['counts']['placed']} of {info['counts']['tray']} scans placed")
