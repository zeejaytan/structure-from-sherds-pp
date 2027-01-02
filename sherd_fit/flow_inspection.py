"""Show the original-triangle overlap test before exporting a provisional fit."""

from concurrent.futures import ProcessPoolExecutor

from .flow_export import inspection_layout
from .inspection import _check
from .layouts import choices
from .mapping import section_screen
from .models import _load
from .overlap import RADIUS


def _summary(source, factor, task, measurements):
    """The same accession order and positions as the exported inspection model."""
    key, placed = task
    items = [(p["id"], key, _load(source, p, factor), measurements[p["id"]]["closed"])
             for p in placed]
    result = section_screen(items, measurements)
    warnings = []
    for hit in result["found"] + result["suspected"]:
        a, b = hit["first"], hit["second"]
        warnings.append(dict(first=a, second=b, status=hit["status"],
                             point_mm=hit["point"],
                             clearance_mm=hit.get("radius_mm", hit.get("clearance_mm"))))
    folded = [p["id"] for p in placed if measurements[p["id"]].get("self_crossing_mm") is not None]
    return dict(layout=key, folded=folded, tested=result["tested"], skipped=result["skipped"],
                minimum_mm=RADIUS, crossings=len(result["crossings"]),
                warnings=sorted(warnings, key=lambda row: (row["first"], row["second"])))


def _combined(source, data, measurements, progress):
    """Assemble a reversible trial and recheck all pairs, including remote neighbours."""
    import numpy as np
    from .flow_groups import TrialGraph

    audit = data["flow"]
    graph = TrialGraph(data)
    factor, cache = data["mm_per_unit"], {}
    combined, held = [], []

    def samples(members):
        for i in members:
            if i not in cache:
                p = dict(graph.pieces[i], pose=graph.original[i])
                cache[i] = _load(source, p, factor).sample(256, seed=104729)[0]
        return np.vstack([cache[i] for i in members])

    for row, poses, reason in graph.candidates(samples):
        evidence = {}
        if poses is not None:
            key = f"flow-group-{len(combined)+1}"
            placed = [dict(graph.pieces[i], pose=poses[i].tolist()) for i in row["members"]]
            progress(f"Checking a combined trial of {len(placed)} sherds")
            test = _summary(source, factor, (key, placed), measurements)
            if test["warnings"] or test["skipped"]:
                reason = "overlap" if test["warnings"] else "open"
                # A rejected trial has no layout or exportable transforms. Keep the
                # offending sherds visible without borrowing the next trial's key.
                evidence["inspection"] = {k: v for k, v in test.items() if k != "layout"}
            else:
                row.update(poses={p["id"]: p["pose"] for p in placed}, inspection=test)
                combined.append(row)
        if reason:
            held.append(dict(members=row["members"], reason=reason, checks=row.get("checks", []),
                             **evidence))
    audit["combinations"] = combined
    audit["combination_holds"] = held


def inspect_trials(source, data, workers, progress):
    """Inspect the widest view of each trial. Raw predictions are never assemblies."""
    audit = data["flow"]
    if not (audit["held"] or audit["seats"]):
        return
    options = {o.key: o for o in choices(data, include_flow=True)}
    tasks, rows = [], []
    for kind, items in (("seat", audit["seats"]), ("pair", audit["held"])):
        for n, row in enumerate(items, 1):
            option = options[f"flow-{kind}-{n}"]
            if kind == "pair":
                option = options.get(f"flow-context-{n}", option)
            placed, _ = inspection_layout(data, option)
            tasks.append((option.key, placed))
            rows.append(row)
    progress(f"Checking {len(tasks)} trial positions against original triangles")
    factor = data["mm_per_unit"]
    files = {p["id"]: (source / p["file"], factor) for _, placed in tasks for p in placed}
    # Mesh closure and self-crossing do not change under a rigid movement.
    if workers > 1 and len(files) > 1:
        with ProcessPoolExecutor(min(workers, len(files))) as pool:
            measurements = dict(zip(files, pool.map(_check, files.values())))
    else:
        measurements = dict(zip(files, map(_check, files.values())))
    for task, row in zip(tasks, rows):
        row["inspection"] = _summary(source, factor, task, measurements)
    if len(audit["held"]) >= 2:
        _combined(source, data, measurements, progress)
    total = sum(len(row["inspection"]["warnings"]) for row in rows)
    progress(f"Found {total} potential overlaps in trial positions")
