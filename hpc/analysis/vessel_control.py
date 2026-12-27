"""Known-position check of the vessel mapper on an incomplete synthetic tray.

Run on a compute node with two new output directories. See docs/vessel-study.md.
Only relative joins reach the mapper. No archaeological mesh is used.
"""

import argparse
import csv
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation
import trimesh

from sherd_fit.geometry import Mesh, angle, checked_pose, inverse, move, rigid, unit
from sherd_fit.intake import digest
from sherd_fit.mapping import compare_vessel, prepare_tray, report_record
from sherd_fit.render import camera, colour, font, render
from sherd_fit.vessel import read_vessel
from sherd_fit.vessel_layout import compatible
from sherd_fit.vessel_recheck import _reordered, summarize

SIZES = (100, 110, 120, 130, 140)
INTENDED = 120
ORDERS = (None, 90111, 90112, 90113, 90114)
BANDS = ("floor", "bend", "rim")
# (azimuth sector, height band). Adjacent members share a rigid frame.
JOINED = (
    ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (2, 0), (2, 1)),
    ((4, 0), (4, 1), (4, 2), (5, 1), (5, 2)),
    ((7, 0), (7, 1), (7, 2), (8, 2)),
    ((10, 1), (10, 2), (11, 1), (11, 2)),
    ((13, 0), (13, 1), (13, 2)),
    ((5, 0), (6, 0), (6, 1)),
    ((14, 0), (15, 0)),
)
MISSING = {(2, 2), (3, 0), (6, 2), (8, 0), (9, 1), (11, 0), (12, 1), (15, 2)}


def middle(t, a, altered):
    """Continuous oval floor, bend and wall with a local depression at the lip."""
    bend = np.clip((t-1.5)/.75, 0., 1.) * (np.pi/2)
    high = np.maximum((t-2.25)/.75, 0.)
    r = .80*np.minimum(t/1.5, 1.) + .164*np.sin(bend) + .036*high
    r = r*(1. + r*r*(.028*np.cos(3*a+.4) + .015*np.sin(5*a-.9)))
    x, y = 221*r*np.cos(a), 148*r*np.sin(a)
    z = (31*(1-np.cos(bend)) + 56*high + 1.2*np.sin(x/36.)*np.sin(y/28.)
         + .65*np.sin((x-2*y)/41.) + high*(4*np.sin(3*a)+3*np.cos(5*a)))
    if not altered:
        z -= 23*high**2*np.exp((np.cos(a-4.54)-1.)/.052)
    return np.stack((x, y, z), axis=-1)


def skins(t, a, altered):
    p = middle(t, a, altered)
    # The radial tangent points out and then up. Its cross product with
    # the circumferential tangent points inside the tray. At the pole
    # evaluate the limit on a small circle.
    u = np.maximum(t, 1.e-5)
    eps = 1.e-6
    dt = middle(u+eps, a, altered) - middle(u-eps, a, altered)
    da = middle(u, a+eps, altered) - middle(u, a-eps, altered)
    cross = np.cross(dt, da)
    normal = cross/np.linalg.norm(cross, axis=-1, keepdims=True)
    x, y = p[..., 0], p[..., 1]
    w = 3.65 + .45*np.sin((x+y)/43.) + .35*np.cos((y-2*x)/57.)
    d = w[..., None]*normal
    return p+d, p-d


