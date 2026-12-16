# What we are trying to establish with Structure-from-Sherds++

**SfS++ is the classical, non-learned comparison partner** — it reassembles axially
symmetric pots by matching fracture surfaces and profiles, with no trained prior. That
makes it the most interesting baseline here and also the one most likely to be ruled out
on scope grounds.

S1–S4 cover the comparison and its original experiments. S5 takes up the
conservator's request for a practical tool for mixed trays.

This folder is **state, not a log**. The research-phase writeups at the repo root
(`docs/notes/ROOT_CAUSE_DIAGNOSIS.md`, `docs/notes/NURBS_FIX_RESULTS.md`, and the rest) are the log.

Prefix **`S`**, permanent. Numbers are never reused. **S6 is next.**

| # | Question | Status | Blocked by |
|---|---|---|---|
| [S5](S5-mixed-tray.md) | Can we make separate, reviewable pots from an unsorted tray of 40–100 sherds? | resolved · proposed fits | none |
| [S1](S1-does-it-connect-anything-real.md) | After the unit-conversion fixes, does it find any real joins? | open — the zero result predates the fixes | none |
| [S2](S2-axial-symmetry-and-our-material.md) | Is the axial-symmetry assumption compatible with Rabati material? | open | none |
| [S3](S3-does-the-untouched-program-connect-the-juglet.md) | Does the authors' untouched program find any joins on the Juglet? | resolved 2026-10-15 (0/10 honest; render witness pending) | none |
| [S4](S4-barone-uneroded-reassembly.md) | Does our current SfS++ pipeline reassemble Barone et al.'s uneroded archive? | resolved 2026-12-11 (`axial+appendage` `372/445` = `83.6%` within `30°`, `771/988` = `78.0%` paper edges across `40` breakages; `non-axial` `class_5` `18/107` = `16.8%` scope) | none |

## What is established

| Claim | Weight | Source |
|---|---|---|
| The legacy SfS++ system found **zero pairwise connections** between any Tray-000 pieces. | 1 tray | `docs/notes/ASSEMBLY_FAILURE_ROOT_CAUSE.md` |
| The raw GitHub PCD files are in **micrometres** while the system expects millimetres — a **1,000,000×** coordinate mismatch. | reproduced | `docs/notes/ROOT_CAUSE_DIAGNOSIS.md` (2025-11-04) |
| A second, independent unit bug: the **boundary-detection radius** was in the wrong unit. | reproduced | `docs/notes/BOUNDARY_RADIUS_FIX.md` (2025-11-05) |
| Preprocessing succeeded on all 8 pieces once both bugs were fixed. | 8 pieces | `docs/notes/PREPROCESSING_SUCCESS_SUMMARY.md` (2025-11-05) |
| The author's own sample dataset assembles at 100%; the "fixed" NURBS dataset gave 0%, with **missing `Surface_F.pcd` files** and surfaces 2–6× sparser. | 2 datasets | `docs/notes/NURBS_FIX_RESULTS.md`, `docs/notes/STEP_BY_STEP_COMPARISON.md` |
| Blind SfS++ (including blind axis generation, zero tuning) reassembles Barone et al. rotational forms (`class_1`–`class_4`) at **`372/445` (`83.6%`)** right-way-round (`30°`, `7.07% L`), **`771/988` (`78.0%`)** paper edges, holding across `6–10` (`84.0%`) and `11–20` (`83.4%`) sherds; asymmetric `class_5` *askos* (`non-axial` scope control) drops to **`18/107` (`16.8%`)**. | 5 forms, 50 breakages / 552 sherds × 2 repeats + 10/10 Pot A controls | [`S4`](S4-barone-uneroded-reassembly.md), [`.scratch/barone-uneroded/readout.md`](../.scratch/barone-uneroded/readout.md) |

## The pattern worth noticing

**Every failure recorded here so far turned out to be a broken measurement, not a broken
method** — two unit conversions and a missing input file. That is failure mode 2 three
times running. Before concluding anything about SfS++'s capability on our material, assume
the ruler is wrong until it has been shown right.

## Naming warning

Despite the folder name, `sfspreproc-docker` on Spartan is the **assembly** code, not
preprocessing. See [`../AGENTS.md`](../AGENTS.md).

## Related

`U7` (what is actually being compared) in [`../../intent/`](../../intent/).
