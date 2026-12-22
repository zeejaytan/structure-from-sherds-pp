"""Orthographic triangle renders with a depth buffer. No display/GPU needed."""

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageFont
from scipy.ndimage import gaussian_filter

from .geometry import dot, move, unit


# Warm earthen colours alternate with mineral blues. Colour marks only a scan.
CLAY = ("c57853", "6a9e9c", "e1b378", "7a8da6", "ae5842", "91a378",
        "d19275", "487381", "b09276", "9e7d8d", "cba571", "598076",
        "d49759", "87a3aa", "cb6654", "a7a685", "a67258", "8584a1")


def colour(i):
    return "#" + CLAY[i % len(CLAY)]


@lru_cache(maxsize=32)
def font(size, bold=False, serif=False):
    family = "DejaVuSerif" if serif else "DejaVuSans"
    file = family + ("-Bold" if bold else "") + ".ttf"
    options = [file, Path("/usr/share/fonts/dejavu")/file,
               "georgia.ttf" if serif else ("arialbd.ttf" if bold else "arial.ttf")]
    for option in options:
        try:
            return ImageFont.truetype(str(option), size)
        except OSError:
            continue
    try:
        from matplotlib import get_data_path
        return ImageFont.truetype(str(Path(get_data_path()) / "fonts/ttf" / file), size)
    except (ImportError, OSError):
        return ImageFont.load_default(size)


def camera(azimuth, elevation):
    a, b = np.deg2rad([azimuth, elevation])
    side = np.array([np.cos(a), np.sin(a), 0.])
    eye = np.array([np.sin(a)*np.cos(b), -np.cos(a)*np.cos(b), np.sin(b)])
    return np.vstack((side, np.cross(side, eye), eye))


def _paint(v, faces, size, depth, light, label, part):
    width, height = size
    # Expand each projected triangle into its integer bounding box, in
    # bounded batches. Barycentric depth handles concavity and all occlusion.
    for start in range(0, len(faces), 10000):
        f = faces[start:start+10000]
        tri = v[f]
        lo = np.maximum(np.ceil(tri[:, :, :2].min(axis=1)), 0).astype(int)
        hi = np.minimum(np.floor(tri[:, :, :2].max(axis=1)), [width-1, height-1]).astype(int)
        dim = np.maximum(0, hi - lo + 1)
        count = dim[:, 0] * dim[:, 1]
        if not count.sum():
            continue
        a, b, c = tri[:, 0], tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
        normal = unit(np.cross(b, c))
        normal *= np.sign(normal[:, 2:3])
        intensity = .62 + .50 * np.clip(normal @ unit(np.array([-.45, -.65, .7])), 0, 1)
        det = b[:, 0]*c[:, 1] - b[:, 1]*c[:, 0]
        count[abs(det) < 1e-10] = 0
        ends = np.cumsum(count)
        for first in range(0, int(ends[-1]), 300000):
            slots = np.arange(first, min(first+300000, ends[-1]))
            k = np.searchsorted(ends, slots, side="right")
            cell = slots - ends[k] + count[k]
            u = lo[k, 0] + cell % dim[k, 0]
            t = lo[k, 1] + cell // dim[k, 0]
            dx, dy = u - a[k, 0], t - a[k, 1]
            x = (dx*c[k, 1] - dy*c[k, 0]) / det[k]
            y = (dy*b[k, 0] - dx*b[k, 1]) / det[k]
            ok = (x >= -1e-8) & (y >= -1e-8) & (x+y <= 1+1e-8)
            idx = t[ok]*width + u[ok]
            k = k[ok]
            h = a[k, 2] + x[ok]*b[k, 2] + y[ok]*c[k, 2]
            np.maximum.at(depth, idx, h)
            front = depth[idx] == h
            label[idx[front]] = part
            light[idx[front]] = intensity[k[front]]


def render(scene, size, azimuth=20., elevation=22., background="#f5f3ed",
           scale=None, focus=None, samples=2, capture=None):
    """Scene contains (Mesh, local-to-world matrix, colour) entries.
    scale is in output pixels per mm. Returns the image and actual scale.
    """
    width, height = (int(n*samples) for n in size)
    camera_frame = camera(azimuth, elevation)
    parts = [(move(pose, mesh.v) @ camera_frame.T, mesh.f, c) for mesh, pose, c in scene]
    lo = np.min([v.min(axis=0) for v, _, _ in parts], axis=0)
    hi = np.max([v.max(axis=0) for v, _, _ in parts], axis=0)
    origin = (lo + hi)/2 if focus is None else camera_frame @ focus
    if scale is None:
        scale = .92 * min(size / np.maximum((hi-lo)[:2], 1.e-6))
    depth = np.full(width*height, -np.inf)
    light = np.ones(width*height)
    label = np.zeros(width*height, dtype=np.int32)
    colours = [ImageColor.getrgb(background)]
    for i, (v, f, colour_hex) in enumerate(parts, start=1):
        colours.append(ImageColor.getrgb(colour_hex))
        coords = (v-origin)*scale*samples + np.array([width/2, height/2, 0])
        _paint(coords, f, (width, height), depth, light, label, i)
    depth = depth.reshape(height, width)
    label = label.reshape(height, width)
    if capture is not None:
        centre = samples//2
        capture["labels"] = label[centre::samples, centre::samples].copy()
        if capture.get("want_depth"):
            capture["depth"] = depth[centre::samples, centre::samples]/(scale*samples) + origin[2]
        capture["projection"] = np.column_stack((
            camera_frame[:2] * scale, np.asarray(size)/2 - origin[:2] * scale))
    light = light.reshape(height, width)
    mask = label > 0
    # A narrow seam and ambient shading make actual breaks legible. Do not
    # draw any triangles in the gaps, or change the silhouettes.
    border = np.zeros_like(mask)
    for axis in (0, 1):
        border |= (label != np.roll(label, 1, axis=axis))
    light[border & mask] *= .58
    z = np.where(mask, depth, 0.)
    for radius in (1.6*samples, 7*samples):
        local = gaussian_filter(z, radius) / np.maximum(gaussian_filter(mask.astype(float), radius), 1.e-6)
        light[mask] *= 1 - .2*np.clip((local[mask]-z[mask])/radius, 0, 1)
    rgb = np.asarray(colours)[label]*light[:, :, None]
    image = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))
    return image.resize(tuple(size), Image.Resampling.LANCZOS), float(scale)
