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

    with TemporaryDirectory(prefix="sherd-fit-") as tmp:
        product = (Path(tmp) if preview else run/"out")/"fit"
        if config.get("rebuild"):
            update("Checking the source scans against the saved placements")
            record = rebuild(source, product, placements=folder/"placements.json",
                             workers=workers, progress=update)
        else:
            decision = folder/"review.json" if config.get("review") else None
            update("Preparing the scan inventory")
            record = assemble(source, product, units=config["units"], title=config["title"],
                              quality=config["quality"], review=decision,
                              delivery="preview" if preview else "models",
                              workers=workers, progress=update)
        for name in ("review.html", "preview.png", "placements.json", "inventory.csv",
                     "joins.csv", "review.json"):
            file = product/name
            if file.is_file():
                (keep/name).write_bytes(file.read_bytes())
        models = None if preview or not record["groups"] else str(product/"models")
        if not config.get("rebuild"):
            (keep/"START-HERE.txt").write_text(instructions(record, models=models), encoding="utf8")
        hashes = {p.name: digest(p) for p in keep.iterdir() if p.is_file() and p.name != "spartan.json"}
        info = dict(title=record["title"], run=run.name, input=str(source), sha256=hashes,
                    units=record["input_units"], models=models, preview=preview,
                    counts=record["counts"], tray=record["tray"], thumbnail=not config.get("rebuild"),
                    commit=json.loads((run/"run.json").read_text())["commit"])
        dump(keep/"spartan.json", info)
        update(f"Finished. {info['counts']['placed']} of {info['counts']['tray']} scans placed")
