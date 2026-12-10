# 04: Stage 1 pilot (5 breakages, 71 sherds) + Pot A control & conservator gate

**What to build:** Execute the complete hands-off, self-contained 1× SfS++ pipeline (from Ticket 03, including blind axis generation) on the 5 Stage-1 breakages from `draw-smoke.json` (`class_1/13`, `class_2/01`, `class_3/14`, `class_4/11`, `class_5/12` — 71 sherds, 1 per form, `11–20` band), `2` independent repeats per breakage (`k=5, b=3, FLOOR=50`, `SFS_AXIS_SIGN` OFF), with Pot A riding as a positive control in the same batch (`8/8` sherds, `15/15` edges, or the batch is void). Fetch all 5 GT-vs-attempt 3-view renders, inspect every render via `read_file`, compile the per-stage attrition funnel (cloud → starting axis → surfaces → `Bl0` → final two-wall axis → `>=50` post-read admission → GT-pose breakline gate → candidate generation/pruning → seated), record wall-clock runtime and memory, and **stop for the conservator's Stage 2 go/no-go decision** (25 vs 50 breakages).

**Answers:** S4

**Blocked by:** 01, 02, 03

**Status:** resolved
**Branch:** 04-stage1-pilot-run-and-gate, in /c/PR/worktrees/structure-from-sherds-pp/04
**Worker:** dsh-barone-s4-04


**Budget:** medium 5

**Hand-over:** dsh-opencode-go/muse-ember-1.1-free (user requested 2026-12-10): C:/PR/artifacts/dsh-handover/barone-sfs-04/ (hidden check written first) + Codex review before lead's. Lead submits and polls the Stage 1 Spartan pilot job, inspects all 5 renders via `read_file`, and pauses at the mandatory conservator gate before Stage 2.

**Acceptance criteria:**
- [x] Every Spartan job (preprocessing, assembly, scoring, Pot A control) reaches terminal `sacct COMPLETED 0:0` and is recorded in `SfSpp/runs/index.tsv` (blank `verdict`/`human_note` until lead records them).
- [x] Pot A control in the same batch scores **`8/8` sherds, `15/15` edges** (otherwise batch is void).
- [x] Full per-stage attrition table (`stage1_funnel.tsv`) and dual-metric scores (`stage1_scores.tsv`: `own_place` + `right_way_round` 90°/30° at `7.07%` of `L`, paper-style `20° / 50 nominal mm`, strict `5° / 10 mm`, best-of-2 with repeat count) written and verified.
- [x] All 5 3-view renders (`20 mm` scale bars, nominal `L = 250 mm` noted, scrambled / truth / best attempt) fetched into gitignored `artifacts/barone-sfs-stage1/` and inspected via `read_file`, linked as clickable workspace-relative Markdown links in the report.
- [x] Conservator reviews Stage 1 findings, runtime/cost, and authorizes Stage 2 size (25 breakages, 50 breakages, or stop) — decision recorded in `## Comments`.

## Hand-over brief (for the DSH worker)

**Boundary:** Edit ONLY inside worktree `C:/PR/worktrees/structure-from-sherds-pp/04`. Create/edit ONLY:
- `hpc/analysis/barone_s4_stage1_report.py` (new)
- `hpc/sbatch/barone_s4_stage1_pilot.sbatch` (new)
- `.scratch/barone-uneroded/issues/04-stage1-pilot-run-and-gate.md` (append a `## Report` section at the bottom only)

