"""Small geometric controls. Run on a compute node without external data."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from scipy.spatial.transform import Rotation
import trimesh

from sherd_fit.geometry import Mesh, checked_pose, inverse, move, rigid
from sherd_fit.vessel import measures, prepare_skin, read_vessel, sections
from sherd_fit.vessel_search import ReferenceIndex, search


def curved_wall(xlim, ylim, flat=False):
    """Two measured skins, an irregular bend and four artificial breaks."""
    x, y = np.meshgrid(np.arange(xlim[0], xlim[1]+1.), np.arange(ylim[0], ylim[1]+1.))
    z = (8*np.sin(.079*x+.3)*np.sin(.065*y-.7) + .003*(x+y)**2
         + 16*np.exp(-((x-33)**2+(y-21)**2)/230.))
    h = 3.5 + .68*np.sin(x/18.) + .52*np.cos((x-y)/12.)
    if flat:
        z, h = x*0., x*0.+3.
    v = np.concatenate([np.column_stack((x.ravel(), y.ravel(), a.ravel()))
                        for a in [z+h, z-h]])
    seq = np.arange(x.size).reshape(x.shape)
    a, b, c, d = (t.ravel() for t in (seq[:-1, :-1], seq[:-1, 1:], seq[1:, 1:], seq[1:, :-1]))
    surface = np.vstack([np.column_stack((a, b, c)), np.column_stack((a, c, d))])
    ring = np.r_[seq[0, :-1], seq[:-1, -1], seq[-1, :0:-1], seq[:0:-1, 0]]
    j, k = ring, np.roll(ring, -1)
    edge = np.vstack([np.column_stack((j, j+x.size, k)), np.column_stack((k, j+x.size, k+x.size))])
    mesh = trimesh.Trimesh(v, np.vstack([surface, surface[:, ::-1]+x.size, edge]), process=False)
    assert mesh.is_volume
    return mesh


def make_control(root, flat=False, scale=1.):
    reference = curved_wall((-74, 74), (-54, 54), flat)
    pos = rigid(Rotation.from_rotvec([.92, -1.25, 2.17]).as_matrix(), [47., -135., 327.])
    sherd = curved_wall((-14, 53), (-18, 41), flat)
    # The source has a random orientation and translation. The reference
    # uses different units, opposite winding and a different native size.
    sherd.apply_transform(pos)
    sherd.export(root/"part.ply")
    reference.apply_scale(.1/scale)
    reference.invert()
    reference.export(root/"vessel.ply")
    target = read_vessel(root/"vessel.ply", "cm")
    part = prepare_skin((root/"part.ply", 1., {"pose": None, "id": "S001"}))
    section = sections({"groups": []}, [part])[0]
    expected = inverse(pos)
    expected[:3, 3] -= scale*target.centre
    return target, section, expected, sherd


class MeasureTest(unittest.TestCase):
    def test_integral_and_edges(self):
        mesh = curved_wall((-21, 21), (-15, 15), True)
        m = Mesh(mesh.vertices, mesh.faces)
        v = measures(m)
        self.assertTrue(v["closed"])
        self.assertAlmostEqual(v["volume_mm3"], 42*30*6)
        self.assertFalse(measures(Mesh(m.v, m.f[2:]))["closed"])

    def test_held_rigid_in_a_bigger_shell(self):
        with TemporaryDirectory() as tmp:
            ref, group, truth, part = make_control(Path(tmp), scale=1.2)
            self.assertTrue(ref.info["closed"])
            self.assertFalse(ref.info["has_flags"])
            self.assertTrue(group.eligible)
            rows = search(ReferenceIndex(ref), group, 1.2, 2.)
            pose = checked_pose(rows[0]["pose"], "S001")
            error = np.linalg.norm(move(pose, part.vertices)-move(truth, part.vertices), axis=1)
            self.assertGreater(rows[0]["support"], .92)
            self.assertLess(np.quantile(error, .95), 1.5)

    def test_an_unmarked_plane_has_alternatives(self):
        with TemporaryDirectory() as tmp:
            ref, group, _, _ = make_control(Path(tmp), flat=True)
            rows = search(ReferenceIndex(ref), group, 1., 2.)
            self.assertGreaterEqual(sum(r["support"] > .9 for r in rows), 2)
