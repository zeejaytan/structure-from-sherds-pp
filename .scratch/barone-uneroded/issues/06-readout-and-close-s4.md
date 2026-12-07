# 06: Read-out, visual QA, and close intent S4

**What to build:** Synthesise the verified Stage 1 + Stage 2 evidence into a conservator-facing read-out (`structure-from-sherds-pp/.scratch/barone-uneroded/readout.md`), stage representative 3D pairs in `visual-qa/` where orbit/overlay helps confirm seating or failure modes, and close the loop in `structure-from-sherds-pp/intent/S4-barone-uneroded-reassembly.md` (updating `## Where it stands`, ticking all `Done when` boxes with verified run IDs and dates, updating `intent/README.md`, and rebuilding the board).

**Answers:** S4

**Blocked by:** 05 (or 04 if conservator stops after Stage 1)

**Status:** ready-for-human

**Worker:** unassigned

**Budget:** n/a

**Hand-over:** lead — judgement, read-out, and closing `intent/S4` never leave the lead.

**Acceptance criteria:**
- [ ] Read-out leads with physical meaning, then exact numbers (distances as `%` of `L` beside nominal mm at `L = 250 mm`, explicitly noting mm is a chosen test scale), states weight (`5 forms, N breakages, 2 repeats` — never "N pots"), and reports separately per form (`class_1`–`class_5`) and per sherd band (`6–10` vs `11–20`), best-of-2 with how many repeats reached it.
- [ ] Explicitly separates the three claim types: (1) SfS++ method capability, (2) preprocessing / blind-axis / breakline attrition (citing exact funnel step), and (3) scope (non-axial forms classified in Ticket 01).
- [ ] Every geometry claim backed by an eye-checked render linked via clickable workspace-relative Markdown path (and `visual-qa/` bundle staged where needed).
- [ ] `structure-from-sherds-pp/intent/S4-barone-uneroded-reassembly.md` and `intent/README.md` updated with final verdict, run IDs, and dates (zero correction banners); `python C:/PR/scripts/check_intent_links.py --root C:/PR` exits `0` with zero S4 errors/warnings; `python C:/PR/scripts/build_board.py` rebuilt cleanly.

## Comments