def surface(cell=None, altered=False):
    """Build closed pieces and guides with different grids and explicit caps."""
    if cell is None:
        t = np.linspace(0., 3., 111)
        a = np.linspace(0., 2*np.pi, 240, endpoint=False)
    else:
        i, band = cell
        starts, ends = (.25, 1.02, 2.02), (.98, 1.98, 3.)
        t = np.linspace(starts[band], ends[band], 43)
        a = (i+np.linspace(.035, .965, 19))*(2*np.pi/16.)
    t, a = np.meshgrid(t, a, indexing="ij")
    inside, outside = skins(t, a, altered)
    grid = np.arange(a.size).reshape(a.shape)
    if cell is None:
        # Each face has a single central vertex.
        pole = unit(np.array([-.65/41., 1.3/41., 1.]))
        for v, sign in ((inside, 1), (outside, -1)):
            v[0] = sign*4.*pole
        grid[0] = 0
        grid = np.column_stack((grid, grid[:, 0]))
    i, j, k, l = [x.ravel() for x in (grid[:-1, :-1], grid[1:, :-1],
                                      grid[1:, 1:], grid[:-1, 1:])]
    faces = np.vstack((np.column_stack((i, j, k)), np.column_stack((i, k, l))))
    faces = faces[np.all(faces != np.roll(faces, 1, axis=1), axis=1)]
    boundary = (grid[-1, :-1] if cell is None else
                np.r_[grid[:-1, 0], grid[-1, :-1], grid[:0:-1, -1], grid[0, :0:-1]])
    q, p, n = boundary, np.roll(boundary, -1), a.size
    walls = np.vstack((np.column_stack((q, q+n, p)), np.column_stack((p, q+n, p+n))))
    vertices = np.vstack((inside.reshape(-1, 3), outside.reshape(-1, 3)))
    triangles = np.vstack((faces, faces[:, ::-1]+n, walls))
    ids, indices = np.unique(triangles.ravel(), return_inverse=True)
    body = trimesh.Trimesh(vertices[ids], indices.reshape(-1, 3), process=False)
    if not body.is_volume or body.euler_number != 2:
        raise ValueError(f"open or reversed synthetic shell at {cell}")
    return body


def random_pose(generator):
    rotation = Rotation.random(random_state=generator).as_matrix()
    return rigid(rotation, generator.uniform(-130., 130., size=3))


def generate(folder):
    """Place individual scans in random coordinates and provide exact relative joins."""
    rng = np.random.default_rng(27122026)
    group = {key: f"A{j:02d}" for j, cells in enumerate(JOINED, 1) for key in cells}
    cells = [(i, b) for i in range(16) for b in range(3) if (i, b) not in MISSING]
    if len(group) != 29 or len(cells) != 40 or not set(group).issubset(cells):
        raise ValueError("unexpected synthetic inventory")
    rng.shuffle(cells)
    relative = {g: random_pose(rng) for g in sorted(set(group.values()))}
    groups = {g: [] for g in relative}
    truth, pieces = {}, []
    largest = 0.
    for j, cell in enumerate(cells, 1):
        name = f"S{j:03d}"
        body = surface(cell)
        original = body.vertices.copy()
        p = random_pose(rng)
        body.apply_transform(p)
        file = folder/(name+".ply")
        body.export(file)
        g = group.get(cell)
        if g:
            groups[g].append(name)
        frame = relative[g] if g else p
        pose = frame @ inverse(p) if g else None
        pieces.append(dict(id=name, file=file.name, sha256=digest(file), group=g,
                           status="placed" if g else "loose",
                           pose=pose.tolist() if g else None))
        truth[name] = dict(cell=cell, to_original=inverse(frame).tolist())
        # Check loss in the exported float coordinates before evaluating the fitter.
        vertices = Mesh.read(file).v
        restored = move(inverse(frame), move(pose, vertices) if g else vertices)
        largest = max(largest, float(np.linalg.norm(restored-original, axis=1).max()))
    if largest >= .0001:
        raise ValueError("scan or relative join did not survive saving")
    data = dict(title="Known tray", tray="simulated", pieces=pieces, input_units="mm",
                mm_per_unit=1., groups=[dict(id=g, members=ids) for g, ids in groups.items()])
    return data, truth, largest


def guide_file(folder, altered):
    body = surface(altered=altered)
    # Store a centimetre guide at five sixths size. The pieces stay at full size.
    body.apply_scale(1./(10*(INTENDED/100)))
    path = folder/("changed.ply" if altered else "original.ply")
    body.export(path)
    return read_vessel(path, "cm")


