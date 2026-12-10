#!/usr/bin/env python3
"""Stage 2 aggregator for Barone S4 (Ticket 05).

Aggregates all Stage 2 shard run directories against the frozen
50-breakage draw, re-evaluates the blind Pot A positive control in every
shard, classifies every repeat as assembled / no_state / infra_error,
selects the best repeat per breakage (never the median), and writes
stage2_funnel.tsv (34 columns), stage2_scores.tsv (32 columns) and
stage2_summary.json unconditionally under the output directory, so all
drawn breakages x repeats are covered even when a shard is void or a
breakage is missing.

Environment: Spartan's TORA python has NO rtree / embree / torch /
pytorch3d.  This module therefore sets sys.modules["rtree"] = None before
any sibling barone_s4_stage1_report / barone_s4_pipeline import, and
otherwise uses only the Python standard library plus those sibling
modules.

CLI:
    barone_s4_stage2_aggregate.py --draw-json FILE --forms-symmetry FILE
        --shard-runs DIR [DIR ...] --out-dir DIR [--draw-sha256 SHA]
        [--floor 50] [--nominal-l 250.0]
Prints stage2_summary.json to stdout; exits 0 iff all_valid, 2 on SHA
mismatch, else 1.
"""

import sys

# Block the optional spatial-index backend before any trimesh import
# (directly or via barone_s4_stage1_report / barone_s4_pipeline).
# Absent on Spartan; nothing here needs it.  Must stay ahead of the
# sibling imports below.
sys.modules["rtree"] = None

import argparse
import csv
import hashlib
import json
import math
import shutil
from pathlib import Path

try:
    _HERE = __file__
except NameError:  # pragma: no cover - __file__ always set for a real module
    _HERE = "barone_s4_stage2_aggregate.py"
import os

_HERE = os.path.dirname(os.path.abspath(_HERE))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import barone_s4_stage1_report as _s1

try:
    import barone_s4_pipeline as _pipeline
except Exception:  # pragma: no cover - sibling always present in the repo
    _pipeline = None

__all__ = [
    "classify_repeat_outcome",
    "pick_representative_renders",
    "aggregate_stage2",
    "main",
]

FUNNEL_COLUMNS = list(_s1.FUNNEL_COLUMNS) + [
    "band", "control", "shard_id", "outcome_class",
]
SCORES_COLUMNS = list(_s1.SCORES_COLUMNS) + [
    "control", "shard_id", "rep1_outcome", "rep2_outcome", "n_infra_errors",
]


def _to_int(value):
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return 0


def _seat_pct():
    fn = getattr(_s1, "_seat_pct", None)
    if callable(fn):
        try:
            return float(fn())
        except Exception:
            pass
    if _pipeline is not None and hasattr(_pipeline, "SEAT_PCT"):
        try:
            return float(_pipeline.SEAT_PCT)
        except Exception:
            pass
    return 100.0 * math.sqrt(0.01 / 2.0)


def _read_score_strict(score_path):
    """Parsed score dict, or None if missing/unparseable/non-dict."""
    try:
        with open(str(score_path), "r", encoding="utf-8",
                  errors="replace") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def classify_repeat_outcome(prep_summary_path, asm_rc_path, status_path,
                            score_path):
    """Classify one repeat from its prep summary, assembly rc/status, score.

    Returns ("infra_error", reasons) if the prep summary is missing/empty
    (0 valid data rows), or assembly.rc is missing/unparseable/nonzero,
    or score.json is missing/unparseable/non-dict.  Returns
    ("no_state", []) for a valid no_state assembly and ("assembled", [])
    otherwise.
    """
    reasons = []
    try:
        prep = _s1.parse_prep_summary(prep_summary_path)
    except Exception:
        prep = {"n_sherds": 0}
    if not prep or _to_int(prep.get("n_sherds", 0)) <= 0:
        reasons.append("prep_summary.tsv missing or empty (0 valid data rows)")
    read_rc = getattr(_s1, "_read_rc", None)
    asm_rc = None
    if callable(read_rc):
        try:
            asm_rc = read_rc(asm_rc_path)
        except Exception:
            asm_rc = None
    if asm_rc is None:
        reasons.append("assembly.rc missing or unparseable")
    elif _to_int(asm_rc) != 0:
        reasons.append("assembly.rc != 0 (%r)" % (asm_rc,))
    if _read_score_strict(score_path) is None:
        reasons.append("score.json missing, unparseable, or non-dict")
    if reasons:
        return ("infra_error", reasons)
    read_state = getattr(_s1, "_read_asm_state", None)
    asm_state = "no_state"
    if callable(read_state):
        try:
            asm_state = read_state(status_path)
        except Exception:
            asm_state = "no_state"
    if asm_state == "no_state":
        return ("no_state", [])
    return ("assembled", [])


