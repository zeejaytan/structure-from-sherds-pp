"""Rigid, multi-start placement of a measured section on a reference shell.

Only the *reference* may change size. The reference origin is its bounding
box centre, in mm. The search uses oriented point pairs and robust local
registration. A separate draw measures support on the proposed surface.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
from trimesh.triangles import closest_point

from .geometry import dot, move, rigid, unit
from .vessel import Samples, combine, sample_vessel
from .vessel_regions import for_search


MAX_ANGLE_DEG = 35.
POSITION_RADIUS_MM = 8.


def _pairs(points, left, right):
    """Distance and three invariant angles, in coarse matching units."""
    x, y = points.points[left], points.points[right]
    a, b = points.normals[left], points.normals[right]
    d = np.linalg.norm(y-x, axis=1)
    e = unit(y-x)
    # Avoid an unstable local frame when the first normal points along
    # the displacement, or when both points belong to one tiny patch.
    keep = (d > 3.) & (np.abs(dot(a, e)) < .96)
    z = unit(np.cross(e[keep], a[keep]))
    basis = np.stack([e[keep], np.cross(z, e[keep]), z], axis=2)
    angles = np.column_stack((dot(a, e), dot(b, e), dot(a, b)))
    feature = np.column_stack((np.log(np.maximum(d[keep], .01))/.075,
                               np.arccos(angles[keep].clip(-1, 1))/.18))
    return feature, basis, (x[keep]+y[keep])*.5


@dataclass
class SurfaceIndex:
    cloud: Samples
    tree: cKDTree
    faces: np.ndarray

    @classmethod
    def build(cls, vessel, size, seed):
        cloud, faces = sample_vessel(vessel, size, seed, for_fit=True)
        return cls(cloud, cKDTree(cloud.points), faces)


class ReferenceIndex:
    """Built once per vessel and shared across sizes, groups and workers."""

    def __init__(self, vessel):
        self.vessel = vessel = for_search(vessel)
        area = vessel.info["area_mm2"]
        if "fit_share" in vessel.info:
            area *= vessel.info["fit_share"]
        elif vessel.info.get("ignore_marked"):
            area *= 1. - vessel.info["flagged_share"]
        self.coarse = SurfaceIndex.build(vessel, int(np.clip(area/3., 5500, 150000)), 391)
        self.fine = SurfaceIndex.build(vessel, int(np.clip(area/.56, 15500, 610000)), 943)
        points = self.coarse.cloud
        # In a coarse alignment the physically nearest face can be the
        # opposite wall. Search in position and normal space first.
        self.coarse.oriented = cKDTree(np.hstack([points.points, 6.*points.normals]))
        rng = np.random.default_rng(132775)
        n = 160000
        left = rng.integers(len(points), size=2*n)
        right = rng.integers(len(points), size=2*n)
        # Include short as well as cross-vessel chords. Small isolated
        # scans would rarely sample a useful pair from a large reference.
        radius = .75*max(8., max(vessel.info["extent_mm"]))
        offsets = np.exp(rng.uniform(np.log(5.), np.log(radius), (n, 1)))
        nearby = points.points[left[:n]] + unit(rng.normal(size=(n, 3)))*offsets
        right[:n] = self.coarse.tree.query(nearby)[1]
        features, self.frames, self.centres = _pairs(points, left, right)
        if len(features) < 32:
            raise ValueError("the reference has too little surface for oriented pairs")
        self.pairs = cKDTree(features)


def _proposals(index, cloud, scale, rng):
    n = 1500
    a, b = rng.integers(len(cloud), size=(2, n))
    features, bases, centres = _pairs(cloud, a, b)
    features[:, 0] -= np.log(scale)/.075
    distance, idx = index.pairs.query(features, k=5)
    i, j = np.nonzero(distance < 4.5)
    h = idx[i, j]
    r = index.frames[h] @ bases[i].transpose(0, 2, 1)
    t = scale*index.centres[h] - np.einsum("nij,nj->ni", r, centres[i])
    return r, t


def _project(index, scale, points, r, t, orient=False):
    q = points.points @ r.transpose(0, 2, 1)
    n = points.normals @ r.transpose(0, 2, 1)
    x = q + t[:, None]
    if orient:
        i = index.oriented.query(np.concatenate([x/scale, 6.*n], axis=2))[1]
    else:
        i = index.tree.query(x/scale)[1]
    m = index.cloud.normals[i]
    delta = x-scale*index.cloud.points[i]
    return q, n, m, delta, np.linalg.norm(delta, axis=2)


def _merit(index, scale, points, r, t, bandwidth):
    """Truncated influence keeps unsupported faces from deciding a fit."""
    result = []
    for start in range(0, len(r), 512):
        sub = slice(start, start+512)
        _, n, m, delta, d = _project(index, scale, points, r[sub], t[sub])
        h = dot(delta, m)
        alignment = np.maximum(dot(n, m), 0.)**3
        match = alignment / (1.+(h*h + .12*d*d)/(bandwidth*bandwidth))
        # A clipped distance cost also counts an unsupported end. Pure
        # inlier scoring often seats one wide face and loses the far edge.
        result.append((match - .34*np.minimum(1., d/(3.*bandwidth))).mean(axis=1))
    return np.concatenate(result)


def _different(r, t, probes, values, count, radius):
    """Suppress poses that put the same material in the same place.

    Use several off-centre probes. Translation alone would merge a rotation
    on a flat base with the original placement.
    """
    chosen = []
    order = np.argsort(-values, kind="stable")
    x = probes @ r.transpose(0, 2, 1) + t[:, None]
    while len(order) and len(chosen) < count:
        i = order[0]
        chosen.append(i)
        rest = order[1:]
        delta = x[rest]-x[i]
        order = rest[dot(delta, delta).mean(axis=1) > radius**2]
    return np.array(chosen, dtype=int)


def _refine(index, scale, cloud, r, t, steps, bandwidth, *, polish=False):
    """Point-to-plane ICP with a normal term and a damped rigid increment."""
    damping = [.10]*3+[.00012]*3 if polish else [1.]*3+[.008]*3
    rotation_step, translation_step = (.08, 2.) if polish else (.21, 5.)
    for step in range(steps):
        broad = hasattr(index, "oriented") and step < steps-3
        q, n, target, delta, d = _project(index, scale, cloud, r, t, broad)
        height = dot(delta, target)
        good = np.maximum(dot(n, target), 0.)
        b = bandwidth*(1.5-.65*step/steps)
        weight = good**2/(1.+(height**2+.09*d*d)/b**2)**1.5
        if broad:
            weight = (.25+.75*good**2)/(1.+(d/(b*1.5))**2)
        design = np.concatenate((np.cross(q, target), target), axis=2)
        dw = (design * weight[:, :, None]).transpose(0, 2, 1)
        system = dw @ design
        rhs = -np.einsum("ijk,ik->ij", dw, height)
        strength = weight.sum(axis=1) + 1.e-6
        if broad:
            # The point-to-point term helps pull material at the end of a
            # section back inside the finite extent of the model.
            w = .15*weight
            for direction in np.eye(3):
                block = np.concatenate((np.cross(q, direction),
                                        np.broadcast_to(direction, q.shape)), axis=2)
                bw = (block*w[:, :, None]).transpose(0, 2, 1)
                system += bw @ block
                rhs -= np.einsum("ijk,ik->ij", bw, delta @ direction)
        # Rotating the normals penalises a tangent solution that has
        # drifted off a rim. The damping allows an unobservable direction
        # (e.g. slide on a plane) to stay where its own start placed it.
        nw = 5.*weight
        system[:, :3, :3] += (np.eye(3)*nw.sum(axis=1)[:, None, None]
                               - (n*nw[:, :, None]).transpose(0, 2, 1) @ n)
        rhs[:, :3] += (nw[:, :, None]*np.cross(n, target)).sum(axis=1)
        system += np.diag(damping)[None]*strength[:, None, None]
        inc = np.linalg.solve(system, rhs[..., None])[..., 0]
        limiter = np.maximum(np.linalg.norm(inc[:, :3], axis=1)/rotation_step,
                             np.linalg.norm(inc[:, 3:], axis=1)/translation_step)
        inc /= np.maximum(1., limiter)[:, None]
        r = Rotation.from_rotvec(inc[:, :3]).as_matrix() @ r
        t = t+inc[:, 3:]
    return r, t


def _distance(index, scale, samples):
    """Distance to real triangles, using the nearest sample faces as candidates.

    This gives an upper bound on the nearest surface distance. It can't
    create support by projecting onto a plane beyond a triangle's edge.
    """
    d, nearest = index.fine.tree.query(samples.points/scale, k=3)
    face = index.fine.faces[nearest]
    mesh = index.vessel.mesh
    tri = mesh.v[mesh.f[face.ravel()]] * scale
    p = np.repeat(samples.points, 3, axis=0)
    projected = closest_point(tri, p)
    distance = np.linalg.norm(projected-p, axis=1).reshape(d.shape)
    column = np.argmin(distance, axis=1)
    row = np.arange(len(samples))
    f = face[row, column]
    cos = dot(index.vessel.normals[f], samples.normals)
    return distance[row, column], cos, index.vessel.flagged[f], projected[3*row+column]


def wall_readings(index, scale, samples, tolerance, *, projections=False):
    """Share the same distance and angle check between numbers and pictures."""
    distances, cosines, flagged, points = _distance(index, scale, samples)
    facing = cosines >= np.cos(np.deg2rad(MAX_ANGLE_DEG))
    support = (distances <= tolerance) & facing
    close = (distances <= 2.) & facing
    soft = np.maximum(0., cosines)**2 / (1.+(distances/tolerance)**2)
    result = distances, support, close, flagged, soft
    return (*result, points) if projections else result


def measure(index, scale, group, pose, tolerance):
    """Summarise evidence by sherd, retaining the weakest member."""
    samples = combine([s.test for s in group.parts]).transformed(pose)
    distances, support, close, flagged, soft = wall_readings(index, scale, samples, tolerance)
    parts = {}
    start = 0
    for p in group.parts:
        end = start+len(p.test)
        hit, flag = support[start:end], flagged[start:end]
        parts[p.key] = dict(fraction=float(hit.mean()), on_guess=float((hit & flag).mean()),
                            close=float(close[start:end].mean()),
                            distance_mm=float(np.median(distances[start:end])),
                            p90_mm=float(np.quantile(distances[start:end], .90)),
                            merit=float(soft[start:end].mean()), samples=int(len(hit)))
        start = end
    def average(attr):
        return sum(p.area*parts[p.key][attr] for p in group.parts)/group.area
    return dict(pose=pose.tolist(), members=parts, support=average("fraction"),
                close=average("close"),
                guessed=average("on_guess"), score=average("merit"),
                weakest=min(m["fraction"] for m in parts.values()))


def compatible(row):
    """A constrained sketch may include a locally different feature.

    A majority of members must each have at least half of their measured
    wall supported. A feature with poorer support travels rigidly with the
    group and is labelled separately, never counted as a close match.
    """
    pieces = list(row["members"].values())
    return (row["support"] >= 2./3. and
            2*sum(p["fraction"] >= .5 for p in pieces) > len(pieces))


def search(index, group, scale, tolerance):
    """Fit independent rigid starts without a preferred orientation."""
    if not group.eligible:
        return []
    rng = np.random.default_rng(3918)
    cloud = group.train
    r, t = _proposals(index, cloud, scale, rng)
    if not len(r):
        return []
    probes = cloud.points[rng.integers(len(cloud), size=16)]
    def draw(size):
        return cloud.take(rng.integers(len(cloud), size=size))
    rank = _merit(index.coarse, scale, draw(72), r, t, max(5., tolerance))
    select = _different(r, t, probes, rank, 68, 7.)
    r, t = _refine(index.coarse, scale, draw(150), r[select], t[select], 13, 4.)
    rank = _merit(index.fine, scale, draw(240), r, t, tolerance)
    select = _different(r, t, probes, rank, 24, 5.)
    r, t = _refine(index.fine, scale, draw(415), r[select], t[select], 13, tolerance)
    rank = _merit(index.fine, scale, draw(725), r, t, tolerance)
    select = _different(r, t, probes, rank, 9, 8.)
    # An acceptable fit at several millimetres can still push the broken
    # edge of a section through a neighbour. Polish the finalists using
    # training points only. Keep the broad proposal if a local discrepancy
    # such as a different lip makes the finer fit materially worse.
    rng = np.random.default_rng(918304)
    sample = cloud.take(rng.choice(len(cloud), min(1450, len(cloud)), replace=False))
    rr, tt = _refine(index.fine, scale, sample, r[select], t[select], 16, min(1., tolerance),
                     polish=True)
    results = []
    for j, i in enumerate(select):
        pose = rigid(rr[j], tt[j]-rr[j] @ group.centre)
        row = measure(index, scale, group, pose, tolerance)
        if quality(row) < .94 or not compatible(row):
            before = rigid(r[i], t[i]-r[i] @ group.centre)
            old = measure(index, scale, group, before, tolerance)
            if ((compatible(old) and not compatible(row)) or
                    (compatible(old) == compatible(row) and quality(old) > quality(row)+.06)):
                row = old
        results.append(row)
    return rank_positions(group, results)


def rank_positions(group, rows):
    """Keep every rigid option, grouping similar views only after fitting.

    A shift smaller than the display radius can change a clash with a
    neighbour. Store direct neighbours: nearness need not be transitive.
    The displacement uses the same points and convention as repeat checks.
    """
    ranked = sorted(rows, key=lambda row: (compatible(row), quality(row)), reverse=True)
    cloud = np.vstack([p.test.points for p in group.parts])
    posed = [move(np.asarray(row["pose"]), cloud) for row in ranked]
    for i, row in enumerate(ranked):
        row["nearby"] = []
        for j in range(i):
            delta = posed[i]-posed[j]
            if dot(delta, delta).mean() <= POSITION_RADIUS_MM**2:
                row["nearby"].append(j)
                ranked[j]["nearby"].append(i)
    return ranked


def display_choices(rows, picked, limit=3):
    """Show the selected pose first, then spatially distinct alternatives."""
    active = []
    for i in sorted(range(len(rows)), key=lambda i: (i != picked, i)):
        if any(other in rows[i]["nearby"] for other in active):
            continue
        active.append(i)
        if len(active) >= limit:
            break
    return active


def quality(row):
    """Rank a complete rigid section using both its area and its worst piece."""
    return .40*row["score"] + .40*row["support"] + .20*row["weakest"]