def moment(mesh):
    """Area mean of homogeneous x x^T on triangles, independent of vertex density."""
    tri = mesh.v[mesh.f]
    a = tri[:, 1]-tri[:, 0]
    b = tri[:, 2]-tri[:, 0]
    weight = np.linalg.norm(np.cross(a, b), axis=1)
    weight /= weight.sum()
    v = np.concatenate((tri, np.ones((*tri.shape[:2], 1))), axis=2)
    s = v.sum(axis=1)
    return ((s.T*weight) @ s + np.einsum("n,nij,nik->jk", weight, v, v))/12.


def rms(start, finish, matrix):
    delta = (np.asarray(start)-np.asarray(finish))[:3]
    value = np.trace(delta @ matrix @ delta.T)
    if not np.isfinite(value) or value < -1.e-7:
        raise ValueError("invalid second moment")
    return float(np.sqrt(max(0., value)))


@dataclass
class Answer:
    target: dict
    moments: dict
    cells: dict


def targets(tray, truth, vessel):
    offset = rigid(np.eye(3), -vessel.centre*(INTENDED/100))
    target = {k: offset @ np.array(r["to_original"]) for k, r in truth.items()}
    return Answer(target, {k: moment(m) for k, m in tray.meshes.items()},
                  {k: r["cell"] for k, r in truth.items()})


def evaluate(tray, answer, trials, report, guide, order):
    """Never use the answers to select a scale, a pose, a layout or an origin."""
    rows = []
    for i, trial in enumerate(trials):
        summary = report["trials"][i]
        percent = int(round(trial["scale"]*100))
        for g in tray.groups:
            offers = trial["offers"][g.key]
            selected = trial["selected"].get(g.key)
            for part in g.parts:
                k = part.key
                ref = answer.target[k]
                cell, band = answer.cells[k]
                choice = offers[selected] if selected is not None else None
                points = [(j, rms(o["pose"], ref, answer.moments[k]))
                          for j, o in enumerate(offers) if compatible(o)]
                error, axis, support, pose = None, None, None, None
                if choice is not None:
                    transform = checked_pose(choice["pose"], g.key)
                    error = rms(transform, ref, answer.moments[k])
                    axis = float(angle(transform[:3, :3] @ ref[:3, :3].T))
                    support = choice["members"][k]["fraction"]
                    pose = choice["pose"]
                row = dict(guide=guide, search=order, percent=percent, wall_pick=i == report["preferred"],
                           turn_pick=i == report["turn_check"]["preferred"], piece=k, section=g.key,
                           sector=cell, band=BANDS[band], members=len(g.parts), state=trial["states"][g.key],
                           eligible=len(points), best_available_mm=min((v for _, v in points), default=None),
                           picked=selected, wall=support, rms_mm=error, rotation_deg=axis, pose=pose,
                           wall_fit=trial["objective"], turns=summary["turns"]["fraction"],
                           separate=trial["separate_fit"], turn_score=summary["turns"]["score"],
                           observed=trial["observed_support"], mapped=trial["count"])
                rows.append(row)
    return rows


def count(rows, field, threshold):
    return sum(row[field] is not None and row[field] <= threshold for row in rows)


