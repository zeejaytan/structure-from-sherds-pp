"""Vessel size and repeated-form stress tests with separate hidden answers.

A shell with a solid foot and an open rim is partitioned in a smoothly warped
3D coordinate system. Each piece is meshed independently on a different grid.
There is a small gap at each fracture, independent wear and measurement noise.
This is controlled geometry, not a mechanical model of firing or fracture.
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes
import trimesh

from hpc.analysis.tray_trials import Entry, _anonymous, write_ply
from sherd_fit.geometry import Mesh, unit


HEIGHT = 231.
OUTER = PchipInterpolator(
    [0, 5, 10, 24, 60, 96, 139, 173, 193, 213, 223, 228, 231],
    [53, 53, 51, 60, 78, 86, 80, 58, 38, 33, 34, 38, 38])


def _section(z, angle):
    z = np.clip(z, 0., HEIGHT)
    radius = (OUTER(z) + 1.6*np.sin(2*angle + .007*z)
              + .38*np.cos(.084*z-3*angle) + .15*np.cos(z*.75))
    thick = (5.7 + .6*np.cos(.039*z) + .32*np.sin(3*angle + .032*z)
             + .12*np.sin(.18*z + angle))
    return radius, thick


def _wall(x, y, z):
    radius, thickness = _section(z, np.arctan2(y, x))
    outside = np.hypot(x, y) - radius
    inner = np.minimum(-outside-thickness, z-8.)
    return np.maximum(np.maximum(-z, z-HEIGHT), np.maximum(outside, inner))


def _cloud():
    """Dense, independent design samples for cell extents and adjacency."""
    z, phi = np.meshgrid(np.arange(0., HEIGHT+.1, .7), np.arange(0., 2*np.pi, .009))
    z, phi = z.ravel(), phi.ravel()
    radius, thickness = _section(z, phi)

    def ring(t):
        r = radius - t*thickness
        return np.column_stack([r*np.cos(phi), r*np.sin(phi), z])

    xy = np.mgrid[-54:55:.7, -54:55:.7].reshape(2, -1).T
    xy = xy[np.linalg.norm(xy, axis=1) <= 51]

    def base(h):
        return np.column_stack([xy, np.full(len(xy), h)])
    return (np.vstack([ring(.5), base(4)]),
            np.vstack([ring(0.), ring(1.), base(0), base(8)]))


def _warp(x, phase):
    """Continuous perturbation at three wavelengths, shared only in generation."""
    a, b, c = x.T
    result = x.copy()
    for k, (u, v, w) in enumerate(((a, b, c), (b, c, a), (c, a, b))):
        t = phase[k]
        result[:, k] += (2.1*np.sin(.085*v-.046*w+t[0])
                         + .72*np.cos(.24*w+.12*u-.17*v+t[1])
                         + .21*np.sin(.68*v-.35*u+.44*w+t[2])
                         + .09*np.cos(1.45*w+.74*u+.26*v+t[3]))
    return result


def _design(count, rng):
    surface, outer = _cloud()
    phase = rng.uniform(0., 2*np.pi, (3, 4))
    # Choose spread-out seed locations on the shell, not in the hollow.
    pool = surface[rng.choice(len(surface), 12000, replace=False)]
    d = np.full(len(pool), np.inf)
    sites = []
    for i in range(count):
        pick = rng.integers(len(pool)) if not i else rng.choice(np.flatnonzero(d > d.max()*.58))
        sites.append(pool[pick])
        d = np.minimum(d, np.square(pool-pool[pick]).sum(axis=1))
    sites = np.array(sites)
    tree = cKDTree(sites)
    dist, idx = tree.query(_warp(surface, phase), k=2)
    close = np.diff(dist, axis=1)[:, 0] < 1.
    pairs = np.sort(idx[close], axis=1)
    counts = np.zeros((count, count), dtype=int)
    np.add.at(counts, tuple(pairs.T), 1)
    graph = (counts + counts.T >= 12).astype(int)
    samples = np.vstack([surface, outer])
    owners = np.concatenate([idx[:, 0], tree.query(_warp(outer, phase))[1]])
    boxes = []
    for i in range(count):
        cloud = samples[owners == i]
        boxes.append((cloud.min(axis=0)-6, cloud.max(axis=0)+6))
    return sites, phase, boxes, graph


def _cell(task):
    entry, seed, sites, phase, box, erosion, noise = task
    rng = np.random.default_rng(seed)
    step = rng.uniform(.52, .62)
    lo, hi = box
    lo = lo + rng.uniform(0., step, 3)
    axes = [np.arange(a, b, step) for a, b in zip(lo, hi)]
    x, y, z = np.ix_(*axes)
    shell = _wall(x, y, z)
    at = np.nonzero(shell < step*2.)
    points = np.column_stack([axis[j] for axis, j in zip(axes, at)])
    sample = _warp(points, phase)
    i = entry.number-1
    distance, other = cKDTree(sites).query(sample, k=2)
    rival = np.where(other[:, 0] == i, other[:, 1], other[:, 0])
    separation = unit(sites[rival]-sites[i])
    cut = np.sum((sample-.5*(sites[rival]+sites[i]))*separation, axis=1)
    # Remove a little material independently on each side of the break.
    a, b, c = points.T
    wear = erosion*(1.+.35*np.sin(.46*a+.38*c+seed%11)
                    +.23*np.cos(.31*b-.18*a+seed%23))
    shell[at] = np.maximum(shell[at], cut+wear)
    for axis in range(3):
        if shell.take([0, -1], axis=axis).min() <= 0:
            raise ValueError(f"cell {i} clipped by its test box")
    v, f, _, _ = marching_cubes(-shell.astype(np.float32), level=0.,
                                spacing=(step,)*3, allow_degenerate=False)
    m = trimesh.Trimesh(np.asarray(v, dtype=float)+lo, f, process=False)
    if m.body_count > 1:
        components = sorted(m.split(only_watertight=False), key=lambda x: -x.area)
        if components[0].area < .992*m.area:
            raise ValueError(f"cell {i} has disconnected components")
        m = components[0]
    if not m.is_watertight:
        raise ValueError(f"cell {i} has no closed surface")
    if m.volume < 0:
        m.invert()
    xyz = np.asarray(m.vertices) + rng.normal(0., noise, m.vertices.shape)
    write_ply(entry.mesh, Mesh(xyz, np.asarray(m.faces)))
    return entry


def make_tray(folder, count, seed, workers, limit=None, erosion=.09, noise=.012, copies=1):
    """All copies share one form. Count and optional limit are per vessel."""
    if copies < 1 or not 2 <= count <= 200 or limit is not None and not 1 <= limit <= count:
        raise ValueError("invalid simulated tray size")
    folder = Path(folder)
    hidden = folder.with_name(folder.name + "-truth")
    folder.mkdir()
    hidden.mkdir()
    identity = hidden / "identity.txt"
    np.savetxt(identity, np.eye(4))
    rng = np.random.default_rng(seed)
    tasks, graphs = [], {}
    for i in range(copies):
        tag = f"Simulated-{count}" if copies == 1 else f"Twin-{i+1}"
        sites, phase, boxes, graphs[tag] = _design(count, rng)
        for ix in rng.permutation(count)[:limit]:
            path = hidden / f"cell-{i}-{ix}.ply"
            entry = Entry(tag, int(ix)+1, path, identity, "")
            tasks.append((entry, int(rng.integers(2**62)), sites, phase, boxes[ix], erosion, noise))
    # Interleave identical forms before generating anonymous poses or filenames.
    # Keep the original single-vessel draw order and random stream intact.
    if copies > 1:
        tasks = [tasks[k] for k in rng.permutation(len(tasks))]
    for k, task in enumerate(tasks, 1):
        task[0].anonymous = f"scan-{k:03}.ply"
    with ProcessPoolExecutor(workers) as pool:
        pieces = list(pool.map(_cell, tasks))
        tasks = [(p, folder, int(rng.integers(2**62))) for p in pieces]
        entries = list(pool.map(_anonymous, tasks))
    return {e.anonymous: e for e in entries}, graphs
