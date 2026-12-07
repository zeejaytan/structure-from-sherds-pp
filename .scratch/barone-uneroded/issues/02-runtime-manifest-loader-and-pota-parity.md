# 02: Minimal runtime manifest loader (`SFS_MANIFEST`) and Pot A parity gate

**What to build:** Add an optional runtime manifest loader (`SFS_MANIFEST=<path>`) to `structure-from-sherds-pp/hpc/tools/main_pristine_batch.cpp` so any breakage (arbitrary `N` sherds, per-sherd UUID/slot, `Breakline_0.pcd`, `Mesh.obj`, `Axis.xyz`, `Surface_0.xyz`, `Surface_1.xyz`, optional `GT_T.txt`, `GT_graph.txt`, output dir, and eligibility/reason) can run without recompiling `class/data_path.h` per breakage, while keeping all matching, pruning, registration, and ranking library code (`class/*.cpp` inside `/opt/sfs-pristine`) **100% untouched**. Remove the dead uninitialized `graph_dummy` read (`main_pristine_batch.cpp:426-443`), export per-cluster membership alongside saved `*_T.txt` transforms (`clusters.tsv`), keep `SFS_AXIS_SIGN` OFF unless explicitly requested (never reading GT for blind matching), and ensure empty `out_state_` writes an explicit `no_state` marker (`clusters.tsv` empty, exit 0) clearly distinct from malformed-input failures (non-zero exit).

**Answers:** S4

**Blocked by:** None (can start in parallel with Ticket 01)

**Status:** ready-for-agent

**Worker:** unassigned

**Budget:** medium 5

**Hand-over:** DeepSeek: C:/PR/artifacts/dsh-handover/barone-sfs-02/ (hidden check written first: compiled vs `SFS_MANIFEST` Pot A parity on identical pinned inputs; malformed matrix, duplicate slot/UUID, missing file, `<50`-point dropped sherd, and no-state exit fixtures) + Codex review before lead's.

**Repo:** `structure-from-sherds-pp` (`hpc/tools/main_pristine_batch.cpp`, manifest schema doc/helper, node-local build sbatch; **zero edits** to `class/*.cpp` or `/opt/sfs-pristine`)

**Acceptance criteria:**
- [ ] `git diff` confirms zero modifications to `class/*.cpp` or `class/*.h` algorithmic code; unset `SFS_MANIFEST` path remains backwards-compatible.
- [ ] Same-node Spartan parity test (`sfs_pristine_assembly.sif`, node-local build via `run_from_commit.sh`, polled to `COMPLETED 0:0`) on pinned Pot A inputs: both compiled `POT_A` and `SFS_MANIFEST` Pot A achieve **`8/8` sherds, `15/15` edges**, identical cluster membership, and matching relative poses.
- [ ] `clusters.tsv` and per-sherd `*_T.txt` transforms are written under the manifest's isolated output directory per repeat; dead uninitialized `graph_dummy` read removed.
- [ ] Negative tests pass: malformed `GT_T` / missing file / duplicate ID exits non-zero; `<50`-point post-read `Bl0` sherd logs `[DROPPED]` and stays in the slot map; empty `out_state_` emits explicit no-state record cleanly.
- [ ] Hidden acceptance check and Codex review pass; branch merged into `main` and pushed, worktree removed, branch deleted locally and on GitHub.

## Comments
