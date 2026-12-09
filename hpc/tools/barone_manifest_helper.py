#!/usr/bin/env python3
"""Manifest writer, Pot A builder and run-output validator for the SfS++ batch shim.

The manifest is the runtime input format understood by hpc/tools/main_pristine_batch.cpp
when SFS_MANIFEST points at it: a small tab-separated header plus one SHARD row per
slot.  This helper is stdlib-only so it runs under the TORA python on Spartan and on
the laptop alike.

CLI:
    barone_manifest_helper.py make-pota --dataset-root /Dataset/SfS_pp \
        --output-dir /run/out --out-manifest /run/pot_a.manifest
    barone_manifest_helper.py validate-output --dir /run/out
"""

import argparse
import json
import math
import os
import re
import sys

NONE = "NONE"
STATUS_KEYS = ("state", "n_shards", "n_admitted", "n_clusters", "state_score", "elapsed_s")
CLUSTER_COLUMNS = ("cluster_id", "root_slot", "graph_score", "slot", "uuid",
                   "admitted", "drop_reason", "transform_file")
T_FILE_RE = re.compile(r"^T_(\d+)to_(\d+)\.txt$")


def _field(row, name, required=True):
    """Return one shard field as a clean string."""
    if name in row and row[name] is not None:
        value = str(row[name])
    elif required:
        raise ValueError("shard row is missing field %r" % (name,))
    else:
        value = NONE
    if "\t" in value or "\n" in value or "\r" in value:
        raise ValueError("field %r contains a tab or newline: %r" % (name, value))
    return value


