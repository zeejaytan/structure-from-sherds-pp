"""Reproduce a published example from its original corpus on a compute node.

With no review, reproduce the exact export from the recorded placements.
With a saved review, run the fitter again on the same anonymous input.
With --readings, measure the original joins without exporting models.
The reference key and score are never passed to the fitter or exporter.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .tray_experiment import _build, CASES
from sherd_fit.geometry import Mesh
from sherd_fit.sections import measured_sections
from sherd_fit.workbench import _check_source, assemble, rebuild


@contextmanager
def original_tray(example, workers):
    if workers < 1:
        raise ValueError("use at least one worker")
    example = Path(example)
    trial = json.loads((example/"trial.json").read_text(encoding="utf8"))
    if trial["name"] not in CASES:
        raise ValueError("unknown example")
    record = json.loads((example/"placements.json").read_text(encoding="utf8"))
    if record["delivery"] != "example" or record["input_units"] != "mm":
        raise ValueError("expected an original trial export")
    with TemporaryDirectory(prefix="sherd-replay-") as temp:
        folder = Path(temp)/"scans"
        entries, _ = _build(folder, trial["name"], workers, trial["seed"])
        # Stop even on an invisible change such as a different float encoding.
        _check_source(folder, record)
        yield folder, entries, record


def replay(example, out, workers, review=None):
    example = Path(example)
    with original_tray(example, workers) as (folder, _, record):
        if review is not None:
            return assemble(folder, out, units="mm", workers=workers, review=review,
                            title=record["title"] + " · revised")
        return rebuild(folder, out, placements=example/"placements.json", workers=workers)


def readings(example, out, workers):
    """Add measurements to a historical review only at matching cuts.

    The laptop gate checks each outline digest before displaying the values.
    Only the measurements and the digests need to travel with the report.
    """
    with original_tray(example, workers) as (folder, _, record):
        inventory = {p["id"]: p for p in record["pieces"]}
        joins = {}

        def measure(contact):
            _, _, cuts = measured_sections(contact, meshes)
            for cut in cuts:
                encoded = json.dumps(cut.pop("lines"), separators=(",", ":")).encode()
                cut["sha256"] = sha256(encoded).hexdigest()
            return contact["id"], cuts

        with ThreadPoolExecutor(workers) as pool:
            for group in record["groups"]:
                meshes = {}
                for key in group["members"]:
                    p = inventory[key]
                    mesh = Mesh.read(folder/p["file"], record["mm_per_unit"])
                    meshes[key] = mesh, np.asarray(p["pose"]), p["colour"]
                joins.update(pool.map(measure, group["contacts"]))
        with Path(out).open("x", encoding="utf8") as stream:
            json.dump(dict(tray=record["tray"], joins=joins), stream,
                      separators=(",", ":"), allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", type=Path, help="one case directory under keep/")
    parser.add_argument("--out", type=Path, required=True, help="new folder, or new JSON file for --readings")
    parser.add_argument("--workers", type=int, default=1)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review", type=Path, help="refit with your saved review JSON")
    mode.add_argument("--readings", action="store_true", help="recover readings for the original review")
    args = parser.parse_args()
    if args.readings:
        return readings(args.example, args.out, args.workers)
    replay(args.example, args.out, args.workers, args.review)


if __name__ == "__main__":
    main()
