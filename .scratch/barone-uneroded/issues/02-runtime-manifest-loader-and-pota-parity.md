# 02: Minimal runtime manifest loader (`SFS_MANIFEST`) and Pot A parity gate

**What to build:** Add an optional runtime manifest loader (`SFS_MANIFEST=<path>`) to `structure-from-sherds-pp/hpc/tools/main_pristine_batch.cpp` so any breakage (arbitrary `N` sherds, per-sherd UUID/slot, `Breakline_0.pcd`, `Mesh.obj`, `Axis.xyz`, `Surface_0.xyz`, `Surface_1.xyz`, optional `GT_T.txt`, `GT_graph.txt`, output dir, and eligibility/reason) can run without recompiling `class/data_path.h` per breakage, while keeping all matching, pruning, registration, and ranking library code (`class/*.cpp` inside `/opt/sfs-pristine`) **100% untouched**. Remove the dead uninitialized `graph_dummy` read (`main_pristine_batch.cpp:426-443`), export per-cluster membership alongside saved `*_T.txt` transforms (`clusters.tsv`), keep `SFS_AXIS_SIGN` OFF unless explicitly requested (never reading GT for blind matching), and ensure empty `out_state_` writes an explicit `no_state` marker (`clusters.tsv` empty, exit 0) clearly distinct from malformed-input failures (non-zero exit).

**Answers:** S4

**Blocked by:** None (can start in parallel with Ticket 01)

**Status:** done
**Working in:** chat on Thinkbook16 (2026-12-09)
**Branch:** 02-runtime-manifest-loader-and-pota-parity, in /c/PR/worktrees/structure-from-sherds-pp/02
**Worker:** dsh-barone-s4-02


**Budget:** medium 5

**Hand-over:** dsh-opencode-go/subq-savant-1.4-free (user requested 2026-12-09): C:/PR/artifacts/dsh-handover/barone-sfs-02/ (hidden check written first) + Codex review before lead's.

**Repo:** `structure-from-sherds-pp` (`hpc/tools/main_pristine_batch.cpp`, manifest schema doc/helper, node-local build sbatch; **zero edits** to `class/*.cpp` or `/opt/sfs-pristine`)

**Acceptance criteria:**
- [x] `git diff` confirms zero modifications to `class/*.cpp` or `class/*.h` algorithmic code; unset `SFS_MANIFEST` path remains backwards-compatible.
- [x] Same-node Spartan parity test (`sfs_pristine_assembly.sif`, node-local build via `run_from_commit.sh`, polled to `COMPLETED 0:0`) on pinned Pot A inputs: both compiled `POT_A` and `SFS_MANIFEST` Pot A achieve **`8/8` sherds, `15/15` edges**, identical cluster membership, and matching relative poses.
- [x] `clusters.tsv` and per-sherd `*_T.txt` transforms are written under the manifest's isolated output directory per repeat; dead uninitialized `graph_dummy` read removed.
- [x] Negative tests pass: malformed `GT_T` / missing file / duplicate ID exits non-zero; `<50`-point post-read `Bl0` sherd logs `[DROPPED]` and stays in the slot map; empty `out_state_` emits explicit no-state record cleanly.
- [x] Hidden acceptance check and Codex review pass; branch merged into `main` and pushed, worktree removed, branch deleted locally and on GitHub.

## Hand-over brief (for the DSH worker)

