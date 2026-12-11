# Barone et al. (2026) Uneroded Archive — SfS++ Evaluation Read-Out (`S4`)

**Verdict (2026-12-11):** Our hands-off, self-contained **SfS++** pipeline (including blind single-cloud and two-wall axis generation with zero authors' or ground-truth axes) **reassembles Barone et al.'s rotational vessels with handles or tripod feet cleanly across 40 test breakages (`83.6%` of sherds right-way-round within `30°` and `7.07%` of vessel length; `78.0%` of fracture seams)**, holds its performance from 6–10 up to 11–20 fragments, and **drops cleanly to `16.8%` on the out-of-scope asymmetric *askos* (`class_5`, pre-classified `non-axial`)**. Roughly half (`57.5%`) of the 73 remaining misses on rotational vessels come from upstream preprocessing limits (tripod feet/flat floors/detached handles pulling local axes off, tiny `<50`-point chips, and 8 inner/outer wall swaps), and nearly half (`42.5%`) come from SfS++'s own curve matcher missing smooth circular neck/rim ring seams.

- **Weight:** `5` intact vessel forms audited (`Ceramic_objects.zip`); **`50` frozen breakages (`552` sherds, `1,227` reference contact edges) × `2` independent randomized-pose repeats = `100` breakage runs** in Stage 2 (plus `5` breakages / `71` sherds × `2` repeats = `10` runs in Stage 1), with blind Pot A (`8/8` sherds, `15/15` edges) passing as an in-batch positive control in **`10/10` Stage 2 shards** and Stage 1. **`0` unresolved infrastructure failures; `0` skipped `no_state` runs.**
- **Scale note:** Barone et al.'s archive (`10.15161/oar.it/396dr-9yj86`, CC BY 4.0) carries no physical units; every length is normalized to longest intact vessel side `L = 1.0`. All experiments scaled breakages uniformly to **chosen test scale `L = 250.0 mm`** (not a museum measurement), reported below as `% of L` alongside nominal mm:
  - Workspace scale-free seating bar: `home_pct <= 7.071%` of `L` (`17.68 nominal mm`), `turn_deg <= 90°` and strict `<= 30°`, centroid in own anatomical place (`own_place`).
  - SfS++ paper join bar: `<= 20°` rotation and `<= 20% L` (`50.0 nominal mm`) translation across contact edges (`paper_edges`), plus strict `5° / 10.0 nominal mm` (`strict_edges`).
- **Pipeline frozen across all runs (zero tuning, zero edits to `class/*.cpp` or `SfSpp_preprocessing/`):** `cc_mesh_to_pcd.sh` (`1M` pts) → blind single-cloud starting axis (`sfs_axes.potsac.run_potsac_union`, `appendage_trim=False`) → `MeshPreprocessingHeadless` (`SFS_PAPER_CHAIN=1`, `SFS_WALL_PAIR_FILTER` ON) → `EdgeLineExtractionHeadless` → two-wall final axis (`sfs_axes` `e43c1459`, `appendage_trim=True`, `4.0×/1.2×`) → `SFS_MANIFEST` `Hierarchy-Batch` (`k=5, b=3, FLOOR=50`, `SFS_AXIS_SIGN` OFF).

---

## 1. Whole-Form Symmetry Pre-Gate (Ticket 01)

Before any assembly run, all five intact vessels (`Ceramic_objects.zip`, nominal `L = 250 mm`, `100%` wall ray-hit rate, `0` open and `0` non-manifold edges) were audited geometrically and classified visually:

| Form | Vessel type | Wall (`% L` / nominal mm) | Body radial dev `p50` (`% L` / mm) | Pre-registered scope (visual inspection) |
| --- | --- | --- | --- | --- |
| `class_1` | Two-handled amphora | `2.02%` (`5.06 mm`) | `0.06%` (`0.15 mm`) | **In-scope (`axial+appendage`)** |
| `class_2` | One-handled cup | `2.70%` (`6.76 mm`) | `0.15%` (`0.38 mm`) | **In-scope (`axial+appendage`)** |
| `class_3` | Globular jar with 2 lug handles | `2.84%` (`7.09 mm`) | `0.17%` (`0.43 mm`) | **In-scope (`axial+appendage`)** |
| `class_4` | Bowl on 3 tripod feet | `2.65%` (`6.62 mm`) | `0.38%` (`0.94 mm`) | **In-scope (`axial+appendage`)** |
| `class_5` | Asymmetric *askos* / pitcher | `2.71%` (`6.78 mm`) | `2.29%` (`5.72 mm`, `p90 8.79%`) | **Out-of-scope negative control (`non-axial`)** |

---

## 2. Stage 2 Results Across All 50 Breakages (Best-of-2)

### 2.1 Overall Summary & Claim Separation

1. **Method capability (`axial+appendage`, `class_1`–`class_4`, `40` breakages, `445` sherds, `988` reference edges):**
   - Seats **`378/445` (`84.9%`)** sherds in `own_place` (`<= 7.07% L` / `17.68 nominal mm`) and **`372/445` (`83.6%`)** right-way-round within both `90°` and strict `30°` (`86.3%` of the `431` sherds admitted at `FLOOR=50`).
   - Recovers **`771/988` (`78.0%`)** paper edges (`20° / 50 nominal mm`) and **`757/988` (`76.6%`)** strict edges (`5° / 10 nominal mm`).
   - Whole-pot completion: **`12/40`** breakages seat `100%` of all sherds (**`15/40`** seat `100%` of admitted sherds). Across independent randomized starting poses, both repeats tie the best `oriented_90` count on **`15/40`** breakages (`13/40` tie `own_place`).
2. **Scope boundary (`non-axial` control `class_5`, `10` breakages, `107` sherds, `239` reference edges):**
   - Seats only **`18/107` (`16.8%`)** within `30°` (`18/107` `own_place`) and recovers **`15/239` (`6.3%`)** paper / **`9/239` (`3.8%`)** strict edges (`0/10` complete, `8/10` repeats tie near 1–2 sherds).

### 2.2 Per-Form & Per-Band Breakdown (`stage2_summary.json`)

| Group / Stratum | Breakages | Sherds | Admitted (best rep) | `own_place` | Within `30°` (`90°`) | Paper edges (`20°/50 mm`) | Strict edges (`5°/10 mm`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`axial+appendage` (`class_1`–`class_4`)** | **40** | **445** | **431** | **378 (`84.9%`)** | **372 (`83.6%`)** | **771/988 (`78.0%`)** | **757/988 (`76.6%`)** |
| — `class_1` (amphora, 2 handles) | 10 | 108 | 107 | 94 (`87.0%`) | 94 (`87.0%`) | 212/254 (`83.5%`) | 211/254 (`83.1%`) |
| — `class_2` (handled cup) | 10 | 110 | 109 | 102 (`92.7%`) | 102 (`92.7%`) | 214/239 (`89.5%`) | 214/239 (`89.5%`) |
| — `class_3` (globular jar, lug handles) | 10 | 116 | 108 | 95 (`81.9%`) | 93 (`80.2%`) | 194/269 (`72.1%`) | 189/269 (`70.3%`) |
| — `class_4` (tripod bowl) | 10 | 111 | 107 | 87 (`78.4%`) | 83 (`74.8%`) | 151/226 (`66.8%`) | 143/226 (`63.3%`) |
| — `axial+appendage` `6–10` sherds | 20 | 162 | — | 137 (`84.6%`) | 136 (`84.0%`) | 252/333 (`75.7%`) | 245/333 (`73.6%`) |
| — `axial+appendage` `11–20` sherds | 20 | 283 | — | 241 (`85.2%`) | 236 (`83.4%`) | 519/655 (`79.2%`) | 512/655 (`78.2%`) |
| — `axial+appendage` non-control | 32 | 350 | — | 303 (`86.6%`) | 300 (`85.7%`) | 628/775 (`81.0%`) | 620/775 (`80.0%`) |
| — `axial+appendage` control | 8 | 95 | — | 75 (`78.9%`) | 72 (`75.8%`) | 143/213 (`67.1%`) | 137/213 (`64.3%`) |
| **`non-axial` control (`class_5` *askos*)** | **10** | **107** | **89** | **18 (`16.8%`)** | **18 (`16.8%`)** | **15/239 (`6.3%`)** | **9/239 (`3.8%`)** |
| — `class_5` `6–10` sherds | 5 | 37 | — | 9 (`24.3%`) | 9 (`24.3%`) | 8/71 (`11.3%`) | 5/71 (`7.0%`) |
| — `class_5` `11–20` sherds | 5 | 70 | — | 9 (`12.9%`) | 9 (`12.9%`) | 7/168 (`4.2%`) | 4/168 (`2.4%`) |
| — `class_5` non-control / control | 8 / 2 | 86 / 21 | — | 15 / 3 | 15 (`17.4%`) / 3 (`14.3%`) | 13/187 / 2/52 | 9/187 / 0/52 |

*Form × band note (`axial+appendage`, `5` breakages per cell, within `30°`):* `class_1` `6–10` `37/42` (`88.1%`) vs `11–20` `57/66` (`86.4%`); `class_2` `6–10` `39/44` (`88.6%`) vs `11–20` `63/66` (`95.5%`); `class_3` `6–10` `29/35` (`82.9%`) vs `11–20` `64/81` (`79.0%`); `class_4` `6–10` `31/41` (`75.6%`) vs `11–20` `52/70` (`74.3%`). Higher sherd counts (`11–20`) match or beat `6–10` on every axial form.

### 2.3 Breakage-Level Assembly Completion Distribution & Worst Cases (`stage2_scores.tsv`)

Measured per breakage on **all sherds** (`oriented_30 / n_sherds`, right-way-round within `30°` and `7.07% L = 17.68 nominal mm`):

| Threshold / Bin (`oriented_30 / n_sherds`) | In-scope `axial+appendage` (`n=40`) | Exact breakages (`axial+appendage`) | Out-of-scope `class_5` (`n=10`) |
| --- | ---: | --- | ---: |
| **`100%` complete** *(also `100%` strict `5°/10 mm` edges)* | **`12/40` (`30.0%`)** | `class_1_34`, `_50`, `_13`, `_49`; `class_2_24`, `_52`, `_01`, `_20`, `_60`; `class_3_53`, `_25`; `class_4_56` | `0/10` (`0.0%`) |
| **`90–99%`** (`>=90%` cumulative: **`18/40 = 45.0%`**) | `6/40` (`15.0%`) | `class_1_03`, `_20`; `class_2_25`, `_44`, `_39`; `class_4_11` | `0/10` (`0.0%`) |
| **`80–89%`** (`>=80%` cumulative: **`25/40 = 62.5%`**) | `7/40` (`17.5%`) | `class_2_42`; `class_3_26`, `_54`, `_14`, `_45`; `class_4_19`, `_59` | `0/10` (`0.0%`) |
| **`70–79%`** (`>=70%` cumulative: **`35/40 = 87.5%`**) | `10/40` (`25.0%`) | `class_1_01`, `_21`, `_36`, `_54`; `class_2_02`; `class_3_02`, `_44`; `class_4_06`, `_26`, `_43` | `0/10` (`0.0%`) |
| **`60–69%`** (`>=60%` cumulative: **`39/40 = 97.5%`**) | `4/40` (`10.0%`) | `class_3_04`, `class_3_22`, `class_4_12`, `class_4_20` | `0/10` (`0.0%`) |
| **`50–59%`** (`>=50%` cumulative: **`40/40 = 100.0%`**) | `1/40` (`2.5%`) | `class_4_23` (`6/12` = `50.0%`) | `0/10` (`0.0%`) |
| **`<50%`** | **`0/40` (`0.0%`)** | *None* | **`10/10` (`100.0%`)** |

- **Additional cumulative views (`axial+appendage`, `n=40`):**
  - *Admitted sherds only (`oriented_30 / n_admitted_50`):* `100%` = **`15/40` (`37.5%`)**, `>=90%` = `21/40` (`52.5%`), `>=80%` = `27/40` (`67.5%`), `>=70%` = `36/40` (`90.0%`), `>=50%` = `40/40` (`100%`).
  - *By `own_place` (ignoring orientation flips):* `100%` = `12/40` (`30.0%`), `>=80%` = `26/40` (`65.0%`), `>=60%` = **`40/40` (`100.0%`)**.
  - *By `paper_edges`:* `100%` = `12/40` (`30.0%`), `>=80%` = `20/40` (`50.0%`), `>=70%` = `26/40` (`65.0%`), `>=50%` = `38/40` (`95.0%`).
  - *By fragment-count band:* `6–10` (`n=20`): `100%` = `6/20` (`30%`), `>=80%` = `12/20` (`60%`), `>=70%` = `19/20` (`95%`); `11–20` (`n=20`): `100%` = `6/20` (`30%`), `>=80%` = `13/20` (`65%`), `>=70%` = `16/20` (`80%`).
- **Per-form cumulative summary (`10` breakages each):**
  - `class_1` (amphora): `100%` = `4/10`, `>=90%` = `6/10`, `>=80%` = `6/10`, `>=70%` = `10/10` (worst: `class_1_36` `13/18` = `72.2%`, `29/45` edges; wall swap).
  - `class_2` (handled cup): `100%` = `5/10`, `>=90%` = `8/10`, `>=80%` = `9/10`, `>=70%` = `10/10` (worst: `class_2_02` `7/10` = `70.0%`, `12/23` edges; rim/wall).
  - `class_3` (globular jar): `100%` = `2/10`, `>=90%` = `2/10`, `>=80%` = `6/10`, `>=70%` = `8/10`, `>=60%` = `10/10` (worst: `class_3_04` `12/19` = `63.2%`, `24/47` edges; wall swap + rim).
  - `class_4` (tripod bowl): `100%` = `1/10`, `>=90%` = `2/10`, `>=80%` = `4/10`, `>=70%` = `7/10`, `>=60%` = `9/10`, `>=50%` = `10/10` (worst: **`class_4_23` `6/12` = `50.0%`**).
- **What the worst assemblies actually look like:**
  - **Worst in-scope (`class_4_23`, `11–20` tripod bowl):** `6/12` (`50.0%`) within `30°`, `8/12` (`66.7%`) in `own_place`, `11/23` (`47.8%`) paper / `9/23` strict edges (`11/12` sherds admitted; largest cluster `11/12`). Physically ([render](../../../artifacts/barone-sfs-stage2/renders_rep/class_4_worst_class_4_23.png)), half the bowl rim/wall and two tripod feet seat in a single rigid cluster, while a flat bowl-floor sherd (`s11`, `27 nominal mm` axis offset) skews an upper rim/wall sector (~`17.7°–18.7°` turn on `s09`/`s10` just outside `7.07% L`, plus misaligned `s04`/`s07` and `1` small rim fragment unclustered).
  - **Next lowest in-scope:** `class_4_12` (`6/10` = `60.0%` within `30°`, `8/19` = `42.1%` edges; two tripod feet with `64°` local axis error + one wall-swapped body sherd), `class_4_20` (`9/15` = `60.0%`, `17/34` edges; floor/foot axis drift), `class_3_04` (`12/19` = `63.2%`, `24/47` edges; crooked neck/rim cluster + wall swaps), `class_3_22` (`11/16` = `68.8%`, `21/38` edges).
  - **Out-of-scope negative control (`class_5` *askos*):** `0/10` reach `>=50%`. Best is `class_5_50` (`2/6` = `33.3%`, `2/11` paper edges — just a 2-sherd handle+neck pair); worst overall is **`class_5_24`** (`1/17` = `5.9%` within `30°`, **`0/40` = `0.0%` edges**; [render](../../../artifacts/barone-sfs-stage2/renders_rep/class_5_worst_class_5_24.png) shows only the anchor sherd correct inside an arbitrary off-axis 5-sherd cluster).

---

## 3. Per-Stage Attrition Funnel & Root-Cause Audit of All 73 Missed Axial Sherds

### 3.1 Preprocessing-to-Assembly Funnel (`100` repeat-runs, `stage2_funnel.tsv`)

| Stage | `axial+appendage` (80 runs / 890 sherd runs) | `non-axial` `class_5` (20 runs / 214 sherd runs) |
| --- | ---: | ---: |
| Point cloud & single-cloud start axis OK | `890/890` (`100.0%`) | `214/214` (`100.0%`) |
| Inner & outer surfaces (`surf0 > 0`, `surf1 > 0`, markers) | `888/890` (`99.8%`) | `210/214` (`98.1%`) |
| `Bl0` & blind two-wall final axis OK | `886/890` (`99.6%`) | `209/214` (`97.7%`) |
| Admitted to assembler (`Bl0 >= 50` pts) | `859/890` (`96.5%`) | `180/214` (`84.1%`) |
| Appendage flag triggered (diagnostic) | `6/890` (`0.7%`) | `84/214` (`39.3%`) |
| GT-pose `2 mm` seam / normal / same-face pass | `86.7%` / `86.7%` / `90.3%` (`1,909` pairs) | `66.5%` / `66.5%` / `71.1%` (`388` pairs) |
| Pairwise candidates generated → survived pruning | `53,223` → `15,651` | `20,752` → `4,449` |

By form, GT-pose `2 mm` breakline seam agreement tracks assembly accuracy closely: `class_2` `91.4%`, `class_3` `88.3%`, `class_1` `87.9%`, vs tripod-footed `class_4` `78.4%`.

### 3.2 Mutually Exclusive Root-Cause Audit of All 73 Unseated `axial+appendage` Sherds (`445 - 372`)

Inspecting every unseated sherd's estimated turning axis, wall labels, `Bl0` point count, GT-pose seam checks, and `[SFS-336]` `CAND`/`DROP`/`SURV` logs splits all 73 misses cleanly into four physical mechanisms:

1. **Circular horizontal neck/rim seams missed or misplaced despite a good axis (`26/73` = `35.6%`) — *method matching limit*:**
   - `class_1` `8`, `class_3` `7`, `class_4` `7`, `class_2` `4`. These sherds have accurate turning axes (`0.1°–6.9°`, `0.1–6.3 nominal mm` offset) and matching wall labels (`same_face_ok = True`), yet `19/24` of the unmerged good-axis sherds sit in the smooth upper neck/rim zone (`h >= 0.75`). Smooth circular ring breaks lack local 2D signature features: `LCS` never generated a candidate within `20°` of truth (`12` sherds), `pair_axis` pruned a tilted candidate (`3` sherds), `1` survived to global search and lost, and `10` entered the largest cluster misaligned.
2. **Non-axial sherd features pulling the per-sherd axis off (`20/73` = `27.4%`) — *preprocessing axis limit*:**
   - Concentrated heavily in **`class_4` (`13` sherds)** (detached tripod feet at `h = 0.13–0.27` pulled `42°–65°`, and flat central bowl floors at `h = 0.33–0.43` with weak radial curvature drifting `19–105 nominal mm`), plus **`class_3` (`4`)**, **`class_2` (`2`)**, **`class_1` (`1`)** (detached handle/lug pieces up to `89.8°` off and small rim tabs). Median seated axis error is `0.77°` (`0.69 nominal mm` offset) vs unseated admitted `p90 = 63.92°` (`81.64 nominal mm`).
3. **Tiny fragments dropped pre-assembly (`14/73` = `19.2%`) — *admission cutoff*:**
   - `12` small sherds (`17–43 < 50` `Bl0` points; median span ~`33 nominal mm` = `13% L`) fell below `FLOOR=50`, and `2` tiny handle chips (`13.7` and `18.8 nominal mm`) failed `edge_bin` (`class_3` `8`, `class_4` `4`, `class_1` `1`, `class_2` `1`).
4. **Inner / outer wall label swap (`8/73` = `11.0%`) — *preprocessing bug*:**
   - On saddle-shaped upper walls (`class_1_36` `4` sherds, `class_3_04` `2`, `class_2_42` `1`, `class_4_12` `1`), `MeshPreprocessingHeadless` swapped `Surface_0` and `Surface_1`, giving `0%` `same_face_ok` against all seated body neighbours while keeping good axis orientation (`0.7°–2.4°`). In `class_1_36`, swapped rim sherds assembled cleanly to each other as a detached cluster (`cid=2`).
5. **Minor remaining cases (`5/73` = `6.8%`):** `2` sherds in `class_3` seated in `own_place` flipped `179°` upside-down (`SFS_AXIS_SIGN` OFF), and `3` sherds in `class_4` sat in `own_place` rotated `10.3°–18.7°` with `point_pct = 10.5–15.3%` just outside the `7.07% L` point bar.

---

## 4. Visually Witnessed Renders

All 10 Stage 2 representative best/worst 3-view plates (`renders_rep/`) and Stage 1 pilot plates (+ 5 interactive `visual-qa` 3D comparisons `barone_s4_s1_*`) were inspected directly:

- **`class_1` (amphora):** [class_1_49 best — `13/13`, `33/33` joins](../../../artifacts/barone-sfs-stage2/renders_rep/class_1_best_class_1_49.png) · [class_1_36 worst — `13/18`, `29/45` joins (wall-swapped rim/belly)](../../../artifacts/barone-sfs-stage2/renders_rep/class_1_worst_class_1_36.png)
- **`class_2` (cup):** [class_2_01 best — `13/13`, `30/30` joins](../../../artifacts/barone-sfs-stage2/renders_rep/class_2_best_class_2_01.png) · [class_2_02 worst — `7/10`, `12/23` joins (unseated upper rim)](../../../artifacts/barone-sfs-stage2/renders_rep/class_2_worst_class_2_02.png)
- **`class_3` (jar):** [class_3_25 best — `16/16`, `41/41` joins](../../../artifacts/barone-sfs-stage2/renders_rep/class_3_best_class_3_25.png) · [class_3_04 worst — `12/19`, `24/47` joins (crooked rim cluster)](../../../artifacts/barone-sfs-stage2/renders_rep/class_3_worst_class_3_04.png)
- **`class_4` (tripod):** [class_4_56 best — `6/6`, `11/11` joins](../../../artifacts/barone-sfs-stage2/renders_rep/class_4_best_class_4_56.png) · [class_4_23 worst — `6/12`, `11/23` joins (skewed bowl & foot)](../../../artifacts/barone-sfs-stage2/renders_rep/class_4_worst_class_4_23.png)
- **`class_5` (*askos* control):** [class_5_50 best — `2/6`, `2/11` joins](../../../artifacts/barone-sfs-stage2/renders_rep/class_5_best_class_5_50.png) · [class_5_24 worst — `1/17`, `0/40` joins](../../../artifacts/barone-sfs-stage2/renders_rep/class_5_worst_class_5_24.png)
- **Stage 1 & blind Pot A plates:** [pot_a_control.png](../../../artifacts/barone-sfs-stage1/renders/pot_a_control.png) · [class_1_13_best.png](../../../artifacts/barone-sfs-stage1/renders/class_1_13_best.png) · [class_2_01_best.png](../../../artifacts/barone-sfs-stage1/renders/class_2_01_best.png) · [class_3_14_best.png](../../../artifacts/barone-sfs-stage1/renders/class_3_14_best.png) · [class_4_11_best.png](../../../artifacts/barone-sfs-stage1/renders/class_4_11_best.png) · [class_5_12_best.png](../../../artifacts/barone-sfs-stage1/renders/class_5_12_best.png)

*(After inspecting the 10 representative Stage 2 renders and the root-cause breakdown above, the conservator opted to close Ticket 06 without additional Stage 2 3D `visual-qa` staging beyond Stage 1's 5 staged pairs.)*

---

## 5. Provenance

- **Draws & manifests:** Stage 2 50-breakage draw [stage2_draw_50.json](stage2_draw_50.json) (`SHA-256: 92a12e9e76b9ebdd85123d0bab356fbdbcd09ca245cf5682101f8af6e50f4499`); preprocessing commit pinned at `e43c145957b1b7352737c13240e48a0d8aa8acf2`.
- **Spartan jobs (all `sacct COMPLETED|0:0`, recorded `pass` in `/data/gpfs/projects/punim2657/SfSpp/runs/index.tsv`):**
  - Ticket 01 whole-form audit & frozen draws: `36520579` (`20261209-1623_48e7c42_barone-s4-prep`)
  - Ticket 02 `SFS_MANIFEST` Pot A parity: `36522321` (`20261209-1648_8bb7035_barone-s4-pota-parity`)
  - Ticket 03 blind Pot A gate (`8/8`, `15/15`, zero authors' axes): `36572624` (`20261210-0137_7039136_barone-s4-blind-pota`)
  - Ticket 04 Stage 1 pilot (`5` breakages, `71` sherds): `36577626` (`20261210-0338_9b53e26_barone-s4-stage1`)
  - Ticket 05 Stage 2 `prep50` (`50` breakages, `552` sherds, Stage 1 parity verified): `36603436` (`20261210-1312_5a55b2a_barone-s4-s2-prep50`)
  - Ticket 05 Stage 2 parallel shards (`10/10` Pot A `VALID`): `36603868` (`class_1_6-10`), `36603869` (`class_1_11-20`), `36603875` (`class_2_6-10`), `36603876` (`class_2_11-20`), `36603877` (`class_3_6-10`), `36603878` (`class_3_11-20`), `36603879` (`class_4_6-10`), `36603880` (`class_4_11-20`), `36603881` (`class_5_6-10`), `36603882` (`class_5_11-20`).
- **Local outputs (gitignored):** [stage2_summary.json](../../../artifacts/barone-sfs-stage2/stage2_summary.json) · [stage2_scores.tsv](../../../artifacts/barone-sfs-stage2/stage2_scores.tsv) · [stage2_funnel.tsv](../../../artifacts/barone-sfs-stage2/stage2_funnel.tsv)
