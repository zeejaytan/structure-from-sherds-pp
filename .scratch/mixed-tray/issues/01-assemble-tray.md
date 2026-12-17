# 01 · Assemble and review a mixed tray

**What to build:** Take a folder of 3D scans to separate, reversible assemblies, loose sherds and an inspection view. Deliver one tested route that a conservator can run.

**Answers:** S5
**Blocked by:** none
**Status:** in-progress — Sherd Fit shipped, final check with missing neighbours
**Working in:** Codex S5 release verification (2026-12-17)
**Branch:** 01-assemble-tray, in /c/Users/hermi/.codex/worktrees/sfs-tray/structure-from-sherds-pp
**Worker:** lead - user requested Codex without delegation 2026-12-15
**Budget:** 8
**Hand-over:** lead — user instructed Codex to implement directly without delegation on 2026-12-15.

- [x] Fit without answer keys, vessel count or names, preserving one rigid pose at most per sherd and all original identities.
- [x] Inspect physical contacts, handle disconnected groups and abstain when no safe join survives.
- [x] Export reusable models, an inventory and a visual review. Check the exported coordinates against the reported poses.
- [x] Run tests including rotated, shuffled 40–100 piece mixtures, missing sherds, a separate Pot A control and negative cases. Render and verify against withheld answers.
- [x] Record run IDs, terminal states, limitations and instructions. Track workspace closeout separately below.

## Comments

Merged and pushed 73371aa. Job 37075503 Windows preview and reconnect from main COMPLETED|0:0. Verified seven hashes, inspected inventory, repeat comparison and assembled Juglet in the browser. Verify loss across ten vessels before concluding S5. Same ticket, same Codex session and no delegation.

Freeze the search at cb375e3. The deep missing-piece check uses 40, 70 and 100 scans in nested subsets of A–J, dropping D26. Preselected seeds 593179, 3194293 and 2959121. Score retained short sections, isolated scans, cross-vessel links and changes when neighbours return. A missing entry in a released graph cannot establish that a contact is false.