Touch NO other files, NO other worktrees, and make ZERO edits under `class/`, `CMakeLists.txt`, `SfSpp_preprocessing/`, `hpc/tools/main_pristine_batch.cpp`, `hpc/analysis/barone_s4_pipeline.py`, or `hpc/scripts/barone_s4_preprocess_breakage.sh`. Do NOT commit (`git commit` is the lead's). Report, do not conclude; end with one end state from `docs/agents/delegation.md` (`ready`, `incomplete`, `blocked`, or `failed-validation`). Budget: medium 5.

**Environment constraint:** Spartan's TORA Python (`$P/TORA/envs/tora/bin/python`) has **NO `rtree`, NO `embree`, NO `torch`, NO `pytorch3d`**. `barone_s4_stage1_report.py` must import cleanly with `sys.modules["rtree"] = None` set before any `barone_s4_pipeline` / `trimesh` import, using only Python stdlib + `numpy`, `scipy`, `matplotlib`, and sibling `barone_s4_pipeline.py`.

### 1. Required public functions & CLI in `hpc/analysis/barone_s4_stage1_report.py`

1. `parse_assembly_log(log_path) -> dict`:
   - Reads `log_path` line-by-line (if missing/unreadable, return all `0` counts and `sherd_acc=None`, `edge_acc=None`, `dropped_count=0`).
   - Counts `[SFS-336]` lines (check tab/whitespace token `toks[1]` when `toks[0].startswith("[SFS-336]")` or line contains `[SFS-336]`):
     - `axis_count`: tag `AXIS`
     - `cand_generated`: tag `CAND`
     - `cand_dropped`: tag `DROP`
     - `cand_after_prune`: tag `SURV`
     - `outstate_count`: tag `OUTSTATE`
     - `cluster_count`: tag `CLUSTER`
     - `final_count`: tag `FINAL`
   - Counts lines containing `[DROPPED]` -> `dropped_count: int`.
   - Parses `Sherd accuracy\s*:\s*(\d+)\s*/\s*(\d+)` -> `sherd_acc: [int, int]` (last match if repeated) or `None`; `Edge accuracy\s*:\s*(\d+)\s*/\s*(\d+)` -> `edge_acc: [int, int]` or `None`.

2. `parse_prep_summary(tsv_path, floor=50) -> dict`:
   - Reads `prep_summary.tsv` (`slot, uuid, alias, status, stage, pcd_points, surf0, surf1, bl0_points, bl1_points, mesh_marker, wallpair_marker, note`). Missing/empty file returns zero counts cleanly.
   - For each row, returns:
     - `n_sherds`: total rows
     - `n_cloud_ok`: rows where `status == "ok"` OR `stage not in ("init", "alias", "stage_mesh", "cc_pcd", "check_pcd")`
     - `n_start_axis_ok`: rows where `status == "ok"` OR `stage not in ("init", "alias", "stage_mesh", "cc_pcd", "check_pcd", "blind_axis")`
     - `n_surfaces_ok`: rows where `int(surf0) > 0 and int(surf1) > 0 and int(mesh_marker) == 1 and int(wallpair_marker) == 1`
     - `n_bl0_extracted`: rows where `int(bl0_points) > 0`
     - `n_final_axis_ok`: rows where `status == "ok"`
     - `n_admitted_50`: rows where `status == "ok" and int(bl0_points) >= int(floor)`
     - `dropped_by_stage`: `{stage: count}` for rows where `status != "ok"`.

3. `evaluate_pota_control(pota_dir) -> dict`:
   - Reads `pota_dir/assembly.log` (`parse_assembly_log`), `pota_dir/assembly.rc` (int exit code if present else `None`), `pota_dir/score.json`, and locates the PNG at `pota_dir/pot_a_control.png` or `pota_dir/pota_blind_assembly.png` (or `None` if neither exists).
   - `valid` is `True` **iff** ALL five hold: `asm_rc == 0`, `sherd_acc == [8, 8]`, `edge_acc == [15, 15]`, `oriented_90 == 8`, and `paper_edges == 15`. Collect plain-text failure reasons in `reasons: list[str]`.
   - Returns `{"valid": bool, "asm_rc": int|None, "sherd_acc": ..., "edge_acc": ..., "oriented_90": ..., "oriented_30": ..., "paper_edges": ..., "own_place": ..., "png_path": str|None, "reasons": list[str]}`.

4. `build_stage1_report(run_root, draw_json, forms_symmetry_tsv, out_dir, floor=50, nominal_L=250.0, repeats=("rep_01", "rep_02")) -> dict`:
   - Reads `draw_json` (`breakages` list; `breakage_id = f"{b['form']}_{b['breakage']}"`).
   - Resolves `form -> symmetry_class`: read `forms_symmetry_tsv` (`form` or `class` key column). If an explicit visual classification column exists (`symmetry_class`, `classification`, `visual_class`) and is non-empty, use it; otherwise apply the settled Ticket 01 whole-form visual classification (`class_1`–`class_4` -> `"axial+appendage"`, `class_5` -> `"non-axial"`), falling back to `suggested_scope` only for unfamiliar form names. (Note: `forms_symmetry.tsv` shipped from Ticket 01 uses `form` + heuristic `suggested_scope`, so never let raw `suggested_scope` reclassify `class_1`/`class_3`/`class_4` as `non-axial`!)
   - Evaluates `run_root/pot_a_control` via `evaluate_pota_control` -> sets `batch_valid = bool(pot_a["valid"])`, `status = "VALID" if batch_valid else "BATCH_VOID"`.
   - For each breakage in `draw_json` and each `rep` in `repeats` (`run_root/breakages/<breakage_id>/<rep>/`):
     - Reads `prep/prep_summary.tsv`, `prep/appendage_flags.tsv` (count rows where `flagged` is truthy/`"True"`), `gt_probe/probe.json`, `assembly.log`, `assembly.rc`, `prep/assembly/status.txt` (first token -> `asm_state`, default `"no_state"`), `score.json`, and optional `timing.json` / `timing.tsv` (`prep_sec`, `asm_sec`, default `0.0`).
     - Selects best-of-repeats using `barone_s4_pipeline.select_best_repeat(rep_scores)` (never median).
     - Copies the winning repeat's `assembly_plate.png` (or `plate.png`) to `<out_dir>/renders/<breakage_id>_best.png` if present, and copies Pot A's control PNG to `<out_dir>/renders/pot_a_control.png` if present.
   - Writes ALL three files under `out_dir` unconditionally (even when `batch_valid` is `False`):
     - `stage1_funnel.tsv` (1 row per breakage × repeat; columns: `breakage_id`, `form`, `symmetry_class`, `repeat`, `n_sherds`, `n_cloud_ok`, `n_start_axis_ok`, `n_surfaces_ok`, `n_bl0_extracted`, `n_final_axis_ok`, `n_admitted_50`, `probe_pairs_tested`, `probe_seam_2mm_rate`, `probe_normal_agree_rate`, `probe_same_face_rate`, `n_appendage_flagged`, `asm_rc`, `asm_state`, `cand_generated`, `cand_after_prune`, `n_clusters`, `largest_cluster_size`, `own_place`, `oriented_90`, `oriented_30`, `paper_edges`, `strict_edges`, `total_ref_edges`, `prep_sec`, `asm_sec`).
     - `stage1_scores.tsv` (1 row per breakage, best-of-2; columns: `breakage_id`, `form`, `symmetry_class`, `band`, `n_sherds`, `total_ref_edges`, `best_repeat`, `n_reaching_best_oriented_90`, `n_reaching_best_own`, `own_place`, `oriented_90`, `oriented_30`, `swap_allowed`, `paper_sherds`, `paper_edges`, `strict_edges`, `seat_bar_pct`, `seat_bar_mm`, `nominal_L_mm`, `largest_cluster_size`, `n_clusters`, `anchor_slot`, `rep1_oriented_90`, `rep2_oriented_90`, `rep1_paper_edges`, `rep2_paper_edges`, `best_render_png`). (`seat_bar_pct` = `barone_s4_pipeline.SEAT_PCT` or `100.0 * seat_bar_mm / unit_mm`.)
     - `stage1_summary.json`: `{"batch_valid": bool, "status": "VALID"|"BATCH_VOID", "pot_a_control": ..., "nominal_L_mm": float, "floor": int, "groups": {"axial+appendage": {...}, "non-axial": {...}}, "timing": {"total_prep_sec": float, "total_asm_sec": float}, "breakages": [...]}` where each group dict aggregates `n_breakages`, `n_sherds`, `total_ref_edges`, `sum_own_place`, `sum_oriented_90`, `sum_oriented_30`, `sum_paper_edges`, `sum_strict_edges` strictly separated between `"axial+appendage"` and `"non-axial"`.
   - CLI:
     `barone_s4_stage1_report.py --run-root DIR --draw-json FILE --forms-symmetry FILE --out-dir DIR [--floor 50] [--nominal-l 250.0]`
     Prints summary JSON to stdout and exits `0` iff `batch_valid` is `True`, else exits `1`.

### 2. Required deliverable: `hpc/sbatch/barone_s4_stage1_pilot.sbatch`
- Header: `#SBATCH --account=punim2657`, `--partition=sapphire`, `--nodes=1`, `--ntasks=1`, `--cpus-per-task=16`, `--mem=96G`, `--time=08:00:00`, `--job-name=barone_s4_stage1`.
- Top: `set -uo pipefail`, `export PYTHONDONTWRITEBYTECODE=1`, `export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1`.
- Reuse exact Ticket 03 Spartan paths & pinned commits (`PREPROC_REPO=/data/gpfs/projects/punim2657/sfs_preprocessing`, `PREPROC_COMMIT=e43c145957b1b7352737c13240e48a0d8aa8acf2`, `SIF=${MAIN}/sfs_pristine_assembly.sif`, `MESH_SIF=${PREPROC_REPO}/pcl_191_nurbs.sif`, `DATASET=${MAIN}/original_samples/SfS_pp`, `STAGE1_PREP_DIR=${STAGE1_PREP_DIR:-/data/gpfs/projects/punim2657/SfSpp/runs/20261209-1623_48e7c42_barone-s4-prep/out/stage1}`, `MAX_PREP_JOBS=${MAX_PREP_JOBS:-6}`, `MAX_ASM_JOBS=${MAX_ASM_JOBS:-2}`).
- **IMPORTANT traps from Ticket 03 to follow:**
  1. Always use global `sed -i "s/PLACEHOLDER/${SLURM_JOB_ID}/g"` (with `/g`!) in helper container scripts.
  2. Build `MeshPreprocessingHeadless` + `EdgeLineExtractionHeadless` from `/preproc` inside `MESH_SIF` (`${PREPROC_REPO}/pcl_191_nurbs.sif`), and `Hierarchy-Batch` from `/src` inside `SIF`, ONCE at the start of the job; fail fast if any build fails.
  3. Clean stale `prep/assembly` before running `Hierarchy-Batch`.
- **Stage 1 + Pot A Control execution layout:**
  - Stage Pot A meshes ONLY (`Pot_A_Piece_01..08_Mesh.obj`, zero authors' axes) into `${RUN_DIR}/out/pot_a_control/input/Mesh/`, run blind `barone_s4_preprocess_breakage.sh` with `--pot-letter A --gt-dir "${DATASET}/Ground Truth" --gt-graph "${DATASET}/Ground Truth/Pot_A_simple_graph.txt" --floor 50`.
  - Read breakages + repeats (`rep_01`, `rep_02`) from `${SRC}/.scratch/barone-uneroded/stage1_draw.json` (each task directory: `${RUN_DIR}/out/breakages/${BID}/${REP}/`, sourcing posed meshes from `${STAGE1_PREP_DIR}/${BID}/${REP}/Mesh`, GT transforms from `${STAGE1_PREP_DIR}/${BID}/${REP}/GT`, contact graph from `${STAGE1_PREP_DIR}/${BID}/contact_graph.txt`, sorted sherd UUIDs from `${STAGE1_PREP_DIR}/${BID}/breakage_meta.json` `"uuids"` if passed or auto-detected, with `--pot-letter Q --floor 50`). Pass `--uuids-file` or rely on sorted `*_Mesh.obj`? Note `barone_s4_preprocess_breakage.sh` globs `*_Mesh.obj | sort` in UUID alphabetical order — identical to `stage1_draw.json` `"uuids"` (which are already sorted), AND matching `contact_graph.txt` row order! Let's check or pass `--uuids-file` explicitly if needed, or let sorted `*_Mesh.obj` match.
  - Run all 11 `barone_s4_preprocess_breakage.sh` jobs with bounded concurrency (`MAX_PREP_JOBS`), recording per-task `prep_sec` in `timing.json`.
  - Per task: rewrite `assembly.manifest` -> `assembly_container.manifest` mapping `${RUN_DIR}` -> `/barone`, `${STAGE1_PREP_DIR}` -> `/stage1`, `${DATASET}` -> `/Dataset/SfS_pp`. Run `gt-probe`. Count eligible shards (`$3 == 1` in `SHARD` rows): if `< 2`, skip `Hierarchy-Batch`, write `0` to `assembly.rc`, `status.txt` = `no_state 0 0 0 0 0`, and header-only `clusters.tsv`; otherwise bind `/src:ro`, `/barone`, `/stage1:ro`, `/Dataset/SfS_pp:ro` into `${SIF}`, run `env -u SFS_AXIS_SIGN SFS_MANIFEST=... SFS_STAGE_TRACE=1 ./Hierarchy-Batch <N_ELIG_OR_N>` in a unique per-task `/tmp/asm-${SLURM_JOB_ID}-<task>` dir, capture `assembly.rc`, `assembly.log`, and `asm_sec` into `timing.json` (`MAX_ASM_JOBS` concurrency).
  - Run `score-run` (`--nominal-l 250.0` for Barone tasks, no `--nominal-l` override for Pot A control) and `render-assembly` (`pot_a_control.png` for Pot A, `assembly_plate.png` with `--title-prefix "${BID} (${REP}): "` for each Barone task).
  - Finally run `barone_s4_stage1_report.py --run-root "${RUN_DIR}/out" --draw-json "${SRC}/.scratch/barone-uneroded/stage1_draw.json" --forms-symmetry "${SRC}/.scratch/barone-uneroded/forms_symmetry.tsv" --out-dir "${RUN_DIR}/out" --floor 50 --nominal-l 250.0` and exit with its exit code.

## Comments

### Stage 1 Spartan Pilot & Conservator Gate (2026-12-10)
- **Spartan run:** `20261210-0338_9b53e26_barone-s4-stage1` (job `36577626`, node `spartan-bm076`, 16 CPUs): `COMPLETED|0:0`, elapsed `04:36:32`, `MaxRSS=6173280K` (~6.17 GB on `.batch`); held for Ticket 06 (`spartan_closeout.py hold 36577626 SfSpp/.scratch/barone-uneroded/issues/06-readout-and-close-s4.md`) and marked `pass` in `SfSpp/runs/index.tsv`.
- **Pot A positive control:** `VALID` (`8/8` sherds, `8/8` within `30°`, `15/15` edges, `asm_rc=0`).
- **In-scope `axial+appendage` (4 breakages, 58 sherds, 135 reference edges, best-of-2):** `54/58` (`93.1%`) `own_place`, `53/58` (`91.4%`) `oriented_90` and `oriented_30`, `123/135` (`91.1%`) `paper_edges`, `119/135` (`88.1%`) `strict_edges`:
  - `class_1/13` (`rep_01`): `11/11` seated (`11/11` within `30°`), `26/26` strict edges (`1/2` reps reaching best; `rep_02` `10/11`, `21/26`).
  - `class_2/01` (`rep_02`): `13/13` seated (`13/13` within `30°`), `30/30` strict edges (`1/2` reps reaching best; `rep_01` `12/13`, `27/30`).
  - `class_3/14` (`rep_02`): `17/19` seated (`17/19` within `30°`, `17/17` admitted sherds), `43/46` strict edges (`1/2` reps reaching best; `rep_01` `14/19`, `31/46`).
  - `class_4/11` (`rep_02`): `13/15` `own_place`, `12/15` `oriented_90`/`oriented_30`, `24/33` `paper_edges`, `20/33` `strict_edges` (`1/2` reps reaching best; `rep_01` `1/15`, `19/33`).
- **Out-of-scope `non-axial` negative control (`class_5/12`, 13 sherds, 32 reference edges):** `2/13` (`15.4%`) seated (`own_place` / `oriented_90` / `oriented_30`), `1/32` `paper_edges` & `strict_edges` (`2/2` reps).
- **Visual inspection:** All 6 3-view PNG plates fetched to `artifacts/barone-sfs-stage1/renders/` and inspected via `read_file`; all 5 GT-vs-best 3D pairs staged in `visual-qa` (`barone_s4_s1_*`, `150k` faces, `+z` up) and reviewed by the conservator.
- **Conservator decision (2026-12-10):** `"yes they look accepable, Approve Stage 2 at all 50 breakages, use muse ember 1.1 free"`.
- `verified: sacct -j 36577626 -> COMPLETED|0:0 Elapsed 04:36:32 MaxRSS 6173280K (.batch)`
- `verified: artifacts/barone-sfs-stage1/stage1_summary.json -> status=VALID pot_a=(8/8,15/15) axial+appendage=(54/58 own,53/58 o30,123/135 paper,119/135 strict) non-axial=(2/13,1/32)`
- `verified: SfSpp/runs/index.tsv 36577626 -> verdict=pass`
- `verified: visual-qa barone_s4_s1_* 5 pairs staged and reviewed`

### Lead Review (2026-12-10)
- **Worker:** DSH Baton session `session-abc42beb-3845-4c96-9d76-638161e0a6c9` (`dsh-opencode-go/muse-ember-1.1-free`, run `hrun-mxgcaxdf-c8f8e0`), workspace boundary clean (`0` extra files).
- **Code check:** Read-only inspection confirmed settled visual symmetry mapping (`class_1..4` -> `axial+appendage`, `class_5` -> `non-axial`), `argv[1] = n_total` matching `main_pristine_batch.cpp:557-560`, bounded concurrency (`MAX_PREP_JOBS=6`, `MAX_ASM_JOBS=2`), global `sed /g`, and `BATCH_VOID` handling.
- `verified: python C:/PR/artifacts/dsh-handover/barone-sfs-04/accept.py -> exit 0 (43/43 passed)`

## Report

Built in worktree C:/PR/worktrees/structure-from-sherds-pp/04 (no commit made; submission to Spartan is the lead's step):

- hpc/analysis/barone_s4_stage1_report.py (857 lines): parse_assembly_log, parse_prep_summary, evaluate_pota_control, build_stage1_report, CLI main. Symmetry resolution: explicit symmetry_class/classification/visual_class column wins when non-empty; otherwise settled Ticket 01 classification (class_1-class_4 = axial+appendage, class_5 = non-axial); suggested_scope only for unfamiliar forms, so the shipped suggested_scope=non-axial for class_1/class_3/class_4 cannot reclassify them. Best-of-2 via barone_s4_pipeline.select_best_repeat (never median). Writes stage1_funnel.tsv (30 columns, ticket line 78 list), stage1_scores.tsv (27 columns, line 79) and stage1_summary.json unconditionally, VALID or BATCH_VOID. asm_state accepts both bare first-token status.txt (no_state 0 0 0 0 0) and key=value form (state=ok). Import hygiene: sets sys.modules["rtree"] = None before the sibling pipeline import, with a stdlib fallback replica of the selector and SEAT_PCT.
- hpc/sbatch/barone_s4_stage1_pilot.sbatch (423 lines): exact Ticket 03 Spartan paths and pinned commits (PREPROC_COMMIT e43c145957b1b7352737c13240e48a0d8aa8acf2); archives sfs_preprocessing and builds MeshPreprocessingHeadless/EdgeLineExtractionHeadless and Hierarchy-Batch once at job start, fail-fast per stage, all sed PLACEHOLDER substitutions global. Pot A: stages only Pot_A_Piece_01..08_Mesh.obj, blind prep with pot-letter A, Ground Truth dir and Pot_A_simple_graph.txt, floor 50. Barone: 5 breakages from stage1_draw.json x rep_01/rep_02 (11 prep tasks, MAX_PREP_JOBS default 6), meshes/GT/contact_graph.txt from STAGE1_PREP_DIR, uuids from breakage_meta.json when present else sorted glob, pot-letter Q, floor 50, prep_sec in timing.json. Assembly (MAX_ASM_JOBS default 2): container manifest rewrite (RUN_DIR to /barone, STAGE1_PREP_DIR to /stage1, DATASET to /Dataset/SfS_pp), gt-probe, eligible-shard count, skip with rc 0 + no_state status + header-only clusters.tsv when fewer than 2 eligible, otherwise clean stale prep/assembly, unique /tmp/asm-<job>-<task> dir, binds /src:ro /barone /stage1:ro /Dataset/SfS_pp:ro, env -u SFS_AXIS_SIGN with SFS_STAGE_TRACE=1, asm_sec merged into timing.json. score-run with --nominal-l 250.0 for Barone only; render pot_a_control.png (Blind Pot A) and assembly_plate.png titled per breakage/repeat; finally the exact reporter invocation from ticket line 99, exiting with its exit code.

Tests (suite written under C:/Users/hermi/AppData/Local/Temp/barone04_tests, outside the repo, deleted after the run; worktree left free of test files and bytecode):

- Command: PYTHONDONTWRITEBYTECODE=1 python -B C:/Users/hermi/AppData/Local/Temp/barone04_tests/test_stage1_report.py
- First run: 9 of 12 passed; 3 failures were test-fixture miscounts on my side (CAND/SURV numbers are tag-line counts, one surfaces row, and the funnel has 30 columns per the ticket line 78 list). Expectations fixed test-side only; the module was not changed.
- Final run: Ran 12 tests in 2.618s - OK. Coverage: parse_assembly_log tag counts, dropped lines, last-match accuracies, missing file; parse_prep_summary hand-computed counts including blind_axis handling, floor boundary (bl0=50 admitted at floor 50, bl0=40 admitted at floor 30), dropped_by_stage, missing file; evaluate_pota_control valid case plus six single-condition breakages (rc=1, sherd 7/8, edge 14/15, oriented_90=7, paper_edges=14, missing score.json), PNG fallback name and no-PNG case; build_stage1_report end-to-end synthetic batch (best repeat rep_02 for class_1_13 and rep_01 for class_3_14, axial+appendage kept separate from non-axial class_5 with best-only group sums, seat_bar_pct 7.0710678 from 17.67767mm/250mm, timing totals, winning plate copied byte-identical, both status.txt formats); BATCH_VOID still writes all three outputs and CLI returns 1; valid CLI returns 0; import hygiene in a subprocess with sys.modules["rtree"] = None before import; bash -n syntax check of the sbatch.
- Syntax: "C:/Program Files/Git/bin/bash.exe" -n C:/PR/worktrees/structure-from-sherds-pp/04/hpc/sbatch/barone_s4_stage1_pilot.sbatch -> exit 0 (BASH_N_OK).
- git -C C:/PR/worktrees/structure-from-sherds-pp/04 status --porcelain -> only the two new untracked deliverables plus this ticket report; temp test directory verified removed.

ready
