# 01: Whole-form axial-symmetry pre-gate and frozen Barone truth/contact builder

**What to build:** A Spartan compute-node audit script and data-prep tool that (a) inspects all 5 intact Barone forms in `Ceramic_objects.zip` scaled to nominal `L = 250.0 mm` — measuring radial deviation from a fitted surface of revolution by height, wall thickness, non-manifold/open edges, and appendages, and rendering 3-view + cross-section plates (`20 mm` bars, noting nominal scale) so each form is classified as `axial`, `axial+appendage`, or `non-axial` before any assembly run — and (b) freezes LF-normalized Stage 1 (`draw-smoke.json`, 5 breakages / 71 sherds) and Stage 2 (`25` breakages = Stage 1 + first 2 `6–10` and first 2 remaining `11–20` per form from `draw.json`, plus full `50` option) manifests, extracts clean STLs in `$TMPDIR` (verifying exact ZIP member sets and frozen UUID order), scales each breakage uniformly to `L = 250.0 mm`, applies seeded proper 3D rigid poses `P_i = (R_i, t_i)` (bounded translations `[-50, +50] mm`) writing `*_Mesh.obj` and `GT_T_i = P_i⁻¹`, and derives the symmetric zero-diagonal physical contact graph at `0.454%` of `L` (`1.135 nominal mm`) with support area and gap per pair (flagging grazing / point-only contacts).

**Answers:** S4

**Blocked by:** None (can start immediately)

**Status:** done
**Working in:** chat on Thinkbook16 (2026-12-09)
**Branch:** 01-scope-and-truth-freeze, in /c/PR/worktrees/structure-from-sherds-pp/01
**Worker:** dsh-barone-s4-01


**Budget:** medium 5

**Hand-over:** dsh-opencode-go/subq-savant-1.4-free (user requested 2026-12-09): C:/PR/artifacts/dsh-handover/barone-sfs-01/ (hidden check written first) + Codex review before lead's. Lead runs the Spartan job, inspects all 5 form renders via read_file, reviews any flagged grazing contacts, and records the per-form scope classification.

**Repo:** `structure-from-sherds-pp` (`.scratch/barone-uneroded/scripts/` or `hpc/analysis/` + `hpc/sbatch/`, zero edits to `class/*.cpp`)

