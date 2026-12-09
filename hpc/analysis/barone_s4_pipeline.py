#!/usr/bin/env python3
"""Barone S4 blind preprocessing probe, dual scorer and renderer (ticket 03).

Self-contained harness for arbitrary vessels: blind single-cloud starting axis,
two-wall final axis, GT-pose breakline probe (diagnostic only), a dual
own-place / paper-join scorer, and a 3-view assembly plate renderer.  No
authors' or GT axis ever enters preprocessing or assembly; GT poses are read
only by the diagnostic probe and by the scorer/renderer after assembly.

Environment: works on Spartan's TORA python with no optional spatial-index,
ray or deep-learning backends.  Only numpy, scipy (cKDTree,
linear_sum_assignment), trimesh (imported defensively, not relied on for
loading), matplotlib (Agg, inside the renderer) and the stdlib are used.
sfs_axes is imported lazily, only inside the axis-extraction functions.
"""

import sys

# Block the optional spatial-index backend that trimesh probes at import
# time: it is absent on Spartan and nothing here needs it.  This must be set
# before trimesh is imported.
sys.modules["rtree"] = None

import argparse
import csv
import importlib
import importlib.util
import json
import math
import os
import re
from pathlib import Path

import numpy as np

try:
    import trimesh
except Exception:  # pragma: no cover - trimesh is optional for this module
    trimesh = None

from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

__all__ = [
    "TAU",
    "SEAT_PCT",
    "TURN_LIMIT_DEG",
    "STRICT_TURN_DEG",
    "make_alias",
    "check_pcd_bbox_vs_mesh",
    "load_pcd_xyz_normals",
    "run_blind_start_axis",
    "run_final_two_wall_axis",
    "read_bl0_post_dedup",
    "probe_breakage_gt_pose",
    "score_assembly",
    "select_best_repeat",
    "render_assembly_plate",
]

# Workspace seating ruler (tora/scripts/own_place.py: TAU, SEAT_PCT and the
# two turn limits).  SEAT_PCT is the tolerance as a distance, % of pot size.
TAU = 0.01
SEAT_PCT = 100.0 * float(np.sqrt(TAU / 2.0))
TURN_LIMIT_DEG = 90.0
STRICT_TURN_DEG = 30.0


def _rotation_angle_deg(R):
    """Exact rotation angle (deg, 0..180) of a 3x3 matrix.

    The matrix is first projected onto SO(3) by SVD (absorbing rounding in
    text transforms), then the angle comes from atan2(sin, cos) with
    sin from the skew part and cos from the trace.
    """
    R = np.asarray(R, dtype=float).reshape(3, 3)
    try:
        U, _, Vt = np.linalg.svd(R)
        det = float(np.linalg.det(U @ Vt))
        D = np.diag([1.0, 1.0, 1.0 if det >= 0 else -1.0])
        Rp = U @ D @ Vt
    except np.linalg.LinAlgError:
        Rp = R
    vec = np.array([Rp[2, 1] - Rp[1, 2], Rp[0, 2] - Rp[2, 0], Rp[1, 0] - Rp[0, 1]],
                   dtype=float)
    sin_theta = 0.5 * float(np.linalg.norm(vec))
    cos_theta = float(np.clip((np.trace(Rp) - 1.0) / 2.0, -1.0, 1.0))
    return float(np.degrees(np.arctan2(sin_theta, cos_theta)))


def make_alias(slot: int, pot_letter: str = "Q") -> str:
    """14-char SfS++ piece alias for a 0-based slot, e.g. Pot_Q_Piece_01.

    The result is exactly 14 characters so it matches the assembler's
    substr(0, 14) piece key with no truncation ambiguity.
    """
    if isinstance(slot, bool) or not isinstance(slot, (int, np.integer)):
        raise ValueError("slot must be an integer in [0, 99), got %r" % (slot,))
    slot = int(slot)
    if not (0 <= slot < 99):
        raise ValueError("slot must satisfy 0 <= slot < 99, got %d" % slot)
    if (not isinstance(pot_letter, str) or len(pot_letter) != 1
            or not pot_letter.isascii() or not pot_letter.isalpha()):
        raise ValueError("pot_letter must be a single ASCII letter, got %r"
                         % (pot_letter,))
    return "Pot_%s_Piece_%02d" % (pot_letter, slot + 1)


def _parse_obj_vertices(path):
    """OBJ vertex rows (n, 3) float64 from 'v' lines only; empty if none."""
    verts = []
    with open(str(path), "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            toks = line.split()
            if len(toks) >= 4 and toks[0] == "v":
                try:
                    verts.append([float(toks[1]), float(toks[2]), float(toks[3])])
                except ValueError:
                    continue
    if not verts:
        return np.empty((0, 3), dtype=float)
    return np.asarray(verts, dtype=float)


def _parse_obj_mesh(path):
    """OBJ (vertices (n,3), faces (m,3) 0-based) with fan triangulation."""
    verts = []
    polys = []
    with open(str(path), "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            toks = line.split()
            if not toks:
                continue
            if toks[0] == "v" and len(toks) >= 4:
                try:
                    verts.append([float(toks[1]), float(toks[2]), float(toks[3])])
                except ValueError:
                    continue
            elif toks[0] == "f" and len(toks) >= 4:
                idx = []
                ok = True
                for tok in toks[1:]:
                    head = tok.split("/")[0]
                    try:
                        val = int(head)
                    except ValueError:
                        ok = False
                        break
                    if val > 0:
                        idx.append(val - 1)
                    elif val < 0:
                        idx.append(len(verts) + val)
                    else:
                        ok = False
                        break
                if ok and len(idx) >= 3:
                    polys.append(idx)
    v = (np.asarray(verts, dtype=float) if verts
         else np.empty((0, 3), dtype=float))
    faces = []
    for poly in polys:
        for k in range(1, len(poly) - 1):
            faces.append([poly[0], poly[k], poly[k + 1]])
    f = (np.asarray(faces, dtype=np.int64) if faces
         else np.empty((0, 3), dtype=np.int64))
    return v, f


def _mesh_arrays(entry):
    """Normalise a mesh entry to (vertices (n,3), faces (m,3) int64).

    Accepts an OBJ path, a (vertices, faces) tuple, or an object with
    vertices/faces attributes (e.g. a trimesh mesh).  Tuple faces are
    0-based; a 1-based face array whose max index equals len(vertices) is
    shifted down by one.  Polygons with more than 3 vertices are fan
    triangulated.
    """
    if isinstance(entry, (str, os.PathLike)):
        return _parse_obj_mesh(str(entry))
    if hasattr(entry, "vertices") and hasattr(entry, "faces"):
        v_raw = np.asarray(entry.vertices, dtype=float)
        f_raw = np.asarray(entry.faces)
    elif isinstance(entry, tuple) and len(entry) == 2:
        v_raw = np.asarray(entry[0], dtype=float)
        f_raw = np.asarray(entry[1])
    else:
        raise ValueError("mesh entry must be an OBJ path or (vertices, faces) "
                         "tuple, got %r" % (type(entry).__name__,))
    v = v_raw.reshape(0, 3) if v_raw.size == 0 else v_raw.reshape(-1, 3)
    if f_raw.size == 0:
        return v, np.empty((0, 3), dtype=np.int64)
    f = np.asarray(f_raw, dtype=float)
    if f.ndim == 1:
        if f.size % 3 != 0:
            raise ValueError("flat face array length %d is not a multiple of 3"
                             % f.size)
        f = f.reshape(-1, 3)
    if f.ndim != 2 or f.shape[1] < 3:
        raise ValueError("faces must have at least 3 columns, got shape %r"
                         % (f.shape,))
    f_int = np.rint(f).astype(np.int64)
    if f_int.shape[1] > 3:
        tris = []
        for row in f_int:
            for k in range(1, len(row) - 1):
                tris.append([row[0], row[k], row[k + 1]])
        f_int = np.asarray(tris, dtype=np.int64)
    if f_int.size:
        mn = int(f_int.min())
        mx = int(f_int.max())
        if mn >= 1 and mx == len(v):
            f_int = f_int - 1
        elif mn < 0 or mx >= len(v):
            raise ValueError("face indices out of range for %d vertices "
                             "(min %d, max %d)" % (len(v), mn, mx))
    return np.ascontiguousarray(v, dtype=float), f_int


def _triangle_areas(v, f):
    if f.size == 0 or len(v) == 0:
        return np.empty((0,), dtype=float)
    a = v[f[:, 0]]
    b = v[f[:, 1]]
    c = v[f[:, 2]]
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)


def _sample_mesh_points(v, f, n, rng):
    """Deterministic area-weighted surface samples (pure numpy, no backend)."""
    n = int(n)
    if n <= 0:
        return np.empty((0, 3), dtype=float)
    if len(v) == 0:
        return np.empty((0, 3), dtype=float)
    areas = _triangle_areas(v, f)
    total = float(areas.sum()) if areas.size else 0.0
    if areas.size == 0 or not np.isfinite(total) or total <= 0.0:
        idx = rng.integers(0, len(v), size=n)
        return np.asarray(v[idx], dtype=float).copy()
    cdf = np.cumsum(areas)
    pick = np.searchsorted(cdf, rng.random(n) * total, side="right")
    pick = np.clip(pick, 0, len(f) - 1)
    u = rng.random(n)
    w = rng.random(n)
    flip = (u + w) > 1.0
    u = np.where(flip, 1.0 - u, u)
    w = np.where(flip, 1.0 - w, w)
    A = v[f[pick, 0]]
    B = v[f[pick, 1]]
    C = v[f[pick, 2]]
    return A + u[:, None] * (B - A) + w[:, None] * (C - A)


def _pcd_lines(path):
    with open(str(path), "r", encoding="utf-8", errors="replace") as handle:
        return handle.read().splitlines()


def _find_data_line(lines):
    for i, line in enumerate(lines):
        if line.strip().upper().startswith("DATA"):
            return i
    return None


def _numeric_rows(lines):
    """Rows whose leading tokens parse as floats (blank/comment skipped)."""
    rows = []
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("//"):
            continue
        toks = s.split()
        vals = []
        ok = True
        for tok in toks:
            try:
                vals.append(float(tok))
            except ValueError:
                ok = False
                break
        if ok and vals:
            rows.append(vals)
    return rows


def check_pcd_bbox_vs_mesh(mesh_obj_path, pcd_path, max_offset_mm=1.0,
                           min_points=10000) -> dict:
    """Compare an ASCII PCD point bbox against its OBJ mesh bbox.

    Catches any CloudCompare global-shift offset: the PCD bbox must agree
    with the posed mesh bbox per axis within max_offset_mm, all coordinates
    must be finite, and at least min_points points are required.
    """
    result = {
        "ok": False,
        "n_points": 0,
        "max_bbox_diff_mm": float("inf"),
        "mesh_bbox": [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]],
        "pcd_bbox": [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]],
        "reason": "",
    }
    try:
        mesh_v = _parse_obj_vertices(mesh_obj_path)
    except (OSError, ValueError) as exc:
        result["reason"] = "mesh load failed: %s" % (exc,)
        return result
    if len(mesh_v) == 0:
        result["reason"] = "mesh has no vertices"
        return result
    if not np.all(np.isfinite(mesh_v)):
        result["reason"] = "mesh has non-finite vertices"
        return result
    mesh_min = mesh_v.min(axis=0)
    mesh_max = mesh_v.max(axis=0)
    result["mesh_bbox"] = [[float(x) for x in mesh_min],
                           [float(x) for x in mesh_max]]
    try:
        lines = _pcd_lines(pcd_path)
    except (OSError, ValueError) as exc:
        result["reason"] = "pcd load failed: %s" % (exc,)
        return result
    data_idx = _find_data_line(lines)
    rows = _numeric_rows(lines[data_idx + 1:] if data_idx is not None else lines)
    pts = [r[:3] for r in rows if len(r) >= 3]
    result["n_points"] = int(len(pts))
    if not pts:
        result["reason"] = "pcd has no point rows"
        return result
    arr = np.asarray(pts, dtype=float)
    finite = np.all(np.isfinite(arr), axis=1)
    if not np.all(finite):
        result["reason"] = "pcd has non-finite coordinates"
        if np.any(finite):
            farr = arr[finite]
            result["pcd_bbox"] = [[float(x) for x in farr.min(axis=0)],
                                  [float(x) for x in farr.max(axis=0)]]
        return result
    pcd_min = arr.min(axis=0)
    pcd_max = arr.max(axis=0)
    result["pcd_bbox"] = [[float(x) for x in pcd_min],
                          [float(x) for x in pcd_max]]
    diff = float(max(np.max(np.abs(pcd_min - mesh_min)),
                     np.max(np.abs(pcd_max - mesh_max))))
    result["max_bbox_diff_mm"] = diff
    if result["n_points"] < int(min_points):
        result["reason"] = ("too few points: %d < %d"
                            % (result["n_points"], int(min_points)))
        return result
    if diff > float(max_offset_mm):
        result["reason"] = ("bbox diff %.6g mm exceeds max_offset_mm %.6g"
                            % (diff, float(max_offset_mm)))
        return result
    result["ok"] = True
    result["reason"] = "ok"
    return result


