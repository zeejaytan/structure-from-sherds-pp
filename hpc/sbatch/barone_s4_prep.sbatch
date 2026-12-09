#!/bin/bash
# barone-uneroded ticket 01 (S4): whole-form symmetry gate, frozen draw manifests,
# and Stage 1 breakage prep (posed meshes + GT transforms + contact graph).
#
# Reads the fetch run's zips in place (nothing unpacked) and writes to $RUN_DIR/out:
#   forms/forms_symmetry.tsv, forms/forms_symmetry.json, forms/renders/class_N.png
#   frozen/stage1_draw.json (+ .sha256), frozen/stage2_draw_25.json (+ .sha256),
#   frozen/stage2_draw_50.json (+ .sha256)
#   stage1/<form>_<BB>/{contact_graph.txt, contact_pairs.tsv, breakage_meta.json,
#                        rep_01/Mesh/*.obj, rep_01/GT/*_T.txt, rep_02/...}
#
# Submit with params (the job reads them from run.json):
#   fetch_run=<barone-fetch run dir> draw=<draw.json> smoke=<draw-smoke.json>
# Alternative, export-first:
#   export FETCH_RUN=... DRAW=... SMOKE=...
#   new_run.sh $PROJ $R $SHA barone-prep hpc/sbatch/barone_s4_prep.sbatch fetch_run=$FETCH_RUN draw=$DRAW smoke=$SMOKE
#
# The TORA python has no rtree and no embree: the script's own exact distance and
# ray code runs instead (never trimesh.proximity.closest_point or mesh.ray.*).
#SBATCH --job-name=sfs-barone-prep
#SBATCH --partition=sapphire
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=64G
#SBATCH --time=04:00:00
set -euo pipefail
: "${RUN_DIR:?submit through new_run.sh}" "${SOURCE_COMMIT:?}" "${CANONICAL:?}"
P=/data/gpfs/projects/punim2657
# spartan-mcp records key=value params in run.json but cannot export them.
param() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["params"].get(sys.argv[2], ""))' "$RUN_DIR/run.json" "$1"; }
FETCH_RUN=${FETCH_RUN:-$(param fetch_run)}
if [ -z "${DRAW:-}" ]; then DRAW=$(param draw); fi
if [ -z "${SMOKE:-}" ]; then SMOKE=$(param smoke); fi
[ -n "$FETCH_RUN" ] || { echo "need param fetch_run" >&2; exit 2; }
[ -n "$DRAW" ] || { echo "need param draw (or DRAW in the env)" >&2; exit 2; }
[ -n "$SMOKE" ] || { echo "need param smoke (or SMOKE in the env)" >&2; exit 2; }
# Absolute paths, so they still resolve after cd "$SRC".
FETCH_RUN=$(readlink -f "$FETCH_RUN")
DRAW=$(readlink -f "$DRAW")
SMOKE=$(readlink -f "$SMOKE")
export PYTHONDONTWRITEBYTECODE=1
PY=$P/TORA/envs/tora/bin/python
source $P/agent/pr-workspace/scripts/run_from_commit.sh "$CANONICAL" "$SOURCE_COMMIT" "$RUN_DIR"
trap 'run_from_commit_cleanup' EXIT
$PY -c "import numpy; print('numpy', numpy.__version__)" | tee -a "$RUN_DIR/source.txt"
$PY -c "import scipy; print('scipy', scipy.__version__)" | tee -a "$RUN_DIR/source.txt"
$PY -c "import trimesh; print('trimesh', trimesh.__version__)" | tee -a "$RUN_DIR/source.txt"
$PY -c "import matplotlib; print('matplotlib', matplotlib.__version__)" | tee -a "$RUN_DIR/source.txt"
CERAMIC_ZIP=$FETCH_RUN/out/Ceramic_objects.zip
CLEAN_ZIP=$FETCH_RUN/out/uneroded_dataset.zip
for f in "$CERAMIC_ZIP" "$CLEAN_ZIP" "$DRAW" "$SMOKE"; do
  [ -s "$f" ] || { echo "missing or empty: $f" >&2; exit 2; }
done
sha256sum "$DRAW" "$SMOKE" | tee -a "$RUN_DIR/source.txt"
OUT="$RUN_DIR/out"; mkdir -p "$OUT"
cd "$SRC"
DRAW_SHA=${DRAW_SHA:-$(param draw_sha)}
SMOKE_SHA=${SMOKE_SHA:-$(param smoke_sha)}
if [ -z "$DRAW_SHA" ] && [ -s "$DRAW.sha256" ]; then DRAW_SHA=$(awk '{print $1}' "$DRAW.sha256"); fi
if [ -z "$SMOKE_SHA" ] && [ -s "$SMOKE.sha256" ]; then SMOKE_SHA=$(awk '{print $1}' "$SMOKE.sha256"); fi
[ -n "$DRAW_SHA" ] || { echo "missing DRAW_SHA (no draw_sha param or $DRAW.sha256)" >&2; exit 2; }
[ -n "$SMOKE_SHA" ] || { echo "missing SMOKE_SHA (no smoke_sha param or $SMOKE.sha256)" >&2; exit 2; }
FREEZE_ARGS=(--draw "$DRAW" --smoke "$SMOKE" --out "$OUT/frozen" --draw-sha "$DRAW_SHA" --smoke-sha "$SMOKE_SHA")
$PY -u hpc/analysis/barone_s4_prep.py audit-forms --ceramic-zip "$CERAMIC_ZIP" --out "$OUT/forms" --expected-forms 5
$PY -u hpc/analysis/barone_s4_prep.py freeze-draws "${FREEZE_ARGS[@]}"
$PY -u hpc/analysis/barone_s4_prep.py prep-breakages --clean-zip "$CLEAN_ZIP" --draw "$OUT/frozen/stage1_draw.json" --out "$OUT/stage1"
ls -la "$OUT" "$OUT/forms" "$OUT/frozen" "$OUT/stage1"
