# S4 — Does our current SfS++ pipeline reassemble Barone et al.'s uneroded archive?

**Status:** open · **Blocked by:** none · **Effort:** staged outside-corpus evaluation (5-breakage Stage 1 gate, then 25-breakage Stage 2 evaluation inside `barone-wear/draw.json`)

## Where it stands

Opened 2026-12-07 after `SfSpp_preprocessing` closed [E3](../../SfSpp_preprocessing/intent/E3-how-do-handles-and-appendages-affect-surface-and-axis-extraction.md) (`e43c1459`: all 10 paper pots `Pot A..J` and `def_3x` Juglet pass end-to-end). Grill Rounds 1–2 settled with the conservator (2026-12-07); merged spec (with independent Codex second plan) and Tickets 01–06 written at [spec.md](../.scratch/barone-uneroded/spec.md).

Weight: not yet run (0 of 5 forms tested).
Next: Ticket 01 (whole-form axial-symmetry/appendage pre-gate on `Ceramic_objects.zip` and frozen truth/contact builder).

## Why it matters

Every SfS++ success so far sits on either the authors' own ten benchmark pots (`Pot A..J`) or the single 9-sherd Juglet that we tuned preprocessing against. Testing our current, hands-off SfS++ chain on **Barone et al.'s uneroded Nuragic archive** (record `10.15161/oar.it/396dr-9yj86`, 5 synthetic hollow vessel forms, 300 breakages built by another lab for deep-learning pair matching) tests whether the pipeline generalises to unseen hollow vessels it was never tuned on — and, by drawing from `.scratch/barone-wear/draw.json`, puts classical geometric SfS++ beside GARF and TORA on the same clean breakages.

Barone meshes carry no millimetres (normalized to longest side `L = 1.0`, walls `2.0–2.8%` of `L`), sit in their assembled pose (`T = I`) with no contact list, and have clean-mesh quirks (`0/552` watertight due to non-manifold edges, up to `15%` flipped normals on `class_5`). Before scoring assembly, we inspect all 5 intact forms (`Ceramic_objects.zip`) for axial symmetry and appendages so any failure on a non-axial form is recorded as **scope**, not a method failure (same rule as [S2](S2-axial-symmetry-and-our-material.md)). Uneroded breakages only; eroded pairs are out of scope here.

## Done when

- [ ] **Whole-form symmetry & appendage pre-gate:** all 5 intact forms (`class_1`–`class_5` in `Ceramic_objects.zip`) scaled to nominal `L = 250 mm`, measured for radial deviation from a surface of revolution and appendages, rendered (3 views + section, 20 mm bars), and classified (`axial`, `axial+appendage`, or `non-axial`) before any assembly run.
- [ ] **Runtime manifest loader verified on Pot A:** minimal dynamic manifest loader in `structure-from-sherds-pp` (matching/registration/ranking library untouched) passes Pot A positive control (`8/8` sherds, `15/15` edges) matching the compiled binary.
- [ ] **Stage 1 smoke gate (5 breakages, 71 sherds, 1 per form from `draw-smoke.json`):** full hands-off, self-contained 1× pot chain including blind axis generation (`L = 250 mm`, seeded random initial poses, geometric contact graph, `cc_mesh_to_pcd.sh` → blind single-cloud starting axis via `sfs_axes` → `MeshPreprocessingHeadless` → `EdgeLineExtractionHeadless` → two-wall final axis via `sfs_axes` `e43c1459` → assembler `k=5, b=3, FLOOR=50`, 2 repeats + Pot A control, with the blind axis-generation chain proved on Pot A `8/8`, `15/15` first), per-stage attrition logged (including post-read GT-pose breakline gate probe), before/after renders inspected, and conservator approves Stage 2 scale-up.
- [ ] **Stage 2 evaluation (25 breakages inside `barone-wear/draw.json`, 5 per form across `6–10` and `11–20` sherd bands — or all 50 if approved at Stage 1):** reported separately per form and per sherd band on **both** the workspace scale-free seating bar (`own_place` + `right_way_round` at `7.07%` of `L`, `90°` and strict `30°` turn) and SfS++'s paper bar (`20° / 50 mm` at `L = 250 mm`), best-of-2 with how many repeats reached it, plus representative renders witnessed.
- [ ] **Verdict recorded here** separating (1) method capability, (2) measurement/preprocessing failure (naming the exact stage), and (3) scope (non-axial forms).

## Gate

- **No per-form parameter tuning** inside `S4`. The shipped 1× pot pipeline runs hands-off; if a stage drops a form, diagnose which stage dropped it and report it honestly.
- **Pot A control** must ride in every assembly batch and score `8/8` sherds, `15/15` edges, or that batch is void.
- Every distance is reported as **% of vessel size `L`** beside nominal mm (`L = 250 mm`), explicitly stating that mm is a chosen test scale, not a museum measurement.
- **Stop after Stage 1** for conservator review of renders, per-stage attrition, and runtime before spending Stage 2 compute.

## Source

- Barone et al. (2026) archive on Spartan: `/data/gpfs/projects/punim2657/CSC/runs/20261204-1419_a68e5e7_barone-fetch/out/` (DOI `10.15161/oar.it/396dr-9yj86`, CC BY 4.0) and geometry audit `CSC/runs/20261204-2231_476a5bf_barone-audit/out/breakages.csv`.
- Frozen stratified draw: [draw.json](../../.scratch/barone-wear/draw.json) and [barone-wear spec](../../.scratch/barone-wear/spec.md).
- Current SfS++ chain: [e2e-obj-to-reassembly.md](../docs/e2e-obj-to-reassembly.md) and [E3](../../SfSpp_preprocessing/intent/E3-how-do-handles-and-appendages-affect-surface-and-axis-extraction.md).