def _validate_shards(shards):
    """Check the slot/UUID rules the C++ loader also enforces. Raises ValueError."""
    if not isinstance(shards, (list, tuple)):
        raise ValueError("shards must be a list, got %r" % (type(shards).__name__,))
    if len(shards) < 2:
        raise ValueError("at least 2 shard rows are required")
    slots = []
    uuids = []
    for row in shards:
        if not isinstance(row, dict):
            raise ValueError("each shard row must be a dict, got %r" % (type(row).__name__,))
        try:
            slot = int(row["slot"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("shard row has no integer 'slot': %r" % (row,))
        uuid = _field(row, "uuid")
        if not uuid:
            raise ValueError("shard slot %d has an empty uuid" % (slot,))
        if slot in slots:
            raise ValueError("duplicate slot %d" % (slot,))
        if uuid in uuids:
            raise ValueError("duplicate uuid %r" % (uuid,))
        slots.append(slot)
        uuids.append(uuid)
    expected = list(range(len(shards)))
    if sorted(slots) != expected:
        raise ValueError("slots must be contiguous 0..N-1; got %r" % (sorted(slots),))


def _validate_floor(floor):
    if isinstance(floor, bool) or not isinstance(floor, int):
        try:
            floor = int(floor)
        except (TypeError, ValueError):
            raise ValueError("floor must be an integer, got %r" % (floor,))
    if floor < 1 or floor > 10000:
        raise ValueError("floor must be in [1, 10000], got %d" % (floor,))
    return floor


def write_manifest(path, output_dir, shards, gt_graph=None, floor=50):
    """Write one SFS_MANIFEST file and return its path.

    Validates contiguous unique slots and unique UUIDs (ValueError otherwise).
    """
    _validate_shards(shards)
    floor = _validate_floor(floor)
    output_dir = str(output_dir)
    if not output_dir:
        raise ValueError("output_dir must be non-empty")
    gt_graph = NONE if gt_graph is None or str(gt_graph) == "" else str(gt_graph)

    lines = ["VERSION\t1", "OUTPUT_DIR\t" + output_dir, "GT_GRAPH\t" + gt_graph,
             "FLOOR\t" + str(floor)]
    for row in sorted(shards, key=lambda r: int(r["slot"])):
        eligible = row.get("eligible", True)
        if isinstance(eligible, str):
            eligible = eligible.strip().lower() not in ("0", "false", "no")
        else:
            eligible = bool(eligible)
        reason = _field(row, "reason", required=False)
        if reason == NONE:
            reason = "ok"
        fields = [
            "SHARD",
            str(int(row["slot"])),
            _field(row, "uuid"),
            "1" if eligible else "0",
            reason,
            _field(row, "breakline_pcd"),
            _field(row, "mesh_obj"),
            _field(row, "axis_xyz"),
            _field(row, "surface_in"),
            _field(row, "surface_out"),
            _field(row, "surface_fr", required=False),
            _field(row, "gt_t", required=False),
        ]
        lines.append("\t".join(fields))

    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    with open(path, "w", newline="\n", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return path


def build_pota_manifest(dataset_root="/Dataset/SfS_pp", output_dir=None,
                        out_manifest=None, floor=50):
    """Build the 8-sherd Pot A manifest mirroring class/data_path.h POT_A.

    Returns the manifest path when out_manifest is given, else the shard rows.
    """
    root = str(dataset_root).rstrip("/") + "/"
    if output_dir is None:
        raise ValueError("output_dir is required")
    shards = []
    for i in range(8):
        piece = i + 1
        shards.append({
            "slot": i,
            "uuid": "Pot_A_Piece_%02d" % piece,
            "eligible": True,
            "reason": "ok",
            "breakline_pcd": root + "Breaklines/Pot_A_Piece_%02d_Breakline_0.pcd" % piece,
            "mesh_obj": root + "Mesh/Pot_A_Piece_%02d_Mesh.obj" % piece,
            "axis_xyz": root + "Axes/Pot_A_Piece_%02d_Axis.xyz" % piece,
            "surface_in": root + "Surfaces/Pot_A_Piece_%02d_Surface_0.xyz" % piece,
            "surface_out": root + "Surfaces/Pot_A_Piece_%02d_Surface_1.xyz" % piece,
            "surface_fr": NONE,
            "gt_t": root + "Ground Truth/Pot_A_Piece_%d_T.txt" % piece,
        })
    gt_graph = root + "Ground Truth/Pot_A_simple_graph.txt"
    if out_manifest is None:
        return shards
    write_manifest(out_manifest, output_dir, shards, gt_graph=gt_graph, floor=floor)
    return out_manifest


def _read_status(output_dir):
    path = os.path.join(output_dir, "status.txt")
    if not os.path.isfile(path):
        raise ValueError("missing status.txt in %r" % (output_dir,))
    status = {}
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise ValueError("corrupt status.txt line (no '='): %r" % (line,))
            key, value = line.split("=", 1)
            status[key.strip()] = value.strip()
    state = status.get("state")
    if state not in ("ok", "no_state"):
        raise ValueError("status.txt state must be 'ok' or 'no_state', got %r" % (state,))
    return status


def _parse_int(text, what):
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise ValueError("%s is not an integer: %r" % (what, text))
    return value


def _parse_float(text, what):
    try:
        value = float(text)
    except (TypeError, ValueError):
        raise ValueError("%s is not a number: %r" % (what, text))
    if not math.isfinite(value):
        raise ValueError("%s is not finite: %r" % (what, text))
    return value


def _read_transform(path, slot):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        lines = [ln for ln in handle.read().splitlines()]
    if len(lines) != 4:
        raise ValueError("transform %r has %d lines, expected 4" % (path, len(lines)))
    matrix = []
    for r, line in enumerate(lines):
        parts = line.split()
        if len(parts) != 4:
            raise ValueError("transform %r row %d has %d values, expected 4"
                             % (path, r, len(parts)))
        matrix.append([_parse_float(p, "transform %r[%d][%d]" % (path, r, c))
                       for c, p in enumerate(parts)])
    return matrix


def _read_clusters(output_dir, n_shards):
    path = os.path.join(output_dir, "clusters.tsv")
    if not os.path.isfile(path):
        raise ValueError("missing clusters.tsv in %r" % (output_dir,))
    rows = []
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        lines = [ln.rstrip("\r\n") for ln in handle if ln.strip()]
    if not lines:
        raise ValueError("clusters.tsv is empty")
    header = lines[0].split("\t")
    if tuple(header) != CLUSTER_COLUMNS:
        raise ValueError("clusters.tsv header is %r, expected %r"
                         % (header, list(CLUSTER_COLUMNS)))
    data = lines[1:]
    if len(data) != n_shards:
        raise ValueError("clusters.tsv has %d data rows, expected N=%d"
                         % (len(data), n_shards))
    for expected_slot, line in enumerate(data):
        parts = line.split("\t")
        if len(parts) != len(CLUSTER_COLUMNS):
            raise ValueError("clusters.tsv row %d has %d columns, expected %d"
                             % (expected_slot, len(parts), len(CLUSTER_COLUMNS)))
        row = dict(zip(CLUSTER_COLUMNS, parts))
        row["cluster_id"] = _parse_int(row["cluster_id"], "cluster_id")
        row["root_slot"] = _parse_int(row["root_slot"], "root_slot")
        row["graph_score"] = _parse_float(row["graph_score"], "graph_score")
        row["slot"] = _parse_int(row["slot"], "slot")
        if row["slot"] != expected_slot:
            raise ValueError("clusters.tsv row %d has slot %d (rows must be slots 0..N-1)"
                             % (expected_slot, row["slot"]))
        admitted = str(row["admitted"]).strip().lower()
        if admitted in ("1", "true"):
            row["admitted"] = 1
        elif admitted in ("0", "false"):
            row["admitted"] = 0
        else:
            raise ValueError("admitted must be 0/1, got %r" % (row["admitted"],))
        tf = row["transform_file"].strip()
        row["transform_file"] = tf
        if tf != NONE:
            if os.path.basename(tf) != tf or "/" in tf or "\\" in tf:
                raise ValueError("transform_file must be a bare filename, got %r" % (tf,))
            match = T_FILE_RE.match(tf)
            if not match:
                raise ValueError("transform_file %r is not T_<i>to_<i>.txt" % (tf,))
            if int(match.group(1)) != row["slot"] or int(match.group(2)) != row["slot"]:
                raise ValueError("transform_file %r does not belong to slot %d"
                                 % (tf, row["slot"]))
        if row["cluster_id"] >= 0:
            if row["root_slot"] < 0:
                raise ValueError("clustered slot %d has root_slot %d"
                                 % (row["slot"], row["root_slot"]))
            if tf == NONE:
                raise ValueError("clustered slot %d claims no transform file" % (row["slot"],))
        else:
            if row["root_slot"] != -1:
                raise ValueError("unclustered slot %d has root_slot %d"
                                 % (row["slot"], row["root_slot"]))
            if tf != NONE:
                raise ValueError("unclustered slot %d claims transform %r"
                                 % (row["slot"], tf))
            if row["graph_score"] != 0.0:
                raise ValueError("unclustered slot %d has graph_score %r"
                                 % (row["slot"], row["graph_score"]))
        rows.append(row)
    return rows


def parse_run_outputs(output_dir):
    """Read status.txt, clusters.tsv and every claimed T file. Raises ValueError."""
    output_dir = str(output_dir)
    if not os.path.isdir(output_dir):
        raise ValueError("output directory does not exist: %r" % (output_dir,))
    status = _read_status(output_dir)
    if "n_shards" not in status:
        raise ValueError("status.txt has no n_shards line")
    n_shards = _parse_int(status["n_shards"], "status n_shards")
    if n_shards < 0:
        raise ValueError("status n_shards must be >= 0")
    rows = _read_clusters(output_dir, n_shards)

    transforms = {}
    for row in rows:
        tf = row["transform_file"]
        if tf == NONE:
            continue
        path = os.path.join(output_dir, tf)
        if not os.path.isfile(path):
            raise ValueError("clusters.tsv claims %r but it is missing" % (tf,))
        transforms[row["slot"]] = _read_transform(path, row["slot"])

    if status["state"] == "no_state":
        if transforms:
            raise ValueError("no_state output claims transform files: %r"
                             % (sorted(transforms),))
        if "n_clusters" in status and _parse_int(status["n_clusters"], "n_clusters") != 0:
            raise ValueError("no_state output has n_clusters != 0")
    return {
        "state": status["state"],
        "n_shards": n_shards,
        "clusters": rows,
        "transforms": transforms,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    make = sub.add_parser("make-pota", help="write the 8-sherd Pot A manifest")
    make.add_argument("--dataset-root", default="/Dataset/SfS_pp")
    make.add_argument("--output-dir", required=True)
    make.add_argument("--out-manifest", required=True)
    make.add_argument("--floor", type=int, default=50)
    validate = sub.add_parser("validate-output", help="validate one manifest run output dir")
    validate.add_argument("--dir", required=True)
    args = parser.parse_args(argv)
    if args.command == "make-pota":
        path = build_pota_manifest(args.dataset_root, args.output_dir,
                                   args.out_manifest, floor=args.floor)
        print(path)
        return 0
    if args.command == "validate-output":
        try:
            parsed = parse_run_outputs(args.dir)
        except (ValueError, OSError) as exc:
            print("validate-output: FAIL: %s" % (exc,), file=sys.stderr)
            return 2
        clusters = {row["cluster_id"] for row in parsed["clusters"] if row["cluster_id"] >= 0}
        print(json.dumps({
            "state": parsed["state"],
            "n_shards": parsed["n_shards"],
            "n_clusters": len(clusters),
            "n_transforms": len(parsed["transforms"]),
        }, sort_keys=True))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
