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
