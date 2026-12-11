# 06: Read-out, visual QA, and close intent S4

**What to build:** Synthesise the verified Stage 1 + Stage 2 evidence into a conservator-facing read-out (`structure-from-sherds-pp/.scratch/barone-uneroded/readout.md`), stage representative 3D pairs in `visual-qa/` where orbit/overlay helps confirm seating or failure modes, and close the loop in `structure-from-sherds-pp/intent/S4-barone-uneroded-reassembly.md` (updating `## Where it stands`, ticking all `Done when` boxes with verified run IDs and dates, updating `intent/README.md`, and rebuilding the board).

**Answers:** S4

**Blocked by:** none (Ticket 05 resolved 2026-12-10)

**Status:** resolved

**Worker:** lead — judgement, read-out, and closing intent/S4 never leave the lead (2026-12-11)

**Budget:** n/a

**Hand-over:** lead — judgement, read-out, and closing `intent/S4` never leave the lead.

**Acceptance criteria:**
- [x] Read-out leads with physical meaning, then exact numbers (distances as `%` of `L` beside nominal mm at `L = 250 mm`, explicitly noting mm is a chosen test scale), states weight (`5 forms, N breakages, 2 repeats` — never "N pots"), and reports separately per form (`class_1`–`class_5`) and per sherd band (`6–10` vs `11–20`), best-of-2 with how many repeats reached it.
- [x] Explicitly separates the three claim types: (1) SfS++ method capability, (2) preprocessing / blind-axis / breakline attrition (citing exact funnel step), and (3) scope (non-axial forms classified in Ticket 01).
- [x] Every geometry claim backed by an eye-checked render linked via clickable workspace-relative Markdown path (and `visual-qa/` bundle staged where needed).
- [x] `structure-from-sherds-pp/intent/S4-barone-uneroded-reassembly.md` and `intent/README.md` updated with final verdict, run IDs, and dates (zero correction banners); `python C:/PR/scripts/check_intent_links.py --root C:/PR` exits `0` with zero S4 errors/warnings; `python C:/PR/scripts/build_board.py` rebuilt cleanly.

## Comments

### Lead Close-out (2026-12-11)
- Synthesised Stage 1 + Stage 2 + full 73-sherd unseated root-cause audit into `structure-from-sherds-pp/.scratch/barone-uneroded/readout.md` (conservator directed `"lets go straight ticket 6"`, skipping additional Stage 2 3D `visual-qa` staging beyond Stage 1's 5 staged pairs).
- Closed `structure-from-sherds-pp/intent/S4-barone-uneroded-reassembly.md` (`resolved 2026-12-11`, all 5 `Done when` criteria ticked) and updated `structure-from-sherds-pp/intent/README.md` (`S4` row + `What is established`).
- `verified: spartan_closeout.py check --ticket SfSpp/.scratch/barone-uneroded/issues/06-readout-and-close-s4.md -> PASS (0 registered job(s); Stage 1/2 jobs held cleanly)`
- `verified: python C:/PR/scripts/check_intent_links.py --root C:/PR -> 0 errors, 0 S4/barone-uneroded warnings`
- `verified: python C:/PR/scripts/build_board.py -> rebuilt C:/PR/.board/where-the-work-is.html`

### Breakage-Level Completion Breakdown & Worst Cases (2026-12-11)
Added Section 2.3 to `.scratch/barone-uneroded/readout.md` and `intent/S4`:
- **In-scope `axial+appendage` (`class_1`–`class_4`, `40` breakages, `oriented_30 / n_sherds`):**
  - `100%` complete (all sherds + `100%` strict edges): **`12/40` (`30.0%`)** (`6/20` in `6–10`, `6/20` in `11–20`; **`15/40 = 37.5%`** of admitted sherds).
  - `>=90%`: **`18/40` (`45.0%`)** (`6` in `90–99%`).
  - `>=80%`: **`25/40` (`62.5%`)** (`7` in `80–89%`; `26/40 = 65.0%` `own_place`; `27/40 = 67.5%` admitted).
  - `>=70%`: **`35/40` (`87.5%`)** (`10` in `70–79%`; `class_1` `10/10`, `class_2` `10/10`, `class_3` `8/10`, `class_4` `7/10`).
  - `>=60%`: **`39/40` (`97.5%`)** (`4` in `60–69%`; `40/40 = 100%` on `own_place`).
  - `>=50%`: **`40/40` (`100.0%`)** (`1` in `50–59%`; `0/40` below `50%`).
- **Worst in-scope:** `class_4_23` (`11–20` tripod bowl): `6/12` (`50.0%`) within `30°`, `8/12` (`66.7%`) `own_place`, `11/23` (`47.8%`) paper / `9/23` strict edges (`11/12` admitted; skewed upper sector from flat-floor axis drift `27 mm`).
- **Out-of-scope control (`class_5`, `10` breakages):** `0/10` reach `>=50%`; best `class_5_50` (`2/6` = `33.3%`, `2/11` edges), worst `class_5_24` (`1/17` = `5.9%`, `0/40` = `0.0%` edges — anchor sherd only).
- `verified: artifacts/barone-sfs-stage2/stage2_scores.tsv + stage2_funnel.tsv -> exact counts verified`
