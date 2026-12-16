"""Check the full footprint of a flat fracture, including its two ends.

A long circular section on its own is especially ambiguous. A nearly planar
face can also provide an independent, finite 2D outline. Use its principal
axes to initialise a pose. The final check uses continuation of both vessel
walls, normal opposition, overlap of the two footprints and the ordinary
clash and neighbour checks. All positions and tolerances are in mm.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from . import lips
from .geometry import dot, inverse, move, rigid, unit


@dataclass
class Face:
    frame: np.ndarray
    area: float
    span: float
    edge: np.ndarray
    points: np.ndarray

    @property
    def normal(self):
        return self.frame[:3, 2]


def _footprint(index, points, normal):
    centre = points.mean(axis=0)
    values, vecs = np.linalg.eigh(np.cov(points.T))
    if values[0] > .045**2 or values[1] < .75:
        return None
    m = vecs[:, 0] * np.sign(vecs[:, 0] @ normal)
    if m @ normal < .9998:
        return None
    e = index.edge
    strip = (abs((e.p-centre) @ m) < .48) & (e.normal @ m > .93)
    if strip.sum() < 9:
        return None
    s = index.scan
    flat = (abs((s.surface-centre) @ m) < .55) & (s.normals @ m > .65)
    cloud = s.surface[flat]
    if len(cloud) < 30:
        return None
    axis = np.linalg.eigh(np.cov(cloud.T))[1][:, -1]
    x = unit(axis - m*(m @ axis))
    # The midpoint of the extent resists uneven sampling at either end.
    u = cloud @ x
    lo, hi = np.percentile(u, [.3, 99.7])
    if hi-lo < 10:
        return None
    mid = cloud.mean(axis=0)
    centre = mid + x*(.5*(lo+hi) - x @ mid) + m*(m @ (centre-mid))
    frame = rigid(np.column_stack((x, np.cross(m, x), m)), centre)
    return Face(frame, flat.mean()*s.area, hi-lo, strip, cloud)


def extract(index):
    """Look for a sustained patch of closely parallel surface normals.
    Test planarity explicitly to avoid treating a curved bowl as a cut.
    """
    if len(index.edge) < 9:
        return []
    s = index.scan
    step = max(1, len(s.surface)//40000)
    normals, p = s.normals[::step], s.surface[::step]
    tree = cKDTree(normals)
    probe = normals[::max(1, len(normals)//2200)]
    support = tree.query_ball_point(probe, .012, return_length=True)
    enough = max(25, 24*len(p)/s.area)
    faces = []
    while len(faces) < 20 and support.max() >= enough:
        top = probe[support.argmax()]
        support[(probe @ top) > .999] = 0
        sel = tree.query_ball_point(top, .016)
        n = unit(normals[sel].mean(axis=0))
        # Separate parallel patches at different heights, including the two
        # sides of an occasional flat base.
        cloud = p[sel]
        h = cloud @ n
        order = np.argsort(h)
        cuts = np.r_[0, np.flatnonzero(np.diff(h[order]) > .10)+1, len(h)]
        for lo, hi in zip(cuts, cuts[1:]):
            if hi - lo < enough:
                continue
            face = _footprint(index, cloud[order[lo:hi]], n)
            if face is not None:
                faces.append(face)
    return sorted(faces, key=lambda f: -f.area)


@dataclass
class Pair:
    i: int
    j: int
    pose: np.ndarray
    a: int
    b: int


def candidates(indices, active, apart):
    out = []
    available = [i for i in active if indices[i].facets]
    for k, i in enumerate(available):
        for j in available[k+1:]:
            if (i, j) in apart:
                continue
            for ia, a in enumerate(indices[i].facets):
                for ib, b in enumerate(indices[j].facets):
                    if (abs(a.span-b.span) > 3 + .09*min(a.span, b.span)
                            or min(a.area, b.area) < .68*max(a.area, b.area)):
                        continue
                    for sign in (1., -1.):
                        t = rigid(np.diag([sign, -sign, -1.]), [0, 0, .32])
                        pose = a.frame @ t @ inverse(b.frame)
                        out.append(Pair(i, j, pose, ia, ib))
    return out


def _update(left, right, pose, i, j, x, y, scale, gap):
    a, b = left.edge, right.edge
    u, v, nu, nv, use = lips.compare(left, right, i, j, pose)
    if use.sum() < 10:
        return None
    # One small common offset allows for material loss at the break.
    normal = unit(a.normal[i] - b.normal[j] @ pose[:3, :3].T)
    centre = .5*(x+y)
    origin = centre.mean(axis=0)
    ln = unit(nu+nv)[use]
    lp = .5*(u+v)[use]
    rho = dot((v-u)[use], ln)
    d = dot(y-x, normal)-gap
    rows = np.vstack((np.column_stack((np.cross(lp-origin, ln), ln, np.zeros(len(ln)))),
                      np.column_stack((np.cross(centre-origin, normal), normal, -np.ones(len(d))))))
    w = np.r_[1/(1+(rho/scale)**2), .17/(1+(d/.34)**2)]
    h = (rows.T*w) @ rows
    rhs = -(rows.T*w) @ np.r_[rho, d]
    h += np.diag([.5, .5, .5, .001, .001, .001, .001])*len(i)
    rhs[6] += (.28-gap)*.002*len(i)
    inc = np.linalg.solve(h, rhs)
    inc /= max(1., np.linalg.norm(inc[:3])/.11, np.linalg.norm(inc[3:6])/1.5)
    r = Rotation.from_rotvec(inc[:3]).as_matrix()
    return rigid(r, inc[3:6]+origin-r @ origin) @ pose, np.clip(gap+inc[6], .03, .85)


def align(pair, indices):
    from .contact import correspond
    left, right = indices[pair.i], indices[pair.j]
    a, b = left.facets[pair.a], right.facets[pair.b]
    pose, gap = pair.pose, .32
    for k in range(9):
        i, j, y = correspond(left, right, pose, 2.7 if k < 4 else 1.6, .80)[:3]
        valid = a.edge[i] & b.edge[j]
        if valid.sum() < max(8., .43*min(a.edge.sum(), b.edge.sum())):
            return None
        i, j = i[valid], j[valid]
        update = _update(left, right, pose, i, j, left.edge.p[i], y[valid],
                         .35 if k < 4 else .08, gap)
        if update is None:
            return None
        pose, gap = update
    return pose


def _fraction(a, b):
    # Test the 2D imprint in both directions. Sparse near-edge samples
    # tolerate a sub-mm offset from the material missing between pieces.
    d = cKDTree(a).query(b[::max(1, len(b)//500)], distance_upper_bound=.9)[0]
    return float((d < .9).mean())


def overlap(a, b, pose):
    rel = inverse(a.frame) @ pose @ b.frame
    if -rel[2, 2] < .997 or abs(rel[2, 3]) > 1.1:
        return 0.
    xy = move(inverse(a.frame), a.points)[:, :2]
    uv = move(inverse(a.frame) @ pose, b.points)[:, :2]
    return min(_fraction(xy, uv), _fraction(uv, xy))


def inspect(left, right, f):
    """The finite imprint and two-wall continuity must agree at the same pose."""
    if (f.wall_step > .065 or f.wall_angle > .095 or f.wall_coverage < .75
            or not left.facets or not right.facets):
        return
    for a in left.facets:
        if a.edge[f.a].mean() < .58:
            continue
        for b in right.facets:
            if b.edge[f.b].mean() < .58:
                continue
            size = abs(a.span-b.span)
            if size > 4 + .12*min(a.span, b.span):
                continue
            common = overlap(a, b, f.pose)
            if common < .78:
                continue
            score = (min(f.length, 105.) * common**4 *
                     min(1., f.wall_coverage/.9) /
                     (1 + (f.wall_step/.018)**2 + (f.wall_angle/.047)**2
                      + (size/(2+.022*min(a.span, b.span)))**2))
            if score > f.face_score:
                f.face_score = float(score)
                f.overlap = common


def measure(pair, indices):
    from .contact import at_pose
    pose = align(pair, indices)
    if pose is None:
        return None
    f = at_pose(pair.i, pair.j, pose, indices)
    if f is None or f.clash > 8 or f.coverage < .7 or f.face_score <= 0:
        return None
    return f
