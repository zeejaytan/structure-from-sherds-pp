"""Independent check of common balls and central contact in a saved example."""

from functools import lru_cache
import numpy as np
from scipy.spatial.transform import Rotation
from sherd_fit.geometry import Mesh, move


def intersections(mesh, centre, basis, offsets):
    """Line/triangle intersections along local x. Compute barycentric weights in yz."""
    xyz = (mesh.v-centre) @ basis.T
    tri = xyz[mesh.f]
    lo, hi = np.min(offsets, axis=0), np.max(offsets, axis=0)
    keep = (tri[:, :, 1:].min(axis=1) <= hi).all(axis=1)
    keep &= (tri[:, :, 1:].max(axis=1) >= lo).all(axis=1)
    a, b, c = tri[keep].transpose(1, 0, 2)
    b = b-a
    c = c-a
    det = b[:, 1]*c[:, 2] - b[:, 2]*c[:, 1]
    valid = np.abs(det) > 1.e-12
    with np.errstate(divide="ignore", invalid="ignore"):
        for u, v in offsets:
            s = ((u-a[:, 1])*c[:, 2] - (v-a[:, 2])*c[:, 1])/det
            t = ((v-a[:, 2])*b[:, 1] - (u-a[:, 1])*b[:, 2])/det
            q = valid & (s >= 0) & (t >= 0) & (s+t <= 1)
            yield a[q, 0]+s[q]*b[q, 0]+t[q]*c[q, 0], det[q]


def crosscheck(entries, data, pairs):
    """Verify every overlap by parity and sample the centre cut of each
    reported join. This compares the two surfaces where the solver proposes
    contact. It is independent of the solver's sampled signed-gap estimate,
    but not an independent selection of joins or section positions.
    """
    rng = np.random.default_rng(781826)
    inventory = {p["id"]: p for p in data["pieces"]}

    @lru_cache(maxsize=20)
    def position(key, side):
        p = inventory[key]
        e = entries[p["file"]]
        m = Mesh.read(e.mesh)
        pose = np.array(p["pose"]) @ e.transform if side == "fit" else np.loadtxt(e.reference)
        return Mesh(move(pose, m.v), m.f)

    passed = 0
    for pair in pairs:
        for field in ("fit", "reference"):
            hit = pair[field]
            if hit["status"] != "inside":
                continue
            centre = np.asarray(hit["point"])
            for name in pair["ids"]:
                mesh = position(name, field)
                for axes in Rotation.random(3, random_state=rng).as_matrix():
                    dist, _ = next(intersections(mesh, centre, axes, [[0., 0.]]))
                    if not ((dist > 0).sum()%2 and (dist < 0).sum()%2):
                        raise ValueError(f"parity disagrees for {field} {name} {dist}")
                    if np.min(abs(dist)) + 1.e-8 < hit["radius_mm"]:
                        raise ValueError("surface intersects tested common ball")
                    passed += 2
    print("Confirmed", passed, "rays", flush=True)
    links = []
    for group in data["groups"]:
        for c in group["contacts"]:
            sec, centre = c["section"], np.array(c["centre_mm"])
            # Sample the central half of the wall at the actual section.
            offsets = [[0., z*sec["width_mm"]] for z in np.linspace(-.25, .25, 11)]
            found = []
            for key, face in ((c["a"], 1.), (c["b"], -1.)):
                xs = []
                mesh = position(key, "fit")
                for d, det in intersections(mesh, centre, np.array(sec["basis"]), offsets):
                    # The nearest crossing must face the other piece. Never
                    # reach through a wall to force a pair on the far side.
                    if not len(d):
                        xs.append(None)
                        continue
                    i = np.argmin(abs(d))
                    xs.append(float(d[i]) if det[i]*face > 0 and abs(d[i]) < 5. else None)
                found.append(xs)
            values = [b-a for a, b in zip(*found) if a is not None and b is not None]
            links.append(dict(join=c["id"], offsets=offsets, crossings=found, n=len(values),
                              gap=float(np.median(values)) if len(values) >= 6 else None))
    gaps = np.array([x["gap"] for x in links if x["gap"] is not None])
    print("Central cut", len(gaps), "of", len(links), "paired.",
          "abs<.25,.50,1.0", [int(sum(abs(gaps) < t)) for t in (.25,.5,1.)],
          "limits", (min(gaps), max(gaps)) if len(gaps) else None)
    return dict(tray=data["tray"], confirmed_rays=passed, links=links)
