#!/usr/bin/env bash
#SBATCH --account=punim2657
#SBATCH --partition=sapphire
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --mem=96G
#SBATCH --time=08:00:00
#SBATCH --job-name=barone_s4_stage1
# Barone S4 Ticket 04: Stage 1 pilot (5 breakages, 71 sherds) + Pot A control.
#   1. node-local checkout of exactly SOURCE_COMMIT (run_from_commit.sh);
#   2. sfs_axes at e43c145957b1b7352737c13240e48a0d8aa8acf2 from a git
#      archive of /data/gpfs/projects/punim2657/sfs_preprocessing into
#      /tmp/preproc-<jobid> (never edited, never authored here);
#   3. build Mesh/Edge headless binaries in pcl_191_nurbs.sif and
#      Hierarchy-Batch (Ticket 02 shim recipe) in sfs_pristine_assembly.sif,
#      ONCE at the start of the job, failing fast on any build failure;
#   4. blind-preprocess Pot A (positive control, meshes only, zero authors
#      axes) and the 5 Stage 1 breakages x rep_01/rep_02 (MAX_PREP_JOBS
#      concurrent), recording prep_sec per task in timing.json;
#   5. per task: container manifest rewrite, GT-pose probe (diagnostic),
#      Hierarchy-Batch assembly when >= 2 shards are eligible (no
#      SFS_AXIS_SIGN, MAX_ASM_JOBS concurrent), dual score-run and
#      render-assembly;
#   6. barone_s4_stage1_report.py gate; this job exits with its exit code
#      (0 iff Pot A scores 8/8 sherds and 15/15 edges, else 1).
set -uo pipefail
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
RC=0

APPTAINER=/apps/easybuild-2022/easybuild/software/Compiler/GCCcore/11.3.0/Apptainer/1.3.3/bin/apptainer
PY=/data/gpfs/projects/punim2657/TORA/envs/tora/bin/python
MAIN=/data/gpfs/projects/punim2657/sfs_main
PREPROC_REPO=/data/gpfs/projects/punim2657/sfs_preprocessing
PREPROC_COMMIT=e43c145957b1b7352737c13240e48a0d8aa8acf2
PREPROC_DIR="/tmp/preproc-${SLURM_JOB_ID}"
SIF="${MAIN}/sfs_pristine_assembly.sif"
MESH_SIF="${PREPROC_REPO}/pcl_191_nurbs.sif"
DATASET="${MAIN}/original_samples/SfS_pp"
STAGE1_PREP_DIR=${STAGE1_PREP_DIR:-/data/gpfs/projects/punim2657/SfSpp/runs/20261209-1623_48e7c42_barone-s4-prep/out/stage1}
MAX_PREP_JOBS=${MAX_PREP_JOBS:-6}
MAX_ASM_JOBS=${MAX_ASM_JOBS:-2}
CANONICAL="${CANONICAL:-${MAIN}/sfspreproc-docker}"
SOURCE_COMMIT="${SOURCE_COMMIT:-$(git -C "${CANONICAL}" rev-parse HEAD)}"
RUN_DIR="${RUN_DIR:-${MAIN}/barone_s4_stage1_${SLURM_JOB_ID}}"
PIPELINE=""
REPORTER=""

cleanup_tmp() {
  rm -rf "${PREPROC_DIR}" "/tmp/pb-build-${SLURM_JOB_ID}" "/tmp/mb-build-${SLURM_JOB_ID}" /tmp/asm-"${SLURM_JOB_ID}"-*
}

mkdir -p "${RUN_DIR}/out/pot_a_control/input/Mesh" "${RUN_DIR}/out/breakages" "${RUN_DIR}/bin" "${RUN_DIR}/logs"
echo "--- barone_s4_stage1 job ${SLURM_JOB_ID}"
echo "canonical=${CANONICAL}"
echo "source_commit=${SOURCE_COMMIT}"
echo "run_dir=${RUN_DIR}"
echo "dataset=${DATASET}"
echo "stage1_prep_dir=${STAGE1_PREP_DIR}"
echo "max_prep_jobs=${MAX_PREP_JOBS} max_asm_jobs=${MAX_ASM_JOBS}"

# Node-local checkout of exactly SOURCE_COMMIT; removed when the job exits.
source /data/gpfs/projects/punim2657/agent/pr-workspace/scripts/run_from_commit.sh \
    "${CANONICAL}" "${SOURCE_COMMIT}" "${RUN_DIR}" || { echo "FATAL: run_from_commit failed" >&2; exit 1; }
