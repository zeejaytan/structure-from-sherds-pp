"""Seat an isolated sherd only when separate neighbours constrain it.

This terminal pass addresses unresolved planar breaks such as the ends
of a handle. It cannot seed a group, merge groups or move earlier fits.
Sampled areas are estimates in mm². No missing surface is filled.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from . import patches
from .assembly import Group, compatible, permitted
from .contact import FaceContact, clashes
from .geometry import angle, dot, inverse, move, rigid, unit


def _cloud(group, indices, spacing):
    ps, ns, labels = [], [], []
    for i, t in group.poses.items():
        scan = indices[i].scan
        size = min(len(scan.surface), max(384, round(scan.area/spacing**2)))
        ps.append(move(t, scan.surface[:size]))
        ns.append(scan.normals[:size] @ t[:3, :3].T)
        labels.append(np.full(size, i))
    p = np.concatenate(ps)
    return p, np.concatenate(ns), np.concatenate(labels), cKDTree(p)


@dataclass
class _Target:
    group: Group
    faces: list
    coarse: tuple
    fine: tuple


def _screen(target, poses, scan):
    if not len(poses):
        return []
    y, m, labels, tree = target.coarse
    x = scan.surface[:512] @ poses[:, :3, :3].transpose(0, 2, 1) + poses[:, None, :3, 3]
    a = scan.normals[:512] @ poses[:, :3, :3].transpose(0, 2, 1)
    d, k = tree.query(x, distance_upper_bound=2.75)
    u, v = np.where(d < 2.75)
    if not len(u):
        return []
    k = k[u, v]
    h = dot(m[k], x[u, v]-y[k])
    aligned = -dot(m[k], a[u, v])
    val = np.clip((aligned-.73)*5, 0, 1)/(1+((h-.62)/1.3)**2+.055*d[u, v]**2)
    val -= .9*((h < -.35) & (aligned > 0))
    z = labels[k].max()+1
    counts = np.bincount(u*z+labels[k], weights=val, minlength=z*len(poses)).reshape(-1, z)
    mass = np.maximum(counts, 0)
    total = np.maximum(counts.sum(axis=1), 0)
    extra = mass.sum(axis=1)-mass.max(axis=1)
    rank = (total+1.5*extra)*scan.area/x.shape[1]
    return [(rank[k], poses[k], target) for k in rank.argsort()[::-1][:15] if rank[k] > 25]


def _rows(x, normal, centre):
    return np.column_stack((np.cross(x-centre, normal), normal))


def _align(scan, space, pose):
    """Fit opposing faces together while keeping the outer skin continuous."""
    y, b, _, tree = space
    p, n = scan.surface[:1800], scan.normals[:1800]
    for step in range(12):
        x = move(pose, p)
        m = n @ pose[:3, :3].T
        radius = 3.0 if step < 4 else 2.1
        dist, k = tree.query(x, distance_upper_bound=radius)
        ok = np.flatnonzero(dist < radius)
        k = k[ok]
        prod = dot(m[ok], b[k])
        cut = prod < (-.82 if step < 5 else -.915)
        if cut.sum() < 10:
            return None
        i, j = ok[cut], k[cut]
        delta = x[i]-y[j]
        axis = unit(b[j]-m[i])
        h = dot(delta, axis)
        c = x[i].mean(axis=0)
        scale = 1.2 if step < 6 else .5
        weight = 1/(1+((h-.56)/scale)**2)
        design = _rows(x[i], axis, c)
        cost = (design.T*weight) @ design
        rhs = -(design.T*weight) @ (h-.58)
        # A weak tangent term constrains drift at the edges of the footprint.
        for basis in np.eye(3):
            u = basis-axis*(axis @ basis)[:, None]
            d = _rows(x[i], u, c)
            w = .13*weight
            cost += (d.T*w) @ d
            rhs -= (d.T*w) @ dot(delta, u)
        w = (1.7 if step < 5 else .55)*weight
        cost[:3, :3] += np.eye(3)*w.sum()-(m[i].T*w) @ m[i]
        rhs[:3] += w @ np.cross(m[i], -b[j])
        rim = (prod > .92) & (dist[ok] < 2.2)
        if rim.any():
            u, v = ok[rim], k[rim]
            nr = unit(m[u]+b[v])
            d = _rows(x[u], nr, c)
            e = dot(x[u]-y[v], nr)
            w = 2/(1+(e/(.45 if step < 6 else .15))**2)
            cost += (d.T*w) @ d
            rhs -= (d.T*w) @ e
        inc = np.linalg.solve(cost+np.diag([.4, .4, .4, .005, .005, .005])*len(i), rhs)
        inc /= max(1., np.linalg.norm(inc[:3])/.15, np.linalg.norm(inc[3:])/2.)
        r = Rotation.from_rotvec(inc[:3]).as_matrix()
        pose = rigid(r, c+inc[3:]-r @ c) @ pose
    return pose


def _contact(i, j, pose, fixed, mid, normal, gap, area, indices):
    # Cut a real section through a station near the centre of this footprint.
    local = inverse(fixed)
    p = move(local, mid)
    x = unit(normal.mean(axis=0)) @ local[:3, :3].T
    centre = p[np.argmin(np.linalg.norm(p-np.median(p, axis=0), axis=1))]
    plane = p-centre
    plane -= (plane @ x)[:, None]*x
    vals, axes = np.linalg.eigh(plane.T @ plane / len(plane))
    if vals[1] < .35 or np.mean(normal @ unit(normal.mean(axis=0)) > .93) < .8:
        return
    y = axes[:, 2]
    z = unit(np.cross(x, y))
    y = np.cross(z, x)
    frame = np.stack((x, y, z))
    offsets = np.percentile(plane @ y, [23, 77])
    width = np.ptp(np.percentile(plane @ z, [5, 95]))
    relative = local @ pose
    return FaceContact(j, i, relative, float(area), float(np.median(gap)),
                       float(np.std(gap)), clashes(indices[j], indices[i], relative),
                       centre, frame, float(width), offsets)


def _inspect(i, pose, target, indices):
    s = indices[i].scan
    y, b, label, tree = target.fine
    x = move(pose, s.surface[:6000])
    m = s.normals[:6000] @ pose[:3, :3].T
    d, k = tree.query(x, distance_upper_bound=2.3)
    u = np.flatnonzero(d < 2.3)
    v = k[u]
    delta = x[u]-y[v]
    h = dot(delta, b[v])
    prod = dot(m[u], b[v])
    good = (prod < -.94) & (h > .02) & (h < 1.48) & (d[u] < 1.65)
    weight = s.area/len(x)
    area = good.sum()*weight
    if area < 100 or good.sum() < 36 or np.std(h[good]) > .29:
        return
    # Overlap and wrong-facing surfaces disqualify apparent matches.
    collision = np.sum((h < -.15) & (prod < 0))*weight
    wrong = np.sum((prod > -.85) & (d[u] < 1.1))*weight
    if collision > .025*area or wrong > .55*area:
        return
    skin = prod > .90
    if skin.sum() < 10 or skin.sum()*weight < max(8., .02*area):
        return
    step = np.median(abs(dot(delta[skin], unit(m[u[skin]]+b[v[skin]]))))
    if step > 1.5:
        return
    # Count distinct neighbours. Neither splitting a surface nor detecting
    # the same peak several times can provide a second witness.
    links = []
    samples = np.zeros_like(good)
    for j in np.unique(label[v[good]]):
        j = int(j)
        sel = good & (label[v] == j)
        if sel.sum() < 12 or sel.sum()*weight < 24:
            continue
        a, q = u[sel], v[sel]
        link = _contact(i, j, pose, target.group.poses[j], (x[a]+y[q])*.5,
                        unit(b[q]-m[a]), h[sel], sel.sum()*weight, indices)
        if link and link.verified:
            links.append(link)
            samples |= sel
    if len(links) < 2:
        return
    area = samples.sum()*weight
    second = area-max(f.area for f in links)
    normals = m[u[samples]]
    spread = 1-np.linalg.eigvalsh(normals.T @ normals/len(normals))[-1]
    if area < 100 or second < 30 or spread < .07:
        return
    score = np.sqrt(area*second*spread)/(1+step+10*collision/area+2*np.std(h[samples]))
    return score, target.group, pose, links


def _choice(offers, scan):
    """An equally convincing reverse orientation or second pot vetoes a fit."""
    if not offers:
        return
    best = max(offers, key=lambda x: x[0])
    score, group, pose, _ = best
    for value, other, t, _ in offers:
        if value < .80*score:
            continue
        if group is not other or angle(pose[:3, :3].T @ t[:3, :3]) > 8:
            return
        p = scan.surface[:256]
        if np.median(np.linalg.norm(move(t, p)-move(pose, p), axis=1)) > 3:
            return
    return best


def _fit(i, targets, faces, indices, apart):
    scan = indices[i].scan
    loose = Group({i: np.eye(4)}, [])
    offers, seen, trials = [], {}, []
    for target in targets:
        if permitted(target.group, loose, apart):
            seeds = patches.seeds(faces[i], target.faces)
            trials.extend(_screen(target, seeds, scan))
    tested = 0
    for _, t, target in sorted(trials, key=lambda v: -v[0]):
        key = move(t, scan.surface[:5]).ravel()
        old = seen.setdefault(id(target), [])
        if old and np.any(np.linalg.norm(np.asarray(old)-key, axis=1) < 3.):
            continue
        old.append(key)
        tested += 1
        if tested > 24:
            break
        pose = _align(scan, target.fine, t)
        if pose is None:
            continue
        result = _inspect(i, pose, target, indices)
        if result and compatible(target.group, loose, pose, indices):
            offers.append(result)
    return _choice(offers, scan)


def attach(groups, indices, active, apart, workers, progress):
    placed = {i for g in groups for i in g.poses}
    remaining = sorted(set(active)-placed)
    # Use this model only if independently assembled wall pieces already
    # exhibit repeated planar fracture outlines. A flat base is insufficient.
    supported = [g for g in groups if len(g.poses) >= 4 and
                 sum(f.face_score >= 2 for f in g.joins) >= max(3, .45*len(g.joins))]
    if not remaining or not supported:
        return 0
    progress("Checking exposed planar breaks against loose sherds")
    ids = remaining+sorted(i for g in supported for i in g.poses)
    targets = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        faces = dict(zip(ids, pool.map(lambda i: patches.extract(indices[i]), ids)))
        if not any(faces[i] for i in remaining):
            return 0
        for group in supported:
            fixed = [(t @ a.frame, a) for i, t in group.poses.items()
                     for a in patches.exposed(i, group, faces[i], indices)]
            if fixed:
                targets.append(_Target(group, fixed, _cloud(group, indices, .85),
                                       _cloud(group, indices, .47)))
        results = pool.map(lambda i: _fit(i, targets, faces, indices, apart), remaining)
        candidates = [(v[0], i, *v[1:]) for i, v in zip(remaining, results) if v]
    kept = 0
    for score, i, group, pose, links in sorted(candidates, key=lambda x: -x[0]):
        loose = Group({i: np.eye(4)}, [])
        if not permitted(group, loose, apart) or not compatible(group, loose, pose, indices):
            continue
        # If two loose sherds compete for one position, keep neither on a tie.
        if any(i != j and group is other and rival >= .80*score
               and clashes(indices[i], indices[j], inverse(pose) @ t) > 8
               for rival, j, other, t, _ in candidates):
            continue
        group.poses[i] = pose
        group.joins.extend(links)
        kept += 1
    return kept
