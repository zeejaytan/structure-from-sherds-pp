"""A visual copy must leave the measured scan and the open boundary intact."""
import unittest

import numpy as np
import trimesh

from sherd_fit.geometry import Mesh
from sherd_fit.reduction import reduce_mesh, triangle_budgets


class DisplayTests(unittest.TestCase):
    def test_ball(self):
        m = trimesh.creation.icosphere(subdivisions=4, radius=50.)
        v = np.array(m.vertices)+[900., -550., 82.]
        f = np.array(m.faces, dtype=np.int32)
        original = Mesh(v.copy(), f.copy())
        small = reduce_mesh(original, 900)
        self.assertLessEqual(len(small.f), 901)
        self.assertTrue(np.array_equal(original.v, v))
        self.assertTrue(np.array_equal(original.f, f))
        result = trimesh.Trimesh(small.v, small.f, process=False)
        self.assertTrue(result.is_volume)
        self.assertEqual(result.euler_number, 2)
        self.assertLess(np.max(np.abs(np.linalg.norm(small.v-[900., -550., 82.], axis=1)-50.)), 2.)
        repeat = reduce_mesh(original, 900)
        self.assertTrue(np.array_equal(repeat.f, small.f))
        self.assertTrue(np.array_equal(repeat.v, small.v))

    def test_open_and_unindexed(self):
        m = trimesh.creation.icosphere(subdivisions=3)
        f = m.faces[m.vertices[m.faces, 2].min(axis=1) >= 0]
        edges = np.sort(f[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2))
        unique, counts = np.unique(edges, axis=0, return_counts=True)
        border = m.vertices[np.unique(unique[counts == 1])]
        soup = Mesh(np.array(m.vertices[f.ravel()]), np.arange(f.size).reshape(f.shape))
        small = reduce_mesh(soup, 220)
        self.assertLess(len(small.f), len(f))
        self.assertLess(max(min(np.linalg.norm(small.v-p, axis=1)) for p in border), 1.e-10)
        result = trimesh.Trimesh(small.v, small.f, process=False)
        self.assertFalse(result.is_watertight)
        self.assertEqual(result.euler_number, 1)
        self.assertTrue(result.is_winding_consistent)

    def test_low_cost_vertices_on_irregular_scans_do_not_block_neighbours(self):
        m = trimesh.creation.icosphere(subdivisions=3)
        # A degree-three vertex inside every triangle.
        i, j, k = np.array(m.faces).T
        centres = m.triangles_center + np.random.default_rng(2).normal(0., .001, (len(i), 3))
        v = np.vstack((m.vertices, centres))
        c = np.arange(len(i)) + len(m.vertices)
        f = np.vstack([np.stack(x, axis=1) for x in ((i, j, c), (j, k, c), (k, i, c))])
        result = reduce_mesh(Mesh(v, f), 220)
        self.assertLessEqual(len(result.f), 221)
        self.assertTrue(trimesh.Trimesh(result.v, result.f, process=False).is_volume)

    def test_separate_and_tiny(self):
        ball = trimesh.creation.icosphere(subdivisions=2)
        both = trimesh.util.concatenate([ball, ball.copy().apply_translation([2.001, 0., 0.])])
        result = reduce_mesh(Mesh(both.vertices, both.faces), 170)
        self.assertEqual(trimesh.Trimesh(result.v, result.f, process=False).body_count, 2)
        with self.assertRaises(ValueError):
            reduce_mesh(Mesh(ball.vertices, ball.faces), 0)
        tetra = trimesh.convex.convex_hull(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]))
        result = reduce_mesh(Mesh(tetra.vertices, tetra.faces), 4)
        self.assertEqual(len(result.f), 4)

    def test_budget(self):
        pieces = [dict(id="a", area_mm2=.01), dict(id="b", area_mm2=100.)]
        values = triangle_budgets(pieces, 68000)
        self.assertGreater(values["b"], values["a"])
        self.assertGreater(values["a"], 5000)
        self.assertLessEqual(sum(values.values()), 68000)
        with self.assertRaises(ValueError):
            triangle_budgets([dict(id="c", area_mm2=float("nan"))])
