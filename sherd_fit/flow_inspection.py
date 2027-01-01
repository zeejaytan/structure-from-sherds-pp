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
    return dict(layout=key, tested=result["tested"], skipped=result["skipped"],
                minimum_mm=RADIUS, crossings=len(result["crossings"]),
                warnings=sorted(warnings, key=lambda row: (row["first"], row["second"])))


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
    total = sum(len(row["inspection"]["warnings"]) for row in rows)
    progress(f"Found {total} potential overlaps in trial positions")
