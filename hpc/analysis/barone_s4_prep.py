#!/usr/bin/env python3
"""Whole-form symmetry pre-gate and frozen Barone truth/contact builder.

Part (a) audits all 5 intact Barone et al. 2026 forms: each is scaled so its
longest bounding-box side is the nominal L (250.0 mm), centred, its best
rotational symmetry axis is fitted, and radial deviation, wall thickness,
open/non-manifold edges and appendages are measured.  Each form is rendered as
a 3-view plate with an axial cross-section (20 mm scale bar on every panel) so
it can be classified axial / axial+appendage / non-axial BEFORE any assembly
run.

Part (b) freezes the LF-normalised Stage 1 (5 breakages, 71 sherds) and
Stage 2 (25 breakages, plus the full 50) draw manifests, then prepares each
breakage: clean STLs are read straight from the zip, scaled to L = 250 mm,
given seeded proper rigid poses, and written as posed OBJ meshes with their
ground-truth inverse transforms and the physical contact graph.

Why every distance and ray test is written here: the Spartan TORA Python has
neither rtree nor embree, so trimesh.proximity.closest_point and mesh.ray.*
cannot be called.  _closest is an exact chunked point-to-triangle search and
_ray_first_hit is a chunked vectorised Moller-Trumbore; with
sys.modules["rtree"] = None set before importing trimesh nothing below breaks.

Units: meshes are millimetres once scaled to the nominal L; every *_pct_L
value is a percentage of that L.  The record's raw units are arbitrary (L is
about 1), so L_raw and scale_to_mm record the conversion.

Command line:
    python hpc/analysis/barone_s4_prep.py audit-forms --ceramic-zip Z --out DIR [--nominal-L 250.0]
    python hpc/analysis/barone_s4_prep.py freeze-draws --draw D --smoke S --out DIR [--draw-sha SHA] [--smoke-sha SHA]
    python hpc/analysis/barone_s4_prep.py prep-breakages --clean-zip U --draw D --out DIR [--nominal-L 250.0] [--seed 20261207] [--repeats 2] [--only class_N/BB ...]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import zipfile

import numpy as np
import trimesh
from scipy.optimize import minimize
from scipy.spatial import cKDTree

# Memory caps: at most this many (point, candidate face) pairs are evaluated at
# once in _closest, this many query balls at once, and this many ray-triangle
# pairs in _ray_first_hit.
CLOSEST_CHUNK = 4096
BALL_SUBCHUNK = 256
CLOSEST_PAIRS = 2_000_000
RAY_CHUNK_ELEMS = 500_000

N_HEIGHT_BINS = 40      # height bins for the radial residual
MIN_BIN_VERTS = 10      # a bin needs this many vertices in that wall to count
WALL_RAYS = 1_000       # area-weighted skin samples for the wall thickness
RNG_SEED = 0           # wall sampling stream
RAY_START_FRAC = 1e-6  # ray origin this far inside the surface, fraction of L

FORM_KEYS = [
    "L_raw", "scale_to_mm", "bbox_mm", "axis_pt", "axis_dir",
    "rad_dev_p50_mm", "rad_dev_p90_mm", "rad_dev_max_mm",
    "rad_dev_p50_pct_L", "rad_dev_p90_pct_L", "rad_dev_max_pct_L",
    "wall_mm", "wall_pct_L", "wall_hit_pct",
    "faces", "watertight", "open_edges", "nonmanifold_edges", "suggested_scope",
]


# --------------------------------------------------------------------------------------
# small mesh helpers
# --------------------------------------------------------------------------------------

def _mesh(vertices, faces):
    """A Trimesh for the work; default processing merges the vertices."""
    v = np.ascontiguousarray(vertices, dtype=np.float64).reshape(-1, 3)
    f = np.ascontiguousarray(faces, dtype=np.int64).reshape(-1, 3)
    return trimesh.Trimesh(vertices=v, faces=f, process=True, validate=False)


def _boundary_edges(mesh):
    """Edges used by exactly one face."""
    if len(mesh.faces) == 0:
        return 0
    counts = np.bincount(mesh.edges_unique_inverse, minlength=1)
    return int(np.count_nonzero(counts == 1))


def _nonmanifold_edges(mesh):
    """Edges used by more than two faces."""
    if len(mesh.faces) == 0:
        return 0
    counts = np.bincount(mesh.edges_unique_inverse, minlength=1)
    return int(np.count_nonzero(counts > 2))


def _longest_edge(mesh):
    """Longest unique edge length, used to widen the closest-face search safely."""
    if len(mesh.edges_unique) == 0:
        return 0.0
    e = mesh.vertices[mesh.edges_unique]
    return float(np.linalg.norm(e[:, 0] - e[:, 1], axis=1).max())


def _trees(meshes):
    """One KD-tree per piece (None for a piece with no vertices)."""
    return [cKDTree(m.vertices) if len(m.vertices) else None for m in meshes]


def _vertex_faces(f, n_vertices):
    """Vertex -> incident face indices, padded with -1.

    Sort the flattened faces, give each vertex its contiguous run of faces and
    pad the rows to the widest run (the table sherd-worn builds for its
    k-nearest-face search).
    """
    order = np.argsort(f.ravel(), kind="stable")
    owner = order // 3
    start = np.searchsorted(f.ravel()[order], np.arange(n_vertices + 1))
    width = int(np.diff(start).max()) if n_vertices else 0
    adj = np.full((n_vertices, max(width, 1)), -1, dtype=np.int64)
    for r in range(width):
        has = start[:-1] + r < start[1:]
        adj[has, r] = owner[start[:-1][has] + r]
    return adj


def _point_segment(p, a, b):
    """Distance from each point to the segment a-b (n,3 arrays)."""
    ab = b - a
    ap = p - a
    den = np.einsum("ij,ij->i", ab, ab)
    t = np.zeros_like(den)
    np.divide(np.einsum("ij,ij->i", ap, ab), den, out=t, where=den > 0.0)
    t = np.clip(t, 0.0, 1.0)
    return np.linalg.norm(p - (a + t[:, None] * ab), axis=1)


def _point_triangle(p, a, b, c):
    """Exact distance from each point p to the triangle (a, b, c), all (n, 3).

    Ericson, Real-Time Collision Detection 5.1.5: the closest point lies in the
    triangle's plane region, on an edge, or on a vertex.  A degenerate
    (zero-area) triangle falls back to its three edges.
    """
    ab = b - a
    ac = c - a
    ap = p - a
    cross = np.cross(ab, ac)
    area2 = np.einsum("ij,ij->i", cross, cross)
    scale2 = np.maximum(np.einsum("ij,ij->i", ab, ab), np.einsum("ij,ij->i", ac, ac))
    degen = area2 <= (1e-24 * np.maximum(scale2 * scale2, 1.0))

    d1 = np.einsum("ij,ij->i", ab, ap)
    d2 = np.einsum("ij,ij->i", ac, ap)
    bp = p - b
    d3 = np.einsum("ij,ij->i", ab, bp)
    d4 = np.einsum("ij,ij->i", ac, bp)
    cp = p - c
    d5 = np.einsum("ij,ij->i", ab, cp)
    d6 = np.einsum("ij,ij->i", ac, cp)
    n = len(p)
    closest = np.empty((n, 3), dtype=np.float64)
    done = np.zeros(n, dtype=bool)
    if degen.any():
        closest[degen] = a[degen]
        done[degen] = True

    def assign(mask, value):
        if mask.any():
            closest[mask] = value[mask]
            done[mask] = True

    # vertex regions
    assign((d1 <= 0.0) & (d2 <= 0.0), a)
    assign(~done & (d3 >= 0.0) & (d4 <= d3), b)
    # edge ab
    vc = d1 * d4 - d3 * d2
    m = ~done & (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    den = d1 - d3
    t = np.zeros_like(den)
    np.divide(d1, den, out=t, where=np.abs(den) > 0.0)
    assign(m, a + t[:, None] * ab)
    assign(~done & (d6 >= 0.0) & (d5 <= d6), c)
    # edge ac
    vb = d5 * d2 - d1 * d6
    m = ~done & (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    den = d2 - d6
    t = np.zeros_like(den)
    np.divide(d2, den, out=t, where=np.abs(den) > 0.0)
    assign(m, a + t[:, None] * ac)
    # edge bc
    va = d3 * d6 - d5 * d4
    m = ~done & (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    den = (d4 - d3) + (d5 - d6)
    t = np.zeros_like(den)
    np.divide(d4 - d3, den, out=t, where=np.abs(den) > 0.0)
    assign(m, b + t[:, None] * (c - b))
    # interior
    m = ~done
    den = va + vb + vc
    safe = np.abs(den) > 0.0
    vv = np.zeros_like(den)
    ww = np.zeros_like(den)
    np.divide(vb, den, out=vv, where=safe)
    np.divide(vc, den, out=ww, where=safe)
    assign(m & safe, a + vv[:, None] * ab + ww[:, None] * ac)

    dist = np.linalg.norm(p - closest, axis=1)
    bad = degen | (m & ~safe)
    if bad.any():
        dist[bad] = np.minimum.reduce([
            _point_segment(p[bad], a[bad], b[bad]),
            _point_segment(p[bad], b[bad], c[bad]),
            _point_segment(p[bad], c[bad], a[bad]),
        ])
    return dist


def _closest(pts, v, f, tree, max_edge, limit=None):
    """Exact distance from each point to the mesh (v, f), and the closest face's index.

    d0 = distance to the nearest vertex.  The closest point lies on a face whose
    vertices are all within d0 + max_edge of the point, so only the faces
    incident to those vertices need testing; they are evaluated exactly with
    _point_triangle and the minimum is kept.  With 'limit', points whose
    d0 > limit + max_edge are not evaluated and get inf: their true distance is
    above 'limit'.  Points are processed in chunks so at most CLOSEST_PAIRS
    (point, candidate face) pairs are held at once.
    """
    pts = np.ascontiguousarray(pts, dtype=np.float64).reshape(-1, 3)
    dist = np.full(len(pts), np.inf)
    face = np.full(len(pts), -1, dtype=np.int64)
    if len(pts) == 0 or len(v) == 0 or len(f) == 0 or tree is None:
        return dist, face
    adj = _vertex_faces(f, len(v))
    tri = v[f]
    for s in range(0, len(pts), CLOSEST_CHUNK):
        p = pts[s:s + CLOSEST_CHUNK]
        d0, _ = tree.query(p, workers=1)
        keep = np.ones(len(p), dtype=bool) if limit is None else d0 <= limit + max_edge
        idx = np.flatnonzero(keep)
        if len(idx) == 0:
            continue
        radius = d0[idx] + max_edge

        def flush(pi, fi):
            # The smallest distance per point in this batch, kept only where it
            # beats the running minimum (a point may span several slices).
            pi = np.concatenate(pi)
            fi = np.concatenate(fi)
            d = _point_triangle(p[pi], tri[fi, 0], tri[fi, 1], tri[fi, 2])
            order = np.lexsort((d, pi))
            pi, fi, d = pi[order], fi[order], d[order]
            first = np.ones(len(pi), dtype=bool)
            first[1:] = pi[1:] != pi[:-1]
            pi, fi, d = pi[first], fi[first], d[first]
            better = d < dist[s + pi]
            dist[s + pi[better]] = d[better]
            face[s + pi[better]] = fi[better]

        pi, fi, held = [], [], 0
        for b0 in range(0, len(idx), BALL_SUBCHUNK):
            sub_idx = idx[b0:b0 + BALL_SUBCHUNK]
            balls = tree.query_ball_point(p[sub_idx], radius[b0:b0 + BALL_SUBCHUNK])
            for k, ball in enumerate(balls):
                if len(ball) == 0:
                    continue
                cand = adj[np.asarray(ball, dtype=np.int64)].ravel()
                cand = np.unique(cand[cand >= 0])
                if pi and held + len(cand) > CLOSEST_PAIRS:
                    flush(pi, fi)
                    pi, fi, held = [], [], 0
                for c in range(0, len(cand), CLOSEST_PAIRS):
                    part = cand[c:c + CLOSEST_PAIRS]
                    pi.append(np.full(len(part), sub_idx[k], dtype=np.int64))
                    fi.append(part)
                    held += len(part)
                    if held >= CLOSEST_PAIRS:
                        flush(pi, fi)
                        pi, fi, held = [], [], 0
        if pi:
            flush(pi, fi)
    if limit is not None:
        # exact cap: keep a face only when its distance is at most limit
        far = dist > limit
        dist[far] = np.inf
        face[far] = -1
    return dist, face


def _ray_first_hit(origins, dirs, v, f, min_t):
    """Distance to the first hit along each ray against the mesh (v, f); inf on a miss.

    Vectorised Moller-Trumbore (Ericson, RTCD 5.2.6): det near zero is a miss;
    a hit needs barycentrics u >= 0, w >= 0, u + w <= 1 and a parameter
    t > min_t.  Rays are chunked so the (rays x faces) work stays bounded.
    """
    out = np.full(len(origins), np.inf)
    if len(origins) == 0 or len(f) == 0:
        return out
    tri = v[f]
    a = tri[:, 0]
    e1 = tri[:, 1] - tri[:, 0]
    e2 = tri[:, 2] - tri[:, 0]
    chunk = max(1, RAY_CHUNK_ELEMS // max(len(f), 1))
    for s in range(0, len(origins), chunk):
        o = origins[s:s + chunk, None, :]
        d = dirs[s:s + chunk, None, :]
        pv = np.cross(d, e2[None, :, :])
        det = np.einsum("nmk,mk->nm", pv, e1)
        live = np.abs(det) > 1e-14
        inv = np.zeros_like(det)
        np.divide(1.0, det, out=inv, where=live)
        svec = o - a[None, :, :]
        u = np.einsum("nmk,nmk->nm", svec, pv) * inv
        qv = np.cross(svec, e1[None, :, :])
        t = np.einsum("mk,nmk->nm", e2, qv) * inv
        w = np.einsum("nmk,nmk->nm", d, qv) * inv
        hit = live & (u >= -1e-12) & (w >= -1e-12) & (u + w <= 1.0 + 1e-12) & (t > min_t)
        if hit.any():
            out[s:s + chunk] = np.where(hit, t, np.inf).min(axis=1)
    return out


def _percentiles(arrs, q):
    """Percentile of the concatenation, None when nothing was measured."""
    a = np.concatenate(arrs) if arrs else np.zeros(0)
    if a.size == 0:
        return None
    return float(np.percentile(a, q))


def _huber(x, delta):
    """Huber loss element-wise."""
    ax = np.abs(x)
    return np.where(ax <= delta, 0.5 * x * x, delta * (ax - 0.5 * delta))


# --------------------------------------------------------------------------------------
# axis fit and whole-form audit
# --------------------------------------------------------------------------------------

def _line_basis(d):
    """Two orthonormal vectors perpendicular to d."""
    helper = np.array([1.0, 0.0, 0.0]) if abs(d[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(d, helper)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(d, e1)
    return e1, e2


def _perpendicular(d):
    """One unit vector perpendicular to d."""
    e1, _ = _line_basis(d)
    return e1


def _radial(v, pt, d):
    """Distance of each vertex from the line (pt, d) and its height along it."""
    w = v - pt
    h = w @ d
    perp = w - h[:, None] * d
    return np.linalg.norm(perp, axis=1), h


def _axis_params(d):
    """Unit vector -> (theta, phi) angles."""
    d = np.asarray(d, dtype=np.float64)
    d = d / np.linalg.norm(d)
    return float(np.arccos(np.clip(d[2], -1.0, 1.0))), float(np.arctan2(d[1], d[0]))


def _axis_from_params(x, base):
    """4 line DoFs -> (axis point, unit axis direction).

    x = (theta, phi, px, py): direction from the two angles, point = base plus
    (px, py) across the two basis vectors perpendicular to it.
    """
    theta, phi, px, py = (float(t) for t in x)
    st = np.sin(theta)
    d = np.array([st * np.cos(phi), st * np.sin(phi), np.cos(theta)])
    nrm = np.linalg.norm(d)
    d = d / nrm if nrm > 0 else np.array([0.0, 0.0, 1.0])
    e1, e2 = _line_basis(d)
    return base + px * e1 + py * e2, d


def _bin_dev(rb, delta):
    """Radial residuals of one height bin about its wall median(s).

    A bin of a hollow form holds two walls, so the radii are split at their
    widest gap when that gap is a real wall separation (wider than delta);
    otherwise the bin is treated as one wall.  Without the split a smooth
    hollow cylinder would read half its wall thickness and the axis fit would
    drift off-axis to put bins on a single wall.
    """
    if len(rb) < MIN_BIN_VERTS:
        return rb - np.median(rb)
    rs = np.sort(rb)
    gaps = np.diff(rs)
    k = int(np.argmax(gaps))
    if len(gaps) and gaps[k] > delta:
        cut = 0.5 * (rs[k] + rs[k + 1])
        low = rb <= cut
        med = (float(np.median(rb[low])), float(np.median(rb[~low])))
        return np.where(low, rb - med[0], rb - med[1])
    return rb - np.median(rb)


def _axis_objective(x, v, base, delta):
    """Robust (median/Huber) radial residual across equal height bins."""
    pt, d = _axis_from_params(x, base)
    r, h = _radial(v, pt, d)
    lo, hi = float(h.min()), float(h.max())
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        return 1e9
    edges = np.linspace(lo, hi, N_HEIGHT_BINS + 1)
    idx = np.clip(np.digitize(h, edges) - 1, 0, N_HEIGHT_BINS - 1)
    total, count = 0.0, 0
    for b in range(N_HEIGHT_BINS):
        sel = idx == b
        if int(sel.sum()) < MIN_BIN_VERTS:
            continue
        rb = r[sel]
        total += float(np.mean(_huber(_bin_dev(rb, delta), delta)))
        count += 1
    return total / count if count else 1e9


def _fit_axis(v, delta):
    """Best rotational symmetry axis (point, unit direction) of the vertices.

    Initialised from the three principal axes of the centred vertices and
    refined (4 line DoFs, Powell) on the robust radial objective; the best
    result wins.
    """
    base = v.mean(axis=0)
    cov = np.cov((v - base).T)
    _, vecs = np.linalg.eigh(cov)
    best_fun, best_x = np.inf, None
    for k in range(3):
        theta, phi = _axis_params(vecs[:, k])
        x0 = np.array([theta, phi, 0.0, 0.0])
        res = minimize(_axis_objective, x0, args=(v, base, delta), method="Powell",
                       options={"maxiter": 600, "xtol": 1e-4, "ftol": 1e-6})
        if np.isfinite(res.fun) and float(res.fun) < best_fun:
            best_fun, best_x = float(res.fun), np.asarray(res.x, dtype=np.float64)
    if best_x is None:
        return base, np.array([0.0, 0.0, 1.0])
    pt, d = _axis_from_params(best_x, base)
    k = int(np.argmax(np.abs(d)))
    if d[k] < 0:
        d = -d
    return pt, d / np.linalg.norm(d)


def _wall_residuals(v, normals, pt, d):
    """Pooled |r - median(r)| per wall across height bins.

    Vertices split into the outer wall (n . u_r >= 0) and the inner wall
    (n . u_r < 0), u_r being the outward radial vector from the axis.  Each
    wall's radial values are median-subtracted per height bin, so a smooth
    hollow cylinder reads about 0 mm instead of half its wall thickness.
    """
    r, h = _radial(v, pt, d)
    w = v - pt
    hh = w @ d
    ur = w - hh[:, None] * d
    nr = np.linalg.norm(ur, axis=1)
    ok = nr > 0
    ur[ok] /= nr[ok, None]
    dot = np.einsum("ij,ij->i", normals, ur)
    outer = dot >= 0.0
    lo, hi = float(h.min()), float(h.max())
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        return np.zeros(0)
    edges = np.linspace(lo, hi, N_HEIGHT_BINS + 1)
    idx = np.clip(np.digitize(h, edges) - 1, 0, N_HEIGHT_BINS - 1)
    parts = []
    for wall in (outer, ~outer):
        for b in range(N_HEIGHT_BINS):
            sel = wall & (idx == b)
            if int(sel.sum()) < MIN_BIN_VERTS:
                continue
            rb = r[sel]
            parts.append(np.abs(rb - np.median(rb)))
    return np.concatenate(parts) if parts else np.zeros(0)


def audit_whole_form(vertices, faces, nominal_L=250.0):
    """Audit one intact form at the nominal scale.  See the module docstring.

    Returns the FORM_KEYS plus 'suggested_scope'.  The mesh is scaled so its
    longest AABB side is nominal_L and centred; radial deviation is measured
    per wall (outer/inner) in 40 height bins of the fitted symmetry axis; wall
    thickness is the median first-hit distance of 1,000 area-weighted skin
    rays; open edges are used by one face and non-manifold edges by more than
    two.
    """
    out = {key: None for key in FORM_KEYS}
    mesh = _mesh(vertices, faces)
    v = np.asarray(mesh.vertices, dtype=np.float64)
    f = np.asarray(mesh.faces, dtype=np.int64)
    if len(v) == 0 or len(f) == 0:
        out["faces"] = int(len(f))
        out["watertight"] = False
        out["open_edges"] = 0
        out["nonmanifold_edges"] = 0
        out["suggested_scope"] = "non-axial"
        return out

    lo, hi = v.min(axis=0), v.max(axis=0)
    extent = hi - lo
    L_raw = float(extent.max())
    out["L_raw"] = L_raw
    if not np.isfinite(L_raw) or L_raw <= 0.0:
        out["scale_to_mm"] = 1.0
        out["bbox_mm"] = [0.0, 0.0, 0.0]
        out["faces"] = int(len(f))
        out["watertight"] = bool(mesh.is_watertight)
        out["open_edges"] = _boundary_edges(mesh)
        out["nonmanifold_edges"] = _nonmanifold_edges(mesh)
        out["suggested_scope"] = "non-axial"
        return out
    scale = float(nominal_L) / L_raw
    centre = 0.5 * (lo + hi)
    vm = (v - centre) * scale
    out["scale_to_mm"] = scale
    out["bbox_mm"] = [float(x) for x in extent * scale]

    mesh_mm = trimesh.Trimesh(vertices=vm, faces=f, process=False)
    # A watertight mesh with negative volume has its faces inside-out; flip them
    # so the wall rays leave along minus the outward normal.
    if bool(mesh_mm.is_watertight) and float(mesh_mm.volume) < 0.0:
        f = np.ascontiguousarray(f[:, ::-1])
        mesh_mm = trimesh.Trimesh(vertices=vm, faces=f, process=False)

    pt, d = _fit_axis(vm, delta=0.005 * float(nominal_L))

    resid = _wall_residuals(vm, mesh_mm.vertex_normals, pt, d)
    p50 = _percentiles([resid], 50)
    p90 = _percentiles([resid], 90)
    pmax = float(resid.max()) if resid.size else None
    out["rad_dev_p50_mm"] = p50
    out["rad_dev_p90_mm"] = p90
    out["rad_dev_max_mm"] = pmax
    for name, val in (("rad_dev_p50_pct_L", p50), ("rad_dev_p90_pct_L", p90),
                      ("rad_dev_max_pct_L", pmax)):
        out[name] = None if val is None else float(val) / float(nominal_L) * 100.0
    out["axis_pt"] = [float(x) for x in pt]
    out["axis_dir"] = [float(x) for x in d]

    # Wall thickness: 1,000 area-weighted skin samples, rays along -normal from
    # just inside the surface, first hit on the same mesh.
    areas = np.asarray(mesh_mm.area_faces, dtype=np.float64)
    total_area = float(areas.sum())
    if len(areas) and np.isfinite(total_area) and total_area > 0.0:
        rng = np.random.default_rng(RNG_SEED)
        pick = rng.choice(len(areas), size=WALL_RAYS, replace=True, p=areas / total_area)
        tri = vm[f[pick]]
        r1 = rng.random(WALL_RAYS)
        r2 = rng.random(WALL_RAYS)
        over = r1 + r2 > 1.0
        r1[over], r2[over] = 1.0 - r1[over], 1.0 - r2[over]
        p = (tri[:, 0] + (tri[:, 1] - tri[:, 0]) * r1[:, None]
             + (tri[:, 2] - tri[:, 0]) * r2[:, None])
        nrm = mesh_mm.face_normals[pick]
        offset = RAY_START_FRAC * float(nominal_L)
        t = _ray_first_hit(p - nrm * offset, -nrm, vm, f, offset)
        dist = t + offset
        ok = np.isfinite(dist)
        out["wall_hit_pct"] = float(100.0 * ok.mean())
        if out["wall_hit_pct"] >= 50.0 and ok.any():
            wall = float(np.median(dist[ok]))
            out["wall_mm"] = wall
            out["wall_pct_L"] = wall / float(nominal_L) * 100.0
    else:
        out["wall_hit_pct"] = 0.0

    out["faces"] = int(len(f))
    out["watertight"] = bool(mesh_mm.is_watertight)
    out["open_edges"] = _boundary_edges(mesh_mm)
    out["nonmanifold_edges"] = _nonmanifold_edges(mesh_mm)

    p90p, maxp = out["rad_dev_p90_pct_L"], out["rad_dev_max_pct_L"]
    if p90p is not None and maxp is not None and p90p <= 1.0 and maxp <= 3.0:
        scope = "axial"
    elif p90p is not None and maxp is not None and p90p <= 1.5 and maxp > 3.0:
        scope = "axial+appendage"
    else:
        scope = "non-axial"
    out["suggested_scope"] = scope
    return out


def _draw_scale_bar(ax, length=20.0):
    """An explicit 20 mm bar in data coordinates (axes are equal-aspect mm)."""
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    dx, dy = x1 - x0, y1 - y0
    sx = x0 + 0.05 * dx
    sy = y0 + 0.05 * dy
    ax.plot([sx, sx + length], [sy, sy], color="black", lw=4, solid_capstyle="butt")
    ax.text(sx + 0.5 * length, sy + 0.02 * dy, "20 mm", ha="center", va="bottom", fontsize=9)


def render_whole_form(vertices, faces, audit_dict, title, out_png):
    """4-panel plate of one form: XY, XZ, YZ projections plus an axial section.

    Every panel is in millimetres with equal aspect and carries an explicit
    20 mm scale bar; the figure subtitle says the scale is nominal.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection, PolyCollection

    v = np.ascontiguousarray(vertices, dtype=np.float64).reshape(-1, 3)
    f = np.ascontiguousarray(faces, dtype=np.int64).reshape(-1, 3)
    scale = float(audit_dict.get("scale_to_mm") or 1.0)
    lo, hi = v.min(axis=0), v.max(axis=0)
    centre = 0.5 * (lo + hi)
    vm = (v - centre) * scale
    axis_dir = np.asarray(audit_dict.get("axis_dir") or [0.0, 0.0, 1.0], dtype=np.float64)
    nrm = float(np.linalg.norm(axis_dir))
    axis_dir = axis_dir / nrm if nrm > 0 else np.array([0.0, 0.0, 1.0])
    axis_pt = np.asarray(audit_dict.get("axis_pt") or [0.0, 0.0, 0.0], dtype=np.float64)
    span = float(np.max(vm.max(axis=0) - vm.min(axis=0))) if len(vm) else 1.0
    span = span if span > 0 else 1.0

    fig, axes = plt.subplots(2, 2, figsize=(14.0, 12.0))
    tris = vm[f]
    views = (("XY", 0, 1), ("XZ", 0, 2), ("YZ", 1, 2))
    for ax, (label, ix, iy) in zip(axes.ravel()[:3], views):
        ax.add_collection(PolyCollection(tris[:, :, [ix, iy]], facecolors="0.55",
                                         edgecolors="none", alpha=0.35))
        hp = np.linspace(-0.6 * span, 0.6 * span, 2)
        line = axis_pt[None, :] + hp[:, None] * axis_dir[None, :]
        ax.plot(line[:, ix], line[:, iy], color="tab:red", lw=1.0, ls="--")
        ax.autoscale_view()
        ax.set_aspect("equal")
        ax.set_title(label)
        ax.set_xlabel("xyz"[ix] + " (mm)")
        ax.set_ylabel("xyz"[iy] + " (mm)")
        _draw_scale_bar(ax)

    ax = axes.ravel()[3]
    mesh_mm = trimesh.Trimesh(vertices=vm, faces=f, process=False)
    areas = np.asarray(mesh_mm.area_faces, dtype=np.float64)
    tot = float(areas.sum())
    if tot > 0:
        centroid = (areas[:, None] * mesh_mm.triangles_center).sum(axis=0) / tot
    else:
        centroid = vm.mean(axis=0) if len(vm) else np.zeros(3)
    normal = _perpendicular(axis_dir)
    segs = trimesh.intersections.mesh_plane(mesh_mm, plane_normal=normal,
                                           plane_origin=centroid)
    e2 = np.cross(normal, axis_dir)
    e2 /= np.linalg.norm(e2)
    if len(segs):
        rel = np.asarray(segs, dtype=np.float64) - centroid
        u = rel @ axis_dir
        w = rel @ e2
        ax.add_collection(LineCollection(np.stack([u, w], axis=-1), colors="black",
                                         linewidths=0.6))
    ax.axhline(0.0, color="tab:red", lw=1.0, ls="--")
    ax.autoscale_view()
    ax.set_aspect("equal")
    ax.set_title("axial section")
    ax.set_xlabel("along axis (mm)")
    ax.set_ylabel("radial (mm)")
    _draw_scale_bar(ax)

    fig.suptitle(title)
    nom_L = audit_dict.get("nominal_L")
    if nom_L is None:
        bbox = audit_dict.get("bbox_mm")
        nom_L = max(bbox) if bbox else span
    fig.text(0.5, 0.005,
             "Nominal test scale: L = %g mm (not museum mm)" % float(nom_L),
             ha="center", fontsize=10)
    fig.tight_layout(rect=(0.0, 0.03, 1.0, 0.95))
    fig.savefig(out_png, dpi=180)
    plt.close(fig)
    return out_png