def load_pcd_xyz_normals(pcd_path, target_points=25000) -> np.ndarray:
    """Load an ASCII PCD as (6, m) float64 [x, y, z, nx, ny, nz].

    Rows with non-finite values or near-zero normals are dropped, then a
    deterministic uniform stride step = max(1, n // target_points) is
    applied when target_points is set and positive.  Raises ValueError if
    fewer than 6 valid points remain or the file has no DATA line.
    """
    lines = _pcd_lines(pcd_path)
    data_idx = _find_data_line(lines)
    if data_idx is None:
        raise ValueError("PCD %r has no DATA line" % (str(pcd_path),))
    rows = [r[:6] for r in _numeric_rows(lines[data_idx + 1:]) if len(r) >= 6]
    if not rows:
        raise ValueError("PCD %r has no 6-column point rows" % (str(pcd_path),))
    arr = np.asarray(rows, dtype=float)
    good = np.all(np.isfinite(arr), axis=1)
    norms = np.linalg.norm(arr[:, 3:6], axis=1)
    good = good & (norms > 1e-12)
    arr = arr[good]
    if arr.shape[0] < 6:
        raise ValueError("PCD %r has only %d valid points (< 6)"
                         % (str(pcd_path), arr.shape[0]))
    if target_points is not None:
        try:
            tp = int(target_points)
        except (TypeError, ValueError):
            tp = 0
        if tp > 0:
            step = max(1, int(math.ceil(arr.shape[0] / float(tp))))
            arr = arr[::step]
    return np.ascontiguousarray(arr.T, dtype=np.float64)


def _import_sfs_axes(sfs_preproc_root):
    """Import sfs_axes.potsac / io_axes from the preproc root (lazy, local)."""
    root_abs = os.path.abspath(str(sfs_preproc_root))
    if root_abs not in sys.path:
        sys.path.insert(0, root_abs)
    potsac = importlib.import_module("sfs_axes.potsac")
    io_axes = importlib.import_module("sfs_axes.io_axes")
    return potsac, io_axes


def _validate_vt(vt_raw):
    vt = np.asarray(vt_raw, dtype=float)
    if vt.ndim == 1 and vt.size == 6:
        vt = vt.reshape(6, 1)
    if vt.ndim != 2 or vt.shape[0] != 6 or vt.shape[1] < 1:
        raise RuntimeError("sfs_axes returned no axis lines: shape %r"
                           % (getattr(vt, "shape", None),))
    return vt


def _write_axes_file(out_axis_xyz, io_axes, vt):
    parent = os.path.dirname(os.path.abspath(str(out_axis_xyz)))
    if parent:
        os.makedirs(parent, exist_ok=True)
    io_axes.write_axes(str(out_axis_xyz), vt)


def run_blind_start_axis(pcd_path, out_axis_xyz, sfs_preproc_root,
                         target_points=25000) -> dict:
    """Step A: blind starting axis from a single _Point.pcd cloud.

    Loads the PCD as (6, n), runs the single-cloud potsac union with
    appendage_trim=False, and writes the position-first axis file that
    MeshPreprocessingHeadless reads as its starting axis.
    """
    potsac, io_axes = _import_sfs_axes(sfs_preproc_root)
    C0 = load_pcd_xyz_normals(pcd_path, target_points=target_points)
    vt = _validate_vt(potsac.run_potsac_union(
        C0, C1=None, seeds=range(10), step=10, max_candidates=6,
        normalized=True, line_rule=True, base_orient=True, tri_select=True,
        appendage_trim=False))
    _write_axes_file(out_axis_xyz, io_axes, vt)
    return {"ok": True, "n_lines": int(vt.shape[1]),
            "n_pts_used": int(C0.shape[1]), "axis_path": str(out_axis_xyz)}


