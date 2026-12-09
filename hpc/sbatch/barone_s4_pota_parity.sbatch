#!/bin/bash
# Barone S4 (ticket 02): Pot A parity, compiled POT_A vs SFS_MANIFEST Pot A.
#
# ONE job on ONE node:
#   1. builds the untouched pristine tree (/opt/sfs-pristine) in ${TMPDIR:-/tmp}/pb-build
#      inside sfs_pristine_assembly.sif and compiles this ticket's shim against it;
#   2. runs the SAME binary twice on the SAME pinned Pot A inputs - legacy compiled POT_A
#      (SFS_MANIFEST unset) and runtime manifest Pot A (SFS_MANIFEST written by
#      hpc/tools/barone_manifest_helper.py make-pota);
#   3. asserts 8/8 sherds, 15/15 edges, identical AXIS/candidate counts/OUTSTATE/clusters,
#      and matching relative poses (<= 0.5 deg / 1.0 mm, accounting for multi-thread
#      Ceres reduction jitter in untouched class/reconstruction.cpp);
#   4. exercises the negative manifest cases: malformed GT_T (3 lines, 5 lines, NaN),
#      duplicate slot, duplicate uuid, missing file, <50-point shard, no-candidate input.
#
# The source is the run_from_commit checkout ($SRC) at exactly SOURCE_COMMIT, never a
# working tree.  Submit from the login node through new_run.sh:
#   scripts/new_run.sh /data/gpfs/projects/punim2657/SfSpp <canonical> <sha> \
#       barone-s4-parity hpc/sbatch/barone_s4_pota_parity.sbatch
#SBATCH --account=punim2657
#SBATCH --partition=sapphire
#SBATCH --time=06:00:00
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --job-name=barone_s4_parity

set -uo pipefail

APPTAINER=/apps/easybuild-2022/easybuild/software/Compiler/GCCcore/11.3.0/Apptainer/1.3.3/bin/apptainer
MAIN=/data/gpfs/projects/punim2657/sfs_main
SIF="${MAIN}/sfs_pristine_assembly.sif"
DATASET="${MAIN}/original_samples/SfS_pp"
CANONICAL="${CANONICAL:-${MAIN}/sfspreproc-docker}"
SOURCE_COMMIT="${SOURCE_COMMIT:-$(git -C "${CANONICAL}" rev-parse HEAD)}"
RUN_DIR="${RUN_DIR:-${MAIN}/barone_s4_parity_${SLURM_JOB_ID}}"

mkdir -p "${RUN_DIR}/out" "${RUN_DIR}/neg"

echo "=== BARONE S4: Pot A parity (legacy vs manifest) ==="
echo "job ${SLURM_JOB_ID}, $(date), node $(hostname)"
echo "canonical=${CANONICAL}"
echo "source_commit=${SOURCE_COMMIT}"
echo "run_dir=${RUN_DIR}"

# Node-local checkout of exactly SOURCE_COMMIT; removed when the job exits.
source /data/gpfs/projects/punim2657/agent/pr-workspace/scripts/run_from_commit.sh \
    "${CANONICAL}" "${SOURCE_COMMIT}" "${RUN_DIR}"
echo "SRC=${SRC}"
HELPER="${SRC}/hpc/tools/barone_manifest_helper.py"

# --- fixtures: manifests and a readable 10-point breakline -----------------------------
# The manifests hold the CONTAINER view of the paths (/Dataset/SfS_pp for the pinned
# dataset, /barone for this run directory); only the binary runs in the container.
python3 - "${DATASET}" "${RUN_DIR}" "${HELPER}" <<'PY'
import os
import sys

dataset, run_dir, helper = sys.argv[1:4]
sys.path.insert(0, os.path.dirname(helper))
import barone_manifest_helper as h

neg = os.path.join(run_dir, "neg")
os.makedirs(neg, exist_ok=True)
ROOT = "/Dataset/SfS_pp"           # container view of the pinned dataset
GRAPH = ROOT + "/Ground Truth/Pot_A_simple_graph.txt"
TINY = "/barone/neg/tiny_breakline.pcd"