Release 2026-12-17. Sherd Fit in sherd_fit and Windows client in scripts/remote. Frozen trials and physical checks complete. No changes to the upstream registration path. Never use a development cache for a scored run.
- verified: python -B scripts/remote/check_tray_client.py -> six passed. scripts/remote/check_tray_examples.py -> 22 checked cases. See the separate closeout record below.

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
- 36988382, 20261216-0008_c279e0f_s5-bench. CPU development holder TIMEOUT|0:0. All 17 steps COMPLETED|0:0. Repeat the empty-output proofs for development holders in a separate completed job. Earlier reference probe and Windows preview hold their small reports and source.txt for S5 and Recent trays.
- verified: sacct -j 36988382 and keep/{close-test,jug-check,bench-sheet,check-raw}/step.log. New closure step, simulated 100-piece whole pot, largest per-piece median point displacement 0.76 mm, worn 74/80 main group now 3.72 mm. Inspected sheets. Four impossible released reference pairs documented in SfSpp_preprocessing d6b3332d. All nine tests and the Juglet preview passed at e414b8a.
- 36989506, 20261216-0028_f3e0258_fit-893f27fbb3, COMPLETED|0:0. Windows preview. First alignment change lost Juglet 03. At b0da7d8 checking openings before closing recovered all nine distinct sherds. Three contacts to 03 at 0.21–0.25 mm estimated separation.
- verified: sacct, preview placements.json and 36988382 keep/jug-check/keep/placements.json plus artifacts/mixed-tray/jug-check/{open,seated}.webp. The bench sheet ID returned to S001/S003 in a 390 px browser.
- 36989549, 20261216-0029_675fbeb_s5-challenge, COMPLETED|0:0. Exploratory tests on other digital breakages, near-identical forms and unrelated extras. Codes forms1–4, similar, copies, extra. Next reserve forms5–9 from solver development.
- verified: sacct and keep/copies/{score.json,tray-before.png,tray-after-1.png,tray-after-2.png} -> 90 of 98 placed across ten separate breakages, all 178 links within 5 degrees and 2 nominal mm, no cross-links. In extra, 83 placed of 86 real scans with all 14 added singletons loose. Juglet upside down in that partial tray.
- 37030063, 20261216-1516_e414b8a_s5-joins, COMPLETED|0:0. CPU development holder. Tested multiple-patch seating of solid parts, end reversal guard, upright orientation, measurements and bench sheet. 63 deliberately offered unrelated solid pieces rejected across three presentations of 21 probes.
- verified: keep/test-release/step.log -> 10 tests passed. Inspected artifacts/mixed-tray/ambiguous/ambiguity.png and axis-qa/upright.png. Changing the display direction left the relative poses intact.
- 37031907, 20261216-1543_33542f4_fit-ecf25aa81c, COMPLETED|0:0. Windows preview and reconnect. Verified the seven returned file hashes in the downloaded receipt. Nine distinct juglet scans assembled, nine repeats kept separate.
- 37032392 s5-scans, 37032417 s5-held, 37032435 s5-stress, 37032441 s5-reject. Frozen c27d54e. All COMPLETED|0:0. See the S5 evidence note for trial design and limits. Development, held-out and repeated source sets stay separate.
- verified: sacct for all four, sha256sum keep/control/score.json -> 359ae2659e2f in all four. Control 8/8, 15/15 broad reference edges. Inspected tray-before and all tray-after panels for each case. scripts/remote/check_tray_examples.py checks 20 original reviews, records, input lists, joins and scores. Featured copy retains the same report record and image data.
- 37046021 s5-second and 37046045 s5-third, c27d54e seeds 1603851 and 3086592. Both COMPLETED|0:0. New orientations, order, omissions and simulated breaks. Verified sacct and inspected all eight additional before/after sets. Recounted every point and link test from score.json. All three full100 runs seat 100 across eight groups. Link agreement within 5 degrees and 2 mm is only 86/187, 84/190 and 81/194. Sim100 100/100 in one group three times, worn80 best main group 78/80 once.
- 37045714 s5-audit, TIMEOUT|0:0 after the active checks. .0 exposed fixture permissions and .2 compared preview-only with full exports. .1 passed 32 workspace tests. Compared like deliveries in .3 and .4. The release build at a980af3 passed 12 tests. Physical, export and revision checks in the evidence note.
- verified: 37045714 keep/physical-full100/keep/{overlap,rays}.json -> 918 pairs, 53 untestable, 119 reference overlaps with a common ball of radius at least 0.35 mm and 0 found in the fit. Recounted windings, radii and 2,057 contact readings. Inspected overlap-reference.png and recovered/recovered.png. Opened paired comparison drawings. Read back all eight models, 100 scans, less than 0.00001 mm maximum error.
- 37047917 s5-twins, 37048217 s5-pair2, 37048218 s5-pair3, 18e49c2. All COMPLETED|0:0. Two full 50-piece simulations separated in all three attempts. On worn pairs with 40/56 each, best 79/80 twice but the other try combined sections of 40 and 37 across a single link.
- verified: compared records and sheets for twins100 and twins80, inspected axis-check/false-link.png. In 37074901 keep/axis-check/step.log the bridge was S071 to S022, length 14.44 mm. At the new cut the axis angle is 54.99 degrees and offset 142.2 mm.
- 37074901 s5-bridges CPU holder CANCELLED by 18130|0:0. Released after step .9 completed. .2 and .3 found the cylinder and fallback defects. .6 had no axis on a small section and the diagnostic needed to skip it. Fixed in .4, .5, .7. First pending jobs on 61e12c1 withdrawn before start, 37075073, 37075085, 37075086, 37075094, 37075111, 37075112, all CANCELLED by 18130|0:0 at zero seconds.
- verified: keep/all-bridges/step.log -> 13 tests passed at cb375e3 and installed command reproduces the control. keep/guard-inventory2/step.log, prevent-bridge and mixed-cm. Inspected the manual correction and mixed-format before/after panels. Converted all 40 gap40 pieces into centimetres with three encodings, accented filenames and spaces, checked every corner. Same 39 joined and one loose. Model rebuilds match byte for byte.
- 37075144 recheckb, 37075145 baselineb, 37075147 reserve1b, 37075158 reserve2b, 37075163 reserve3b, 37075165 reserve4b at cb375e3. All COMPLETED|0:0. The inferred cut separated the erroneous link with no hint. Four new worn double simulations, best 80/80 once, no cross links.
- verified: sacct and all six polls, inspected every sheet. Compared the groups, transforms, links, loose lists, counts and scores for full100, gap40, gap52, forms6 and extra with c27d54e. All equal. D26 still fails against its nominal reference in gap52. Hash check of all 15 control scores -> 359ae2659e2f.
- 37075441 s5-proof COMPLETED|0:0. Verified 13 empty-output proofs for the seven holders and six withdrawals by job ID and hash. All 13 receipts accepted. Geometry remained node-local. The small example, preview and test records have named readers.
- Evidence and replay instructions in docs/notes/2026-12-16-mixed-tray.md. Five jobs outside S5 have no workspace ticket in the cluster registry. Do not claim them for this project.

The dated instruction overrides the normal delegation and second-session route for this work. Same Codex session throughout.
