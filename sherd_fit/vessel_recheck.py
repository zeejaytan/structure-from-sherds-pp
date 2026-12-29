"""Challenge a map with unchanged geometry in a different enumeration order."""

from dataclasses import replace

import numpy as np

from .geometry import Mesh, angle, move
from .vessel import combine
from .vessel_layout import footprint_owners, footprint_samples
from .vessel_pair import focus_sections, share_guide
from .vessel_search import POSITION_RADIUS_MM, ReferenceIndex


REPEATS = 4
TOLERANCE_MM = POSITION_RADIUS_MM


def _reordered(tray, vessel, seed):
    # The guide face enumeration changes the sampling. Permute the training
    # draws as well, leaving the independent wall-check points untouched.
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(vessel.mesh.f))
    shuffled = replace(vessel, mesh=Mesh(vessel.mesh.v, vessel.mesh.f[order]),
                       flagged=vessel.flagged[order], normals=vessel.normals[order],
                       partition=vessel.partition.reorder(order) if vessel.partition else None)
    groups = [replace(g, train=g.train.take(rng.permutation(len(g.train)))) for g in tray.groups]
    return replace(tray, groups=groups), shuffled


def _positions(trial):
    return {k: trial["offers"][k][i]["pose"] for k, i in trial["selected"].items()}


def _displacement(group, first, second):
    """RMS of physical point displacement, including any change in orientation."""
    points = combine([p.test for p in group.parts]).points
    delta = move(np.asarray(first), points) - move(np.asarray(second), points)
    return (float(np.sqrt(np.mean(np.sum(delta**2, axis=1)))),
            float(np.sqrt(np.mean(delta[:, 2]**2))))


def size_shifts(groups, report):
    """Compare saved layouts to the preferred size without refitting.

    Give each wall sample the same weight as in the repeat check. Predict
    only the translation of the sample centre under a change of guide size.
    Never expand, align or rotate the reference arrangement of clay.
    """
    base = report["preferred"]
    trials, layouts = report["trials"], report["layouts"]
    first = layouts[base]
    sizes = {g.key: len(g.parts) for g in groups}
    clouds = {}
    for group in groups:
        if group.key in first:
            points = combine([p.test for p in group.parts]).points
            if not len(points):
                raise ValueError("a mapped section has no wall samples")
            clouds[group.key] = (points, move(np.asarray(first[group.key]), points))

    rows = []
    for i, (trial, poses) in enumerate(zip(trials, layouts, strict=True)):
        scale = trial["scale"]/trials[base]["scale"]
        common = sorted(first.keys() & poses.keys())
        missing = sorted(first.keys()-poses.keys())
        added = sorted(poses.keys()-first.keys())
        changed, readings = [], {}
        for key in common:
            a, b = np.asarray(first[key]), np.asarray(poses[key])
            points, start = clouds[key]
            delta = move(b, points) - start
            centre = start.mean(axis=0)
            rest = delta - (scale*centre-centre)
            raw_mm = float(np.sqrt(np.mean(np.sum(delta**2, axis=1))))
            shift_mm = float(np.sqrt(np.mean(np.sum(rest**2, axis=1))))
            relative = b[:3, :3] @ a[:3, :3].T
            rotation = 0. if np.array_equal(a, b) else float(angle(relative))
            readings[key] = dict(rms_mm=raw_mm, shift_mm=shift_mm,
                                 centre_shift_mm=float(np.linalg.norm(rest.mean(axis=0))),
                                 rotation_deg=rotation)
            if shift_mm > TOLERANCE_MM + 1.e-9:
                changed.append(key)
        shared_count = sum(sizes[k] for k in common)
        added_count = sum(sizes[k] for k in added)
        missing_count = sum(sizes[k] for k in missing)
        if (shared_count + added_count != trial["count"] or
                shared_count + missing_count != trials[base]["count"]):
            raise ValueError("inconsistent trial membership in size comparison")
        rows.append(dict(groups=readings, changed=changed, added=added, missing=missing,
                         shared_count=shared_count, changed_count=sum(sizes[k] for k in changed),
                         added_count=added_count, missing_count=missing_count,
                         comparable=i != base and trial["scale"] in report["comparable"]))
    return dict(baseline=base, radius_mm=TOLERANCE_MM, trials=rows)