trap 'cleanup_tmp; run_from_commit_cleanup' EXIT
PIPELINE="${SRC}/hpc/analysis/barone_s4_pipeline.py"
REPORTER="${SRC}/hpc/analysis/barone_s4_stage1_report.py"

# --- 0. sfs_axes archive at the pinned preprocessing commit ------------------
echo "--- archive sfs_preprocessing ${PREPROC_COMMIT}"
mkdir -p "${PREPROC_DIR}"
git -C "${PREPROC_REPO}" archive "${PREPROC_COMMIT}" | tar -x -C "${PREPROC_DIR}" || RC=1
[ -f "${PREPROC_DIR}/sfs_axes/potsac.py" ] || { echo "FATAL: preproc archive missing sfs_axes/potsac.py" >&2; RC=1; }
[ "$RC" -eq 0 ] || { echo "FATAL: aborting at archive stage (RC=$RC)" >&2; exit 1; }

# --- 1. build Mesh/Edge headless binaries in pcl_191_nurbs.sif ---------------
cat > "${RUN_DIR}/container_build_mesh.sh" <<'EOM'
set -u
mkdir -p /tmp/mb-build-PLACEHOLDER && cd /tmp/mb-build-PLACEHOLDER || exit 1
cmake /preproc -DCMAKE_BUILD_TYPE=Release || exit 1
make -j8 MeshPreprocessingHeadless EdgeLineExtractionHeadless || exit 1
cp -f MeshPreprocessingHeadless EdgeLineExtractionHeadless /barone/bin/ || exit 1
ls -lh /barone/bin/
EOM
sed -i "s/PLACEHOLDER/${SLURM_JOB_ID}/g" "${RUN_DIR}/container_build_mesh.sh"
echo "--- build mesh/edge headless (${MESH_SIF})"
"${APPTAINER}" exec --bind "${PREPROC_DIR}:/preproc:ro" --bind "${RUN_DIR}:/barone" "${MESH_SIF}" bash /barone/container_build_mesh.sh > "${RUN_DIR}/logs/build_mesh.log" 2>&1 || RC=1
[ -x "${RUN_DIR}/bin/MeshPreprocessingHeadless" ] || { echo "mesh headless binary missing after build" >&2; RC=1; }
[ -x "${RUN_DIR}/bin/EdgeLineExtractionHeadless" ] || { echo "edge headless binary missing after build" >&2; RC=1; }
[ "$RC" -eq 0 ] || { echo "FATAL: aborting at mesh build stage (RC=$RC)" >&2; exit 1; }

# --- 2. build Hierarchy-Batch (Ticket 02 shim recipe, untouched tree) ---------
cat > "${RUN_DIR}/container_build.sh" <<'EOS'
set -u
mkdir -p /tmp/pb-build-PLACEHOLDER && cd /tmp/pb-build-PLACEHOLDER || exit 1
cmake /src -DCMAKE_BUILD_TYPE=Release || exit 1
make -j8 || exit 1
D="CMakeFiles/Hierarchy-Clear.dir"
DEFS=$(grep "^CXX_DEFINES" ${D}/flags.make | cut -d= -f2- | tr " " "\n" | grep -v "GOOGLE_GLOG_DLL_DECL" | tr "\n" " " || true)
INCS=$(grep "^CXX_INCLUDES" ${D}/flags.make | cut -d= -f2- || true)
FLAGS=$(grep "^CXX_FLAGS" ${D}/flags.make | cut -d= -f2- || true)
echo "--- compile shim"
g++ ${DEFS} ${INCS} ${FLAGS} -I/src -I/src/class \
    -c /src/hpc/tools/main_pristine_batch.cpp -o CMakeFiles/shim.o || exit 1