def _rep_key(row):
    n_sherds = max(1, _to_int(row.get("n_sherds", 0)))
    total_ref = max(1, _to_int(row.get("total_ref_edges", 0)))
    oriented_90 = _to_int(row.get("oriented_90", 0))
    return (
        oriented_90 / float(n_sherds),
        _to_int(row.get("oriented_30", 0)) / float(n_sherds),
        _to_int(row.get("own_place", 0)) / float(n_sherds),
        _to_int(row.get("paper_edges", 0)) / float(total_ref),
        float(oriented_90),
    )


def pick_representative_renders(score_rows):
    """Deterministic best/worst score row per form (earliest wins ties)."""
    best_by_form = {}
    worst_by_form = {}
    best_key_by_form = {}
    worst_key_by_form = {}
    order = []
    for row in (score_rows or []):
        if not isinstance(row, dict):
            continue
        form = str(row.get("form", "") or "")
        if form not in best_by_form:
            best_by_form[form] = row
            worst_by_form[form] = row
            key = _rep_key(row)
            best_key_by_form[form] = key
            worst_key_by_form[form] = key
            order.append(form)
            continue
        key = _rep_key(row)
        if key > best_key_by_form[form]:
            best_by_form[form] = row
            best_key_by_form[form] = key
        if key < worst_key_by_form[form]:
            worst_by_form[form] = row
            worst_key_by_form[form] = key
    return {
        form: {"best": best_by_form[form], "worst": worst_by_form[form]}
        for form in order
    }


def _empty_bucket():
    return {
        "n_breakages": 0,
        "n_sherds": 0,
        "total_ref_edges": 0,
        "sum_own_place": 0,
        "sum_oriented_90": 0,
        "sum_oriented_30": 0,
        "sum_paper_edges": 0,
        "sum_strict_edges": 0,
        "n_valid_no_state_runs": 0,
        "n_infra_errors": 0,
    }


def _bucket_for(mapping, key):
    bucket = mapping.get(key)
    if bucket is None:
        bucket = _empty_bucket()
        mapping[key] = bucket
    return bucket


def _add_to_bucket(bucket, score_row, n_no_state_runs, n_infra):
    bucket["n_breakages"] += 1
    bucket["n_sherds"] += _to_int(score_row.get("n_sherds", 0))
    bucket["total_ref_edges"] += _to_int(score_row.get("total_ref_edges", 0))
    bucket["sum_own_place"] += _to_int(score_row.get("own_place", 0))
    bucket["sum_oriented_90"] += _to_int(score_row.get("oriented_90", 0))
    bucket["sum_oriented_30"] += _to_int(score_row.get("oriented_30", 0))
    bucket["sum_paper_edges"] += _to_int(score_row.get("paper_edges", 0))
    bucket["sum_strict_edges"] += _to_int(score_row.get("strict_edges", 0))
    bucket["n_valid_no_state_runs"] += int(n_no_state_runs)
    bucket["n_infra_errors"] += int(n_infra)