# --------------------------------------------------------------------------------------
# poses, ground truth and the contact graph
# --------------------------------------------------------------------------------------

def write_gt_t(path, T_4x4):
    """Write a 4x4 transform as EXACTLY 4 lines, no trailing blank line.

    class/data_structure.cpp:698 Trans::Read loops i < num - 1, so an extra
    line would be read out of bounds.  Line 4 is always the homogeneous row.
    """
    T = np.asarray(T_4x4, dtype=np.float64).reshape(4, 4)
    lines = []
    for row in T[:3]:
        row = np.where(row == 0.0, 0.0, row)  # no negative zero in the text
        lines.append("%.12f %.12f %.12f %.12f" % tuple(float(x) for x in row))
    lines.append("0.000000000000 0.000000000000 0.000000000000 1.000000000000")
    with open(path, "w", encoding="ascii", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def _haar_rotation(rng):
    """Haar-uniform proper rotation from a normalised Gaussian quaternion."""
    q = rng.normal(size=4)
    q /= np.linalg.norm(q)
    w, x, y, z = (float(t) for t in q)
    return np.array([
        [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
        [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
        [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
    ])


def pose_breakage(meshes_raw, seed, nominal_L=250.0, trans_bound_mm=50.0):
    """Scale one assembled breakage to nominal_L, then pose every sherd.

    meshes_raw is a list of (vertices, faces) in assembled raw Barone
    coordinates.  ONE common scale/centre transform puts the assembly in mm;
    then each sherd gets a Haar-uniform proper rotation and a translation
    uniform in [-trans_bound_mm, +trans_bound_mm]^3, with GT_T_i = P_i^-1.
    The round trip is verified on random points and its maximum recorded.
    """
    arrays = [(np.asarray(v, dtype=np.float64).reshape(-1, 3),
               np.asarray(f, dtype=np.int64).reshape(-1, 3)) for v, f in meshes_raw]
    with_v = [v for v, _ in arrays if len(v)]
    if not with_v:
        raise ValueError("pose_breakage needs at least one non-empty mesh")
    allv = np.vstack(with_v)
    lo, hi = allv.min(axis=0), allv.max(axis=0)
    extent = hi - lo
    L_raw = float(extent.max())
    scale = float(nominal_L) / L_raw if L_raw > 0 else 1.0
    centre = 0.5 * (lo + hi)

    meshes_mm = [((v - centre) * scale, f) for v, f in arrays]
    rng = np.random.default_rng(seed)
    P_list, GT_list, posed = [], [], []
    max_err = 0.0
    for v, f in meshes_mm:
        R = _haar_rotation(rng)
        if not np.isclose(float(np.linalg.det(R)), 1.0, atol=1e-9):
            raise RuntimeError("Haar rotation is not proper")
        t = rng.uniform(-float(trans_bound_mm), float(trans_bound_mm), size=3)
        P = np.eye(4)
        P[:3, :3] = R
        P[:3, 3] = t
        G = np.eye(4)
        G[:3, :3] = R.T
        G[:3, 3] = -R.T @ t
        vp = (R @ v.T).T + t
        if len(v):
            n_pts = min(16, len(v))
            pr = rng.uniform(v.min(axis=0), v.max(axis=0), size=(n_pts, 3))
            pa = (R @ pr.T).T + t
            back = (G[:3, :3] @ pa.T).T + G[:3, 3]
            max_err = max(max_err, float(np.linalg.norm(back - pr, axis=1).max()))
        P_list.append(P)
        GT_list.append(G)
        posed.append((vp, f))
    return {
        "L_raw": L_raw,
        "scale_to_mm": scale,
        "center_raw": [float(x) for x in centre],
        "meshes_mm": meshes_mm,
        "meshes_posed": posed,
        "P_list": P_list,
        "GT_T_list": GT_list,
        "max_roundtrip_err_mm": max_err,
    }


def build_contact_graph(meshes_mm, touch_frac=0.295 / 65.0, nominal_L=250.0,
                        min_touch_area_mm2=5.0):
    """Symmetric zero-diagonal physical contact graph of one assembled breakage.

    For every pair whose AABBs (expanded by t_mm) overlap, exact distances are
    evaluated from face centroids of each side to the other's triangles (so a
    seam inside a face is found even when no vertices are close) and from
    vertices both ways for the gap.  A pair contacts when each side has at
    least one face within t_mm and the smaller touching area reaches
    min_touch_area_mm2; a non-contact pair with gap_min_mm <= t_mm is grazing.
    """
    t_mm = float(touch_frac) * float(nominal_L)
    shapes = [_mesh(v, f) for v, f in meshes_mm]
    n = len(shapes)
    trees = _trees(shapes)
    edges = [_longest_edge(m) for m in shapes]
    matrix = [[0] * n for _ in range(n)]
    pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            mi, mj = shapes[i], shapes[j]
            if len(mi.faces) == 0 or len(mj.faces) == 0:
                continue
            if trees[i] is None or trees[j] is None:
                continue
            if (np.any(mi.bounds[0] - t_mm > mj.bounds[1])
                    or np.any(mj.bounds[0] - t_mm > mi.bounds[1])):
                continue
            ci = mi.triangles_center
            cj = mj.triangles_center
            di, _ = _closest(ci, mj.vertices, mj.faces, trees[j], edges[j], limit=t_mm)
            dj, _ = _closest(cj, mi.vertices, mi.faces, trees[i], edges[i], limit=t_mm)
            near_i = di <= t_mm
            near_j = dj <= t_mm
            face_i = int(np.count_nonzero(near_i))
            face_j = int(np.count_nonzero(near_j))
            area_i = float(mi.area_faces[near_i].sum())
            area_j = float(mj.area_faces[near_j].sum())
            touch_area = min(area_i, area_j)

            vertex_limit = max(float(t_mm), 5.0)
            vi, _ = _closest(mi.vertices, mj.vertices, mj.faces, trees[j], edges[j], limit=vertex_limit)
            vj, _ = _closest(mj.vertices, mi.vertices, mi.faces, trees[i], edges[i], limit=vertex_limit)
            pooled = np.concatenate([vi[np.isfinite(vi)], vj[np.isfinite(vj)]])
            gap_min = float(pooled.min()) if pooled.size else float("inf")
            gap_p50 = float(np.percentile(pooled, 50)) if pooled.size else None

            contact = bool(face_i >= 1 and face_j >= 1 and touch_area >= min_touch_area_mm2)
            grazing = bool((not contact) and gap_min <= t_mm)
            if contact:
                matrix[i][j] = 1
                matrix[j][i] = 1
            pairs.append({
                "i": i, "j": j, "contact": contact, "grazing": grazing,
                "gap_min_mm": gap_min, "gap_p50_mm": gap_p50,
                "touch_area_mm2": touch_area,
                "touch_faces_i": face_i, "touch_faces_j": face_j,
            })
    return {"matrix": matrix, "pairs": pairs, "touch_mm": float(t_mm)}


# --------------------------------------------------------------------------------------
# freezing the draw manifests
# --------------------------------------------------------------------------------------

def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _read_lf(path):
    """Raw bytes with CRLF normalised to LF."""
    with open(path, "rb") as fh:
        return fh.read().replace(b"\r\n", b"\n")


def _write_bytes(path, data):
    with open(path, "wb") as fh:
        fh.write(data)


def _write_sidecar(path, digest):
    with open(path + ".sha256", "w", encoding="ascii", newline="\n") as fh:
        fh.write(digest + "  " + os.path.basename(path) + "\n")


def _json_bytes(obj):
    return (json.dumps(obj, indent=1) + "\n").encode("utf-8")


def _draw_key(entry):
    return (str(entry["form"]), str(entry["breakage"]))


def freeze_draws(draw_json_path, smoke_json_path, out_dir, expected_draw_sha256=None,
                 expected_smoke_sha256=None):
    """Freeze LF-normalised Stage 1 / Stage 2 draw manifests.  See the docstring.

    Verifies the LF SHA-256 of both inputs first (SystemExit(2), writing
    nothing, on a mismatch or an inconsistent smoke subset), then writes
    stage1_draw.json (5 breakages, accurate n and total_sherds),
    stage2_draw_25.json (Stage 1 plus, per form in draw order, the first 2
    band 6-10 and the first 2 remaining band 11-20 breakages) and
    stage2_draw_50.json (the full draw), each with a .sha256 sidecar.
    """
    draw_bytes = _read_lf(draw_json_path)
    smoke_bytes = _read_lf(smoke_json_path)
    for label, data, expected in (("draw", draw_bytes, expected_draw_sha256),
                                 ("smoke", smoke_bytes, expected_smoke_sha256)):
        if expected:
            got = _sha256(data)
            if got != str(expected).strip().lower():
                sys.stderr.write("%s: sha256 mismatch (expected %s, got %s); nothing written\n"
                                 % (label, expected, got))
                raise SystemExit(2)
    draw = json.loads(draw_bytes.decode("utf-8"))
    smoke = json.loads(smoke_bytes.decode("utf-8"))
    draw_entries = draw.get("breakages")
    smoke_entries = smoke.get("breakages")
    if not isinstance(draw_entries, list) or not draw_entries:
        raise SystemExit(2)
    if not isinstance(smoke_entries, list) or not smoke_entries:
        raise SystemExit(2)

    by_key = {}
    for e in draw_entries:
        by_key.setdefault(_draw_key(e), e)
    for e in smoke_entries:
        other = by_key.get(_draw_key(e))
        if other is None or [str(u) for u in other.get("uuids", [])] != [str(u) for u in e.get("uuids", [])]:
            sys.stderr.write("%s/%s: smoke breakage is not an identical draw entry; "
                             "nothing written\n" % _draw_key(e))
            raise SystemExit(2)

    stage1 = [json.loads(json.dumps(e)) for e in smoke_entries]
    stage1_keys = {_draw_key(e) for e in stage1}
    chosen = set(stage1_keys)
    by_form = {}
    for e in draw_entries:
        by_form.setdefault(str(e["form"]), []).append(e)
    for form, entries in by_form.items():
        for band, need in (("6-10", 2), ("11-20", 2)):
            pool = [e for e in entries if str(e.get("band")) == band]
            got = 0
            for e in pool:
                key = _draw_key(e)
                if key in chosen:
                    continue
                chosen.add(key)
                got += 1
                if got == need:
                    break
            if got < need:
                sys.stderr.write("form %s band %s has only %d/%d remaining breakages; nothing written\n"
                                 % (form, band, got, need))
                raise SystemExit(2)
    stage2 = [json.loads(json.dumps(e)) for e in draw_entries if _draw_key(e) in chosen]

    stage1_out = dict(smoke)
    stage1_out["breakages"] = stage1
    stage1_out["n"] = len(stage1)
    stage1_out["n_control"] = int(sum(bool(e.get("control")) for e in stage1))
    stage1_out["total_sherds"] = int(sum(len(e.get("uuids", [])) for e in stage1))

    stage2_out = dict(draw)
    stage2_out["breakages"] = stage2
    stage2_out["n"] = len(stage2)
    stage2_out["n_control"] = int(sum(bool(e.get("control")) for e in stage2))
    stage2_out["total_sherds"] = int(sum(len(e.get("uuids", [])) for e in stage2))

    os.makedirs(out_dir, exist_ok=True)
    result = {}
    for name, payload in (("stage1_draw.json", _json_bytes(stage1_out)),
                         ("stage2_draw_25.json", _json_bytes(stage2_out)),
                         ("stage2_draw_50.json", draw_bytes)):
        path = os.path.join(out_dir, name)
        _write_bytes(path, payload)
        digest = _sha256(payload)
        _write_sidecar(path, digest)
        key = name[:-5]
        result[key] = {"path": path, "sha256": digest}
        if name == "stage2_draw_50.json":
            result[key]["n"] = int(draw.get("n", len(draw_entries)))
            result[key]["total_sherds"] = int(sum(len(e.get("uuids", [])) for e in draw_entries))
        else:
            src = stage1_out if name == "stage1_draw.json" else stage2_out
            result[key]["n"] = src["n"]
            result[key]["total_sherds"] = src["total_sherds"]
    return result


# --------------------------------------------------------------------------------------
# zip reading and the prep CLI
# --------------------------------------------------------------------------------------

def _read_stl_member(zf, name):
    """One STL member as (vertices, faces); nothing is unpacked to disk."""
    loaded = trimesh.load(io.BytesIO(zf.read(name)), file_type="stl", process=True)
    if isinstance(loaded, trimesh.Scene):
        loaded = loaded.dump(concatenate=True)
    return (np.asarray(loaded.vertices, dtype=np.float64).reshape(-1, 3),
            np.asarray(loaded.faces, dtype=np.int64).reshape(-1, 3))


def _zip_folder_members(zf):
    """(form, breakage) -> {uuid stem: exact member path} for exact form/BB/*.stl members."""
    out = {}
    for name in zf.namelist():
        parts = name.replace("\\", "/").split("/")
        if len(parts) != 3 or not parts[2].lower().endswith(".stl"):
            continue
        out.setdefault((parts[0], parts[1]), {})[parts[2][:-4]] = name
    return out


def _zip_folder_sets(zf):
    """(form, breakage) -> set of uuid stems of its exact form/BB/uuid.stl members."""
    return {k: set(v.keys()) for k, v in _zip_folder_members(zf).items()}


def _parse_only(items):
    """'class_N/BB' arguments -> a set of (form, breakage) pairs."""
    if not items:
        return None
    out = set()
    for item in items:
        parts = item.replace("\\", "/").strip("/").split("/")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            raise ValueError("--only wants class_N/BB, got %r" % (item,))
        out.add((parts[0], parts[1]))
    return out


def _select(draw, only):
    """The drawn breakages to process, in draw order."""
    entries = draw.get("breakages") if isinstance(draw, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError("draw has no non-empty 'breakages' list")
    if not only:
        return entries
    drawn = {(str(e["form"]), str(e["breakage"])) for e in entries}
    unknown = sorted(only - drawn)
    if unknown:
        raise ValueError("--only not in the draw: " + ", ".join(f + "/" + b for f, b in unknown))
    return [e for e in entries if (str(e["form"]), str(e["breakage"])) in only]


def _prep_problems(entries, clean_zip):
    """Every reason the prep run cannot be written, as human-readable lines."""
    try:
        with zipfile.ZipFile(clean_zip) as zf:
            folders = _zip_folder_sets(zf)
    except (OSError, zipfile.BadZipFile) as exc:
        return ["cannot read the clean zip: %s" % (exc,)]
    bad = []
    for e in entries:
        form, bb = str(e["form"]), str(e["breakage"])
        uuids = [str(u) for u in e.get("uuids", [])]
        key = (form, bb)
        members = folders.get(key)
        if members is None:
            bad.append("%s/%s: no folder in the clean zip" % key)
            continue
        if not uuids:
            bad.append("%s/%s: the draw lists no uuids" % key)
            continue
        if len(set(uuids)) != len(uuids):
            bad.append("%s/%s: the draw repeats a uuid" % key)
            continue
        if set(uuids) != members:
            missing = sorted(set(uuids) - members)
            extra = sorted(members - set(uuids))
            bad.append("%s/%s: draw uuids != zip folder members (%d missing e.g. %s; "
                       "%d extra e.g. %s)" % (key + (len(missing),
                                                    missing[0] if missing else "-",
                                                    len(extra),
                                                    extra[0] if extra else "-")))
        if "sherds" not in e or e["sherds"] is None:
            bad.append("%s/%s: missing required sherds field" % key)
        else:
            try:
                claimed = int(e["sherds"])
            except (TypeError, ValueError):
                bad.append("%s/%s: sherds field is not a number (%r)" % (key + (e["sherds"],)))
            else:
                if claimed != len(uuids):
                    bad.append("%s/%s: draw says %d sherds but lists %d uuid(s)"
                               % (key + (claimed, len(uuids))))
    return bad


def _write_obj(path, v, f):
    """One mesh as an OBJ, 9 decimals so a pose round trip stays below 1e-6 mm."""
    with open(path, "w", encoding="ascii", newline="\n") as fh:
        for p in v:
            fh.write("v %.9f %.9f %.9f\n" % (float(p[0]), float(p[1]), float(p[2])))
        for t in f:
            fh.write("f %d %d %d\n" % (int(t[0]) + 1, int(t[1]) + 1, int(t[2]) + 1))


def _write_contact_graph(path, matrix):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for row in matrix:
            fh.write(" ".join(str(int(x)) for x in row) + "\n")


def _write_contact_pairs(path, pairs):
    fields = ["i", "j", "contact", "grazing", "gap_min_mm", "gap_p50_mm",
              "touch_area_mm2", "touch_faces_i", "touch_faces_j"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, delimiter="\t",
                                extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for pair in pairs:
            row = dict(pair)
            for key in ("gap_min_mm", "gap_p50_mm", "touch_area_mm2"):
                val = row.get(key)
                row[key] = "" if val is None else "%.6f" % float(val)
            writer.writerow(row)


def _cmd_audit_forms(args):
    """audit-forms: whole-form symmetry table, JSON and one render per form."""
    out = args.out
    try:
        zf = zipfile.ZipFile(args.ceramic_zip)
    except (OSError, zipfile.BadZipFile) as exc:
        print("cannot read the ceramic zip: %s" % (exc,), file=sys.stderr)
        return 2
    with zf:
        groups = _form_groups(zf)
        if not groups:
            print("no mesh members in %s" % (args.ceramic_zip,), file=sys.stderr)
            return 2
        os.makedirs(out, exist_ok=True)
        os.makedirs(os.path.join(out, "renders"), exist_ok=True)
        rows = []
        for form in sorted(groups):
            v, f = _load_group(zf, groups[form])
            if len(v) == 0 or len(f) == 0:
                print("%s: no usable triangles, skipped" % (form,), file=sys.stderr)
                continue
            audit = audit_whole_form(v, f, nominal_L=args.nominal_L)
            row = {"form": form}
            row.update(audit)
            rows.append(row)
            png = os.path.join(out, "renders", _form_png_name(form) + ".png")
            render_whole_form(v, f, audit, form, png)
            p90p = audit["rad_dev_p90_pct_L"]
            print("%s: %s, rad p90 %s%% L, wall %s" % (
                form, audit["suggested_scope"],
                "n/a" if p90p is None else "%.3f" % p90p, audit["wall_pct_L"]))
        if not rows or len(rows) != len(groups):
            print("audit-forms: %d of %d form group(s) usable; failing (incomplete scope report)"
                  % (len(rows), len(groups)), file=sys.stderr)
            return 2
        expected = getattr(args, "expected_forms", None)
        if expected is not None and len(rows) != int(expected):
            print("audit-forms: expected %d forms, got %d; failing"
                  % (int(expected), len(rows)), file=sys.stderr)
            return 2
    _write_forms_tsv(os.path.join(out, "forms_symmetry.tsv"), rows)
    payload = {"meta": {"nominal_L": float(args.nominal_L),
                        "ceramic_zip": os.path.abspath(args.ceramic_zip),
                        "n_forms": len(rows)},
               "forms": rows}
    with open(os.path.join(out, "forms_symmetry.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(payload, fh, indent=1)
        fh.write("\n")
    print("%d forms -> %s" % (len(rows), out))
    return 0


def _form_groups(zf):
    """form -> mesh member names; the form is a class_N path part or the stem."""
    groups = {}
    for name in zf.namelist():
        low = name.lower()
        if not low.endswith((".stl", ".obj", ".ply")):
            continue
        parts = name.replace("\\", "/").split("/")
        stem = os.path.splitext(parts[-1])[0]
        form = None
        for part in parts[:-1]:
            if re.match(r"^class[_-]?\d+$", part, re.IGNORECASE):
                form = part
                break
        if form is None:
            if re.match(r"^class[_-]?\d+$", stem, re.IGNORECASE):
                form = stem
            else:
                form = parts[0] if len(parts) >= 2 else stem
        groups.setdefault(form, []).append(name)
    return groups


def _form_png_name(form):
    """class_N.png when the form is class-like, else a sanitised name."""
    m = re.match(r"^class[_-]?(\d+)$", form, re.IGNORECASE)
    if m:
        return "class_" + m.group(1)
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", form)


def _load_group(zf, names):
    """Concatenate every mesh member of one form into (vertices, faces)."""
    verts, faces, offset = [], [], 0
    for name in names:
        ext = os.path.splitext(name)[1].lower()
        loaded = trimesh.load(io.BytesIO(zf.read(name)), file_type=ext[1:], process=True)
        if isinstance(loaded, trimesh.Scene):
            loaded = loaded.dump(concatenate=True)
        if not hasattr(loaded, "faces") or len(loaded.faces) == 0:
            continue
        v = np.asarray(loaded.vertices, dtype=np.float64).reshape(-1, 3)
        f = np.asarray(loaded.faces, dtype=np.int64).reshape(-1, 3)
        verts.append(v)
        faces.append(f + offset)
        offset += len(v)
    if not verts:
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    return np.vstack(verts), np.vstack(faces)


def _tsv_value(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple, np.ndarray)):
        return ";".join("%.6f" % float(x) for x in np.asarray(value).ravel())
    if isinstance(value, (bool, np.bool_)):
        return "True" if value else "False"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        return "%.6f" % float(value)
    return str(value)


def _write_forms_tsv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("form\t" + "\t".join(FORM_KEYS) + "\n")
        for row in rows:
            fh.write(str(row["form"]) + "\t"
                     + "\t".join(_tsv_value(row.get(k)) for k in FORM_KEYS) + "\n")


def _cmd_freeze_draws(args):
    """freeze-draws: LF-normalised Stage 1 / Stage 2 manifests with sidecars."""
    result = freeze_draws(args.draw, args.smoke, args.out,
                          expected_draw_sha256=args.draw_sha,
                          expected_smoke_sha256=args.smoke_sha)
    for name, info in result.items():
        print("%s: n=%s, %s sherds, sha256 %s" % (name, info.get("n"),
                                                 info.get("total_sherds"),
                                                 info["sha256"]))
    return 0


def _cmd_prep_breakages(args):
    """prep-breakages: posed meshes, GT transforms and contact graphs for a draw."""
    try:
        with open(args.draw, encoding="utf-8") as fh:
            draw = json.load(fh)
        entries = _select(draw, _parse_only(args.only))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("bad draw or arguments: %s" % (exc,), file=sys.stderr)
        return 2
    problems = _prep_problems(entries, args.clean_zip)
    if problems:
        for line in problems:
            print(line, file=sys.stderr)
        print("nothing written (exit 2)", file=sys.stderr)
        return 2

    os.makedirs(args.out, exist_ok=True)
    with zipfile.ZipFile(args.clean_zip) as zf:
        folder_members = _zip_folder_members(zf)
        for entry in entries:
            form, bb = str(entry["form"]), str(entry["breakage"])
            uuids = [str(u) for u in entry["uuids"]]
            member_map = folder_members[(form, bb)]
            meshes_raw = [_read_stl_member(zf, member_map[u])
                          for u in uuids]
            graph = build_contact_graph
            first = _pose_and_graph(meshes_raw, graph, args)
            bdir = os.path.join(args.out, form + "_" + bb)
            os.makedirs(bdir, exist_ok=True)
            _write_contact_graph(os.path.join(bdir, "contact_graph.txt"), first["graph"]["matrix"])
            _write_contact_pairs(os.path.join(bdir, "contact_pairs.tsv"), first["graph"]["pairs"])
            repeats = []
            for r in range(int(args.repeats)):
                rep = "rep_%02d" % (r + 1)
                p = pose_breakage(meshes_raw, seed=int(args.seed) + r, nominal_L=args.nominal_L)
                rdir = os.path.join(bdir, rep)
                os.makedirs(os.path.join(rdir, "Mesh"), exist_ok=True)
                os.makedirs(os.path.join(rdir, "GT"), exist_ok=True)
                for uuid, (v, f), G in zip(uuids, p["meshes_posed"], p["GT_T_list"]):
                    _write_obj(os.path.join(rdir, "Mesh", uuid + "_Mesh.obj"), v, f)
                    write_gt_t(os.path.join(rdir, "GT", uuid + "_T.txt"), G)
                repeats.append({"repeat": rep, "seed": int(args.seed) + r,
                                "max_roundtrip_err_mm": p["max_roundtrip_err_mm"]})
            meta = {
                "form": form, "breakage": bb, "band": entry.get("band"),
                "control": entry.get("control"), "n_sherds": len(uuids), "uuids": uuids,
                "nominal_L": float(args.nominal_L),
                "L_raw": first["pose"]["L_raw"],
                "scale_to_mm": first["pose"]["scale_to_mm"],
                "center_raw": first["pose"]["center_raw"],
                "touch_frac": 0.295 / 65.0,
                "touch_mm": first["graph"]["touch_mm"],
                "min_touch_area_mm2": 5.0,
                "seed": int(args.seed), "repeats": repeats,
                "contact_edges": int(sum(sum(row) for row in first["graph"]["matrix"]) // 2),
                "grazing_pairs": [[p["i"], p["j"]] for p in first["graph"]["pairs"] if p["grazing"]],
            }
            with open(os.path.join(bdir, "breakage_meta.json"), "w", encoding="utf-8",
                      newline="\n") as fh:
                json.dump(meta, fh, indent=1)
                fh.write("\n")
            print("%s/%s: %d sherds, %d contact edges, %d grazing -> %s" % (
                form, bb, len(uuids), meta["contact_edges"],
                len(meta["grazing_pairs"]), bdir))
    return 0


def _pose_and_graph(meshes_raw, graph_fn, args):
    """The mm pose (seed 0 stream is not used here) and contact graph of one breakage."""
    pose = pose_breakage(meshes_raw, seed=int(args.seed), nominal_L=args.nominal_L)
    return {"pose": pose, "graph": graph_fn(pose["meshes_mm"], nominal_L=args.nominal_L)}


# --------------------------------------------------------------------------------------
# command line
# --------------------------------------------------------------------------------------

def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Whole-form symmetry pre-gate and frozen Barone truth/contact builder "
                    "(see the module docstring).")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("audit-forms",
                       help="audit the 5 intact forms and render one plate each")
    p.add_argument("--ceramic-zip", required=True, help="Ceramic_objects.zip")
    p.add_argument("--out", required=True, help="output directory")
    p.add_argument("--nominal-L", type=float, default=250.0,
                   help="nominal assembled length in mm (default 250.0)")
    p.add_argument("--expected-forms", type=int, default=None,
                   help="fail non-zero unless exactly this many forms are audited")
    p.set_defaults(func=_cmd_audit_forms)

    p = sub.add_parser("freeze-draws", help="freeze LF Stage 1 / Stage 2 manifests")
    p.add_argument("--draw", required=True, help="draw.json")
    p.add_argument("--smoke", required=True, help="draw-smoke.json")
    p.add_argument("--out", required=True, help="output directory")
    p.add_argument("--draw-sha", default=None, help="expected LF sha256 of draw.json")
    p.add_argument("--smoke-sha", default=None, help="expected LF sha256 of draw-smoke.json")
    p.set_defaults(func=_cmd_freeze_draws)

    p = sub.add_parser("prep-breakages", help="pose breakages and build contact graphs")
    p.add_argument("--clean-zip", required=True, help="uneroded_dataset.zip")
    p.add_argument("--draw", required=True, help="draw manifest")
    p.add_argument("--out", required=True, help="output directory")
    p.add_argument("--nominal-L", type=float, default=250.0)
    p.add_argument("--seed", type=int, default=20261207)
    p.add_argument("--repeats", type=int, default=2)
    p.add_argument("--only", nargs="+", metavar="class_N/BB", default=None,
                   help="prepare only these breakages")
    p.set_defaults(func=_cmd_prep_breakages)

    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
