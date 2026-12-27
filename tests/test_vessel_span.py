"""The size screen is independent of the registration and volume tests."""

from types import SimpleNamespace as Row
import unittest

import numpy as np
from scipy.spatial.distance import pdist
from scipy.spatial.transform import Rotation
import trimesh

from sherd_fit.geometry import Mesh
from sherd_fit.vessel_gallery import _span_picture
from sherd_fit.vessel_span import diameter, span_check, span_columns


def block(length, at=0.):
    t = trimesh.creation.box(extents=[length, 6., 8.])
    return Mesh(np.array(t.vertices)+[at, 0., 0.], np.array(t.faces))


class SpanScreen(unittest.TestCase):
    def test_box_bounds_survive_interruption(self):
        rng = np.random.default_rng(4830)
        for shape in ([1., 1., 1.], [20., 2., .02], [0., 1., 1.]):
            xyz = rng.normal(size=(871, 3))*shape
            answer = pdist(xyz).max()
            untouched = xyz.copy()
            for budget in (0, 1, 8, 4096):
                row = diameter(xyz, budget)
                a, b = xyz[row["vertices"]]
                self.assertAlmostEqual(np.linalg.norm(a-b), row["measured_mm"])
                self.assertLessEqual(row["measured_mm"], answer+1.e-10)
                self.assertGreaterEqual(row["upper_mm"], answer-1.e-10)
                if budget == 4096:
                    self.assertAlmostEqual(row["upper_mm"], answer)
                    self.assertAlmostEqual(row["measured_mm"], answer)
            np.testing.assert_array_equal(xyz, untouched)

    def test_duplicates_plane_and_offset(self):
        axis = np.array([[0., 0., 0.], [12., 5., 0.], [3., 3., 0.]])
        R = Rotation.from_rotvec([.5, -.2, 1.]).as_matrix()
        cloud = np.tile(axis @ R + [1.e6, -2.e6, 3.e6], (400, 1))
        q = diameter(cloud)
        self.assertAlmostEqual(q["measured_mm"], 13.)
        self.assertAlmostEqual(q["upper_mm"], 13.)
        self.assertEqual(diameter(cloud[:1])["measured_mm"], 0.)
        self.assertEqual(diameter(np.zeros((10451, 3)))["upper_mm"], 0.)
        for invalid in ([[]], [], [[0., 1., np.inf]], [[0., 1.]]):
            with self.assertRaises(ValueError):
                diameter(invalid)

    def test_budget_cannot_rule_out_a_correct_guide(self):
        rng = np.random.default_rng(602)
        v = rng.uniform(-1., 1., (2519, 3))
        v /= np.linalg.norm(v, axis=1)[:, None]
        answer = pdist(v).max()
        row = diameter(v, budget=2)
        self.assertGreater(row["upper_mm"], answer)
        limiting = dict(id="S001", measured_mm=answer)
        screen = dict(guide=row, single="S001", strongest="S001", measurements={"S001": limiting})
        self.assertFalse(span_columns({"span": screen}, 1.)[-1])

    def test_witness_is_rigid_and_held_sections_do_not_span_a_gap(self):
        meshes = dict(S001=block(12.), S002=block(10., 15.), S003=block(8., 500.), S004=block(12.))
        def pair(g, a, b):
            return Row(key=g, parts=[Row(key=a), Row(key=b)])
        tray = Row(meshes=meshes, held={"A02"}, groups=[
            pair("A01", "S001", "S002"), pair("A02", "S003", "S004")])
        q = span_check(tray, Row(mesh=block(21.)))
        self.assertEqual(set(q["measurements"]), {*meshes, "A01"})
        self.assertEqual(q["single"], "S001")
        self.assertEqual(q["strongest"], "A01")
        pick = q["measurements"]["A01"]
        self.assertEqual(set(pick["tips"]), {"S001", "S002"})
        self.assertAlmostEqual(pick["measured_mm"], np.hypot(26, 10))
        cols = span_columns({"span": q}, 1.)
        self.assertFalse(cols[3])
        self.assertTrue(cols[-1])
        self.assertFalse(span_columns({"span": q}, 1.3)[-1])
        scale = pick["measured_mm"]/q["guide"]["upper_mm"]
        self.assertFalse(span_columns({"span": q}, scale)[-1])
        self.assertFalse(span_columns({"span": q}, scale-1.e-12)[-1])

    def test_same_section_and_individuals_use_the_original_scale(self):
        tray = Row(meshes={"S012": block(70.), "S013": block(10., 400.)},
                   held={"A01"}, groups=[Row(key="A01", parts=[Row(key="S012"), Row(key="S013")])])
        q = span_check(tray, Row(mesh=block(30.)))
        self.assertEqual(q["single"], q["strongest"])
        self.assertEqual(q["single"], "S012")
        cols = span_columns({"span": q}, 1.)
        self.assertTrue(cols[3] and cols[-1])

    def test_illustrated_distance_matches_the_three_dimensional_distance(self):
        a, b = block(14.), block(18., 60.)
        b.v[:, 2] += 25.
        row = diameter(np.vstack([a.v, b.v]))
        frame = _span_picture([(a, "#347763"), (b, "#a14e27")], row)
        x, y = np.array(frame["tips"])*[980, 490]
        self.assertAlmostEqual(x[1], y[1])
        self.assertAlmostEqual((y[0]-x[0])/frame["ppm"], row["measured_mm"])
        self.assertTrue(all(0. < s < 1. for tip in frame["tips"] for s in tip))
        self.assertTrue(frame["image"].startswith("data:image/"))
