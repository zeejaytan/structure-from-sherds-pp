# Map a tray to a vessel guide

Sherd Fit 0.5 can ask whether surviving sections are consistent with a
suggested vessel form. It can show where a wall turns, how a lip differs
and which areas of a drawing have little support. Different vessels can
share the same curvature. A position on a guide cannot establish a join,
a single origin or the proportion of a pot that survives.

## Start with the joins

1. [Assemble and review the scans](sherd-fit.md). Keep the original folder
   and its `placements.json`. The map keeps each joined section rigid. A
   preview is sufficient, even if all the active pieces are loose.
2. Prepare a separate OBJ, PLY or STL model of the proposed vessel, ideally
   with both faces of the wall and the rim. Orient its height along Z for
   understandable views. Check the model units independently of the scan
   units. Keep the guide outside the scan folder.
3. In **Recent trays**, select the assembly and **Map to vessel…**.
   Browse to a model or choose **Already on Spartan** and paste its full
   path. A local choice sends that model and the saved assembly to Spartan.
   The existing scans on Spartan stay where they are.
4. Set the model units. Start with a measured range if you have one.
   **80–120%** tries five sizes. **60–160%** tries 21. You may enter your
   own comma-separated percentages between 25 and 400, with up to 21 sizes
   including 100. A 120% model has a 20% longer span and a 20% thicker
   wall. Every sherd keeps its original dimensions.
5. For a marked PLY, first keep **Ignore marked reconstruction during
   fitting** off. Try a second map with it on to see which proposals
   depend on what the model author filled in.
6. Choose **Compare on Spartan**. Use **Open vessel map** when the study
   finishes. You can compare another guide using the same saved tray.
