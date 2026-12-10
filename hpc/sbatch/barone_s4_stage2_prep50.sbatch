#!/usr/bin/env bash
#SBATCH --account=punim2657
#SBATCH --partition=sapphire
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=96G
#SBATCH --time=04:00:00
#SBATCH --job-name=barone_s4_s2_prep50
# Barone S4 Ticket 05: Stage 2 prep for all 50 frozen breakages.
#   1. node-local checkout of exactly SOURCE_COMMIT (run_from_commit.sh);
#   2. verify LF-normalised SHA-256 of frozen stage2 draw and that the
#      clean uneroded zip exists non-empty (exit 2 on mismatch);
#   3. run unmodified barone_s4_prep.py prep-breakages once per drawn
#      breakage (rep_01/rep_02, MAX_PREP_PROCS concurrent);
#   4. verify completeness (contact graph/pairs/meta, exact Mesh/GT
#      counts) and byte-parity of the five Stage 1 breakages;
#   5. write out/prep50_manifest.json; exit 0 iff all_ok and
#      stage1_parity_ok, else 1.
set -uo pipefail
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
PY=/data/gpfs/projects/punim2657/TORA/envs/tora/bin/python
MAIN=/data/gpfs/projects/punim2657/sfs_main
CANONICAL="${CANONICAL:-${MAIN}/sfspreproc-docker}"
SOURCE_COMMIT="${SOURCE_COMMIT:-$(git -C "${CANONICAL}" rev-parse HEAD)}"
RUN_DIR="${RUN_DIR:-${MAIN}/barone_s4_s2_prep50_${SLURM_JOB_ID}}"
param() {
  local key="$1"
  [ -f "${RUN_DIR}/run.json" ] || return 0
  "${PY}" -c 'import json,sys; d=json.load(open(sys.argv[1])); p=d.get("params",{}) if isinstance(d,dict) else {}; v=p.get(sys.argv[2],""); print(v if v is not None else "")' "${RUN_DIR}/run.json" "${key}" 2>/dev/null || true
}
mkdir -p "${RUN_DIR}/out/stage2" "${RUN_DIR}/logs"
echo "--- barone_s4_s2_prep50 job ${SLURM_JOB_ID} canonical=${CANONICAL} source_commit=${SOURCE_COMMIT} run_dir=${RUN_DIR}"
source /data/gpfs/projects/punim2657/agent/pr-workspace/scripts/run_from_commit.sh "${CANONICAL}" "${SOURCE_COMMIT}" "${RUN_DIR}" || { echo "FATAL: run_from_commit failed" >&2; exit 1; }
trap 'run_from_commit_cleanup' EXIT
CLEAN_ZIP="${CLEAN_ZIP:-$(param clean_zip)}"
CLEAN_ZIP="${CLEAN_ZIP:-/data/gpfs/projects/punim2657/CSC/runs/20261204-1419_a68e5e7_barone-fetch/out/uneroded_dataset.zip}"
STAGE1_PREP_DIR="${STAGE1_PREP_DIR:-$(param stage1_prep_dir)}"
STAGE1_PREP_DIR="${STAGE1_PREP_DIR:-/data/gpfs/projects/punim2657/SfSpp/runs/20261209-1623_48e7c42_barone-s4-prep/out/stage1}"
MAX_PREP_PROCS="${MAX_PREP_PROCS:-$(param max_prep_procs)}"
MAX_PREP_PROCS="${MAX_PREP_PROCS:-8}"
DRAW_PATH="${DRAW_PATH:-$(param draw_path)}"
DRAW_PATH="${DRAW_PATH:-${SRC}/.scratch/barone-uneroded/stage2_draw_50.json}"
EXPECTED_DRAW_SHA="${EXPECTED_DRAW_SHA:-$(param expected_draw_sha256)}"
if [ -z "${EXPECTED_DRAW_SHA}" ]; then EXPECTED_DRAW_SHA="$(param expected_draw_sha)"; fi
EXPECTED_DRAW_SHA="${EXPECTED_DRAW_SHA:-92a12e9e76b9ebdd85123d0bab356fbdbcd09ca245cf5682101f8af6e50f4499}"
echo "clean_zip=${CLEAN_ZIP} stage1_prep_dir=${STAGE1_PREP_DIR} draw_path=${DRAW_PATH} expected_draw_sha=${EXPECTED_DRAW_SHA} max_prep_procs=${MAX_PREP_PROCS}"
[ -s "${CLEAN_ZIP}" ] || { echo "FATAL: CLEAN_ZIP missing or empty: ${CLEAN_ZIP}" >&2; exit 2; }
[ -s "${DRAW_PATH}" ] || { echo "FATAL: DRAW_PATH missing or empty: ${DRAW_PATH}" >&2; exit 2; }
ACTUAL_DRAW_SHA="$(${PY} -c 'import hashlib,sys; data=open(sys.argv[1],"rb").read().replace(b"\r\n", b"\n"); print(hashlib.sha256(data).hexdigest())' "${DRAW_PATH}")" || { echo "FATAL: could not hash DRAW_PATH" >&2; exit 2; }
[ "${ACTUAL_DRAW_SHA}" = "${EXPECTED_DRAW_SHA}" ] || { echo "FATAL: stage2 draw SHA-256 mismatch: got ${ACTUAL_DRAW_SHA} expected ${EXPECTED_DRAW_SHA}" >&2; exit 2; }
echo "draw_sha256=${ACTUAL_DRAW_SHA} (verified)"
mkdir -p "${RUN_DIR}/out/stage2" "${RUN_DIR}/logs"
"${PY}" - "${DRAW_PATH}" > "${RUN_DIR}/logs/stage2_breakages.tsv" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    draw = json.load(fh)
for b in draw.get("breakages", []):
    print("%s\t%s\t%s" % (b["form"], b["breakage"], b.get("sherds", "")))
