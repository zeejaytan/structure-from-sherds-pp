# S5 · What a tray of 40 to 100 sherds yielded

Sherd Fit can propose several pots from one unsorted folder and leave gaps open.
The clearest result is the recovery of eight separate vessels from 100 sherds.
The individual joins still need judgement. Three sizes of error matter here.
A piece may belong to the wrong vessel, a correct group may have drifted, and
two neighbouring surfaces may overlap locally. Passing one test does not
settle the others.

See [using the tool](../sherd-fit.md) and [the question](../../intent/S5-mixed-tray.md).
This is a separate fitter alongside the published SfS++ workflow. Its two-sided
fracture matching and support from adjacent contacts follow the physical
ideas in [Huang et al.](https://www.geometrie.tuwien.ac.at/geom/ig/pottmann/oldpub/2006/hfghp_fracture_06/hfghp_fracture_06.html).
The independent centre-line check takes its cue from profile verification in
[SfS++ v1, section V](https://arxiv.org/html/2502.13986v1).
Neither paper is a source of scores here.

## What counts

In the experiments, a separate program gives each mesh an anonymous name
and a random rigid movement. The search sees the scans and their scale.
It receives no vessel count, neighbours, source names, poses or dimensions.
It freezes the groups, links and movements before the evaluator opens the key.
For the illustrated examples the exported positions are checked against this
frozen record. View each incoming sheet and every page of fitted, reference,
reverse and top views together. Each panel is scaled to fit.

- **Placed** counts every input in a group. Even a misplaced pair counts.
  A mixed group gets no credit for seating. A second correct section from the
  same vessel receives credit for its own joins, outside the main piece count.
- **Seated** requires membership of that vessel's largest unmixed group,
  aligned on its largest sherd by surface area. Each sherd must pass the
  workspace surface test, have a typical displacement of corresponding
  points below 7.07% of vessel size and turn less than 30°. The size is the
  longest side of the reference bounding box, with 250 nominal mm used for
  the five digital forms. This generous test can admit visible drift.
- **Close links** count proposed direct pairs with relative rotation below
  5° and typical movement below 2 mm. We measure the median movement of
  1,024 corresponding points on one sherd relative to the other. The
  separate whole-group check uses 4,096 points per sherd. Neither distance
  measures the space between the two edges.
- The reference neighbour count is another test. A pair can be correctly
  aligned without a direct link if the neighbours locate it. The separate
  Pot A control seats 8/8, with 15/15 reference relationships recovered by
  the broad test and 13/14 proposed links close. Its score file has the
  same hash prefix `359ae2659e2f` in 15 batches. That is one control object.

## Scans of physical vessels

| Tray | Placed | Groups | Seated | Close links | What to check |
|---|---:|---:|---:|---:|---|
| full100 | 100/100 | 8 | 100 | 86/187 | A, B, C, E, F, G, H, I |
| small51 | 51/51 | 6 | 51 | 50/84 | Includes Juglet and spouts |
| gap40 | 39/40 | 2 | 39 | 28/59 | Incomplete E and I |
| gap52 | 48/52 | 3 | 47 | 45/72 | D26 present without D25 |
| fresh99 | 98/99 | 5 | 98 | 121/218 | The repeat was held out |
| extra | 83/100 | 8 | 83 | 54/129 | All 14 unrelated additions stayed loose |

There was no cross-vessel join in those six trays. Their contents overlap. The larger
eight-vessel trial draws 100 of 103 scans. Three shuffles with different
omissions all gave eight pure groups with 100 seated. The largest single
physical vessel in these trays contributed 31 pieces. Across those attempts,
close links numbered 86/187, 84/190 and 81/194. On the first attempt the
worst sherd's typical displacement was 15.90 mm. The smaller 51-piece set
also seated all 51 three times. These are repeatability checks on familiar
material. D, E, F, G and I were used in development after an initial trial.
No test here establishes accuracy on 100 real fragments of a single pot.

The first full100 run took 145 s to fit and 197 s including the models
and inspection views on eight CPU cores. The entire experiment took 247 s
including staging and evaluation. Queue and transfer time are additional.

Use the [corpus caveats](../../../SfSpp_preprocessing/AGENTS.md) when
interpreting the results. D25 and D26 represent one physical piece. D26's
assigned location disagrees with the scan. In gap52 that error is charged
against the original key and left visible. Three links to D26 fail the broad pose check. We did not relabel D26. Juglet's
published neighbours are excluded. The C01 and J01 edge-line issues do
not supply any matching hints to this raw-mesh search. These mixed trays
use a different population from the published comparison.

## Checking the clay itself

The supplied reference positions sometimes put two solids in the same
space. On full100, the independent check examined all 918 pairs in the
eight groups, including pairs the fitter never joined. For 53 pairs an
open or inconsistently wound scan prevented a reliable inside test. In
119 of the remaining 865 pairs, a ball at least 0.70 mm across lay inside
both sherds in the reference. The count by vessel is C 1, E 15, F 8,
G 12, H 22, I 61. Of the 119, 100 were direct links in the fit.

At each reported point we checked the nearest of all original triangles,
the solid angle and independent ray crossings (1,428 directions in all).
The same search found no such ball at the fitted locations. The search
samples possible centres and can miss overlaps. It cannot certify clearance.
These results establish a problem with some reference positions. They do
not settle which of the remaining discrepancies are fitting errors.

To check for gaps, take a central section at each proposed link. Eleven
lines across the middle half of the wall gave 2,057 paired measurements.
At 178/187 links, the median signed separation in that section was within
0.25 mm of zero. The extremes of those medians were −0.187 mm at S050–S088
and +0.387 mm at S075–S096. A negative reading indicates local penetration.
A centre section can miss a bad end. Check other cuts and the originals.

## What happened on digital tests

- On the five digital forms, five fresh mixtures (forms5–9) used 25 other
  breakages of familiar shapes. Of 279 inputs, 252 seated, another five
  formed a separate section and 22 stayed loose. There was no cross-vessel
  link. 510/511 links passed the close test in nominal units. These
  breakages were reserved as whole sets, with some source overlap with
  the singleton controls. The copies test used two breaks per form and
  seated 94/98 in ten groups. Irregular70 seated 64/70.
- Two negative controls of 61 singletons each produced zero joins. The
  61 inputs in each tray came from different breakages. Do not treat them
  as 122 independent vessels. In the similar test, 42/58 were placed.
- The simulated shell is about 231 mm tall. Each sherd is meshed on
  its own grid with missing material and noise. This gives a known answer
  for positional error. It does not reproduce all effects of firing,
  fracture, burial, wear or scanning. Three different 100-piece breaks
  each yielded one group of 100. All 255, 249 and 259 proposed links,
  respectively, passed the close test. The best worst-shard displacement
  was 0.40 mm once, with the largest across the three about 1.02 mm.
- With 80 of 112 surviving sherds, greater erosion and more noise,
  the best main group held 78/80 once in three tries. The other two
  held 74 and 72, with separate sections. Material is never filled in.
- Two copies of one simulated shape broken independently into 50 each
  gave two pure groups of 50 in all three tests. The worn version keeps
  40/56 from each. It exposed a real failure in the method.

### One false contact can combine two pots

With the earlier search, two of three worn double trays seated 79/80
in two groups. The other (seed 382769) joined a section of 40 to a section
of 37 across a single 14.44 mm match. That entire mixed group lost credit.
Manually keeping S071 apart from S022 recovered the two main sections,
a separate pair and one loose piece.

The release checks a sole connecting link when each side has at least
four pieces and a closed route through its neighbours. It estimates a
centre line only on a substantial curved wall and checks it again on
disjoint samples. Here the axes differed by 54.99° and the smaller lateral
offset was 142.2 mm. The revised run split the link without a user decision.
It gave the same membership as the manual intervention. The two fits
need not have identical poses. A shared axis never creates a join.

Re-running full100, gap40, gap52, forms6 and extra produced exactly the
same group memberships, poses, links, loose lists and scores as the earlier
fit, including the three flagged D26 relationships.

The revised rule was then tested on four new worn double trays. None
mixed the vessels. The best seated all 80 in two groups once. In order,
the main groups held 78, 72, 77 and 80. The other sections held 2, 6, 2
and 0, leaving 0, 2, 1 and 0 loose. All 139, 133, 135 and 153 direct
links respectively passed the close test. A small sample and a common
profile limit what this establishes. Multiple false contacts, small
assemblies and non-rotational walls can escape the check.

## Delivery and independent recovery

The Windows preview on the released Juglet directory found nine distinct
sherds among 18 files and withheld the other nine as possible repeats.
The client verified the file digests on receipt and could reconnect.
For the gap40 check we re-encoded the same scans in centimetres with
14 binary STL, 13 PLY and 13 OBJ files, names with spaces and an accent.
The maximum change to a triangle corner from re-encoding was 0.000021 mm.
The run recovered 22/22 E and 17/18 I with the same 28/59 close links.
Rebuilding reproduced each OBJ, MTL and GLB byte for byte. The drawings
of this run use the source millimetre meshes under the recovered poses.

Separately we reproduced the **full100** models from the fixed record
and the source corpus. A readback of every group covered all 100 meshes.
The largest export change was under 0.00001 mm. That checks coordinate
conversion and file fidelity only. The seven-sherd revision example sets
S004 aside in the control. Changing the comparison input leaves the
fit unchanged. The comparison fixes S007 and shows the earlier and later
groups in the same view. The largest remaining vertex movement is about
0.82 mm on S003.

## Finding or reproducing a record

The local reports are under `artifacts/mixed-tray/` in the canonical
checkout. Open `index.html` for the 22 illustrated cases. The checked
collection uses the first runs. The additional tests above are separate.
For full100 see `full100/tray-before.png`, both `full100/tray-after-*.png`
panels, `recovered/recovered.png` and `physical-full100/overlap-reference.png`.
Compare `axis-check/false-link.png` with `corrected/twins80/tray-after-1.png`.
`results.csv` is regenerated by `scripts/remote/check_tray_examples.py`.
Model files and source scans stay on Spartan.

In `SfSpp/runs/`, look up the job in `index.tsv`. Each formal case has
a directory in `keep/<case>/` with the frozen poses, withheld key, score,
trial summary and incoming and assembled views. Illustrated cases add
the export record and review. The job's `source.txt` records the exact
revision. The CPU development allocations keep separate step logs.

| Jobs | Search version | Purpose |
|---|---|---|
| 37032392 | c27d54e | full100, gap40, small51, fresh99, gap52 |
| 37032417 | c27d54e | forms5–9 |
| 37032435 | c27d54e | sim100, worn80, copies, extra, irregular70 |
| 37032441 | c27d54e | unrelated, independent, sim40, similar |
| 37046021, 37046045 | c27d54e | repeat four trays with seeds 1603851, 3086592 |
| 37047917, 37048217, 37048218 | 18e49c2 | twins100 and twins80 |
| 37075144 | cb375e3 | known failure, seed 382769 |
| 37075147, 37075158, 37075163, 37075165 | cb375e3 | four fresh twins80, seeds 1016781, 2771541, 2704079, 902343 |
| 37075145 | cb375e3 | rerun full100, gap40, gap52, forms6 and extra |
| 37045714 | per step | physical-full100, recovered, comparison and build tests |
| 37074901 | per step | axis-check, prevent-bridge, all-bridges and mixed-cm |

For example, inside an allocation in the pinned evaluation environment,
rebuild the 100-scan result with the original corpus accessible. Use a
new destination on the compute node.

```sh
python -m hpc.analysis.tray_replay \
  /data/gpfs/projects/punim2657/SfSpp/runs/20261216-1548_c27d54e_s5-scans/keep/full100 \
  --workers 8 --out "${TMPDIR:-/tmp}/recovered-${SLURM_JOB_ID}"
```

The replay reconstructs the anonymous inputs, checks each hash, then
uses the recorded poses. Add `--review /path/to/review.json` for a new fit
with saved decisions. For an ordinary tray use the [launcher or rebuild
command](../sherd-fit.md) with the original scan folder instead.
