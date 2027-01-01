# Sherd Fit

Take a tray of scanned pottery to separate, reviewable groups. The fit uses
physical surface shape. Decoration, catalogue labels and expected forms have
no vote. A group can be a single joined pair, part of a pot or an entire
vessel. A tray may yield no safe joins.

## Optional flow matching in 0.9

For a new tray, select **Model checks** next to **Assemble tray**. Start
with review only to compare learned proposals with the ordinary fit. Use
**Base, worn and MOCA** for both versions of GARF and TORA and a grouping
suggestion. This uses the host's model installation. The resulting report
lets you inspect pairs in 3D and export trials separately. A local contact
that collides with another attached piece is set aside.

[Generate suggestions with GARF, TORA or MOCA](sherd-fit-flow.md) in a
separate environment. Keep the ordinary fit as a control. The scan-only
workflow requires none of these models.

## Export a 3D model

**Explore 3D** inside a new vessel study opens a rotatable display copy.
Use **Saved layout** to compare any mapped size or repeat search. With
**Lock camera** checked, the next layout keeps the same direction and
millimetres per pixel. Choose **Fit** if the clay extends off screen. Each
change of layout normally starts with all the sherds mapped there. Choose a section
or individual sherds and use **Save GLB** or **Save OBJ**. The optional
guide starts hidden. Turning it on includes the drawing as a separate
object in your download. These files are for inspection.

