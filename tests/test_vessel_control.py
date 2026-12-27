"""Known-position error calculations for the synthetic vessel study."""

import unittest

import numpy as np

from hpc.analysis.vessel_control import JOINED, MISSING, moment, rms, surface
from sherd_fit.geometry import Mesh, rigid


class SurfaceErrorTest(unittest.TestCase):
    def test_measure_the_triangle_interior(self):
        vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        m = Mesh(vertices, np.array([[0, 1, 2]]))
        matrix = moment(m)
        self.assertAlmostEqual(matrix[3, 3], 1.)
        self.assertAlmostEqual(matrix[0, 3], 1./3.)
        self.assertAlmostEqual(matrix[1, 1], 1./6.)
        # A half-turn takes (x,y,0) to (-x,-y,0). Integrate 4(x²+y²).
        turn = rigid(np.diag([-1., -1., 1.]), np.zeros(3))
        self.assertAlmostEqual(rms(np.eye(4), turn, matrix), np.sqrt(4./3.))
        shift = rigid(np.eye(3), [3., -4., 0.])
        self.assertAlmostEqual(rms(np.eye(4), shift, matrix), 5.)
        self.assertAlmostEqual(rms(turn, turn, matrix), 0.)

    def test_irregular_sampling_does_not_change_a_position_error(self):
        vertices = np.array([[0., 0., 0.], [40., 0., 0.], [0., 18., 1.], [1., 0., 0.]])
        m = Mesh(vertices, np.array([[0, 1, 2]]))
        split = Mesh(vertices, np.array([[0, 3, 2], [3, 1, 2]]))
        np.testing.assert_allclose(moment(m), moment(split), atol=1.e-9)

    def test_inventory_has_missing_pieces_and_a_changed_rim(self):
        supplied = [cell for section in JOINED for cell in section]
        self.assertEqual(len(set(supplied)), 29)
        self.assertEqual(len(MISSING), 8)
        self.assertFalse(set(supplied) & MISSING)
        for cell in [(7, 0), (4, 1), (10, 2)]:
            self.assertTrue(surface(cell).is_volume)
        one, two = surface(), surface(altered=True)
        self.assertTrue(one.is_volume and two.is_volume)
        self.assertGreater(np.linalg.norm(one.vertices-two.vertices, axis=1).max(), 20.)