LINK=$(cat ${D}/link.txt)
LINK=${LINK//CMakeFiles\/Hierarchy-Clear.dir\/main.cpp.o/CMakeFiles\/shim.o}
LINK=${LINK//\/src\/main.cpp.o/CMakeFiles\/shim.o}
LINK=${LINK/-o Hierarchy-Clear/-o Hierarchy-Batch}
echo "${LINK}" > shim_link.txt
grep -q "CMakeFiles/shim.o" shim_link.txt || { echo "shim not in link line" >&2; exit 1; }
bash shim_link.txt || exit 1
ls -lh Hierarchy-Batch
cp -f Hierarchy-Batch /barone/bin/ || exit 1
EOS
sed -i "s/PLACEHOLDER/${SLURM_JOB_ID}/g" "${RUN_DIR}/container_build.sh"
echo "--- build Hierarchy-Batch (${SIF})"
"${APPTAINER}" exec --bind "${SRC}:/src:ro" --bind "${RUN_DIR}:/barone" "${SIF}" bash /barone/container_build.sh > "${RUN_DIR}/logs/build_hierarchy.log" 2>&1 || RC=1
[ -x "${RUN_DIR}/bin/Hierarchy-Batch" ] || { echo "Hierarchy-Batch missing after build" >&2; RC=1; }
[ "$RC" -eq 0 ] || { echo "FATAL: aborting at hierarchy build stage (RC=$RC)" >&2; exit 1; }

# --- helpers: bounded concurrency over background task functions -------------
RUNNING_PIDS=()

throttle_pids() {
  local max_jobs="$1"
  while [ "${#RUNNING_PIDS[@]}" -ge "${max_jobs}" ]; do
    wait "${RUNNING_PIDS[0]}" 2>/dev/null || true
    if [ "${#RUNNING_PIDS[@]}" -le 1 ]; then
      RUNNING_PIDS=()
    else
      RUNNING_PIDS=("${RUNNING_PIDS[@]:1}")
    fi
  done
}

wait_all_pids() {
  local p
  for p in ${RUNNING_PIDS[@]+"${RUNNING_PIDS[@]}"}; do
    wait "${p}" 2>/dev/null || true
  done
  RUNNING_PIDS=()
}

merge_asm_timing() {
  local task_dir="$1" asm_sec="$2"
  "${PY}" - "${task_dir}" "${asm_sec}" <<'PY'
import json, os, sys
task_dir, asm_sec = sys.argv[1], sys.argv[2]
path = os.path.join(task_dir, "timing.json")
data = {}
if os.path.isfile(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            data = loaded
    except Exception:
        data = {}
try:
    data["asm_sec"] = float(asm_sec)
except Exception:
    data["asm_sec"] = 0.0
data.setdefault("prep_sec", 0.0)
with open(path, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(data, fh, indent=2, sort_keys=True)
    fh.write("\n")
PY
}

run_prep_task() {
  local slug="$1" task_dir="$2" mesh_dir="$3" gt_dir="$4" gt_graph="$5" pot_letter="$6" uuids_file="${7:-}"
  local start end rc elapsed_s
  rc=0
  mkdir -p "${task_dir}"
  echo "--- prep ${slug} (pot=${pot_letter} mesh=${mesh_dir})"
  start="$(date +%s.%N)"
  if [ -n "${uuids_file}" ]; then
    bash "${SRC}/hpc/scripts/barone_s4_preprocess_breakage.sh" \
        --mesh-dir "${mesh_dir}" \
        --out-dir "${task_dir}/prep" \
        --sfs-preproc "${PREPROC_DIR}" \
        --mesh-bin "${RUN_DIR}/bin/MeshPreprocessingHeadless" \
        --edge-bin "${RUN_DIR}/bin/EdgeLineExtractionHeadless" \
        --sif "${MESH_SIF}" \
        --py "${PY}" \
        --apt "${APPTAINER}" \
        --gt-dir "${gt_dir}" \
        --gt-graph "${gt_graph}" \
        --uuids-file "${uuids_file}" \
        --pot-letter "${pot_letter}" \
        --floor 50 > "${RUN_DIR}/logs/prep_${slug}.log" 2>&1 || rc=$?
  else
    bash "${SRC}/hpc/scripts/barone_s4_preprocess_breakage.sh" \
        --mesh-dir "${mesh_dir}" \
        --out-dir "${task_dir}/prep" \
        --sfs-preproc "${PREPROC_DIR}" \
        --mesh-bin "${RUN_DIR}/bin/MeshPreprocessingHeadless" \
        --edge-bin "${RUN_DIR}/bin/EdgeLineExtractionHeadless" \
        --sif "${MESH_SIF}" \
        --py "${PY}" \
        --apt "${APPTAINER}" \
        --gt-dir "${gt_dir}" \
        --gt-graph "${gt_graph}" \
        --pot-letter "${pot_letter}" \
        --floor 50 > "${RUN_DIR}/logs/prep_${slug}.log" 2>&1 || rc=$?
  fi
  end="$(date +%s.%N)"
  elapsed_s="$(awk -v s="${start}" -v e="${end}" 'BEGIN{printf "%.3f", e-s}')"
  printf '{"prep_sec": %s, "asm_sec": 0.0}\n' "${elapsed_s}" > "${task_dir}/timing.json"
  if [ "${rc}" -ne 0 ]; then
    echo "WARNING prep ${slug} rc=${rc} (see logs/prep_${slug}.log)" >&2
  fi
  return 0
}

run_asm_task() {
  local slug="$1" task_dir="$2" kind="$3" bid="${4:-}" rep="${5:-}"
  local manifest="${task_dir}/prep/assembly.manifest"
  local n_total n_elig asm_start asm_end asm_outer_rc
  local asm_sec="0.0"
  if [ ! -f "${manifest}" ]; then
    echo "WARNING asm ${slug}: prep manifest missing, skipping assembly/score/render" >&2
    merge_asm_timing "${task_dir}" 0.0
    return 0
  fi

  # Rewrite host paths to container views for the assembler run:
  # ${RUN_DIR} -> /barone, ${STAGE1_PREP_DIR} -> /stage1,
  # ${DATASET} -> /Dataset/SfS_pp.
  "${PY}" - "${manifest}" "${task_dir}/prep/assembly_container.manifest" "${RUN_DIR}" "${STAGE1_PREP_DIR}" "${DATASET}" <<'PY'
import sys
src_path, dst_path, run_dir, stage1_dir, dataset = sys.argv[1:6]
with open(src_path, "r", encoding="utf-8") as fh:
    text = fh.read()
text = text.replace(run_dir, "/barone")
text = text.replace(stage1_dir, "/stage1")
text = text.replace(dataset, "/Dataset/SfS_pp")
with open(dst_path, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(text)
print("container manifest:", dst_path)
PY

  # GT-pose breakline probe (diagnostic only; never gates).
  mkdir -p "${task_dir}/gt_probe"
  "${PY}" "${PIPELINE}" gt-probe \
      --manifest "${manifest}" \
      --out "${task_dir}/gt_probe/probe.json" > "${RUN_DIR}/logs/gt_probe_${slug}.log" 2>&1 \
      || echo "WARNING gt-probe ${slug} failed (see logs/gt_probe_${slug}.log)" >&2

  # Eligible shards: SHARD rows with eligible==1 (awk $4 is the eligible
  # field; in 0-based field numbering that is $3 == 1).
  n_total="$(awk -F '\t' '$1=="SHARD"{c++} END{print c+0}' "${manifest}")"
  n_elig="$(awk -F '\t' '$1=="SHARD" && $4==1{c++} END{print c+0}' "${manifest}")"

  if [ "${n_elig}" -lt 2 ]; then
    echo "--- asm ${slug}: only ${n_elig} eligible shards (< 2), skipping Hierarchy-Batch"
    rm -rf "${task_dir}/prep/assembly"
    mkdir -p "${task_dir}/prep/assembly"
    printf 'no_state 0 0 0 0 0\n' > "${task_dir}/prep/assembly/status.txt"
    printf 'cluster_id\troot_slot\tgraph_score\tslot\tuuid\tadmitted\tdrop_reason\ttransform_file\n' > "${task_dir}/prep/assembly/clusters.tsv"
    printf '0\n' > "${task_dir}/assembly.rc"
  else
    # Clean stale prep/assembly before running Hierarchy-Batch.
    rm -rf "${task_dir}/prep/assembly"
    local task_rel="${task_dir#${RUN_DIR}/}"
    local script="${RUN_DIR}/container_run_${slug}.sh"
    cat > "${script}" <<'EOR'
set -u
mkdir -p /tmp/asm-PLACEHOLDER-__SLUG__ && cd /tmp/asm-PLACEHOLDER-__SLUG__ || exit 1
cp /barone/bin/Hierarchy-Batch . || exit 1
env -u SFS_AXIS_SIGN SFS_MANIFEST=__MANIFEST__ SFS_STAGE_TRACE=1 ./Hierarchy-Batch __N__ > __LOG__ 2>&1
asm_rc=$?
echo "$asm_rc" > __RC__
grep -E "Sherd accuracy|Edge accuracy|Result save finish|Saving transformation" __LOG__ | tail -n 6 || true
exit "$asm_rc"
EOR
    sed -i "s/PLACEHOLDER/${SLURM_JOB_ID}/g" "${script}"
    sed -i "s/__SLUG__/${slug}/g" "${script}"
    sed -i "s|__MANIFEST__|/barone/${task_rel}/prep/assembly_container.manifest|g" "${script}"
    sed -i "s|__LOG__|/barone/${task_rel}/assembly.log|g" "${script}"
    sed -i "s|__RC__|/barone/${task_rel}/assembly.rc|g" "${script}"
    sed -i "s/__N__/${n_total}/g" "${script}"
    echo "--- asm ${slug}: shards=${n_total} eligible=${n_elig}"
    asm_start="$(date +%s.%N)"
    asm_outer_rc=0
    "${APPTAINER}" exec --bind "${SRC}:/src:ro" --bind "${RUN_DIR}:/barone" --bind "${STAGE1_PREP_DIR}:/stage1:ro" --bind "${DATASET}:/Dataset/SfS_pp:ro" "${SIF}" bash "/barone/container_run_${slug}.sh" > "${RUN_DIR}/logs/assembly_${slug}.log" 2>&1 || asm_outer_rc=$?
    asm_end="$(date +%s.%N)"
    asm_sec="$(awk -v s="${asm_start}" -v e="${asm_end}" 'BEGIN{printf "%.3f", e-s}')"
    if [ ! -f "${task_dir}/assembly.rc" ]; then
      printf '%s\n' "${asm_outer_rc}" > "${task_dir}/assembly.rc"
    fi
    rm -rf "/tmp/asm-${SLURM_JOB_ID}-${slug}"
  fi
  merge_asm_timing "${task_dir}" "${asm_sec}"

  # Dual scoring + plate render (Ticket 03 pipeline).
  if [ "${kind}" = "barone" ]; then
    "${PY}" "${PIPELINE}" score-run \
        --manifest "${manifest}" \
        --run-dir "${task_dir}/prep/assembly" \
        --out "${task_dir}/score.json" \
        --nominal-l 250.0 > "${RUN_DIR}/logs/score_${slug}.log" 2>&1 \
        || echo "WARNING score-run ${slug} failed (see logs/score_${slug}.log)" >&2
    "${PY}" "${PIPELINE}" render-assembly \
        --manifest "${manifest}" \
        --run-dir "${task_dir}/prep/assembly" \
        --score-json "${task_dir}/score.json" \
        --out-png "${task_dir}/assembly_plate.png" \
        --nominal-l 250.0 \
        --title-prefix "${bid} (${rep}): " > "${RUN_DIR}/logs/render_${slug}.log" 2>&1 \
        || echo "WARNING render-assembly ${slug} failed (see logs/render_${slug}.log)" >&2
  else
    "${PY}" "${PIPELINE}" score-run \
        --manifest "${manifest}" \
        --run-dir "${task_dir}/prep/assembly" \
        --out "${task_dir}/score.json" > "${RUN_DIR}/logs/score_${slug}.log" 2>&1 \
        || echo "WARNING score-run ${slug} failed (see logs/score_${slug}.log)" >&2
    "${PY}" "${PIPELINE}" render-assembly \
        --manifest "${manifest}" \
        --run-dir "${task_dir}/prep/assembly" \
        --score-json "${task_dir}/score.json" \
        --out-png "${task_dir}/pot_a_control.png" \
        --title-prefix "Blind Pot A: " > "${RUN_DIR}/logs/render_${slug}.log" 2>&1 \
        || echo "WARNING render-assembly ${slug} failed (see logs/render_${slug}.log)" >&2
  fi
  return 0
}

# --- 3. stage ONLY the eight canonical Pot A meshes (zero authors axes) -------
echo "--- stage Pot A meshes"
for i in 1 2 3 4 5 6 7 8; do
  n=$(printf "%02d" "$i")
  cp "${DATASET}/Mesh/Pot_A_Piece_${n}_Mesh.obj" "${RUN_DIR}/out/pot_a_control/input/Mesh/" || RC=1
done
ls -lh "${RUN_DIR}/out/pot_a_control/input/Mesh"
[ "$RC" -eq 0 ] || { echo "FATAL: aborting at Pot A staging stage (RC=$RC)" >&2; exit 1; }

# Breakage list (form, breakage) from the Stage 1 draw in this checkout.
"${PY}" - "${SRC}/.scratch/barone-uneroded/stage1_draw.json" > "${RUN_DIR}/logs/stage1_breakages.tsv" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    draw = json.load(fh)
for b in draw.get("breakages", []):
    print("%s\t%s" % (b["form"], b["breakage"]))
PY

# --- 4. blind preprocessing: Pot A control + 5 breakages x 2 repeats ----------
echo "--- blind preprocessing (max ${MAX_PREP_JOBS} concurrent)"
RUNNING_PIDS=()
run_prep_task pot_a_control "${RUN_DIR}/out/pot_a_control" \
    "${RUN_DIR}/out/pot_a_control/input/Mesh" \
    "${DATASET}/Ground Truth" \
    "${DATASET}/Ground Truth/Pot_A_simple_graph.txt" A "" &
RUNNING_PIDS+=($!)
throttle_pids "${MAX_PREP_JOBS}"

while IFS="$(printf '\t')" read -r FORM BRK; do
  BID="${FORM}_${BRK}"
  UUIDS_FILE=""
  META="${STAGE1_PREP_DIR}/${BID}/breakage_meta.json"
  if [ -f "${META}" ]; then
    CAND_UUIDS="${RUN_DIR}/logs/${BID}_uuids.txt"
    "${PY}" - "${META}" "${CAND_UUIDS}" <<'PY'
import json, sys
try:
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        meta = json.load(fh)
    uuids = meta.get("uuids") if isinstance(meta, dict) else None
except Exception:
    uuids = None
if isinstance(uuids, list) and uuids:
    with open(sys.argv[2], "w", encoding="utf-8", newline="\n") as fh:
        for u in uuids:
            fh.write("%s\n" % (u,))
PY
    if [ -s "${CAND_UUIDS}" ]; then
      UUIDS_FILE="${CAND_UUIDS}"
    else
      echo "WARNING ${BID}: breakage_meta.json has no uuids list; relying on sorted *_Mesh.obj order"
    fi
  fi
  for REP in rep_01 rep_02; do
    run_prep_task "${BID}_${REP}" "${RUN_DIR}/out/breakages/${BID}/${REP}" \
        "${STAGE1_PREP_DIR}/${BID}/${REP}/Mesh" \
        "${STAGE1_PREP_DIR}/${BID}/${REP}/GT" \
        "${STAGE1_PREP_DIR}/${BID}/contact_graph.txt" Q "${UUIDS_FILE}" &
    RUNNING_PIDS+=($!)
    throttle_pids "${MAX_PREP_JOBS}"
  done
done < "${RUN_DIR}/logs/stage1_breakages.tsv"
wait_all_pids
echo "--- blind preprocessing done (11 tasks launched)"

# --- 5. assembly + scoring + rendering (max ${MAX_ASM_JOBS} concurrent) -------
echo "--- assembly/score/render (max ${MAX_ASM_JOBS} concurrent)"
RUNNING_PIDS=()
run_asm_task pot_a_control "${RUN_DIR}/out/pot_a_control" pota "" "" &
RUNNING_PIDS+=($!)
throttle_pids "${MAX_ASM_JOBS}"

while IFS="$(printf '\t')" read -r FORM BRK; do
  BID="${FORM}_${BRK}"
  for REP in rep_01 rep_02; do
    run_asm_task "${BID}_${REP}" "${RUN_DIR}/out/breakages/${BID}/${REP}" barone "${BID}" "${REP}" &
    RUNNING_PIDS+=($!)
    throttle_pids "${MAX_ASM_JOBS}"
  done
done < "${RUN_DIR}/logs/stage1_breakages.tsv"
wait_all_pids
echo "--- assembly/score/render done"

# --- 6. Stage 1 gate report; exit with its exit code ---------------------------
echo "--- stage1 report"
REPORT_RC=0
"${PY}" "${REPORTER}" --run-root "${RUN_DIR}/out" \
    --draw-json "${SRC}/.scratch/barone-uneroded/stage1_draw.json" \
    --forms-symmetry "${SRC}/.scratch/barone-uneroded/forms_symmetry.tsv" \
    --out-dir "${RUN_DIR}/out" \
    --floor 50 \
    --nominal-l 250.0 || REPORT_RC=$?
echo "stage1 report rc=${REPORT_RC}"
exit "${REPORT_RC}"
