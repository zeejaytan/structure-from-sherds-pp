"""A single bounded inspection copy for every saved position in a map.

The full-detail models and the numerical study are independent. Each sherd
has one centred display mesh in its section axes. Only rigid transforms
change between layouts. The guide alone has a size factor.
"""
import base64
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import io

import numpy as np

from .export3d import _mapped, _positions, _size_note
from .geometry import Mesh, move, checked_pose
from .layouts import choices, unresolved_flags
from .models import _TO_GLTF
from .portable import _reduce, _check, _glb, _viewer, GUIDE, LIMIT
from .reduction import triangle_budgets


def _display(task):
    key, mesh, budget = task
    display, quality = _reduce(mesh, budget)
    centre = (display.v.max(axis=0)+display.v.min(axis=0))/2
    return key, Mesh(display.v-centre, display.f), centre, quality


def _transform(pose, centre):
    """Map indexed GLB metres in the local frame to GLB metres on the guide."""
    t = checked_pose(pose, "section")
    r = _TO_GLTF @ t[:3, :3] @ _TO_GLTF.T
    offset = _TO_GLTF @ move(t, centre) / 1000.
    return np.column_stack((r, offset)).tolist()


def _layout(data, study, option, flags):
    placed = _mapped(data, study, option)
    names = [p["id"] for p in placed]
    if len(names) != option.count or len(names) != len(set(names)):
        raise ValueError("invalid 3D map selection")
    transforms, _ = _positions(study, option)
    review = [k for k in flags if set(k.split("-")) <= set(names)]
    text = ("One possible position on a hypothetical vessel. Gaps remain open. "
            "Agreement with a drawing cannot establish a join.")
    if review:
        text += " Check the unusual joins listed below."
    return dict(layout=asdict(option), description=option.description,
                meaning=text+_size_note(study, option), names=names,
                unchecked_links=review, poses=transforms)


def wall_moments(groups):
    """Enough to measure a rigid motion on the original wall-check points.

    For a displacement D x + t the mean squared distance equals
    |D mean + t|^2 + trace(D covariance D^T). Divide by N, not N-1.
    A scan with more samples contributes more, as in vessel_pair._relative.
    """
    out = {}
    for g in groups:
        points = np.vstack([p.test.points for p in g.parts])
        if not len(points):
            continue
        mean = points.mean(0)
        q = points-mean
        out[g.key] = dict(count=len(points), mean_mm=mean.tolist(),
                          covariance_mm2=(q.T @ q/len(points)).tolist())
    return out


def study_models(tray, vessel, record, signature, workers, progress):
    """Reuse one mesh per mapped scan, including the saved repeat searches."""
    selections = [o for o in choices(tray.record, record) if o.trial is not None]
    if not selections:
        return None
    progress("Preparing a rotatable copy of the saved layouts")
    flags = unresolved_flags(tray.record)
    layouts = [_layout(tray.record, record, option, flags) for option in selections]
    names = {k for layout in layouts for k in layout["names"]}
    scans = [p for p in tray.record["pieces"] if p["id"] in names]
    budgets = triangle_budgets([dict(id=k, area_mm2=tray.pieces[k]["area_mm2"])
                                for k in (p["id"] for p in scans)])
    tasks = [(k, tray.meshes[k], budget) for k, budget in budgets.items()]
    count = min(len(tasks), 4, workers)
    if count > 1:
        with ProcessPoolExecutor(count) as pool:
            parts = list(pool.map(_display, tasks))
    else:
        parts = list(map(_display, tasks))
    lookup = {p["id"]: p for p in scans}
    objects, centres, checks = [], {}, {}
    for k, mesh, centre, quality in parts:
        objects.append((k, mesh, lookup[k]["colour"], lookup[k]["group"]))
        centres[k] = centre
        checks[k] = quality
    for item in layouts:
        poses = item.pop("poses")
        item["transforms"] = {k: _transform(poses[lookup[k]["group"] or k], centres[k])
                              for k in item.pop("names")}

    meta = dict(description="Local display meshes", tray=record["tray"],
                placements_sha256=record["placements_sha256"],
                layout=dict(key="display", trial=None), meaning="Local geometry only.")
    guide, _ = _reduce(vessel.mesh, 25000)
    guide_entry = (GUIDE, guide, "#6f9caa", None)
    for include in (True, False):
        pack = objects+[guide_entry] if include else objects
        if sum(24*len(m.v)+6*len(m.f) for _, m, *_ in pack) > LIMIT:
            continue
        raw = _glb(pack, meta)
        if len(raw) <= LIMIT:
            _check(io.BytesIO(raw), pack, file_type="glb")
            break
    else:
        return dict(notice="The boundaries need more detail than the compact viewer can hold. "
                           "Use Export 3D on one layout instead.")
    inventory = [{k: p[k] for k in ("id", "file", "group", "status")} for p in tray.record["pieces"]]
    progress(f"Verified display meshes for {len(scans)} sherds across {len(layouts)} layouts")
    return dict(inventory=inventory, checks=checks, layouts=layouts, guide=include,
                wall_moments=wall_moments(tray.groups),
                study_sha256=signature, viewer=_viewer(),
                binary=base64.b64encode(raw).decode("ascii"))
