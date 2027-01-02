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
    predict = modes.add_parser("predict", help="suggest rigid poses with an optional local flow model")
    for sub in (fit, rebuild, mapping, export, predict):
        sub.add_argument("source", type=Path, help="folder of scans, one OBJ, PLY or STL per sherd")
        sub.add_argument("--out", type=Path, required=True, help="new result directory")
        sub.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1),
                         help="parallel workers (default up to 4)")
    for sub in (fit, rebuild, mapping):
        sub.add_argument("--no-glb", dest="glb", action="store_false", help="write OBJ and MTL only")
    for sub in (fit, predict):
        sub.add_argument("--units", choices=("mm", "cm", "m", "in"), required=True,
                         help="length unit shared by every input mesh")
        sub.add_argument("--review", type=Path, help="apply a review JSON saved for the same tray")
    predict.add_argument("--method", choices=("garf", "tora", "moca"), required=True)
    predict.add_argument("--python", type=Path, required=True, help="model environment Python")
    predict.add_argument("--repo", type=Path, required=True, help="trusted local model checkout")
    predict.add_argument("--checkpoint", type=Path, required=True, help="trusted local model weights")
    predict.add_argument("--adapter", type=Path, help="trusted LoRA checkpoint for GARF or TORA")
    predict.add_argument("--device", choices=("cuda", "cpu"), default="cuda",
                         help="model execution device (default cuda)")
    predict.add_argument("--seed", type=int, default=17, help="first draw seed (default 17)")
    predict.add_argument("--draws", type=int, default=3, help="draws per tray (default 3)")
    predict.add_argument("--window", type=int, default=16, help="GARF/TORA context size, 2–100")
    predict.add_argument("--span-mm", type=float, help="optional GARF/TORA normalization span in mm")
    predict.add_argument("--free-anchor", action="store_true",
                         help="let TORA move every piece, including the largest")
    predict.add_argument("--explore", action="store_true",
                         help="search standard, local and fitted-section windows with one GARF or TORA run")
    predict.add_argument("--sections", action="store_true",
                         help="fit geometry first and move whole sections with GARF or TORA")
    predict.add_argument("--neighbours", action="store_true",
                         help="choose local GARF/TORA windows by break profile (try --window 5)")
    predict.add_argument("--anchor-from", type=Path,
                         help="estimate TORA reference offsets from corresponding GARF flow.json windows")
    predict.add_argument("--sort-with", type=Path, help="MOCA flow.json for GARF/TORA context selection")
    fit.add_argument("--flow", type=Path, action="append", default=[],
                     help="optional flow.json from predict, repeat to compare models")
    fit.add_argument("--audit-only", action="store_true",
                     help="measure flow suggestions without extending any section")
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
    export.add_argument("--layout", help="sections, separate-gap, separate-flags, A01, map, turns, size-N, repeat-N-M, flow-seat-N, flow-group-N, flow-pair-N, flow-context-N or flow-draw-N (one-based)")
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
        if command == "predict":
            from .predict import predict as action
        elif command == "export":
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
