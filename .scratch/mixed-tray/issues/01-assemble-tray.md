# 01 · Assemble and review a mixed tray

**What to build:** Take a folder of 3D scans to separate, reversible assemblies, loose sherds and an inspection view. Deliver one tested route that a conservator can run.

**Answers:** S5
**Blocked by:** none
**Status:** in-progress
**Working in:** Codex mixed tray (2026-12-15)
**Branch:** 01-assemble-tray, in /c/Users/hermi/.codex/worktrees/sfs-tray/structure-from-sherds-pp
**Worker:** lead - user requested Codex without delegation 2026-12-15
**Budget:** 8
**Hand-over:** lead — user instructed Codex to implement directly without delegation on 2026-12-15.

- [ ] Fit without answer keys, vessel count or names, preserving one rigid pose at most per sherd and all original identities.
- [ ] Inspect physical contacts, handle disconnected groups and abstain when no safe join survives.
- [ ] Export reusable models, an inventory and a visual review. Check the exported coordinates against the reported poses.
- [ ] Run tests including rotated, shuffled 40–100 piece mixtures, missing sherds, a separate Pot A control and negative cases. Render and verify against withheld answers.
- [ ] Record run IDs, terminal states, limitations and instructions. Merge and close after verification.

## Comments

Active 2026-12-16. Sherd Fit and offline review, Windows client in scripts/remote. Next, resolve drift on worn simulation, inspect reference cross sections, finish desktop and final trials. All matching code lives in sherd_fit. No changes to the upstream registration path. Never use a development cache for a scored run.

- 36896307, 20261215-0112_2846db5_s5-edges, COMPLETED|0:0. Extraction probe at reference positions, no assembly claim.
- 36896386, 20261215-0114_2846db5_s5-develop, COMPLETED|0:0. CPU development holder. Candidate generation, contact, validation and render tests on 79 pieces. One 9-sherd Juglet group after the opening test, including the difficult third piece. Development evidence only. Two synthetic forms included, one fragmented. D, E, F, G and I kept out.
- verified: sacct -j 36896307,36896386 and the poll logs -> COMPLETED|0:0 both. Verified grouping against keep/fill/step.log and inspected keep/juglet-full/keep/juglet-fit.png. No new placement evidence comes from viewing orientation.
- 36919862, 20261215-1048_8922de9_s5-fit-check, TIMEOUT|0:0 at two hours. The last active step .18 finished COMPLETED|0:0 in 75 s. Step .17 was a malformed shell delimiter, rerun as .18. The holder reached its limit while idle.
- On the first blind D,E,F,G,I tray, 96/99 in their own place within 30°. Inspection found two scans of one piece at D25/D26. See the corpus caveat in SfSpp_preprocessing 44357f76. After adding the repeat check the same tray gives 98/99, one repeat held. This second result is development evidence. Other development mixes include 100/100 from 8 vessels and 39/40 from two with missing pieces.
- verified: sacct -j 36919862 and keep/wheel-test/step.log -> .18 completed, installed command reached 99 placed + S053 set aside. Selected S053 and S027 in the report, saved the JSON in the browser and used it as the input review. The note survived. Rebuilt models and compared the placement file and OBJs byte for byte. Inspected revised views and the browser at 1280, 820 and 390 pixels.
- 36957299, 20261215-1718_0b47ccb_s5-fitting, COMPLETED|0:0. Independent-grid simulation, tests and development. On the five-form digital tray an outline check brought 63/70 into the main groups. Zero accepted links in both 61-way singleton controls. A separate simulated 100-piece pot formed one correctly oriented group. After a gap experiment 74/80 worn, simulated pieces reached the main group but the largest displacement was about 14 mm. Check the join carrying 27 pieces before accepting this.
- verified: sacct -j 36957299 and keep/{strong-links,fresh-neg,gap-bench,drift-local}/step.log. Inspected before and after images. The change to turn the tripod bowl feet down changes a relative matrix by at most 2.28e-13. The original reference poses for several released pots need independent inspection. Results remain comparisons with the published positions.
- 36959246, 20261215-1741_48e6aa6_fit-a768934c26, COMPLETED|0:0. First Windows preview using the actual Juglet folder on Spartan.
- verified: artifacts/sherd-fit/20261215-1741_48e6aa6_fit-a768934c26/{job.json,monitor.log,review.html} and sacct -> 18 files, 9 placed, 9 withheld as repeats. Inspected the individual thumbnails and opposing assembly views.
- 36988382, 20261216-0008_c279e0f_s5-bench. CPU development holder, poll active. At its terminal state collect the three empty-output proofs from keep/proof/step.log as receipts. The earlier reference probe and Windows preview hold their small reports and source.txt for S5 and Recent trays.

The dated instruction overrides the normal delegation and second-session route for this work. Same Codex session throughout.
