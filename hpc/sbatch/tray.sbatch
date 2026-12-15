#!/usr/bin/env bash
#SBATCH --account=punim2657
#SBATCH --partition=sapphire
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=28G
#SBATCH --time=00:45:00
#SBATCH --job-name=tray

# Run from a pushed commit via new_run.sh. Trial geometry stays on node.
set -euo pipefail
umask 077
root=/data/gpfs/projects/punim2657
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export MPLCONFIGDIR="${TMPDIR:-/tmp}/mpl-${SLURM_JOB_ID}"
source "$root/agent/pr-workspace/scripts/run_from_commit.sh" "$CANONICAL" "$SOURCE_COMMIT" "$RUN_DIR"
finish() {
    rc=$?
    echo "$(date -u +%FT%TZ) job $SLURM_JOB_ID exit $rc" >> "$RUN_DIR/logs/job_status.log"
    run_from_commit_cleanup
}
trap finish EXIT
cd "$SRC"
export PYTHONPATH="$SRC"
"$root/TORA/envs/tora/bin/python" -u -m hpc.analysis.tray_benchmark "$RUN_DIR"
