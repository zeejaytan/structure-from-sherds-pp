"""Reproduce a published example from its original corpus on a compute node.

With no review, reproduce the exact export from the recorded placements.
With a saved review, run the fitter again on the same anonymous input.
The reference key and score are never passed to the fitter or exporter.
"""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .tray_experiment import _build, CASES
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example", type=Path, help="one case directory under keep/")
    parser.add_argument("--out", type=Path, required=True, help="a new folder")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--review", type=Path, help="refit with your saved review JSON")
    args = parser.parse_args()
    replay(args.example, args.out, args.workers, args.review)


if __name__ == "__main__":
    main()
