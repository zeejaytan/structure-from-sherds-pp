#!/usr/bin/env python3
"""Stage 1 pilot reporter for Barone S4 (Ticket 04).

Reads one Stage 1 run root (Pot A positive control + 5 breakages x 2 repeats,
each repeat already preprocessed / assembled / scored / rendered by the
Ticket 03 pipeline), evaluates the Pot A control gate, selects the best
repeat per breakage (never the median), and writes stage1_funnel.tsv,
stage1_scores.tsv and stage1_summary.json under the output directory --
unconditionally, even when the batch is void, so a void batch still leaves
the per-stage evidence on disk.

Environment: Spartan's TORA python has NO rtree / embree / torch /
pytorch3d.  This module therefore sets sys.modules["rtree"] = None before
any barone_s4_pipeline / trimesh import (barone_s4_pipeline does the same
before its own defensive trimesh import) and otherwise uses only the
Python standard library plus the sibling barone_s4_pipeline.py.

CLI:
    barone_s4_stage1_report.py --run-root DIR --draw-json FILE \
        --forms-symmetry FILE --out-dir DIR [--floor 50] [--nominal-l 250.0]
Prints the summary JSON to stdout; exits 0 iff the Pot A control is valid,
else 1.
"""

import sys

# Block the optional spatial-index backend before any trimesh import
# (directly or via barone_s4_pipeline).  Absent on Spartan; nothing here
# needs it.  Must stay ahead of the pipeline import below.
sys.modules["rtree"] = None

import argparse
import csv
import json
import math
import os
import re
import shutil
from pathlib import Path

try:
    _HERE = os.path.dirname(os.path.abspath(__file__))
except NameError:  # pragma: no cover - __file__ always set for a real module
    _HERE = os.getcwd()
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import barone_s4_pipeline as _pipeline
except Exception:  # pragma: no cover - sibling always present in the repo
    _pipeline = None

__all__ = [
    "parse_assembly_log",
    "parse_prep_summary",
    "evaluate_pota_control",
    "build_stage1_report",
    "main",
]

# Settled Ticket 01 whole-form visual classification.  forms_symmetry.tsv
# ships a heuristic suggested_scope that would reclassify class_1/3/4 as
# non-axial; the visual classification wins for every known form and
# suggested_scope is consulted only for unfamiliar form names.
_SETTLED_SYMMETRY = {
    "class_1": "axial+appendage",
    "class_2": "axial+appendage",
    "class_3": "axial+appendage",
    "class_4": "axial+appendage",
    "class_5": "non-axial",
}
_EXPLICIT_SYMMETRY_COLUMNS = ("symmetry_class", "classification", "visual_class")

_TAG_TO_KEY = {
    "AXIS": "axis_count",
    "CAND": "cand_generated",
    "DROP": "cand_dropped",
    "SURV": "cand_after_prune",
    "OUTSTATE": "outstate_count",
    "CLUSTER": "cluster_count",
    "FINAL": "final_count",
}

_SHERD_RE = re.compile(r"Sherd accuracy\s*:\s*(\d+)\s*/\s*(\d+)")
_EDGE_RE = re.compile(r"Edge accuracy\s*:\s*(\d+)\s*/\s*(\d+)")

FUNNEL_COLUMNS = [
    "breakage_id", "form", "symmetry_class", "repeat",
    "n_sherds", "n_cloud_ok", "n_start_axis_ok", "n_surfaces_ok",
    "n_bl0_extracted", "n_final_axis_ok", "n_admitted_50",
    "probe_pairs_tested", "probe_seam_2mm_rate", "probe_normal_agree_rate",
    "probe_same_face_rate", "n_appendage_flagged",
    "asm_rc", "asm_state", "cand_generated", "cand_after_prune",
    "n_clusters", "largest_cluster_size",
    "own_place", "oriented_90", "oriented_30", "paper_edges",
    "strict_edges", "total_ref_edges", "prep_sec", "asm_sec",
]

