# 01: Whole-form axial-symmetry pre-gate and frozen Barone truth/contact builder

**What to build:** A Spartan compute-node audit script and data-prep tool that (a) inspects all 5 intact Barone forms in `Ceramic_objects.zip` scaled to nominal `L = 250.0 mm` — measuring radial deviation from a fitted surface of revolution by height, wall thickness, non-manifold/open edges, and appendages, and rendering 3-view + cross-section plates (`20 mm` bars, noting nominal scale) so each form is classified as `axial`, `axial+appendage`, or `non-axial` before any assembly run — and (b) freezes LF-normalized Stage 1 (`draw-smoke.json`, 5 breakages / 71 sherds) and Stage 2 (`25` breakages = Stage 1 + first 2 `6–10` and first 2 remaining `11–20` per form from `draw.json`, plus full `50` option) manifests, extracts clean STLs in `$TMPDIR` (verifying exact ZIP member sets and frozen UUID order), scales each breakage uniformly to `L = 250.0 mm`, applies seeded proper 3D rigid poses `P_i = (R_i, t_i)` (bounded translations `[-50, +50] mm`) writing `*_Mesh.obj` and `GT_T_i = P_i⁻¹`, and derives the symmetric zero-diagonal physical contact graph at `0.454%` of `L` (`1.135 nominal mm`) with support area and gap per pair (flagging grazing / point-only contacts).

**Answers:** S4

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

**Worker:** unassigned

**Budget:** medium 5

**Hand-over:** DeepSeek: C:/PR/artifacts/dsh-handover/barone-sfs-01/ (hidden check written first: synthetic cylinder + cylinder-with-handle symmetry fixture, exact pose round-trip `< 1e-6 mm`, contact fixture with a face-interior seam and a near-miss just above `0.454%` of `L`, ZIP-mismatch exit 2) + Codex review before lead's. Lead runs the Spartan job, inspects all 5 form renders via `read_file`, reviews any flagged grazing contacts, and records the per-form scope classification.

**Repo:** `structure-from-sherds-pp` (`.scratch/barone-uneroded/scripts/` or `hpc/analysis/` + `hpc/sbatch/`, zero edits to `class/*.cpp`)

**Inputs (read-only on Spartan):**
- `/data/gpfs/projects/punim2657/CSC/runs/20261204-1419_a68e5e7_barone-fetch/out/{Ceramic_objects.zip,uneroded_dataset.zip,md5.txt}`
- `C:/PR/.scratch/barone-wear/{draw.json,draw.json.sha256,draw-smoke.json,draw-smoke.json.sha256}` (verify LF SHA-256 `92a12e9e76b9...` and `335cedb350d6...`; never trust `draw-smoke.json`'s inherited `n: 50` field)

**Acceptance criteria:**
- [ ] Hidden acceptance check passes `100%` (`0` failures) on the worker's scripts; Codex review blocking findings resolved.
- [ ] Spartan CPU job (`COMPLETED 0:0`, polled via `slurm_poll.sh`, run recorded in `SfSpp/runs/index.tsv`) audits all 5 intact forms in `Ceramic_objects.zip` at `L = 250 mm` and writes `forms_symmetry.tsv` + 5 3-view/section PNGs (`>= 180 DPI`, `20 mm` scale bars, nominal scale noted).
- [ ] Lead inspects all 5 intact-form renders via `read_file` and records each form's scope classification (`axial`, `axial+appendage`, or `non-axial`) in `## Comments` before any assembly run.
- [ ] Frozen LF draw files + SHA-256s for Stage 1 (5 breakages, 71 sherds) and Stage 2 (25 breakages, 5 per form across bands) committed under `.scratch/barone-uneroded/`.
- [ ] Posed OBJ + `GT_T` + geometric contact-graph builder verified on Stage 1: exact round-trip `GT_T_i * p_rand == p_assembled` `< 1e-6 mm`, zero ZIP-membership discrepancies, grazing/point-only contacts listed for review.
- [ ] Code branch merged into `main` and pushed, no job still running from it, worktree removed, branch deleted locally and on GitHub.

## Comments
