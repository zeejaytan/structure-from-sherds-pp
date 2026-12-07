# Testing SfS++ on Barone et al.'s uneroded Nuragic archive

**Prior work searched:** Data record https://doi.org/10.15161/oar.it/396dr-9yj86 (openaccessrepository.it v1 2026-03-23, CC BY 4.0; already fetched and md5-verified on Spartan at `/data/gpfs/projects/punim2657/CSC/runs/20261204-1419_a68e5e7_barone-fetch/out/`). Paper: Barone, Magalini, Panerai, Bombini (2026), ICCSA 2026 AAMDA workshops, LNCS 16758, https://link.springer.com/chapter/10.1007/978-3-032-30497-1_1. GitHub `https://github.com/CHNet-AI-Barumini/Synthetic-Fragment-Dataset-Generation` still 404 (checked 2026-11-30). Web/GitHub search (2026-12-07) for `"SeongJong-Yoo/structure-from-sherds-pp"` / `"Structure-From-Sherds++"` with `"Barone"` or `"Nuragic"` and for published per-form mm heights of `class_1`–`class_5`: nothing found. Reused workspace assets: Barone zips (`barone-fetch`), geometry audit (`CSC/runs/20261204-2231_476a5bf_barone-audit/out/breakages.csv`), frozen draws (`C:/PR/.scratch/barone-wear/draw.json`, `draw-smoke.json`), `SfSpp_preprocessing` `main` @ `e43c1459`, `structure-from-sherds-pp` `/opt/sfs-pristine` + `sfs_pristine_assembly.sif` + `hpc/tools/main_pristine_batch.cpp`, and `tora/scripts/own_place.py`.

**Answers:** S4