def _zero_funnel_row(breakage_id, form, symmetry_class, rep, band, control):
    return {
        "breakage_id": breakage_id,
        "form": form,
        "symmetry_class": symmetry_class,
        "repeat": str(rep),
        "n_sherds": 0,
        "n_cloud_ok": 0,
        "n_start_axis_ok": 0,
        "n_surfaces_ok": 0,
        "n_bl0_extracted": 0,
        "n_final_axis_ok": 0,
        "n_admitted_50": 0,
        "probe_pairs_tested": 0,
        "probe_seam_2mm_rate": 0.0,
        "probe_normal_agree_rate": 0.0,
        "probe_same_face_rate": 0.0,
        "n_appendage_flagged": 0,
        "asm_rc": None,
        "asm_state": "missing",
        "cand_generated": 0,
        "cand_after_prune": 0,
        "n_clusters": 0,
        "largest_cluster_size": 0,
        "own_place": 0,
        "oriented_90": 0,
        "oriented_30": 0,
        "paper_edges": 0,
        "strict_edges": 0,
        "total_ref_edges": 0,
        "prep_sec": 0.0,
        "asm_sec": 0.0,
        "band": band,
        "control": bool(control),
        "shard_id": "MISSING",
        "outcome_class": "infra_error",
    }


def aggregate_stage2(draw_json, forms_symmetry_tsv, shard_dirs, out_dir,
                     expected_draw_sha256=None, floor=50, nominal_L=250.0,
                     repeats=("rep_01", "rep_02")):
    """Aggregate every Stage 2 shard against the frozen draw.

    Writes stage2_funnel.tsv, stage2_scores.tsv and stage2_summary.json
    under out_dir unconditionally (except on draw SHA mismatch, which
    writes nothing and raises SystemExit(2)).  Returns the summary dict.
    """
    try:
        floor_i = int(floor)
    except (TypeError, ValueError):
        floor_i = 50
    try:
        nominal_l = float(nominal_L)
    except (TypeError, ValueError):
        nominal_l = 250.0
    repeats = tuple(str(r) for r in repeats) if repeats else ("rep_01", "rep_02")

    # SHA gate first: on mismatch nothing is written (no out_dir created).
    draw_path = Path(str(draw_json))
    try:
        raw = draw_path.read_bytes()
    except OSError:
        if expected_draw_sha256:
            raise SystemExit(2)
        raise
    draw_sha256 = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
    if expected_draw_sha256:
        expected = str(expected_draw_sha256).strip().lower()
        if expected and draw_sha256.lower() != expected:
            raise SystemExit(2)

    out_p = Path(str(out_dir))
    out_p.mkdir(parents=True, exist_ok=True)
    renders_p = out_p / "renders"
    renders_p.mkdir(parents=True, exist_ok=True)
    renders_rep_p = out_p / "renders_rep"
    renders_rep_p.mkdir(parents=True, exist_ok=True)

    draw_data = _s1._read_json_dict(draw_path)
    breakages_draw = draw_data.get("breakages")
    if not isinstance(breakages_draw, list):
        breakages_draw = []
    draw_entries = [e for e in breakages_draw if isinstance(e, dict)]
    n_expected_breakages = len(draw_entries)
    forms_rows = _s1._load_forms_rows(forms_symmetry_tsv)

    shards = []
    void_shards = []
    duplicate_breakages = []
    breakage_to_shard = {}
    for d_raw in (shard_dirs or []):
        d = Path(str(d_raw))
        if (d / "pot_a_control").is_dir() or (d / "breakages").is_dir():
            shard_out = d
        else:
            shard_out = d / "out"
        pot_a = _s1.evaluate_pota_control(shard_out / "pot_a_control")
        shard_meta = _s1._read_json_dict(shard_out / "shard_meta.json")
        shard_id = ""
        if shard_meta.get("shard_id"):
            shard_id = str(shard_meta.get("shard_id")).strip()
        if not shard_id:
            shard_id = d.name or str(d)
        png_path = pot_a.get("png_path")
        if png_path:
            try:
                shutil.copyfile(
                    str(png_path),
                    str(renders_p / ("pot_a_control_%s.png" % shard_id)))
            except OSError:
                pass
        if not pot_a.get("valid"):
            void_shards.append(shard_id)
        discovered = []
        br_root = shard_out / "breakages"
        if br_root.is_dir():
            for sub in sorted(br_root.iterdir(), key=lambda p: p.name):
                if sub.is_dir():
                    discovered.append(sub.name)
        for bid in discovered:
            if bid in breakage_to_shard:
                if bid not in duplicate_breakages:
                    duplicate_breakages.append(bid)
            else:
                breakage_to_shard[bid] = (shard_id, shard_out)
        shards.append({
            "shard_id": shard_id,
            "valid": bool(pot_a.get("valid")),
            "pot_a_valid": bool(pot_a.get("valid")),
            "pot_a_control": pot_a,
            "shard_dir": str(d),
            "shard_out": str(shard_out),
            "dir": str(d),
            "path": str(d),
            "breakages": list(discovered),
            "n_breakages": len(discovered),
        })

    funnel_rows = []
    score_rows = []
    groups = {
        "axial+appendage": _empty_bucket(),
        "non-axial": _empty_bucket(),
    }
    by_form = {}
    by_band = {}
    by_symmetry_and_band = {}
    by_form_and_band = {}
    by_control = {}
    missing_breakages = []
    n_covered_breakages = 0
    n_covered_repeats = 0
    n_valid_no_state_runs = 0
    n_infra_errors = 0
    total_prep_sec = 0.0
    total_asm_sec = 0.0
    best_render_by_bid = {}

    for entry in draw_entries:
        form = str(entry.get("form", "") or "").strip()
        breakage_id = "%s_%s" % (
            form, str(entry.get("breakage", "") or "").strip())
        band = str(entry.get("band", "") or "")
        control = bool(entry.get("control"))
        symmetry_class = _s1._resolve_symmetry(form, forms_rows)
        draw_n_sherds = _s1._int_or_none(entry.get("sherds"))
        if draw_n_sherds is None:
            draw_n_sherds = _s1._int_or_none(entry.get("n_sherds"))

        if breakage_id not in breakage_to_shard:
            missing_breakages.append(breakage_id)
            outcomes = ["infra_error"] * len(repeats)
            n_no_state_for = 0
            n_infra_for = len(repeats)
            n_infra_errors += n_infra_for
            for rep in repeats:
                funnel_rows.append(_zero_funnel_row(
                    breakage_id, form, symmetry_class, rep, band, control))
            seat_pct = _seat_pct()
            score_row = {
                "breakage_id": breakage_id,
                "form": form,
                "symmetry_class": symmetry_class,
                "band": band,
                "n_sherds": int(draw_n_sherds) if draw_n_sherds is not None else 0,
                "total_ref_edges": 0,
                "best_repeat": "",
                "n_reaching_best_oriented_90": 0,
                "n_reaching_best_own": 0,
                "own_place": 0,
                "oriented_90": 0,
                "oriented_30": 0,
                "swap_allowed": 0,
                "paper_sherds": 0,
                "paper_edges": 0,
                "strict_edges": 0,
                "seat_bar_pct": float(seat_pct),
                "seat_bar_mm": float(nominal_l * seat_pct / 100.0),
                "nominal_L_mm": float(nominal_l),
                "largest_cluster_size": 0,
                "n_clusters": 0,
                "anchor_slot": 0,
                "rep1_oriented_90": 0,
                "rep2_oriented_90": 0,
                "rep1_paper_edges": 0,
                "rep2_paper_edges": 0,
                "best_render_png": "",
                "control": bool(control),
                "shard_id": "MISSING",
                "rep1_outcome": outcomes[0] if len(outcomes) > 0 else "infra_error",
                "rep2_outcome": outcomes[1] if len(outcomes) > 1 else "infra_error",
                "n_infra_errors": int(n_infra_for),
            }
            score_rows.append(score_row)
            _add_to_bucket(_bucket_for(groups, symmetry_class),
                           score_row, n_no_state_for, n_infra_for)
            _add_to_bucket(_bucket_for(by_form, form),
                           score_row, n_no_state_for, n_infra_for)
            _add_to_bucket(_bucket_for(by_band, band),
                           score_row, n_no_state_for, n_infra_for)
            _add_to_bucket(_bucket_for(
                by_symmetry_and_band, "%s/%s" % (symmetry_class, band)),
                score_row, n_no_state_for, n_infra_for)
            _add_to_bucket(_bucket_for(
                by_form_and_band, "%s/%s" % (form, band)),
                score_row, n_no_state_for, n_infra_for)
            _add_to_bucket(_bucket_for(by_control, "%s/%s" % (
                symmetry_class, "control" if control else "non_control")),
                score_row, n_no_state_for, n_infra_for)
            continue

        n_covered_breakages += 1
        shard_id, shard_out = breakage_to_shard[breakage_id]
        rep_scores = []
        rep_infos = []
        outcomes = []
        for rep in repeats:
            task_dir = shard_out / "breakages" / breakage_id / str(rep)
            if task_dir.is_dir():
                n_covered_repeats += 1
            prep = _s1.parse_prep_summary(
                task_dir / "prep" / "prep_summary.tsv", floor=floor_i)
            n_appendage = _s1._count_appendage_flagged(
                task_dir / "prep" / "appendage_flags.tsv")
            probe = _s1._read_json_dict(task_dir / "gt_probe" / "probe.json")
            probe_pairs = _s1._safe_int(probe.get(
                "contact_pairs_tested",
                probe.get("probe_pairs_tested", probe.get("pairs_tested", 0))))
            probe_seam = _s1._safe_float(probe.get(
                "seam_2mm_pass_rate", probe.get("probe_seam_2mm_rate", 0.0)))
            probe_normal = _s1._safe_float(probe.get(
                "normal_agree_rate", probe.get("probe_normal_agree_rate", 0.0)))
            probe_same = _s1._safe_float(probe.get(
                "same_face_agree_rate", probe.get("probe_same_face_rate", 0.0)))
            asm_log = _s1.parse_assembly_log(task_dir / "assembly.log")
            asm_rc = _s1._read_rc(task_dir / "assembly.rc")
            asm_state = _s1._read_asm_state(
                task_dir / "prep" / "assembly" / "status.txt")
            score = _s1._read_json_dict(task_dir / "score.json")
            prep_sec, asm_sec = _s1._read_timing(task_dir)
            total_prep_sec += prep_sec
            total_asm_sec += asm_sec
            if "n_clusters" in score or "largest_cluster_size" in score:
                n_clusters = _s1._safe_int(score.get("n_clusters"))
                largest = _s1._safe_int(score.get("largest_cluster_size"))
            else:
                n_clusters, largest = _s1._clusters_from_tsv(
                    task_dir / "prep" / "assembly" / "clusters.tsv")
            outcome, _reasons = classify_repeat_outcome(
                task_dir / "prep" / "prep_summary.tsv",
                task_dir / "assembly.rc",
                task_dir / "prep" / "assembly" / "status.txt",
                task_dir / "score.json")
            outcomes.append(outcome)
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
                "outcome_class": outcome,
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
                "own_place": _s1._safe_int(score.get("own_place")),
                "oriented_90": _s1._safe_int(score.get("oriented_90")),
                "oriented_30": _s1._safe_int(score.get("oriented_30")),
                "paper_edges": _s1._safe_int(score.get("paper_edges")),
                "strict_edges": _s1._safe_int(score.get("strict_edges")),
                "total_ref_edges": _s1._safe_int(score.get("total_ref_edges")),
                "prep_sec": float(prep_sec),
                "asm_sec": float(asm_sec),
                "band": band,
                "control": bool(control),
                "shard_id": shard_id,
                "outcome_class": outcome,
            })

        n_no_state_for = outcomes.count("no_state")
        n_infra_for = outcomes.count("infra_error")
        n_valid_no_state_runs += n_no_state_for
        n_infra_errors += n_infra_for

        selection = _s1._select_best_repeat(rep_scores)
        best_index = _to_int(selection.get("best_index", -1))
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
            if not isinstance(best_score, dict):
                best_score = {}
            best_repeat = str(best_info["repeat"])
        else:
            best_info = None
            best_repeat = ""

        if draw_n_sherds is not None:
            scores_n_sherds = int(draw_n_sherds)
        elif best_info is not None:
            scores_n_sherds = int(best_info["prep"].get("n_sherds", 0))
            if scores_n_sherds == 0:
                scores_n_sherds = _s1._safe_int(best_score.get("n_sherds"))
        else:
            scores_n_sherds = _s1._safe_int(best_score.get("n_sherds"))

        unit_mm = _s1._safe_float(best_score.get("unit_mm"))
        seat_bar_mm_val = best_score.get("seat_bar_mm")
        if seat_bar_mm_val is not None and _s1._safe_float(seat_bar_mm_val) > 0:
            seat_bar_mm = float(_s1._safe_float(seat_bar_mm_val))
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
                        best_render_by_bid[breakage_id] = str(dest)
                    except OSError:
                        best_render_png = ""
                    break

        def rep_field(idx, key):
            if 0 <= idx < len(rep_scores):
                return _s1._safe_int((rep_scores[idx] or {}).get(key))
            return 0

        score_row = {
            "breakage_id": breakage_id,
            "form": form,
            "symmetry_class": symmetry_class,
            "band": band,
            "n_sherds": int(scores_n_sherds),
            "total_ref_edges": _s1._safe_int(best_score.get("total_ref_edges")),
            "best_repeat": best_repeat,
            "n_reaching_best_oriented_90": _s1._safe_int(
                selection.get("n_reaching_best_oriented_90")),
            "n_reaching_best_own": _s1._safe_int(
                selection.get("n_reaching_best_own")),
            "own_place": _s1._safe_int(best_score.get("own_place")),
            "oriented_90": _s1._safe_int(best_score.get("oriented_90")),
            "oriented_30": _s1._safe_int(best_score.get("oriented_30")),
            "swap_allowed": _s1._safe_int(best_score.get("swap_allowed")),
            "paper_sherds": _s1._safe_int(best_score.get("paper_sherds")),
            "paper_edges": _s1._safe_int(best_score.get("paper_edges")),
            "strict_edges": _s1._safe_int(best_score.get("strict_edges")),
            "seat_bar_pct": float(seat_bar_pct),
            "seat_bar_mm": float(seat_bar_mm),
            "nominal_L_mm": float(nominal_l),
            "largest_cluster_size": (
                int(best_info["largest_cluster_size"])
                if best_info is not None
                else _s1._safe_int(best_score.get("largest_cluster_size"))),
            "n_clusters": (
                int(best_info["n_clusters"]) if best_info is not None
                else _s1._safe_int(best_score.get("n_clusters"))),
            "anchor_slot": _s1._safe_int(best_score.get("anchor_slot")),
            "rep1_oriented_90": rep_field(0, "oriented_90"),
            "rep2_oriented_90": rep_field(1, "oriented_90"),
            "rep1_paper_edges": rep_field(0, "paper_edges"),
            "rep2_paper_edges": rep_field(1, "paper_edges"),
            "best_render_png": best_render_png,
            "control": bool(control),
            "shard_id": shard_id,
            "rep1_outcome": outcomes[0] if len(outcomes) > 0 else "",
            "rep2_outcome": outcomes[1] if len(outcomes) > 1 else "",
            "n_infra_errors": int(n_infra_for),
        }
        score_rows.append(score_row)
        _add_to_bucket(_bucket_for(groups, symmetry_class),
                       score_row, n_no_state_for, n_infra_for)
        _add_to_bucket(_bucket_for(by_form, form),
                       score_row, n_no_state_for, n_infra_for)
        _add_to_bucket(_bucket_for(by_band, band),
                       score_row, n_no_state_for, n_infra_for)
        _add_to_bucket(_bucket_for(
            by_symmetry_and_band, "%s/%s" % (symmetry_class, band)),
            score_row, n_no_state_for, n_infra_for)
        _add_to_bucket(_bucket_for(
            by_form_and_band, "%s/%s" % (form, band)),
            score_row, n_no_state_for, n_infra_for)
        _add_to_bucket(_bucket_for(by_control, "%s/%s" % (
            symmetry_class, "control" if control else "non_control")),
            score_row, n_no_state_for, n_infra_for)

    representative_renders = {}
    picks = pick_representative_renders(score_rows)
    for form, by_kind in picks.items():
        representative_renders[form] = {}
        for kind in ("best", "worst"):
            row = by_kind.get(kind)
            if row is None:
                continue
            bid = str(row.get("breakage_id", "") or "")
            src_str = str(row.get("best_render_png", "") or "")
            if not src_str:
                src_str = best_render_by_bid.get(bid, "")
            rep_dest = renders_rep_p / ("%s_%s_%s.png" % (form, kind, bid))
            rep_render_png = ""
            if src_str and Path(src_str).is_file():
                try:
                    shutil.copyfile(str(src_str), str(rep_dest))
                    rep_render_png = str(rep_dest)
                except OSError:
                    rep_render_png = ""
            representative_renders[form][kind] = {
                "breakage_id": bid,
                "best_render_png": str(src_str or ""),
                "rep_render_png": rep_render_png,
                "oriented_90": _to_int(row.get("oriented_90", 0)),
                "oriented_30": _to_int(row.get("oriented_30", 0)),
                "own_place": _to_int(row.get("own_place", 0)),
                "n_sherds": _to_int(row.get("n_sherds", 0)),
                "paper_edges": _to_int(row.get("paper_edges", 0)),
                "strict_edges": _to_int(row.get("strict_edges", 0)),
                "total_ref_edges": _to_int(row.get("total_ref_edges", 0)),
            }

    with open(str(out_p / "stage2_funnel.tsv"), "w", encoding="utf-8",
              newline="\n") as handle:
        writer = csv.DictWriter(handle, fieldnames=FUNNEL_COLUMNS,
                                delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        for row in funnel_rows:
            writer.writerow(row)

    with open(str(out_p / "stage2_scores.tsv"), "w", encoding="utf-8",
              newline="\n") as handle:
        writer = csv.DictWriter(handle, fieldnames=SCORES_COLUMNS,
                                delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        for row in score_rows:
            writer.writerow(row)

    all_valid = bool(
        len(shards) > 0
        and len(void_shards) == 0
        and len(missing_breakages) == 0
        and len(duplicate_breakages) == 0
        and n_infra_errors == 0
        and n_covered_breakages == n_expected_breakages
    )
    summary = {
        "all_valid": bool(all_valid),
        "status": "VALID" if all_valid else "INVALID",
        "draw_sha256": draw_sha256,
        "nominal_L_mm": float(nominal_l),
        "floor": int(floor_i),
        "n_expected_breakages": int(n_expected_breakages),
        "n_covered_breakages": int(n_covered_breakages),
        "n_expected_repeats": int(n_expected_breakages * len(repeats)),
        "n_covered_repeats": int(n_covered_repeats),
        "n_valid_no_state_runs": int(n_valid_no_state_runs),
        "n_infra_errors": int(n_infra_errors),
        "missing_breakages": list(missing_breakages),
        "duplicate_breakages": list(duplicate_breakages),
        "void_shards": list(void_shards),
        "shards": shards,
        "groups": groups,
        "by_form": by_form,
        "by_band": by_band,
        "by_symmetry_and_band": by_symmetry_and_band,
        "by_form_and_band": by_form_and_band,
        "by_control": by_control,
        "representative_renders": representative_renders,
        "timing": {
            "total_prep_sec": float(total_prep_sec),
            "total_asm_sec": float(total_asm_sec),
        },
        "breakages": score_rows,
    }
    with open(str(out_p / "stage2_summary.json"), "w", encoding="utf-8",
              newline="\n") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Barone S4 Stage 2 aggregator (Ticket 05).")
    parser.add_argument("--draw-json", required=True)
    parser.add_argument("--forms-symmetry", required=True)
    parser.add_argument("--shard-runs", required=True, nargs="+")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--draw-sha256", default=None)
    parser.add_argument("--floor", type=int, default=50)
    parser.add_argument("--nominal-l", type=float, default=250.0)
    args = parser.parse_args(argv)
    summary = aggregate_stage2(
        args.draw_json, args.forms_symmetry, args.shard_runs, args.out_dir,
        expected_draw_sha256=args.draw_sha256, floor=args.floor,
        nominal_L=args.nominal_l)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary.get("all_valid") else 1


if __name__ == "__main__":
    raise SystemExit(main())
