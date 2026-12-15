"""Command-line entry. Configure worker processes before loading NumPy."""

import argparse
import os
from pathlib import Path
import sys

from . import __version__


def arguments():
    parser = argparse.ArgumentParser(
        prog="sherd-fit",
        description="Fit scanned pottery fragments and review the proposed assemblies offline.")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    modes = parser.add_subparsers(dest="command", required=True)
    fit = modes.add_parser("assemble", help="find separate assemblies and unmatched scans")
    rebuild = modes.add_parser("rebuild", help="recreate models from placements without fitting again")
    for sub in (fit, rebuild):
        sub.add_argument("source", type=Path, help="folder of scans, one OBJ, PLY or STL per sherd")
        sub.add_argument("--out", type=Path, required=True, help="new result directory")
        sub.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1),
                         help="parallel workers (default up to 4)")
        sub.add_argument("--no-glb", dest="glb", action="store_false", help="write OBJ and MTL only")
    fit.add_argument("--units", choices=("mm", "cm", "m", "in"), required=True,
                     help="length unit shared by every input mesh")
    fit.add_argument("--review", type=Path, help="apply a review JSON saved for the same tray")
    fit.add_argument("--title", help="tray name in the inspection report")
    fit.add_argument("--quality", choices=("quick", "standard", "fine"), default="standard",
                     help="report resolution only, default standard")
    rebuild.add_argument("--placements", type=Path, required=True, help="original placements.json")
    return parser


def main(argv=None):
    parser = arguments()
    args = vars(parser.parse_args(argv))
    command = args.pop("command")
    if args["workers"] < 1:
        parser.error("use at least one worker")
    for name in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS",
                 "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[name] = "1"
    from .workbench import assemble, rebuild
    try:
        action = assemble if command == "assemble" else rebuild
        action(**args, progress=lambda msg: print(msg, flush=True))
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"sherd-fit: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. No input was changed.", file=sys.stderr)
        return 130
    return 0