**Status:** ready-for-agent (Grill Round 1 accepted recommended 2026-12-07; Codex independent second plan merged 2026-12-07; Round 2 settled with conservator's explicit requirement that the SfS++ pipeline generate the axis from scratch)

## Intention (conservator, 2026-12-07)

> start new intention for SFS++, i want to test the Barone et al.'s uneroded archive, see if SFS++ can reassemble them. let's start with grill, then to spec plus use codex to get 2nd spec and then to tickets
>
> the sfs++ pipeline need to include the step that generate the axis

## What the data is (verified from `barone-audit` & `barone-fetch`)

- **Archive on Spartan:** `/data/gpfs/projects/punim2657/CSC/runs/20261204-1419_a68e5e7_barone-fetch/out/` (`Ceramic_objects.zip`, `uneroded_dataset.zip`; md5s verified). Keep zips intact; unpack only selected breakages in `$TMPDIR` or per-run staging (never unpack 3,730 STLs onto GPFS).
- **5 Nuragic vessel forms (`class_1`–`class_5`),** 60 synthetic breakages each (300 total, 6–20 sherds per breakage).
- **Units & walls:** Normalized so assembled longest bounding-box side `L ≈ 1.0` (**no millimetres**). All 5 forms are hollow shells with walls `2.02–2.84%` of `L` (`class_1`: `2.8%`, `class_2`: `2.6%`, `class_3/4/5`: `2.0–2.1%`).
- **Clean-mesh geometry:** `0` open edges, **`0/552` watertight** (non-manifold edges), ~44k–71k faces/sherd, up to `15.0%` flipped face normals on `class_5` (`<= 4%` on `class_1/2/4`, `11.6%` on `class_3`), no shared vertices across joins (remeshed), clean joins touch on `80.7–91.8%` of break vertices.
- **Ground truth:** Fragments start in their assembled pose (`T = I`) with **no released contact graph**.
- **Draws:** `C:/PR/.scratch/barone-wear/draw.json` (50 breakages = 5 forms × 2 bands `[6–10, 11–20]` × 5, 552 sherds; SHA-256 `92a12e9e76b9...` matches after CRLF→LF normalization — stage LF bytes) and `draw-smoke.json` (5 breakages = `class_1/13`, `class_2/01`, `class_3/14`, `class_4/11`, `class_5/12`, **71 sherds**, all in the `11–20` band; SHA-256 `335cedb350d6...`; retains parent `n: 50` header, always count actual `breakages` entries).

## Settled Decisions (Grill Rounds 1 & 2, 2026-12-07)

1. **Question & scope (`S4`):** Independent outside-corpus generalisation test of our current hands-off SfS++ pipeline on Barone et al.'s **uneroded** Nuragic archive, reported per form (`class_1`–`class_5`) and sherd band (`6–10`, `11–20`). Eroded pairs are out of scope.
2. **Whole-form pre-gate:** Before any assembly run, inspect all 5 intact forms in `Ceramic_objects.zip` scaled to `L = 250 mm` (3-view + section renders, radial deviation from a surface of revolution by height, appendages) and classify each as `axial`, `axial+appendage`, or `non-axial` so non-axial forms are reported as **scope**, never method failure.
3. **Nominal test scale:** Uniform **`L = 250.0 mm`** across all 5 forms (giving `5.0–7.1 mm` hollow walls in the standard 1× Pot A–J regime; no 3× Juglet scaling hack). Report every distance as **% of `L`** beside nominal mm, stating explicitly that mm is a chosen test scale, not a museum measurement.
4. **Self-contained pipeline with blind axis generation (hands-off, no per-form tuning):**
   - The SfS++ pipeline MUST generate its own axes from scratch with **zero GT or supplied-axis leakage**.
   - Exact per-sherd chain (1× pot recipe):
     1. Scale assembled clean breakage to `L = 250 mm`, center at origin, apply a seeded proper 3D rigid transform `P_i = (R_i, t_i)` (bounded translation `[-50, +50] mm` so CloudCompare `-GLOBAL_SHIFT AUTO` triggers zero shift), export `*_Mesh.obj`, save `GT_T_i = P_i⁻¹` (4×4 rows).
     2. Run `cc_mesh_to_pcd.sh` (CloudCompare `2.12.4`, 1M face samples, octree normals `0.5`, MST `k=6`, SOR `medium`) → `*_Point.pcd`; verify zero global shift and bbox match to posed OBJ.
     3. **Blind starting-axis generation (`sfs_axes` single-cloud bootstrap):** load `_Point.pcd` as `(6, n)` `[x,y,z,nx,ny,nz]` (deterministic uniform stride to ~25k points) and call existing `sfs_axes.potsac.run_potsac_union(C0, C1=None, seeds=range(10), step=10, max_candidates=6, normalized=True, line_rule=True, base_orient=True, tri_select=True, appendage_trim=False)` (`sfs_axes/potsac.py:421`), writing position-first 6-column `*_Axis.xyz` via `sfs_axes.io_axes.write_axes` (`sfs_axes/io_axes.py:21`).
     4. Run `MeshPreprocessingHeadless` inside `pcl_191_nurbs.sif` in an isolated per-sherd directory under a 14-char alias (e.g. `Pot_Q_Piece_01`), with shipped 1× pot env (`SFS_PAPER_CHAIN=1 SFS_PAPER_THETA=3.4 SFS_PAPER_KAPPA=1.0 SFS_PAPER_NB=10 SFS_SMOOTHNESS_DEG=3.4 SFS_CURVATURE_THRESH=1.0`, `SFS_WALL_PAIR_FILTER=pair` default ON) and `SFS_AXIS_FILE` pointing to Step 3's blind starting axis → `Surface_0.xyz`, `Surface_1.xyz`.
     5. Run `EdgeLineExtractionHeadless` in the same isolated stage with Step 3's blind starting axis at `Dataset/Axes/<alias>_Axis.xyz` (matching `t09`'s sequence where both C++ binaries read the starting axis) → segmented ASCII `Breakline_0.pcd` (`Bl0`) and `Bl1` (keep `Surface_F` absent for Pot A parity).
     6. **Final two-wall axis generation (`sfs_axes` `e43c1459`):** run the shipped two-wall `run_potsac_union(C0, C1)` on Step 4's `Surface_0` & `Surface_1` (`seeds=range(10), step=10, max_candidates=6, normalized=True, line_rule=True, base_orient=True, tri_select=True, appendage_trim=True` 4.0×/1.2×, `--flag-out`) → final `*_Axis.xyz` + advisory appendage flags for assembly.
     7. **Pot A blind control gate before Barone:** prove this complete blind chain (Steps 2–6, ZERO authors' axes anywhere) on Pot A achieves `8/8` sherds, `15/15` edges.
5. **Assembler runtime loader & parity:** Keep all matching/registration/ranking C++ code (`class/*.cpp`) untouched. Add an optional `SFS_MANIFEST=<path>` mode in `hpc/tools/main_pristine_batch.cpp` (removing the dead uninitialized `graph_dummy` read and exporting per-cluster membership alongside `*_T.txt`), running `k=5, b=3, FLOOR=50`, `SFS_AXIS_SIGN` OFF (no GT sign-guard leakage), `2` repeats per breakage, with Pot A riding as positive control in every batch (`8/8`, `15/15` or batch void).
6. **Ground truth & dual scoring:**
   - Derive the symmetric zero-diagonal physical contact graph in the clean assembled frame at **`0.454%` of `L` (`1.135 nominal mm` at `L = 250 mm`)**, recording support area and gap per pair and flagging point-only / grazing contacts for visual review before scoring.
   - Independently score saved transforms + cluster membership (never relying on legacy `SaveAcc` / `CountResult`, which drop disabled sherds from the denominator and ignore predicted adjacency):
     - **Workspace scale-free seating (`own_place` + `right_way_round`):** align the largest predicted cluster rigidly to truth via its largest-area member (disclosed per run; unjoined clusters and dropped sherds count as unseated, full drawn sherd count kept in denominator), reuse `tora/scripts/own_place.py` `score_draw` at **`7.07%` of `L` (`17.68 nominal mm`)**, with both `90°` and strict `30°` turn gates.
     - **Paper-style tally:** evaluate each verified reference join once on same-cluster endpoints at literal **`20°` full relative rotation** and **`20%` of `L` (`50 nominal mm`)**, plus strict `5° / 10 mm` join table. Keep legacy `CountResult` on Pot A separately for parity.
   - Report both repeats and select best-of-2 by 90° seated count (tie-breakers: 30° count, own-place count, passing joins), reporting how many repeats reached it and full-reassembly count.
7. **Staged sample & expansion rule:**
   - **Stage 1 pilot:** `draw-smoke.json` (5 breakages, 71 sherds, 1 per form, `11–20` band).
   - **Stage 2 expansion (after conservator gate):** 25 breakages total = the 5 Stage-1 breakages plus the first 2 low-band (`6–10`) and first 2 remaining high-band (`11–20`) breakages per form in frozen `draw.json` order (or all 50 if Stage 1 runtime is cheap and conservator approves). A valid 0-seat pilot still counts as real evidence; Stage 2 depends on scope, renders, measurement integrity, and cost.

## Codex independent second spec merged (2026-12-07)

- **Lead's first draft (saved before Codex ran):** `C:/PR/artifacts/barone-sfs-spec/lead-plan.md`
- **Codex's independent plan:** `C:/PR/artifacts/barone-sfs-spec/codex-plan.md` (`gpt-6.2-sol`, `model_reasoning_effort=high`, `-s read-only`, `387 s`, `2,750,739` input tokens [`2,585,984` cached] / `15,322` output tokens [`2,578` reasoning]).

**Agreed by both:**
- Whole-form axial symmetry & appendage pre-gate on `Ceramic_objects.zip` before assembly; uniform `L = 250 mm` nominal scale with `% of L` primary reporting; `uneroded_dataset.zip` read in place / unpacked only in `$TMPDIR`; seeded proper 3D rigid poses with exact inverse `GT_T`; derived geometric contact graph at `0.454%` of `L` (`1.135 mm`); runtime manifest loader leaving `class/*.cpp` untouched + Pot A parity (`8/8`, `15/15`); GT-pose breakline probe as diagnostic only; dual scoring (`own_place` 7.07% + paper-style 20°/50 mm) with rigid cluster alignment and full sherd denominator; Stage 1 pilot gating Stage 2; DeepSeek via laptop DSH Baton with hidden checks written first + Codex review on code tickets.

**Adopted from Codex (lead had missed them — every item verified at `file:line`):**
1. **`MeshPreprocessingHeadless` exits `42` without an axis** (`SfSpp_preprocessing/mesh_processing_headless.cpp:4991-5025`, `dieNoAxis`): refuted lead's Pass-1 axis-free assumption; adopted blind single-cloud `sfs_axes` bootstrap (`sfs_axes/potsac.py:421`, `run_potsac_union(C0, C1=None)`) feeding both `MeshPreprocessingHeadless` and `EdgeLineExtractionHeadless` (exact `t09` sequence), followed by shipped two-wall `sfs_axes` (`e43c1459`), gated on blind Pot A (`8/8`, `15/15`).
2. **Hard 14-character stem truncation + directory scan + shared `Segments/`** (`mesh_processing_headless.cpp:355-360, 6313-6325`; `edgeline_extraction_headless.cpp:1680-1695, 3840-3842`): stage every sherd in a fresh isolated directory under a 14-char alias (`Pot_Q_Piece_01`) mapped back to its UUID; keep `Surface_F` absent (Pot A parity; `_FracturedSurfacePts.pcd` is a different artifact).
3. **GT leakage & shim traps in `main_pristine_batch.cpp`** (`:213`, `:232-247`, `:366-369`, `:426-443`, `:475-512`): keep `SFS_AXIS_SIGN` OFF (it reads `GT_trans`/`GT_graph`), treat `SFS-NO-CANDIDATES` (`exit 0`, empty `out_state_`) explicitly as 0 seated (not crash/infra fail), remove the dead uninitialized `graph_dummy` read, export cluster membership alongside transforms, and score independently in Python rather than trusting `SaveAcc` / `CountResult`.
4. **Post-read breakline deduplication** (`structure-from-sherds-pp/class/data_structure.cpp:327-357`): `ReadPCDFileWithInfo` strips consecutive duplicate points without remapping segment indices before the `< 50` drop gate; our GT-pose breakline probe must check **post-read** point counts and segment spans.
5. **Draw file quirks** (verified directly): `draw-smoke.json` holds 5 breakages / **71 sherds** (all `11–20` band) while retaining `n: 50` from its parent; `draw.json` matches its published SHA-256 only after CRLF→LF normalization (stage LF bytes on Spartan).
6. **Grazing contacts & tie-breaker:** record support area + gap per contact pair and flag point-only / grazing contacts before scoring; explicit best-of-2 tie-break order (`90°` count → `30°` count → `own_place` → passing joins).

**Rejected from Codex (and why):**
- Grouping Stage 1 pilot, Stage 2 expansion, and Read-out into one combined Ticket 04: rejected because `S4` has a mandatory conservator review gate between Stage 1 and Stage 2, and `docs/agents/workflow.md` requires single-context tickets. Kept 6 vertical tickets (04 Stage 1 pilot & gate, 05 Stage 2 evaluation, 06 read-out & close `S4`).

## Seams (where the work is tested)

1. **Scope & truth:** 3-view + section renders and radial-deviation measurements of all 5 intact forms (`Ceramic_objects.zip`, `L = 250 mm`); posed OBJ round-trip (`GT_T * p_rand == p_assembled` to `< 1e-6 mm`, zero CloudCompare `-GLOBAL_SHIFT` drift); contact-graph synthetic fixture with a face-interior seam and a near-miss.
2. **Manifest loader parity:** Pot A via `SFS_MANIFEST` vs compiled `POT_A` on the same node: both `8/8` sherds, `15/15` edges, matching cluster membership and relative poses; negative tests for malformed matrices, duplicate IDs, `<50`-point dropped sherd, and empty `out_state_` (`exit 0` → 0 seated).
3. **Blind axis-generation & preprocessing chain:** Full blind chain (`cc_mesh_to_pcd.sh` → single-cloud `sfs_axes` starting axis → `MeshPreprocessingHeadless` → `EdgeLineExtractionHeadless` → two-wall `sfs_axes` `e43c1459` → assembler) verified on **Pot A with zero authors' axes** (`8/8` sherds, `15/15` edges) before running Barone; isolated 14-char sherd stages; post-read `Bl0` GT-pose gate probe (diagnostic only, separate output namespace).
4. **Independent dual scorer:** Unit fixtures for exact recovery (`100%` / `0` error), global rigid motion (`100%`), a sherd turned `> 90°` (fails `right_way_round`), a swapped sherd (fails `own_place`), and a 2-cluster disconnected output (second cluster unseated, full sherd count kept in denominator).
5. **Stage-1 pilot visual gate:** 5 breakages (`draw-smoke.json`, 71 sherds) × 2 repeats + Pot A control (`8/8`, `15/15`), before/after 3-view renders (`20 mm` bars, nominal `L = 250 mm` noted), full per-stage attrition funnel + runtime presented to conservator before Stage 2 runs.

## Tickets & Staffing

All tickets live in `structure-from-sherds-pp/.scratch/barone-uneroded/issues/` with `Answers: S4`:

| # | Ticket | Repo(s) touched | Hand-over |
|---|---|---|---|
| 01 | `01-scope-and-truth-freeze.md` | `structure-from-sherds-pp` (scripts + `.scratch/barone-uneroded/`) | DeepSeek (DSH Baton, hidden check first + Codex review) for audit/prep scripts; lead runs Spartan job, inspects renders, and classifies the 5 forms |
| 02 | `02-runtime-manifest-loader-and-pota-parity.md` | `structure-from-sherds-pp` (`hpc/tools/main_pristine_batch.cpp` + parity harness) | DeepSeek (DSH Baton, hidden check first + Codex review) |
| 03 | `03-blind-preprocessing-probe-and-scorer.md` | `SfSpp_preprocessing` / `structure-from-sherds-pp` (blind pipeline runner, probe, dual scorer, renderer) | DeepSeek (DSH Baton, hidden check first + Codex review); lead verifies blind Pot A `8/8`, `15/15` gate |
| 04 | `04-stage1-pilot-run-and-gate.md` | Run + evidence + renders | Lead runs & polls Spartan jobs, inspects all 5 renders, presents Stage-1 gate to conservator |
| 05 | `05-stage2-evaluation-run.md` | Run + evidence (25 or 50 breakages) | Lead runs & polls Spartan jobs to `COMPLETED 0:0`, verifies Pot A control |
| 06 | `06-readout-and-close-s4.md` | Read-out, visual QA, `intent/S4`, board | Lead only (judgement never delegated) |

## Out of scope

Barone eroded archive (`eroded_dataset.zip`); per-form SfS++ parameter tuning or C++ matching/ranking algorithm changes; any claim about Caucasus/Rabati handmade pottery from Nuragic synthetic vessels.
