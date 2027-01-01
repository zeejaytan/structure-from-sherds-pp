"""Portable inventory, rigid poses, contact evidence and review decisions."""

import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import ImageColor

from . import __version__
from .contact import FaceContact
from .engine import Decisions
from .geometry import inverse, move
from .render import CLAY, colour
from .validation import components


def dump(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8")


def decision_record(choices, tray, groups):
    positions = {c["id"]: c["pose_id"] for g in groups for c in g["contacts"]}
    kept = {k: positions[k] for k in sorted(choices.checked)
            if k in positions and choices.positions.get(k) == positions[k]}
    return dict(schema="sherd-fit/review-1", tray=tray, aside=sorted(choices.aside),
                apart=sorted(choices.apart), distinct=sorted(choices.distinct),
                checked=list(kept), positions=kept, notes=choices.notes)


def read_decisions(path):
    return read_review(path)[0]


def read_review(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if (not isinstance(data, dict) or data.get("schema") != "sherd-fit/review-1"
            or not isinstance(data.get("tray"), str) or len(data["tray"]) != 64):
        raise ValueError("expected a Sherd Fit review JSON from this tray")

    def strings(key):
        values = data.get(key, [])
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError(f"invalid list in review: {key}")
        return set(values)

    def pairs(key):
        values = data.get(key, [])
        if not isinstance(values, list) or not all(
                isinstance(v, list) and len(v) == 2 and all(isinstance(n, str) for n in v)
                for v in values):
            raise ValueError(f"invalid pairs in review: {key}")
        return {tuple(sorted(v)) for v in values}

    notes = data.get("notes", {})
    if not isinstance(notes, dict) or not all(isinstance(v, str) for v in notes.values()):
        raise ValueError("invalid notes in review")
    positions = data.get("positions", {})
    if not isinstance(positions, dict) or not all(isinstance(v, str) for v in positions.values()):
        raise ValueError("invalid checked positions in review")
    inventory = data.get("inventory", [])
    additions = data.get("allow_additions", False)
    if (not isinstance(inventory, list) or not all(isinstance(n, str) and n for n in inventory)
            or not isinstance(additions, bool) or (additions and not inventory)):
        raise ValueError("invalid earlier scan inventory in review")
    choices = Decisions(aside=strings("aside"), apart=pairs("apart"), distinct=pairs("distinct"),
                        tray=data["tray"], notes=notes, checked=strings("checked"),
                        positions=positions, inventory=tuple(inventory), allow_additions=additions)
    return choices, data.get("baseline")


def _palette(group):
    # Prefer hues far apart on sherds that touch, even on a large pot.
    rgb = np.array([ImageColor.getrgb("#" + c) for c in CLAY], dtype=float)
    distance = np.linalg.norm(rgb[:, None] - rgb[None, :], axis=2)
    adjacent = {i: set() for i in group.poses}
    for f in group.joins:
        adjacent[f.i].add(f.j)
        adjacent[f.j].add(f.i)
    assigned = {}
    used = np.zeros(len(CLAY))
    while len(assigned) < len(adjacent):
        options = [i for i in adjacent if i not in assigned]
        i = max(options, key=lambda k: (len(adjacent[k] & assigned.keys()), len(adjacent[k]), -k))
        near = [assigned[j] for j in adjacent[i] if j in assigned]
        merit = distance[:, near].min(axis=1) if near else np.zeros(len(CLAY))
        pick = int(np.argmax(merit - 26*used))
        assigned[i] = pick
        used[pick] += 1
    return {i: colour(k) for i, k in assigned.items()}


def _contact(group, f, ids):
    parts = list(components(group.poses, [g for g in group.joins if g is not f]))
    alternate = len(parts) == 1
    sizes = None if alternate else sorted(map(len, parts))
    solid = isinstance(f, FaceContact)
    kind = "footprint" if solid else max(
        (("relief", f.texture_score), ("profile", f.relief_score),
         ("outline", f.face_score*2.2), ("walls", min(f.wall_score, 12.))),
        key=lambda x: x[1])[0]
    reasons = []
    if not alternate:
        reasons.append("Only link")
    if solid:
        reasons.append("Inspect face contact")
    elif not f.independent:
        reasons.append("Check neighbours")
    if (f.roughness > .24 or (not solid and (abs(f.gap) > .35 or f.coverage < .83))):
        reasons.append("Uneven contact")
    a, b = sorted((ids[f.i], ids[f.j]))
    basis = f.frame @ group.poses[f.i][:3, :3].T
    offsets = f.offsets
    if ids[f.i] != a:
        basis[:2] *= -1
        offsets = -offsets[::-1]
    centre = move(group.poses[f.i], f.centre)
    if centre @ basis[2] < 0:
        basis[1:] *= -1
        offsets = -offsets[::-1]
    section = dict(basis=basis.tolist(), width_mm=f.thickness, offsets_mm=offsets.tolist())
    # Check marks are bound to one physical placement. A new display axis,
    # group ordering or rigid movement of both scans changes nothing.
    i, j = (f.i, f.j) if ids[f.i] == a else (f.j, f.i)
    relative = inverse(group.poses[i]) @ group.poses[j]
    signature = np.rint(relative[:3]*1.e7).astype("<i8").tobytes()
    return dict(id=a + "-" + b, a=a, b=b, centre_mm=centre.tolist(), section=section,
                pose_id=sha256(signature).hexdigest(),
                alternate=alternate, inspect=reasons, evidence=kind,
                smaller_side=sizes[0] if sizes else None, larger_side=sizes[-1] if sizes else None,
                length_mm=None if solid else round(f.length, 2),
                area_mm2=round(f.area, 2) if solid else None, signed_gap_mm=round(f.gap, 4),
                gap_spread_mm=round(f.roughness, 4), wall_step_mm=(
                    None if solid or f.wall_coverage == 0 else round(f.wall_step, 4)),
                coverage=None if solid else round(f.coverage, 4), core_hits=int(f.clash),
                thickness_delta_mm=None if solid else f.thickness_delta_mm,
                fracture_angle_deg=None if solid else f.fracture_angle_deg,
                shape_agreement=None if solid else round(f.agreement, 4),
                outline_overlap=round(f.overlap, 4) if not solid and f.overlap else None,
                relief_agreement=(round(f.fine_corr, 4)
                                  if not solid and f.scatter is not None else None))


def _unusual(contacts, fields, *, cycles=False):
    """Compare positive readings against the tray's own reference contacts."""
    rows = [c for c in contacts if c["evidence"] != "footprint"
            and all(c.get(k) is not None and np.isfinite(c[k]) and c[k] > 0 for k in fields)]
    sample = [c for c in rows if not cycles or c["alternate"]]
    result = dict(comparable=len(rows), minimum=20, flagged=[])
    if cycles:
        result["reference"] = len(sample)
    if len(sample) < result["minimum"]:
        return result
    ref = np.array([[c[k] for k in fields] for c in sample])
    typical = np.median(ref, axis=0)
    lower, upper = np.quantile(np.log(ref).sum(axis=1), [.25, .75])
    limit = float(upper + 1.5*(upper-lower))
    candidates = [c for c in rows if not c["alternate"]]
    readings = np.array([[c[k] for k in fields] for c in candidates]).reshape(-1, 2)
    high = (readings > typical).all(axis=1) & (np.log(readings).sum(axis=1) > limit)
    result.update({"median_"+k: float(m) for k, m in zip(fields, typical)})
    result.update(log_product_limit=limit, tested=sorted(c["id"] for c in candidates),
                  flagged=sorted(c["id"] for c, flag in zip(candidates, high) if flag))
    return result


def link_review(contacts):
    """Warn about sole links after assembly. Neither check changes a pose.

    Gap and step use all comparable contacts. For fracture angle and local
    thickness difference, use only contacts with another connection path
    to establish the reference. Retain separate reasons and eligibility.
    """
    contacts = list(contacts)
    review = _unusual(contacts, ("gap_spread_mm", "wall_step_mm"))
    if any("fracture_angle_deg" in c for c in contacts):
        shape = _unusual(contacts, ("thickness_delta_mm", "fracture_angle_deg"), cycles=True)
        review["shape"] = shape
        review["gap_flags"] = review["flagged"]
        review["gap_tested"] = review.get("tested", [])
        review["flagged"] = sorted(set(review["flagged"]).union(shape["flagged"]))
        if "tested" in shape:
            review["tested"] = sorted(set(review["gap_tested"]).union(shape["tested"]))
    return review


def manifest(result, title):
    order = result.accessions
    ids = {i: f"S{k:03}" for k, i in enumerate(order, 1)}
    pieces, groups = {}, []
    for i in order:
        p = result.pieces[i]
        state = "set aside" if p.name in result.decisions.aside else "loose"
        if state == "loose" and p.section_count < 8:
            state = "insufficient edge"
        pieces[i] = dict(id=ids[i], file=p.name, sha256=p.digest, vertices=p.vertices,
                         triangles=p.faces, area_mm2=p.area, thickness_mm=p.thickness,
                         edge_samples=p.section_count, status=state, group=None,
                         pose=None, colour=colour(i))
    for repeat in result.repeats:
        pieces[repeat.withheld].update(status="possible repeat", repeat_of=ids[repeat.retained],
                                       identical=repeat.identical,
                                       repeat_p95_mm=repeat.distance_p95,
                                       repeat_normal_p95_mm=repeat.normal_p95)
    for k, g in enumerate(result.groups, 1):
        name = f"A{k:02}"
        palette = _palette(g)
        for i, t in g.poses.items():
            pieces[i].update(status="placed", group=name, pose=t.tolist(), colour=palette[i])
        contacts = [_contact(g, f, ids) for f in g.joins]
        contacts.sort(key=lambda c: (-(c["smaller_side"] or 0), -len(c["inspect"]), c["id"]))
        groups.append(dict(id=name, members=sorted(ids[i] for i in g.poses), contacts=contacts,
                           models=[]))
    contacts = [c for g in groups for c in g["contacts"]]
    links = link_review(contacts)
    for c in contacts:
        if c["id"] in links.get("gap_flags", links["flagged"]):
            c["inspect"].append("Unusual gap and wall step")
        if c["id"] in links.get("shape", {}).get("flagged", []):
            c["inspect"].append("Unusual thickness difference and fracture angle")
    review = decision_record(result.decisions, result.tray_id, groups)
    review["inventory"] = [p["file"] for p in pieces.values()]
    previous = len(result.decisions.inventory)
    if 0 < previous < len(order):
        for i in order[previous:]:
            pieces[i]["added"] = True
    rejected = [dict(a=ids[row["i"]], b=ids[row["j"]],
                     **{key: v for key, v in row.items() if key not in ("i", "j")})
                for row in result.separations]
    extra = {}
    if getattr(result, 'flow', None) is not None:
        from .flow_assist import by_accession
        extra["flow"] = by_accession(result.flow, ids)
    return dict(schema="sherd-fit/tray-1", version=__version__, title=title, tray=result.tray_id,
                input_units=result.units, mm_per_unit=result.factor,
                convention="Column vectors. Multiply input xyz by mm_per_unit before applying "
                           "pose. Each assembly has its own Z-up display frame in mm. "
                           "Loose pieces have no pose. No missing surface is filled.",
                counts=result.counts, seconds={k: round(v, 3) for k, v in result.timings.items()},
                pieces=list(pieces.values()), groups=groups,
                separations=rejected, link_review=links, **extra,
                review=review, checks_reset=len(result.decisions.checked)-len(review["checked"]))


def _csv(path, keys, rows):
    def cell(v):
        if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + v
        return v
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(keys)
        for row in rows:
            writer.writerow([cell(row.get(k)) for k in keys])


def save_records(directory, data):
    dump(directory/"placements.json", data)
    if "flow" in data:
        audit = data["flow"]
        rows = (dict(a=p["a"], b=p["b"], state=p["state"], method=method, **v)
                for p in audit["contacts"] + audit["held"] for method, v in p["support"].items())
        _csv(directory/"flow.csv",
             ["a", "b", "state", "method", "seen", "near", "mm", "degrees"], rows)
    baseline = {p["id"]: [p["group"], p["pose"]] if p["group"] else None
                for p in data["pieces"]}
    dump(directory/"review.json", dict(data["review"], baseline=baseline))
    _csv(directory/"inventory.csv",
         ["id", "file", "status", "group", "repeat_of", "triangles", "area_mm2",
          "thickness_mm", "edge_samples", "colour", "sha256"], data["pieces"])
    _csv(directory/"joins.csv",
         ["group", "a", "b", "review", "alternate", "evidence", "length_mm", "signed_gap_mm",
          "gap_spread_mm", "wall_step_mm", "coverage", "core_hits", "shape_agreement",
          "relief_agreement", "outline_overlap", "area_mm2", "smaller_side", "larger_side",
          "centre_cut_mm", "centre_cut_samples", "thickness_delta_mm", "fracture_angle_deg"],
         (dict(c, group=g["id"], review=" / ".join(c["inspect"]))
          for g in data["groups"] for c in g["contacts"]))