def write_rows(file, rows):
    with file.open("x", encoding="utf8", newline="") as out:
        keys = [k for k in rows[0] if k != "pose"]
        writer = csv.DictWriter(out, keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def summarise(rows):
    result = []
    for name in sorted({r["guide"] for r in rows}):
        for order in range(1, len(ORDERS)+1):
            for size in SIZES:
                q = [r for r in rows if (r["guide"], r["search"], r["percent"]) == (name, order, size)]
                head = q[0]
                if len(q) != 40 or sum(r["picked"] is not None for r in q) != head["mapped"]:
                    raise ValueError("case lost a piece")
                item = {k: head[k] for k in ("guide", "search", "percent", "wall_pick", "turn_pick",
                                              "mapped", "wall_fit", "turns", "observed", "separate", "turn_score")}
                item.update(at_2=count(q, "rms_mm", 2), at_4=count(q, "rms_mm", 4),
                            at_8=count(q, "rms_mm", 8), available=count(q, "best_available_mm", 8),
                            wrong=sum(r["rms_mm"] is not None and r["rms_mm"] > 8 for r in q),
                            unplaced=40-head["mapped"],
                            ambiguous=sum(r["state"] == "ambiguous" for r in q))
                result.append(item)
    return result


PAPER = "#faf9f3"
INK = "#193e38"
GREEN = "#127769"
RED = "#b74b2b"
GREY = "#8f999f"


def print_scene(canvas, xy, size, scene, ppm, az=0., el=76.):
    if scene:
        frame = camera(az, el)[:2]
        screen = np.vstack([move(pose, m.v) @ frame.T for m, pose, _ in scene])
        if np.any(np.abs(screen)*ppm >= np.array(size)/2):
            raise ValueError("clipped view")
        im = render(scene, size, azimuth=az, elevation=el, background=PAPER,
                    scale=ppm, focus=np.zeros(3), samples=2)[0]
        canvas.paste(im, xy)


def correct_colour(error):
    return GREY if error is None else GREEN if error <= 8. else RED


def plot_series(out, tray, answer, rows):
    """At each size use the same view and scale for expected and selected poses."""
    order, name = rows[0]["search"], rows[0]["guide"]
    page = Image.new("RGB", (2320, 2390), PAPER)
    label = ImageDraw.Draw(page)
    label.text((30, 18), f"40 simulated sherds    /    {name} guide    /    search {order} of 5",
               font=font(36, True), fill=INK)
    label.text((32, 79), "Left    Known positions       Middle    Selected positions       Right    Selected positions from the front",
               font=font(24), fill=INK)
    label.text((32, 121), "Teal   within 8 mm       Rust   over 8 mm away       Grey   unplaced, shown only at left       All errors measured on each whole piece",
               font=font(23), fill=INK)
    ppm = .98
    for i, size in enumerate(SIZES):
        q = [r for r in rows if r["percent"] == size]
        known, after = [], []
        for r in q:
            k = r["piece"]
            c = correct_colour(r["rms_mm"])
            known.append((tray.meshes[k], answer.target[k], c))
            if r["pose"] is not None:
                after.append((tray.meshes[k], np.array(r["pose"]), c))
        top = 175+i*442
        for j, scene in enumerate([known, after, after]):
            print_scene(page, (24+j*762, top+48), (740, 390), scene, ppm, 0., 15. if j == 2 else 75.)
        label.line((28, top, 2292, top), width=2, fill="#aec0b6")
        note = (f"{size}%     /     {len(after)} mapped     /     {count(q, 'rms_mm', 8)} of 40 within 8 mm"
                f"     /     {count(q, 'best_available_mm', 8)} with a close option")
        if q[0]["wall_pick"]:
            note += "      /     wall choice"
        if q[0]["turn_pick"]:
            note += "      /     turn choice"
        label.text((35, top+9), note, font=font(25, True), fill=INK)
        label.line((2032, top+24, 2032+round(100*ppm), top+24), fill=INK, width=3)
        label.text((2180, top+7), "100 mm", font=font(23), fill=INK)
    page.save(out/f"{name}-{order}.jpg", quality=94, subsampling=0)


def plot_source(out, tray, models, answer):
    page = Image.new("RGB", (2400, 1750), PAPER)
    label = ImageDraw.Draw(page)
    label.text((32, 26), "Known tray    /    simulated material    /    all views at the restored scale",
               font=font(35, True), fill=INK)
    label.text((34, 85), "Seven rigid sections and eleven individual sherds. Only the relative positions inside each section are given to the search.",
               font=font(24), fill=INK)
    positions = {p.key: i for i, g in enumerate(tray.groups) for p in g.parts}
    parts = [(m, answer.target[k], colour(positions[k])) for k, m in tray.meshes.items()]
    subjects = [("Known positions", parts)]
    for name, guide in models.items():
        m = Mesh(guide.mesh.v*(INTENDED/100), guide.mesh.f)
        subjects.append(("Original lip" if name == "intact" else "Dip filled in", [(m, np.eye(4), "#84a8a1")]))
    for j, (text, scene) in enumerate(subjects):
        left = 18+792*j
        label.text((left+10, 158), text, fill=INK, font=font(28, True))
        for i, (az, el) in enumerate([(0., 90.), (-24., 26.), (0., 2.)]):
            print_scene(page, (left, 214+490*i), (780, 468), scene, 1.4, az, el)
        label.line((left+32, 1692, left+172, 1692), width=4, fill=INK)
        label.text((left+193, 1675), "100 mm", font=font(24), fill=INK)
    page.save(out/"known.jpg", quality=95, subsampling=0)


def save(path, value):
    path.write_text(json.dumps(value, indent=1, allow_nan=False,
                               default=lambda v: v.tolist())+"\n", encoding="utf8")


def run(folder, out, workers):
    if workers < 1:
        raise ValueError("worker count must be positive")
    if folder.resolve() == out.resolve() or folder.exists() or out.exists():
        raise ValueError("choose separate, new directories for surfaces and results")
    folder.mkdir(parents=True, exist_ok=False)
    out.mkdir(parents=True, exist_ok=False)
    data, truth, precision = generate(folder)
    guides = {name: guide_file(folder, changed) for name, changed in [("intact", False), ("changed", True)]}
    if not all(v.info["closed"] and v.info["self_crossing_mm"] is None for v in guides.values()):
        raise ValueError("invalid synthetic guide")
    tray = prepare_tray(folder, data, workers)
    if tray.held or any(not p["closed"] or p["self_crossing_mm"] is not None
                        for p in tray.pieces.values()) or not all(g.eligible for g in tray.groups):
        raise ValueError(f"invalid simulated scan or section {tray.held}")
    save(out/"known.json", dict(record=data, truth=truth, round_trip_mm=precision,
                                guides={k: v.info for k, v in guides.items()},
                                pieces=tray.pieces))
    plot_source(out, tray, guides, targets(tray, truth, guides["intact"]))
    rows = []
    verification = {}
    for name, model in guides.items():
        reference = targets(tray, truth, model)
        history = {percent: [] for percent in SIZES}
        for order, seed in enumerate(ORDERS, 1):
            shuffled, guide = _reordered(tray, model, seed) if seed else (tray, model)
            trials = compare_vessel(shuffled, guide, [s/100 for s in SIZES], 4., workers, lambda x: None)
            report = report_record(shuffled, guide, trials, 4., 0.)
            block = evaluate(shuffled, reference, trials, report, name, order)
            for size, t in zip(SIZES, trials):
                history[size].append(t)
            rows.extend(block)
            plot_series(out, tray, reference, block)
            print(name, order, [(s, t["count"], count([r for r in block if r["percent"] == s],
                                                       "rms_mm", 8)) for s, t in zip(SIZES, trials)],
                  "wall", SIZES[report["preferred"]], "turns", SIZES[report["turn_check"]["preferred"]], flush=True)
        stability = {}
        for percent, trials in history.items():
            others = [dict(poses={k: t["offers"][k][j]["pose"] for k, j in t["selected"].items()})
                      for t in trials[1:]]
            stability[percent] = summarize(tray.groups, trials[0], others)
        verification[name] = dict(targets=reference.target, moments=reference.moments, stability=stability)
    write_rows(out/"errors.csv", rows)
    write_rows(out/"cases.csv", summarise(rows))
    save(out/"verification.json", dict(rows=rows, checks=verification))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("meshes", type=Path, help="new directory for generated surfaces")
    parser.add_argument("results", type=Path, help="new directory for readings and pictures")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    run(args.meshes, args.results, args.workers)
