# 05: Stage 2 evaluation run (approved 25 or 50 breakages) + Pot A control

**What to build:** Execute the conservator-approved full frozen Stage 2 draw (**all 50 breakages / 552 sherds** from `stage2_draw_50.json`, SHA-256 `92a12e9e76b9ebdd85123d0bab356fbdbcd09ca245cf5682101f8af6e50f4499`, `10` breakages/form × `5` forms = `5` in `6–10` + `5` in `11–20` per form; `40` non-control + `10` control) through the exact same hands-off, self-contained 1× SfS++ chain (zero parameter or source changes from Ticket 04), `2` independent repeats per breakage across 10 parallel Spartan shards (1 form × 1 band = 5 breakages per shard), with blind Pot A riding as positive control in every batch (`8/8` sherds, `15/15` edges, or that shard is void). Poll every Slurm job to terminal `sacct COMPLETED 0:0`, aggregate and verify 100% coverage with zero unresolved infra errors, and archive all structured logs, funnel tables, scores, and representative best/worst renders per form.

**Answers:** S4

**Blocked by:** none (Ticket 04 resolved; conservator approved all 50 breakages on 2026-12-10)

**Status:** in-progress
**Working in:** chat on Thinkbook16 (2026-12-10)
**Branch:** 05-stage2-evaluation-run, in /c/PR/worktrees/structure-from-sherds-pp/05
**Worker:** dsh-barone-s4-05


**Budget:** medium 5

**Hand-over:** dsh-opencode-go/muse-ember-1.1-free (user requested 2026-12-10): C:/PR/artifacts/dsh-handover/barone-sfs-05/ (hidden check written first) + lead review; zero edits to algorithm, pipeline, prep, or Stage 1 scripts. Lead submits and polls all Spartan jobs (1 prep50 + 10 parallel shards + aggregation), inspects representative best/worst renders via `read_file`.

**Acceptance criteria:**
- [ ] Exact approved Stage-2 draw SHA-256 (`92a12e9e76b9ebdd85123d0bab356fbdbcd09ca245cf5682101f8af6e50f4499`) and commit SHA pinned in `run.json` before launch; zero parameter drift from Ticket 04.
- [ ] Every Slurm job (`prep50` + 10 shard jobs) reaches terminal `sacct COMPLETED 0:0` with rows appended to `SfSpp/runs/index.tsv`.
- [ ] Pot A positive control passes **`8/8` sherds, `15/15` edges** in every assembly shard batch (`10/10` shards `VALID`).
- [ ] Complete `stage2_scores.tsv` (50 rows) and `stage2_funnel.tsv` (100 rows) cover 100% of drawn breakages × 2 repeats (explicitly distinguishing valid `no_state` = 0 seated from infra errors, with `0` unresolved infra failures).
- [ ] Representative best and worst 3-view renders per form (`renders_rep/`) fetched to gitignored `artifacts/barone-sfs-stage2/` and inspected via `read_file`.

## Hand-over brief (for the DSH worker)

**Boundary:** Edit ONLY inside worktree `C:/PR/worktrees/structure-from-sherds-pp/05`. Create/edit ONLY:
- `hpc/sbatch/barone_s4_stage2_prep50.sbatch` (new)
- `hpc/sbatch/barone_s4_stage2_shard.sbatch` (new)
- `hpc/analysis/barone_s4_stage2_aggregate.py` (new)
- `.scratch/barone-uneroded/issues/05-stage2-evaluation-run.md` (append a `## Report` section at the bottom only)