def summarize(groups, original, repeats):
    baseline = _positions(original)
    readings = {}
    near = 0
    for group in groups:
        key = group.key
        shifts, vertical = [], []
        seen = sum(key in r["poses"] for r in repeats)
        if key in baseline:
            for r in repeats:
                other = r["poses"].get(key)
                move_mm, z_mm = _displacement(group, baseline[key], other) if other is not None else (None, None)
                shifts.append(move_mm)
                vertical.append(z_mm)
        returned = sum(x is not None and x <= TOLERANCE_MM for x in shifts)
        if key in baseline and returned == len(repeats):
            near += len(group.parts)
        readings[key] = dict(seen=seen, returned=returned, rms_mm=shifts, z_rms_mm=vertical)
    return dict(repeats=repeats, groups=readings, radius_mm=TOLERANCE_MM, consistent_count=near)


def recheck(tray, vessel, trials, report, workers, progress):
    """Re-run the whole pose search at up to two sizes. Do not tune the map."""
    from .mapping import compare_vessel

    indices = [report["preferred"]]
    if report["alternative"]:
        indices.append(report["alternative"]["preferred"])
    indices = [i for i in indices if trials[i]["count"]]
    if not indices:
        return {}
    sizes = [trials[i]["scale"] for i in indices]
    repeats = {i: [] for i in indices}
    focus = focus_sections(tray, report["turn_check"]["population"])
    offers = {i: [trials[i]["offers"]] for i in indices}
    for j in range(1, REPEATS+1):
        seed = 90110+j
        progress(f"Checking repeat placement {j}/{REPEATS} with the same geometry")
        shuffled, model = _reordered(tray, vessel, seed)
        runs = compare_vessel(shuffled, model, sizes, report["tolerance_mm"], workers, progress)
        for i, run in zip(indices, runs):
            if focus:
                offers[i].append({g.key: run["offers"][g.key] for g in focus})
            repeats[i].append(dict(seed=seed, count=run["count"], support=run["observed_support"],
                                   poses=_positions(run)))
    result = {str(i): summarize(tray.groups, trials[i], repeats[i]) for i in indices}
    if focus:
        progress("Checking two joined sections together across the repeated searches")
        index = ReferenceIndex(vessel)
        for i in indices:
            layouts = [_positions(trials[i])] + [r["poses"] for r in repeats[i]]
            result[str(i)]["pair"] = share_guide(focus, tray.meshes, offers[i], layouts, index,
                                                 trials[i]["scale"], report["tolerance_mm"])
    return result


def area_classes(owners, marked):
    """Classify guide samples across layouts. Every sample counts once.

    0 never covered, 1 intermittent, 2 covered each time by varying
    sherds, 3 covered each time by the same nearest sherd.
    """
    visits = np.count_nonzero(owners, axis=0)
    always = visits == len(owners)
    same = always & np.all(owners == owners[0], axis=0)
    classes = np.uint8(visits > 0) + np.uint8(always) + np.uint8(same)
    summary = dict(samples=len(marked), layouts=len(owners),
                   visits=np.bincount(visits, minlength=len(owners)+1).tolist(),
                   counts=np.bincount(classes, minlength=4).tolist(),
                   on_marked=np.bincount(classes[marked], minlength=4).tolist(),
                   first=int(np.count_nonzero(owners[0])))
    return summary, classes


def repeated_footprints(groups, vessel, report):
    """Remeasure on identical physical points, irrespective of face order.

    Only summaries enter the record. Return transient samples for the
    gallery. No point in this comparison can influence a placement.
    """
    if not report["stability"]:
        return None
    cloud, faces = footprint_samples(vessel)
    marked = vessel.flagged[faces]
    keys = [p.key for group in groups for p in group.parts]
    layers = {}
    for key, check in report["stability"].items():
        i = int(key)
        t = report["trials"][i]
        source = report if i == report["preferred"] else report["alternative"]
        if i != source["preferred"]:
            raise ValueError("the repeat sizes differ from the saved maps")
        first = {p["id"]: p["pose"] for p in source["sections"] if p["pose"] is not None}
        layouts = [first] + [r["poses"] for r in check["repeats"]]
        owners = np.stack([footprint_owners(cloud, t["scale"], groups, poses, report["tolerance_mm"])
                           for poses in layouts])
        summary, classes = area_classes(owners, marked)
        same = classes == 3
        who = np.bincount(owners[0, same], minlength=len(keys)+1)
        guessed = np.bincount(owners[0, same & marked], minlength=len(keys)+1)
        summary["nearest"] = {
            key: dict(points=int(who[j]), on_marked=int(guessed[j]))
            for j, key in enumerate(keys, 1) if who[j]
        }
        if summary["first"] != t["footprint"]["covered"] or len(cloud) != t["footprint"]["samples"]:
            raise ValueError("repeat comparison failed to reproduce the original guide footprint")
        check["surface"] = summary
        layers[key] = classes
    return cloud, layers