7. For any model, [mark a feature to leave out of a new fit](#mark-a-feature-on-any-drawing)
   if you want to test a local change.

The wall distance defaults to 4 mm. A tighter tolerance can reject a good
section on a rough drawing. A wider one can accept unrelated surfaces.
The same positions are also checked at 2 mm. Start with a physically
defensible tolerance and keep it fixed across competing drawings.

## Inspect the evidence

- **Original size** opens the model at the dimensions you supplied.
  **Wall fit** gives preference to the simultaneous layout supported by
  the greatest amount of measured wall after weighting local disagreements.
  Flat areas can dominate this ranking.
- **Wall turns** compares those same layouts using changes in direction
  within a sherd or joined section. Look for areas where a floor starts to
  rise, a wall rolls over or a rim returns. The two buttons combine when
  the checks favour the same size. An absence of measurable turns can
  leave just the wall fit.
- **Compare sizes** shows every size tried. Open **Compare the scores at
  each size** to see which size the sections favour before having to
  share the surface. When this differs from the simultaneous layout,
  compare both drawings. A high score at the end of
  the tested range leaves size unresolved. Similar scores at several
  dimensions also deserve inspection. Check the scale bar as you switch.
- **Overlay** deliberately draws sherds through the guide. Inspect both
  layers separately, then choose a section or sherd to see alternative
  positions and a vertical cut through the actual triangles. The cut
  displays the scan in green and the model in grey or amber. One cut
  can miss an important feature. Use top, side, end and base views too.
  At comparison sizes a row opens detailed views at the wall-fit size.
- **Wall check** shows the visible subset of the measured wall points.
  Green points agree. Gold ones agree on a part marked as reconstructed.
  Red points fail the distance or direction check. Grey areas have no
  visible measurement. An outlined number flags a sherd with less than
  half its measured wall supported. A different handle, scoop, wall
  thickness or floor slope can explain such a difference.
- **Do the pieces stay in place?** in **Compare sizes** places the
  same view of the guide beside itself at a second size. The wall fit is
  on the left. Choose a section to see its visible sherd numbers. Use
  **Save comparison table** for the movement and rotation at all tested
  sizes, including sections absent from one of the two layouts. A half
  turn can move most of the clay to a different side of a round pot
  while leaving the fit against its walls nearly unchanged.
- **Repeat check** shows whether the same positions return in four more
  searches. Choose one section to follow its visible numbers on all maps.
  A turn in the correct direction can still slide along the wall or move
  to the opposite side of the vessel. These repeats change the order of
  the sampled points and triangle list. They use the same scans, guide
  and dimensions throughout. Each displacement also shows its Z component.
  With a Z-up guide, a large displacement and a small Z component can mean
  a section moved along the wall at a similar height. Neither confirms
  a physical join.
- **Can two sections fit together?** appears in Repeat check when at
  least two joined sections are eligible. Inspect the results within a
  single search and across different searches. Turn on **Wall check**
  and look at the weakest sherd on each side. These two sections are
  considered on their own. They can still clash with other pieces.
  The movement table here holds the first section fixed to show how
  far the second moved relative to it in the original layouts.
- **Where does clay keep returning?** marks points near measured wall in
  some or all five layouts. Switch off **Some layouts only** to isolate
  the points found every time. Green means the same sherd was closest
  each time. Orange means the nearest sherd changed. The percentages refer
  to both faces of the drawing. A blank patch may be missing from the
  scans, different on the vessel or beyond the current search.
  Select a numbered sherd below the key to follow its section in all five
  top views. Its count includes every sampled point where it remained
  closest throughout, including points on the underside.
- **Inspect separately** keeps an incompatible, competing or uncertain
  section available. A witnessed solid overlap or a suspected deeper
  clash on an incomplete scan puts the whole original group on hold.
  Its original positions stay available. An unreported overlap can
  still exist. Return to the original review before changing
  a join and make a new fit from the saved decisions.
- **Inspect measured tips** compares a distance between two surviving
  points with the full span of the drawing. In **Compare sizes**, switch
  between single sherds and proposed joins. The pictures show the two
  measured lines at a common scale. Give each tip an allowance to see
  whether a small discrepancy matters. **Too short** flags an exact
  drawing that cannot contain both tips at that size. **Open** leaves
  the question unresolved. A missing part of the drawing or an incorrect
  feature can explain a shortfall.
- **Could the scans fill this shape?** Compare the solid model to a
  deliberately generous volume for every active sherd, including loose
  and held pieces. A shortfall can exclude one exact size, thickness and
  shape if the scan outlines are complete. Passing the check leaves the
  question open. An open guide, a detected self-crossing on the guide or
  a flat scan can make it unavailable. **Scan assumption** tests the effect
  of missing areas on a scan. A number here must cover every part of the
  physical surface. Keep the default unless testing a specific assumption.

Treat every part of the model as a hypothesis. For a PLY with a binary
per-vertex property named `guessed`, amber marks faces with at least one
flagged vertex. The study separately reports the agreement that remains
when marked surfaces contribute no support. It holds the positions fixed.
The marked regions may be useful and unmarked regions may also be wrong.

### Turn the model and save selected sherds

Choose **Explore 3D** in a vessel study made with GLB enabled. It opens
the current nonempty layout. The menu lists all saved nonempty sizes
and repeat searches. Outside comparison mode a change restores all pieces in the selected
layout. A **locked camera** preserves the physical scale, viewing
direction, centre and pan. Uncheck it to fit each arrangement to the
screen. This differs from the paired pictures in **Compare sizes**,
where the drawing stays the same size on screen.

The hypothetical guide is optional. With it visible, the download
includes a separate object named `Reference_guide`. **Save GLB** and
**Save OBJ** include only the visible objects. Use **Export 3D** on
the original result for the original triangles. Downloaded display
copies identify the placement and vessel study by SHA-256. A shortcut
such as `review.html#3d-map` opens the wall fit. Replace `map` with an
available [layout key](sherd-fit.md#export-a-3d-model) for another view.

If Firefox blocks a save inside a 0.7.0 study, open that study in a
Chromium browser or use **Export 3D** in the desktop client. Studies
created from 0.7.1 handle the download in the main page. Existing
self-contained reports keep their original viewer.

The map stores one compact copy of each scan needed by any of these
layouts. Only the drawing changes size. The browser rebuilds vertex
coordinates and normals from the stored meshes on each change of
layout to avoid accumulating rounding error. Source scans and full
models stay in their original folders. If protected edges prevent
compact storage, the report offers the sherds alone or directs the
reader to **Export 3D**. Empty layouts remain accessible on the map.

### Hold one section still

Open **Explore 3D** and check **Compare**. Choose the solid arrangement
under **Saved layout** and the second arrangement under **Outline**.
Blue outlines show the same sherds in that second arrangement. Only
sherds present in both can have movement readings. Expand **How to read
the movement** to see which IDs appear in just one layout.

With **Guide axes**, displacement includes the effect of resizing the
drawing. Pick a section under **Hold still** to register the two layouts
on that section. This answers a different question. With one section
in hand, how far would you have to move a second one to go from one
proposal to the other? A shared turn of the whole assembly then gives
zero relative movement. This can happen even when the assembly switches
to the opposite side of a symmetrical drawing.

Select another section in the blue list to see just the two sections.
Select the row again to restore the whole layout. **Fit** includes the
visible comparison outlines. If a chosen anchor is missing, the viewer
uses the guide axes and identifies the missing section. The preference
returns when the anchor is available again. The outline, alignment and
camera are for inspection only. Downloads always use the active saved
positions, including the guide at its selected size when enabled.

For a direct link use `review.html#3d-<layout>?against=<other>&hold=A01`.
Use any two available layout keys. Append `&show=A01,A03` to start with
those sections visible.

The active and comparison poses of section $k$ are $A_k$ and $B_k$,
from section millimetres to guide millimetres. For anchor $a$, apply
$H=B_a A_a^{-1}$ to the active layout. Without an anchor $H=I$.
If the top three rows of $HA_k-B_k$ are $[D\mid t]$, a point $x$
moves by $Dx+t$. The number beside the section is the root mean square
distance over its independent wall-check points.

$$
 d = \sqrt{\lVert D\mu+t\rVert^2 + \operatorname{tr}(D C D^\top)}.
$$

The saved point mean $\mu$ and covariance $C$ use all these samples
with divisor $N$. This gives the same value as transforming all the
points, without estimating movement from simplified display meshes.
The angle comes from the rotation of $HA_k B_k^{-1}$. Both quantities
compare alternative placements. Neither tests the physical join.

### Mark a feature on any drawing

Use this when a lip, handle or floor may differ from the actual vessel,
including on a guide without author markings.

1. Run the ordinary map first. In its offline review choose **Edit guide areas**.
2. Drag across the uncertain feature. The first rectangle passes through
   the whole guide. Use **Side** or **End** to limit its depth. Changing
   views preserves the hidden dimension. Check all three projections.
   The boxes can cross both walls. A flat model may offer only one view.
3. For keyboard entry choose **Add area**, then enter the lower and upper
   limits in millimetres measured from the low edge of each guide axis at
   its supplied size. The box scales with the drawing. Use up to twelve
   boxes. Overlapping selections count once. **Undo** steps back through
   changes. Closing the tab loses unsaved changes.
4. From 0.5.6, choose a saved layout under **Hold layout at**. Watch
   which matches fall inside the boxes. Red points represent those
   matches on either face of the drawing, including points hidden behind
   the near wall. Open **Check individual sherds** to see the figures,
   isolate a sherd or **Save check as CSV**. **Withhold amber too** tests
   the union with the author's reconstruction in this preview only.
5. **Save areas** downloads a small JSON file. In **Recent trays** select
   the original map, choose **Map to vessel…**, then **Load areas…**.
   Use the same model file and units. A different scan assembly can use
   the same selection with that drawing. The selection is bound to the
   guide file by its SHA-256 digest. **Clear areas** omits the selection
   from the next run. **Ignore marked reconstruction** is independent.
6. Open the new map beside the original in **Compare maps**. Compare
   the same sizes. Violet marks surface left out of fitting in the new
   pictures and cuts. Check the fraction of the surface still available.
   A box entirely inside an empty vessel cannot remove a feature. A
   selection leaving no usable guide will give an error.

The preview holds every sherd still and uses the contacts already
credited to the saved layout at that size. Alternative proposals viewed
on their own do not enter it. For sherd `i`, let `Nᵢ` count all tested
wall points, `Hᵢ` count passes, and `Dᵢ` count passes whose credited guide
point lies in the selected union. Its retained fraction is
`fᵢ = (Hᵢ − Dᵢ) / Nᵢ`. Apply the usual section rule to these fractions.
A sherd can remain in a section with a low individual reading.
Exclusions already applied in this map cannot be restored interactively.
To start again, open the original map made with the entire drawing.

To keep the offline file small, each credited projection uses three
unsigned 16-bit coordinates in the original guide bounds. For an axis
of length `L` at the chosen size the rounding distance is at most
`L / 131070`. The check tests the lower and upper possible losses for
points that close to a box edge. If the decision differs it reports
a range. The CSV gives both counts and the boxes as fractions of the
guide bounds. It records only the saved point correspondences.
The closest point can change when a cut exposes an edge. A new search
can also move the entire section. Neither the preview nor the search
establishes a physical join.

The editor overlays rectangular limits on the complete drawing. The next
run intersects the actual triangles with those volumes. For each boundary
triangle, split its polygon at the six planes of the box in succession.
Retain the outside fragments and exclude the final interior polygon.
The algorithm uses the plane-by-plane method of I. E. Sutherland and
G. W. Hodgman, [Reentrant polygon clipping](https://doi.org/10.1145/360767.360802).
Check the sum of the fragment areas against each original triangle.
The cut surfaces inherit the original normal and amber mark. Clipping
adds no closing wall. Fitting, final distance checks, turn checks and
repeated searches all use the retained surface. A nearby retained edge
can still agree within the chosen distance. Sampling changes when a region
is excluded, so compare several searches before interpreting a shift.

The full drawing is used for volume, tip spans and footprint. OBJ and
GLB keep the original guide triangles and their original materials. They
do not contain the violet overlay. The selection is in
`vessel.json → reference → regions`. Each box holds low and high XYZ
coordinates as fractions of the unscaled guide bounds. `region_share`
counts the union of your selected surfaces. `fit_share` also accounts
for amber exclusion when requested. These values appear in `sizes.csv`
as `region_fraction` and `guide_fraction_available_for_fit`.

Both `sherd-fit map` and `scripts/remote/tray_client.py` accept
`--regions guide-areas.json` alongside the usual model and units.
Add `--ignore-marked` to omit both user-selected areas and author
reconstruction on a marked PLY.

### Search again without marked features

**Ignore marked reconstruction during fitting** (command line
`--ignore-marked`) requires a PLY with the binary `guessed` vertex field
and some surface of each kind. A triangle touching any marked vertex
receives zero sampling weight. Both point-pair proposals and refinement
use only unmarked triangles. The final distance check only projects onto
unmarked faces. The same rule applies to wall turns and repeat searches.
Both faces of every measured sherd still count in the denominator.
Positions are free to change. This asks a different question from removing
credit after a fit, where a reconstructed wall can still steer the search.

The full guide sets the centre and dimensions. It remains visible in
amber and grey, including in cuts and model exports. The footprint and
conditional material comparison describe that whole drawing. A sherd
near the edge of an omitted area can still agree with a neighbouring
unmarked triangle within tolerance. A reduction in support can simply
reflect how little of the guide remains available. Keep the marked
and unmarked runs together for review.

### Compare two saved maps

Select a completed map in **Recent trays** and choose **Compare maps**.
The selected map and up to three recent, distinct guides open locally.
The client skips missing or changed neighbouring reviews. If the selected
file differs from its receipt the comparison stops.
Only studies with the same tray, saved placements and wall distance can
appear together. **Hide maps** filters the list to make the original
assembly easy to find. **Joins** returns to its review when the original
receipt is present. If a map is marked **Earlier**, run **Map to vessel…**
again to include the surface crossing checks.

In the comparison, use **Add maps…** or drop another vessel study’s
`review.html` into the browser. You can also open the [empty comparison
viewer](../sherd_fit/review/compare_maps.html) locally from this checkout.
It reads saved data and raster images. It never executes an imported
page or needs a network connection. Extra files are held in the tab
until you reload or choose **Start over**.

Each side has its own guide and size controls. The two images use the same
physical scale by default, even if the original renders had different
resolutions or had to zoom out to show clay extending past the guide.
When you start with one drawing, once in each search mode and with
matching units, both sides open at 100%. This keeps dimensions fixed
while you inspect the effect of excluding marked areas.
**Closest height on B** picks the tested Z span closest to A, so set both
guides upright. It leaves any height difference visible. The views share
a camera direction. They do not register axes, rims or bases to one another.

Select a sherd number or a group below the views. A group on both drawings
can be in two very different places. At sizes with repeat checks the tables
show how much the section moved across the measured wall points. The Z
component is part of that distance. Read each table against its own
starting position. A blank placement can still appear in a repeat search.
The section list includes pieces that neither layout could place.
Return to the individual map to inspect cross-sections and alternatives.

When both studies have the same material limits, **Scan assumption** applies
one condition to both. Try the largest surface gap that you can defend
from inspection. The volume test leaves the selected sizes and positions
unchanged. If either study lacks a comparable set of distances, the viewer
returns to the full enclosures where available. A guide without the
self-crossing check or without a usable solid volume shows **Unavailable**.

To save a portable comparison, give the offline utility the original maps
and a new HTML path. The Windows button keeps a local copy under
`artifacts/sherd-fit-comparisons/`. The file includes the basic views,
section membership and readings. Each original map remains separate.

```sh
python -m sherd_fit.compare_maps first/review.html second/review.html --out both.html
```

### Reading the numbers

**Observed wall supported** uses the measured wall of all active, distinct
scans as its denominator, including sections left off the map. **Guide
footprint** counts each sampled model location at most once, across both
wall faces. An open patch can result from missing material, an unplaced
section, an inaccurate drawing or a search that missed a better position.
It cannot be converted into a percentage of missing pottery. Volume is a
separate check. Uniform scaling by a factor of two multiplies model volume
by eight. Real vessel thickness can change independently of span.

Look first for an independently measured dimension, join or diagnostic
feature that rules out a competing placement. If the two checks disagree,
retain both readings and the original open assembly. A single tray can
contain material from more than one vessel.

## Commands

On Windows, supply the saved scan folder on Spartan, the original local
placement record and one reference. A reference on this computer needs
`--reference-local`. The guide and scans have separate unit settings.

```powershell
python scripts/remote/tray_client.py /path/to/scans --units mm --placements first-fit/placements.json --reference /path/to/guide.ply --reference-units cm --sizes 85,90,95,100,105
```

On a compute node with [Sherd Fit installed](sherd-fit.md), use a new
result directory. The input scan scale is read from the placement file.

```sh
sherd-fit map SCANS --placements first-fit/placements.json \
  --reference drawings/guide.ply --reference-units cm \
  --sizes 85,90,95,100,105 --tolerance-mm 4 --workers 8 --out study
```

Use `--quality quick`, `standard` or `fine` for the rendered views.
`--no-glb` retains the OBJ and material files. The program checks the
inventory and hashes, refuses a reference identical to a scan, preserves
the source files and refuses to reuse an output directory.

## Check actual position errors on a generated tray

On a compute node, from the repository root, choose two new directories.

```sh
python -m hpc.analysis.vessel_control generated-surfaces control-results --workers 8
```

This exercise gives the mapper 40 independently moved pieces of a synthetic
oval tray. Eight cells and the central area are missing. It supplies correct
relative positions within seven sections of 29 pieces and leaves 11 loose.
It tests the guide stage. Use a separate blind assembly to test join finding.
Both centimetre guides start at five sixths of the simulated dimensions.
One fills a dip in the lip. The correct nominal scale is 120%.

Compare the known positions with the returned layouts in the pictures.
The two drawings and five search orders share the same 40 pieces. Look at
`cases.csv` for the sizes favoured by each ranking and the number returned
within 2, 4 and 8 mm. In `errors.csv` compare the selected pose with the
closest eligible option. The latter can conflict with a neighbour. It uses
the hidden answer for evaluation only. The denominator includes every
unplaced piece. A repeating position can still be wrong.

For a point x in homogeneous coordinates, integrate the squared
displacement between its chosen and true rigid maps over its triangle.
If the three vertex displacements are d₁, d₂ and d₃, the triangle mean is

    (‖d₁‖² + ‖d₂‖² + ‖d₃‖² + ‖d₁ + d₂ + d₃‖²) / 12.

Average these means by triangle area, then take the square root. No
alignment of the returned layout to the answer is allowed. This weights
surface uniformly even where mesh vertices are clustered.
`known.json` and `verification.json` retain the transforms and surface
moments for checking the figures. Keep generated geometry out of git.

## What is saved

| File | Contents |
| --- | --- |
| `review.html` | Self-contained, offline views and tables. Each frame is a rendered projection. |
| `placements.json` | Byte-for-byte copy of the input assembly, suitable for another comparison. |
| `vessel.json` | Guide hash, unit conversions, scores for all sizes, local alternatives, transforms, repeat checks, measured spans, vertex indices and positions for each detailed study. |
| `map.csv` | One row per input file at the wall-fit size. Blank distances indicate no position in this layout. |
| `turns.csv` | Equivalent rows when wall turns favours a different size. |
| `sizes.csv` | Tested dimensions, support, footprint, volume, diagnostics, solver status and volume checks at each scan margin. The tip checks use no allowance in this file. The separate wall score and continuous turn score appear alongside the simultaneous score and turn fraction. Blank checks are unavailable. Fractions run from zero to one. |
| `models/Guide.obj` | Separate hypothetical vessel at the wall-fit size, with MTL. |
| `models/Surviving.obj`, `models/Surviving.glb` | Only the sherds placed at that size. Omitted for an empty layout. |
| `models/Study.glb` | Guide and scans as distinct objects. Hide the guide to inspect gaps. |
| `turns/models/` | A second set of exports if the two rankings differ. |

The Windows client downloads the report and tables. Choose **Export 3D…**
for the existing paths or [create an inspection model](sherd-fit.md#export-a-3d-model)
from a selected layout. A repeat search uses its own saved poses. Missing
pieces stay missing. Include the reference only when you want an optional
overlay, which starts hidden in the viewer. OBJ coordinates are millimetres with Z up.
GLB uses metres with Y up. Scan colours distinguish pieces. No replacement
clay or connecting triangles are generated.

## How the comparison works

The method uses the distinction between a proposed form and surviving
evidence explored in [work on expert priors for archaeological vessel
reconstruction](https://www.sciencedirect.com/science/article/pii/S0097849312001707).
The oriented point-pair descriptor follows the geometry described by
[Drost and colleagues](https://campar.in.tum.de/pub/drost2010CVPR/drost2010CVPR.pdf#page=3).
The search, thresholds and checks here are specific to Sherd Fit.

### One reference frame and rigid movement

Convert the guide to millimetres and centre its bounding box at $c$.
A guide point $q$ at trial size $s$ becomes $s(q-c)$. A sherd vertex
$p_i$ in millimetres becomes $T_g T_i p_i$ in homogeneous coordinates.
$T_i$ is its stored placement in the joined section and $T_g$ the
section's rigid placement on the guide. A loose sherd uses identity for
$T_i$. Every section uses the same $s$. Only the guide changes size.

[Wall sampling](../sherd_fit/vessel.py) finds paired faces around the
material core, attempting to exclude fractures. A fresh area sample is
kept for measurement. A section needs at least 32 points per sherd in both
sets. The measured set is used for ranking, so it is not an independent
validation dataset.

[Pose search](../sherd_fit/vessel_search.py) describes two points and
their normals by separation and three angles. For $u=(y-x)/\|y-x\|$ the
angles are between $u$ and each normal and between the two normals.
Scale changes only the separation term. Compatible pairs provide rigid
starts. Robust point-to-plane refinement uses a direction penalty, with a
point-to-point term during the coarse stage. On up to nine finalists, a
last pass uses up to 1,450 training points for 16 steps at a bandwidth of
at most 1 mm. Lower damping allows small movements along a gently curved
wall. Each step is limited to 2 mm and 0.08 radians. Retain a previously
passing position if the fine pass disqualifies it. With equal eligibility,
retain the earlier one if its quality exceeds the new quality by more
than 0.06. Keep all refined options for the layout solver. A small shift can
avoid a clash. In 0.5.2, two positions within 8 mm of one another count as
one for the alternative display and ambiguity check. Compare movement of
the same measured points as in the repeat check. Compare to the actual
selection directly since two positions can both be close to a third yet
far from each other. The wall distance used for reporting stays as chosen.

For reporting, the search uses the closest triangle among those identified
by the three closest reference samples. The distance is an upper bound
on the nearest surface distance. A point passes when the distance is
at most $t$ mm and its surface direction is within 35° of the model.
For wall distance $d$ and direction cosine $a$ the soft agreement is

$$
m = \frac{\max(0,a)^2}{1 + (d/t)^2}.
$$

Let $A_g$ be measured wall area, $H_g$ the area-weighted fraction passing,
$M_g$ the area-weighted mean of $m$ and $L_g$ the lowest member's passing
fraction. A section must have $H_g \ge 2/3$, with a strict majority of
its sherds passing at least half their samples. The other members travel
with the section and are flagged. The wall-fit objective is

$$
Q=\frac{\sum_{g\ \mathrm{placed}} A_g(0.40 M_g+0.40 H_g+0.20 L_g)}
{\sum_{g\ \mathrm{active}} A_g}.
$$

The [layout step](../sherd_fit/vessel_layout.py) uses
[SciPy's mixed-integer solver](https://docs.scipy.org/doc/scipy-1.15.2/reference/generated/scipy.optimize.milp.html)
to choose at most one pose per section. Material cores screen competing
positions. Each sampled core point initially claims a radius of 30% of its
local wall thickness. Cap the radius at the distance to the nearest scan
triangle, including fracture faces. This prevents the radius extending
past a recorded break. A core point on an open mesh is still an estimate.
The [surface check](../sherd_fit/vessel_surface.py) rejects
proper edge-through-triangle crossings between different sections, even
on an open scan. For closed scans it also looks for a shared interior.
The solver adds conflicts and retries. After twelve passes it can keep a
checked subset (`filtered`). The limited-time solve may report a feasible
or greedy solution. Even an optimal solve covers only the candidates
supplied. Empty space has no cost.

The separate wall score uses the same denominator as Q. Replace the chosen
quality in each section by the highest eligible quality from that section
or zero if it has no proposal or is held. Several sections can claim the
same place. This bounds the simultaneous score from above for these offers.
A difference between the two scores can reflect competing proposals,
clearance checks or limits of the search. Look at both when comparing sizes.
Particularly on a broad floor, extra room can favour a larger drawing.

A small crossing inside a previously joined section is recorded separately,
since two scans can interpenetrate slightly at a proposed physical join.
On closed scans a point at least 0.35 mm from both surfaces, with absolute
winding numbers within 0.001 of one, triggers a hold. A detected self-crossing
on either scan makes this a suspected clash.
For an open or inconsistently wound scan, a proper crossing plus a sample
at least 0.35 mm from both surfaces with absolute winding numbers within
0.005 of one triggers a suspected-clash hold. The latter cannot establish
a solid volume. Neither test certifies clearance. Tangent, coplanar and
degenerate contacts can escape the crossing test. The fitter never moves
an individual sherd inside its saved section to make a clash disappear.

### Distinguishing a turn from a flat patch

For each section, [the direction check](../sherd_fit/vessel_turns.py)
draws 65,536 point pairs weighted by measured area. Retain pairs at least
20 mm apart with $|n_i\cdot n_j| < \cos(70^\circ)$. This removes opposing
faces of an ordinary flat wall. If both ends agreed with one plane within
35°, their unsigned normal separation could be at most 70°.

For each section let $B_g$ count retained pairs and $C_g$ count those
with both ends supported. The reported fraction is
$\sum_g A_g C_g/\sum_g A_g B_g$. Empty and withheld sections contribute
no supported pairs. When there are no qualifying pairs the fraction is
undefined. The comparison also checks both ends at 2 mm and both ends
away from reconstructed faces.

From 0.5.1, **Wall turns** ranks sizes by a continuous score. In the
numerator above replace each passing pair’s unit weight by the smaller
of its two soft agreements $m$. A failing pair still contributes zero.
All other weights and the denominator stay the same. This gives closer
agreement on both sides of a turn more weight when many pairs pass at
several sizes. The fraction in the table retains the original binary
count. Earlier reports ranked sizes using that fraction alone.
Repeating a placement on the wrong size or the opposite wall is possible.
This is an exploratory diagnostic. Edges,
damaged surfaces and incorrectly joined sections can also produce turns.

In **Which sections carry this reading?**, the first percentage for a
section is its share of the total turn weight, $A_g B_g/\sum_h A_h B_h$.
The second is its contribution to the result, $A_g C_g/\sum_h A_h B_h$.
Only sections with at least one measured turn appear. The sum of the
first percentages for mapped sections sets a ceiling for the current
selection. A very low reading can arise because a large section carrying
many turns had to be left off the drawing. Check that section separately
before concluding that its wall has a different form.

### A distance that survives turning a sherd

[Span check](../sherd_fit/vessel_span.py) works before considering any
positions on the guide. It uses all referenced vertices of each active
scan. It repeats the measurement on each unheld joined section using
the original rigid transforms. It never measures between two separate
groups. The two options compare a single sherd with the strongest
distance including the proposed joins. A section set aside for possible
overlap contributes its individual pieces only.

Let $D$ be the distance between two measured tips and $G$ an upper bound
on the greatest distance between any two points in the complete drawing
at its original size. A slide or rotation preserves $D$. If the tips
each have an allowance $e$ and the drawing is scaled uniformly by $s$,
a necessary condition for both tips to fall inside the drawing is

$
s G \geq \max(0, D-2e).
$

For a mesh of triangles the diameter is attained at vertices. For a fixed
second point, distance to a convex combination of three vertices is at
most the greatest distance to a vertex. Apply this to both triangles.
The same bound holds throughout their convex enclosure.

The algorithm keeps a measured pair as a lower bound. For each pair of
axis-aligned boxes it takes the greatest possible coordinate differences
and computes the length of that diagonal. A sphere enclosing all vertices
also bounds the diameter. The smaller upper bound determines the next
pair of boxes to split. Small pairs use direct distances. At most 4,096
pairs are visited per measurement. If an unresolved box pair could still
beat the measured distance, its ceiling stays in the reported upper bound.
The smaller measured distance on the scans and larger upper bound on the
drawing make a shortfall conservative, subject to input quality.

This is a distance through space. A view from above can show a shorter
line. Each illustration turns the measured line into the image plane and
uses the same display scale for both views. The marks identify scan tips,
which may be on broken edges. Check for stray scan surfaces before
trusting them. The pictures do not establish their locations on a rim.

When a valid solid drawing has volume $V$ and the active inventory has
a conditional volume ceiling $U$, filling that exact shell would also
require $s \le (U/V)^{1/3}$. A vessel with missing material may exceed
this upper limit. The span condition still applies if those particular
tips survive. A different handle, a different shape, a mistaken join or a
mixed inventory can invalidate either interpretation. The two checks
leave positions and rankings unchanged.

### A necessary volume check

The [inventory check](../sherd_fit/vessel_clay.py) takes each distinct
active scan once, even if the layout could not place it. Its smallest
convex enclosure covers all its triangles. It also fills hollows and the
empty space across a curve. Use the volume reported by
[SciPy’s convex hull calculation](https://docs.scipy.org/doc/scipy-1.15.2/reference/generated/scipy.spatial.ConvexHull.html)
on the original vertices without perturbation. If a hull cannot be measured
the comparison stays blank. For hulls $C_i$ the generous total is

$$
U = \sum_i \operatorname{Vol}(C_i).
$$

For a closed and consistently oriented guide, integrate the signed volumes
of tetrahedra from a common origin to each oriented triangle $(a,b,c)$.
A valid solid includes the clay between its inner and outer surfaces.
The capacity of the vessel is irrelevant.

$$
V(s) = s^3 \left|\sum_{(a,b,c)} \frac{a\cdot(b\times c)}{6}\right|.
$$

If the whole physical sherd lies inside each scan hull, its volume
cannot exceed that hull's volume. When $V(s)>U$ beyond numerical roundoff,
the available shapes cannot fill that exact guide. This assumes a valid
solid, correct units and scans covering the full sherd extents. Holes,
unscanned edges, a self-intersecting guide or changed wall thickness can
invalidate the interpretation. The ordinary triangle integral on open
scans is only a rough diagnostic. Neither number changes the search.
The check never estimates a missing percentage.

### If the scan missed a surface

The optional [band calculation](../sherd_fit/vessel_bounds.py) makes a
different assumption. Every point on the real boundary, including both
faces and the fractures, must lie within $d$ mm of a scan triangle. This is
a one-way condition. Extra measured material can increase the allowance.
An open mesh does not prevent this calculation, but a hole can violate its
assumption. The selected margin is independent of the fitting tolerance.

Take one of the three principal directions of the distinct scan vertices.
Divide the span, extended at each end by $d$, into 128 bands. For a band
$[a,b]$, clip the scan triangles to $[a-d,b+d]$. This requires the points
where edges cross either clipping plane as well as the vertices inside.
Project perpendicular to the chosen direction and take the convex hull
$P$. The projection of every real boundary point in the original band must
lie within $d$ of $P$. Any interior point in the band is between two
boundary points on a line parallel to the cutting planes. The padded
polygon contains the whole projected line segment by convexity.

For area $A$ and perimeter $L$ the area of the expanded hull is
$A+dL+\pi d^2$. Each straight edge contributes a strip and the rounded
corners together form a disc. See [Lotz and Tropp, Figure 2.1](https://tropp.caltech.edu/reports/LT20-Sharp-Phase-TR.pdf#page=4)
and the area and perimeter conventions in [SciPy ConvexHull](https://docs.scipy.org/doc/scipy-1.15.2/reference/generated/scipy.spatial.ConvexHull.html).
For degenerate projections use a padded bounding rectangle. Empty
projections contribute zero. The resulting upper limit is

$$
U(d)=\sum_i\min_{k\in\{1,2,3\}}\sum_j (b_j-a_j)
\big(A_{ijk}+d L_{ijk}+\pi d^2\big).
$$

The inner sum is over nonempty bands $j$ of sherd $i$ along direction $k$.
Each orientation gives a valid enclosure under the same assumption. The
smallest is the tightest. Band boundaries shift as $d$ changes, so apply
any tighter upper limit from a larger tested margin to smaller margins
as well. This preserves a nondecreasing upper limit. The app offers
0, 0.1, 0.25, 0.5, 0.75, 1, 1.5 and 2 mm. Zero assumes the real boundary
is on the scan. None is selected by default.

A proper crossing within an otherwise closed guide suppresses the volume
comparison. The test uses a floating point search and confirms a candidate
by strict determinant signs after scaling the stored vertex coordinates
to integers. The same check on closed scans qualifies local winding
warnings. A missed crossing, a coplanar intersection or a disconnected
shell with wrong orientation can still invalidate a solid interpretation.
The full scan hulls and band limits use geometry without signed volume.

### Ambiguity and stability

A nearby score from a spatially distinct compatible alternative, within
0.06 of the chosen section score or higher, triggers a local ambiguity
flag. This happens before checking whether a neighbour occupies that
alternative. The view shows up to three positions at each detailed size.

[Four repeats](../sherd_fit/vessel_recheck.py) permute the guide triangle
order and training samples, keeping the physical geometry and the wall
measurement points fixed. If the same section reappears, compare its
corresponding sample points in the guide frame. The displacement is
$\sqrt{\sum_i\|T'_g x_i-T_g x_i\|^2/N}$. The 8 mm radius follows the
pose separation used in the search. The separate Z value uses the same
formula restricted to the third coordinate. The threshold is a display
convention. Missing sections do not count as returns. These checks measure search stability
and can expose multiple equivalent solutions on a symmetric guide.

The repeat map fixes the original 75,000 area-weighted points on the
entire drawing, including marked faces even in an unmarked-only search.
For each saved layout it locates the closest sampled sherd wall to each
scaled point. It records the sherd only if the gap is within the selected
tolerance and the normals agree within 35°. Otherwise the point has no
match. It checks the first count against the saved guide footprint.
Every point goes into one category, regardless of how many nearby sherds
there are. The coloured overlays show the visible side only. A sherd can
slide across a point without leaving it uncovered. These counts cannot
establish its position or the proportion of the original vessel missing.

### Sensitivity to the size of the drawing

For each section mapped at the preferred wall fit size $s_0$ and at
another size $s_i$, use the same held-out points as the repeat check.
Let $a_j$ and $b_j$ be the two positions in mm of wall point $j$,
measured from the centre of the respective guides. The measured movement
is the root mean square length of $b_j-a_j$. If the section simply
follows the enlargement of the drawing at its sample centre, its expected
translation is $u=(s_i/s_0-1)\bar a$. The residual movement is

$$d = \sqrt{\frac{1}{N}\sum_{j=1}^{N}\|b_j-a_j-u\|^2}.$$

This removes a centre translation only. No measured sherd is scaled.
A rotation about that centre still contributes to $d$. The separate
angle is the principal rotation of $R_i R_0^T$ in degrees, between 0
and 180. Use the existing 8 mm placement radius as an inspection cue.
One section contributes all its members to a count. A missing section
has no displacement reading. There is no further alignment to the
preferred layout and no change to ranking or eligibility.

The comparison highlights a move when another layout reaches 95% of the
leading wall fit objective and $d$ exceeds the radius. Other sizes remain
available for inspection. The pictures use the same camera and the same
screen size for the guide. Compare physical dimensions with **Compare
maps**. `size_shifts` in `vessel.json` holds the per-section readings.
The last columns of `sizes.csv` give counts of sherds and the largest
changes. New main-layout exports carry the largest qualifying warning
in their description. Repeat exports represent separate searches.

### Two sections on the same guide

The [pair comparison](../sherd_fit/vessel_pair.py) works at the detailed
sizes, one size at a time. It chooses two eligible joined sections outside
the overlap holds. Rank them by their contributions to the denominator
of the wall-turn test, measured wall area times the number of qualifying
turn pairs. Break ties by larger wall area then section ID. If no turns
can be measured, this picks the two largest eligible joined sections.

Collect eligible placements from the first search and four repeats.
Reapply the wall test using the original guide sample index for all five,
including the original setting for marked reconstruction. Collapse only
identical rigid transforms. Each retains all the searches that proposed
it. A combination that any single search offered goes in the first column.
Only combinations requiring different searches go in the second.

Within each column compare every combination by the lowest member support,
then the weaker section's support, then the sum of section scores. In
descending order, test for competing claims on the same volume and then
for surface conflicts. Stop at the first acceptable pair or after 64
surface tests per column. The review distinguishes a limited search from
an exhausted list. Even exhausting the list leaves unexplored positions.
A close neighbour can still be a different placement. The comparison
checks coexistence only. It never inserts a join, moves the exported
model or counts either proposal as a repeat.

For the unmodified layouts containing both sections, let $A_i$ and $B_i$
map their measured points into the guide frame. Hold A fixed by computing
$Q_i=A_i^{-1}B_i$. With $j$ the first layout containing both, the displayed
distance is $\sqrt{\sum_x \|Q_i x-Q_j x\|^2/N}$ on the $N$ measured wall
points of B. Applying the same rigid motion to both leaves this distance
unchanged. A small value still cannot prove that the two sections touch.