Choose **Compare** to see another layout as blue outlines. **Hold still**
lets you compare the positions of the other sherds relative to one
section. Choose a row in the movement list to isolate that section
and the selected one. In comparison mode the viewer follows this selection
between layouts. A missing sherd stays absent from that layout and its
download. Choose **Restore all** to return to the entire active model.
[How relative movement is measured](vessel-study.md#hold-one-section-still)
also explains why changing the view never moves a sherd in the export.
When comparing several guide studies, look for the percentage followed
by eight characters of the study fingerprint in the download name.
Use the full SHA-256 in the GLB metadata or OBJ comments to identify
the original study.

### Check possible overlaps

Export **Sections laid apart** or an individual section and open the
3D model. If **Inspect possible overlaps** appears, expand it and choose
a pair. The ring follows the point to check as you rotate the model,
even through a wall. Choose **Include neighbours** where available to
see one shortest path through the proposed joins. **Show pair** returns
to the two sherds. **Return to the full model** brings back the full
arrangement. The two highlighted sherds match the blue and orange
outlines. Saving while a pair is isolated includes those two pieces only.
GLB keeps their original identification colours.

The cut uses the original triangles at the saved poses. The dashed
lines in **Nearest surfaces** run from the same point to the two nearest
surfaces. Each number is a distance in millimetres. They do not measure
how far to move the pieces. **Quarter turn** rotates the cutting plane
90 degrees about the first line. The second nearest point can then lie
outside the cut. Missing parts of a surface stay open.

Every pair in the same displayed section is checked, even without a direct
join. The screen looks for a point at least 0.35 mm from both surfaces
with winding close to one in magnitude on each scan. On open scans it
also requires a crossing. Small crossings alone are counted separately.
Holes and folded surfaces can mislead this test. Check the clay before
changing the assembly. A missed overlap is possible. No drawing or
rerun of the fit is needed.

### Save a model from the desktop

In **Recent trays**, select an assembly or a vessel map and choose
**Export 3D…**. Select the saved arrangement. To inspect the original drawing
as well, check **Also make a copy with the hypothetical guide**. Choose
**Create 3D model on Spartan**. This submits one export and preserves the fit.

If an unchecked join looks unusual, **Separate unchecked unusual joins**
makes a second arrangement available from the assembly. A sherd that loses
its only connection gets its own space. Use the saved checks in the assembly
you select. A check in a separate review file takes effect after a new run,
and only where the position of one sherd against the other is unchanged.

When the two checks give different lists and there are gap warnings, choose
**Separate gap warnings** (`--layout separate-gap`) to leave joins flagged
only for thickness and break angle in place. This is useful when wear could
explain a difference in thickness. The viewer identifies which pairs remain
together. **Separate unchecked unusual joins** includes both tests.

Open the new **3D model** row. **Open 3D model** shows the rotatable copy
and its download options. **Save GLB…** saves the measured pieces alone as
a light display file. **Copy full model path** locates the full-detail
models on Spartan. **Source** returns to the original result.

In the viewer, turn on **Sherd labels** to identify visible pieces. Labels
move as you rotate. Small or hidden pieces may have no room for a label.
Select a piece to isolate or hide it. Under **Choose sections and sherds**,
tick any combination of sections and individual scans. **Restore all**
returns the full set. Save GLB or OBJ writes just the selected objects.
These controls change the copy you save and leave the study untouched.

For a shortcut, open `review.html#show=A01,S015&labels=1` with your own
section or sherd numbers. This shows their union. Append `&guide=1` for
a model that already includes a guide. If a requested ID is absent,
the viewer opens the full model so you can inspect its inventory.

From the command line, export a saved layout without another fit. The full
models use one object per sherd. Empty areas stay open.

```sh
sherd-fit export SCANS --placements fit/placements.json --layout sections --out separate
sherd-fit export SCANS --placements fit/placements.json --layout A01 --out first-section
sherd-fit export SCANS --placements fit/placements.json --layout separate-flags --out inspect
sherd-fit export SCANS --placements study/placements.json --vessel study/vessel.json --layout map --out mapped
```

- **sections** spaces the proposed assemblies apart on a display surface.
  Its spacing is arbitrary. Each section only translates, and the offsets
  in `export.json` undo the display spacing. **A01** keeps its saved frame.
- **separate-flags** withholds unchecked links marked **Unusual fit**.
  Every member of the original sections remains visible, including newly
  isolated sherds. A name such as **A01.2** identifies a part of A01.
  The original assembly and its check marks remain intact.
- **map** uses the positions in the main map. **turns** selects the separate
  wall-turn result if available. **size-N** selects another saved size by
  its one-based row number. **repeat-N-M** selects search M at size N,
  with M starting at 2. Only saved, nonempty layouts can be exported.
- On a vessel layout, use `--reference path/to/guide.ply` to include the
  exact guide as a separate object. The recorded scale applies only to the
  guide. The object named `Reference_guide` represents the hypothesis.
- Full-detail GLB files in `models/` use metres with Y up. Their OBJ and
  matching MTL files use millimetres with Z up. `Surviving` contains only
  measured sherds. `Study.glb` also contains the optional translucent guide.
- Open `review.html` to inspect and save a lighter copy. The GLB retains
  identification colours. The viewer's OBJ has separate uncoloured objects.
  Orbiting the camera does not change saved positions. The optional guide
  starts hidden. Turn it on to include it in a download. The GLB asset's
  `extras` and the OBJ comments identify the source placement record by
  SHA-256. A mapped layout also identifies the study. Use `--full-only`
  to skip display copies entirely.

A preview simplifies each scan independently using [plane quadrics](https://www.cs.cmu.edu/~garland/quadrics/quadrics.html).
Its overlay is a simplified copy of the whole drawing. Use the map report
for marked regions and individual fit readings. The full models retain all
triangles and are read back to verify membership and position. See the
[glTF conventions](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)
for units and axes. The JSON receipt records file hashes, omitted scans,
all exported transforms and sampled surface differences in both directions.

## Before you start

- Use a **single folder** of OBJ, PLY or STL triangle meshes, one sherd per
  file. Subfolders and hidden files are ignored. Remove mounting putty,
  turntables, duplicate captures and other foreign surfaces from the input
  set. Preserve the original scans.
- Include the inner and outer walls **and the actual broken faces**. Photographs,
  point clouds, a single skin or a hand-drawn outline do not contain the
  information this fitter uses. Use consistent face winding. Do not cap or
  smooth the breaks. Keep the best available surface detail.
- Confirm one scale across the tray with a known measurement. Use `mm`, `cm`,
  `m` or `in`. Reorienting the scans is unnecessary. The dimensions and
  wall estimates in the report are useful checks on scale.
- Give scans stable filenames that map back to the physical pieces.
  An inventory number such as S028 belongs to this tray. Use **Save for
  a larger tray** to keep the numbering when another batch arrives.

## Run from the Windows workspace

Double-click [Sherd Fit.cmd](../scripts/remote/Sherd%20Fit.cmd).
The window uses the existing Windows Python and Tk installation.

For a first look, choose **Example trays** if available. Pick a vessel
in the preview and choose **Open this assembly**. The examples are local
review files. Opening one does not submit a job or transfer any scans.

1. Choose **On Spartan** for an existing scan directory or **This computer**
   to browse a local folder. The latter asks you to check the file count
   and amount of data before copying the meshes to Spartan.
2. Check **Scan units**. Name the tray if useful. The level of detail changes
   the views but leaves the fitted positions alone. Leave **Preview only**
   unchecked to keep full 3D files.
3. Choose **Assemble tray**. The job number is saved in **Recent trays**.
   After submission you can close the window and use **Resume job** later.
   The client checks the downloaded files against the job's recorded hashes.
4. Use **Open review** to inspect the fit. **Folder** opens the local report
   and the tables. **Export 3D…** creates a new model from saved positions,
   including those in a preview. It also provides the existing full model
   path if available.
5. To change the fit, save your review in the browser, select that tray in
   the window and choose **Revise**. Choose the JSON you saved. Check the
   settings and start a new job. The earlier result stays available.

## Compare a vessel guide

Select a completed tray in **Recent trays** and choose **Map to vessel…**.
Supply one separate OBJ, PLY or STL file and its own length units. Sherd Fit
tests model sizes, keeps the original joins fixed and leaves unmatched
regions open. Inspect changes of wall direction, alternative placements
and the repeat check before interpreting a layout. In **Compare sizes**,
**Do the pieces stay in place?** compares the position of each section at
two sizes with the drawing held at the same size on screen. **Compare maps** opens
saved layouts side by side at one physical scale, including empty areas.

[Read the vessel study guide](vessel-study.md) for commands, the map
controls, assumptions and the separate measured and hypothetical models.

## Use the Windows command line

With Spartan connected, start from the `structure-from-sherds-pp` checkout.
For an existing scan folder on Spartan, enter its full path. For a folder
on this computer, `--local` explicitly transfers just the top-level meshes
to a new private input folder on Spartan. Other files and subfolders stay
on the laptop. The command reports the input path and the job number.

```powershell
python scripts/remote/tray_client.py /path/to/scans --units mm --title "Tray 14"
python scripts/remote/tray_client.py "D:\Tray 14" --local --units mm --title "Tray 14"
```

Use the displayed Spartan input path for a revised fit. Add `--review`
and the path of the saved JSON on the laptop. To recover full-size models
without fitting, supply `--placements` with the placement record instead.
For a review without retaining models use `--preview`. The small results
land in `artifacts/sherd-fit/<run>/`. The model and input paths are in
`spartan.json`. Reconnect to a job after a network interruption by running
`python scripts/remote/tray_client.py --resume "artifacts/sherd-fit/<run>"`.

This launcher uses the existing `ssh spartan` profile, Git and the workspace
PowerShell monitor. It submits the checked-out, pushed revision, using an
eight-CPU job. When working on a ticket, supply its `--ticket` path. Normal
operator runs get unique named entries in the Spartan run registry.

## Run on a compute machine

Use Python 3.10 or later. The tested dependencies in `requirements-fit.txt`
are for Python 3.10. From this repository, install once in a dedicated environment.

```sh
python -m pip install -r requirements-fit.txt .
sherd-fit assemble /path/to/scans --units mm --title "Tray 14" --out first-fit --workers 8
```

The same command works as `python -m sherd_fit assemble ...` from the source
tree with the dependencies installed. Use a new output folder outside the
scan folder for every attempt. Increase `--workers` only within your allocation.
`--quality quick`, `standard` (default) or `fine` changes the number and
resolution of inspection views. It has no effect on which joins pass.
`--no-glb` skips the second 3D format. An interrupted export leaves a directory
marked `.incomplete-`. Only a finished result gets the requested folder name.

## Inspect a result

Open **review.html** in a recent browser. It is self-contained. No internet
connection, installation or account is required for review.

1. Start with **Assemblies**. Click a coloured sherd to find its file. Turn the
   view, look from both ends and check the scale bar. Colours repeat and serve
   only to distinguish neighbours. The upright direction is a display guess.
   If two well-supported curved walls would be joined by a single contact
   that gives them incompatible centre lines, the report keeps the two
   groups separate and names the two sherds. It can also set a section
   apart when a single join places it well outside the surrounding wall
   at the same height. Inspect any handles or spouts in these cases.
   Small sections and irregular shapes often lack enough information.
2. Inspect **Priority** joins first. Select a row to focus the two sherds.
   A single link may hold a whole section to the rest. Check the count
   of sherds that depend on that link. A second route through
   the neighbours provides additional evidence. Both routes can still be wrong.
   Choose **Inspect section** to see that pair alone from both sides. Move
   the dashed line along the join with the cut buttons. The coloured outlines
   show where the actual scan triangles intersect the chosen plane, in mm.
   **Tightest** and **Widest** highlight the least and most space between the
   outlines in this cut. Look for a step at the lip or a gap that opens up
   towards one end of the join.
   Zoom the plot and choose two points on the outlines to measure their
   straight-line distance in this slice. Add the reading to the join note
   before moving to another cut. A reading depends on the points you choose.
   The arrows step through the assembly's joins. A missing outline may
   mean the plane has run off the sherd.
3. Compare the contour, wall thickness, alignment, surface detail and any
   decoration on the actual scans. The contact length is estimated from
   samples. For broad broken faces the report gives an estimated area in
   square millimetres instead. A negative signed separation indicates local overlap. Variation
   describes uneven separation along the sampled break. The wall step
   estimates offset between adjacent wall surfaces. None is a probability.
4. Check **All sherds**, including the unplaced filter. A possible repeat is
   kept out so that one physical sherd cannot silently fill two positions.
   Verify the two files before marking them as distinct. A loose piece may
   lack its neighbour, carry too little detail or have a missed fit.
5. **Mark checked** and notes record observations. **Keep apart** prevents
   those two scans sharing any assembly on the next run. **Set aside** retains
   a scan in the inventory and excludes it from fitting. Use **My review** to
   undo decisions and **Save review** to download them before closing. Reopen
   that JSON in the same report to resume. A changed decision takes effect
   in the geometry only after a new run.
6. For work with the physical pieces, open **Bench sheet** from the sheet
   icon above the assembly or from **My review**. Choose one assembly,
   unplaced scans or the whole tray. Select a filename or a neighbouring
   ID to return to the view. **Print / Save PDF** includes the current notes
   and marks. Keep the saved review JSON for further work.

```sh
sherd-fit assemble /path/to/scans --units mm --review saved-review.json --out revised --workers 8
```

Keep the same files, names and units. The review is tied to their fingerprint.
Check marks follow a pair only while its relative position stays the same.
A revised placement clears the check. **My review** keeps the notes, even
when the join has gone. Select an ID there to return to a current join or sherd.

### Check a large tray

Open **Joins** to compare every assembly in one table. Select **Most space**
to put the largest gaps first or **Least space** to see the largest overlaps.
Each column compares the median at each cut along a join. Select the
number to see the exact cut. Use the arrows to work down that list, even
across different vessels. Close the cut to return to the table. Select
the two sherd numbers to see their position on the vessel.

Search by assembly, filename or sherd number. Two numbers separated by
a space find a specific pair. Filter by **Only link** to see joins holding
two sections together. On a wider screen, select **Support** to put the
largest dependent sections first. **Missing readings** finds joins where
at least one cut had insufficient evidence. Select the count to see why.

**Unusual fit** helps decide which of the sole links to examine first.
Compare the two walls and several cuts, checking for erosion or an
incomplete scan. A worn join can trigger this warning. A wrong join
can also escape it, including one with a second path. The warning never
splits a section, moves a sherd or changes a check mark.

Two checks run independently. Each needs at least 20 reference contacts
with positive, finite readings. Contacts measured by footprint alone are
excluded. Either check can flag a sole link.

- **Gap and wall step** compares gap variation and wall step in mm with
  all comparable contacts on this tray.
- **Thickness and break angle** compares against contacts that have
  another path through the assembly. At a station with both finished
  surfaces present, add the two signed offsets along the outward normals.
  Translation across the thickness largely cancels because the normals
  oppose each other. The median absolute sum over at least six stations
  gives a local thickness discrepancy in mm. At five depths along the
  break, measure the angle in degrees between one smoothed face normal
  and the reverse of the other. Use the median with at least 15 valid
  readings covering at least 80% of the sample positions.

For either pair of readings *x*, *y*, set *s* = ln(*x*) + ln(*y*).
Calculate Q1 and Q3 by linear interpolation on the reference scores.
Both readings must exceed their respective reference medians and
*s* > Q3 + 1.5 × (Q3 − Q1). This rule helps plan an inspection.
A different mixture of material can change the result. It cannot
identify the vessel a sherd came from.

In `placements.json`, `link_review` lists the union of tested and flagged
IDs, with the original gap thresholds, `gap_tested`, `gap_flags` and a
separate `shape` record for thickness and angle. An unavailable check
has no thresholds. Older assemblies retain their original warnings.
`joins.csv` includes the reasons and both new measurements. In the saved
cut table, `unusual_fit` is blank for untested contacts.

**Save cut table** exports the filtered list, one row per cut. The
offset is measured along the break from its centre. For each cut, the
table gives the sample count, median, least and greatest signed distance
between the outlines, all distances in millimetres. It leaves all three
distances blank when fewer than six lines are usable. Keep the JSON
review for your notes and decisions. The cut table is available in
reports with these measurements.

### How to read a cut

The cross-section tests eleven parallel lines across the middle half of
the estimated wall thickness. At each height it checks the nearest edge of
each sherd within 5 mm of the proposed contact. If an edge is missing or
faces away, the line has no reading. The median requires six or more paired
readings. The central cut appears in `joins.csv` as `centre_cut_mm` with
its count in `centre_cut_samples`. Older reviews may have only a manual ruler.

A negative value indicates that the outlines overlap along that line.
Open scans, worn edges and a sloping fracture complicate interpretation.
Compare the individual cuts with **Signed separation**, which samples
the whole contact in the direction of the local surface normals. Neither
measurement can show that two entire sherds clear one another. Reported
decimal places do not establish the precision of the scanner.

## Add sherds to an earlier tray

1. In the existing report, open **My review** and choose **Save for a
   larger tray**. This downloads `extend-….json`. **Save review** still
   limits the file to the current tray.
2. Put the additional scans and all the originals in one input folder.
   Keep each original file unchanged, including its name. A re-export
   can change a file even if it looks the same. Use the same units.
3. Select the larger folder in the launcher, choose **Use saved review**
   and select the extension file. From the command line use `--review`
   with that file. The fitter checks the previous scans, appends the new
   numbers and searches the whole tray again. It keeps the notes and
   decisions. It can change the groups and their numbers.
4. Open **Compare fits**. Look for sherds that are no longer placed and
   for previously loose pieces that now fit. In **All sherds** choose
   **New scans** to see only the additions. Use the latest report for
   the next extension.

This option is available from version 0.4. For earlier reports, apply
the saved review once to the unchanged folder using the current version
before extending it. If an original scan is missing, renamed or changed,
start a separate tray. A tray number is local to that series of fits.

## Compare two fits

When you use a review saved in Sherd Fit 0.3 or later, open **Compare fits**
in the revised report. Each pair of views holds the largest shared sherd
still at the same magnification. Change the viewing angle to look behind
the vessel or down through its rim. Orange picks out pieces in the earlier
group only, green those in the current group only. Select a sherd ID to
see its current status.

One assembly can split into several. Two assemblies can also join.
The comparison follows the sherds they share, even if the assembly
numbers change. Movement is the largest shift of a shared scan vertex
relative to the fixed sherd. Whole-group turns disappear from this measure.
The earlier poses are used only to draw this comparison after the solver
has finished. Older review files still apply decisions without these views.

## Take the result into a 3D viewer

Open a file in `models/` on the processing machine. Each assembly has an
independent frame. Its individual objects are named by scan ID. Keep OBJ
beside MTL for colour. OBJ uses millimetres and Z up. GLB uses metres and
Y up. Original textures are not exported. All original referenced vertices
and triangles are checked on readback. Where sherds are missing, the holes
stay open. No geometry is exported for unplaced pieces.

- `inventory.csv` maps IDs to files, measured surface area, approximate wall
  thickness, status, assembly and file hash.
- `joins.csv` holds the contact measurements and reasons to inspect.
- `placements.json` records the exact movements and the file fingerprint.
  For a point in an original mesh, multiply xyz by `mm_per_unit`, then
  multiply the homogeneous column vector by its 4 × 4 `pose`. Loose pieces
  have a null pose.
- `review.json` captures the decisions supplied when the result was made.
  New edits in the browser go in a separate downloaded file.
- `preview.png` shows the first group or a loose sherd in the Windows tray list.

Retain the original scans and placement record to rebuild the models later
without repeating the search.

```sh
sherd-fit rebuild /path/to/scans --placements first-fit/placements.json --out recovered
```

## Limits

Treat a fit as a proposal. A coherent exterior can conceal a wrong join.
Worn or nearly straight breaks, very thin walls, missing neighbours, scans
without both sides, repeated captures and similar vessels are especially
difficult. A method that leaves a gap can also miss a real contact. The tool
cannot establish that all original clay is present or that it is safe to
bond physical material.

See the [tray trials and independent fit checks](notes/2026-12-16-mixed-tray.md)
for the size of the errors, the limits of the reference poses, the examples
and how to reproduce their models.