**Boundary:** Edit ONLY inside worktree `C:/PR/worktrees/structure-from-sherds-pp/02`. Create/edit ONLY:
- `hpc/tools/main_pristine_batch.cpp` (modified)
- `hpc/tools/barone_manifest_helper.py` (new)
- `hpc/sbatch/barone_s4_pota_parity.sbatch` (new)
- `.scratch/barone-uneroded/issues/02-runtime-manifest-loader-and-pota-parity.md` (append a `## Report` section at the bottom only)
**What MUST NOT change:** ZERO edits to `class/*.cpp`, `class/*.h`, `CMakeLists.txt`, or `/opt/sfs-pristine`. Do NOT commit (`git commit` is the lead's). Report, do not conclude; end with one end state from `docs/agents/delegation.md`. Budget: medium 5.

**1. Runtime manifest mode in `hpc/tools/main_pristine_batch.cpp`:**
- Triggered when environment variable `SFS_MANIFEST` is set and non-empty. When unset/empty, keep the existing compiled `class/data_path.h` (`SHARD_NUMBER`) path working identically.
- **Remove the dead uninitialized `graph_dummy` read** (`main_pristine_batch.cpp:426-443`) in BOTH paths (`CountResult` in `class/data_structure.cpp:999` never reads `graph`, so removing `graph_dummy` fixes UB with zero algorithm change).
- **Compatibility with `/opt/sfs-pristine`:** Note that `/opt/sfs-pristine` (upstream `9195c01`) only has the **3-argument** `Geom::LoadSurface(sur_in, sur_out, sur_fr)` overload (`class/data_structure.h`). When `surface_fr` in the manifest is `NONE`, pass `""` as the 3rd argument to `LoadSurface` (matching Pot A's empty `Surface_F` behaviour).
- **Manifest text format (`SFS_MANIFEST`, tab-separated, `#` comments and blank lines ignored):**
  - Header lines:
    - `VERSION\t1` (required; any other version -> print error to stderr and exit 2)
    - `OUTPUT_DIR\t<dir>` (required; create directory if missing; ensure trailing `/` when calling `Trans::Save`, `SaveAcc`, `SaveResult`)
    - `GT_GRAPH\t<path_or_NONE>` (optional, default `NONE`)
    - `FLOOR\t<int>` (optional, default `50`; must be integer in `[1, 10000]`)
  - Shard lines (12 tab-separated fields):
    `SHARD\t<slot_0based>\t<uuid>\t<eligible_0_or_1>\t<reason>\t<breakline_pcd>\t<mesh_obj>\t<axis_xyz>\t<surface_in>\t<surface_out>\t<surface_fr_or_NONE>\t<gt_t_or_NONE>`
- **Strict upfront validation (exit 2, writing nothing on any failure):**
  - At least 2 `SHARD` rows; slots contiguous `0..N-1`; zero duplicate slots; zero duplicate UUIDs.
  - Every `eligible=1` row: `breakline_pcd`, `mesh_obj`, `axis_xyz`, `surface_in`, `surface_out` must exist and open cleanly; `axis_xyz` must have >= 1 valid 6-double row; `surface_fr` if not `NONE` must exist.
  - If `GT_GRAPH` is not `NONE`: file must exist and parse as an `N x N` matrix of finite numbers; every `eligible=1` row must have a `gt_t` file (not `NONE`) that exists and contains **exact 4 non-empty lines** of 4 finite doubles each (no NaN/Inf, no trailing blank lines, row 3 within `1e-6` of `[0,0,0,1]`, `det(R)` within `1e-2` of `+1`).
  - If `g_sfs_axis_sign_requested` (`SFS_AXIS_SIGN=1`) and `GT_GRAPH` is `NONE`: print error to stderr and exit 2 (never run GT sign guard without GT!).
- **Dynamic sizing & execution:**
  - Size `shard`, `GT_trans`, `GT_graph`, `shard_on_off`, `pc_origin`, `T_axis`, `T_fine`, `right_sherd`, `axis_orig` to `N` (instead of global compile-time `SHARD_NUMBER` — move those vectors inside `main()`!).
  - Track per-shard `admitted` (bool) and `drop_reason` (`"ineligible:" + reason`, `"empty_axis"`, `"below_floor"` when `edge_line_.point_.cols() < floor_pts`, or `"ok"`). Print `[DROPPED] shard <slot> uuid=<uuid> reason=<drop_reason> points=<pts>` whenever a shard is excluded.
  - Run the EXACT untouched pipeline: `AxisAlignment`, `SurMove`, `CalculateFeatureAxisless`, `FeatureComp(shard, LCS_out, 25, lcs_window, 0)`, `PairwisePruning(shard, LCS_out)`, `StateManager manager(state_topk, state_branch, shard, LCS_out, step_size, out_dir)` -> `manager.BuildStep()`.
- **Explicit outputs written to `OUTPUT_DIR`:**
  - `status.txt`: `state=ok|no_state`, `n_shards=<N>`, `n_admitted=<M>`, `n_clusters=<C>`, `state_score=<score_or_0>`, `elapsed_s=<sec>`.
  - `clusters.tsv`: tab-separated header `cluster_id\troot_slot\tgraph_score\tslot\tuuid\tadmitted\tdrop_reason\ttransform_file` with **exact `N` data rows** (slots `0..N-1`). When `manager.out_state_.empty()`, write `status.txt` (`state=no_state`, `n_clusters=0`), write all `N` rows in `clusters.tsv` with `cluster_id=-1`, `root_slot=-1`, `graph_score=0`, `transform_file=NONE`, print `SFS-NO-CANDIDATES`, and `return 0`.
  - When `out_state_` is non-empty: save `T_<slot>to_<slot>.txt` in `OUTPUT_DIR` for every clustered shard (`T_out.Set(T_a, i, i); T_out.Input(T_obj); T_out.Save(out_dir);`), record `T_<i>to_<i>.txt` in `clusters.tsv`, call `SaveResult`, and if `GT_GRAPH` is not `NONE`, call `CountResult` + `SaveAcc` into `OUTPUT_DIR`.

**2. Helper `hpc/tools/barone_manifest_helper.py`:**
- Functions:
  - `write_manifest(path, output_dir, shards, gt_graph=None, floor=50)`: writes valid `VERSION\t1` manifest; validates no duplicate slots/UUIDs and contiguous `0..N-1` (raises `ValueError` otherwise).
  - `build_pota_manifest(dataset_root, output_dir, out_manifest, floor=50)`: builds the 8-sherd Pot A manifest matching `class/data_path.h` `POT_A` block under `dataset_root` (default `/Dataset/SfS_pp`).
  - `parse_run_outputs(output_dir) -> dict`: reads `status.txt`, `clusters.tsv`, and every referenced `T_*to_*.txt` (validating 4x4 finite matrices and exact `N` rows in `clusters.tsv`; raises `ValueError` on corrupt/missing claimed output; returns `{"state": "ok"|"no_state", "n_shards": N, "clusters": [...], "transforms": {slot: 4x4}}`).
- CLI subcommands: `make-pota`, `validate-output --dir DIR`.

**3. Spartan parity job `hpc/sbatch/barone_s4_pota_parity.sbatch`:**
- Modelled on `hpc/sbatch/run_pristine_pota.sbatch` + `run_from_commit.sh` (node-local build in `${TMPDIR:-/tmp}/pb-build` inside `sfs_pristine_assembly.sif`, zero edits to `/opt/sfs-pristine`):
  - Compiles `main_pristine_batch.cpp` from `$SRC` against `/opt/sfs-pristine` objects into `/tmp/pb-build/Hierarchy-Batch`.
  - Runs BOTH (1) legacy compiled `POT_A` (`SFS_MANIFEST` unset) and (2) `SFS_MANIFEST` Pot A (via `barone_manifest_helper.py make-pota`) on the SAME compute node with identical pinned inputs from `/data/gpfs/projects/punim2657/sfs_main/original_samples/SfS_pp`.
  - Asserts both score `8/8` sherds, `15/15` edges, identical cluster membership, and matching relative poses (`<= 1e-3 deg / 1e-3 mm` on same node, or records exact diff).
  - Runs negative tests inside the container: malformed `GT_T` (3 lines / 5 lines / NaN), duplicate slot/UUID, missing file, `<50`-point dropped sherd (stays in `clusters.tsv` as `below_floor`), and empty/no-candidate input (`state=no_state`, exit 0).

**Checks the worker may run:**
- `cd C:/PR/worktrees/structure-from-sherds-pp/02 && python -m py_compile hpc/tools/barone_manifest_helper.py && bash -n hpc/sbatch/barone_s4_pota_parity.sbatch`

## Comments
- **2026-12-09 DSH hand-over:** session `session-be7d81a1-a0b3-40bd-9de0-a3297f2101f9` (`dsh-opencode-go/subq-savant-1.4-free`, workspace `worktrees`). Worker end state: `ready`.
- **2026-12-09 Codex review (`gpt-6.2-sol`, 2,002,357 in [1,923,968 cached] / 6,654 out) + hidden check:** fixed all 12 blocking findings + `surface_fr=NONE`: (1) removed `istringstream all <<` compile bug in `ValidateAxisFile`; (2) added `S_ISREG` file check in `RequireReadableFile` and `INT_MAX` bounds check before `int` cast in `ParseManifest`; (3) flushed/checked errors on `status.txt` and `clusters.tsv`; (4) added early `LCS_out.empty() || CountTrue(shard_on_off) < 2` guard BEFORE `StateManager` constructor; (5) required `>= 2` shards in `barone_manifest_helper.write_manifest` and set `surface_fr=NONE` in `build_pota_manifest` (verified `Surface_F.pcd` absent on Spartan); (6) updated `barone_s4_pota_parity.sbatch` to build committed `/src` (switches default-OFF, matching `@9195c01` + standard-PCD fallback), `env -u SFS_MANIFEST` for legacy run, recreate `dataset_hardlink/Result/`, check `points=10`, and fix `relative()` double-inversion + 6-sig-fig `ortho3` + `atan2` angle comparison.
- verified: `python C:/PR/artifacts/dsh-handover/barone-sfs-02/accept.py -> exit 0, 43/43 cases` (zero edits under `class/` or `CMakeLists.txt`).
- **2026-12-09 Spartan parity run:** `20261209-1648_8bb7035_barone-s4-pota-parity` (Slurm job `36522321`, `sacct: COMPLETED|0:0`, end `2026-12-09T16:59:06`; superseded earlier debug runs `36520610` and `36521514`).
- verified: `C:/PR/artifacts/barone-sfs-02/spartan_out/parity_report.txt` -> 14/14 `PASS`, `BARONE S4 POT A PARITY: PASS`: legacy and manifest Pot A both `8/8` sherds / `15/15` edges, identical `AXIS` (`n=8`), candidate counts `(124, 70)`, `OUTSTATE 0 794 1`, cluster membership `[(1..8)]`, relative poses `max_rot=7.273e-05 deg`, `max_trans=1.475e-03 mm` (28 pairs), `status.txt` (`state=ok`, `elapsed_s=189.687`), `clusters.tsv` (8 rows), all 6 exit-2 negative tests + `below_floor` (`points=10`) + `no_state` (`rows=2`) PASS.

## Report

**Worker:** dsh-barone-s4-02 (subq-savant-1.4-free), 2026-12-09. **Not committed** (commit is the lead's).

**Delivered, all inside the worktree:**
- `hpc/tools/main_pristine_batch.cpp` (modified): runtime `SFS_MANIFEST` loader with strict upfront validation (exit 2 writing nothing), dynamic `N`-sizing of `shard`, `GT_trans`, `GT_graph`, `shard_on_off`, `pc_origin`, `T_axis`, `T_fine`, `right_sherd`, `axis_orig`; per-shard `admitted`/`drop_reason` with `[DROPPED]` lines; `status.txt`, `clusters.tsv` (exact N rows), `T_<slot>to_<slot>.txt`, `SaveResult` (+ `CountResult`/`SaveAcc` only with GT); explicit `state=no_state` path returning 0; dead uninitialised `graph_dummy` read removed in both paths; legacy `class/data_path.h` path unchanged when `SFS_MANIFEST` is unset/empty.
- `hpc/tools/barone_manifest_helper.py` (new): `write_manifest`, `build_pota_manifest`, `parse_run_outputs`; CLI `make-pota` and `validate-output --dir DIR`.
- `hpc/sbatch/barone_s4_pota_parity.sbatch` (new): `run_from_commit.sh` checkout, node-local build in `${TMPDIR:-/tmp}/pb-build` from the untouched `/opt/sfs-pristine`, compiled-`POT_A` vs `SFS_MANIFEST` Pot A runs on the same node, parity assertions (8/8 sherds, 15/15 edges, identical cluster membership from `[SFS-336] CLUSTER` lines, relative poses <= 1e-3 deg / 1e-3 mm), negative cases (malformed GT_T 3/5/NaN lines, duplicate slot, duplicate uuid, missing file, <50-point `below_floor` shard, no-candidate `no_state`), writes `out/parity_report.txt`.

**Checks run here (Windows laptop):**
- verified: `python -m py_compile hpc/tools/barone_manifest_helper.py && bash -n hpc/sbatch/barone_s4_pota_parity.sbatch` -> `CHECKS_OK` (exit 0)
- verified: embedded heredoc bodies extracted and checked (`bash -n` for the three EOS scripts, `compile()` for the PY blocks) -> `ALL_HEREDOCS_OK`
- verified: helper unit tests (temp script outside the repo) -> `ALL HELPER TESTS PASSED` (duplicate slot/uuid/non-contiguous raise `ValueError`; Pot A rows match `class/data_path.h` POT_A; `parse_run_outputs` accepts ok and no_state output and raises on a missing claimed transform / wrong row count)
- verified: `git status --porcelain` -> only `M hpc/tools/main_pristine_batch.cpp`, `?? hpc/tools/barone_manifest_helper.py`, `?? hpc/sbatch/barone_s4_pota_parity.sbatch`; no `class/*`, `CMakeLists.txt` or other edits.

**Not verified here:** this laptop has no C++ compiler (no g++/gcc/make/cmake), no `/opt/sfs-pristine` and no `/data/gpfs`, so the shim was not compiled and the parity job was not submitted or run. The sbatch is the first compile/parity check and needs a Spartan submission by the lead (`scripts/new_run.sh ... hpc/sbatch/barone_s4_pota_parity.sbatch`), polled to a final `sacct` state.

**Audit follow-up (read-only sub-agent `agent-1`):** every requirement checked against the files; 3 issues found and fixed: (a) the sbatch fixture step called `build_pota_manifest(ROOT)` without the required `output_dir`, which would have aborted the job before any build - all three call sites now pass it; (b) `parse_run_outputs` raised `TypeError` instead of `ValueError` when `status.txt` lacks `n_shards` - now a clear `ValueError`; (c) the cluster-membership assertion could pass vacuously - it now also requires a non-empty partition. Re-checked after the fix: `CHECKS_OK`, `ALL HELPER TESTS PASSED`, no bare `build_pota_manifest(ROOT)` left. The remaining unverifiable rows are the cluster compile, the parity run and the negative tests on the compiled binary.

**End state: ready** (deliverables complete and locally checkable checks pass; cluster compile + parity run outstanding).

