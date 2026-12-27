"""Regression tests for edge clearance, size diagnostics and turn ranking."""

from types import SimpleNamespace as Row
import unittest

import numpy as np
import trimesh

from sherd_fit.geometry import Mesh, rigid
from sherd_fit.overlap import _clearance
from sherd_fit.vessel import wall_clearance
from sherd_fit.vessel_layout import Occupancy, competing, separate_fit
from sherd_fit.vessel_turns import turn_agreement


class EdgeClearance(unittest.TestCase):
    def test_break_and_wall(self):
        body = trimesh.creation.box(extents=[24., 20., 8.])
        mesh = Mesh(np.asarray(body.vertices), np.asarray(body.faces))
        # Three probes on either side of a real gap used to veto both pieces.
        core = np.array([[x, y, 0.] for x in [-11., 11.] for y in [-1., 0., 1.]])
        cap = wall_clearance(mesh, core, np.full(6, 8.))
        np.testing.assert_allclose(cap, np.ones(6))
        group = Row(parts=[Row(core=core, clearance=cap)])

        def occupancy(t):
            return Occupancy.at(group, dict(pose=rigid(np.eye(3), [t, 0., 0.])))

        self.assertFalse(competing(occupancy(0.), occupancy(24.5)))
        self.assertTrue(competing(occupancy(0.), occupancy(22.)))
        self.assertTrue(competing(occupancy(0.), occupancy(0.)))

    def test_clearance_against_all_faces_and_thickness(self):
        shell = trimesh.creation.icosphere(subdivisions=1, radius=10.)
        mesh = Mesh(np.array(shell.vertices), np.array(shell.faces))
        rng = np.random.default_rng(815)
        centres = rng.uniform(-8., 8., (291, 3))
        widths = rng.uniform(3., 13., len(centres))
        expected = [min(.30*w, _clearance(mesh.v[mesh.f], p)) for p, w in zip(centres, widths)]
        np.testing.assert_allclose(wall_clearance(mesh, centres, widths), expected, atol=1.e-8)
        self.assertEqual(len(wall_clearance(mesh, centres[:0], widths[:0])), 0)

    def test_long_face_near_a_corner_is_not_skipped(self):
        v = np.array([[0., 0., 0.], [980., 0., 0.], [0., 55., 0.],
                      [1., 1., 2.], [1., 2., 2.], [2., 1., 2.]])
        mesh = Mesh(v, np.array([[0, 1, 2], [3, 4, 5]]))
        d = wall_clearance(mesh, np.array([[1., 1., .4]]), np.array([9.]))
        self.assertAlmostEqual(d[0], .4)


class ScaleSignals(unittest.TestCase):
    def test_same_area_kept_before_and_after_placing(self):
        # Eligible values already contain weighted quality. A held third
        # section contributes area to the denominator and no candidates.
        self.assertAlmostEqual(separate_fit(["A", "A", "B"], [1.8, 2.7, .6], 6.), .55)
        self.assertAlmostEqual(separate_fit(["A", "B", "A"], [2.7, .6, 1.8], 6.), .55)
        self.assertEqual(separate_fit([], [], 0.), 0.)

    def test_nearby_positions_stay_in_solver_but_do_not_inflate_ambiguity(self):
        from sherd_fit.vessel_search import display_choices, rank_positions
        from sherd_fit.vessel_layout import outcome
        group = Row(parts=[Row(test=Row(points=np.array([[0., 0., 0.], [1., 2., 3.]])))])
        def at(x, score):
            return dict(pose=rigid(np.eye(3), [x, 0., 0.]).tolist(), support=score, score=score,
                        members={"K": {"fraction": score}}, weakest=score)
        rows = rank_positions(group, [at(0, .99), at(6.3, .98), at(11., .97)])
        # The centre is near both ends, but the ends are different.
        self.assertEqual([row["nearby"] for row in rows], [[1], [0, 2], [1]])
        self.assertEqual(display_choices(rows, 1), [1])
        self.assertEqual(display_choices(rows, 0), [0, 2])
        self.assertEqual(outcome("K", {"K": rows}, {"selected": {"K": 1}}, set()), "proposed")
        self.assertEqual(outcome("K", {"K": rows}, {"selected": {"K": 0}}, set()), "ambiguous")

    def test_rotation_can_separate_positions_with_identical_centres(self):
        from sherd_fit.vessel_search import display_choices, rank_positions
        group = Row(parts=[Row(test=Row(points=np.array([[-24., 0., 0.], [24., 0., 0.]])))])
        def at(r):
            return dict(pose=rigid(r, [0., 0., 0.]).tolist(), support=1., score=1.,
                        members={"K": {"fraction": 1.}}, weakest=1.)
        rows = rank_positions(group, [at(np.eye(3)), at(np.diag([-1., -1., 1.]))])
        self.assertEqual(display_choices(rows, None), [0, 1])

    def test_both_ends_have_to_pass_and_the_weaker_match_limits_the_turn(self):
        i, j = np.array([0, 1, 0]), np.array([1, 2, 3])
        ok = np.array([True, True, False, True])
        both, merit = turn_agreement(i, j, ok, np.array([.98, .81, .6, .50]))
        np.testing.assert_array_equal(both, [True, False, True])
        self.assertAlmostEqual(merit, 1.31)
        np.testing.assert_array_equal(turn_agreement(j, i, ok, np.ones(4))[0], both)
        self.assertAlmostEqual(turn_agreement(j, i, ok, np.zeros(4))[1], 0.)
