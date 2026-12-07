# 04: Stage 1 pilot (5 breakages, 71 sherds) + Pot A control & conservator gate

**What to build:** Execute the complete hands-off, self-contained 1× SfS++ pipeline (from Ticket 03, including blind axis generation) on the 5 Stage-1 breakages from `draw-smoke.json` (`class_1/13`, `class_2/01`, `class_3/14`, `class_4/11`, `class_5/12` — 71 sherds, 1 per form, `11–20` band), `2` independent repeats per breakage (`k=5, b=3, FLOOR=50`, `SFS_AXIS_SIGN` OFF), with Pot A riding as a positive control in the same batch (`8/8` sherds, `15/15` edges, or the batch is void). Fetch all 5 GT-vs-attempt 3-view renders, inspect every render via `read_file`, compile the per-stage attrition funnel (cloud → starting axis → surfaces → `Bl0` → final two-wall axis → `>=50` post-read admission → GT-pose breakline gate → candidate generation/pruning → seated), record wall-clock runtime and memory, and **stop for the conservator's Stage 2 go/no-go decision** (25 vs 50 breakages).

**Answers:** S4

**Blocked by:** 01, 02, 03

**Status:** ready-for-agent

**Worker:** unassigned

**Budget:** medium 5

**Hand-over:** lead — experimental execution, render eye-check, attrition diagnosis, and Stage-2 gate presentation stay with the lead (zero new code).

**Acceptance criteria:**
- [ ] Every Spartan job (preprocessing, assembly, scoring, Pot A control) reaches terminal `sacct COMPLETED 0:0` and is recorded in `SfSpp/runs/index.tsv` (blank `verdict`/`human_note` until lead records them).
- [ ] Pot A control in the same batch scores **`8/8` sherds, `15/15` edges** (otherwise batch is void).
- [ ] Full per-stage attrition table (`stage1_funnel.tsv`) and dual-metric scores (`stage1_scores.tsv`: `own_place` + `right_way_round` 90°/30° at `7.07%` of `L`, paper-style `20° / 50 nominal mm`, strict `5° / 10 mm`, best-of-2 with repeat count) written and verified.
- [ ] All 5 3-view renders (`20 mm` scale bars, nominal `L = 250 mm` noted, scrambled / truth / best attempt) fetched into gitignored `artifacts/barone-sfs-stage1/` and inspected via `read_file`, linked as clickable workspace-relative Markdown links in the report.
- [ ] Conservator reviews Stage 1 findings, runtime/cost, and authorizes Stage 2 size (25 breakages, 50 breakages, or stop) — decision recorded in `## Comments`.

## Comments