**Inputs (read-only on Spartan):**
- `/data/gpfs/projects/punim2657/CSC/runs/20261204-1419_a68e5e7_barone-fetch/out/{Ceramic_objects.zip,uneroded_dataset.zip,md5.txt}`
- `C:/PR/.scratch/barone-wear/{draw.json,draw.json.sha256,draw-smoke.json,draw-smoke.json.sha256}` (verify LF SHA-256 `92a12e9e76b9...` and `335cedb350d6...`; never trust `draw-smoke.json`'s inherited `n: 50` field)

**Acceptance criteria:**
- [x] Hidden acceptance check passes `100%` (`0` failures) on the worker's scripts; Codex review blocking findings resolved.
- [x] Spartan CPU job (`COMPLETED 0:0`, polled via `slurm_poll.sh`, run recorded in `SfSpp/runs/index.tsv`) audits all 5 intact forms in `Ceramic_objects.zip` at `L = 250 mm` and writes `forms_symmetry.tsv` + 5 3-view/section PNGs (`>= 180 DPI`, `20 mm` scale bars, nominal scale noted).
- [x] Lead inspects all 5 intact-form renders via `read_file` and records each form's scope classification (`axial`, `axial+appendage`, or `non-axial`) in `## Comments` before any assembly run.
- [x] Frozen LF draw files + SHA-256s for Stage 1 (5 breakages, 71 sherds) and Stage 2 (25 breakages, 5 per form across bands) committed under `.scratch/barone-uneroded/`.
- [x] Posed OBJ + `GT_T` + geometric contact-graph builder verified on Stage 1: exact round-trip `GT_T_i * p_rand == p_assembled` `< 1e-6 mm`, zero ZIP-membership discrepancies, grazing/point-only contacts listed for review.
- [x] Code branch merged into `main` and pushed, no job still running from it, worktree removed, branch deleted locally and on GitHub.

## Hand-over brief (for the DSH worker)

**Boundary:** Edit ONLY inside worktree `C:/PR/worktrees/structure-from-sherds-pp/01`. Create/edit ONLY:
- `hpc/analysis/barone_s4_prep.py` (new)
- `hpc/sbatch/barone_s4_prep.sbatch` (new)
- `.scratch/barone-uneroded/issues/01-scope-and-truth-freeze.md` (append a `## Report` section at the bottom only)
Touch NO other files, NO other worktrees, and NO files under `class/`. Do NOT commit (`git commit` is the lead's). Report, do not conclude; end with one end state from `docs/agents/delegation.md` (`ready`, `incomplete`, `blocked`, or `failed-validation`). Budget: medium 5.

**Environment constraint (critical):** Spartan's TORA Python (`$P/TORA/envs/tora/bin/python`) has **no `rtree` and no `embree`**. Every distance and ray test MUST work with `sys.modules["rtree"] = None` set before importing `trimesh` (never call `trimesh.proximity.closest_point` or `mesh.ray.*`). Use only `numpy`, `scipy.spatial.cKDTree`, `scipy.optimize`, `trimesh` (with `process=True, validate=False`), `matplotlib` (`Agg` backend), and Python stdlib. Implement a self-contained vectorized exact point-to-triangle distance helper `_closest(pts, v, f, tree, max_edge, limit=None) -> (dist, face_idx)` (exact candidate faces incident to vertices within `d0 + max_edge`, chunked to cap memory at <= 2M pairs per batch) and chunked vectorized numpy Möller–Trumbore ray-triangle intersection `_ray_first_hit` (modelled on `C:/PR/CSC/scripts/barone_audit.py`).

**Required public functions in `hpc/analysis/barone_s4_prep.py`:**

1. `audit_whole_form(vertices, faces, nominal_L=250.0) -> dict`:
   - `vertices`: `(N, 3)` float64, `faces`: `(M, 3)` int64. Load via `trimesh.Trimesh(vertices=v, faces=f, process=True, validate=False)`.
   - Scale uniformly so longest assembled AABB side equals `nominal_L` (`250.0`), center AABB at origin.
   - Fit best rotational symmetry axis `(axis_pt, axis_dir)` minimizing robust (median/Huber) radial residual across height bins (initialize from the 3 principal axes of centered vertices, refine 4 line DoFs via `scipy.optimize.minimize` Nelder-Mead/Powell).
   - **Hollow two-wall handling (critical):** split vertices into outer (`n · u_r >= 0`) and inner (`n · u_r < 0`) walls using vertex normals and outward radial vectors `u_r` relative to the fitted axis; compute radial deviations `|r - median(r)|` separately per wall across 40 equal height bins (skipping bins with `< 10` vertices in that wall), then pool residuals across all valid bins. This ensures a smooth hollow cylinder reads ~0 mm radial deviation instead of half its wall thickness.
   - Estimate wall thickness via 1,000 area-weighted skin face samples (rng seed 0), rays cast along `-face_normal` starting `1e-6 * nominal_L` inside, first hit on the same mesh via chunked Möller–Trumbore; set `wall_mm = wall_pct_L = None` if `wall_hit_pct < 50.0`.
   - Count `open_edges` (edges used by 1 face) and `nonmanifold_edges` (edges used by `> 2` faces).
   - Return dict with exact keys: `L_raw`, `scale_to_mm`, `bbox_mm` (`[dx, dy, dz]`), `axis_pt` (`[x, y, z]`), `axis_dir` (`[dx, dy, dz]` unit), `rad_dev_p50_mm`, `rad_dev_p90_mm`, `rad_dev_max_mm`, `rad_dev_p50_pct_L`, `rad_dev_p90_pct_L`, `rad_dev_max_pct_L`, `wall_mm`, `wall_pct_L`, `wall_hit_pct`, `faces`, `watertight` (`bool`), `open_edges` (`int`), `nonmanifold_edges` (`int`), `suggested_scope` (`"axial"` if `rad_dev_p90_pct_L <= 1.0` and `rad_dev_max_pct_L <= 3.0`, `"axial+appendage"` if `rad_dev_p90_pct_L <= 1.5` and `rad_dev_max_pct_L > 3.0`, else `"non-axial"`).

2. `render_whole_form(vertices, faces, audit_dict, title, out_png)`:
   - Using matplotlib `Agg`, write a 4-panel figure (`XY`, `XZ`, `YZ` projections + axial cross-section through centroid containing `axis_dir`, `dpi=180`, equal aspect axes, an explicit `20 mm` scale bar drawn on every panel, and figure subtitle noting `Nominal test scale: L = 250 mm (not museum mm)`).

3. `write_gt_t(path, T_4x4)`:
   - Write **EXACTLY 4 lines** (`%.12f %.12f %.12f %.12f\n`), with line 4 = `0.000000000000 0.000000000000 0.000000000000 1.000000000000\n` and **NO trailing blank line** (`class/data_structure.cpp:698` `Trans::Read` loops `i < num - 1` and crashes out-of-bounds if extra lines exist).

4. `pose_breakage(meshes_raw, seed, nominal_L=250.0, trans_bound_mm=50.0) -> dict`:
   - `meshes_raw`: list of `(vertices, faces)` in assembled raw Barone coordinates.
   - Compute assembled AABB across all sherds -> `L_raw = max(extent)`, `scale = nominal_L / L_raw`, `center = 0.5 * (bmin + bmax)`. Scale and center all sherds with this ONE common transform -> `meshes_mm`.
   - With `rng = np.random.default_rng(seed)`, for each sherd `i` draw a Haar-uniform proper rotation `R_i` (`det(R_i) == +1`, verified) and translation `t_i` uniform in `[-trans_bound_mm, +trans_bound_mm]^3`. Form 4x4 `P_i`, transform `v_posed = (R_i @ v_mm.T).T + t_i`, compute exact inverse `GT_T_i = [[R_i.T, -R_i.T @ t_i], [0, 1]]`, and verify `max_roundtrip_err_mm < 1e-6`.
   - Return dict with `L_raw`, `scale_to_mm`, `center_raw`, `meshes_mm`, `meshes_posed`, `P_list`, `GT_T_list`, `max_roundtrip_err_mm`.

5. `build_contact_graph(meshes_mm, touch_frac=0.295/65.0, nominal_L=250.0, min_touch_area_mm2=5.0) -> dict`:
   - `t_mm = touch_frac * nominal_L` (`~1.134615 mm` at `L = 250.0`).
   - For every pair `(i, j)` with `i < j`: AABB overlap prefilter expanded by `t_mm`; evaluate exact `_closest` (NO `rtree`) from face centroids of `i` to triangles of `j` (limit `t_mm`) and vice versa — this detects face-interior seams even when no vertices are close. Also check vertices of `i` against `j` and vice versa for `gap_min_mm`.
   - `touch_area_i_mm2` = sum of areas of faces on `i` whose centroid is `<= t_mm` from `j`; `touch_area_j_mm2` analogously; `touch_area_mm2 = min(touch_area_i_mm2, touch_area_j_mm2)`.
   - `contact = (touch_faces_i >= 1 and touch_faces_j >= 1 and touch_area_mm2 >= min_touch_area_mm2)`.
   - `grazing = (not contact) and (gap_min_mm <= t_mm)`.
   - Return `{"matrix": N×N symmetric zero-diagonal list[list[int]], "pairs": [...], "touch_mm": float(t_mm)}` where each pair dict has `i, j, contact, grazing, gap_min_mm, gap_p50_mm, touch_area_mm2, touch_faces_i, touch_faces_j`.

6. `freeze_draws(draw_json_path, smoke_json_path, out_dir, expected_draw_sha256=None, expected_smoke_sha256=None) -> dict`:
   - Read raw bytes, normalize `\r\n` -> `\n`, check SHA-256 against expected if given (raise `SystemExit(2)` writing nothing on mismatch).
   - Write LF-normalized files into `out_dir`:
     - `stage1_draw.json` (+ `.sha256`): the 5 breakages from `smoke_json_path`, with accurate `"n": 5` and `"total_sherds"` (71).
     - `stage2_draw_25.json` (+ `.sha256`): 25 breakages = Stage 1's 5 breakages plus, per form in `draw_json_path` order, the first 2 breakages from band `"6-10"` and first 2 remaining breakages from band `"11-20"`, with accurate `"n": 25` and `"total_sherds"`.
     - `stage2_draw_50.json` (+ `.sha256`): LF-normalized copy of `draw_json_path`.
   - Return dict with paths, counts, and sha256s.

7. CLI subcommands on `hpc/analysis/barone_s4_prep.py`:
   - `audit-forms --ceramic-zip Z --out DIR [--nominal-L 250.0]` -> `DIR/forms_symmetry.tsv`, `DIR/forms_symmetry.json`, `DIR/renders/class_{1..5}.png`.
   - `freeze-draws --draw D --smoke S --out DIR [--draw-sha SHA] [--smoke-sha SHA]`.
   - `prep-breakages --clean-zip U --draw D --out DIR [--nominal-L 250.0] [--seed 20261207] [--repeats 2] [--only class_N/BB ...]`:
     - Validate BEFORE writing anything (exit 2, writing nothing on error): every selected breakage exists in `U`, its `uuids` list matches the exact ZIP folder member set (`<form>/<breakage>/<uuid>.stl`), and `len(uuids) == breakage["sherds"]`.
     - Read STLs directly via `zipfile` (never unpack the whole zip to disk).
     - Write per breakage `<DIR>/<form>_<BB>/`: `contact_graph.txt` (N×N space-separated ints), `contact_pairs.tsv`, `breakage_meta.json`, and per repeat `rep_01/`, `rep_02/` containing `Mesh/<uuid>_Mesh.obj` and `GT/<uuid>_T.txt` (exact 4 lines via `write_gt_t`).

**Spartan job `hpc/sbatch/barone_s4_prep.sbatch`:**
- Modelled on `C:/PR/CSC/scripts/hpc/barone_audit.slurm`: `#SBATCH --job-name=sfs-barone-prep --partition=sapphire --ntasks=1 --cpus-per-task=4 --mem=64G --time=04:00:00`, `set -euo pipefail`, sources `/data/gpfs/projects/punim2657/agent/pr-workspace/scripts/run_from_commit.sh "$CANONICAL" "$SOURCE_COMMIT" "$RUN_DIR"`, uses `$P/TORA/envs/tora/bin/python` (no `PYTHONNOUSERSITE`), resolves `FETCH_RUN` / `DRAW` / `SMOKE` from env or `run.json` params via `readlink -f`, runs `audit-forms`, `freeze-draws`, and `prep-breakages` on Stage 1 into `$RUN_DIR/out`.

**Checks the worker may run:**
- `cd C:/PR/worktrees/structure-from-sherds-pp/01 && python -m py_compile hpc/analysis/barone_s4_prep.py && bash -n hpc/sbatch/barone_s4_prep.sbatch`

## Comments
- **2026-12-09 DSH hand-over:** session `session-a0b0c1d1-5cb6-4833-9fe0-8afce35109c5` (`dsh-opencode-go/subq-savant-1.4-free`, workspace `worktrees`). Worker end state: `ready`.
- **2026-12-09 Codex review (`gpt-6.2-sol`, 473,730 in [411,904 cached] / 3,748 out):** flagged 8 blocking + 2 suggestion items — all resolved before commit: (1) degenerate triangle Voronoi early guard in `_point_triangle`; (2) `BALL_SUBCHUNK = 256` + `vertex_limit = max(t_mm, 5.0)` in `build_contact_graph` to prevent 64 GB OOM on 27k-vertex sherds; (3) subdir ZIP (`Ceramic_objects/class_N.stl`) grouping + non-zero exit if any group unusable or `< --expected-forms`; (4) case-consistent `.STL` member map + required `sherds` field; (5) exact per-band quota check in `freeze_draws`; (6) required `.sha256`/SHA params + `--expected-forms 5` in `barone_s4_prep.sbatch`; (7) `axhline(0.0)` and dynamic `nominal_L` caption in `render_whole_form`.
- verified: `python C:/PR/artifacts/dsh-handover/barone-sfs-01/accept.py -> exit 0, 66/66 cases` (includes Codex regression checks; zero edits under `class/` or sibling worktrees).
- **2026-12-09 Spartan run:** `20261209-1623_48e7c42_barone-s4-prep` (Slurm job `36520579`, `sacct: COMPLETED|0:0`, end `2026-12-09T16:36:31`).
- **Lead visual inspection (`class_1.png`–`class_5.png` via `read_file`) and settled scope classification** (overriding auto `p90` on `class_1/3/4` where handles/tripod feet sit in >10% of bin vertices while vessel bodies are textbook surfaces of revolution with `p50 <= 0.38% L`):
  - `class_1`: `axial+appendage` (two-handled amphora/necked jar; body `p50=0.80 mm [0.32% L]`, `p90=4.58 mm [1.83% L]`, `max=50.62 mm [20.25% L]`, wall `7.09 mm [2.84% L]`).
  - `class_2`: `axial+appendage` (single-handled cup/mug; body `p50=0.15 mm [0.06% L]`, `p90=1.73 mm [0.69% L]`, `max=46.92 mm [18.77% L]`, wall `6.45 mm [2.58% L]`).
  - `class_3`: `axial+appendage` (two-lug ovoid jar; body `p50=0.94 mm [0.38% L]`, `p90=4.30 mm [1.72% L]`, `max=25.50 mm [10.20% L]`, wall `5.06 mm [2.02% L]`).
  - `class_4`: `axial+appendage` (tripod bowl; body `p50=0.47 mm [0.19% L]`, `p90=5.17 mm [2.07% L]`, `max=60.27 mm [24.11% L]`, wall `5.18 mm [2.07% L]`).
  - `class_5`: `non-axial` (asymmetric Nuragic *askos*/pitcher — ovoid XY `154.6x93.3 mm`, canted neck, rear handle; `p50=5.73 mm [2.29% L]`, `p90=21.97 mm [8.79% L]`, axis tilted 19 deg off Z, wall `5.07 mm [2.03% L]` — **out-of-scope negative control**, reported separately from `class_1`–`class_4`).
- **Stage 1 prep verified:** 5 breakages, 71 sherds, 167 contact edges (`class_1/13`: 26, `class_2/01`: 30, `class_3/14`: 46, `class_4/11`: 33, `class_5/12`: 32). 1 grazing pair in `class_3/14` `(2, 7)` inspected in `contact_pairs.tsv`: `gap_min=0.945 mm`, `touch_area=0.000 mm^2` (true corner graze rightly excluded vs `43.8–1002.9 mm^2` for contact edges).
- **Frozen draws & symmetry table committed under `.scratch/barone-uneroded/`:** `stage1_draw.json` (`sha256: 015f1ffc7a43ecc2628ce6d5a74ff51b3ca90c4607d5893658476b35173adf09`), `stage2_draw_25.json` (`sha256: 7a10f4ac843e8931f6fe0aa60a1df0aee0457f67c173cd23f9786b46aa5fdb0b`), `stage2_draw_50.json.sha256` (`92a12e9e...`), `forms_symmetry.tsv`.

## Report

**Worker:** dsh-barone-s4-01 (DSH, subq-savant-1.4-free) · 2026-12-09 · worktree `C:/PR/worktrees/structure-from-sherds-pp/01`

### Built
- `hpc/analysis/barone_s4_prep.py` (new, 1318 lines): `_closest`, `_ray_first_hit`, `audit_whole_form`, `render_whole_form`, `write_gt_t`, `pose_breakage`, `build_contact_graph`, `freeze_draws`, and the `audit-forms` / `freeze-draws` / `prep-breakages` CLI (`main(argv)` returns the exit code). No `trimesh.proximity.closest_point` and no `mesh.ray.*` anywhere; STLs are read from the ZIP in place.
- `hpc/sbatch/barone_s4_prep.sbatch` (new, 63 lines): the requested SBATCH lines, `run_from_commit.sh` sourcing, `$P/TORA/envs/tora/bin/python` without `PYTHONNOUSERSITE`, `param()` from `$RUN_DIR/run.json`, `readlink -f` on `FETCH_RUN`/`DRAW`/`SMOKE`, then `audit-forms`, `freeze-draws` (with the sidecar SHAs) and `prep-breakages` on Stage 1 into `$RUN_DIR/out`.

### Checks run (laptop: Python 3.13.2, numpy 2.3.1, scipy 1.18.0, trimesh 4.6.13, matplotlib 3.11.1)
- `python -m py_compile hpc/analysis/barone_s4_prep.py && bash -n hpc/sbatch/barone_s4_prep.sbatch` -> exit 0 (`CHECKS_OK`).
- Import with `sys.modules["rtree"] = None` set before `import trimesh` -> OK.
- Synthetic suite (written outside the repo at `C:/Users/hermi/AppData/Local/Temp/barone_s4_test.py`, every case run with `rtree` blocked): **75 assertions, 75 pass, 0 fail**. Covers `_closest` against brute force and its `limit`, `_ray_first_hit` hit/miss, `write_gt_t` (4 lines, no trailing blank, exact last line), `audit_whole_form` on a watertight hollow cylinder (radial p90 1.4e-14 mm, wall 12.493 mm against 12.5 nominal, scope `axial`) and on a box (`non-axial`), `render_whole_form`, `pose_breakage` (det +1, round-trip 4.8e-14 mm), `build_contact_graph` (touching boxes contact, a 0.2 mm-gap small sherd grazing with 0.21 mm^2 area, far pair prefiltered), `freeze_draws` (n 5/25/50, 71 sherds Stage 1, 5 per form Stage 2, CRLF input normalised, sidecars, mismatch exits 2 writing nothing), and the `prep-breakages` / `audit-forms` CLIs including the exit-2 no-write validation path.
- Fixture render inspected (`C:/Users/hermi/AppData/Local/Temp/barone_s4_render.png`): 4 panels (XY, XZ, YZ, axial section), a 20 mm bar in every panel, subtitle `Nominal test scale: L = 250 mm (not museum mm)`.
- Draw files: `draw.json` LF SHA-256 `92a12e9e76b9...` and `draw-smoke.json` `335cedb350d6...` match their sidecars and the SHAs in this ticket. `draw.json` is CRLF on disk and `draw-smoke.json` is LF; the frozen outputs are LF.

### Not run here
- The Spartan CPU job was not submitted from this worker, and the real `Ceramic_objects.zip` / `uneroded_dataset.zip` were not touched: they live on Spartan. So there is no `forms_symmetry.tsv` for the 5 real forms, no real Stage 1 prep output, and no `slurm_poll.sh`/`sacct` record yet.
- No `git commit` was run. `git status --porcelain` lists the two new files and this ticket file.

### Notes for the lead
- Axis fit: each height bin is split at its widest radial gap when that gap exceeds the Huber delta, because with one median per bin a hollow cylinder reads half its wall thickness and the optimiser drifts off-axis (the synthetic cylinder drifted to `[0.73, 0.68, 0.02]` before the split).
- Wall thickness is the median of the first hits along `-face_normal` from `1e-6 * nominal_L` inside; on the faceted fixture it reads 12.493 mm for a 12.5 mm wall (chord effect).
- `_closest(limit=...)` keeps a face only when its exact distance is `<= limit` (candidates are gathered with `d0 + max_edge` slack, then capped).

**End state:** ready
