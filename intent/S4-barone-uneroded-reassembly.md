# S4 — Does our current SfS++ pipeline reassemble Barone et al.'s uneroded archive?

**Status:** open · **Blocked by:** none · **Effort:** staged outside-corpus evaluation (5-breakage Stage 1 gate, then 25-breakage Stage 2 evaluation inside `barone-wear/draw.json`)

## Where it stands

Opened 2026-12-07 after `SfSpp_preprocessing` closed [E3](../../SfSpp_preprocessing/intent/E3-how-do-handles-and-appendages-affect-surface-and-axis-extraction.md) (`e43c1459`: all 10 paper pots `Pot A..J` and `def_3x` Juglet pass end-to-end). Grill Rounds 1–2 settled with the conservator (2026-12-07); merged spec (with independent Codex second plan) and Tickets 01–06 written at [spec.md](../.scratch/barone-uneroded/spec.md).

- **Whole-form symmetry pre-gate (Ticket 01, `20261209-1623_48e7c42_barone-s4-prep`, job `36520579`):** All 5 intact forms (`Ceramic_objects.zip`, scaled to nominal `L = 250 mm`) audited cleanly (`100%` wall ray-hit rate, `0` open / `0` non-manifold edges, walls `5.06–7.09 mm` = `2.02–2.84%` of `L`). Visual inspection of all 5 3-view + axial-section plates classifies **`class_1`–`class_4` as `axial+appendage`** (smooth surfaces of revolution on the vessel body, `p50` `0.06–0.38%` of `L` = `0.15–0.94 nominal mm`, with two vertical/lug handles on `class_1`/`class_3`, one handle on `class_2`, and three tripod feet on `class_4`) and **`class_5` as `non-axial`** (asymmetric *askos*/pitcher, `p50` `2.29%` / `p90` `8.79%` of `L`, kept as the out-of-scope negative control). Stage 1 truth (`5` breakages, `71` sherds, `167` contact edges) and LF-normalised draws (`stage1_draw.json`, `stage2_draw_25.json`) are frozen.
- **Runtime manifest loader + Pot A parity (Ticket 02, `20261209-1648_8bb7035_barone-s4-pota-parity`, job `36522321`):** `SFS_MANIFEST` mode in `hpc/tools/main_pristine_batch.cpp` (zero edits under `class/`) matches compiled `POT_A` on the same compute node: both score **`8/8` sherds, `15/15` edges**, identical axes (`8/8`), candidate counts (`124/70`), winning state score (`794`), cluster partition, and relative poses (`max_rot = 7.27e-5 deg`, `max_trans = 1.48e-3 mm` across 28 pairs); all 6 exit-2 negative tests, `<50`-point drop logging, and `no_state` exit passed.
- **Blind Pot A gate, preprocessing & dual scorer (Ticket 03, `20261210-0137_7039136_barone-s4-blind-pota`, job `36572624`):** With zero authors' or ground-truth axes anywhere (`cc_mesh_to_pcd.sh` 1M PCD -> single-cloud `sfs_axes` starting axis -> `MeshPreprocessingHeadless` -> `EdgeLineExtractionHeadless` -> two-wall `sfs_axes` `e43c1459` -> `SFS_MANIFEST` assembler), Pot A reassembles **`8/8` sherds (`8/8` within `30°`, max turn `2.29°`, max `home_pct = 0.83%` of `194.13 mm`), `15/15` edges** in a single piece. Diagnostic GT-pose probe reports `8/8` admitted, `15/15` seams `1.0` (`2 mm`, normal & same-face agreement). Dual scorer and 3-view renderer verified visually (`artifacts/barone-sfs-03/spartan_out/pota_blind_assembly.png`). Zero edits to `class/*.cpp` or `SfSpp_preprocessing/`.

Weight: 5 intact forms audited; blind Pot A control passes `8/8` sherds, `15/15` edges; 0 of 5 Stage 1 breakages assembled yet.
Next: Ticket 04 (Stage 1 pilot: 5 Barone breakages / 71 sherds × 2 repeats + Pot A control, then mandatory conservator review before Stage 2).

## Why it matters

Every SfS++ success so far sits on either the authors' own ten benchmark pots (`Pot A..J`) or the single 9-sherd Juglet that we tuned preprocessing against. Testing our current, hands-off SfS++ chain on **Barone et al.'s uneroded Nuragic archive** (record `10.15161/oar.it/396dr-9yj86`, 5 synthetic hollow vessel forms, 300 breakages built by another lab for deep-learning pair matching) tests whether the pipeline generalises to unseen hollow vessels it was never tuned on — and, by drawing from `.scratch/barone-wear/draw.json`, puts classical geometric SfS++ beside GARF and TORA on the same clean breakages.

Barone meshes carry no millimetres (normalized to longest side `L = 1.0`, walls `2.0–2.8%` of `L`), sit in their assembled pose (`T = I`) with no contact list, and have clean-mesh quirks (`0/552` watertight due to non-manifold edges, up to `15%` flipped normals on `class_5`). Before scoring assembly, we inspect all 5 intact forms (`Ceramic_objects.zip`) for axial symmetry and appendages so any failure on a non-axial form is recorded as **scope**, not a method failure (same rule as [S2](S2-axial-symmetry-and-our-material.md)). Uneroded breakages only; eroded pairs are out of scope here.

## Done when

- [x] **Whole-form symmetry & appendage pre-gate:** all 5 intact forms (`class_1`–`class_5` in `Ceramic_objects.zip`) scaled to nominal `L = 250 mm`, measured for radial deviation from a surface of revolution and appendages, rendered (3 views + section, 20 mm bars), and classified (`axial`, `axial+appendage`, or `non-axial`) before any assembly run.
- [x] **Runtime manifest loader verified on Pot A:** minimal dynamic manifest loader in `structure-from-sherds-pp` (matching/registration/ranking library untouched) passes Pot A positive control (`8/8` sherds, `15/15` edges) matching the compiled binary.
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