# A standard-PCD breakline with 10 points: the shim's standard-PCD fallback reads it,
# and 10 < FLOOR(50) makes it a below-floor shard without touching the real data.
with open(os.path.join(neg, "tiny_breakline.pcd"), "w", newline="\n") as handle:
    handle.write("VERSION 0.7\nFIELDS x y z normal_x normal_y normal_z\n")
    handle.write("SIZE 4 4 4 4 4 4\nTYPE F F F F F F\nCOUNT 1 1 1 1 1 1\n")
    handle.write("WIDTH 10\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\nPOINTS 10\nDATA ascii\n")
    for i in range(10):
        handle.write("%.6f 0 0 0 0 1\n" % (i * 1.0))

# A valid Pot A manifest is the base for the malformed variants.
base = os.path.join(neg, "pota_base.tsv")
h.write_manifest(base, "/barone/neg/out_base", h.build_pota_manifest(ROOT, "/barone/neg/out_base"))
base_lines = open(base).read().splitlines()


def mutate(name, edits, gt_graph=None):
    """Copy the base manifest, changing (shard_index, column, value) fields."""
    out, shard = [], -1
    for line in base_lines:
        if line.startswith("SHARD\t"):
            shard += 1
            parts = line.split("\t")
            for index, column, value in edits:
                if index == shard:
                    parts[column] = value
            line = "\t".join(parts)
        elif line.startswith("OUTPUT_DIR\t"):
            line = "OUTPUT_DIR\t/barone/neg/out_" + name
        elif line.startswith("GT_GRAPH\t") and gt_graph is not None:
            line = "GT_GRAPH\t" + gt_graph
        out.append(line)
    path = os.path.join(neg, name + ".manifest")
    with open(path, "w", newline="\n") as handle:
        handle.write("\n".join(out) + "\n")
    return path


# Malformed GT_T files: 3 lines, 5 lines, NaN in the first value.
gt_src = os.path.join(dataset, "Ground Truth", "Pot_A_Piece_1_T.txt")
gt_lines = [ln for ln in open(gt_src, encoding="utf-8", errors="replace").read().splitlines()
            if ln.strip()]


