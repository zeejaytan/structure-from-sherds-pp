# Flow matching in Sherd Fit

These optional tools produce **suggestions** about where measured sherds might go.
A conservator can run the model once on a CUDA machine and keep its small
`flow.json` beside the scans. Predictions use the original scan frames with
all lengths converted to millimetres. No reference vessel or known assembly
is required.

## Choose a model

| Model | What the released method contributes | What to watch on pottery |
| --- | --- | --- |
| [GARF](https://arxiv.org/html/2504.05400v1) | Fracture features and a translation and rotation for each fragment. | Designed for one object. A short, smooth, worn break can be ambiguous. |
| [TORA](https://arxiv.org/html/2604.04050v1) | A learned point field trained with structural information. We recover one rigid transform per piece by least squares. | Also assumes a single object. A stable-looking arrangement can contain gaps or overlap. |
| [MOCA](https://arxiv.org/html/2612.13582v1) | Proposes which pieces belong together as well as their movements, without a known object count. | Two sherds placed in one cluster may lie far apart on the same vessel. The authors report sensitivity to erosion and missing fragments. |

No published benchmark supplies an accuracy figure for an unknown tray of archaeological scans.

## Generate suggestions

Install Sherd Fit normally. Separately follow the authors' environment and
weight instructions for [GARF](https://github.com/ai4ce/GARF),
[TORA](https://github.com/nahyuklee/tora) or
[MOCA](https://github.com/GradientSpaces/MOCA). Use the released base
models. MOCA also needs the ShapeVAE in its documented location under
`third_party/Hunyuan3D-2`. Use only trusted code, interpreters and checkpoints.
The model process imports repository code and reads full Lightning checkpoints.
Sherd Fit does not bundle weights, modify model repositories or train a model.
A file supplied at assembly time is data only.

```sh
sherd-fit predict SCANS --units mm --method moca --python /env/moca/bin/python --repo /models/MOCA --checkpoint /models/MOCA/weights/MOCA_base.ckpt --out pile
sherd-fit predict SCANS --units mm --method tora --python /env/tora/bin/python --repo /models/tora --checkpoint /weights/bbad_everyday_cka.ckpt --out field
sherd-fit predict SCANS --units mm --method garf --python /env/garf/bin/python --repo /models/GARF --checkpoint /weights/GARF.ckpt --out rigid
```

Use one or several commands. Choose the actual scan units. Use `--review`
to apply the same inventory decisions during prediction as during assembly.
Set-aside pieces and detected repeats stay out of model input. Every file
remains in the fingerprint. Renaming, adding, replacing or rescaling scans
requires fresh predictions. Use a new output folder each time.

- `--draws 3 --seed 17` requests three noise draws beginning at 17. The
  initial independent rotations and surface sample use the first seed.
  GPU operations may vary between runs. Keep the exact file.
- GARF and TORA work on one object hypothesis at a time. The
  default `--window 16` covers larger trays with overlapping contexts.
  Set `--window 40` for a single pass over 40 pieces, up to 100.
  Large groups leave fewer sampled points per fragment. Thickness and
  random variation shape smaller contexts. Optional
  `--sort-with pile/flow.json` also favours frequent MOCA co-assignments.
  A window has no standing as a vessel identification.
- `--span-mm` controls the normalization length for GARF or twice the
  normalization length for TORA. By default GARF uses the largest fragment
  extent. TORA estimates a diameter from the surface area of a two-sided
  disc, bounded between one and 2.5 times that extent. This is a scale
  heuristic. Each translation is converted back before the model result
  reaches the assembler. The original sherds always retain their size.

## Check models against actual breaks

```sh
sherd-fit assemble SCANS --units mm --out audit --flow pile/flow.json --flow rigid/flow.json --audit-only
sherd-fit assemble SCANS --units mm --out assisted --flow rigid/flow.json --flow field/flow.json --flow pile/flow.json
```

Both start with the ordinary geometry control. Omit the files you do not
have. `--audit-only` protects the entire control and reports suggestions.
For an assisted fit, existing sections may move as whole units. Their
internal joins stay fixed. A new placement must survive the original
scan contact, occupied volume, review and vessel-wall checks. Combining
two established sections requires more than one measured contact. For
a single new link we also require a distinctive, continuous break and
agreement from at least two model and seed combinations. Several
overlapping windows of one seed count once. Different noise draws are
correlated and do not estimate the probability of a correct join.

`placements.json` contains the flow audit. `flow.csv` gives one row per
model and contact. State `control` marks a geometry join, `added` an
extension, and `review` a tentative pair outside the assembly. `seen` counts
distinct seeds that reported the pair together, including pairs in the
same single-object window. `near` counts seeds within 5 mm of surface
movement and 10 degrees of the measured relative pose. The movement
is the larger of two root mean square distances, one on each sampled sherd
with the other held fixed. The reported mm and degrees come from the same
closest movement, minimizing the larger error relative to those limits.
A zero with no observations means the pose was never compared.
None of these is a probability or a ground-truth measurement.

## Execution device

The default is `--device cuda`. An experimental `--device cpu` path uses the
same model environments and weights on a CPU node. The worker substitutes
[PyTorch scaled dot product attention](https://docs.pytorch.org/docs/2.8/generated/torch.nn.functional.scaled_dot_product_attention.html)
for the two packed FlashAttention calls, preserving segment boundaries.
For GARF and TORA it requests native sparse convolution with separate bias
addition. These changes live only inside the model process. The third-party
packages still need to import successfully, including the extension libraries.
Use `--workers` to set its CPU thread count. CPU and GPU rounding can differ.
Keep the execution device and actual output with any reported comparison.

## What the model sees

Each fragment is centred and independently turned before inference. Only
anonymous geometry and a sampling plan go to the model. GARF and TORA see
5,000 area-weighted points per window with at least 20 per piece. Their
largest sampled piece anchors a local frame at the origin. This differs from
giving the model the correct position of an anchor on an intact vessel.
GARF runs one initialization step and 20 refinement steps. TORA uses the
sample configuration with the training-only teacher omitted and a nominal
scale condition of 0.5. MOCA takes the whole pile in metres through its
surface and shape caches and converts each returned input frame back to
the scan frame. There is no display spacing in these poses.

In a `sherd-fit/flow-1` record the inventory is a sorted list of filename
and SHA-256 pairs. Each prediction contains a seed, mutually disjoint groups
and a 4 by 4 rigid matrix for each included filename. In a group, if matrices
A and B take the respective original scans in mm into the prediction frame,
the initial movement of the second into the first is inverse(A) times B.
Different groups and draws have unrelated frames. Never compare their
absolute translations. Transformations with scale, reflection or shear are invalid.


## Comparing a trained adapter

A low-rank adaptation (LoRA) adds a small trained update to selected
layers. A wear recipe can be shared across architectures. The weights
for one architecture cannot be loaded into the other.

```sh
sherd-fit predict SCANS --units mm --out adapted --method garf \
  --python "$MODEL_PYTHON" --repo "$MODEL_REPO" --checkpoint "$BASE" \
  --adapter "$ADAPTER" --seed 17 --draws 3
sherd-fit assemble SCANS --units mm --out compare \
  --flow original/flow.json --flow adapted/flow.json --audit-only
```

First run the same prediction without `--adapter` into `original`. Use the
same sherds, device, scale, seeds and window options. The two positions
are separate columns. The same seed from the same model family can vote
only once for a new single contact. Use separate assemblies to attribute
gains to either version. Two adapters for the same architecture require
separate comparisons.

- GARF expects its own PEFT checkpoint with a saved `lora_config` and
  adapter tensors. Sherd Fit loads the base first, calls GARF's adapter
  loader, then checks that the update tensors match the file.
- TORA needs a checkout with `tora.utils.lora_setup` and a full adapted
  checkpoint. The supported recipe uses rank 128, alpha 256, dropout 0.1,
  the last six blocks and a frozen head. The worker checks the original
  inference weights and buffers against the base before enabling the
  update. Only training-only teacher and loss branches are left out.
  Alpha is part of the recipe and cannot be inferred from tensor shapes.
- Both loaders reject missing, inactive or nonfinite updates. Each
  `flow.json` includes SHA-256 fingerprints for the base and the optional
  adapter. Use only trusted model files. MOCA accepts no adapter here.

The [LoRA paper](https://arxiv.org/abs/2106.09685) describes the factorised
update. The [PEFT checkpoint guide](https://huggingface.co/docs/peft/v0.18.0/en/developer_guides/checkpoint)
explains how adapter parameters differ from a full checkpoint.

## Desktop model checks

Open the Windows launcher and choose **Model checks** on the new tray.
The default is **Geometry only**. Choose **Base, worn and MOCA** for a
paired comparison, **GARF · worn** or **TORA · worn** for one adapter,
or **MOCA then GARF · worn** to use suggested groups as a search hint.
**GARF · local worn** tests small groups picked from break profiles.
**GARF · whole sections** tries those groups with the earlier fits held rigid.
**GARF · extended search** checks loose pieces and whole sections in one run.
**GARF + TORA + MOCA · extended** adds two further searches to that
GARF run. Base TORA moves fitted sections in local groups. MOCA suggests
membership and positions across the whole pile. The models receive no
predictions from one another in this comparison. Its extra trials can
increase the review workload. Choose **Base, worn and MOCA** instead when
the question is how the two versions of each model differ.
**GARF · compare local** compares the two GARF versions on these groups.
**TORA · free worn** lets every piece move. **GARF then TORA · worn**
uses the first model to estimate the reference position for the second.
These are experimental comparisons.

Start in review mode. For each model, choose one to ten attempts. Each
starts from the same sequence of seeds beginning at 101. Selecting
**Allow new joins** lets the ordinary fit accept extra contacts after
its surface and conflict checks. Missing pieces need no placeholders.
Changing settings requires another run. An export always uses saved poses.

```powershell
python scripts/remote/tray_client.py /path/to/scans --units m --models compare --draws 3
```

The optional model job runs on a GPU. The standard job remains CPU-only.
Open **Model checks** in the resulting report. The CSV lists movements
by model, and `predictions.json` records the source revisions, weights
and number of windows. Reusable predictions stay on the host in
`out/predictions/<method>/flow.json`. Select the saved report and **Export
3D** for full section and trial models. The reduced copies in the report
can be saved offline.

### Host configuration

The compute owner supplies `inputs/sherd-fit/models-v1.json` in the
working area, outside the repository. No executable or weight location
is taken from a tray request. For example, a host offering only GARF uses

```json
{
  "schema": "sherd-fit/installation-1",
  "garf": {
    "python": "/env/bin/python",
    "repo": "/models/garf",
    "revision": "<full git revision>",
    "checkpoint": "/weights/base.ckpt",
    "checkpoint_sha256": "<base SHA256>",
    "adapter": "/weights/adapter.ckpt",
    "adapter_sha256": "<adapter SHA256>"
  }
}
```

Use the same fields under `tora`. Omit the adapter fields for a base-only
installation or MOCA. Optional `extra_python` is a list of import directories.
Optional `cuda_home` and `hf_home` set the local toolkit and offline cache.
A revision or weight mismatch stops the comparison. Keep the installations,
their dependencies and this configuration under trusted control.

## Move previously fitted sections together

Choose **GARF · whole sections** on the desktop or use the two steps below.
Choose the same scans, units and review decisions both times.

```sh
sherd-fit predict scans --units mm --method garf --python "$GARF_PY" \
  --repo "$GARF_REPO" --checkpoint "$GARF_BASE" --adapter "$GARF_ADAPTER" \
  --sections --neighbours --window 5 --draws 3 --seed 101 --out section-ideas
sherd-fit assemble scans --units mm --flow section-ideas/flow.json \
  --audit-only --out section-review
```

Sherd Fit runs the ordinary fit first. A joined section becomes one
moving unit, and each loose sherd is still a separate unit. The window
counts **units**. In this example a model call sees up to five of them.
We use 5,000 sampled points per unit, allocated by estimated exposed area.
Nearby opposing samples at internal breaks are thinned only for inference.
The original scans remain rigid and the break checks use individual sherds.

The `sherd-fit/flow-sections-1` record lists all units in `fixed_blocks`.
One rigid motion is expanded back to every member. Prior contacts cannot
earn support from this pass. On reuse, Sherd Fit checks the membership and
relative positions against a fresh ordinary fit and rejects partial or
changed sections. When everything is already in one section the command
uses the ordinary independent scan comparison. If nothing joined, each
unit is a loose sherd. This mode also accepts TORA, and cannot be combined
with MOCA, `--sort-with` or `--anchor-from`.

A mistake in the ordinary fit travels with its section. Check that fit
first. Inspect **Neighbours** on a new proposal to see the surrounding
sherds, including any overlap warnings. A review pair remains a trial.

## Search both loose sherds and fitted sections

For a broader review, choose **GARF · extended search**. Leave **Allow new joins**
off while comparing positions. One model session uses the same anonymous
samples and random starts in three arrangements.

1. Give the model up to 16 loose pieces at a time.
2. Pick groups of up to five loose pieces using the break profiles.
3. Keep measured sections intact. Show up to five of these sections or loose pieces together.

A section moves without changing its internal contacts. Only independent
loose observations can provide a check on an existing join. Repeated views of
the same pair in one draw count once. More windows cost more time and give
the model more chances to propose a misleading contact. Check **Neighbours**
and the original surfaces before relying on a proposed position.

```sh
sherd-fit predict SCANS --units mm --method garf --repo /models/GARF --python /env/garf/bin/python --checkpoint /weights/GARF.ckpt --adapter /weights/worn.ckpt --explore --draws 3 --seed 101 --out search
sherd-fit assemble SCANS --units mm --flow search/flow.json --audit-only --out review
```

The command also accepts TORA with its own interpreter, weights and optional
adapter. Use the real scan units in both commands. The search fixes the two
window sizes, neighbourhood selection and anchor settings. It omits identical
loose windows and skips the section pass when the geometry fit supplies no
useful grouping. A single `sherd-fit/flow-search-1` record keeps the context
of each observation. Recompute after changing scans, scale or review decisions.
The ordinary prediction formats are still accepted.

To reproduce the three-model extended profile, keep the extended GARF file
and make two more predictions on the same source with matching units and seeds.
Use the standard MOCA command with `--seed 101`. Run base TORA with
`--seed 101 --sections --neighbours --window 5`. Pass all three files via
repeated `--flow` arguments to one audit. Each model has its own observations.
Checks that compare movements across models use the actual scan coordinates.

## Optional experiments

- `--neighbours --window 5` builds one overlapping context per active
  piece, skipping duplicates and exclusions. It ranks candidate neighbours
  by agreement among the local break profiles, then considers neighbours
  of the chosen pieces. Thickness and optional MOCA co-membership help
  order similar candidates. No fitted position enters the network. Local
  windows may need many more model calls. Small windows can lose information
  about the overall shape.
- `--free-anchor` for TORA clears the anchor mask, so even the largest
  sherd is allowed to move. It uses the same weights. This is an inference
  experiment for a missing reference frame. The weights were trained under
  particular anchoring conditions. Retain separate records for comparisons.
  For a direct comparison run the two fits separately.

### Estimate a starting point for TORA

A loose tray gives no known location for the largest piece relative to the
vessel centre. After predicting with GARF, try TORA with the same scan
inventory, seeds, review and window settings.

```sh
sherd-fit predict SCANS --units mm --method tora --python "$TORA_PYTHON" \
  --repo "$TORA_REPO" --checkpoint "$TORA_BASE" --out centred \
  --anchor-from rigid/flow.json --seed 17 --draws 3
sherd-fit assemble SCANS --units mm --out combined --audit-only \
  --flow rigid/flow.json --flow centred/flow.json
```

For each seed and window, estimate the centre of the sampled clay in
GARF's prediction. Express the displacement of the largest sample from
that centre in its independently rotated axes. TORA gets just this offset
in mm, converted to its working scale. Missing material or a wrong grouping
can bias the estimate. Omit `--free-anchor` when using this option.
The result records the source prediction hash and the offset for each
window. A TORA seed using this estimate counts with GARF as a single
vote for adding a contact. Use separate runs to compare with ordinary TORA.

## Review and export

Open `review.html` and choose **Model checks**. **Contacts** separates the
ordinary fit, added joins and pairs held for inspection. Look for a model
that saw both sherds together. A blank comparison means there is no shared
prediction. Use **3D** to compare the closest suggestion with the measured
fit while keeping the first piece still. **Hold view** keeps the same camera.
Choose **Neighbours** for a held pair to bring its attached sherds into
the same trial. Each side of the proposed join moves as one rigid object.
The gap is a signed separation across the break and the step measures
offset at the wall. Both are medians in mm. A narrow gap can occur along
a short, unrelated break. Check the wall line from more than one angle.

A link under each comparable movement opens the corresponding full model
run. Several windows can share a seed. The link matches the recorded relative
movement of the two sherds. Filter **Model runs** by group type when more
than one is available. In **Contacts**, **Review · repeated** means that
at least two starts of one model came near the fitted movement. The other
filters identify warnings and checks affected by open or folded scans.
These filters overlap. Repetition can still accompany an impossible fit.

Before publishing, Sherd Fit checks the original triangles of each trial
in its widest view, including attached neighbours. It looks for a point at
least 0.35 mm inside both solids. Open or inconsistently wound scans
cannot support that claim. A folded surface also lowers a hit to a
possible overlap. Small or unsampled clashes may go undetected.
The warning stays with the trial when switching to a pair-only view.
A warning can concern two sherds already in the same section. Such a warning
names the section. It can predate the trial. A withheld combined trial lists
the sherds that triggered the warning without exposing a layout for export.
The JSON records the layout, sherd IDs, witness coordinates and clearance
where available. The test does not move any scan. Full-detail export
checks the selected layout again, including only the pieces in that export.

**Model runs** lets you inspect every group and filter by method, seed and
piece. An isolated window never establishes that the pieces share a vessel.

A pair that would put another attached sherd through its neighbour is
summarised under **Set aside for overlap**. Such a position is excluded
from trials. Raw proposals remain available for diagnosis.

An extra trial can appear when one loose piece touches two or more
neighbours in a section. Consider up to six breaks, preferring the largest
consistent subset. Start independently from each selected break and fit the
others with the whole section fixed. Every pair of results must agree within
1 mm and 2°. Each pass must also satisfy the contact and collision checks.
The different starting positions may come from the same prediction. Agreement measures stability.
It cannot establish that the join is real. The piece stays out of the fit.

**Try together** compares the largest starting unit with a combined
trial. This option appears only when at least three separate units are
connected by measured contacts, each supported by at least two starts
of the same model. Base and adapted models cannot pool their votes.
The trial prefers a measured multi-contact seat, then more repeated and
longer break fits. The full movement of each attached section is fixed.
All unused repeated links must agree within 5 mm and 10° on the two
moving units. Check every link individually. Small differences can add
up over a chain.

The final check uses the original triangles across the whole trial.
Open pairs, overlap warnings, conflicting positions or a separation
decision hold it back. A folded scan can limit an otherwise clear
check. Only one connected component appears in each trial export.
The accepted fit and its ordinary exports remain unchanged.

Download a display GLB or OBJ in the viewer. To export original triangles,
use the number shown for the inspection layout in this particular report.

```sh
sherd-fit export SCANS --placements fit/placements.json --layout flow-seat-1 --out seat
sherd-fit export SCANS --placements fit/placements.json --layout flow-group-1 --out together
sherd-fit export SCANS --placements fit/placements.json --layout flow-pair-1 --out pair
sherd-fit export SCANS --placements fit/placements.json --layout flow-context-1 --out neighbours
sherd-fit export SCANS --placements fit/placements.json --layout flow-draw-1 --out prediction
```

Numbers start at 1 within each list. A seat shows a whole section with one
loose piece, a pair shows a held match, and a draw shows one model group
or window. A context uses the same number as its held pair and is
available when at least one other sherd is attached to either side. Each option requires an explicit selection. Predicted positions
can conflict with one another or a review decision. They never change the
saved assembly. The trial and ordinary exports both test the actual displayed
positions for possible overlaps. Keep the export receipt with the model.

To bookmark a view offline, append `#model-checks` or the layout key
to the report's filename. For example, `review.html#flow-group-1` opens
the first combined trial and `review.html#flow-seat-1` opens the first
multi-contact seat if available. The same shortcut works with pair,
context and draw numbers. Keep the bookmark with its original report.
Numbers are local to that report.
