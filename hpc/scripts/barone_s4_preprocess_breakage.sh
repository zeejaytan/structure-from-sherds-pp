#!/usr/bin/env bash
# barone_s4_preprocess_breakage.sh -- blind per-sherd preprocessing (Ticket 03, Barone S4).
#
# Per sherd, in an isolated stage directory that is wiped after export:
#   1. mesh -> _Point.pcd (cc_mesh_to_pcd.sh, or a reused PCD), gated by
#      check-pcd (loopback bbox vs the canonical posed mesh). The canonical
#      mesh is staged under the 14-char alias; the original OBJ basename is
#      the UUID used for every exported file.
#   2. blind start axis (sfs_axes single-cloud union) -> Dataset/Axes.
#   3. MeshPreprocessingHeadless in the NPS container (paper chain;
#      SFS_WALL_PAIR_FILTER deliberately unset = default ON) -> both walls,
#      PAPER-234 log marker required, SFS-79 WALLPAIR log marker required,
#      zero duplicate XYZ rows per wall required.
#   4. Dataset/Breaklines/Pot_X wiped, then EdgeLineExtractionHeadless
#      (POT_NAME only) -> Breakline_0/1 _Point.pcd files.
#   5. final two-wall axis (sfs_axes, appendage_trim=True) -> OUT/Axes,
#      advisory appendage flags appended to OUT/appendage_flags.tsv.
# Steps 1-5 never read any external Axes or ground truth. Ground truth is
# touched only in the final manifest step, by the manifest helper.
# Outputs: OUT/Meshes, OUT/Surfaces, OUT/Breaklines, OUT/Axes, OUT/Points,
# OUT/logs, OUT/prep_summary.tsv, OUT/appendage_flags.tsv,
# OUT/assembly.manifest (host paths, readable by the scorer/probe).
# A per-sherd failure is recorded (status=dropped, stage=<stage>) and the
# loop continues with the next sherd. Exit 0 = manifest written.
set -u
export PYTHONDONTWRITEBYTECODE=1

MESH_DIR="" ; OUT_DIR="" ; SFS_PREPROC="" ; MESH_BIN="" ; EDGE_BIN=""
SIF="" ; PY="" ; APT=""
REUSE_PCD_DIR="" ; GT_DIR="" ; GT_GRAPH="" ; UUIDS_FILE=""
FLOOR=50 ; POT_LETTER="Q" ; TARGET_POINTS=25000 ; MIN_POINTS=10000 ; MAX_OFFSET_MM=1.0

usage() {
  echo "usage: barone_s4_preprocess_breakage.sh --mesh-dir DIR --out-dir DIR --sfs-preproc DIR --mesh-bin BIN --edge-bin BIN --sif SIF --py PY --apt BIN [--reuse-pcd-dir DIR] [--gt-dir DIR --gt-graph FILE] [--uuids-file FILE] [--floor N] [--pot-letter X] [--target-points N] [--min-points N] [--max-offset-mm F]" >&2
}
while [ "$#" -gt 0 ]; do
  case "$1" in
    --mesh-dir) MESH_DIR="$2"; shift 2 ;;
    --out-dir) OUT_DIR="$2"; shift 2 ;;
    --sfs-preproc) SFS_PREPROC="$2"; shift 2 ;;
    --mesh-bin) MESH_BIN="$2"; shift 2 ;;
    --edge-bin) EDGE_BIN="$2"; shift 2 ;;
    --sif) SIF="$2"; shift 2 ;;
    --py) PY="$2"; shift 2 ;;
    --apt) APT="$2"; shift 2 ;;
    --reuse-pcd-dir) REUSE_PCD_DIR="$2"; shift 2 ;;
    --gt-dir) GT_DIR="$2"; shift 2 ;;
    --gt-graph) GT_GRAPH="$2"; shift 2 ;;
    --uuids-file) UUIDS_FILE="$2"; shift 2 ;;
    --floor) FLOOR="$2"; shift 2 ;;
    --pot-letter) POT_LETTER="$2"; shift 2 ;;
    --target-points) TARGET_POINTS="$2"; shift 2 ;;
    --min-points) MIN_POINTS="$2"; shift 2 ;;
    --max-offset-mm) MAX_OFFSET_MM="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done