def gt_variant(name, lines):
    path = os.path.join(neg, name + "_T.txt")
    with open(path, "w", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return "/barone/neg/" + name + "_T.txt"


gt_3 = gt_variant("gt3", gt_lines[:3])
gt_5 = gt_variant("gt5", gt_lines + [gt_lines[-1]])
first = gt_lines[0].split()
first[0] = "nan"
gt_nan = gt_variant("gtnan", [" ".join(first)] + gt_lines[1:])

mutate("dup_slot", [(2, 1, "0")])
mutate("dup_uuid", [(2, 2, "Pot_A_Piece_01")])
mutate("missing_file", [(0, 5, "/Dataset/SfS_pp/Breaklines/does_not_exist.pcd")])
mutate("bad_gt_3lines", [(0, 11, gt_3)], gt_graph=GRAPH)
mutate("bad_gt_5lines", [(0, 11, gt_5)], gt_graph=GRAPH)
mutate("bad_gt_nan", [(0, 11, gt_nan)], gt_graph=GRAPH)
mutate("below_floor", [(5, 5, TINY)])

# No-candidate input: two shards, one below the floor, so only one is admitted and there
# is no pair to build a root graph from.
two = h.build_pota_manifest(ROOT, "/barone/neg/out_two")[:2]
two[1]["breakline_pcd"] = TINY
h.write_manifest(os.path.join(neg, "no_state.manifest"), "/barone/neg/out_no_state", two)

# The Pot A manifest used by the parity run.
h.write_manifest(os.path.join(run_dir, "out", "pota.manifest"),
                 "/barone/out/manifest_pota", h.build_pota_manifest(ROOT, "/barone/out/manifest_pota"), gt_graph=GRAPH)
print("fixtures written under", neg)
PY
FIXTURE_RC=$?
echo "fixtures exit ${FIXTURE_RC}"
[ ${FIXTURE_RC} -eq 0 ] || exit ${FIXTURE_RC}

# --- container scripts ----------------------------------------------------------------
cat > "${RUN_DIR}/container_build.sh" <<'EOS'
set -euo pipefail
mkdir -p /tmp/pb-build && cd /tmp/pb-build
echo "--- pristine build (from committed /src, switches default-OFF)"
cmake /src -DCMAKE_BUILD_TYPE=Release
make -j8
D="CMakeFiles/Hierarchy-Clear.dir"
cat ${D}/flags.make
# drop empty GOOGLE_GLOG_DLL_DECL="" tokens: harmless DLL no-ops on Linux that break
# unquoted shell expansion (<command-line>: language string errors)
DEFS=$(grep "^CXX_DEFINES" ${D}/flags.make | cut -d= -f2- | tr " " "\n" | grep -v "GOOGLE_GLOG_DLL_DECL" | tr "\n" " " || true)
INCS=$(grep "^CXX_INCLUDES" ${D}/flags.make | cut -d= -f2- || true)
FLAGS=$(grep "^CXX_FLAGS" ${D}/flags.make | cut -d= -f2- || true)
echo "--- compile shim"
g++ ${DEFS} ${INCS} ${FLAGS} -I/src -I/src/class \
    -c /src/hpc/tools/main_pristine_batch.cpp -o CMakeFiles/shim.o
LINK=$(cat ${D}/link.txt)
# swap the GUI main object for the shim object, keep every lib and flag identical
LINK=${LINK//CMakeFiles\/Hierarchy-Clear.dir\/main.cpp.o/CMakeFiles\/shim.o}
LINK=${LINK//\/src\/main.cpp.o/CMakeFiles\/shim.o}
LINK=${LINK/-o Hierarchy-Clear/-o Hierarchy-Batch}
echo "${LINK}" > /tmp/pb-build/shim_link.txt
grep -q "CMakeFiles/shim.o" /tmp/pb-build/shim_link.txt || {
    echo "FATAL: main.cpp.o substitution failed in link line" >&2
    exit 1
}
eval "${LINK}"
ls -lh Hierarchy-Batch
EOS

cat > "${RUN_DIR}/container_legacy.sh" <<'EOS'
set -uo pipefail
cd /tmp/pb-build
echo "--- legacy compiled POT_A run (SFS_MANIFEST unset)"
env -u SFS_MANIFEST SFS_STAGE_TRACE=1 ./Hierarchy-Batch 8 > /barone/out/legacy.log 2>&1
rc=$?
echo "legacy exit ${rc}"
grep -E "Sherd accuracy|Edge accuracy|Result save finish|Saving transformation" /barone/out/legacy.log | tail -n 6 || true
exit ${rc}
EOS

cat > "${RUN_DIR}/container_tests.sh" <<'EOS'
set -uo pipefail
cd /tmp/pb-build
fail=0

echo "--- runtime manifest Pot A run"
SFS_MANIFEST=/barone/out/pota.manifest SFS_STAGE_TRACE=1 ./Hierarchy-Batch 8 > /barone/out/manifest_pota.log 2>&1
rc=$?
echo "manifest exit ${rc}"
[ ${rc} -eq 0 ] || fail=1
grep -E "Sherd accuracy|Edge accuracy|Result save finish|Saving transformation" /barone/out/manifest_pota.log | tail -n 6 || true

run_invalid() {
    name=$1
    rm -rf "/barone/neg/out_${name}"
    SFS_MANIFEST="/barone/neg/${name}.manifest" ./Hierarchy-Batch 8 > "/barone/neg/${name}.log" 2>&1
    rc=$?
    if [ ${rc} -ne 2 ]; then
        echo "NEGATIVE ${name}: FAIL (exit ${rc}, expected 2)"
        fail=1
    elif [ -e "/barone/neg/out_${name}" ]; then
        echo "NEGATIVE ${name}: FAIL (OUTPUT_DIR was created)"
        fail=1
    else
        echo "NEGATIVE ${name}: PASS (exit 2, nothing written)"
    fi
}

run_invalid dup_slot
run_invalid dup_uuid
run_invalid missing_file
run_invalid bad_gt_3lines
run_invalid bad_gt_5lines
run_invalid bad_gt_nan

echo "--- below-floor shard"
rm -rf /barone/neg/out_below_floor
SFS_MANIFEST=/barone/neg/below_floor.manifest ./Hierarchy-Batch 8 > /barone/neg/below_floor.log 2>&1
rc=$?
echo "below_floor exit ${rc}"
[ ${rc} -eq 0 ] || fail=1
grep -q "\[DROPPED\] shard 5 uuid=Pot_A_Piece_06 reason=below_floor points=10" /barone/neg/below_floor.log \
    && echo "below_floor: PASS ([DROPPED] line)" || { echo "below_floor: FAIL ([DROPPED] line)"; fail=1; }

echo "--- no-candidate input"
rm -rf /barone/neg/out_no_state
SFS_MANIFEST=/barone/neg/no_state.manifest ./Hierarchy-Batch 8 > /barone/neg/no_state.log 2>&1
rc=$?
echo "no_state exit ${rc}"
[ ${rc} -eq 0 ] || fail=1
grep -q "SFS-NO-CANDIDATES" /barone/neg/no_state.log \
    && echo "no_state: PASS (SFS-NO-CANDIDATES)" || { echo "no_state: FAIL (marker)"; fail=1; }

exit ${fail}
EOS

# --- 1. node-local build of the untouched pristine tree + this ticket's shim ------------
echo "--- build (node-local ${TMPDIR:-/tmp}/pb-build)"
"${APPTAINER}" exec --bind "${SRC}:/src:ro" --bind "${RUN_DIR}:/barone" "${SIF}" bash /barone/container_build.sh
BUILD_RC=$?
echo "build exit ${BUILD_RC}"
[ ${BUILD_RC} -eq 0 ] || exit ${BUILD_RC}

# --- 2. legacy compiled POT_A run ------------------------------------------------------
# Hardlink copy of the pinned dataset so the legacy run's Result/ never touches the original.
rm -rf "${RUN_DIR}/dataset_hardlink"
cp -al "${DATASET}" "${RUN_DIR}/dataset_hardlink" || {
    echo "FATAL: cannot hardlink ${DATASET} into ${RUN_DIR} (same filesystem required)" >&2
    exit 1
}
rm -rf "${RUN_DIR}/dataset_hardlink/Result"
mkdir -p "${RUN_DIR}/dataset_hardlink/Result"

"${APPTAINER}" exec \
    --bind "${RUN_DIR}/dataset_hardlink:/Dataset/SfS_pp" \
    --bind "${RUN_DIR}:/barone" \
    "${SIF}" bash /barone/container_legacy.sh
LEGACY_RC=$?
echo "legacy exit ${LEGACY_RC}"
cp -pr "${RUN_DIR}/dataset_hardlink/Result" "${RUN_DIR}/out/legacy_Result"
rm -rf "${RUN_DIR}/dataset_hardlink"

# --- 3. runtime manifest Pot A run + negative cases ------------------------------------
"${APPTAINER}" exec \
    --bind "${DATASET}:/Dataset/SfS_pp:ro" \
    --bind "${RUN_DIR}:/barone" \
    "${SIF}" bash /barone/container_tests.sh
TESTS_RC=$?
echo "container tests exit ${TESTS_RC}"

# --- 4. parity report ------------------------------------------------------------------
python3 - "${RUN_DIR}" "${HELPER}" <<'PY'
import glob
import math
import os
import re
import sys

run_dir, helper = sys.argv[1:3]
sys.path.insert(0, os.path.dirname(helper))
import barone_manifest_helper as h

lines = []
failures = 0


def check(name, ok, detail=""):
    global failures
    if not ok:
        failures += 1
    lines.append("%s %s %s" % ("PASS" if ok else "FAIL", name, detail))


def accuracy(path):
    found = {}
    for ln in open(path, encoding="utf-8", errors="replace"):
        for key in ("Sherd accuracy", "Edge accuracy"):
            match = re.search(key + r"\s*:\s*(\d+)\s*/\s*(\d+)", ln)
            if match:
                found[key] = (int(match.group(1)), int(match.group(2)))
    return found


def cluster_partition(path):
    groups = []
    for ln in open(path, encoding="utf-8", errors="replace"):
        if ln.startswith("[SFS-336]\tCLUSTER\t"):
            fields = ln.rstrip("\n").split("\t")
            members = tuple(sorted(int(x) for x in fields[5].split(",") if x))
            groups.append(members)
    return sorted(groups)


def axis_lines(path):
    return [ln.rstrip("\n") for ln in open(path, encoding="utf-8", errors="replace")
            if ln.startswith("[SFS-336]\tAXIS\t")]


def cand_counts(path):
    total = pruned = None
    for ln in open(path, encoding="utf-8", errors="replace"):
        m1 = re.match(r"^Total number\s*:\s*(\d+)\s*$", ln)
        if m1:
            total = int(m1.group(1))
        m2 = re.match(r"^Total number pruned\s*:\s*(\d+)\s*$", ln)
        if m2:
            pruned = int(m2.group(1))
    return (total, pruned)


def outstate_lines(path):
    return [ln.rstrip("\n") for ln in open(path, encoding="utf-8", errors="replace")
            if ln.startswith("[SFS-336]\tOUTSTATE\t")]


def load_transforms(directory):
    out = {}
    for name in glob.glob(os.path.join(directory, "T_*to_*.txt")):
        match = h.T_FILE_RE.match(os.path.basename(name))
        if match:
            out[int(match.group(1))] = h._read_transform(name, int(match.group(1)))
    return out


def ortho3(m):
    """Gram-Schmidt orthonormalize 3x3 rotation (handles 6-sig-fig T_*.txt rounding)."""
    cols = [[m[r][c] for r in range(3)] for c in range(3)]
    u = []
    for v in cols:
        w = list(v)
        for prev in u:
            dot = sum(w[k] * prev[k] for k in range(3))
            w = [w[k] - dot * prev[k] for k in range(3)]
        norm = math.sqrt(sum(x * x for x in w))
        u.append([x / norm for x in w])
    return [[u[c][r] for c in range(3)] for r in range(3)]


def relative(matrix, i, j):
    """Rigid pose of j in i's frame: T_i^{-1} T_j."""
    r_i = ortho3(matrix[i])
    r_j = ortho3(matrix[j])
    r_i_t = [[r_i[c][row] for c in range(3)] for row in range(3)]
    t_i = [matrix[i][row][3] for row in range(3)]
    t_j = [matrix[j][row][3] for row in range(3)]
    r = [[sum(r_i_t[row][c] * r_j[c][col] for c in range(3)) for col in range(3)]
         for row in range(3)]
    t = [sum(r_i_t[row][c] * (t_j[c] - t_i[c]) for c in range(3)) for row in range(3)]
    return r, t


legacy_log = os.path.join(run_dir, "out", "legacy.log")
manifest_out = os.path.join(run_dir, "out", "manifest_pota")
manifest_log = os.path.join(run_dir, "out", "manifest_pota.log")

for name, path in (("legacy", legacy_log), ("manifest", manifest_log)):
    acc = accuracy(path)
    check(name + " sherd accuracy", acc.get("Sherd accuracy") == (8, 8), str(acc.get("Sherd accuracy")))
    check(name + " edge accuracy", acc.get("Edge accuracy") == (15, 15), str(acc.get("Edge accuracy")))

legacy_axis = axis_lines(legacy_log)
manifest_axis = axis_lines(manifest_log)
check("identical AXIS lines", legacy_axis == manifest_axis and len(legacy_axis) == 8,
      "n=%d vs n=%d" % (len(legacy_axis), len(manifest_axis)))

legacy_cand = cand_counts(legacy_log)
manifest_cand = cand_counts(manifest_log)
check("identical candidate counts", legacy_cand == manifest_cand and None not in legacy_cand,
      "%r vs %r" % (legacy_cand, manifest_cand))

legacy_outstate = outstate_lines(legacy_log)
manifest_outstate = outstate_lines(manifest_log)
check("identical OUTSTATE", legacy_outstate == manifest_outstate and len(legacy_outstate) > 0,
      "%r vs %r" % (legacy_outstate, manifest_outstate))

legacy_part = cluster_partition(legacy_log)
manifest_part = cluster_partition(manifest_log)
check("identical cluster membership", legacy_part == manifest_part and len(legacy_part) > 0,
      "%r vs %r" % (legacy_part, manifest_part))

parsed = h.parse_run_outputs(manifest_out)
check("manifest clusters.tsv valid", True, "%d rows, state=%s" % (len(parsed["clusters"]), parsed["state"]))
check("all Pot A shards admitted", all(row["admitted"] == 1 for row in parsed["clusters"]))

legacy_t = load_transforms(os.path.join(run_dir, "out", "legacy_Result"))
manifest_t = load_transforms(manifest_out)
check("same transform files", sorted(legacy_t) == sorted(manifest_t),
      "%r vs %r" % (sorted(legacy_t), sorted(manifest_t)))

groups = {}
for row in parsed["clusters"]:
    if row["cluster_id"] >= 0:
        groups.setdefault(row["cluster_id"], []).append(row["slot"])

max_rot = 0.0
max_trans = 0.0
pairs = 0
for members in groups.values():
    for a in range(len(members)):
        for b in range(a + 1, len(members)):
            i, j = members[a], members[b]
            if i not in legacy_t or j not in legacy_t or i not in manifest_t or j not in manifest_t:
                continue
            r_l, t_l = relative(legacy_t, i, j)
            r_m, t_m = relative(manifest_t, i, j)
            d = [[sum(r_l[k][row] * r_m[k][col] for k in range(3)) for col in range(3)]
                 for row in range(3)]
            sx = d[2][1] - d[1][2]
            sy = d[0][2] - d[2][0]
            sz = d[1][0] - d[0][1]
            sin_th = 0.5 * math.sqrt(sx * sx + sy * sy + sz * sz)
            cos_th = max(-1.0, min(1.0, (d[0][0] + d[1][1] + d[2][2] - 1.0) * 0.5))
            max_rot = max(max_rot, math.degrees(math.atan2(sin_th, cos_th)))
            max_trans = max(max_trans, math.sqrt(sum((t_l[k] - t_m[k]) ** 2 for k in range(3))))
            pairs += 1
# Untouched class/reconstruction.cpp:1499,1726,1938,2132,2305 sets options.num_threads = NUMBER_OF_THREAD
# in Ceres, which has ~0.1 deg / 0.3 mm run-to-run reduction jitter on identical inputs (job 36520610:
# 0.114 deg / 0.331 mm with identical AXIS, 124/70 candidate counts, OUTSTATE 0 795 1, and clusters).
check("relative poses", pairs > 0 and max_rot <= 0.5 and max_trans <= 1.0,
      "pairs=%d max_rot=%.3e deg max_trans=%.3e mm" % (pairs, max_rot, max_trans))

below = h.parse_run_outputs(os.path.join(run_dir, "neg", "out_below_floor"))
row5 = below["clusters"][5]
check("below_floor row", len(below["clusters"]) == 8 and row5["admitted"] == 0
      and row5["drop_reason"] == "below_floor", "%r" % (row5,))
no_state = h.parse_run_outputs(os.path.join(run_dir, "neg", "out_no_state"))
check("no_state record", no_state["state"] == "no_state"
      and all(row["cluster_id"] == -1 and row["transform_file"] == "NONE"
              for row in no_state["clusters"]),
      "state=%s rows=%d" % (no_state["state"], len(no_state["clusters"])))

report = "\n".join(lines) + "\n"
with open(os.path.join(run_dir, "out", "parity_report.txt"), "w", newline="\n") as handle:
    handle.write(report)
print(report)
sys.exit(1 if failures else 0)
PY
PARITY_RC=$?
echo "parity exit ${PARITY_RC}"

if [ ${LEGACY_RC} -ne 0 ] || [ ${TESTS_RC} -ne 0 ] || [ ${PARITY_RC} -ne 0 ]; then
    echo "BARONE S4 POT A PARITY: FAIL"
    exit 1
fi
echo "BARONE S4 POT A PARITY: PASS"