PY
RUNNING_PIDS=()
throttle_pids() {
  local max_jobs="$1"
  while [ "${#RUNNING_PIDS[@]}" -ge "${max_jobs}" ]; do
    wait "${RUNNING_PIDS[0]}" 2>/dev/null || true
    if [ "${#RUNNING_PIDS[@]}" -le 1 ]; then RUNNING_PIDS=(); else RUNNING_PIDS=("${RUNNING_PIDS[@]:1}"); fi
  done
}
wait_all_pids() {
  local p
  for p in ${RUNNING_PIDS[@]+"${RUNNING_PIDS[@]}"}; do wait "${p}" 2>/dev/null || true; done
  RUNNING_PIDS=()
}
run_prep50_one() {
  local FORM="$1" BRK="$2"
  echo "--- prep50 ${FORM}/${BRK}"
  "${PY}" -u "${SRC}/hpc/analysis/barone_s4_prep.py" prep-breakages --clean-zip "${CLEAN_ZIP}" --draw "${DRAW_PATH}" --out "${RUN_DIR}/out/stage2" --nominal-L 250.0 --seed 20261207 --repeats 2 --only "${FORM}/${BRK}" > "${RUN_DIR}/logs/prep50_${FORM}_${BRK}.log" 2>&1
  return $?
}
echo "--- prep50 preprocessing (max ${MAX_PREP_PROCS} concurrent)"
RUNNING_PIDS=()
while IFS="$(printf '\t')" read -r FORM BRK NSHERDS; do
  [ -n "${FORM}" ] || continue
  run_prep50_one "${FORM}" "${BRK}" &
  RUNNING_PIDS+=($!)
  throttle_pids "${MAX_PREP_PROCS}"
done < "${RUN_DIR}/logs/stage2_breakages.tsv"
wait_all_pids
echo "--- prep50 done (50 breakages launched)"
VERIFY_RC=0
"${PY}" -u - "${DRAW_PATH}" "${RUN_DIR}/out/stage2" "${STAGE1_PREP_DIR}" "${RUN_DIR}/out/prep50_manifest.json" "${SOURCE_COMMIT}" "${SLURM_JOB_ID}" "${ACTUAL_DRAW_SHA}" <<'PY'
import json, sys
from pathlib import Path
draw_path, stage2_dir, stage1_dir = sys.argv[1], sys.argv[2], sys.argv[3]
manifest_path, source_commit, job_id, draw_sha = sys.argv[4], sys.argv[5], sys.argv[6], sys.argv[7]
stage2_p = Path(stage2_dir); stage1_p = Path(stage1_dir)
with open(draw_path, "r", encoding="utf-8") as fh:
    draw = json.load(fh)