[ -n "$MESH_DIR" ] || { echo "missing --mesh-dir" >&2; usage; exit 2; }
[ -n "$OUT_DIR" ] || { echo "missing --out-dir" >&2; usage; exit 2; }
[ -n "$SFS_PREPROC" ] || { echo "missing --sfs-preproc" >&2; usage; exit 2; }
[ -n "$MESH_BIN" ] || { echo "missing --mesh-bin" >&2; usage; exit 2; }
[ -n "$EDGE_BIN" ] || { echo "missing --edge-bin" >&2; usage; exit 2; }
[ -n "$SIF" ] || { echo "missing --sif" >&2; usage; exit 2; }
[ -n "$PY" ] || { echo "missing --py" >&2; usage; exit 2; }
[ -n "$APT" ] || { echo "missing --apt" >&2; usage; exit 2; }
POT="Pot_${POT_LETTER}"
abs_path() {
  readlink -f "$1" 2>/dev/null || "$PY" -c 'import os,sys; print(os.path.abspath(sys.argv[1]))' "$1"
}
mkdir -p "$OUT_DIR"
OUT_DIR="$(abs_path "$OUT_DIR")"
MESH_DIR="$(abs_path "$MESH_DIR")"
SFS_PREPROC="$(abs_path "$SFS_PREPROC")"
MESH_BIN="$(abs_path "$MESH_BIN")"
EDGE_BIN="$(abs_path "$EDGE_BIN")"
SIF="$(abs_path "$SIF")"
[ -n "$REUSE_PCD_DIR" ] && REUSE_PCD_DIR="$(abs_path "$REUSE_PCD_DIR")"
[ -n "$GT_DIR" ] && GT_DIR="$(abs_path "$GT_DIR")"
[ -n "$GT_GRAPH" ] && GT_GRAPH="$(abs_path "$GT_GRAPH")"
[ -n "$UUIDS_FILE" ] && UUIDS_FILE="$(abs_path "$UUIDS_FILE")"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIPELINE="$SCRIPT_DIR/../analysis/barone_s4_pipeline.py"
PIPELINE_DIR="$(cd "$SCRIPT_DIR/../analysis" && pwd)"
HELPER="$SCRIPT_DIR/../tools/barone_manifest_helper.py"

mkdir -p "$OUT_DIR/Meshes" "$OUT_DIR/Surfaces" "$OUT_DIR/Breaklines" \
         "$OUT_DIR/Axes" "$OUT_DIR/Points" "$OUT_DIR/logs" "$OUT_DIR/work"
SUMMARY="$OUT_DIR/prep_summary.tsv"
printf 'slot\tuuid\talias\tstatus\tstage\tpcd_points\tsurf0\tsurf1\tbl0_points\tbl1_points\tmesh_marker\twallpair_marker\tnote\n' > "$SUMMARY"
ROWS_FILE="$OUT_DIR/work/manifest_rows.tsv"
: > "$ROWS_FILE"
FLAG_TSV="$OUT_DIR/appendage_flags.tsv"
if [ ! -s "$FLAG_TSV" ]; then
  printf 'stem\tflagged\treasons\tl2_over_l1\tthick_over_l2\twrap_deg\tmed_norm_res\tarm_spread_deg\n' > "$FLAG_TSV"
fi

