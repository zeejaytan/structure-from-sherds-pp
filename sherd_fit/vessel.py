"""Physical scale and independent surface measurements for a vessel hypothesis.

A reference is a model of a vessel including its wall thickness. It never
takes part in discovering joins. Only original scan poses are used to form
units that can move together. A loose scan can be a unit on its own.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
import trimesh
from trimesh.triangles import closest_point

from .geometry import Mesh, dot, move, unit
from .intake import UNITS, EXTENSIONS, digest
from .vessel_bounds import boundary_limits
from .vessel_surface import self_crossing
from .vessel_options import region_record
from .vessel_regions import Partition, for_search, partition
from .walls import _walls


@dataclass
class Samples:
    points: np.ndarray
    normals: np.ndarray

    def __len__(self):
        return len(self.points)

    def take(self, idx):
        return Samples(self.points[idx], self.normals[idx])

    def transformed(self, pose):
        return Samples(move(pose, self.points), self.normals @ pose[:3, :3].T)


def combine(clouds):
    return Samples(np.vstack([c.points for c in clouds]), np.vstack([c.normals for c in clouds]))


def measures(mesh):
    """A signed triangle integral about the centre limits cancellation.

    For non-solids the integral is a diagnostic only. A small spread across
    axes does not prove that a mesh is closed or free of self-intersections.
    """
    v, indices = np.unique(mesh.v, axis=0, return_inverse=True)
    f = indices.reshape(-1)[mesh.f]
    surface = trimesh.Trimesh(v, f, process=False)
    tri = v[f] - v.mean(axis=0)
    area_normal = .5 * np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    axes = (area_normal * tri.mean(axis=1)).sum(axis=0)
    closed = bool(surface.is_watertight and surface.is_winding_consistent)
    # Consistent edge orientation does not exclude folded or doubled surfaces.
    piercing = self_crossing(Mesh(v, f)) if closed else None
    return dict(area_mm2=float(np.linalg.norm(area_normal, axis=1).sum()),
                volume_mm3=float(abs(axes.mean())), axis_spread_mm3=float(np.ptp(axes)),
                closed=closed, self_crossing_mm=piercing,
                extent_mm=np.ptp(v, axis=0).tolist())


@dataclass
class Vessel:
    mesh: Mesh
    normals: np.ndarray
    flagged: np.ndarray
    centre: np.ndarray
    info: dict
    partition: Partition | None = None


def _flags(path, mesh):
    """Keep the optional per-vertex PLY 'guessed' flag through face sampling."""
    if path.suffix.lower() == ".ply":
        t = trimesh.load(path, process=False, maintain_order=True, allow_remote=False)
        fields = t.metadata.get("_ply_raw", {}).get("vertex", {}).get("data")
        keys = (fields.keys() if isinstance(fields, dict)
                else getattr(getattr(fields, "dtype", None), "names", None))
        if keys and "guessed" in keys:
            flags = np.asarray(fields["guessed"]).reshape(-1)
            if (len(flags) != len(t.vertices) or len(mesh.f) != len(t.faces)
                    or not np.isin(flags, (0, 1)).all()):
                raise ValueError("invalid guessed vertex flags in reference")
            return flags[t.faces].any(axis=1), True
    return np.zeros(len(mesh.f), bool), False


def read_vessel(path, units, *, ignore_marked=False, regions=None):
    """Keep the full drawing for inspection, even when searching a subset."""
    path = Path(path)
    if not isinstance(ignore_marked, bool):
        raise ValueError("ignore_marked must be a boolean")
    if units not in UNITS or path.suffix.lower() not in EXTENSIONS or not path.is_file():
        raise ValueError("choose one OBJ, PLY or STL reference and its length unit")
    fingerprint = digest(path)
    mesh = Mesh.read(path, UNITS[units])
    flagged, marked = _flags(path, mesh)
    if ignore_marked and not marked:
        raise ValueError("ignoring marked reconstruction requires a PLY with a guessed vertex field")
    stats = measures(mesh)
    extent = max(stats["extent_mm"])
    if not 1. <= extent <= 5000. or stats["area_mm2"] <= 0.:
        raise ValueError("reference size outside 1 to 5000 mm. Check the reference units")
    centre = .5 * (mesh.v.min(axis=0) + mesh.v.max(axis=0))
    mesh = Mesh(mesh.v - centre, mesh.f)
    a, b, c = mesh.v[mesh.f].transpose(1, 0, 2)
    faces = np.cross(b-a, c-a)
    # Closed reference scans and drawings can have reversed winding.
    if dot(a, faces).sum() < 0:
        faces *= -1.
        mesh = Mesh(mesh.v, mesh.f[:, [0, 2, 1]])
    area = np.linalg.norm(faces, axis=1)
    flagged_share = float(area[flagged].sum()/area.sum())
    info = dict(file=path.name, sha256=fingerprint, units=units, mm_per_unit=UNITS[units],
                centre_mm=centre.tolist(), has_flags=marked, flagged_share=flagged_share, **stats)
    if ignore_marked:
        if not area[flagged].sum():
            raise ValueError("the guide has no marked area to exclude")
        if not area[~flagged].sum():
            raise ValueError("the guide has no unmarked surface left to fit")
        info["ignore_marked"] = True
    split = None
    if regions is not None:
        request = region_record(regions, units, fingerprint)
        split = partition(mesh, request["boxes"])
        a, b, c = split.mesh.v[split.mesh.f].transpose(1, 0, 2)
        weights = np.linalg.norm(np.cross(b-a, c-a), axis=1)
        summed = np.bincount(split.parent, weights=weights, minlength=len(area))
        if not np.allclose(summed, area, atol=1.e-7, rtol=1.e-8):
            raise ValueError("the selected regions could not be measured on this guide")
        masked = weights[split.hidden].sum()
        if masked <= 0.:
            raise ValueError("the selected regions miss the surface of the guide")
        used = ~split.hidden
        if ignore_marked:
            used &= ~flagged[split.parent]
        available = weights[used].sum()
        if available <= max(1.e-9, 1.e-12*area.sum()):
            raise ValueError("no guide surface remains to fit after the selected exclusions")
        info.update(regions=request, region_share=float(masked/area.sum()),
                    fit_share=float(available/area.sum()))
    return Vessel(mesh, unit(faces), flagged, centre, info, split)


def sample_vessel(vessel, size, seed, *, for_fit=False):
    """Keep original face indices. The independent footprint uses all faces."""
    if for_fit and vessel.partition is not None:
        cloud, faces = sample_vessel(for_search(vessel), size, seed, for_fit=True)
        split = vessel.partition
        return cloud, split.parent[~split.hidden][faces]
    mesh = vessel.mesh
    a, b, c = mesh.v[mesh.f].transpose(1, 0, 2)
    weights = np.linalg.norm(np.cross(b-a, c-a), axis=1)
    if for_fit and vessel.info.get("ignore_marked"):
        weights[vessel.flagged] = 0.
    acc = np.cumsum(weights)
    rng = np.random.default_rng(seed)
    face = np.searchsorted(acc, (np.arange(size)+rng.random(size))*(acc[-1]/size), side="right")
    rng.shuffle(face)
    u, v = rng.random((2, size, 1))
    u = np.sqrt(u)
    x = a[face]*(1-u) + (b[face]*(1-v)+c[face]*v)*u
    return Samples(x, vessel.normals[face]), face


@dataclass
class PieceSkin:
    key: str
    train: Samples
    test: Samples
    core: np.ndarray
    clearance: np.ndarray
    area: float
    stats: dict


def _skin(points, normals, tree, centre, direction, width):
    # Count measured surface samples with a paired wall behind them. A
    # fracture surface nearly perpendicular to the wall is not a vessel skin.
    dist, idx = tree.query(points)
    height = dot(points-centre[idx], direction[idx])
    cosine = dot(normals, direction[idx])
    half = width[idx]*.5
    mask = ((np.abs(cosine) >= .80) & (height*cosine > 0.)
            & (np.abs(np.abs(height)-half) < np.minimum(.45*half, 1.45))
            & (dist < half+1.2))
    return Samples(points[mask], normals[mask])


def _subset(samples, limit, rng):
    if len(samples) <= limit:
        return samples
    return samples.take(rng.choice(len(samples), limit, replace=False))


def wall_clearance(mesh, centres, widths):
    """Limit the coarse occupancy radius at a break, thin edge or nearby face.

    Two thick sherds can sit close edge to edge. Extending 30% of the
    thickness in every direction then claims air outside their scans.
    Check every triangle close enough to reduce that radius, once in scan
    coordinates. On an open surface this is still a screen. There is no
    assumption that the centre is inside a closed body.
    """
    radius = .30*np.asarray(widths, dtype=float)
    if not len(radius):
        return radius
    tri = mesh.v[mesh.f]
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    mid = .5*(hi+lo)
    reach = .5*np.linalg.norm(hi-lo, axis=1)
    # One long triangle mustn't inflate every query on a finely meshed scan.
    levels = np.ceil(np.log2(np.maximum(1., reach)))
    for level in np.unique(levels):
        ids = np.flatnonzero(levels == level)
        tree = cKDTree(mid[ids])
        extent = reach[ids].max()
        for start in range(0, len(radius), 128):
            p = centres[start:start+128]
            cap = radius[start:start+len(p)]
            near = tree.query_ball_point(p, cap+extent+1.e-8)
            lens = np.fromiter(map(len, near), int)
            if not lens.sum():
                continue
            row = np.repeat(np.arange(len(p)), lens)
            face = ids[np.concatenate([v for v in near if v])]
            # Roundoff at the bounding plane must never drop a closer triangle.
            delta = np.maximum(np.maximum(lo[face]-p[row], p[row]-hi[face]), 0.)
            keep = np.flatnonzero(dot(delta, delta) < (cap[row]+1.e-8)**2)
            for j in range(0, len(keep), 12000):
                take = keep[j:j+12000]
                idx = row[take]
                closest = closest_point(tri[face[take]], p[idx])
                d = np.linalg.norm(closest-p[idx], axis=1)
                np.minimum.at(cap, idx, np.where(np.isfinite(d), d, 0.))
    return radius


def prepare_skin(spec):
    """Independent draws for the search and for checking the reported fit."""
    path, factor, piece = spec
    mesh = Mesh.read(path, factor)
    transform = np.eye(4) if piece["pose"] is None else np.asarray(piece["pose"])
    stats = measures(mesh)
    stats["boundary_limits_mm3"] = boundary_limits(mesh)
    xyz, normals, area = mesh.sample(lambda a: np.clip(round(a/.36**2), 6000, 255000), seed=24)
    core, axis, width = _walls(xyz, normals, cKDTree(xyz), np.sqrt(area/len(xyz)))
    rng = np.random.default_rng(23103)
    empty = np.empty((0, 3))
    if len(core) >= 18:
        tree = cKDTree(core)
        train = _skin(xyz, normals, tree, core, axis, width)
        # These points and their distances never drive registration.
        a, b, _ = mesh.sample(4400, seed=3528)
        test = _skin(a, b, tree, core, axis, width)
        portion = len(test)/len(a)
        train = _subset(train, 6200, rng)
        test = _subset(test, 1152, rng)
    else:
        train = test = Samples(empty, empty)
        portion = 0.
    index = rng.choice(len(core), min(len(core), 1500), replace=False)
    clearance = wall_clearance(mesh, core[index], width[index])
    return PieceSkin(piece["id"], train.transformed(transform), test.transformed(transform),
                     move(transform, core[index]), clearance, area*portion, stats)


@dataclass
class Section:
    key: str
    parts: list[PieceSkin]
    centre: np.ndarray
    train: Samples
    area: float
    eligible: bool


def sections(data, parts):
    """Keep linked scans in their exact input poses and exclude repeats."""
    by_id = {part.key: part for part in parts}
    membership = [(g["id"], g["members"]) for g in data["groups"]]
    linked = {member for g in data["groups"] for member in g["members"]}
    membership += [(k, [k]) for k in by_id if k not in linked]
    result = []
    for key, ids in membership:
        group = [by_id[i] for i in ids]
        area = sum(p.area for p in group)
        centre = np.zeros(3)
        eligible = all(len(p.train) >= 32 and len(p.test) >= 32 for p in group)
        if eligible:
            centre = sum(p.train.points.mean(axis=0)*p.area for p in group)/area
            rng = np.random.default_rng(917)
            draws = []
            for p in group:
                # A broad floor can hide a badly missed lip. Give each
                # member a vote while retaining area weighting in reports.
                count = max(64, int(5700*(.5*p.area/area + .5/len(group))))
                draws.append(p.train.take(rng.choice(len(p.train), count)))
            source = combine(draws)
            source.points -= centre
        else:
            source = Samples(np.empty((0, 3)), np.empty((0, 3)))
        result.append(Section(key, group, centre, source, area, eligible))
    return result
