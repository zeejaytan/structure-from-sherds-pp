#!/usr/bin/env bash
#SBATCH --account=punim2657
#SBATCH --partition=sapphire
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=04:00:00
#SBATCH --job-name=barone_s4_blind_pota
# Barone S4 Ticket 03: blind Pot A end-to-end gate.
#   1. node-local checkout of exactly SOURCE_COMMIT (run_from_commit.sh);
#   2. sfs_axes at e43c145957b1b7352737c13240e48a0d8aa8acf2 from a git
#      archive of /data/gpfs/projects/punim2657/sfs_preprocessing into
#      /tmp/preproc-<jobid> (never edited, never authored here);
#   3. build Mesh/Edge headless binaries in pcl_191_nurbs.sif and
#      Hierarchy-Batch (Ticket 02 shim recipe) in sfs_pristine_assembly.sif;
#   4. stage ONLY Mesh/Pot_A_Piece_01..08_Mesh.obj (zero authors axes),
#      blind preprocessing, GT-pose probe (diagnostic), assembly with
#      env -u SFS_AXIS_SIGN, dual scoring + plate render;
#   5. gate: assembler CountResult 8/8 + 15/15 AND scorer oriented_90==8
#      AND paper_edges==15. Probe rates are reported, never gated.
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
CANONICAL="${CANONICAL:-${MAIN}/sfspreproc-docker}"
SOURCE_COMMIT="${SOURCE_COMMIT:-$(git -C "${CANONICAL}" rev-parse HEAD)}"
RUN_DIR="${RUN_DIR:-${MAIN}/barone_s4_blind_${SLURM_JOB_ID}}"
PIPELINE=""

cleanup_tmp() {
  rm -rf "${PREPROC_DIR}" "/tmp/pb-build-${SLURM_JOB_ID}" "/tmp/mb-build-${SLURM_JOB_ID}"
}

mkdir -p "${RUN_DIR}/out/gt_probe" "${RUN_DIR}/out/prep" "${RUN_DIR}/input/Mesh" "${RUN_DIR}/bin" "${RUN_DIR}/logs"
echo "--- barone_s4_blind_pota job ${SLURM_JOB_ID}"
echo "canonical=${CANONICAL}"
echo "source_commit=${SOURCE_COMMIT}"
echo "run_dir=${RUN_DIR}"
echo "dataset=${DATASET}"

# Node-local checkout of exactly SOURCE_COMMIT; removed when the job exits.
source /data/gpfs/projects/punim2657/agent/pr-workspace/scripts/run_from_commit.sh \
    "${CANONICAL}" "${SOURCE_COMMIT}" "${RUN_DIR}" || { echo "FATAL: run_from_commit failed" >&2; exit 1; }
trap 'cleanup_tmp; run_from_commit_cleanup' EXIT
PIPELINE="${SRC}/hpc/analysis/barone_s4_pipeline.py"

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

# --- 3. stage ONLY the eight canonical meshes (zero authors axes) -------------
echo "--- stage Pot A meshes"
for i in 1 2 3 4 5 6 7 8; do
  n=$(printf "%02d" "$i")
  cp "${DATASET}/Mesh/Pot_A_Piece_${n}_Mesh.obj" "${RUN_DIR}/input/Mesh/" || RC=1
done
ls -lh "${RUN_DIR}/input/Mesh"

# --- 4. blind preprocessing (ground truth only reaches the manifest step) -----
echo "--- blind preprocessing"
bash "${SRC}/hpc/scripts/barone_s4_preprocess_breakage.sh" \
    --mesh-dir "${RUN_DIR}/input/Mesh" \
    --out-dir "${RUN_DIR}/out/prep" \
    --sfs-preproc "${PREPROC_DIR}" \
    --mesh-bin "${RUN_DIR}/bin/MeshPreprocessingHeadless" \
    --edge-bin "${RUN_DIR}/bin/EdgeLineExtractionHeadless" \
    --sif "${MESH_SIF}" \
    --py "${PY}" \
    --apt "${APPTAINER}" \
    --gt-dir "${DATASET}/Ground Truth" \
    --gt-graph "${DATASET}/Ground Truth/Pot_A_simple_graph.txt" \
    --pot-letter A \
    --floor 50 > "${RUN_DIR}/logs/preprocess.log" 2>&1 || RC=1
[ -f "${RUN_DIR}/out/prep/assembly.manifest" ] || { echo "FATAL: prep manifest missing" >&2; RC=1; }
[ "$RC" -eq 0 ] || { echo "FATAL: aborting at preprocess stage (RC=$RC)" >&2; exit 1; }

# Rewrite host paths to container views for the assembler run.
"${PY}" - "${RUN_DIR}/out/prep/assembly.manifest" "${RUN_DIR}/out/prep/assembly_container.manifest" "${RUN_DIR}" "${DATASET}" <<'PY'
import sys
src_path, dst_path, run_dir, dataset = sys.argv[1:5]
with open(src_path, "r", encoding="utf-8") as fh:
    text = fh.read()
