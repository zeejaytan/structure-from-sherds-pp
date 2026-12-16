"""Independent check of the spatial accuracy of nominal reference positions.

This is a post-fit diagnostic. Use the unaltered source OBJ coordinates, raw
reference transforms and the frozen placements. A witness is a point enclosed
by *both* closed surfaces, with its shortest distance to every triangle checked.
The test establishes specific overlaps, never the absence of others.
"""

from functools import lru_cache
import json

import numpy as np
from scipy.spatial import cKDTree
import trimesh

from sherd_fit.geometry import Mesh, dot, move, unit


def _clearance(tri, p):
    """Shortest distance even with collapsed triangles in the release."""
    a, b, c = tri.transpose(1, 0, 2)
    normal = np.cross(b-a, c-a)
    nn = dot(normal, normal)
    inside = nn > 1.e-25
    best = np.inf
    for left, right in ((a, b), (b, c), (c, a)):
        edge = right-left
        inside &= dot(np.cross(edge, p-left), normal) >= 0.
        fraction = np.clip(dot(p-left, edge) / np.maximum(dot(edge, edge), 1.e-30), 0., 1.)
        q = left + fraction[:, None]*edge - p
        best = min(best, np.min(dot(q, q)))
    if inside.any():
        height = dot((p-a)[inside], normal[inside])
        best = min(best, np.min(height**2 / nn[inside]))
    return float(np.sqrt(best))


def _depth(m, p):
    # Signed solid angle, summed in double precision. Also check the exact
    # closest triangle for this point, independently of the coarse screen.
    tri = m.v[m.f]
    a, b, c = unit(tri-p).transpose(1, 0, 2)
    w = np.arctan2(dot(a, np.cross(b, c)), 1+dot(a, b)+dot(b, c)+dot(c, a))
    return dict(winding=float(w.sum()/(2*np.pi)),
                distance=_clearance(tri, p))


def _coarse(mesh):
    points, normals, _ = mesh.sample(26000, seed=875329)
    return points, normals, cKDTree(points)


def _interior(a, b, depths=(2.4, 1.5, .8)):
    x, nx, _ = a
    y, ny, tree = b
    # Propose samples a little inside the first piece. The orientation
    # screen is cheap and imperfect. It never establishes a witness.
    d, _ = tree.query(x, distance_upper_bound=12.)
    keep = d < 12.
    x, nx = x[keep], nx[keep]
    for depth in depths:
        p = x - nx*depth
        d, k = tree.query(p)
        height = dot(y[k]-p, ny[k])
        if len(p):
            i = np.argmax(height)
            if height[i] > .25:
                yield min(height[i], depth), p[i]


def _section(ax, mesh, p, basis, color):
    obj = trimesh.Trimesh(mesh.v, mesh.f, process=False)
    cut = trimesh.intersections.mesh_plane(obj, basis[2], p)
    from matplotlib.collections import LineCollection
    lines = (cut-p) @ basis[:2].T
    ax.add_collection(LineCollection(lines, colors=color, linewidths=1.6))


def _basis(a, p, change):
    x = unit(move(change, p) - p)
    k = np.argsort(np.linalg.norm(a.v-p, axis=1))[:160]
    local = np.linalg.eigh(np.cov(a.v[k].T))[1]
    z = unit(np.cross(x, local[:, np.argmin(np.abs(x @ local))]))
    return np.array([x, np.cross(z, x), z])


