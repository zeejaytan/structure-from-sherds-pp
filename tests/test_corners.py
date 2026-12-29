"""Checks for rigid placement across two independently exposed breaks."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

from sherd_fit.assembly import Group
from sherd_fit.corners import Opening, _accept, _chords, _unique, attach
from sherd_fit.geometry import move, rigid
from sherd_fit.refine import refine
from sherd_fit.walls import Edge


def _edge():
    r = np.linspace(1., 15., 30)
    z = np.zeros_like(r)
    points = np.vstack((np.column_stack((r, z, z)), np.column_stack((z, r, z))))
    normals = np.repeat([[0., 1., 0.], [1., 0., 0.]], len(r), axis=0)
    wall = np.repeat([[0., 0., 1.]], len(points), axis=0)
    return Edge(points, normals, wall, 5. + .03*points[:, 1])


def _index(edge):
    return SimpleNamespace(edge=edge, scan=SimpleNamespace(edge=edge, core=edge.p))


class CornerTest(TestCase):
    def test_pose_uses_both_breaks_in_the_section_frame(self):
        e = _edge()
        self.assertIsNone(_chords(e, np.zeros(len(e), int)))
        self.assertIsNone(_chords(e.take(slice(0, 30))))
        self.assertIsNone(_chords(e.take([])))
        parts = [_index(e.take(s)) for s in (slice(0, 30), slice(30, 60))]
        group = Group({0: np.eye(4), 1: np.eye(4)}, [])
        target = Opening(group, parts, [np.ones(30, bool)]*2)
        r = Rotation.from_rotvec([-.42, .35, 1.6]).as_matrix()
        p = e.p @ r.T + [4578., -152., 980.]
        for sense in (1, -1):
            loose = Edge(p, -e.normal @ r.T, sense * e.wall @ r.T, e.width)
            offers = list(target.seeds(_chords(loose), p.mean(axis=0)))
            self.assertTrue(offers)
            self.assertTrue(all(abs(np.linalg.det(t[:3, :3])-1.) < 1.e-8 for t in offers))
            best = min(np.max(np.linalg.norm(move(t, p)-e.p, axis=1)) for t in offers)
            self.assertLess(best, 1.)

    @patch("sherd_fit.refine._constraints")
    def test_fixed_neighbours_do_not_move(self, constraint):
        a = np.eye(4)
        a[:3, 3] = [1.e-8, 1.08, 14.2]
        poses = {0: a, 1: np.eye(4), 2: np.eye(4)}
        prior = {i: p.copy() for i, p in poses.items()}
        group = Group(poses, [SimpleNamespace(i=0, j=1, score=10.)])
        constraint.return_value = np.eye(6), np.array([0., 0., 0., .3, 0., 0.]), 0, 0, 0
        refine(group, [_index(_edge())]*3, iterations=1, fixed={0, 2})
        self.assertAlmostEqual(group.poses[1][0, 3], -.3/1.001)
        for i in (0, 2):
            np.testing.assert_array_equal(group.poses[i], prior[i])

    def test_ambiguity_and_occupied_space(self):
        group = Group({0: np.eye(4)}, [])
        e = _edge()
        a = (20., 1, group, np.eye(4), [])
        other = (8., 1, Group({0: np.eye(4)}, []), np.eye(4), [])
        b = (17., 1, group, rigid(np.eye(3), [0., 1.1, 0.]), [])
        self.assertIs(_unique([a, a], e), a)
        self.assertIsNone(_unique([a, b], e))
        self.assertIsNone(_unique([a, other], e))
        self.assertIsNone(_unique([], e))
        c = (6., 2, group, np.eye(4), [])
        with patch("sherd_fit.corners.clashes", return_value=9):
            self.assertEqual(_accept([a, c], [_index(e)]*3, ()), 0)
        self.assertEqual(_accept([a], [], {(0, 1)}), 0)
        self.assertEqual(set(group.poses), {0})

    def test_keep_review_decisions_and_exclusions(self):
        group = Group({i: np.eye(4) for i in range(3)}, [])
        indices = [_index(_edge())]*5
        with patch.object(Opening, "seeds", side_effect=AssertionError("excluded")):
            count = attach([group], indices, range(4), {(1, 3)}, 1, lambda msg: None)
        self.assertEqual(count, 0)
        self.assertEqual(set(group.poses), {0, 1, 2})
