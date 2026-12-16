"""Views through a measured join. All geometry comes from the final poses."""

import numpy as np

from .geometry import Mesh, move
from .render import render


def plane(mesh, offset, radius):
    """Intersect actual triangles with y=offset, returning local x,z lines.

    Keep open contours open. A vertex on the plane belongs to one side
    only. This avoids duplicate segments and never interpolates across a hole.
    Coordinates travel as integers in thousandths of a millimetre.
    """
    signed = mesh.v[:, 1] - offset
    side = (signed >= 0)[mesh.f]
    keep = side.any(axis=1) & ~side.all(axis=1)
    face, side = mesh.f[keep], side[keep]
    if not len(face):
        return []
    # Exactly two edges of a triangle cross the plane.
    other = [1, 2, 0]
    crosses = side != side[:, other]
    i = face[crosses]
    j = face[:, other][crosses]
    t = signed[i] / (signed[i]-signed[j])
    p = mesh.v[i] + t[:, None]*(mesh.v[j]-mesh.v[i])
    lines = p[:, [0, 2]].reshape(-1, 2, 2)
    visible = (lines.max(axis=1) >= -radius) & (lines.min(axis=1) <= radius)
    lines = lines[visible.all(axis=1)]
    return np.rint(lines.ravel()*1000).astype(int).tolist()


def detail(contact, meshes, profile, background, encode):
    # The first axis points across the fracture from A to B. The second
    # runs along the break. The third is locally normal to the finished wall.
    info = contact["section"]
    basis = np.asarray(info["basis"])
    centre = np.array(contact["centre_mm"])
    width = float(np.clip(info["width_mm"]*7, 24, 74))
    px = {"quick": 384, "standard": 540, "fine": 720}[profile]
    size = (px, px*2//3)
    scale = px/width
    scene = []
    for key in (contact["a"], contact["b"]):
        mesh, pose, colour = meshes[key]
        local = Mesh((move(pose, mesh.v)-centre) @ basis.T, mesh.f)
        scene.append((local, np.eye(4), colour))
    images = []
    for side in (90., -90.):
        img, _ = render(scene, size, 0., side, background=background,
                        samples=2 if profile == "fine" else 1,
                        scale=scale, focus=np.zeros(3))
        images.append(encode(img))
    stations = np.clip(info["offsets_mm"], -.24*width, .24*width)
    levels = sorted({0., *(round(float(v), 3) for v in stations if abs(v) >= .8)})
    sections = [dict(offset=h, lines=[plane(m, h, .53*width) for m, _, _ in scene])
                for h in levels]
    return dict(width=width, images=images, sections=sections)
