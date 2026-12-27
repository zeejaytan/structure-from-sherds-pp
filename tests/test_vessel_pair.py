"""Checks of the optional two-section comparison, separate from the fitted map."""

import copy
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

import numpy as np

from sherd_fit.geometry import Mesh, rigid
from sherd_fit.vessel_pair import focus_sections, share_guide


def pose(x=0., y=0.):
    return rigid(np.eye(3), [x, y, 0.]).tolist()


def group(name, first, area=10.):
    parts = []
    for j in range(2):
        cloud = np.array([[0., j*10.+2., 0.], [1., j*10.+3., 0.]])
        parts.append(Row(key=f"S{first+j:03d}", test=Row(points=cloud), core=cloud,
                         clearance=np.full(2, .3), stats={"closed": False}))
    return Row(key=name, eligible=True, parts=parts, area=area)


def candidate(g, transform, support=.8):
    return dict(pose=transform, members={p.key: dict(fraction=support) for p in g.parts},
                support=support, weakest=support, score=support)


class SharedGuide(unittest.TestCase):
    def setUp(self):
        a, b = group("A01", 1), group("A02", 3)
        self.groups = [a, b]
        self.meshes = {}
        faces = np.array([[0, 1, 2]])
        for k, g in enumerate(self.groups):
            for j, p in enumerate(g.parts):
                # In their first poses one sheet cuts through the other.
                v = ([[0., 0, 0], [4., 0, 0], [0., 4., 0]] if k == 0 else
                     [[1., 1., -2.], [1., 1., 1.], [1., 4., -1.]])
                self.meshes[p.key] = Mesh(np.array(v)+[0., j*10., 0.], faces)

    def test_turn_evidence_before_pose_and_hold(self):
        a, b = self.groups
        c, d = group("A03", 5, 5.), group("A04", 7, 100.)
        solo = group("S009", 9, 1000.)
        solo.parts.pop()
        tray = Row(groups=[a, b, c, d, solo], held={d.key})
        pop = dict(A01=0, A02=2, A03=5, A04=20, S009=50)
        self.assertEqual([g.key for g in focus_sections(tray, pop)], ["A03", "A02"])
        c.eligible = False
        self.assertEqual([g.key for g in focus_sections(tray, pop)], ["A02", "A01"])
        tray.held.add(a.key)
        self.assertFalse(focus_sections(tray, pop))

    def compare(self, trials, layouts=None, measure=None):
        source = copy.deepcopy(trials)
        def rescore(index, scale, group, matrix, tolerance):
            self.assertEqual((index, scale, tolerance), ("common", 1.25, 3.5))
            return candidate(group, matrix.tolist(), measure(matrix) if measure else .8)
        with patch("sherd_fit.vessel_pair.measure", side_effect=rescore):
            result = share_guide(self.groups, self.meshes, trials, layouts or [{} for _ in trials],
                                 "common", 1.25, 3.5)
        self.assertEqual(source, trials)
        return result

    def test_different_searches_supply_a_pair_without_changing_the_layout(self):
        a, b = self.groups
        trials = [dict(A01=[candidate(a, pose(n))], A02=[candidate(b, pose(n))]) for n in (0., 30.)]
        check = self.compare(trials)
        self.assertEqual(check["same"]["status"], "exhausted")
        self.assertEqual(check["same"]["wall_conflicts"], 2)
        other = check["mixed"]
        self.assertEqual(other["status"], "found")
        self.assertEqual(other["checks"]["surface_pairs"], 4)
        self.assertEqual(other["checks"]["found"], [])
        self.assertEqual(other["choice"]["A01"]["sources"], [[0, 0]])
        self.assertEqual(other["choice"]["A02"]["sources"], [[1, 0]])

    def test_coincident_proposals_keep_their_search_origins(self):
        a, b = self.groups
        check = self.compare([dict(A01=[candidate(a, pose())], A02=[]),
                              dict(A01=[candidate(a, pose())], A02=[candidate(b, pose(9.))])])
        self.assertEqual(check["counts"], {"A01": 1, "A02": 1})
        self.assertEqual(check["mixed"]["count"], 0)
        self.assertEqual(check["same"]["choice"]["A01"]["sources"], [[0, 0], [1, 0]])

    def test_eligibility_is_checked_again_and_cannot_be_gained_from_a_rejected_offer(self):
        a, b = self.groups
        check = self.compare([dict(A01=[candidate(a, pose(3.), .45), candidate(a, pose())],
                                   A02=[candidate(b, pose(8.))])],
                             measure=lambda t: .4 if t[0, 3] == 0. else .95)
        self.assertEqual(check["counts"], {"A01": 0, "A02": 1})
        self.assertIsNone(check["same"]["choice"])

    def test_open_surfaces_and_explicit_resource_limit(self):
        a, b = self.groups
        for piece in b.parts:
            piece.core = piece.core+[0., 0., 2.]
        trials = [dict(A01=[candidate(a, pose())],
                       A02=[candidate(b, pose()), candidate(b, pose(15.))])]
        with patch("sherd_fit.vessel_pair.MAX_SURFACE_TESTS", 1):
            stopped = self.compare(trials)["same"]
            self.assertEqual(stopped["surface_conflicts"], 1)
            self.assertEqual(stopped["status"], "limited")
            self.assertIsNone(stopped["choice"])
        result = self.compare(trials)["same"]
        self.assertEqual(result["status"], "found")
        self.assertEqual(result["tested"], 2)
        self.assertEqual(result["choice"]["A02"]["pose"], pose(15.))

    def test_relative_motion_ignores_common_rotation_translation_and_missing_sections(self):
        rot = rigid(np.array([[0., -1., 0.], [1., 0., 0.], [0., 0., 1.]]), [17., 42., -6.])
        layouts = [{}, dict(A01=pose(), A02=pose(23.)),
                   dict(A01=rot.tolist(), A02=(rot @ pose(23.)).tolist()),
                   dict(A01=pose(10.), A02=pose(36., 4.)), dict(A02=pose())]
        check = self.compare([dict(A01=[], A02=[]) for _ in layouts], layouts)
        self.assertEqual(check["relative_mm"], [None, 0., 0., 5., None])
