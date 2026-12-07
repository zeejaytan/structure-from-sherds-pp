# 05: Stage 2 evaluation run (approved 25 or 50 breakages) + Pot A control

**What to build:** Execute the frozen Stage 2 draw approved at Ticket 04's gate (default 25 breakages = Stage 1's 5 breakages plus the first 2 low-band `6–10` and first 2 remaining high-band `11–20` breakages per form in frozen `draw.json` order; or all 50 breakages if approved) through the exact same hands-off, self-contained 1× SfS++ chain (zero parameter changes from Stage 1), `2` independent repeats per breakage, with Pot A riding as positive control in every batch (`8/8` sherds, `15/15` edges, or that batch is void). Poll every Slurm job to terminal `sacct COMPLETED 0:0`, verify zero corpus/archive mutations, and archive all structured logs, funnel tables, scores, and representative renders.

**Answers:** S4

**Blocked by:** 04 (conservator Stage-2 approval recorded in Ticket 04)

**Status:** ready-for-agent

**Worker:** unassigned

**Budget:** medium 5

**Hand-over:** lead — batch execution, Slurm polling, and integrity verification (zero code changes).

**Acceptance criteria:**
- [ ] Exact approved Stage-2 draw SHA-256 and commit SHA pinned in `run.json` before launch; zero parameter drift from Ticket 04.
- [ ] Every Slurm job reaches terminal `sacct COMPLETED 0:0` with rows appended to `SfSpp/runs/index.tsv`.
- [ ] Pot A positive control passes **`8/8` sherds, `15/15` edges** in every assembly batch.
- [ ] Complete `stage2_scores.tsv` and `stage2_funnel.tsv` cover 100% of drawn breakages × 2 repeats (explicitly distinguishing valid `no_state` = 0 seated from infra errors, with `0` unresolved infra failures).
- [ ] Representative best and worst 3-view renders per form fetched to gitignored `artifacts/barone-sfs-stage2/` and inspected via `read_file`.

## Comments