Touch NO other files, NO other worktrees, and make ZERO edits under `class/`, `CMakeLists.txt`, `SfSpp_preprocessing/`, `hpc/tools/main_pristine_batch.cpp`, `hpc/analysis/barone_s4_prep.py`, `hpc/analysis/barone_s4_pipeline.py`, `hpc/analysis/barone_s4_stage1_report.py`, `hpc/scripts/barone_s4_preprocess_breakage.sh`, or `hpc/sbatch/barone_s4_stage1_pilot.sbatch`. Do NOT commit (`git commit` is the lead's). Leave the worktree free of temporary test files and `__pycache__`. Report, do not conclude; end with one end state from `docs/agents/delegation.md` (`ready`, `incomplete`, `blocked`, or `failed-validation`). Budget: medium 5.

**Environment constraint:** Spartan's TORA Python (`$P/TORA/envs/tora/bin/python`) has **NO `rtree`, NO `embree`, NO `torch`, NO `pytorch3d`**. `barone_s4_stage2_aggregate.py` must set `sys.modules["rtree"] = None` before any sibling `barone_s4_stage1_report` / `barone_s4_pipeline` import, and use only Python stdlib + sibling repo modules (`barone_s4_stage1_report`, `barone_s4_pipeline`). Note on Windows/Linux line endings: always normalise `\r\n` to `\n` before hashing JSON files against LF SHA-256 digests.

### 1. Required deliverable: `hpc/sbatch/barone_s4_stage2_prep50.sbatch`
Prepares posed meshes (`rep_01`, `rep_02`), `GT/*_T.txt`, `contact_graph.txt`, `contact_pairs.tsv`, and `breakage_meta.json` for all 50 breakages in `stage2_draw_50.json` once before sharded assembly runs:
- Header: `#SBATCH --account=punim2657`, `--partition=sapphire`, `--nodes=1`, `--ntasks=1`, `--cpus-per-task=16`, `--mem=96G`, `--time=04:00:00`, `--job-name=barone_s4_s2_prep50`.
- Top: `set -uo pipefail`, `export PYTHONDONTWRITEBYTECODE=1`, `export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1`.
- Spartan env & `run.json` `params` helper (matching `barone_s4_prep.sbatch` / `barone_s4_stage1_pilot.sbatch`):
  - `MAIN=/data/gpfs/projects/punim2657/sfs_main`, `PY=/data/gpfs/projects/punim2657/TORA/envs/tora/bin/python`, `CANONICAL="${CANONICAL:-${MAIN}/sfspreproc-docker}"`, `SOURCE_COMMIT="${SOURCE_COMMIT:-$(git -C "${CANONICAL}" rev-parse HEAD)}"`, `RUN_DIR="${RUN_DIR:-${MAIN}/barone_s4_s2_prep50_${SLURM_JOB_ID}}"`.
  - Use `source /data/gpfs/projects/punim2657/agent/pr-workspace/scripts/run_from_commit.sh "${CANONICAL}" "${SOURCE_COMMIT}" "${RUN_DIR}"` with `trap 'run_from_commit_cleanup' EXIT`.
  - Inputs (env override or `run.json["params"]` lookup):
    - `CLEAN_ZIP`: default `/data/gpfs/projects/punim2657/CSC/runs/20261204-1419_a68e5e7_barone-fetch/out/uneroded_dataset.zip`
    - `STAGE1_PREP_DIR`: default `/data/gpfs/projects/punim2657/SfSpp/runs/20261209-1623_48e7c42_barone-s4-prep/out/stage1`
    - `MAX_PREP_PROCS`: default `8`
    - `DRAW_PATH`: default `${SRC}/.scratch/barone-uneroded/stage2_draw_50.json`
    - `EXPECTED_DRAW_SHA`: default `92a12e9e76b9ebdd85123d0bab356fbdbcd09ca245cf5682101f8af6e50f4499`
- Pin & verify LF-normalised SHA-256 of `DRAW_PATH` equals `EXPECTED_DRAW_SHA` and `CLEAN_ZIP` exists non-empty; fail immediately (`exit 2`) on mismatch.
- Extract the 50 `(form, breakage, n_sherds)` rows from `DRAW_PATH` and run unmodified `"${PY}" -u "${SRC}/hpc/analysis/barone_s4_prep.py" prep-breakages --clean-zip "${CLEAN_ZIP}" --draw "${DRAW_PATH}" --out "${RUN_DIR}/out/stage2" --nominal-L 250.0 --seed 20261207 --repeats 2 --only "${FORM}/${BRK}"` across all 50 breakages with bounded concurrency (`MAX_PREP_PROCS`), logging each to `${RUN_DIR}/logs/prep50_${FORM}_${BRK}.log` (mkdir `${RUN_DIR}/out/stage2` and `${RUN_DIR}/logs` first).
- Verify completeness across all 50 `<form>_<breakage>` folders: `contact_graph.txt`, `contact_pairs.tsv`, `breakage_meta.json`, and `rep_01`/`rep_02` each containing exact `n_sherds` `Mesh/*_Mesh.obj` and `GT/*_T.txt` files.
- Cross-check the 5 Stage 1 breakages (`class_1_13`, `class_2_01`, `class_3_14`, `class_4_11`, `class_5_12`) against `${STAGE1_PREP_DIR}`: `contact_graph.txt` and `rep_01`/`rep_02` `GT/*_T.txt` must be byte-identical.
- Write `${RUN_DIR}/out/prep50_manifest.json` containing `draw_sha256`, `source_commit`, `slurm_job_id`, `n_breakages`, `total_sherds`, `stage1_parity_checked`, `stage1_parity_ok`, `all_ok`, `missing_or_errors`; exit `0` iff `all_ok` and `stage1_parity_ok` are both `True`, else `1`.

### 2. Required deliverable: `hpc/sbatch/barone_s4_stage2_shard.sbatch`
Runs ONE Stage 2 shard (`5` breakages = `1` form × `1` band × `2` repeats = `10` breakage runs + **in-batch blind Pot A control**) with ZERO parameter or toolchain drift from `hpc/sbatch/barone_s4_stage1_pilot.sbatch`:
- Header: `#SBATCH --account=punim2657`, `--partition=sapphire`, `--nodes=1`, `--ntasks=1`, `--cpus-per-task=16`, `--mem=96G`, `--time=12:00:00`, `--job-name=barone_s4_s2_shard`.
- Top: `set -uo pipefail`, `export PYTHONDONTWRITEBYTECODE=1`, `export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1`.
- Reuse exact Ticket 03/04 toolchain & parameters (`PREPROC_REPO=/data/gpfs/projects/punim2657/sfs_preprocessing`, `PREPROC_COMMIT=e43c145957b1b7352737c13240e48a0d8aa8acf2`, `SIF=${MAIN}/sfs_pristine_assembly.sif`, `MESH_SIF=${PREPROC_REPO}/pcl_191_nurbs.sif`, `DATASET=${MAIN}/original_samples/SfS_pp`, `MAX_PREP_JOBS=${MAX_PREP_JOBS:-6}`, `MAX_ASM_JOBS=${MAX_ASM_JOBS:-2}`).
- Read `SHARD_FORM`, `SHARD_BAND`, and `STAGE2_PREP_DIR` from environment OR `run.json["params"]` (`shard_form`, `shard_band`, `stage2_prep_dir`). Fail immediately (`exit 2`) if any of the three is empty or `STAGE2_PREP_DIR` does not exist.
- Use `run_from_commit.sh` (`CANONICAL`, `SOURCE_COMMIT`, `RUN_DIR`) with `trap 'cleanup_tmp; run_from_commit_cleanup' EXIT`.
- Verify LF-normalised SHA-256 of `${SRC}/.scratch/barone-uneroded/stage2_draw_50.json` equals `EXPECTED_DRAW_SHA` (`92a12e9e76b9ebdd85123d0bab356fbdbcd09ca245cf5682101f8af6e50f4499`); fail `exit 2` on mismatch.
- Filter `stage2_draw_50.json` to breakages where `form == SHARD_FORM` and `band == SHARD_BAND`; write `${RUN_DIR}/out/shard_draw.json` (updating `n`, `n_control`, `total_sherds`, preserving order; fail `exit 2` if `n == 0`) and fail `exit 2` if any selected breakage is missing `contact_graph.txt`, `breakage_meta.json`, or `rep_01`/`rep_02` `Mesh` & `GT` under `STAGE2_PREP_DIR`.
- Archive `sfs_preprocessing` at `PREPROC_COMMIT`, build `MeshPreprocessingHeadless`, `EdgeLineExtractionHeadless`, and `Hierarchy-Batch` ONCE at job start (using global `sed -i "s/PLACEHOLDER/${SLURM_JOB_ID}/g"`!), failing fast on build error.
- Stage ONLY `Pot_A_Piece_01..08_Mesh.obj` (zero authors' axes) for Pot A positive control (`--pot-letter A --floor 50`).
- Blind-preprocess Pot A + every breakage in `shard_draw.json` × (`rep_01`, `rep_02`) with `barone_s4_preprocess_breakage.sh` (`--pot-letter Q --floor 50`, bounded concurrency `MAX_PREP_JOBS`), recording `prep_sec` in `timing.json`.
- For assembly (bounded concurrency `MAX_ASM_JOBS`): rewrite container manifest mapping `${RUN_DIR}` -> `/barone`, `${STAGE2_PREP_DIR}` -> `/stage2`, `${DATASET}` -> `/Dataset/SfS_pp`; run `gt-probe`; if `< 2` eligible shards (`awk -F '\t' '$1=="SHARD" && $4==1'`), skip `Hierarchy-Batch` cleanly (`assembly.rc=0`, `status.txt="no_state 0 0 0 0 0"`, header-only `clusters.tsv`), else clean stale `prep/assembly`, bind `/src:ro`, `/barone`, `/stage2:ro`, `/Dataset/SfS_pp:ro` into `${SIF}`, run `env -u SFS_AXIS_SIGN SFS_MANIFEST=... SFS_STAGE_TRACE=1 ./Hierarchy-Batch <n_total>` in unique `/tmp/asm-${SLURM_JOB_ID}-${slug}`.
- Run `score-run` (`--nominal-l 250.0` for Barone, default for Pot A) and `render-assembly` (`pot_a_control.png` for Pot A, `assembly_plate.png` for Barone).
- Run unmodified `${SRC}/hpc/analysis/barone_s4_stage1_report.py --run-root "${RUN_DIR}/out" --draw-json "${RUN_DIR}/out/shard_draw.json" --forms-symmetry "${SRC}/.scratch/barone-uneroded/forms_symmetry.tsv" --out-dir "${RUN_DIR}/out" --floor 50 --nominal-l 250.0` (capturing `REPORT_RC`).
- Write `${RUN_DIR}/out/shard_meta.json` (`shard_id="${SHARD_FORM}_${SHARD_BAND}"`, `shard_form`, `shard_band`, `slurm_job_id`, `source_commit`, `draw_sha256`, `stage2_prep_dir`, `n_breakages`, `total_sherds`, `pot_a_valid` (`REPORT_RC == 0`), `report_rc`) and exit `${REPORT_RC}`.

### 3. Required deliverable: `hpc/analysis/barone_s4_stage2_aggregate.py`
Aggregates all Stage 2 shard run directories against the frozen 50-breakage draw and produces verified scores, funnel, strata breakdowns, and representative best/worst renders:
- Import `sys` and set `sys.modules["rtree"] = None` BEFORE importing sibling `barone_s4_stage1_report` / `barone_s4_pipeline`. Export `__all__ = ["classify_repeat_outcome", "pick_representative_renders", "aggregate_stage2", "main"]`.
- `classify_repeat_outcome(prep_summary_path, asm_rc_path, status_path, score_path) -> tuple[str, list[str]]`:
  - Returns `("infra_error", reasons)` if `prep_summary.tsv` is missing/empty (0 valid data rows), OR `assembly.rc` is missing/unparseable or `asm_rc != 0`, OR `score.json` is missing/unparseable/non-dict;
  - Returns `("no_state", [])` if `asm_rc == 0`, valid `score.json`, and `asm_state == "no_state"`;
  - Returns `("assembled", [])` otherwise (`asm_rc == 0`, valid `score.json`, `asm_state != "no_state"`).
- `pick_representative_renders(score_rows) -> dict`:
  - Groups `score_rows` by `form`. For each form, selects deterministic `"best"` and `"worst"` rows using tuple `(oriented_90 / max(1, n_sherds), oriented_30 / max(1, n_sherds), own_place / max(1, n_sherds), paper_edges / max(1, total_ref_edges), oriented_90)` (highest wins for `"best"`, breaking ties by earliest draw order; lowest wins for `"worst"`, breaking ties by earliest draw order). Returns `{form: {"best": row_dict, "worst": row_dict}}`.
- `aggregate_stage2(draw_json, forms_symmetry_tsv, shard_dirs, out_dir, expected_draw_sha256=None, floor=50, nominal_L=250.0, repeats=("rep_01", "rep_02")) -> dict`:
  - If `expected_draw_sha256` is non-empty, verify LF-normalised SHA-256 (`raw.replace(b"\r\n", b"\n")`) of `draw_json` first; write NOTHING and raise `SystemExit(2)` on mismatch. Record `draw_sha256` (actual LF SHA-256).
  - For each path in `shard_dirs`: resolve `shard_out = d if ((d / "pot_a_control").is_dir() or (d / "breakages").is_dir()) else (d / "out")`. Re-evaluate `pot_a_control` directly via `barone_s4_stage1_report.evaluate_pota_control(shard_out / "pot_a_control")`! Determine `shard_id` from `shard_out / "shard_meta.json"` if present, else `Path(d).name`. Copy `pot_a_control` PNG (if present) to `<out_dir>/renders/pot_a_control_<shard_id>.png`. Discover all subdirectories under `shard_out / "breakages"` and record any breakage appearing in multiple shards in `duplicate_breakages` (keep first shard in `shard_dirs` order). Record shards where `not pot_a["valid"]` in `void_shards`.
  - Walk every breakage entry in `draw_json["breakages"]` (draw order) and every `rep` in `repeats`:
    - Determine `form`, `breakage_id = f"{form}_{entry['breakage']}"`, `band`, `control = bool(entry.get("control"))`, and `symmetry_class` using `barone_s4_stage1_report._resolve_symmetry(form, forms_rows)`.
    - If `breakage_id` was not found in any shard, append `breakage_id` to `missing_breakages`, emit `infra_error` funnel rows (`asm_rc=None`, `asm_state="missing"`, `shard_id="MISSING"`, `outcome_class="infra_error"`) for each repeat, and emit a zeroed `score_row` (`shard_id="MISSING"`, `rep1_outcome="infra_error"`, `rep2_outcome="infra_error"`, `n_infra_errors=len(repeats)`), so `stage2_funnel.tsv` and `stage2_scores.tsv` ALWAYS cover 100% of drawn breakages × repeats!
    - Otherwise read raw artifacts under `shard_out / "breakages" / breakage_id / rep` using `barone_s4_stage1_report` helpers (`parse_prep_summary`, `_count_appendage_flagged`, `_read_json_dict`, `parse_assembly_log`, `_read_rc`, `_read_asm_state`, `_read_timing`, `_clusters_from_tsv`), classify each repeat via `classify_repeat_outcome`, select best-of-repeats via `_select_best_repeat` (never median), copy best repeat's `assembly_plate.png` (or `plate.png`) if present to `<out_dir>/renders/<breakage_id>_best.png`.
  - Use `pick_representative_renders(score_rows)` to copy each form's `"best"` and `"worst"` render (when source render exists) to `<out_dir>/renders_rep/<form>_best_<breakage_id>.png` and `<out_dir>/renders_rep/<form>_worst_<breakage_id>.png`, recording `representative_renders[form]["best"|"worst"]` with `breakage_id`, `best_render_png`, `rep_render_png`, `oriented_90`, `oriented_30`, `own_place`, `n_sherds`, `paper_edges`, `strict_edges`, `total_ref_edges`.
  - Build stratified aggregates (every bucket dict has keys: `n_breakages`, `n_sherds`, `total_ref_edges`, `sum_own_place`, `sum_oriented_90`, `sum_oriented_30`, `sum_paper_edges`, `sum_strict_edges`, `n_valid_no_state_runs`, `n_infra_errors`), keeping `axial+appendage` (`class_1`–`class_4`) strictly separate from `non-axial` (`class_5`):
    - `groups` (keyed by `symmetry_class`: `"axial+appendage"`, `"non-axial"`)
    - `by_form` (keyed by `form`)
    - `by_band` (keyed by `band`: `"6-10"`, `"11-20"`, etc.)
    - `by_symmetry_and_band` (`"<symmetry_class>/<band>"`)
    - `by_form_and_band` (`"<form>/<band>"`)
    - `by_control` (`"<symmetry_class>/control"` vs `"<symmetry_class>/non_control"`)
  - Write unconditionally under `out_dir`:
    - `stage2_funnel.tsv`: `FUNNEL_COLUMNS` (30 cols) + `["band", "control", "shard_id", "outcome_class"]` (34 cols total).
    - `stage2_scores.tsv`: `SCORES_COLUMNS` (27 cols) + `["control", "shard_id", "rep1_outcome", "rep2_outcome", "n_infra_errors"]` (32 cols total, with `best_render_png` set to the copied render path).
    - `stage2_summary.json`: `{"all_valid", "status" ("VALID" or "INVALID"), "draw_sha256", "nominal_L_mm", "floor", "n_expected_breakages", "n_covered_breakages", "n_expected_repeats", "n_covered_repeats", "n_valid_no_state_runs", "n_infra_errors", "missing_breakages", "duplicate_breakages", "void_shards", "shards", "groups", "by_form", "by_band", "by_symmetry_and_band", "by_form_and_band", "by_control", "representative_renders", "timing", "breakages"}`.
  - `all_valid` is `True` **iff** `len(shards) > 0`, `len(void_shards) == 0`, `len(missing_breakages) == 0`, `len(duplicate_breakages) == 0`, `n_infra_errors == 0`, and `n_covered_breakages == n_expected_breakages`.
- CLI: `barone_s4_stage2_aggregate.py --draw-json FILE --forms-symmetry FILE --shard-runs DIR [DIR ...] --out-dir DIR [--draw-sha256 SHA] [--floor 50] [--nominal-l 250.0]`. Prints `stage2_summary.json` to stdout; exits `0` iff `all_valid`, `2` on SHA mismatch, else `1`.

## Comments
