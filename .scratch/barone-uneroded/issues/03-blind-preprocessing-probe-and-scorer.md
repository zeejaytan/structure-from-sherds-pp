# 03: Blind axis-generation preprocessing runner, GT-pose breakline probe, dual scorer, and renderer

**What to build:** Build and verify the self-contained, leak-free 1× SfS++ preprocessing, diagnostic, scoring, and rendering harness for arbitrary vessels — **including blind axis generation from scratch** so no authors' or GT axis ever enters preprocessing or assembly:
1. **Isolated 14-char per-sherd preprocessing runner** (for each sherd in a fresh working dir under a 14-char alias e.g. `Pot_Q_Piece_01` mapped back to its UUID, avoiding `substr(0, 14)` truncation, directory scans, and shared `Segments/`):
   - `cc_mesh_to_pcd.sh` (`CloudCompare 2.12.4`, 1M points, octree normals `0.5`, MST `k=6`, SOR `medium`) → `*_Point.pcd`; assert **zero `-GLOBAL_SHIFT` offset** (bbox agrees with posed OBJ to `< 0.1 mm`) and `>= 10,000` points.
   - **Step A — Blind starting-axis generation (`sfs_axes` single-cloud bootstrap):** load `_Point.pcd` as `(6, n)` `[x,y,z,nx,ny,nz]` (deterministic uniform stride to ~25k points) and call `sfs_axes.potsac.run_potsac_union(C0, C1=None, seeds=range(10), step=10, max_candidates=6, normalized=True, line_rule=True, base_orient=True, tri_select=True, appendage_trim=False)` → position-first `*_Axis.xyz` (`SFS_AXIS_FILE` + `Dataset/Axes/<alias>_Axis.xyz`).
   - `MeshPreprocessingHeadless` (`pcl_191_nurbs.sif`, shipped Pot A–J 1× env: `SFS_PAPER_CHAIN=1 SFS_PAPER_THETA=3.4 SFS_PAPER_KAPPA=1.0 SFS_PAPER_NB=10 SFS_SMOOTHNESS_DEG=3.4 SFS_CURVATURE_THRESH=1.0`, `SFS_WALL_PAIR_FILTER=pair` default ON) → `Surface_0.xyz`, `Surface_1.xyz` (verify 0 dup XYZ, non-empty both walls, log `[PAPER-234]` interior classification and `[SFS-79] WALLPAIR`).
   - `EdgeLineExtractionHeadless` (same isolated dir, reading Step A's blind starting axis) → segmented ASCII `Breakline_0.pcd` (`Bl0`) + `Bl1` (keep `Surface_F` absent).
   - **Step B — Final two-wall axis generation (`sfs_axes` `e43c1459`):** call shipped two-wall `run_potsac_union(C0, C1)` on `Surface_0` & `Surface_1` (`seeds=range(10), step=10, max_candidates=6, normalized=True, line_rule=True, base_orient=True, tri_select=True, appendage_trim=True` 4.0×/1.2×, `--flag-out`) → final `*_Axis.xyz` + advisory appendage flags for assembly.
2. **Pre-assembly GT-pose breakline probe (diagnostic only, separate output namespace, never read by preprocessing or assembly):** reproduces `ReadPCDFileWithInfo`'s consecutive-duplicate strip to verify post-read `Bl0` point count (`>= 50` admission) and valid segment spans, measures same-face inner/outer agreement across true contact pairs, and reports 2 mm + normal-agreement pass rate at GT pose.
3. **Independent dual scorer:** aligns the largest predicted cluster rigidly to GT via its largest-area member (disclosed per run; other clusters and dropped sherds count as unseated, full drawn sherd count kept in denominator) and computes BOTH:
   - Workspace scale-free seating via `tora/scripts/own_place.py` (`score_draw` at `7.07%` of `L` = `17.68 nominal mm`, `90°` and strict `30°` turn),
   - Paper-style edge/sherd tally on same-cluster reference joins (`20°` full relative rotation, `20%` of `L` = `50 nominal mm`) plus strict `5° / 10 mm` join table,
   - Best-of-2 selection (`90°` seated → `30°` seated → `own_place` → passing joins) with how many repeats reached it.
4. **3-view renderer:** renders scrambled input, ground truth, and best predicted assembly (`>= 180 DPI`, `20 mm` scale bars, noting nominal `L = 250 mm`, honest title showing actual seated counts — never hardcoded pass captions).

**Answers:** S4

**Blocked by:** 01, 02

**Status:** ready-for-agent

**Worker:** unassigned

**Budget:** large 8

**Hand-over:** DeepSeek: C:/PR/artifacts/dsh-handover/barone-sfs-03/ (hidden check written first: scorer unit fixtures — exact recovery, global rigid shift, >90° turned sherd, swapped sherd, 2-cluster disconnected output, no-state output; post-read dedup probe fixture; 14-char alias isolation & zero-shift check) + Codex review before lead's. Lead runs and verifies the **blind Pot A end-to-end gate** (`8/8` sherds, `15/15` edges with ZERO authors' axes anywhere).

**Repo:** `structure-from-sherds-pp` (harness scripts under `.scratch/barone-uneroded/` or `hpc/`; calls `SfSpp_preprocessing` `main` @ `e43c1459` read-only — zero edits to `sfs_axes/` or C++ preprocessing algorithms)

**Acceptance criteria:**
- [ ] Hidden acceptance check (scorer unit fixtures, post-read dedup probe, alias isolation, renderer non-empty/scale-bar check) and Codex review pass.
- [ ] **Blind Pot A end-to-end gate (Seam 3):** running the complete blind chain (including single-cloud starting-axis generation + `MeshPreprocessingHeadless` + `EdgeLineExtractionHeadless` + two-wall `sfs_axes` `e43c1459` + `SFS_MANIFEST` assembler, zero authors' axes anywhere) on Pot A achieves **`8/8` sherds, `15/15` edges** (`sacct COMPLETED 0:0`, recorded in `SfSpp/runs/index.tsv`).
- [ ] Zero edits to `SfSpp_preprocessing/sfs_axes/`, `mesh_processing_headless.cpp`, `edgeline_extraction_headless.cpp`, or `structure-from-sherds-pp/class/*.cpp`.
- [ ] Code branch merged into `main` and pushed, worktree removed, branch deleted locally and on GitHub.

## Comments
