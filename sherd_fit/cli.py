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
    mapping = modes.add_parser("map", help="place existing sections and loose sherds on a vessel hypothesis")
    export = modes.add_parser("export", help="export one saved 3D layout without fitting again")
    for sub in (fit, rebuild, mapping, export):
        sub.add_argument("source", type=Path, help="folder of scans, one OBJ, PLY or STL per sherd")
        sub.add_argument("--out", type=Path, required=True, help="new result directory")
        sub.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1),
                         help="parallel workers (default up to 4)")
    for sub in (fit, rebuild, mapping):
        sub.add_argument("--no-glb", dest="glb", action="store_false", help="write OBJ and MTL only")
    fit.add_argument("--units", choices=("mm", "cm", "m", "in"), required=True,
                     help="length unit shared by every input mesh")
    fit.add_argument("--review", type=Path, help="apply a review JSON saved for the same tray")
    fit.add_argument("--title", help="tray name in the inspection report")
    for sub in (fit, mapping):
        sub.add_argument("--quality", choices=("quick", "standard", "fine"), default="standard",
                         help="report resolution only, default standard")
    for sub in (rebuild, mapping, export):
        sub.add_argument("--placements", type=Path, required=True, help="original placements.json")
    mapping.add_argument("--reference", type=Path, required=True, help="vessel mesh outside the scan folder")
    mapping.add_argument("--reference-units", choices=("mm", "cm", "m", "in"), required=True,
                         help="length unit of the reference mesh")
    mapping.add_argument("--sizes", default="80,90,100,110,120",
                         help="comma-separated model sizes in percent, always including the original size")
    mapping.add_argument("--tolerance-mm", type=float, dest="tolerance", default=4.,
                         help="measured wall distance for comparison in mm (default 4)")
    mapping.add_argument("--regions", type=Path, help="regions JSON saved with Edit guide areas")
    mapping.add_argument("--ignore-marked", action="store_true",
                         help="search only unmarked triangles of a PLY with a guessed vertex field")
    export.add_argument("--vessel", type=Path, help="saved vessel.json for a guide layout")
    export.add_argument("--layout", help="sections, separate-gap, separate-flags, A01, map, turns, size-N or repeat-N-M (one-based)")
    export.add_argument("--reference", type=Path, help="also include the unchanged guide as a separate object")
    export.add_argument("--full-only", dest="portable", action="store_false",
                        help="write full GLB and OBJ only, without the portable inspection copy")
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
        if command == "export":
            from .export3d import export_model as action
        elif command == "map":
            from .mapping import map_vessel as action
        else:
            action = assemble if command == "assemble" else rebuild
        action(**args, progress=lambda msg: print(msg, flush=True))
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"sherd-fit: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. No input was changed.", file=sys.stderr)
        return 130
    return 0
