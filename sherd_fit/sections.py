"""Views through a measured join. All geometry comes from the final poses."""

import numpy as np

from .geometry import Mesh, move
from .render import render


def _slice(mesh, offset, radius):
    """Intersect actual triangles with y=offset, returning local x,z lines.

    Keep open contours open. A vertex on the plane belongs to one side
    only. This avoids duplicate segments and never interpolates across a hole.
    Preserve the sign of the original face's x normal for the measurement.
    """
    signed = mesh.v[:, 1] - offset
    side = (signed >= 0)[mesh.f]
    keep = side.any(axis=1) & ~side.all(axis=1)
    face, side = mesh.f[keep], side[keep]
    # Exactly two edges of a triangle cross the plane.
    other = [1, 2, 0]
    crosses = side != side[:, other]
    i = face[crosses]
    j = face[:, other][crosses]
    t = signed[i] / (signed[i]-signed[j])
    p = mesh.v[i] + t[:, None]*(mesh.v[j]-mesh.v[i])
    lines = p[:, [0, 2]].reshape(-1, 2, 2)
    visible = (lines.max(axis=1) >= -radius) & (lines.min(axis=1) <= radius)
    keep = visible.all(axis=1)
    a, b, c = mesh.v[face[keep]].transpose(1, 0, 2)
    return lines[keep], np.cross(b-a, c-a)[:, 0]


def _encode(lines):
    # Only round the drawing. Intersect the full precision segments.
    return np.rint(lines.ravel()*1000).astype(int).tolist()


def plane(mesh, offset, radius):
    return _encode(_slice(mesh, offset, radius)[0])


def _crossings(lines, normal, direction, levels):
    """First outline at each height, never looking through a reversed wall."""
    (x, z), (u, v) = lines.transpose(1, 2, 0)
    for height in levels:
        hits = np.flatnonzero((z > height) != (v > height))
        if not len(hits):
            yield None
            continue
        t = (height-z[hits]) / (v[hits]-z[hits])
        values = x[hits] + t*(u[hits]-x[hits])
        nearest = np.argmin(abs(values))
        value = float(values[nearest])
        # A tangent at a shared vertex can leave two coincident crossings
        # with opposite normals. Neither provides a reliable reading.
        same = hits[abs(values-value) < 1.e-8]
        yield value if abs(value) < 5. and np.all(normal[same]*direction > 1.e-12) else None


def section(meshes, offset, radius, thickness):
    """Eleven measurements across the central half of the nominal wall.

    A negative difference means the facing outlines cross here. This is
    a local check on a proposed join, not a solid intersection test.
    """
    cuts = [_slice(mesh, offset, radius) for mesh in meshes]
    heights = np.linspace(-.25, .25, 11)*thickness
    a, b = (_crossings(lines, normal, side, heights)
            for (lines, normal), side in zip(cuts, (1, -1)))
    samples = [[float(z), x, y] for z, x, y in zip(heights, a, b) if x is not None and y is not None]
    median = float(np.median([y-x for _, x, y in samples])) if len(samples) >= 6 else None
    return dict(offset=offset, lines=[_encode(lines) for lines, _ in cuts],
                samples=samples, median_mm=median)


def measured_sections(contact, meshes):
    """Return the common frame and cuts used by the viewer and trial replay."""
    # The first axis points across the fracture from A to B. The second
    # runs along the break. The third is locally normal to the finished wall.
    info = contact["section"]
    basis = np.asarray(info["basis"])
    centre = np.array(contact["centre_mm"])
    width = float(np.clip(info["width_mm"]*7, 24, 74))
    scene = []
    for key in (contact["a"], contact["b"]):
        mesh, pose, colour = meshes[key]
        local = Mesh((move(pose, mesh.v)-centre) @ basis.T, mesh.f)
        scene.append((local, np.eye(4), colour))
    stations = np.clip(info["offsets_mm"], -.24*width, .24*width)
    levels = sorted({0., *(round(float(v), 3) for v in stations if abs(v) >= .8)})
    sections = [section([m for m, _, _ in scene], h, .53*width, info["width_mm"]) for h in levels]
    return scene, width, sections


def detail(contact, meshes, profile, background, encode):
    scene, width, sections = measured_sections(contact, meshes)
    px = {"quick": 384, "standard": 540, "fine": 720}[profile]
    size = (px, px*2//3)
    scale = px/width
    images = []
    for side in (90., -90.):
        img, _ = render(scene, size, 0., side, background=background,
                        samples=2 if profile == "fine" else 1,
                        scale=scale, focus=np.zeros(3))
        images.append(encode(img))
    return dict(width=width, images=images, sections=sections)