text = text.replace(run_dir, "/barone")
text = text.replace(dataset, "/Dataset/SfS_pp")
with open(dst_path, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(text)
print("container manifest:", dst_path)
PY
[ -f "${RUN_DIR}/out/prep/assembly_container.manifest" ] || RC=1

# --- 5. GT-pose breakline probe (diagnostic only; never gates) ---------------
echo "--- gt-pose probe"
"${PY}" "${PIPELINE}" gt-probe \
    --manifest "${RUN_DIR}/out/prep/assembly.manifest" \
    --out "${RUN_DIR}/out/gt_probe/probe.json" > "${RUN_DIR}/logs/gt_probe.log" 2>&1 || RC=1

# --- 6. assembly in the pristine container (no SFS_AXIS_SIGN) -----------------
rm -rf "${RUN_DIR}/out/prep/assembly"
cat > "${RUN_DIR}/container_run.sh" <<'EOR'
set -u
mkdir -p /tmp/pb-build-PLACEHOLDER && cd /tmp/pb-build-PLACEHOLDER || exit 1
cp /barone/bin/Hierarchy-Batch . || exit 1
env -u SFS_AXIS_SIGN SFS_MANIFEST=/barone/out/prep/assembly_container.manifest SFS_STAGE_TRACE=1 ./Hierarchy-Batch 8 > /barone/out/assembly.log 2>&1
asm_rc=$?
echo "$asm_rc" > /barone/out/assembly.rc
grep -E "Sherd accuracy|Edge accuracy|Result save finish|Saving transformation" /barone/out/assembly.log | tail -n 6 || true
exit "$asm_rc"
EOR
sed -i "s/PLACEHOLDER/${SLURM_JOB_ID}/g" "${RUN_DIR}/container_run.sh"
echo "--- assembly (${SIF})"
"${APPTAINER}" exec --bind "${SRC}:/src:ro" --bind "${RUN_DIR}:/barone" --bind "${DATASET}:/Dataset/SfS_pp:ro" "${SIF}" bash /barone/container_run.sh > "${RUN_DIR}/logs/assembly_outer.log" 2>&1 || RC=1

# --- 7. dual scoring + plate ---------------------------------------------------
echo "--- score + render"
"${PY}" "${PIPELINE}" score-run \
    --manifest "${RUN_DIR}/out/prep/assembly.manifest" \
    --run-dir "${RUN_DIR}/out/prep/assembly" \
    --out "${RUN_DIR}/out/score.json" > "${RUN_DIR}/logs/score.log" 2>&1 || RC=1
"${PY}" "${PIPELINE}" render-assembly \
    --manifest "${RUN_DIR}/out/prep/assembly.manifest" \
    --run-dir "${RUN_DIR}/out/prep/assembly" \
    --score-json "${RUN_DIR}/out/score.json" \
    --out-png "${RUN_DIR}/out/pota_blind_assembly.png" \
    --title-prefix "Blind Pot A: " > "${RUN_DIR}/logs/render.log" 2>&1 || RC=1

# --- 8. gate report --------------------------------------------------------------
echo "--- gate"
"${PY}" - "${RUN_DIR}" <<'PY'
import json, os, re, sys
run_dir = sys.argv[1]
log_path = os.path.join(run_dir, "out", "assembly.log")
rc_path = os.path.join(run_dir, "out", "assembly.rc")
score_path = os.path.join(run_dir, "out", "score.json")
png_path = os.path.join(run_dir, "out", "pota_blind_assembly.png")
report_path = os.path.join(run_dir, "out", "gate_report.txt")
probe_path = os.path.join(run_dir, "out", "gt_probe", "probe.json")
lines = []
ok = True
def check(name, passed, detail):
    global ok
    lines.append("%s %s: %s" % ("PASS" if passed else "FAIL", name, detail))
    if not passed:
        ok = False
asm_rc = None
if os.path.isfile(rc_path):
    try:
        with open(rc_path, "r", encoding="utf-8") as fh:
            asm_rc = int(fh.read().strip())
    except Exception:
        asm_rc = None
check("assembler exit code == 0", asm_rc == 0, str(asm_rc))
text = ""
if os.path.isfile(log_path):
    with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
def acc(key):
    m = re.search(re.escape(key) + r"\s*:\s*(\d+)\s*/\s*(\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else None
sherd = acc("Sherd accuracy")
edge = acc("Edge accuracy")
check("assembler sherd accuracy 8/8", sherd == (8, 8), str(sherd))
check("assembler edge accuracy 15/15", edge == (15, 15), str(edge))
score = {}
if os.path.isfile(score_path):
    with open(score_path, "r", encoding="utf-8") as fh:
        score = json.load(fh)
check("scorer oriented_90 == 8", score.get("oriented_90") == 8, str(score.get("oriented_90")))
check("scorer paper_edges == 15", score.get("paper_edges") == 15, str(score.get("paper_edges")))
check("assembly plate png exists", os.path.isfile(png_path), png_path)
lines.append("INFO scorer oriented_30: %s (not gated)" % str(score.get("oriented_30")))
if os.path.isfile(probe_path):
    try:
        with open(probe_path, "r", encoding="utf-8") as fh:
            probe = json.load(fh)
        lines.append("probe (diagnostic, not gated): admitted %s/%s seam_2mm %s normal_agree %s same_face %s pairs_tested %s" % (
            probe.get("n_admitted"), probe.get("n_sherds"),
            probe.get("seam_2mm_pass_rate"), probe.get("normal_agree_rate"),
            probe.get("same_face_agree_rate"), probe.get("contact_pairs_tested")))
    except Exception as exc:
        lines.append("probe (diagnostic, not gated): unreadable (%s)" % exc)
verdict = "GATE PASS" if ok else "GATE FAIL"
lines.append(verdict)
report = "\n".join(lines) + "\n"
with open(report_path, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(report)
print(report, end="")
sys.exit(0 if ok else 1)
PY
GATE_RC=$?
if [ "$GATE_RC" -ne 0 ]; then
  echo "GATE FAILED (rc=$GATE_RC)" >&2
  exit 1
fi
echo "blind Pot A gate passed (stage RC=$RC)"
exit "$RC"