def _row(axes, row, a, b, after, basis):
    p = np.array(row["point"])
    for k, (ax, other) in enumerate(zip(axes, (b, after))):
        ax.set(xlim=(-14, 14), ylim=(-7, 7), aspect="equal")
        ax.set_facecolor("#fffefa")
        ax.set_xticks([-10, -5, 0, 5, 10])
        ax.set_yticks([-5, 0, 5])
        ax.tick_params(labelsize=8, colors="#55655f")
        for spine in ax.spines.values():
            spine.set_edgecolor("#d0d3ca")
        ax.grid(lw=.4, color="#deded6")
        _section(ax, a, p, basis, "#126257")
        _section(ax, other, p, basis, "#bb562d")
        ax.scatter(0, 0, s=12, c="#5a2349", zorder=10)
        radius = row["clearance"]
        from matplotlib.patches import Circle
        ax.add_patch(Circle((0, 0), radius, facecolor="#85487222",
                            edgecolor="#854872", linestyle="--", lw=1))
        name = row["source"]
        ax.set_title(f"Pot {name}    /    {row['a']:02} and {row['b']:02}"
                     + (f"     ·     {radius:.2f} mm inside both" if k == 0 else
                        "     ·     same cut through the first sherd"),
                     loc="left", fontsize=10, weight="bold", color="#233f36")


def inspect_references(snapshot, entries, out, sources=("F", "G", "H", "I")):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    frozen = json.loads(snapshot.read_text())
    groups = frozen["groups"]

    @lru_cache(maxsize=40)
    def raw(name):
        e = entries[name]
        m = Mesh.read(e.mesh)
        pose = np.loadtxt(e.reference)
        ref = Mesh(move(pose, m.v), m.f)
        return m, pose, ref, _coarse(ref)

    records, pictures = [], []
    for source in sources:
        candidates = []
        for g in groups:
            for a, b in g["links"]:
                if entries[a].source != source or entries[b].source != source:
                    continue
                da, db = raw(a)[3], raw(b)[3]
                for score, p in (*_interior(da, db), *_interior(db, da)):
                    candidates.append((score, a, b, p, g))
        # Show one strong example per source. No estimate of prevalence.
        best = None
        for _, a, b, p, g in sorted(candidates, key=lambda row: -row[0])[:24]:
            _, ta, left, _ = raw(a)
            original, tb, right, _ = raw(b)
            d1, d2 = _depth(left, p), _depth(right, p)
            radius = min(d1["distance"], d2["distance"])
            if (min(abs(d1["winding"]), abs(d2["winding"])) < .98
                    or radius < .35 or (best and radius <= best[0]["clearance"])):
                continue
            fa = np.asarray(g["members"][a]) @ entries[a].transform
            fb = np.asarray(g["members"][b]) @ entries[b].transform
            relative = ta @ np.linalg.inv(fa) @ fb
            after = Mesh(move(relative, original.v), original.f)
            d3 = _depth(after, p)
            if abs(d3["winding"]) > .02:
                continue
            row = dict(source=source, a=entries[a].number, b=entries[b].number,
                       point=p.tolist(), reference=[d1, d2], fitted_second=d3, clearance=radius,
                       watertight=[bool(trimesh.Trimesh(m.v, m.f, process=False).is_watertight)
                                   for m in (left, right)])
            best = row, left, right, after, _basis(left, p, relative @ np.linalg.inv(tb))
        if best:
            records.append(best[0])
            pictures.append(best)
        raw.cache_clear()
    (out/"reference-sections.json").write_text(json.dumps(records, indent=2, allow_nan=False)+"\n")
    if not records:
        return
    fig, axes = plt.subplots(len(records), 2, squeeze=False, figsize=(12, 3.35*len(records)+1.1))
    fig.patch.set_facecolor("#f6f5f0")
    fig.subplots_adjust(left=.05, right=.98, bottom=.45/fig.get_figheight(),
                        top=1-1./fig.get_figheight(), hspace=.28, wspace=.1)
    fig.text(.05, 1-.28/fig.get_figheight(), "Supplied positions", fontsize=16, weight="bold")
    fig.text(.54, 1-.28/fig.get_figheight(), "Sherd Fit", fontsize=16, weight="bold")
    fig.text(.05, 1-.57/fig.get_figheight(),
             "Sections in millimetres. Green holds the first sherd fixed. Orange is the second sherd. "
             "The circle marks the tested region.", fontsize=10)
    for ax, data in zip(axes, pictures):
        _row(ax, *data)
    fig.savefig(out/"reference-sections.png", dpi=155)
    plt.close(fig)