entries = draw.get("breakages", []) if isinstance(draw, dict) else []
if not isinstance(entries, list): entries = []
missing_or_errors = []; total_sherds = 0
for entry in entries:
    if not isinstance(entry, dict):
        missing_or_errors.append("non-dict draw entry: %r" % (entry,)); continue
    form = str(entry.get("form", "") or ""); brk = str(entry.get("breakage", "") or "")
    bid = "%s_%s" % (form, brk)
    try: n_sherds = int(entry.get("sherds") or len(entry.get("uuids") or []))
    except (TypeError, ValueError): n_sherds = 0
    total_sherds += n_sherds; bdir = stage2_p / bid
    for req in ("contact_graph.txt", "contact_pairs.tsv", "breakage_meta.json"):
        if not (bdir / req).is_file(): missing_or_errors.append("%s: missing %s" % (bid, req))
    for rep in ("rep_01", "rep_02"):
        mesh_dir = bdir / rep / "Mesh"; gt_dir = bdir / rep / "GT"
        meshes = sorted(mesh_dir.glob("*_Mesh.obj")) if mesh_dir.is_dir() else []
        gts = sorted(gt_dir.glob("*_T.txt")) if gt_dir.is_dir() else []
        if len(meshes) != n_sherds: missing_or_errors.append("%s/%s: Mesh count %d != n_sherds %d" % (bid, rep, len(meshes), n_sherds))
        if len(gts) != n_sherds: missing_or_errors.append("%s/%s: GT count %d != n_sherds %d" % (bid, rep, len(gts), n_sherds))
stage1_ids = [("class_1", "13"), ("class_2", "01"), ("class_3", "14"), ("class_4", "11"), ("class_5", "12")]
stage1_parity_checked = 0; stage1_parity_ok = True
for form, brk in stage1_ids:
    bid = "%s_%s" % (form, brk); stage1_parity_checked += 1; pairs = []
    pairs.append((stage2_p / bid / "contact_graph.txt", stage1_p / bid / "contact_graph.txt", "contact_graph.txt"))
    for rep in ("rep_01", "rep_02"):
        gt2 = stage2_p / bid / rep / "GT"; gt1 = stage1_p / bid / rep / "GT"
        names1 = sorted(p.name for p in gt1.glob("*_T.txt")) if gt1.is_dir() else []
        names2 = sorted(p.name for p in gt2.glob("*_T.txt")) if gt2.is_dir() else []
        if names1 != names2:
            stage1_parity_ok = False
            missing_or_errors.append("%s/%s: Stage 1 parity GT list differs" % (bid, rep))
        for name in names1: pairs.append((gt2 / name, gt1 / name, "%s/%s" % (rep, name)))
    for path2, path1, label in pairs:
        if not path1.is_file() or not path2.is_file():
            stage1_parity_ok = False; missing_or_errors.append("%s: Stage 1 parity missing file: %s" % (bid, label)); continue
        if path2.read_bytes() != path1.read_bytes():
            stage1_parity_ok = False; missing_or_errors.append("%s: Stage 1 parity mismatch: %s" % (bid, label))
if len(entries) != 50: missing_or_errors.append("draw has %d breakages, expected 50" % len(entries))
all_ok = (len(entries) == 50 and not missing_or_errors)
manifest = {"draw_sha256": draw_sha, "source_commit": source_commit, "slurm_job_id": job_id, "n_breakages": len(entries), "total_sherds": int(total_sherds), "stage1_parity_checked": int(stage1_parity_checked), "stage1_parity_ok": bool(stage1_parity_ok), "all_ok": bool(all_ok), "missing_or_errors": list(missing_or_errors)}
with open(manifest_path, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(manifest, fh, indent=2, sort_keys=True); fh.write("\n")
print("prep50 manifest: %s n=%d total_sherds=%d all_ok=%s parity_ok=%s errors=%d" % (manifest_path, len(entries), total_sherds, all_ok, stage1_parity_ok, len(missing_or_errors)))
sys.exit(0 if (all_ok and stage1_parity_ok) else 1)
PY
VERIFY_RC=$?
echo "prep50 verification rc=${VERIFY_RC}"
exit "${VERIFY_RC}"
