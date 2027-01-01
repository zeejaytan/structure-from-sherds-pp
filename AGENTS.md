# AGENTS.md — structure-from-sherds-pp (project)

Follow the workspace root **`../AGENTS.md`** (laptop ↔ GitHub ↔ Spartan) for all shared rules. This file only adds project-specific paths and domain notes.

## How work is done (any agent)

Same for Claude Code, Codex, Antigravity, Cursor or any other agent (user, 2027-01-01). **Open
`C:\PR\AGENTS.md` first** (repo `zeejaytan/pr-workspace`): it holds the twelve hard rules and the
roles, and a tool that reads only from this repository's root down will not load it by itself.

- The agent the user opened is the **lead** and does the whole ticket: acceptance check first, then
  code, check, renders, write-up, commit. It hands no code to another model.
- A **different agent** gives a second opinion on a big spec before building, and reviews finished
  code once before the merge (not for small changes). Who: `C:\PR\docs\agents\workflow.md`.
- A new question goes `to-intent`, `grill-with-docs`, `to-spec`, `to-tickets`, `implement`,
  `code-review`, `to-intent`. Without Claude skills, read `C:\PR\.claude\skills\<name>\SKILL.md` and
  follow it. Steps in detail: the same `workflow.md`.

## Paths

| Role | Value |
|------|--------|
| GitHub fork (`origin`) | `zeejaytan/structure-from-sherds-pp` |
| Upstream | `SeongJong-Yoo/structure-from-sherds-pp` |
| Spartan checkout (`REMOTE_ROOT`) | `/data/gpfs/projects/punim2657/sfs_main/sfspreproc-docker` |
| SSH | `Host spartan`, user `zhuojiat` |
| Remote helpers | `scripts/remote/pull_and_sbatch.sh`, `job_status.sh`, `fetch_artifacts.sh` |

**Naming warning:** despite the folder name, `sfspreproc-docker` is the **assembly** code (SFS++ / `Hierarchy-Clear`), *not* preprocessing. Actual preprocessing lives in the separate `sfs_preprocessing` repo (`zeejaytan/SfSpp_preprocessing`).

## The chain, end to end

Every step from a scanned OBJ to a seated pot — which tool performs it, where its inputs and outputs
live, and the gate that says the step worked — is written up once in `docs/e2e-obj-to-reassembly.md`.
It spans both repos (preprocessing builds the inputs this repo assembles). Change that page in the
same commit that changes a step.

## Surrounding Spartan layout

- `sfs_main/` (parent dir) — the working area: results, logs, datasets and containers, all HPC-only. Its scripts, docs, tools and patches are **versioned in this repo under `hpc/`** (see `hpc/README.md`). **Jobs are submitted from `hpc/` in the canonical checkout** (`sbatch hpc/sbatch/<job>.sbatch` from `sfspreproc-docker/`, or through `../scripts/new_run.sh`), never from a copy: every script `cd`s to `sfs_main/` itself and writes its Slurm log to an absolute path, so where it is submitted from does not matter. The hand-synced live copies that used to sit at the top of `sfs_main/` were retired on 2026-10-24 (workbench-hygiene 02).
- `sfs_main/sfs_legacy_temp/` — second clone of this fork used for tray-000 threshold debugging. Leave alone.
- `sfs_main/sfs_modified_src/` — pristine clone of upstream. Reference only.

Workbench layout, and the harvest-then-delete procedure that goes with it: `../docs/agents/workspace-hygiene.md`. Deletion follows `../AGENTS.md` rule 13. Canonical checkout `/data/gpfs/projects/punim2657/sfs_main/sfspreproc-docker`, working area `/data/gpfs/projects/punim2657/sfs_main/`; its run index and attic are the shared SfS++ ones, `/data/gpfs/projects/punim2657/SfSpp/runs/` and `SfSpp/attic/`.

## Repo conventions / gotchas

- **No job copies or edits source.** A run varies a parameter through its arguments or
  environment. The current build is the pristine scorer plus the batch shim,
  `hpc/sbatch/run_pristine_pota.sbatch`.
- The root holds only what builds and describes the repo: notes in `docs/notes/`, jobs in
  `hpc/sbatch/`, helpers in `hpc/scripts/`, analysis in `hpc/analysis/`. GGCE:
  `docs/notes/GGCE_README.md`, tests build as `ggce_tests`.
- Removed files and why (2026-07 to 2026-10): [docs/notes/agents-detail.md](docs/notes/agents-detail.md).

Typical loop:

```bash
git push origin HEAD
./scripts/remote/pull_and_sbatch.sh hpc/sbatch/run_pristine_pota.sbatch
./scripts/remote/job_status.sh
./scripts/remote/fetch_artifacts.sh logs ./artifacts/
```

## Agent skills

Configured here so this repo works when opened on its own, not only from the `C:\PR`
umbrella. The full text of each convention lives at the workspace root; these are the
parts an agent needs before it can act.

- **Issue tracker — local markdown.** One feature per directory: the spec at
  `.scratch/<feature>/spec.md`, tickets one per file at
  `.scratch/<feature>/issues/<NN>-<slug>.md`, numbered from `01` in dependency order.
  Every ticket carries an **`Answers:`** line naming the question in `intent/` it exists
  to settle -- `S1` for this project, `U6` for the workspace, or `none` for routine
  work. Conventions and the ticket template: `../docs/agents/issue-tracker.md`.
- **Triage labels.** `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`,
  `wontfix`, recorded as a `Status:` line near the top of the ticket. Details:
  `../docs/agents/triage-labels.md`.
- **Domain docs — single-context.** Three different things, kept apart: **this file** is
  how to work here and the traps; **`CONTEXT.md`** at the repo root is the glossary, and
  `/domain-modeling` creates it lazily when the first term is actually resolved — do not
  create it empty; **`../docs/glossary.md`** is the cross-project measurement vocabulary
  (`part_acc`, chamfer distance, best-of-N) and outranks any local redefinition. ADRs go
  under `docs/adr/`. Details: `../docs/agents/domain.md`.
- **Intent.** [`intent/`](intent/) holds what we are trying to establish and what would
  settle it -- prefix **`S`**, permanent, numbers never reused. `/to-intent` opens a
  question or writes a finished ticket's result back into one. Check the loop is wired
  with `python ../scripts/check_intent_links.py`.

**Do not run `/setup-matt-pocock-skills` in this repo.** It would replace the above with
its own defaults, and its ticket template has no `Answers:` line -- tickets would stop
being connected to the question they exist to answer, silently.