mapfile -t MESH_FILES < <(printf '%s\n' "$MESH_DIR"/*_Mesh.obj | sort)
if [ "${#MESH_FILES[@]}" -eq 0 ] || [ ! -f "${MESH_FILES[0]}" ]; then
  echo "no *_Mesh.obj found in $MESH_DIR" >&2; exit 2
fi
UUIDS=()
if [ -n "$UUIDS_FILE" ]; then
  mapfile -t UUIDS < <(grep -v '^[[:space:]]*$' "$UUIDS_FILE")
  if [ "${#UUIDS[@]}" -ne "${#MESH_FILES[@]}" ]; then
    echo "uuids file line count does not match mesh count" >&2; exit 2
  fi
else
  for mf in "${MESH_FILES[@]}"; do
    b="$(basename "$mf")"; UUIDS+=("${b%_Mesh.obj}")
  done
fi

get_alias() {
  "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); from barone_s4_pipeline import make_alias; sys.stdout.write(make_alias(int(sys.argv[2]), sys.argv[3]))' "$PIPELINE_DIR" "$1" "$POT_LETTER"
}
count_lines() {
  awk 'NF{c++} END{print c+0}' "$1"
}
dup_count() {
  local total uniq
  total="$(count_lines "$1")"
  uniq="$(awk 'NF{print $1" "$2" "$3}' "$1" | sort -u | wc -l)"
  echo $(( total - uniq ))
}
bl_count() {
  "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); from barone_s4_pipeline import read_bl0_post_dedup; print(read_bl0_post_dedup(sys.argv[2], floor=int(sys.argv[3]))["post_dedup_points"])' "$PIPELINE_DIR" "$1" "$FLOOR" 2>/dev/null || echo 0
}
find_named() {
  find "$1" \( -name "$2" -o -name "$3" \) 2>/dev/null | sort | head -n 1
}
find_surface() {
  local found
  found="$(find "$1" -name "$2" 2>/dev/null | sort | head -n 1)"
  if [ -n "$found" ]; then
    printf '%s' "$found"
    return 0
  fi
  find "$1" -name "$3" 2>/dev/null | sort | head -n 1
}
ply_to_xyz() {
  "$PY" -c 'import sys, numpy as np, trimesh; m = trimesh.load(sys.argv[1], process=False); v = np.asarray(m.vertices, dtype=float); vn = getattr(m, "vertex_normals", None); n = np.asarray(vn, dtype=float) if vn is not None else np.empty((0, 3)); out = np.hstack([v, n]) if len(n) == len(v) else np.hstack([v, np.tile([0.0, 0.0, 1.0], (len(v), 1))]); np.savetxt(sys.argv[2], out, fmt="%.9g")' "$1" "$2"
}

process_piece() {
  local ST="$OUT_DIR/work/sherd_${SLOT}"
  local LOGDIR="$OUT_DIR/logs"
  local STMESH="$ST/Dataset/Mesh/$POT/${ALIAS}_Mesh.obj"
  local STPCD="$ST/Dataset/Point/$POT/${ALIAS}_Point.pcd"
  local STAXIS="$ST/Dataset/Axes/${ALIAS}_Axis.xyz"
  STAGE="init"; NOTE=""; STATUS="dropped"
  PCD_PTS=0; S0_COUNT=0; S1_COUNT=0; BL0_COUNT=0; BL1_COUNT=0
  MESH_MARKER=0; WALL_MARKER=0
  EXP_MESH="NONE"; EXP_BL0="NONE"; EXP_BL1="NONE"; EXP_AXIS="NONE"
  EXP_S0="NONE"; EXP_S1="NONE"
  rm -rf "$ST"
  mkdir -p "$ST/Dataset/Axes" "$ST/Dataset/Point/$POT" \
           "$ST/Dataset/Mesh/$POT" "$ST/Dataset/Breaklines/$POT" \
           "$ST/Dataset/Surfaces/$POT" "$ST/Temp/Data/$POT" \
           "$ST/Temp/Temp_edge/$POT" || return 1
  cp "$MESH_SRC" "$STMESH" || { STAGE="stage_mesh"; NOTE="cannot stage canonical mesh"; return 1; }
  EXP_MESH="$OUT_DIR/Meshes/${UUID}_Mesh.obj"
  cp "$MESH_SRC" "$EXP_MESH" || { STAGE="stage_mesh"; NOTE="cannot export mesh"; EXP_MESH="NONE"; return 1; }

  STAGE="cc_pcd"
  local reused=""
  if [ -n "$REUSE_PCD_DIR" ]; then
    local cand
    for cand in "$REUSE_PCD_DIR/${UUID}_Point.pcd" "$REUSE_PCD_DIR/${ALIAS}_Point.pcd" \
                "$REUSE_PCD_DIR/$UUID" "$REUSE_PCD_DIR/$ALIAS"; do
      if [ -f "$cand" ]; then reused="$cand"; break; fi
    done
  fi
  if [ -n "$reused" ]; then
    cp "$reused" "$STPCD" || { NOTE="cannot copy reused pcd"; return 1; }
  else
    if ! type module >/dev/null 2>&1 && [ -f /etc/profile.d/modules.sh ]; then
      # shellcheck disable=SC1091
      source /etc/profile.d/modules.sh
    fi
    # CloudCompare 2.12.4 treats --version without -SILENT as a GUI launch,
    # which can block cc_mesh_to_pcd.sh:171 indefinitely in offscreen Qt under
    # pipefail. Answer only --version via a subshell-local exported function and
    # delegate every real CloudCompare -SILENT call to the unmodified binary.
    (
      CloudCompare() {
        if [ "${1:-}" = "--version" ]; then
          echo "CloudCompare ${EBVERSIONCLOUDCOMPARE:-2.12.4}"
          return 0
        fi
        command CloudCompare "$@"
      }
      export -f CloudCompare
      bash "$SFS_PREPROC/cc_mesh_to_pcd.sh" -i "$STMESH" -o "$ST/Dataset/Point/$POT" -f
    ) > "$LOGDIR/${UUID}_cc.log" 2>&1 || { NOTE="cc_mesh_to_pcd.sh failed"; return 1; }
  fi
  [ -f "$STPCD" ] || { NOTE="point pcd missing after step 2"; return 1; }
  STAGE="check_pcd"
  local chk_json="$OUT_DIR/work/check_${SLOT}.json"
  "$PY" "$PIPELINE" check-pcd --mesh-obj "$STMESH" --pcd "$STPCD" \
      --max-offset-mm "$MAX_OFFSET_MM" --min-points "$MIN_POINTS" \
      > "$chk_json" 2>> "$LOGDIR/${UUID}_cc.log"
  local chk_rc=$?
  cat "$chk_json" >> "$LOGDIR/${UUID}_cc.log" 2>/dev/null || true
  PCD_PTS="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("n_points", 0))' "$chk_json" 2>/dev/null || echo 0)"
  if [ "$chk_rc" -ne 0 ]; then
    NOTE="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("reason", ""))' "$chk_json" 2>/dev/null || echo "check-pcd failed")"
    return 1
  fi

  STAGE="blind_axis"
  "$PY" "$PIPELINE" blind-start-axis --pcd "$STPCD" --out-axis "$STAXIS" \
      --sfs-preproc-root "$SFS_PREPROC" --target-points "$TARGET_POINTS" \
      >> "$LOGDIR/${UUID}_cc.log" 2>&1 || { NOTE="blind-start-axis failed"; return 1; }
  [ -s "$STAXIS" ] || { NOTE="blind axis file missing"; return 1; }

  STAGE="mesh_bin"
  local mlog="$LOGDIR/${UUID}_mesh.log"
  ( cd "$ST" && "$APT" exec --bind /data:/data "$SIF" env \
      POT_NAME="$POT" \
      SFS_AXIS_FILE="$STAXIS" \
      SFS_STATUS_FILE="$ST/status.txt" \
      SFS_PAPER_CHAIN=1 SFS_PAPER_THETA=3.4 SFS_PAPER_KAPPA=1.0 SFS_PAPER_NB=10 \
      SFS_SMOOTHNESS_DEG=3.4 SFS_CURVATURE_THRESH=1.0 SFS_TREE_UNITS_PER_MM=1.0 \
      "$MESH_BIN" ) > "$mlog" 2>&1 || { NOTE="MeshPreprocessingHeadless failed"; return 1; }
  grep -q "PAPER-234" "$mlog" && MESH_MARKER=1
  grep -q "SFS-79" "$mlog" && grep -qi "WALLPAIR" "$mlog" && WALL_MARKER=1
  [ "$MESH_MARKER" -eq 1 ] || { NOTE="missing PAPER-234 marker in mesh log"; return 1; }
  [ "$WALL_MARKER" -eq 1 ] || { NOTE="missing SFS-79 WALLPAIR marker in mesh log"; return 1; }
  local surf0 surf1
  surf0="$(find_surface "$ST" "${ALIAS}_Surface_0.xyz" "${ALIAS}_Surface_0.ply")"
  surf1="$(find_surface "$ST" "${ALIAS}_Surface_1.xyz" "${ALIAS}_Surface_1.ply")"
  [ -n "$surf0" ] && [ -f "$surf0" ] || { NOTE="Surface_0 missing"; return 1; }
  [ -n "$surf1" ] && [ -f "$surf1" ] || { NOTE="Surface_1 missing"; return 1; }
  case "$surf0" in *.ply)
    ply_to_xyz "$surf0" "$OUT_DIR/work/${UUID}_Surface_0.xyz" >> "$mlog" 2>&1 || { NOTE="cannot convert Surface_0 ply"; return 1; }
    surf0="$OUT_DIR/work/${UUID}_Surface_0.xyz" ;; esac
  case "$surf1" in *.ply)
    ply_to_xyz "$surf1" "$OUT_DIR/work/${UUID}_Surface_1.xyz" >> "$mlog" 2>&1 || { NOTE="cannot convert Surface_1 ply"; return 1; }
    surf1="$OUT_DIR/work/${UUID}_Surface_1.xyz" ;; esac
  S0_COUNT="$(count_lines "$surf0")"; S1_COUNT="$(count_lines "$surf1")"
  [ "$S0_COUNT" -gt 0 ] && [ "$S1_COUNT" -gt 0 ] || { NOTE="a surface wall is empty"; return 1; }
  [ "$(dup_count "$surf0")" -eq 0 ] || { NOTE="Surface_0 has duplicate XYZ rows"; return 1; }
  [ "$(dup_count "$surf1")" -eq 0 ] || { NOTE="Surface_1 has duplicate XYZ rows"; return 1; }
  EXP_S0="$OUT_DIR/Surfaces/${UUID}_Surface_0.xyz"
  EXP_S1="$OUT_DIR/Surfaces/${UUID}_Surface_1.xyz"
  cp "$surf0" "$EXP_S0" && cp "$surf1" "$EXP_S1" || { NOTE="cannot export surfaces"; return 1; }
  cp "$STPCD" "$OUT_DIR/Points/${UUID}_Point.pcd" || true

  STAGE="edge_bin"
  rm -rf "$ST/Dataset/Breaklines/$POT"
  mkdir -p "$ST/Dataset/Breaklines/$POT"
  local elog="$LOGDIR/${UUID}_edge.log"
  ( cd "$ST" && "$APT" exec --bind /data:/data "$SIF" env \
      POT_NAME="$POT" "$EDGE_BIN" ) > "$elog" 2>&1 || { NOTE="EdgeLineExtractionHeadless failed"; return 1; }
  local bl0 bl1
  bl0="$(find_named "$ST" "${ALIAS}_Breakline_0.pcd" "${ALIAS}_Breakline_0.pcd")"
  bl1="$(find_named "$ST" "${ALIAS}_Breakline_1.pcd" "${ALIAS}_Breakline_1.pcd")"
  [ -n "$bl0" ] && [ -f "$bl0" ] || { NOTE="Breakline_0 missing"; return 1; }
  [ -n "$bl1" ] && [ -f "$bl1" ] || { NOTE="Breakline_1 missing"; return 1; }
  EXP_BL0="$OUT_DIR/Breaklines/${UUID}_Breakline_0.pcd"
  EXP_BL1="$OUT_DIR/Breaklines/${UUID}_Breakline_1.pcd"
  cp "$bl0" "$EXP_BL0" && cp "$bl1" "$EXP_BL1" || { NOTE="cannot export breaklines"; return 1; }
  BL0_COUNT="$(bl_count "$EXP_BL0")"; BL1_COUNT="$(bl_count "$EXP_BL1")"

  STAGE="final_axis"
  EXP_AXIS="$OUT_DIR/Axes/${UUID}_Axis.xyz"
  "$PY" "$PIPELINE" final-axis --surf0 "$EXP_S0" --surf1 "$EXP_S1" \
      --out-axis "$EXP_AXIS" --sfs-preproc-root "$SFS_PREPROC" \
      --flag-out "$FLAG_TSV" --stem "$UUID" \
      > "$LOGDIR/${UUID}_final_axis.log" 2>&1 || { NOTE="final-axis failed"; EXP_AXIS="NONE"; return 1; }
  [ -s "$EXP_AXIS" ] || { NOTE="final axis file missing"; EXP_AXIS="NONE"; return 1; }
  STATUS="ok"; STAGE="done"; NOTE=""
  return 0
}

for idx in "${!MESH_FILES[@]}"; do
  SLOT="$idx"
  MESH_SRC="${MESH_FILES[$idx]}"
  UUID="${UUIDS[$idx]}"
  for vname in $(env | grep '^SFS_' | cut -d= -f1); do unset "$vname"; done
  unset POT_NAME
  ALIAS="$(get_alias "$SLOT" 2>/dev/null)"
  if [ -z "$ALIAS" ]; then
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
      "$SLOT" "$UUID" "" "dropped" "alias" 0 0 0 0 0 0 0 "make_alias failed" >> "$SUMMARY"
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
      "$SLOT" "$UUID" 0 "alias" NONE NONE NONE NONE NONE NONE NONE NONE >> "$ROWS_FILE"
    continue
  fi
  process_piece
  rc=$?
  if [ "$rc" -eq 0 ]; then STATUS="ok"; else STATUS="dropped"; fi
  NOTE_CLEAN="$(printf '%s' "$NOTE" | tr '\t\n\r' '   ')"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$SLOT" "$UUID" "$ALIAS" "$STATUS" "$STAGE" "$PCD_PTS" "$S0_COUNT" "$S1_COUNT" \
    "$BL0_COUNT" "$BL1_COUNT" "$MESH_MARKER" "$WALL_MARKER" "$NOTE_CLEAN" >> "$SUMMARY"
  if [ "$STATUS" = "ok" ]; then
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
      "$SLOT" "$UUID" 1 "ok" "$EXP_BL0" "$EXP_MESH" "$EXP_AXIS" "$EXP_S0" "$EXP_S1" NONE "" "" >> "$ROWS_FILE"
  else
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
      "$SLOT" "$UUID" 0 "$STAGE" "$EXP_BL0" "$EXP_MESH" "$EXP_AXIS" "$EXP_S0" "$EXP_S1" NONE "" "" >> "$ROWS_FILE"
  fi
  rm -rf "$OUT_DIR/work/sherd_${SLOT}"
done

"$PY" - "$HELPER" "$OUT_DIR/assembly.manifest" "$ROWS_FILE" "$GT_DIR" "$GT_GRAPH" "$FLOOR" "$OUT_DIR/assembly" <<'PYEOF'
import importlib.util, os, re, sys
helper_path, manifest_path, rows_path, gt_dir, gt_graph, floor, out_dir = sys.argv[1:8]
spec = importlib.util.spec_from_file_location("barone_manifest_helper", helper_path)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
def resolve_gt(uuid, slot):
    if not gt_dir or not os.path.isdir(gt_dir):
        return "NONE"
    cands = [os.path.join(gt_dir, uuid + "_T.txt")]
    unpadded = re.sub(r"_0*(\d+)$", lambda m: "_" + str(int(m.group(1))), uuid)
    if unpadded != uuid:
        cands.append(os.path.join(gt_dir, unpadded + "_T.txt"))
    padded = re.sub(r"_(\d+)$", lambda m: "_%02d" % int(m.group(1)), uuid)
    if padded != uuid:
        cands.append(os.path.join(gt_dir, padded + "_T.txt"))
    if not uuid.startswith("Pot_"):
        cands.extend([
            os.path.join(gt_dir, "Piece_%d_T.txt" % (slot + 1)),
            os.path.join(gt_dir, "Piece_%02d_T.txt" % (slot + 1)),
        ])
    for c in cands:
        if os.path.isfile(c):
            return c
    return "NONE"
shards = []
with open(rows_path, "r", encoding="utf-8") as handle:
    for line in handle:
        line = line.rstrip("\n")
        if not line.strip():
            continue
        f = line.split("\t")
        while len(f) < 10:
            f.append("")
        slot = int(f[0]); uuid = f[1]
        shards.append({
            "slot": slot, "uuid": uuid, "eligible": int(f[2]), "reason": f[3],
            "breakline_pcd": f[4] or "NONE", "mesh_obj": f[5] or "NONE",
            "axis_xyz": f[6] or "NONE", "surface_in": f[7] or "NONE",
            "surface_out": f[8] or "NONE", "surface_fr": f[9] or "NONE",
            "gt_t": resolve_gt(uuid, slot)})
helper.write_manifest(manifest_path, output_dir=out_dir, shards=shards,
                      gt_graph=gt_graph or "NONE", floor=int(floor))
print("manifest written: %s (%d shards, %d eligible)" % (
    manifest_path, len(shards), sum(s["eligible"] for s in shards)))
PYEOF
exit $?