SCORES_COLUMNS = [
    "breakage_id", "form", "symmetry_class", "band",
    "n_sherds", "total_ref_edges", "best_repeat",
    "n_reaching_best_oriented_90", "n_reaching_best_own",
    "own_place", "oriented_90", "oriented_30", "swap_allowed",
    "paper_sherds", "paper_edges", "strict_edges",
    "seat_bar_pct", "seat_bar_mm", "nominal_L_mm",
    "largest_cluster_size", "n_clusters", "anchor_slot",
    "rep1_oriented_90", "rep2_oriented_90",
    "rep1_paper_edges", "rep2_paper_edges", "best_render_png",
]


def _safe_int(value, default=0):
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_float(value, default=0.0):
    try:
        out = float(str(value).strip())
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _int_or_none(value):
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _truthy(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in ("1", "true", "yes", "y", "t")


def _seat_pct():
    if _pipeline is not None and hasattr(_pipeline, "SEAT_PCT"):
        return float(_pipeline.SEAT_PCT)
    return 100.0 * math.sqrt(0.01 / 2.0)


def _select_best_repeat(rep_scores):
    if _pipeline is not None and hasattr(_pipeline, "select_best_repeat"):
        return _pipeline.select_best_repeat(rep_scores)
    # Fallback replica of barone_s4_pipeline.select_best_repeat,
    # used only if the sibling cannot be imported at all.
    lst = list(rep_scores) if rep_scores is not None else []
    if not lst:
        return {"best_index": -1, "best_score": {}, "n_repeats": 0,
                "n_reaching_best_oriented_90": 0, "n_reaching_best_own": 0}

    def key_of(item):
        return (int(item.get("oriented_90", 0) or 0),
                int(item.get("oriented_30", 0) or 0),
                int(item.get("own_place", 0) or 0),
                int(item.get("paper_edges", 0) or 0))

    best_index = 0
    best_key = key_of(lst[0])
    for idx in range(1, len(lst)):
        k = key_of(lst[idx])
        if k > best_key:
            best_key = k
            best_index = idx
    return {"best_index": int(best_index), "best_score": lst[best_index],
            "n_repeats": int(len(lst)),
            "n_reaching_best_oriented_90": int(
                sum(1 for s in lst
                    if int(s.get("oriented_90", 0) or 0) == best_key[0])),
            "n_reaching_best_own": int(
                sum(1 for s in lst
                    if int(s.get("own_place", 0) or 0) == best_key[2]))}


def parse_assembly_log(log_path) -> dict:
    """Count [SFS-336] stage tags and accuracies in one assembler log.

    Missing/unreadable log returns all-zero counts, sherd_acc=None,
    edge_acc=None, dropped_count=0.
    """
    result = {
        "axis_count": 0,
        "cand_generated": 0,
        "cand_dropped": 0,
        "cand_after_prune": 0,
        "outstate_count": 0,
        "cluster_count": 0,
        "final_count": 0,
        "dropped_count": 0,
        "sherd_acc": None,
        "edge_acc": None,
    }
    try:
        handle = open(str(log_path), "r", encoding="utf-8", errors="replace")
    except OSError:
        return result
    with handle:
        for line in handle:
            if "[DROPPED]" in line:
                result["dropped_count"] += 1
            m = _SHERD_RE.search(line)
            if m:
                result["sherd_acc"] = [int(m.group(1)), int(m.group(2))]
            m = _EDGE_RE.search(line)
            if m:
                result["edge_acc"] = [int(m.group(1)), int(m.group(2))]
            if "[SFS-336]" not in line:
                continue
            toks = line.split()
            tag = None
            for idx, tok in enumerate(toks):
                if tok.startswith("[SFS-336]"):
                    rest = tok[len("[SFS-336]"):].strip("[]():,")
                    if rest:
                        tag = rest
                    elif idx + 1 < len(toks):
                        # Spec form: toks[0] is "[SFS-336]", tag is toks[1]
                        # (tab/whitespace separated).  The loop also covers
                        # a leading timestamp token before "[SFS-336]".
                        tag = toks[idx + 1]
                    break
                if "[SFS-336]" in tok:
                    rest = tok.split("[SFS-336]", 1)[1].strip("[]():,")
                    if rest:
                        tag = rest
                    elif idx + 1 < len(toks):
                        tag = toks[idx + 1]
                    break
            if tag is None:
                continue
            key = _TAG_TO_KEY.get(tag.strip("[]():,").upper())
            if key is not None:
                result[key] += 1
    return result


def _prep_zero_counts():
    return {
        "n_sherds": 0,
        "n_cloud_ok": 0,
        "n_start_axis_ok": 0,
        "n_surfaces_ok": 0,
        "n_bl0_extracted": 0,
        "n_final_axis_ok": 0,
        "n_admitted_50": 0,
        "dropped_by_stage": {},
    }


def parse_prep_summary(tsv_path, floor=50) -> dict:
    """Per-stage attrition counts from one prep_summary.tsv.

    Missing/empty file returns zero counts cleanly (dropped_by_stage={}).
    """
    out = _prep_zero_counts()
    try:
        floor_i = int(floor)
    except (TypeError, ValueError):
        floor_i = 50
    try:
        handle = open(str(tsv_path), "r", encoding="utf-8",
                      errors="replace", newline="")
    except OSError:
        return out
    with handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if reader.fieldnames is None:
            return out
        for raw in reader:
            if raw is None:
                continue
            row = {}
            for k, v in raw.items():
                if k is not None:
                    row[str(k).strip()] = v
            if not any(v is not None and str(v).strip() != ""
                       for v in row.values()):
                continue
            status = str(row.get("status") or "").strip()
            stage = str(row.get("stage") or "").strip()
            bl0 = _safe_int(row.get("bl0_points"))
            out["n_sherds"] += 1
            if status == "ok" or stage not in (
                    "init", "alias", "stage_mesh", "cc_pcd", "check_pcd"):
                out["n_cloud_ok"] += 1
            if status == "ok" or stage not in (
                    "init", "alias", "stage_mesh", "cc_pcd", "check_pcd",
                    "blind_axis"):
                out["n_start_axis_ok"] += 1
            if (_safe_int(row.get("surf0")) > 0
                    and _safe_int(row.get("surf1")) > 0
                    and _safe_int(row.get("mesh_marker")) == 1
                    and _safe_int(row.get("wallpair_marker")) == 1):
                out["n_surfaces_ok"] += 1
            if bl0 > 0:
                out["n_bl0_extracted"] += 1
            if status == "ok":
                out["n_final_axis_ok"] += 1
                if bl0 >= floor_i:
                    out["n_admitted_50"] += 1
            else:
                key = stage if stage else "unknown"
                dropped = out["dropped_by_stage"]
                dropped[key] = int(dropped.get(key, 0)) + 1
    return out


def _read_rc(rc_path):
    try:
        with open(str(rc_path), "r", encoding="utf-8",
                  errors="replace") as handle:
            toks = handle.read().strip().split()
    except OSError:
        return None
    if not toks:
        return None
    try:
        return int(float(toks[0]))
    except ValueError:
        return None


def _read_json_dict(json_path):
    try:
        with open(str(json_path), "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def evaluate_pota_control(pota_dir) -> dict:
    """Pot A positive-control gate: valid iff all five checks hold."""
    base = Path(str(pota_dir))
    parsed = parse_assembly_log(base / "assembly.log")
    asm_rc = _read_rc(base / "assembly.rc")
    score = _read_json_dict(base / "score.json")
    png_path = None
    for name in ("pot_a_control.png", "pota_blind_assembly.png"):
        cand = base / name
        if cand.is_file():
            png_path = str(cand)
            break
    sherd_acc = parsed.get("sherd_acc")
    edge_acc = parsed.get("edge_acc")
    oriented_90 = _int_or_none(score.get("oriented_90"))
    oriented_30 = _int_or_none(score.get("oriented_30"))
    paper_edges = _int_or_none(score.get("paper_edges"))
    own_place = _int_or_none(score.get("own_place"))
    reasons = []
    if asm_rc != 0:
        reasons.append("assembly.rc is %r, expected 0" % (asm_rc,))
    if sherd_acc != [8, 8]:
        reasons.append("sherd accuracy is %r, expected [8, 8]" % (sherd_acc,))
    if edge_acc != [15, 15]:
        reasons.append("edge accuracy is %r, expected [15, 15]" % (edge_acc,))
    if oriented_90 != 8:
        reasons.append("oriented_90 is %r, expected 8" % (oriented_90,))
    if paper_edges != 15:
        reasons.append("paper_edges is %r, expected 15" % (paper_edges,))
    return {
        "valid": len(reasons) == 0,
        "asm_rc": asm_rc,
        "sherd_acc": sherd_acc,
        "edge_acc": edge_acc,
        "oriented_90": oriented_90,
        "oriented_30": oriented_30,
        "paper_edges": paper_edges,
        "own_place": own_place,
        "png_path": png_path,
        "reasons": reasons,
    }


def _load_forms_rows(forms_symmetry_tsv):
    rows = {}
    try:
        handle = open(str(forms_symmetry_tsv), "r", encoding="utf-8",
                      errors="replace", newline="")
    except OSError:
        return rows
    with handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if reader.fieldnames is None:
            return rows
        for raw in reader:
            if raw is None:
                continue
            row = {}
            for k, v in raw.items():
                if k is not None:
                    row[str(k).strip()] = v
            form = None
            for key in ("form", "class"):
                v = row.get(key)
                if v is not None and str(v).strip() != "":
                    form = str(v).strip()
                    break
            if form is not None:
                rows[form] = row
    return rows


def _resolve_symmetry(form, forms_rows):
    row = forms_rows.get(form)
    if row is not None:
        for col in _EXPLICIT_SYMMETRY_COLUMNS:
            v = row.get(col)
            if v is not None and str(v).strip() != "":
                return str(v).strip()
        if form in _SETTLED_SYMMETRY:
            return _SETTLED_SYMMETRY[form]
        v = row.get("suggested_scope")
        if v is not None and str(v).strip() != "":
            return str(v).strip()
        return "non-axial"
    return _SETTLED_SYMMETRY.get(form, "non-axial")


def _count_appendage_flagged(tsv_path):
    try:
        handle = open(str(tsv_path), "r", encoding="utf-8",
                      errors="replace", newline="")
    except OSError:
        return 0
    count = 0
    with handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if reader.fieldnames is None:
            return 0
        for raw in reader:
            if raw is None:
                continue
            row = {(str(k).strip() if k is not None else k): v
                   for k, v in raw.items()}
            if _truthy(row.get("flagged")):
                count += 1
    return count


def _read_asm_state(status_path):
    try:
        with open(str(status_path), "r", encoding="utf-8",
                  errors="replace") as handle:
            text = handle.read()
    except OSError:
        return "no_state"
    # Real Hierarchy-Batch output is key=value lines (state=ok ...),
    # while a skipped task may carry the bare form "no_state 0 0 ...".
    m = re.search(r"(?m)^\s*state\s*=\s*(\S+)", text)
    if m:
        return m.group(1).strip()
    toks = text.strip().split()
    if not toks:
        return "no_state"
    first = toks[0]
    if "=" in first:
        key, _, value = first.partition("=")
        if key.strip().lower() == "state" and value.strip():
            return value.strip()
    return first


def _read_timing(task_dir):
    prep_sec = 0.0
    asm_sec = 0.0
    found = False
    for name in ("timing.json",):
        cand = task_dir / name
        if cand.is_file():
            data = _read_json_dict(cand)
            if data:
                prep_sec = _safe_float(
                    data.get("prep_sec", data.get("preprocess_sec", 0.0)))
                asm_sec = _safe_float(
                    data.get("asm_sec", data.get("assembly_sec", 0.0)))
                found = True
            break
    if not found:
        cand = task_dir / "timing.tsv"
        if cand.is_file():
            try:
                with open(str(cand), "r", encoding="utf-8",
                          errors="replace", newline="") as handle:
                    reader = csv.DictReader(handle, delimiter="\t")
                    for raw in reader:
                        if raw is None:
                            continue
                        row = {(str(k).strip() if k is not None else k): v
                               for k, v in raw.items() if k is not None}
                        if "prep_sec" in row or "asm_sec" in row:
                            prep_sec = _safe_float(row.get("prep_sec"))
                            asm_sec = _safe_float(row.get("asm_sec"))
                            break
                        key = str(row.get("key") or row.get("name") or "").strip()
                        if key == "prep_sec":
                            prep_sec = _safe_float(
                                row.get("value", row.get("seconds")))
                        elif key == "asm_sec":
                            asm_sec = _safe_float(
                                row.get("value", row.get("seconds")))
            except OSError:
                pass
    return float(prep_sec), float(asm_sec)


def _clusters_from_tsv(clusters_path):
    n_clusters = 0
    largest = 0
    try:
        handle = open(str(clusters_path), "r", encoding="utf-8",
                      errors="replace", newline="")
    except OSError:
        return 0, 0
    with handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if reader.fieldnames is None:
            return 0, 0
        sizes = {}
        for raw in reader:
            if raw is None:
                continue
            row = {(str(k).strip() if k is not None else k): v
                   for k, v in raw.items() if k is not None}
            cid = _safe_int(row.get("cluster_id", row.get("cid")), -1)
            if cid >= 0:
                sizes[cid] = int(sizes.get(cid, 0)) + 1
    if sizes:
        n_clusters = len(sizes)
        largest = max(sizes.values())
    return int(n_clusters), int(largest)


def _empty_group():
    return {
        "n_breakages": 0,
        "n_sherds": 0,
        "total_ref_edges": 0,
        "sum_own_place": 0,
        "sum_oriented_90": 0,
        "sum_oriented_30": 0,
        "sum_paper_edges": 0,
        "sum_strict_edges": 0,
    }


def build_stage1_report(run_root, draw_json, forms_symmetry_tsv, out_dir,
                        floor=50, nominal_L=250.0,
                        repeats=("rep_01", "rep_02")) -> dict:
    """Build stage1_funnel.tsv / stage1_scores.tsv / stage1_summary.json.

    All three files are written under out_dir unconditionally, even when
    the Pot A control fails (status BATCH_VOID).  Returns the summary dict.
    """
    run_root_p = Path(str(run_root))
    out_p = Path(str(out_dir))
    out_p.mkdir(parents=True, exist_ok=True)
    renders_p = out_p / "renders"
    renders_p.mkdir(parents=True, exist_ok=True)
    try:
        floor_i = int(floor)
    except (TypeError, ValueError):
        floor_i = 50
    nominal_l = float(nominal_L)
    repeats = tuple(repeats) if repeats else ("rep_01", "rep_02")

    draw_data = _read_json_dict(draw_json)
    breakages_draw = draw_data.get("breakages")
    if not isinstance(breakages_draw, list):
        breakages_draw = []
    forms_rows = _load_forms_rows(forms_symmetry_tsv)

    pot_a = evaluate_pota_control(run_root_p / "pot_a_control")
    batch_valid = bool(pot_a.get("valid"))
    status = "VALID" if batch_valid else "BATCH_VOID"
    if pot_a.get("png_path"):
        try:
            shutil.copyfile(str(pot_a["png_path"]),
                            str(renders_p / "pot_a_control.png"))
        except OSError:
            pass

    funnel_rows = []
    score_rows = []
    groups = {"axial+appendage": _empty_group(), "non-axial": _empty_group()}
    total_prep_sec = 0.0
    total_asm_sec = 0.0

    for entry in breakages_draw:
        if not isinstance(entry, dict):
            continue
        form = str(entry.get("form", "")).strip()
        breakage_id = "%s_%s" % (form, str(entry.get("breakage", "")).strip())
        band = str(entry.get("band", "") or "")
        symmetry_class = _resolve_symmetry(form, forms_rows)
        draw_n_sherds = _int_or_none(entry.get("sherds"))

        rep_scores = []
        rep_infos = []
        for rep in repeats:
            task_dir = run_root_p / "breakages" / breakage_id / str(rep)
            prep = parse_prep_summary(task_dir / "prep" / "prep_summary.tsv",
                                      floor=floor_i)
            n_appendage = _count_appendage_flagged(
                task_dir / "prep" / "appendage_flags.tsv")
            probe = _read_json_dict(task_dir / "gt_probe" / "probe.json")
            probe_pairs = _safe_int(probe.get(
                "contact_pairs_tested",
                probe.get("probe_pairs_tested", probe.get("pairs_tested", 0))))
            probe_seam = _safe_float(probe.get(
                "seam_2mm_pass_rate", probe.get("probe_seam_2mm_rate", 0.0)))
            probe_normal = _safe_float(probe.get(
                "normal_agree_rate", probe.get("probe_normal_agree_rate", 0.0)))
            probe_same = _safe_float(probe.get(
                "same_face_agree_rate", probe.get("probe_same_face_rate", 0.0)))
            asm_log = parse_assembly_log(task_dir / "assembly.log")
            asm_rc = _read_rc(task_dir / "assembly.rc")
            asm_state = _read_asm_state(
                task_dir / "prep" / "assembly" / "status.txt")
            score = _read_json_dict(task_dir / "score.json")
            prep_sec, asm_sec = _read_timing(task_dir)
            total_prep_sec += prep_sec
            total_asm_sec += asm_sec

            if "n_clusters" in score or "largest_cluster_size" in score:
                n_clusters = _safe_int(score.get("n_clusters"))
                largest = _safe_int(score.get("largest_cluster_size"))
            else:
                n_clusters, largest = _clusters_from_tsv(
                    task_dir / "prep" / "assembly" / "clusters.tsv")

            info = {
                "repeat": str(rep),
                "task_dir": task_dir,
                "prep": prep,
                "n_appendage_flagged": int(n_appendage),
                "probe_pairs_tested": int(probe_pairs),
                "probe_seam_2mm_rate": float(probe_seam),
                "probe_normal_agree_rate": float(probe_normal),
                "probe_same_face_rate": float(probe_same),
                "asm_rc": asm_rc,
                "asm_state": asm_state,
                "cand_generated": int(asm_log.get("cand_generated", 0)),
                "cand_after_prune": int(asm_log.get("cand_after_prune", 0)),
                "n_clusters": int(n_clusters),
                "largest_cluster_size": int(largest),
                "score": score,
                "prep_sec": float(prep_sec),
                "asm_sec": float(asm_sec),
            }
            rep_infos.append(info)
            rep_scores.append(score if score else {})

            funnel_rows.append({
                "breakage_id": breakage_id,
                "form": form,
                "symmetry_class": symmetry_class,
                "repeat": str(rep),
                "n_sherds": int(prep.get("n_sherds", 0)),
                "n_cloud_ok": int(prep.get("n_cloud_ok", 0)),
                "n_start_axis_ok": int(prep.get("n_start_axis_ok", 0)),
                "n_surfaces_ok": int(prep.get("n_surfaces_ok", 0)),
                "n_bl0_extracted": int(prep.get("n_bl0_extracted", 0)),
                "n_final_axis_ok": int(prep.get("n_final_axis_ok", 0)),
                "n_admitted_50": int(prep.get("n_admitted_50", 0)),
                "probe_pairs_tested": int(probe_pairs),
                "probe_seam_2mm_rate": float(probe_seam),
                "probe_normal_agree_rate": float(probe_normal),
                "probe_same_face_rate": float(probe_same),
                "n_appendage_flagged": int(n_appendage),
                "asm_rc": asm_rc,
                "asm_state": asm_state,
                "cand_generated": int(asm_log.get("cand_generated", 0)),
                "cand_after_prune": int(asm_log.get("cand_after_prune", 0)),
                "n_clusters": int(n_clusters),
                "largest_cluster_size": int(largest),
                "own_place": _safe_int(score.get("own_place")),
                "oriented_90": _safe_int(score.get("oriented_90")),
                "oriented_30": _safe_int(score.get("oriented_30")),
                "paper_edges": _safe_int(score.get("paper_edges")),
                "strict_edges": _safe_int(score.get("strict_edges")),
                "total_ref_edges": _safe_int(score.get("total_ref_edges")),
                "prep_sec": float(prep_sec),
                "asm_sec": float(asm_sec),
            })

        # Best-of-repeats (never the median): the Ticket 03 selector ranks
        # by (oriented_90, oriented_30, own_place, paper_edges).
        selection = _select_best_repeat(rep_scores)
        best_index = int(selection.get("best_index", -1))
        best_score = selection.get("best_score") or {}
        if not isinstance(best_score, dict):
            best_score = {}
        if 0 <= best_index < len(rep_infos):
            best_info = rep_infos[best_index]
            best_repeat = str(best_info["repeat"])
        elif rep_infos:
            best_index = 0
            best_info = rep_infos[0]
            best_score = rep_scores[0] if rep_scores else {}
            best_repeat = str(best_info["repeat"])
        else:
            best_info = None
            best_repeat = ""

        if draw_n_sherds is not None:
            scores_n_sherds = int(draw_n_sherds)
        elif best_info is not None:
            scores_n_sherds = int(best_info["prep"].get("n_sherds", 0))
            if scores_n_sherds == 0:
                scores_n_sherds = _safe_int(best_score.get("n_sherds"))
        else:
            scores_n_sherds = _safe_int(best_score.get("n_sherds"))

        unit_mm = _safe_float(best_score.get("unit_mm"))
        seat_bar_mm_val = best_score.get("seat_bar_mm")
        if seat_bar_mm_val is not None and _safe_float(seat_bar_mm_val) > 0:
            seat_bar_mm = float(_safe_float(seat_bar_mm_val))
        else:
            seat_bar_mm = float(nominal_l * _seat_pct() / 100.0)
        if seat_bar_mm_val is not None and unit_mm > 0:
            seat_bar_pct = float(100.0 * seat_bar_mm / unit_mm)
        else:
            seat_bar_pct = float(_seat_pct())

        best_render_png = ""
        if best_info is not None:
            dest = renders_p / ("%s_best.png" % breakage_id)
            for cand_name in ("assembly_plate.png", "plate.png"):
                cand = best_info["task_dir"] / cand_name
                if cand.is_file():
                    try:
                        shutil.copyfile(str(cand), str(dest))
                        best_render_png = str(dest)
                    except OSError:
                        best_render_png = ""
                    break

        def rep_field(idx, key):
            if 0 <= idx < len(rep_scores):
                return _safe_int((rep_scores[idx] or {}).get(key))
            return 0

        score_row = {
            "breakage_id": breakage_id,
            "form": form,
            "symmetry_class": symmetry_class,
            "band": band,
            "n_sherds": int(scores_n_sherds),
            "total_ref_edges": _safe_int(best_score.get("total_ref_edges")),
            "best_repeat": best_repeat,
            "n_reaching_best_oriented_90": _safe_int(
                selection.get("n_reaching_best_oriented_90")),
            "n_reaching_best_own": _safe_int(
                selection.get("n_reaching_best_own")),
            "own_place": _safe_int(best_score.get("own_place")),
            "oriented_90": _safe_int(best_score.get("oriented_90")),
            "oriented_30": _safe_int(best_score.get("oriented_30")),
            "swap_allowed": _safe_int(best_score.get("swap_allowed")),
            "paper_sherds": _safe_int(best_score.get("paper_sherds")),
            "paper_edges": _safe_int(best_score.get("paper_edges")),
            "strict_edges": _safe_int(best_score.get("strict_edges")),
            "seat_bar_pct": float(seat_bar_pct),
            "seat_bar_mm": float(seat_bar_mm),
            "nominal_L_mm": float(nominal_l),
            "largest_cluster_size": (
                int(best_info["largest_cluster_size"])
                if best_info is not None
                else _safe_int(best_score.get("largest_cluster_size"))),
            "n_clusters": (
                int(best_info["n_clusters"]) if best_info is not None
                else _safe_int(best_score.get("n_clusters"))),
            "anchor_slot": _safe_int(best_score.get("anchor_slot")),
            "rep1_oriented_90": rep_field(0, "oriented_90"),
            "rep2_oriented_90": rep_field(1, "oriented_90"),
            "rep1_paper_edges": rep_field(0, "paper_edges"),
            "rep2_paper_edges": rep_field(1, "paper_edges"),
            "best_render_png": best_render_png,
        }
        score_rows.append(score_row)

        group = groups.get(symmetry_class)
        if group is None:
            group = _empty_group()
            groups[symmetry_class] = group
        group["n_breakages"] += 1
        group["n_sherds"] += int(score_row["n_sherds"])
        group["total_ref_edges"] += int(score_row["total_ref_edges"])
        group["sum_own_place"] += int(score_row["own_place"])
        group["sum_oriented_90"] += int(score_row["oriented_90"])
        group["sum_oriented_30"] += int(score_row["oriented_30"])
        group["sum_paper_edges"] += int(score_row["paper_edges"])
        group["sum_strict_edges"] += int(score_row["strict_edges"])

    with open(str(out_p / "stage1_funnel.tsv"), "w", encoding="utf-8",
              newline="\n") as handle:
        writer = csv.DictWriter(handle, fieldnames=FUNNEL_COLUMNS,
                                delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        for row in funnel_rows:
            writer.writerow(row)

    with open(str(out_p / "stage1_scores.tsv"), "w", encoding="utf-8",
              newline="\n") as handle:
        writer = csv.DictWriter(handle, fieldnames=SCORES_COLUMNS,
                                delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        for row in score_rows:
            writer.writerow(row)

    summary = {
        "batch_valid": bool(batch_valid),
        "status": status,
        "pot_a_control": pot_a,
        "nominal_L_mm": float(nominal_l),
        "floor": int(floor_i),
        "groups": groups,
        "timing": {
            "total_prep_sec": float(total_prep_sec),
            "total_asm_sec": float(total_asm_sec),
        },
        "breakages": score_rows,
    }
    with open(str(out_p / "stage1_summary.json"), "w", encoding="utf-8",
              newline="\n") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Barone S4 Stage 1 pilot reporter (Ticket 04).")
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--draw-json", required=True)
    parser.add_argument("--forms-symmetry", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--floor", type=int, default=50)
    parser.add_argument("--nominal-l", type=float, default=250.0)
    args = parser.parse_args(argv)
    summary = build_stage1_report(
        args.run_root, args.draw_json, args.forms_symmetry, args.out_dir,
        floor=args.floor, nominal_L=args.nominal_l)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary.get("batch_valid") else 1


if __name__ == "__main__":
    raise SystemExit(main())