def _load_surface_cloud(path):
    """Load an ASCII N x 6 surface .xyz as (6, n); also count duplicate XYZs.

    A 3-column file is accepted with unit-z normals; files with more than
    6 columns use their first 6.  Raises ValueError on empty, ragged,
    4-5 column, or non-finite input.  n_dup counts rows beyond the first
    occurrence of each exact XYZ triple (n rows minus unique XYZ rows).
    """
    rows = []
    with open(str(path), "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("//"):
                continue
            vals = []
            ok = True
            for tok in s.split():
                try:
                    vals.append(float(tok))
                except ValueError:
                    ok = False
                    break
            if ok and vals:
                rows.append(vals)
    if not rows:
        raise ValueError("surface file %r is empty" % (str(path),))
    widths = {len(r) for r in rows}
    if len(widths) != 1:
        raise ValueError("surface file %r has ragged rows: widths %r"
                         % (str(path), sorted(widths)))
    arr = np.asarray(rows, dtype=float)
    if arr.shape[1] == 3:
        normals = np.tile(np.array([0.0, 0.0, 1.0]), (arr.shape[0], 1))
        used = np.hstack([arr, normals])
    elif arr.shape[1] >= 6:
        used = arr[:, :6]
    else:
        raise ValueError("surface file %r must have 3 or >=6 columns, got %d"
                         % (str(path), arr.shape[1]))
    if not np.all(np.isfinite(used)):
        raise ValueError("surface file %r has non-finite values" % (str(path),))
    n_unique = np.unique(used[:, :3], axis=0).shape[0]
    n_dup = int(used.shape[0] - n_unique)
    return np.ascontiguousarray(used.T, dtype=np.float64), n_dup


def _flag_fields(flag):
    """(flagged, reasons_str, l2, thick, wrap, med_res, spread) from a flag."""
    def pick(obj, name, pos, default):
        if isinstance(obj, dict):
            return obj.get(name, default)
        if isinstance(obj, (list, tuple)):
            return obj[pos] if len(obj) > pos else default
        return getattr(obj, name, default)
    flagged = bool(pick(flag, "flagged", 0, False))
    reasons_raw = pick(flag, "reasons", 1, ())
    if isinstance(reasons_raw, (list, tuple)):
        reasons = ",".join(str(r) for r in reasons_raw)
    elif reasons_raw is None:
        reasons = ""
    else:
        reasons = str(reasons_raw)
    nums = []
    for name, pos in (("l2_over_l1", 2), ("thick_over_l2", 3), ("wrap_deg", 4),
                      ("med_norm_res", 5), ("arm_spread_deg", 6)):
        try:
            nums.append(float(pick(flag, name, pos, -1.0)))
        except (TypeError, ValueError):
            nums.append(-1.0)
    return flagged, reasons, nums[0], nums[1], nums[2], nums[3], nums[4]


_FLAG_HEADER = ("stem\tflagged\treasons\tl2_over_l1\tthick_over_l2\twrap_deg"
                "\tmed_norm_res\tarm_spread_deg\n")


def run_final_two_wall_axis(surf0_xyz, surf1_xyz, out_axis_xyz,
                            sfs_preproc_root, flag_tsv=None, stem="piece") -> dict:
    """Step B: final axis from both walls (Surface_0 + Surface_1), trimmed.

    Writes the position-first axis file and, when flag_tsv is given,
    appends one advisory appendage-flag row to it.
    """
    C0, n_dup_s0 = _load_surface_cloud(surf0_xyz)
    C1, n_dup_s1 = _load_surface_cloud(surf1_xyz)
    if C0.shape[1] == 0 or C1.shape[1] == 0:
        raise ValueError("both surface walls must be non-empty")
    potsac, io_axes = _import_sfs_axes(sfs_preproc_root)
    vt = _validate_vt(potsac.run_potsac_union(
        C0, C1, seeds=range(10), step=10, max_candidates=6,
        normalized=True, line_rule=True, base_orient=True, tri_select=True,
        appendage_trim=True))
    _write_axes_file(out_axis_xyz, io_axes, vt)
    flagged = None
    reasons = ""
    if flag_tsv:
        appendage = importlib.import_module("sfs_axes.appendage")
        flag = appendage.assess_standalone_appendage(C0, C1, vt)
        fb, reasons, l2, thick, wrap, med_res, spread = _flag_fields(flag)
        flagged = bool(fb)
        flag_path = str(flag_tsv)
        parent = os.path.dirname(os.path.abspath(flag_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        need_header = (not os.path.isfile(flag_path)
                       or os.path.getsize(flag_path) == 0)
        row = "\t".join([str(stem), str(bool(flagged)), reasons,
                         repr(float(l2)), repr(float(thick)),
                         repr(float(wrap)), repr(float(med_res)),
                         repr(float(spread))]) + "\n"
        with open(flag_path, "a", encoding="utf-8", newline="\n") as handle:
            if need_header:
                handle.write(_FLAG_HEADER)
            handle.write(row)
    return {"ok": True, "n_lines": int(vt.shape[1]),
            "n_s0": int(C0.shape[1]), "n_s1": int(C1.shape[1]),
            "n_dup_s0": int(n_dup_s0), "n_dup_s1": int(n_dup_s1),
            "flagged": flagged, "reasons": reasons}


def _int_token(tok):
    return int(float(tok))


def read_bl0_post_dedup(pcd_path, floor=50) -> dict:
    """Reproduce BreakLine::ReadPCDFileWithInfo post-read Bl0 contents.

    Headered files (second non-empty line starts with '#') follow the
    C++ path exactly: segment rows, totalSegments + 12 stripped header
    lines, then the cyclic consecutive-duplicate filter keeping index i
    iff the next point (wrapping to the first) differs from point i.
    Other files take the standard-PCD fallback: rows after the first DATA
    line, normals defaulting to (0, 0, 1), no dedup, one segment.
    """
    with open(str(pcd_path), "r", encoding="utf-8", errors="replace") as handle:
        raw_lines = handle.read().splitlines()
    lines = [ln.strip() for ln in raw_lines if ln.strip() != ""]
    empty_pts = np.empty((0, 3), dtype=float)
    if len(lines) >= 2:
        head = lines[1].split()
        if head and head[0] == "#":
            if len(head) < 4:
                raise ValueError("invalid breakline header line: %r" % lines[1])
            total_segments = _int_token(head[1])
            _total_pts = _int_token(head[2])
            _info_index = _int_token(head[3])
            segments = []
            for s in range(total_segments):
                idx = 2 + s
                if idx >= len(lines):
                    break
                toks = lines[idx].split()
                try:
                    if len(toks) >= 4:
                        seg = [_int_token(toks[1]), _int_token(toks[2]),
                               _int_token(toks[3])]
                    elif len(toks) == 3:
                        seg = [_int_token(toks[0]), _int_token(toks[1]),
                               _int_token(toks[2])]
                    else:
                        continue
                except ValueError:
                    continue
                segments.append(seg)
            point_rows = []
            for line in lines[total_segments + 12:]:
                toks = line.split()
                if len(toks) < 6:
                    continue
                try:
                    point_rows.append([float(t) for t in toks[:6]])
                except ValueError:
                    continue
            raw_n = len(point_rows)
            if raw_n:
                arr = np.asarray(point_rows, dtype=float)
                pts = arr[:, :3]
                nrms = arr[:, 3:6]
                nxt = np.roll(pts, -1, axis=0)
                keep = np.linalg.norm(nxt - pts, axis=1) > 0.0
                pts = pts[keep]
                nrms = nrms[keep]
            else:
                pts = empty_pts.copy()
                nrms = empty_pts.copy()
            valid_segments = (
                total_segments > 0
                and len(segments) == total_segments
                and all(1 <= s[0] <= s[1] <= raw_n for s in segments)
            )
            return {"format": "headered", "raw_points": int(raw_n),
                    "post_dedup_points": int(len(pts)),
                    "admitted": bool(len(pts) >= floor),
                    "points": np.ascontiguousarray(pts, dtype=float),
                    "normals": np.ascontiguousarray(nrms, dtype=float),
                    "segments": segments,
                    "valid_segments": bool(valid_segments)}
    data_idx = _find_data_line(lines)
    if data_idx is None:
        return {"format": "standard", "raw_points": 0, "post_dedup_points": 0,
                "admitted": False, "points": empty_pts.copy(),
                "normals": empty_pts.copy(), "segments": [[1, 0, 0]],
                "valid_segments": False}
    pts_list = []
    nrms_list = []
    for line in lines[data_idx + 1:]:
        toks = line.split()
        if len(toks) < 3:
            continue
        try:
            xyz = [float(toks[0]), float(toks[1]), float(toks[2])]
            if len(toks) >= 6:
                nrm = [float(toks[3]), float(toks[4]), float(toks[5])]
            else:
                nrm = [0.0, 0.0, 1.0]
        except ValueError:
            continue
        pts_list.append(xyz)
        nrms_list.append(nrm)
    m = len(pts_list)
    pts = (np.asarray(pts_list, dtype=float) if m
           else empty_pts.copy())
    nrms = (np.asarray(nrms_list, dtype=float) if m
            else empty_pts.copy())
    return {"format": "standard", "raw_points": int(m),
            "post_dedup_points": int(m), "admitted": bool(m >= floor),
            "points": np.ascontiguousarray(pts, dtype=float),
            "normals": np.ascontiguousarray(nrms, dtype=float),
            "segments": [[1, int(m), 0]], "valid_segments": bool(m > 0)}


def _load_gt_matrix(entry):
    """4x4 ground-truth transform from a _T.txt path or an array-like."""
    if isinstance(entry, (str, os.PathLike)):
        arr = np.loadtxt(str(entry), dtype=float)
    else:
        arr = np.asarray(entry, dtype=float)
    arr = np.asarray(arr, dtype=float)
    if arr.shape != (4, 4):
        raise ValueError("GT transform must be 4x4, got shape %r"
                         % (arr.shape,))
    if not np.all(np.isfinite(arr)):
        raise ValueError("GT transform has non-finite values")
    return arr


def _try_gt_matrix(entry):
    if entry is None:
        return None
    try:
        return _load_gt_matrix(entry)
    except Exception:
        return None


def _load_surface_points(path):
    """Surface XYZ points (n, 3) from an ASCII file, or None if unusable."""
    if path is None:
        return None
    try:
        path_str = str(path)
        if not os.path.isfile(path_str):
            return None
        rows = []
        with open(path_str, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                s = line.strip()
                if not s or s.startswith("#") or s.startswith("//"):
                    continue
                toks = s.split()
                if len(toks) < 3:
                    continue
                try:
                    rows.append([float(toks[0]), float(toks[1]), float(toks[2])])
                except ValueError:
                    continue
        if not rows:
            return None
        arr = np.asarray(rows, dtype=float)
        arr = arr[np.all(np.isfinite(arr), axis=1)]
        return arr if len(arr) else None
    except Exception:
        return None


def _apply_rt(pts, T):
    return (T[:3, :3] @ pts.T).T + T[:3, 3]


def _same_face_one(src_same, dst_same, dst_other, tol):
    """Median NN distance to the same wall <= to the opposite wall."""
    union = np.vstack([dst_same, dst_other])
    dmin, _ = cKDTree(union).query(src_same)
    near = src_same[dmin <= tol]
    if len(near) == 0:
        near = src_same
    d_same, _ = cKDTree(dst_same).query(near)
    d_other, _ = cKDTree(dst_other).query(near)
    return bool(float(np.median(d_same)) <= float(np.median(d_other)))


def probe_breakage_gt_pose(bl0_paths, surf0_paths, surf1_paths, gt_t_paths,
                           contact_matrix, floor=50, seam_tol_mm=2.0,
                           normal_cos_min=0.5) -> dict:
    """Diagnostic GT-pose breakline probe (never feeds preprocessing).

    Reads each Bl0 through the assembler's post-dedup reader, poses points
    and normals by GT, and for every admitted true-contact pair reports
    bidirectional seam agreement (2 mm) with normal agreement, plus a
    same-face inner/outer agreement check when surfaces are available.
    Missing or below-floor breaklines simply yield admitted=False.
    """
    bl0_paths = list(bl0_paths) if bl0_paths is not None else []
    n = len(bl0_paths)
    surf0_paths = list(surf0_paths) if surf0_paths is not None else []
    surf1_paths = list(surf1_paths) if surf1_paths is not None else []
    gt_t_paths = list(gt_t_paths) if gt_t_paths is not None else []

    def at(seq, i):
        return seq[i] if i < len(seq) else None

    def contact(i, j):
        try:
            return bool(contact_matrix[i][j] == 1)
        except Exception:
            return False

    sherds = []
    post_counts = []
    valid_vals = []
    for i in range(n):
        post = 0
        valid = None
        pts = np.empty((0, 3), dtype=float)
        nrms = np.empty((0, 3), dtype=float)
        read_ok = False
        bl0 = at(bl0_paths, i)
        if bl0 is not None and os.path.isfile(str(bl0)):
            try:
                rec = read_bl0_post_dedup(str(bl0), floor=floor)
                post = int(rec["post_dedup_points"])
                valid = bool(rec["valid_segments"])
                pts = np.asarray(rec["points"], dtype=float)
                nrms = np.asarray(rec["normals"], dtype=float)
                read_ok = True
                valid_vals.append(valid)
            except Exception:
                post = 0
                read_ok = False
        post_counts.append(int(post))
        gt = _try_gt_matrix(at(gt_t_paths, i))
        admitted = bool(read_ok and post >= floor and gt is not None)
        entry = {"admitted": admitted, "gt": gt,
                 "points": np.empty((0, 3), dtype=float),
                 "normals": np.empty((0, 3), dtype=float),
                 "surf0": None, "surf1": None}
        if gt is not None:
            if len(pts):
                entry["points"] = _apply_rt(pts, gt)
                entry["normals"] = (gt[:3, :3] @ nrms.T).T if len(nrms) else nrms
            s0 = _load_surface_points(at(surf0_paths, i))
            s1 = _load_surface_points(at(surf1_paths, i))
            entry["surf0"] = _apply_rt(s0, gt) if s0 is not None else None
            entry["surf1"] = _apply_rt(s1, gt) if s1 is not None else None
        sherds.append(entry)

    total_pairs = 0
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            if not contact(i, j):
                continue
            total_pairs += 1
            si = sherds[i]
            sj = sherds[j]
            if not (si["admitted"] and sj["admitted"]):
                continue
            pi = si["points"]
            pj = sj["points"]
            ni = si["normals"]
            nj = sj["normals"]
            d_ij, idx_ij = cKDTree(pj).query(pi)
            d_ji, idx_ji = cKDTree(pi).query(pj)
            within_i = d_ij <= seam_tol_mm
            within_j = d_ji <= seam_tol_mm
            seam_frac = float((np.sum(within_i) + np.sum(within_j))
                              / float(len(pi) + len(pj)))
            dots = []
            if np.any(within_i) and len(ni) == len(pi) and len(nj) == len(pj):
                dots.append(np.sum(ni[within_i] * nj[idx_ij[within_i]], axis=1))
            if np.any(within_j) and len(nj) == len(pj) and len(ni) == len(pi):
                dots.append(np.sum(nj[within_j] * ni[idx_ji[within_j]], axis=1))
            if dots:
                pooled = np.concatenate(dots)
                abs_frac = float(np.mean(np.abs(pooled) >= normal_cos_min))
                signed_frac = float(np.mean(pooled >= normal_cos_min))
            else:
                abs_frac = 0.0
                signed_frac = 0.0
            passed = bool(seam_frac > 0.0 and abs_frac >= 0.5)
            dirs = []
            tol3 = 3.0 * float(seam_tol_mm)
            if (si["surf0"] is not None and sj["surf0"] is not None
                    and sj["surf1"] is not None and len(sj["surf0"])
                    and len(sj["surf1"])):
                dirs.append(_same_face_one(si["surf0"], sj["surf0"],
                                           sj["surf1"], tol3))
            if (sj["surf0"] is not None and si["surf0"] is not None
                    and si["surf1"] is not None and len(si["surf0"])
                    and len(si["surf1"])):
                dirs.append(_same_face_one(sj["surf0"], si["surf0"],
                                           si["surf1"], tol3))
            same_face_ok = bool(all(dirs)) if dirs else None
            pairs.append({"i": int(i), "j": int(j),
                          "seam_2mm_frac": float(seam_frac),
                          "normal_abs_agree_frac": float(abs_frac),
                          "normal_signed_agree_frac": float(signed_frac),
                          "same_face_ok": same_face_ok,
                          "pass": passed, "passed": passed})
    tested = len(pairs)
    n_pass = sum(1 for p in pairs if p["pass"])
    same_vals = [p["same_face_ok"] for p in pairs
                 if p["same_face_ok"] is not None]
    return {
        "n_sherds": int(n),
        "n_admitted": int(sum(1 for s in sherds if s["admitted"])),
        "post_dedup_counts": [int(x) for x in post_counts],
        "valid_segments_all": bool(valid_vals and all(valid_vals)),
        "contact_pairs_total": int(total_pairs),
        "contact_pairs_tested": int(tested),
        "seam_2mm_pass_rate": float(n_pass / tested) if tested else 0.0,
        "normal_agree_rate": (float(np.mean([p["normal_abs_agree_frac"]
                                              for p in pairs]))
                              if pairs else 0.0),
        "same_face_agree_rate": (float(np.mean([1.0 if v else 0.0
                                                 for v in same_vals]))
                                 if same_vals else 0.0),
        "pairs": pairs,
    }


def _as_int_keyed(transforms):
    out = {}
    if not transforms:
        return out
    for key, mat in dict(transforms).items():
        try:
            slot = int(key)
        except (TypeError, ValueError):
            continue
        try:
            arr = np.asarray(mat, dtype=float)
        except (TypeError, ValueError):
            continue
        if arr.shape == (4, 4) and np.all(np.isfinite(arr)):
            out[slot] = arr
    return out


def _cluster_field(row, names, default=None):
    if isinstance(row, dict):
        for name in names:
            if name in row and row[name] is not None:
                return row[name]
        return default
    return default


def _truthy(value, default=True):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "y", "t")
    return bool(value)


def _inv4(mat):
    try:
        return np.linalg.inv(np.asarray(mat, dtype=float))
    except np.linalg.LinAlgError:
        return np.linalg.pinv(np.asarray(mat, dtype=float))


def score_assembly(meshes_posed, gt_t_list, contact_matrix, run_outputs,
                   nominal_L=None, n_sample_per_sherd=1024, seed=0) -> dict:
    """Dual readout for one assembly run (workspace + paper criteria).

    meshes_posed / gt_t_list are per-slot sequences (OBJ paths or
    (vertices, faces) tuples; gt entries are 4x4 matrices or _T.txt
    paths).  run_outputs matches barone_manifest_helper.parse_run_outputs:
    state, n_shards, clusters (rows with cluster_id / slot /
    graph_score / admitted keys) and transforms (slot -> predicted
    4x4 pose).  The largest cluster (by member count, then
    graph_score, then lowest cluster id) is rigidly aligned so its
    largest-area member sits at its ground-truth pose; every other
    sherd is reported unseated against the full denominator.
    """
    if isinstance(run_outputs, dict):
        state = run_outputs.get("state", "ok")
        clusters = run_outputs.get("clusters") or []
        transforms = run_outputs.get("transforms") or {}
    else:
        state = "ok"
        clusters = []
        transforms = {}
    meshes = meshes_posed
    gt_transforms = gt_t_list
    n_samples = n_sample_per_sherd
    meshes_list = list(meshes) if meshes is not None else []
    n = len(meshes_list)
    gt_list = []
    for i in range(n):
        entry = None
        if gt_transforms is not None and i < len(gt_transforms):
            entry = gt_transforms[i]
        gt_list.append(_try_gt_matrix(entry))
    verts_faces = []
    for i in range(n):
        try:
            verts_faces.append(_mesh_arrays(meshes_list[i]))
        except Exception:
            verts_faces.append((np.empty((0, 3)), np.empty((0, 3), dtype=int)))
    if nominal_L is not None:
        unit = float(nominal_L)
    else:
        lo = None
        hi = None
        for i in range(n):
            verts, _faces = verts_faces[i]
            if gt_list[i] is None or len(verts) == 0:
                continue
            posed = _apply_rt(np.asarray(verts, dtype=float), gt_list[i])
            mn = posed.min(axis=0)
            mx = posed.max(axis=0)
            lo = mn if lo is None else np.minimum(lo, mn)
            hi = mx if hi is None else np.maximum(hi, mx)
        if lo is None:
            unit = 1.0
        else:
            unit = float(np.max(hi - lo))
            if not np.isfinite(unit) or unit <= 0:
                unit = 1.0
    seat_bar = SEAT_PCT / 100.0 * unit

    contact = {}
    total_ref_edges = 0
    if contact_matrix is not None:
        for i in range(n):
            for j in range(i + 1, n):
                try:
                    on = bool(contact_matrix[i][j] == 1)
                except Exception:
                    on = False
                contact[(i, j)] = on
                if on:
                    total_ref_edges += 1

    cid_of = {}
    admitted_of = {}
    graph_of = {}
    groups = {}
    for row in (clusters or []):
        slot_raw = _cluster_field(row, ("slot", "sherd", "shard", "slot_id"))
        if slot_raw is None:
            continue
        try:
            slot = int(slot_raw)
        except (TypeError, ValueError):
            continue
        try:
            cid = int(float(_cluster_field(row, ("cluster_id", "cid"), -1)))
        except (TypeError, ValueError):
            cid = -1
        gs_raw = _cluster_field(row, ("graph_score", "score"), 0.0)
        try:
            gs = float(gs_raw)
        except (TypeError, ValueError):
            gs = 0.0
        cid_of[slot] = cid
        admitted_of[slot] = _truthy(_cluster_field(row, ("admitted",), True))
        graph_of[slot] = gs
        if cid >= 0:
            groups.setdefault(cid, []).append(slot)

    trans = _as_int_keyed(transforms)
    edge_list = sorted(k for k, on in contact.items() if on)
    no_state = (str(state) != "ok") or not any(c >= 0 for c in cid_of.values())

    def blank_per_sherd(slot):
        return {"slot": int(slot), "status": "dropped",
                "cluster_id": int(cid_of.get(slot, -1)),
                "cd": None, "chamfer": None, "home_pct": None,
                "point_pct": None, "turn_deg": None,
                "own_place": False, "oriented_90": False,
                "oriented_30": False}

    def blank_edges():
        out = []
        for (i, j) in edge_list:
            same = bool(cid_of.get(i, -1) >= 0
                        and cid_of.get(i, -1) == cid_of.get(j, -2))
            out.append({"i": int(i), "j": int(j), "same_cluster": same,
                        "rot_deg": None, "trans_mm": None,
                        "trans_pct_L": None, "paper_pass": False,
                        "strict_pass": False, "passed": False})
        return out

    base = {"n_sherds": int(n), "anchor_slot": -1, "largest_cluster_id": -1,
            "largest_cluster_size": 0, "n_clusters": 0, "own_place": 0,
            "oriented_90": 0, "oriented_30": 0, "swap_allowed": 0,
            "paper_sherds": 0, "paper_edges": 0, "strict_edges": 0,
            "total_ref_edges": int(total_ref_edges),
            "unit_mm": float(unit), "seat_bar_mm": float(seat_bar)}
    if no_state:
        base.update({"per_sherd": [blank_per_sherd(s) for s in range(n)],
                     "per_edge": blank_edges()})
        return base

    cand = []
    for cid, members in groups.items():
        present = [s for s in members if s in trans]
        if not present:
            continue
        best_gs = max(graph_of.get(s, 0.0) for s in present)
        cand.append(((len(present), best_gs, -cid), cid, present))
    if not cand:
        base.update({"per_sherd": [blank_per_sherd(s) for s in range(n)],
                     "per_edge": blank_edges()})
        return base
    cand.sort(key=lambda item: item[0])
    _key, largest_id, largest_members = cand[-1]
    largest_set = set(int(s) for s in largest_members if int(s) in trans)

    def mesh_area(slot):
        verts, faces = verts_faces[slot]
        if len(verts) == 0 or len(faces) == 0:
            return 0.0
        return float(np.sum(_triangle_areas(
            np.asarray(verts, dtype=float), np.asarray(faces, dtype=int))))

    anchor = min(largest_set, key=lambda s: (-mesh_area(s), s)) if largest_set else -1
    align = None
    if anchor >= 0 and gt_list[anchor] is not None:
        align = gt_list[anchor] @ _inv4(trans[anchor])

    sampled = []
    for slot in range(n):
        verts, faces = verts_faces[slot]
        if len(verts) == 0:
            sampled.append(np.empty((0, 3)))
            continue
        rng = np.random.default_rng(int(seed) * 1000003 + slot)
        try:
            sampled.append(_sample_mesh_points(
                np.asarray(verts, dtype=float),
                np.asarray(faces, dtype=int), int(n_samples), rng))
        except Exception:
            sampled.append(np.asarray(verts, dtype=float)[:int(n_samples)])

    pts_gt = []
    for slot in range(n):
        if gt_list[slot] is None or len(sampled[slot]) == 0:
            pts_gt.append(np.empty((0, 3)))
        else:
            pts_gt.append(_apply_rt(sampled[slot], gt_list[slot]))

    def chamfer(a_pts, b_pts):
        a = np.asarray(a_pts, dtype=float) / unit
        b = np.asarray(b_pts, dtype=float) / unit
        if len(a) == 0 or len(b) == 0:
            return None
        d_ab, _ = cKDTree(b).query(a)
        d_ba, _ = cKDTree(a).query(b)
        return float(float(np.mean(d_ab ** 2)) + float(np.mean(d_ba ** 2)))

    aligned_T = {}
    if align is not None:
        for slot in largest_set:
            aligned_T[slot] = align @ trans[slot]

    cd_lc = {}
    for a in sorted(largest_set):
        for b in sorted(largest_set):
            if b not in aligned_T or len(pts_gt[a]) == 0:
                continue
            pred_b = _apply_rt(sampled[b], aligned_T[b])
            val = chamfer(pts_gt[a], pred_b)
            if val is not None:
                cd_lc[(a, b)] = float(val)

    per_sherd = []
    n_own = 0
    n_o90 = 0
    n_o30 = 0
    for slot in range(n):
        entry = blank_per_sherd(slot)
        if slot not in cid_of or not admitted_of.get(slot, True):
            entry["status"] = "dropped"
        elif cid_of.get(slot, -1) >= 0 and cid_of.get(slot, -1) != largest_id:
            entry["status"] = "other_cluster"
        elif cid_of.get(slot, -1) < 0:
            entry["status"] = "unclustered"
        elif slot not in aligned_T or gt_list[slot] is None:
            entry["status"] = "dropped"
        else:
            cd = cd_lc.get((slot, slot))
            pred = _apply_rt(sampled[slot], aligned_T[slot])
            if len(pts_gt[slot]) and len(pred):
                point_pct = float(100.0 * float(np.median(
                    np.linalg.norm(pts_gt[slot] - pred, axis=1))) / unit)
            else:
                point_pct = None
            rel = aligned_T[slot] @ _inv4(gt_list[slot])
            turn = float(_rotation_angle_deg(rel[:3, :3]))
            own = bool(cd is not None and cd < TAU)
            o90 = bool(own and point_pct is not None
                       and point_pct < SEAT_PCT and turn < TURN_LIMIT_DEG)
            o30 = bool(own and point_pct is not None
                       and point_pct < SEAT_PCT and turn < STRICT_TURN_DEG)
            entry.update({
                "status": "own" if own else "off",
                "cd": (float(cd) if cd is not None else None),
                "chamfer": (float(cd) if cd is not None else None),
                "home_pct": (float(100.0 * math.sqrt(max(cd, 0.0) / 2.0))
                             if cd is not None else None),
                "point_pct": point_pct, "turn_deg": turn,
                "own_place": own, "oriented_90": o90, "oriented_30": o30})
            if own:
                n_own += 1
            if o90:
                n_o90 += 1
            if o30:
                n_o30 += 1
        per_sherd.append(entry)

    swap_allowed = 0
    members_sorted = sorted(largest_set)
    if members_sorted and all((a, b) in cd_lc
                               for a in members_sorted
                               for b in members_sorted):
        cost = np.array([[cd_lc[(a, b)] for b in members_sorted]
                         for a in members_sorted], dtype=float)
        rows_ind, cols_ind = linear_sum_assignment(
            (cost >= TAU).astype(float))
        swap_allowed = int(sum(1 for r, c in zip(rows_ind, cols_ind)
                               if cost[r, c] < TAU))

    per_edge = []
    paper_count = 0
    strict_count = 0
    paper_set = set()
    for (i, j) in edge_list:
        same = bool(cid_of.get(i, -1) >= 0
                    and cid_of.get(i, -1) == cid_of.get(j, -2))
        rot = None
        trans_mm = None
        trans_pct = None
        paper_pass = False
        strict_pass = False
        if (same and i in trans and j in trans
                and gt_list[i] is not None and gt_list[j] is not None):
            gt_rel = _inv4(gt_list[i]) @ gt_list[j]
            t_rel = _inv4(trans[i]) @ trans[j]
            delta = gt_rel @ _inv4(t_rel)
            rot = float(_rotation_angle_deg(delta[:3, :3]))
            trans_mm = float(np.linalg.norm(delta[:3, 3]))
            trans_pct = float(100.0 * trans_mm / unit) if unit else None
            paper_pass = bool(rot <= 20.0 and trans_mm <= 0.20 * unit)
            strict_pass = bool(rot <= 5.0 and trans_mm <= 0.04 * unit)
        if paper_pass:
            paper_count += 1
            paper_set.add(i)
            paper_set.add(j)
        if strict_pass:
            strict_count += 1
        per_edge.append({"i": int(i), "j": int(j), "same_cluster": same,
                         "rot_deg": rot, "trans_mm": trans_mm,
                         "trans_pct_L": trans_pct,
                         "paper_pass": paper_pass,
                         "strict_pass": strict_pass,
                         "passed": passed_alias(paper_pass)})

    base.update({
        "anchor_slot": int(anchor), "largest_cluster_id": int(largest_id),
        "largest_cluster_size": int(len(largest_members)),
        "n_clusters": int(len(groups)), "own_place": int(n_own),
        "oriented_90": int(n_o90), "oriented_30": int(n_o30),
        "swap_allowed": int(swap_allowed),
        "paper_sherds": int(len(paper_set)),
        "paper_edges": int(paper_count), "strict_edges": int(strict_count),
        "per_sherd": per_sherd, "per_edge": per_edge})
    return base


def passed_alias(flag):
    return bool(flag)


def select_best_repeat(scores) -> dict:
    """Best-of-N by (oriented_90, oriented_30, own_place, paper_edges)."""
    lst = list(scores) if scores is not None else []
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
    best = lst[best_index]
    return {"best_index": int(best_index), "best_score": best,
            "n_repeats": int(len(lst)),
            "n_reaching_best_oriented_90": int(
                sum(1 for s in lst
                    if int(s.get("oriented_90", 0) or 0) == best_key[0])),
            "n_reaching_best_own": int(
                sum(1 for s in lst
                    if int(s.get("own_place", 0) or 0) == best_key[2]))}


def render_assembly_plate(meshes_posed, gt_t_list, run_outputs, score_dict=None,
                          title_prefix="", out_png=None, n_max_verts=20000) -> str:
    """3 views x 3 rows plate: predicted, ground truth, aligned largest."""
    if isinstance(run_outputs, dict):
        clusters = run_outputs.get("clusters") or []
        transforms = run_outputs.get("transforms") or {}
        state = run_outputs.get("state", "ok")
    else:
        clusters = []
        transforms = {}
        state = "ok"
    meshes = meshes_posed
    gt_transforms = gt_t_list
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    meshes_list = list(meshes) if meshes is not None else []
    n = len(meshes_list)
    trans = _as_int_keyed(transforms)
    gt_list = []
    for i in range(n):
        entry = gt_transforms[i] if (gt_transforms is not None
                                     and i < len(gt_transforms)) else None
        gt_list.append(_try_gt_matrix(entry))
    verts_list = []
    for i in range(n):
        try:
            verts, _faces = _mesh_arrays(meshes_list[i])
            verts_list.append(np.asarray(verts, dtype=float))
        except Exception:
            verts_list.append(np.empty((0, 3)))

    if score_dict is None:
        zeros = [[0] * n for _ in range(n)] if n else []
        score_dict = score_assembly(meshes_list, gt_list, zeros,
                                    {"state": state,
                                     "clusters": clusters or [],
                                     "transforms": trans})
    n_sherds = int(score_dict.get("n_sherds", n) or n)
    unit = float(score_dict.get("unit_mm") or 1.0)
    anchor = int(score_dict.get("anchor_slot", -1))
    largest_id = int(score_dict.get("largest_cluster_id", -1))
    has_state = str(state) == "ok" and anchor >= 0 and largest_id >= 0

    align = None
    largest_members = []
    if has_state and gt_list[anchor] is not None and anchor in trans:
        align = gt_list[anchor] @ _inv4(trans[anchor])
        cid_of = {}
        for row in (clusters or []):
            s_raw = _cluster_field(row, ("slot", "sherd", "shard", "slot_id"))
            c_raw = _cluster_field(row, ("cluster_id", "cid"), -1)
            if s_raw is None:
                continue
            try:
                cid_of[int(s_raw)] = int(float(c_raw))
            except (TypeError, ValueError):
                continue
        largest_members = [s for s in range(n)
                           if cid_of.get(s, -1) == largest_id and s in trans]

    rows = []
    posed_row = []
    gt_row = []
    aligned_row = []
    for slot in range(n):
        verts = verts_list[slot]
        if len(verts) == 0:
            posed_row.append(np.empty((0, 3)))
            gt_row.append(np.empty((0, 3)))
            aligned_row.append(np.empty((0, 3)))
            continue
        posed_row.append(verts)
        gt_row.append(_apply_rt(verts, gt_list[slot])
                      if gt_list[slot] is not None
                      else np.empty((0, 3)))
        if align is not None and slot in largest_members:
            aligned_row.append(_apply_rt(verts, align @ trans[slot]))
        else:
            aligned_row.append(np.empty((0, 3)))
    rows = [posed_row, gt_row, aligned_row]
    row_labels = ["Scrambled input", "Ground truth",
                  "Largest cluster aligned via anchor"]
    views = [(0, 1, "X", "Y"), (0, 2, "X", "Z"), (1, 2, "Y", "Z")]

    def subsample(arr):
        if len(arr) <= int(n_max_verts):
            return arr
        step = int(math.ceil(len(arr) / float(n_max_verts)))
        return arr[::step]

    fig, axes = plt.subplots(3, 3, figsize=(12, 12))
    for r in range(3):
        for c in range(3):
            ax = axes[r][c]
            ax.set_title("%s \u00b7 %s%s" % (row_labels[r], views[c][2],
                                            views[c][3]), fontsize=9)
            pts_all = [p for p in rows[r] if len(p)]
            if r == 2 and not has_state:
                ax.text(0.5, 0.5, "NO ASSEMBLY STATE", ha="center",
                        va="center", fontsize=13, transform=ax.transAxes)
                ax.axis("off")
                continue
            if not pts_all:
                ax.text(0.5, 0.5, "no geometry", ha="center", va="center",
                        transform=ax.transAxes)
                ax.axis("off")
            else:
                joined = np.vstack(pts_all)
                i0, i1 = views[c][0], views[c][1]
                xs = []
                ys = []
                for p in pts_all:
                    sub = subsample(p)
                    xs.append(sub[:, i0])
                    ys.append(sub[:, i1])
                xs = np.concatenate(xs)
                ys = np.concatenate(ys)
                ax.scatter(xs, ys, s=1, linewidths=0)
                span_x = float(np.max(xs) - np.min(xs)) or 1.0
                span_y = float(np.max(ys) - np.min(ys)) or 1.0
                pad_x = 0.05 * span_x
                pad_y = 0.05 * span_y
                x0 = float(np.min(xs)) - pad_x
                x1 = float(np.max(xs)) + pad_x
                y0 = float(np.min(ys)) - pad_y
                y1 = float(np.max(ys)) + pad_y
                ax.set_xlim(x0, x1)
                ax.set_ylim(y0, y1)
                ax.set_xlabel(views[c][2])
                ax.set_ylabel(views[c][3])
                bar = 20.0
                by = y0 + 0.04 * (y1 - y0)
                ax.plot([x0 + 0.03 * (x1 - x0), x0 + 0.03 * (x1 - x0) + bar],
                        [by, by], color="black", linewidth=3, clip_on=False)
                ax.text(x0 + 0.03 * (x1 - x0), by + 0.03 * (y1 - y0),
                        "20 mm", fontsize=8, clip_on=False)
            ax.set_aspect("equal", adjustable="box")
    sup = ("%sRight way round 90\u00b0/30\u00b0: %d/%d (%d/%d) | "
           "Own place: %d/%d | Paper joins: %d/%d | Largest cluster: %d/%d"
           % (str(title_prefix),
              int(score_dict.get("oriented_90", 0)), n_sherds,
              int(score_dict.get("oriented_30", 0)), n_sherds,
              int(score_dict.get("own_place", 0)), n_sherds,
              int(score_dict.get("paper_edges", 0)),
              int(score_dict.get("total_ref_edges", 0)),
              int(score_dict.get("largest_cluster_size", 0)), n_sherds))
    fig.suptitle(sup, fontsize=13, y=0.98)
    fig.text(0.5, 0.945,
             "Nominal test scale: L = %g mm (not museum mm)" % unit,
             ha="center", fontsize=11)
    fig.text(0.5, 0.015,
             "Row 3 aligns the largest cluster rigidly via its anchor "
             "sherd (the only place known exactly); all other sherds "
             "stay unseated against the full denominator.",
             ha="center", fontsize=9)
    fig.subplots_adjust(left=0.06, right=0.98, top=0.90, bottom=0.05,
                        hspace=0.35, wspace=0.25)
    out_str = str(out_png)
    parent = os.path.dirname(os.path.abspath(out_str))
    if parent:
        os.makedirs(parent, exist_ok=True)
    fig.savefig(out_str, dpi=180)
    plt.close(fig)
    return out_str


def _load_helper_module():
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(os.path.dirname(here), "tools",
                        "barone_manifest_helper.py")
    if not os.path.isfile(cand):
        return None
    try:
        spec = importlib.util.spec_from_file_location(
            "barone_manifest_helper", cand)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def _parse_contact_matrix(path, n_expected=None):
    with open(str(path), "r", encoding="utf-8", errors="replace") as handle:
        rows = []
        for line in handle:
            toks = line.strip().split()
            if not toks:
                continue
            try:
                rows.append([float(t) for t in toks])
            except ValueError:
                continue
    if not rows:
        return []
    first = rows[0]
    if len(first) == 1 and len(rows) > 1 and float(first[0]).is_integer():
        head_n = int(first[0])
        body = rows[1:]
        if len(body) == head_n and all(len(r) == head_n for r in body):
            return [[int(round(v)) for v in r] for r in body]
    if all(len(r) == len(rows) for r in rows):
        return [[int(round(v)) for v in r] for r in rows]
    if all(len(r) == 2 for r in rows):
        n = int(n_expected or 0)
        mx = -1
        for a, b in rows:
            mx = max(mx, int(a), int(b))
        n = max(n, mx + 1)
        mat = [[0] * n for _ in range(n)]
        for a, b in rows:
            ia, ib = int(a), int(b)
            if 0 <= ia < n and 0 <= ib < n:
                mat[ia][ib] = 1
                mat[ib][ia] = 1
        return mat
    return [[1 if v else 0 for v in r] for r in rows]


def _parse_manifest(path):
    shards = []
    gt_graph = None
    floor = 50
    with open(str(path), "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            s = line.rstrip("\n")
            if s.startswith("SHARD\t") or s.startswith("SHARD "):
                fields = s.split("\t") if "\t" in s else s.split()
                if len(fields) >= 12 and fields[0] == "SHARD":
                    shards.append({
                        "slot": int(float(fields[1])), "uuid": fields[2],
                        "eligible": fields[3], "reason": fields[4],
                        "breakline_pcd": fields[5], "mesh_obj": fields[6],
                        "axis_xyz": fields[7], "surface_in": fields[8],
                        "surface_out": fields[9], "surface_fr": fields[10],
                        "gt_t": fields[11]})
            elif s.startswith("GT_GRAPH"):
                rest = s[len("GT_GRAPH"):].strip(" \t")
                gt_graph = rest or None
                if gt_graph == "NONE":
                    gt_graph = None
            elif s.startswith("FLOOR"):
                rest = s[len("FLOOR"):].strip(" \t")
                try:
                    floor = int(float(rest))
                except (TypeError, ValueError):
                    pass
    shards.sort(key=lambda d: d["slot"])
    return {"shards": shards, "gt_graph": gt_graph, "floor": floor}


def _fallback_parse_run_outputs(run_dir):
    run_dir = str(run_dir)
    state = "no_state"
    status_path = os.path.join(run_dir, "status.txt")
    if os.path.isfile(status_path):
        with open(status_path, "r", encoding="utf-8",
                  errors="replace") as handle:
            toks = handle.read().strip().split()
        if toks:
            state = toks[0]
    clusters = []
    clusters_path = os.path.join(run_dir, "clusters.tsv")
    if os.path.isfile(clusters_path):
        with open(clusters_path, "r", encoding="utf-8",
                  errors="replace", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            for row in reader:
                clusters.append(dict(row))
    transforms = {}
    for row in clusters:
        tname = row.get("transform_file") or ""
        if not tname or tname == "NONE":
            continue
        cands = [os.path.join(run_dir, "transforms", tname),
                 os.path.join(run_dir, tname),
                 os.path.join(run_dir, "transforms",
                              os.path.basename(tname))]
        mat = None
        for cand in cands:
            if os.path.isfile(cand):
                try:
                    arr = np.loadtxt(cand, dtype=float)
                except Exception:
                    continue
                if arr.shape == (4, 4):
                    mat = arr
                elif arr.shape == (3, 4):
                    mat = np.vstack([arr, [0.0, 0.0, 0.0, 1.0]])
                elif arr.size == 12:
                    mat = np.vstack([arr.reshape(3, 4),
                                     [0.0, 0.0, 0.0, 1.0]])
                elif arr.size == 16:
                    mat = arr.reshape(4, 4)
                if mat is not None:
                    break
        slot_raw = row.get("slot")
        if mat is not None and slot_raw is not None:
            try:
                transforms[int(slot_raw)] = mat
            except (TypeError, ValueError):
                pass
    return {"state": state, "clusters": clusters, "transforms": transforms}


def _trailing_int(name):
    m = re.search(r"(\d+)", os.path.basename(str(name)))
    return int(m.group(1)) if m else 0


def _resolve_run_inputs(args):
    meshes = []
    gts = []
    contact = None
    clusters = []
    transforms = {}
    state = "no_state"
    manifest = getattr(args, "manifest", None)
    if manifest:
        parsed = _parse_manifest(manifest)
        for sh in parsed["shards"]:
            meshes.append(sh["mesh_obj"] if sh["mesh_obj"] != "NONE" else None)
            gts.append(sh["gt_t"] if sh["gt_t"] != "NONE" else None)
        if parsed["gt_graph"]:
            contact = _parse_contact_matrix(parsed["gt_graph"],
                                            len(meshes))
        run_dir = getattr(args, "run_dir", None)
        if run_dir:
            helper = _load_helper_module()
            if helper is not None and hasattr(helper, "parse_run_outputs"):
                try:
                    parsed_run = helper.parse_run_outputs(run_dir)
                except Exception:
                    parsed_run = _fallback_parse_run_outputs(run_dir)
            else:
                parsed_run = _fallback_parse_run_outputs(run_dir)
            state = str(parsed_run.get("state", "no_state"))
            clusters = list(parsed_run.get("clusters", []) or [])
            transforms = dict(parsed_run.get("transforms", {}) or {})
    elif getattr(args, "meshes_dir", None):
        mesh_files = sorted(
            [os.path.join(args.meshes_dir, f)
             for f in os.listdir(args.meshes_dir)
             if f.endswith("_Mesh.obj")],
            key=_trailing_int)
        gt_by_num = {}
        if getattr(args, "gt_dir", None):
            for f in os.listdir(args.gt_dir):
                m = re.search(r"(\d+)_T\.txt$", f)
                if m:
                    gt_by_num[int(m.group(1))] = os.path.join(args.gt_dir, f)
        for mf in mesh_files:
            meshes.append(mf)
            gts.append(gt_by_num.get(_trailing_int(mf)))
        graph = getattr(args, "graph", None)
        if graph:
            contact = _parse_contact_matrix(graph, len(meshes))
        run_dir = getattr(args, "run_dir", None)
        if run_dir:
            helper = _load_helper_module()
            if helper is not None and hasattr(helper, "parse_run_outputs"):
                try:
                    parsed_run = helper.parse_run_outputs(run_dir)
                except Exception:
                    parsed_run = _fallback_parse_run_outputs(run_dir)
            else:
                parsed_run = _fallback_parse_run_outputs(run_dir)
            state = str(parsed_run.get("state", "no_state"))
            clusters = list(parsed_run.get("clusters", []) or [])
            transforms = dict(parsed_run.get("transforms", {}) or {})
    else:
        meshes = list(getattr(args, "mesh", []) or [])
        gts = list(getattr(args, "gt_t", []) or [])
        graph = getattr(args, "graph", None)
        if graph:
            contact = _parse_contact_matrix(graph, len(meshes))
        run_dir = getattr(args, "run_dir", None)
        if run_dir:
            parsed_run = _fallback_parse_run_outputs(run_dir)
            state = str(parsed_run.get("state", "no_state"))
            clusters = list(parsed_run.get("clusters", []) or [])
            transforms = dict(parsed_run.get("transforms", {}) or {})
    if contact is None:
        contact = [[0] * len(meshes) for _ in range(len(meshes))]
    return {"meshes": meshes, "gts": gts, "contact": contact,
            "clusters": clusters, "transforms": transforms, "state": state}


def _find_pattern(dirpath, marker):
    if not dirpath or not os.path.isdir(str(dirpath)):
        return []
    out = [os.path.join(str(dirpath), f)
           for f in os.listdir(str(dirpath)) if marker in f]
    out.sort(key=_trailing_int)
    return out


def _resolve_probe_inputs(args):
    manifest = getattr(args, "manifest", None)
    if manifest:
        parsed = _parse_manifest(manifest)
        bl0 = [s["breakline_pcd"] for s in parsed["shards"]]
        s0 = [s["surface_in"] for s in parsed["shards"]]
        s1 = [s["surface_out"] for s in parsed["shards"]]
        gts = [s["gt_t"] for s in parsed["shards"]]
        contact = []
        if parsed["gt_graph"]:
            contact = _parse_contact_matrix(parsed["gt_graph"], len(bl0))
        floor = int(getattr(args, "floor", 0) or parsed["floor"] or 50)
        return bl0, s0, s1, gts, contact, floor
    bl0 = list(getattr(args, "bl0", []) or [])
    s0 = list(getattr(args, "surf0", []) or [])
    s1 = list(getattr(args, "surf1", []) or [])
    gts = list(getattr(args, "gt_t", []) or [])
    if not bl0 and getattr(args, "bl0_dir", None):
        bl0 = _find_pattern(args.bl0_dir, "Breakline_0")
        s0 = _find_pattern(getattr(args, "surf0_dir", None), "Surface_0")
        s1 = _find_pattern(getattr(args, "surf1_dir", None), "Surface_1")
        gts = _find_pattern(getattr(args, "gt_dir", None), "_T.txt")
    contact = []
    graph = getattr(args, "graph", None)
    if graph:
        contact = _parse_contact_matrix(graph, len(bl0))
    floor = int(getattr(args, "floor", 0) or 50)
    return bl0, s0, s1, gts, contact, floor


def _add_run_input_args(p):
    p.add_argument("--manifest", default=None)
    p.add_argument("--run-dir", "--output-dir", dest="run_dir", default=None)
    p.add_argument("--meshes-dir", default=None)
    p.add_argument("--gt-dir", default=None)
    p.add_argument("--mesh", action="append", default=[])
    p.add_argument("--gt-t", action="append", default=[])
    p.add_argument("--graph", "--gt-graph", "--contact-matrix",
                   dest="graph", default=None)
    p.add_argument("--nominal-l", type=float, default=None)
    p.add_argument("--seed", type=int, default=0)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="barone_s4_pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check-pcd")
    p.add_argument("--mesh-obj", "--mesh", dest="mesh_obj", required=True)
    p.add_argument("--pcd", required=True)
    p.add_argument("--max-offset-mm", type=float, default=1.0)
    p.add_argument("--min-points", type=int, default=10000)

    p = sub.add_parser("blind-start-axis")
    p.add_argument("--pcd", required=True)
    p.add_argument("--out-axis", "--out", dest="out_axis", required=True)
    p.add_argument("--sfs-preproc-root", "--sfs-preproc",
                   dest="sfs_preproc_root", required=True)
    p.add_argument("--target-points", type=int, default=25000)

    p = sub.add_parser("final-axis")
    p.add_argument("--surf0", "--surface0", dest="surf0", required=True)
    p.add_argument("--surf1", "--surface1", dest="surf1", required=True)
    p.add_argument("--out-axis", "--out", dest="out_axis", required=True)
    p.add_argument("--sfs-preproc-root", "--sfs-preproc",
                   dest="sfs_preproc_root", required=True)
    p.add_argument("--flag-out", "--flag-tsv", dest="flag_out", default=None)
    p.add_argument("--stem", default="piece")

    p = sub.add_parser("gt-probe")
    p.add_argument("--manifest", default=None)
    p.add_argument("--bl0", action="append", default=[])
    p.add_argument("--surf0", "--surface0", dest="surf0",
                   action="append", default=[])
    p.add_argument("--surf1", "--surface1", dest="surf1",
                   action="append", default=[])
    p.add_argument("--gt-t", action="append", default=[])
    p.add_argument("--bl0-dir", default=None)
    p.add_argument("--surf0-dir", default=None)
    p.add_argument("--surf1-dir", default=None)
    p.add_argument("--gt-dir", default=None)
    p.add_argument("--graph", "--gt-graph", "--contact-matrix",
                   dest="graph", default=None)
    p.add_argument("--floor", type=int, default=0)
    p.add_argument("--out", "--json-out", dest="out", default=None)

    p = sub.add_parser("score-run")
    _add_run_input_args(p)
    p.add_argument("--out", "--json-out", dest="out", default=None)

    p = sub.add_parser("render-assembly")
    _add_run_input_args(p)
    p.add_argument("--out", "--out-png", "--png", dest="out_png",
                   required=True)
    p.add_argument("--score-json", default=None)
    p.add_argument("--title-prefix", default="")

    args = parser.parse_args(argv)

    if args.command == "check-pcd":
        result = check_pcd_bbox_vs_mesh(
            args.mesh_obj, args.pcd,
            max_offset_mm=args.max_offset_mm,
            min_points=args.min_points)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result.get("ok") else 1

    if args.command == "blind-start-axis":
        result = run_blind_start_axis(
            args.pcd, args.out_axis, args.sfs_preproc_root,
            target_points=args.target_points)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    if args.command == "final-axis":
        result = run_final_two_wall_axis(
            args.surf0, args.surf1, args.out_axis, args.sfs_preproc_root,
            flag_tsv=args.flag_out, stem=args.stem)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    if args.command == "gt-probe":
        bl0, s0, s1, gts, contact, floor = _resolve_probe_inputs(args)
        result = probe_breakage_gt_pose(bl0, s0, s1, gts, contact,
                                        floor=floor)
        text = json.dumps(result, indent=2, sort_keys=True)
        if getattr(args, "out", None):
            parent = os.path.dirname(os.path.abspath(args.out))
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(args.out, "w", encoding="utf-8",
                      newline="\n") as handle:
                handle.write(text + "\n")
        print(text)
        return 0

    if args.command == "score-run":
        inputs = _resolve_run_inputs(args)
        result = score_assembly(
            inputs["meshes"], inputs["gts"], inputs["contact"],
            {"state": inputs["state"], "clusters": inputs["clusters"],
             "transforms": inputs["transforms"]},
            nominal_L=args.nominal_l, seed=args.seed)
        text = json.dumps(result, indent=2, sort_keys=True)
        if getattr(args, "out", None):
            parent = os.path.dirname(os.path.abspath(args.out))
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(args.out, "w", encoding="utf-8",
                      newline="\n") as handle:
                handle.write(text + "\n")
        print(text)
        return 0

    if args.command == "render-assembly":
        inputs = _resolve_run_inputs(args)
        score_dict = None
        if getattr(args, "score_json", None):
            with open(args.score_json, "r", encoding="utf-8") as handle:
                score_dict = json.load(handle)
        else:
            score_dict = score_assembly(
                inputs["meshes"], inputs["gts"], inputs["contact"],
                {"state": inputs["state"], "clusters": inputs["clusters"],
                 "transforms": inputs["transforms"]},
                nominal_L=args.nominal_l, seed=args.seed)
        out_path = render_assembly_plate(
            inputs["meshes"], inputs["gts"],
            {"state": inputs["state"], "clusters": inputs["clusters"],
             "transforms": inputs["transforms"]},
            score_dict=score_dict, title_prefix=args.title_prefix,
            out_png=args.out_png)
        print(json.dumps({"ok": True, "png": out_path,
                          "oriented_90": score_dict.get("oriented_90"),
                          "paper_edges": score_dict.get("paper_edges")},
                         indent=2, sort_keys=True))
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
