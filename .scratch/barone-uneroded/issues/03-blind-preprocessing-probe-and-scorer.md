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

**Status:** done
**Working in:** chat on Thinkbook16 (2026-12-09)
**Branch:** 03-blind-preprocessing-probe-and-scorer, in /c/PR/worktrees/structure-from-sherds-pp/03
**Worker:** dsh-barone-s4-03


**Budget:** large 8

**Hand-over:** dsh-opencode-go/muse-ember-1.1-free (user requested 2026-12-09): C:/PR/artifacts/dsh-handover/barone-sfs-03/ (hidden check written first) + Codex review before lead's. Lead runs and verifies the **blind Pot A end-to-end gate** (`8/8` sherds, `15/15` edges with ZERO authors' axes anywhere).

**Repo:** `structure-from-sherds-pp` (harness scripts under `.scratch/barone-uneroded/` or `hpc/`; calls `SfSpp_preprocessing` `main` @ `e43c1459` read-only — zero edits to `sfs_axes/` or C++ preprocessing algorithms)

**Acceptance criteria:**
- [x] Hidden acceptance check (scorer unit fixtures, post-read dedup probe, alias isolation, renderer non-empty/scale-bar check) and Codex review pass.
- [x] **Blind Pot A end-to-end gate (Seam 3):** running the complete blind chain (including single-cloud starting-axis generation + `MeshPreprocessingHeadless` + `EdgeLineExtractionHeadless` + two-wall `sfs_axes` `e43c1459` + `SFS_MANIFEST` assembler, zero authors' axes anywhere) on Pot A achieves **`8/8` sherds, `15/15` edges** (`sacct COMPLETED 0:0`, recorded in `SfSpp/runs/index.tsv`).
- [x] Zero edits to `SfSpp_preprocessing/sfs_axes/`, `mesh_processing_headless.cpp`, `edgeline_extraction_headless.cpp`, or `structure-from-sherds-pp/class/*.cpp`.
- [x] Code branch merged into `main` and pushed, worktree removed, branch deleted locally and on GitHub.

## Hand-over brief (for the DSH worker)

**Boundary:** Edit ONLY inside worktree `C:/PR/worktrees/structure-from-sherds-pp/03`. Create/edit ONLY:
- `hpc/analysis/barone_s4_pipeline.py` (new)
- `hpc/scripts/barone_s4_preprocess_breakage.sh` (new)
- `hpc/sbatch/barone_s4_blind_pota_gate.sbatch` (new)
- `.scratch/barone-uneroded/issues/03-blind-preprocessing-probe-and-scorer.md` (append a `## Report` section at the bottom only)

Touch NO other files, NO other worktrees, and make ZERO edits under `class/`, `CMakeLists.txt`, or `SfSpp_preprocessing/`. Do NOT commit (`git commit` is the lead's). Report, do not conclude; end with one end state from `docs/agents/delegation.md` (`ready`, `incomplete`, `blocked`, or `failed-validation`). Budget: large 8.

**Environment constraint (critical):** Spartan's TORA Python (`$P/TORA/envs/tora/bin/python`) has **NO `rtree`, NO `embree`, NO `torch`, NO `pytorch3d`**. Everything in `barone_s4_pipeline.py` must work with `sys.modules["rtree"] = None` set before importing `trimesh`, using only `numpy`, `scipy.spatial.cKDTree`, `scipy.optimize.linear_sum_assignment`, `trimesh`, `matplotlib` (`Agg` backend), and Python stdlib (plus importing `sfs_axes` from `--sfs-preproc-root` ONLY inside the axis-extraction functions, and importing `hpc/tools/barone_manifest_helper.py`).

### 1. Required public functions & CLI in `hpc/analysis/barone_s4_pipeline.py`

1. `make_alias(slot: int, pot_letter: str = "Q") -> str`:
   - Returns `f"Pot_{pot_letter}_Piece_{slot + 1:02d}"` (exact 14 characters matching SfS++ `substr(0, 14)` and `Pot_X_Piece_NN`). Raises `ValueError` if `slot` is outside `0 <= slot < 99` (check `isinstance(slot, bool)`!) or if `pot_letter` is not a single ASCII letter.

2. `check_pcd_bbox_vs_mesh(mesh_obj_path, pcd_path, max_offset_mm=1.0, min_points=10000) -> dict`:
   - Loads OBJ vertices (`v` lines or `trimesh`) and ASCII PCD points (`DATA ascii` -> `x y z nx ny nz`, ignoring blank/comment lines).
   - Verifies `n_points >= min_points`, finite coordinates, and `max_bbox_diff_mm = max(abs(pcd_min - mesh_min).max(), abs(pcd_max - mesh_max).max()) <= max_offset_mm` (catches any CloudCompare `-GLOBAL_SHIFT` offset).
   - Returns `{"ok": bool, "n_points": int, "max_bbox_diff_mm": float, "mesh_bbox": [min3, max3], "pcd_bbox": [min3, max3], "reason": str}`.

3. `load_pcd_xyz_normals(pcd_path, target_points=25000) -> np.ndarray`:
   - Reads ASCII PCD after `DATA ascii`, parses `x y z nx ny nz`, drops non-finite or near-zero-norm normal rows (`||n|| <= 1e-12`), applies deterministic uniform stride `step = max(1, n // target_points)` when `target_points` is set (`> 0`), and returns `(6, m)` float64 `[x, y, z, nx, ny, nz]`. Raises `ValueError` if fewer than 6 valid points remain.

4. `run_blind_start_axis(pcd_path, out_axis_xyz, sfs_preproc_root, target_points=25000) -> dict`:
   - Adds `os.path.abspath(sfs_preproc_root)` to `sys.path` if missing, imports `sfs_axes.potsac` and `sfs_axes.io_axes`.
   - Loads `C0 = load_pcd_xyz_normals(pcd_path, target_points=target_points)`.
   - Calls `sfs_axes.potsac.run_potsac_union(C0, C1=None, seeds=range(10), step=10, max_candidates=6, normalized=True, line_rule=True, base_orient=True, tri_select=True, appendage_trim=False)`.
   - Writes position-first `K x 6` `out_axis_xyz` via `sfs_axes.io_axes.write_axes(out_axis_xyz, vt)` (creating parent dirs; raises `RuntimeError` if `vt.shape[1] < 1`).
   - Returns `{"ok": True, "n_lines": int(vt.shape[1]), "n_pts_used": int(C0.shape[1]), "axis_path": str(out_axis_xyz)}`.

5. `run_final_two_wall_axis(surf0_xyz, surf1_xyz, out_axis_xyz, sfs_preproc_root, flag_tsv=None, stem="piece") -> dict`:
   - Loads `C0`, `C1` as `(6, n)` float64 from ASCII N×6 `.xyz` files, validating non-empty both walls, finite values, and counting exact duplicate XYZ rows in each wall (`n_dup_s0`, `n_dup_s1`).
   - Calls `sfs_axes.potsac.run_potsac_union(C0, C1, seeds=range(10), step=10, max_candidates=6, normalized=True, line_rule=True, base_orient=True, tri_select=True, appendage_trim=True)`.
   - Writes `out_axis_xyz` via `write_axes`. If `flag_tsv` is non-empty, calls `sfs_axes.appendage.assess_standalone_appendage(C0, C1, vt)` and appends one TSV row (`stem\tflagged\treasons\tl2_over_l1\tthick_over_l2\twrap_deg\tmed_norm_res\tarm_spread_deg`, creating header if new/empty).
   - Returns `{"ok": True, "n_lines": int(vt.shape[1]), "n_s0": int, "n_s1": int, "n_dup_s0": int, "n_dup_s1": int, "flagged": bool_or_none, "reasons": str}`.

6. `read_bl0_post_dedup(pcd_path, floor=50) -> dict`:
   - **Reproduces `BreakLine::ReadPCDFileWithInfo` (`class/data_structure.cpp:178-355`) byte-for-logic:**
     - Read non-empty lines (`strip()` empty lines).
     - If `len(lines) >= 2` and `lines[1].split()[0] == "#"`: parse `totalSegments`, `totalPts`, `info_index` from `lines[1].split()[:4]`; read `totalSegments` segment rows `(start, end, flag)` from `lines[2 .. totalSegments+1]`; strip `totalSegments + 12` header lines; parse remaining rows as `x y z nx ny nz`; apply the **exact cyclic consecutive-duplicate filter**: keep index `i` iff `||p[(i + 1) % raw_n] - p[i]|| > 0.0` (matching `data_structure.cpp:331-339`!); validate `valid_segments`: every segment satisfies `1 <= start <= end <= raw_points`. Return `{"format": "headered", "raw_points": int, "post_dedup_points": int, "admitted": post_dedup >= floor, "points": (M, 3), "normals": (M, 3), "segments": list, "valid_segments": bool}`.
     - Else (standard PCD fallback, matching `data_structure.cpp:245-296`): find the first `DATA` line, parse point rows after it (`x y z [nx ny nz]`, defaulting normals to `(0, 0, 1)`), no cyclic dedup, `segments = [[1, M, 0]]`, `valid_segments = (M > 0)`.

7. `probe_breakage_gt_pose(bl0_paths, surf0_paths, surf1_paths, gt_t_paths, contact_matrix, floor=50, seam_tol_mm=2.0, normal_cos_min=0.5) -> dict`:
   - Diagnostic only (separate output namespace, never read by preprocessing or assembly). Reads each sherd's post-dedup `Bl0` and optional `Surface_0`/`Surface_1` (missing or `< floor` files cleanly yield `admitted=False`), transforms points (`R p + t`) and normals (`R n`) by 4x4 `GT_T_i`.
   - For every reference contact pair `(i, j)` (`i < j`, `contact_matrix[i][j] == 1`) with both `i` and `j` admitted:
     - Bidirectional `Bl0` nearest-neighbor distances via `cKDTree`: `seam_2mm_frac` = fraction of points across both sides with NN distance `<= seam_tol_mm`; among points within `seam_tol_mm`, compute `normal_abs_agree_frac` (`|n_i · n_j| >= normal_cos_min`) and `normal_signed_agree_frac` (`n_i · n_j >= normal_cos_min`). A pair passes if `seam_2mm_frac > 0.0` and `normal_abs_agree_frac >= 0.5` (report exact fractions!).
     - Interior/exterior same-face agreement across contact `(i, j)`: when `S0_i`, `S0_j`, `S1_j` (and/or `S0_j`, `S0_i`, `S1_i`) exist and are non-empty, take `S0_i` points within `3 * seam_tol_mm` of `S0_j ∪ S1_j` (or all if sparse), check `median(d(S0_i_near, S0_j)) <= median(d(S0_i_near, S1_j))` (both directions `i->j` and `j->i` if available) -> `same_face_ok: bool | None`.
   - Aggregate across tested pairs: `{"n_sherds": N, "n_admitted": int, "post_dedup_counts": list[int], "valid_segments_all": bool, "contact_pairs_total": int, "contact_pairs_tested": int, "seam_2mm_pass_rate": float, "normal_agree_rate": float, "same_face_agree_rate": float, "pairs": list[dict]}`.

8. `score_assembly(meshes_posed, gt_t_list, contact_matrix, run_outputs, nominal_L=None, n_sample_per_sherd=1024, seed=0) -> dict`:
   - `meshes_posed`: list of `N` `(v_posed, f)` tuples OR OBJ file paths; `gt_t_list`: list of `N` 4x4 matrices OR `_T.txt` file paths; `contact_matrix`: `N x N` symmetric 0/1 matrix; `run_outputs`: dict matching `barone_manifest_helper.parse_run_outputs` (`state`, `n_shards`, `clusters`, `transforms`).
   - Compute assembled GT meshes `v_gt_i = (GT_T_i[:3,:3] @ v_posed_i.T).T + GT_T_i[:3,3]`. Ruler `unit = float(nominal_L)` if given else longest assembled GT AABB side across all `N` sherds.
   - Deterministically sample `n_sample_per_sherd` area-weighted points per sherd using `np.random.default_rng(seed + slot)` (pure numpy triangle-area CDF + uniform barycentric coords — NO `rtree`) -> `pts_posed[i]`, mapped to `pts_gt[i]` via `GT_T_i`.
   - Count `total_ref_edges = sum(1 for i in range(N) for j in range(i+1, N) if contact_matrix[i][j])`.
   - **No-state / zero-cluster handling:** if `run_outputs.get("state") != "ok"` or no row has `cluster_id >= 0`, return all counts `0` with full `N` / `total_ref_edges` denominators (`n_sherds=N`, `anchor_slot=-1`, `largest_cluster_id=-1`, `largest_cluster_size=0`, `n_clusters=0`, `own_place=0`, `oriented_90=0`, `oriented_30=0`, `swap_allowed=0`, `paper_sherds=0`, `paper_edges=0`, `strict_edges=0`, `total_ref_edges=total_ref_edges`, `unit_mm=unit`, `seat_bar_mm=SEAT_PCT/100.0*unit`, `per_sherd=[...]`, `per_edge=[...]`).
   - **Largest cluster + largest-area anchor alignment:** group slots in `clusters` by `cluster_id >= 0` (must also have `slot in transforms`); pick largest cluster (tie-break: max `graph_score`, then min `cluster_id`). Inside largest cluster, pick `anchor_slot` = member with largest mesh surface area (tie-break: min `slot`). Compute rigid alignment `A = GT_T[anchor_slot] @ np.linalg.inv(transforms[anchor_slot])`. Only sherds inside the largest cluster receive `T_aligned[i] = A @ transforms[i]` and `pts_pred[i]`. Sherds outside the largest cluster (other clusters, unclustered, dropped) are ALWAYS unseated (`status="other_cluster"|"unclustered"|"dropped"`) with full `N` denominator.
   - **Workspace seating bar (`TAU = 0.01`, `SEAT_PCT = 100 * sqrt(TAU / 2)` ≈ `7.071068%`, `TURN_LIMIT_DEG = 90.0`, `STRICT_TURN_DEG = 30.0`):**
     - For `i` in largest cluster: bidirectional unit-box chamfer `cd[i, i] = mean(d_gt2pred**2) + mean(d_pred2gt**2)` via `cKDTree` on `(pts / unit)`, `home_pct = 100 * sqrt(cd[i, i] / 2)`, `point_pct = 100 * median(||pts_pred[i] - pts_gt[i]||) / unit`, `turn_deg` = exact rotation angle (deg, SO(3)-projected `atan2`) of `(T_aligned[i] @ np.linalg.inv(GT_T[i]))[:3, :3]`.
     - `own_place`: count with `cd[i, i] < TAU`.
     - `oriented_90`: count with `cd[i, i] < TAU` AND `point_pct < SEAT_PCT` AND `turn_deg < 90.0`.
     - `oriented_30`: count with `cd[i, i] < TAU` AND `point_pct < SEAT_PCT` AND `turn_deg < 30.0`.
     - `swap_allowed`: Hungarian assignment (`linear_sum_assignment((cd_lc >= TAU).astype(float))`) over largest-cluster members using `cd_lc[a, b]` between `pts_gt[a]/unit` and `pts_pred[b]/unit`.
   - **Paper-style & strict join tally:** for every reference edge `(i, j)` (`i < j`, `contact_matrix[i][j]`):
     - `same_cluster = (cid[i] >= 0 and cid[i] == cid[j] and i in transforms and j in transforms)`.
     - If `same_cluster`: `GT_rel = inv(GT_T[i]) @ GT_T[j]`, `T_rel = inv(transforms[i]) @ transforms[j]`, `D = GT_rel @ inv(T_rel)`. Compute exact `rot_deg` of `D[:3,:3]`, `trans_mm = ||D[:3,3]||`, `trans_pct_L = 100 * trans_mm / unit`.
     - `paper_pass = same_cluster and rot_deg <= 20.0 and trans_mm <= 0.20 * unit` (`50 mm` at `L = 250 mm`).
     - `strict_pass = same_cluster and rot_deg <= 5.0 and trans_mm <= 0.04 * unit` (`10 mm` at `L = 250 mm`).
     - `paper_sherds` = number of distinct sherds `0..N-1` incident to `>= 1` `paper_pass` edge.

9. `select_best_repeat(repeat_scores: list[dict]) -> dict`:
   - Ranks repeats by key `(s["oriented_90"], s["oriented_30"], s["own_place"], s["paper_edges"])`, returning `{"best_index": int, "best_score": dict, "n_repeats": int, "n_reaching_best_oriented_90": int, "n_reaching_best_own": int}`.

10. `render_assembly_plate(meshes_posed, gt_t_list, run_outputs, score_dict, title_prefix, out_png)`:
    - `matplotlib` (`Agg`, `dpi=180`), 3 rows × 3 views (`XY`, `XZ`, `YZ`): Row 1 = Scrambled input (`meshes_posed`), Row 2 = Ground truth (`GT_T`), Row 3 = Best predicted assembly (largest cluster aligned to GT via `anchor_slot`, or clear `"NO ASSEMBLY STATE"` banner on `state != "ok"`). Every panel has equal aspect mm axes and an explicit `20 mm` scale bar; subtitle prints `Nominal test scale: L = <unit_mm:g> mm (not museum mm)`; suptitle prints honest counts from `score_dict` (e.g., `Right way round 90°/30°: X/N (Y/N) | Own place: Z/N | Paper joins: E/E_tot | Largest cluster: C/N`).

11. CLI subcommands: `check-pcd`, `blind-start-axis`, `final-axis`, `gt-probe`, `score-run`, `render-assembly`.

### 2. Preprocessing script `hpc/scripts/barone_s4_preprocess_breakage.sh`
- CLI flags: `--mesh-dir DIR --out-dir DIR --sfs-preproc DIR --mesh-bin PATH --edge-bin PATH --sif PATH --py PATH --apt PATH [--reuse-pcd-dir DIR] [--gt-dir DIR --gt-graph PATH] [--uuids-file PATH] [--floor 50] [--pot-letter Q]`.
- Maps ordered `*_Mesh.obj` files to 14-char aliases via `make_alias`. Per sherd in an isolated `$WORK/sherd_<slot>/` (wiped after exporting):
  1. `$SFS_PREPROC/cc_mesh_to_pcd.sh -i ... -o ... -f` (or copies from `--reuse-pcd-dir` when provided) -> `barone_s4_pipeline.py check-pcd`.
  2. `barone_s4_pipeline.py blind-start-axis` -> `$ST/Dataset/Axes/${ALIAS}_Axis.xyz`.
  3. `$APT exec --bind /data:/data "$SIF" env POT_NAME="Pot_${POT_LETTER}" SFS_AXIS_FILE=... SFS_STATUS_FILE=... SFS_PAPER_CHAIN=1 SFS_PAPER_THETA=3.4 SFS_PAPER_KAPPA=1.0 SFS_PAPER_NB=10 SFS_SMOOTHNESS_DEG=3.4 SFS_CURVATURE_THRESH=1.0 SFS_TREE_UNITS_PER_MM=1.0 "$MESH_BIN"` (with `SFS_WALL_PAIR_FILTER` unset = default ON; all other `SFS_*` unset). Verify 0 dup XYZ and non-empty `Surface_0.xyz` & `Surface_1.xyz`.
  4. Wipe `$ST/Dataset/Breaklines/Pot_${POT_LETTER}` then run `"$APT" exec --bind /data:/data "$SIF" env POT_NAME="Pot_${POT_LETTER}" "$EDGE_BIN"`.
  5. `barone_s4_pipeline.py final-axis` (two-wall `e43c1459` `sfs_axes` + `--flag-out $OUT_DIR/appendage_flags.tsv`) -> `$OUT_DIR/Axes/${UUID}_Axis.xyz`.
- **Zero leakage:** Steps 1–5 NEVER read any external `Axes/` or `GT/` directory. Optional `--gt-dir` / `--gt-graph` are passed ONLY to `barone_manifest_helper.py` when writing `$OUT_DIR/assembly.manifest`. Writes `$OUT_DIR/prep_summary.tsv` recording per-sherd survival/drop stage and counts.

### 3. Spartan gate `hpc/sbatch/barone_s4_blind_pota_gate.sbatch`
- `#SBATCH --account=punim2657 --partition=sapphire --nodes=1 --ntasks=1 --cpus-per-task=8 --mem=64G --time=04:00:00 --job-name=barone_s4_blind_pota`
- Sources `run_from_commit.sh "$CANONICAL" "$SOURCE_COMMIT" "$RUN_DIR"`, archives `SfSpp_preprocessing` commit `e43c145957b1b7352737c13240e48a0d8aa8acf2` via `git -C /data/gpfs/projects/punim2657/sfs_preprocessing archive e43c145957b1b7352737c13240e48a0d8aa8acf2` into `/tmp/preproc-$SLURM_JOB_ID`, builds `MeshPreprocessingHeadless` + `EdgeLineExtractionHeadless` inside `/data/gpfs/projects/punim2657/sfs_preprocessing/pcl_191_nurbs.sif`, and builds `Hierarchy-Batch` (from `$SRC` + `hpc/tools/main_pristine_batch.cpp`) inside `/data/gpfs/projects/punim2657/sfs_main/sfs_pristine_assembly.sif` (Ticket 02 recipe).
- Stages ONLY `original_samples/SfS_pp/Mesh/Pot_A_Piece_01..08_Mesh.obj` (ZERO authors' axes/surfaces/breaklines!), runs `barone_s4_preprocess_breakage.sh`, runs `barone_s4_pipeline.py gt-probe` into separate `out/gt_probe/`, runs `env -u SFS_AXIS_SIGN SFS_MANIFEST=... SFS_STAGE_TRACE=1 ./Hierarchy-Batch 8`, runs `score-run` and `render-assembly`, and asserts **both** `CountResult` (`8/8` sherds, `15/15` edges) AND dual scorer (`oriented_90 == 8`, `paper_edges == 15`), writing `out/gate_report.txt` and exiting non-zero if anything fails.

**Checks the worker may run:**
- `cd C:/PR/worktrees/structure-from-sherds-pp/03 && python -m py_compile hpc/analysis/barone_s4_pipeline.py && bash -n hpc/scripts/barone_s4_preprocess_breakage.sh && bash -n hpc/sbatch/barone_s4_blind_pota_gate.sbatch`


## Comments

## Report

Worker: DeepSeek (muse-ember-1.1-free), laptop session in worktree
C:/PR/worktrees/structure-from-sherds-pp/03 (branch
03-blind-preprocessing-probe-and-scorer). No git commit made.

Files created (only these, plus this Report):
- hpc/analysis/barone_s4_pipeline.py -- all 14 specified functions:
  make_alias, check_pcd_bbox_vs_mesh, load_pcd_xyz_normals,
  run_blind_start_axis, run_final_two_wall_axis, read_bl0_post_dedup,
  probe_breakage_gt_pose, score_assembly, select_best_repeat,
  render_assembly_plate, plus CLI subcommands check-pcd,
  blind-start-axis, final-axis, gt-probe, score-run, render-assembly.
  No rtree/embree/torch/pytorch3d imports; sys.modules rtree poisoned to
  None before the guarded trimesh import.
- hpc/scripts/barone_s4_preprocess_breakage.sh -- per-sherd isolated stage
  (work/sherd_<slot>, wiped after export): staged canonical mesh under the
  alias, cc_mesh_to_pcd.sh or --reuse-pcd-dir, check-pcd gate, blind axis,
  mesh headless (paper env, SFS_WALL_PAIR_FILTER unset = ON), PAPER-234 and
  SFS-79 WALLPAIR log-marker greps, both-walls + zero-duplicate-XYZ checks,
  Breaklines wipe then edge headless (POT_NAME only), final-axis with
  --flag-out, prep_summary.tsv, manifest via barone_manifest_helper.py with
  GT resolved only in the final step. Steps 1-5 read no external Axes/GT.
- hpc/sbatch/barone_s4_blind_pota_gate.sbatch -- SBATCH header as specified;
  run_from_commit.sh checkout; git archive of sfs_preprocessing at
  e43c145957b1b7352737c13240e48a0d8aa8acf2 into /tmp/preproc-<jobid>;
  mesh/edge bins built in pcl_191_nurbs.sif, Hierarchy-Batch by the Ticket 02
  shim recipe in sfs_pristine_assembly.sif; stages only
  Mesh/Pot_A_Piece_01..08_Mesh.obj; preprocess, gt-probe to out/gt_probe,
  env -u SFS_AXIS_SIGN assembly, score-run, render; gate_report.txt asserts
  CountResult 8/8 + 15/15 AND scorer oriented_90==8 AND paper_edges==15
  (nonzero exit on gate fail; probe rates reported, not gated).

Checks run on this laptop (exact results):
- bash -n hpc/scripts/barone_s4_preprocess_breakage.sh: OK.
- bash -n hpc/sbatch/barone_s4_blind_pota_gate.sbatch: OK (rerun after edits).
- Temp standalone test script outside the repo (Temp/barone_s4_test03),
  51 checks, final run ALL PASS (exit 0), deleted after the run. Numbers:
  - make_alias(0,"Q") = Pot_Q_Piece_01 (14 chars; slots are 0-based,
    piece numbers 1-based), (7,"A") = Pot_A_Piece_08, (42,"z") length 14;
    ValueError for slot -1, 99, bool, float 1.5 and letters QQ, 1, non-ASCII.
  - check_pcd_bbox_vs_mesh: aligned cloud ok=True, n_points=12000,
    max_bbox_diff_mm=0.0; cloud shifted +5 mm in x: ok=False, diff=5.0;
    100-point cloud: ok=False (too few points < 10000).
  - load_pcd_xyz_normals: 103 numeric rows (2 invalid) at target 25 ->
    shape (6,26), first xs 0,4,8,12 (stride over numeric rows before the
    validity drop, ticket order); target 0 -> (6,101); 5 valid rows ->
    ValueError.
  - read_bl0_post_dedup headered fixture: raw_points=8,
    post_dedup_points=6 (cyclic next-point rule drops both first-of-pair
    duplicates), kept points exactly [A,B,C,D,E,F], segments [[1,8,0]],
    valid_segments=True; standard fallback: format standard, 3/3 points,
    segments [[1,3,0]]; no-DATA file: 0 points, segments [[1,0,0]],
    valid_segments=False.
  - probe_breakage_gt_pose: identical seam sets (60 pts/sherd) ->
    seam_2mm_frac=1.0, normal_abs_agree_frac=1.0,
    normal_signed_agree_frac=0.0, pass=True, admitted 2/2, post [60,60];
    partner shifted 100 mm -> seam 0.0, pass=False; floor=100 ->
    admitted 0, pairs tested 0.
  - score_assembly perfect 3-cube fixture: own_place=3, oriented_90=3,
    oriented_30=3, paper_edges=3, strict_edges=3, paper_sherds=3,
    swap_allowed=3, anchor_slot=0, unit_mm=210.0, per-sherd cd=0.0,
    turn_deg=0.0. Common Rz(37deg) on all predictions recovered by anchor
    alignment (own_place=3). One sherd flipped 180deg and shifted 500 mm:
    own_place=2, its turn_deg=180.0. Split cluster (slot 2 in cluster 1):
    own_place=2, paper_edges=1, slot 2 status other_cluster. No-state:
    all counts 0, anchor_slot=-1, total_ref_edges=3, per-edge rot None.
  - select_best_repeat: best_index=2 of 3, n_reaching_best_oriented_90=2,
    n_reaching_best_own=2; empty list -> best_index=-1.
  - render_assembly_plate: PNG 2160x2160 px (12 in x 180 dpi), 169713 bytes;
    no-state render also written.
  - run_blind_start_axis on a synthetic 3000-point cylinder against the real
    SfSpp_preprocessing sfs_axes: ok=True, n_lines=1, n_pts_used=3000,
    axis file rows all 6 columns.
  - run_final_two_wall_axis (900+900 wall points): ok=True, n_dup_s0=0,
    n_dup_s1=0, flagged=False; flag TSV header plus one 8-column row
    (stem PieceX, l2_over_l1=0.9804208463206707, wrap_deg=179.396...).
  - CLI check-pcd: exit 0 on aligned cloud, exit 1 on shifted cloud.
  - Import hygiene subprocess (sys.modules rtree=None before import):
    pipeline imports cleanly, torch/pytorch3d absent from sys.modules.

Not run here (needs Spartan): the preprocess script end-to-end and the
sbatch gate itself. Mesh/edge binary names are copied by a *Headless* glob
in the build container and existence-checked on the host afterwards.

Correction after read-only compliance check (subagent table vs ticket lines 90/113):
score_assembly and render_assembly_plate signatures were aligned to the
ticket exactly (score_assembly(meshes_posed, gt_t_list, contact_matrix,
run_outputs, nominal_L=None, n_sample_per_sherd=1024, seed=0);
render_assembly_plate(meshes_posed, gt_t_list, run_outputs, score_dict,
title_prefix, out_png) positional order), with run_outputs unpacked
inside (state/clusters/transforms) and both CLI call sites updated.
The render scale bar is now exactly 20.0 data units in every panel
(was conditional while labelled 20 mm). The sbatch gate now reports
oriented_30 as INFO only (ticket line 131 gates oriented_90==8 and
paper_edges==15 plus CountResult 8/8 and 15/15). Shell --apt is now a
required flag with no default (ticket line 119), matching the sbatch
invocation which passes --apt. Regression retest with a temp script
outside the repo (deleted after): 8 checks ALL PASS -- signature names
and n_sample_per_sherd default 1024 verified via inspect; perfect
3-cube score via the new signature own_place=3 oriented_90=3
oriented_30=3 paper_edges=3 strict_edges=3 unit_mm=210.0 anchor_slot=0;
positional render wrote a 170630-byte PNG; no-state via new signature
anchor_slot=-1 own_place=0 oriented_90=0 total_ref_edges=3. bash -n on
both shell scripts re-run OK after these edits.

End state: ready

## Comments

### Lead & Codex Review (2026-12-10)
- **Worker:** DSH Baton session `session-1f54f87b-bdcf-4f64-8e2e-3f0237707731` (`dsh-opencode-go/muse-ember-1.1-free`, run `hrun-mxfqmtkt-0fd799`), workspace boundary clean.
- **Hidden acceptance check & independent Codex review (`gpt-6.2-sol`, `1,637,176 in / 9,095 out`):** 17 blocking findings fixed by lead review-fix pass:
  - `hpc/analysis/barone_s4_pipeline.py`: added `import csv, re`; fixed `load_pcd_xyz_normals` ceil stride (`<= target_points`); fixed `read_bl0_post_dedup` `valid_segments` check on unreadable/empty segment headers; restricted `score_assembly` `edge_list` to active contacts only; ranked clusters by `len(present)` rather than `len(members)`; removed spurious `0.5 *` factor in `chamfer()` to match `own_place.py`; rendered scrambled input meshes in Row 1 of `render_assembly_plate`; fixed `_parse_manifest` 12-column `SHARD` split.
  - `hpc/scripts/barone_s4_preprocess_breakage.sh`: resolved all path arguments to absolute paths up front; added `Dataset/Surfaces/$POT` and `Temp/{Data,Temp_edge}/$POT` stage dirs; passed `-o "$ST/Dataset/Point/$POT"` directory (plus `modules.sh` guard) to `cc_mesh_to_pcd.sh`; prioritized `Surface_0/1.xyz` before `.ply`; removed unsafe cross-pot regex fallback in `resolve_gt()`.
  - `hpc/sbatch/barone_s4_blind_pota_gate.sbatch`: fixed `MESH_SIF` to `${PREPROC_REPO}/pcl_191_nurbs.sif`; built headless binaries against `/preproc` instead of `/src`; aborted fast on archive/build/prep failures; cleaned stale assembly outputs, propagated `assembly.rc`, and fixed `CountResult` regex + output render filename `pota_blind_assembly.png`.
- `verified: python C:/PR/artifacts/dsh-handover/barone-sfs-03/accept.py -> exit 0 (78/78 passed)`

### Spartan Blind Pot A Gate (2026-12-10)
- **Passing run:** `20261210-0137_7039136_barone-s4-blind-pota` (Slurm job `36572624`, `sacct: COMPLETED|0:0`, `00:28:19`, `spartan-bm186`, commit `70391361d1373a65589fb711862d6946332143d1`), zero authors' axes anywhere.
- **Superseded diagnostic runs:** `36568934` (`FAILED|1:0`, 6s, `sed` missing `/g` on `PLACEHOLDER`), `36570125` (`CANCELLED`, hung in `CloudCompare --version` offscreen Qt event loop under `pipefail` — fixed by subshell-local `export -f CloudCompare` `--version` guard leaving `SfSpp_preprocessing` `e43c1459` untouched).
- **Gate & dual scorer:** `gate_report.txt` = `GATE PASS` (`assembler exit code == 0`, `Sherd accuracy 8/8`, `Edge accuracy 15/15`; independent scorer `oriented_90 = 8/8`, `oriented_30 = 8/8`, `own_place = 8/8`, `swap_allowed = 8/8`, `paper_sherds = 8/8`, `paper_edges = 15/15`, `strict_edges = 8/15`, `unit_mm = 194.132`, `seat_bar_mm = 13.727`, max sherd turn `2.29 deg`, max `home_pct = 0.833%`).
- **Preprocessing & diagnostic probe:** `prep_summary.tsv` `8/8 ok/done` (`841k–843k` PCD points, `max_bbox_diff_mm` `0.022–0.064 mm`, `2,866–32,972` surface points/wall, `bl0` `57–204` points, `mesh_marker=1`, `wallpair_marker=1`, `appendage_flags.tsv` all `False`). `probe.json`: `8/8` admitted, `15/15` contact pairs `seam_2mm_pass_rate = 1.0`, `normal_agree_rate = 1.0`, `same_face_agree_rate = 1.0` (diagnostic `valid_segments_all: false` traced to `EdgeLineExtractionHeadless` writing pre-dedup header `# 2 147 0` with `WIDTH 145` on `Pot_A_Piece_06`; does not affect assembly).
- **Visual verification:** `C:/PR/artifacts/barone-sfs-03/spartan_out/pota_blind_assembly.png` inspected via `read_file`; Row 3 matches Ground truth across XY/XZ/YZ with closed seams and clean circular silhouette.
- `verified: C:/PR/artifacts/barone-sfs-03/spartan_out/gate_report.txt -> GATE PASS (8/8 sherds, 15/15 edges, oriented_30=8)`
- `verified: sacct -j 36572624 -> COMPLETED|0:0 (00:28:19)`

