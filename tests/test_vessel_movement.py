"""Check the size comparison with known translations and rotations."""
import copy
import json
from types import SimpleNamespace
import unittest

import numpy as np

from sherd_fit.export3d import _size_note
from sherd_fit.geometry import rigid
from sherd_fit.layouts import Layout
from sherd_fit.vessel import Samples
from sherd_fit.vessel_recheck import size_shifts


def pose(x, rotation=None):
    return rigid(np.eye(3) if rotation is None else rotation, [x, 0., 0.]).tolist()


def group(name, n):
    x = np.array([[-12., 0., 0.], [12., 0., 0.]])
    return SimpleNamespace(key=name, parts=[SimpleNamespace(test=Samples(x, x)) for _ in range(n)])


class MovementTests(unittest.TestCase):
    def setUp(self):
        self.groups = [group("A01", 3), group("S004", 1), group("S005", 1)]
        self.original = dict(A01=pose(100), S004=pose(0))
        self.other = dict(A01=pose(120), S005=pose(45))
        self.report = dict(preferred=1, trials=[dict(scale=.8, count=0), dict(scale=1., count=4),
                                                dict(scale=1.2, count=4)],
                           comparable=[1.2], layouts=[{}, self.original, self.other])

    def test_centre_follows_guide_but_clay_stays_rigid(self):
        before = copy.deepcopy(self.report)
        out = size_shifts(self.groups, self.report)
        zero, main, other = out["trials"]
        self.assertEqual(zero["groups"], {})
        self.assertEqual(zero["missing_count"], 4)
        self.assertEqual(main["shared_count"], 4)
        self.assertFalse(main["comparable"])
        self.assertEqual(other["missing"], ["S004"])
        self.assertEqual(other["added"], ["S005"])
        self.assertEqual(other["shared_count"], 3)
        self.assertTrue(other["comparable"])
        a = other["groups"]["A01"]
        self.assertAlmostEqual(a["rms_mm"], 20.)
        self.assertAlmostEqual(a["shift_mm"], 0.)
        self.assertAlmostEqual(a["centre_shift_mm"], 0.)
        self.assertEqual(other["changed_count"], 0)
        self.assertEqual(self.report, before)
        json.dumps(out, allow_nan=False)

    def test_half_turn_at_same_location_and_warning_on_both_exports(self):
        self.other["A01"] = pose(120, np.diag([-1., -1., 1.]))
        out = size_shifts(self.groups, self.report)
        other = out["trials"][2]
        self.assertEqual(other["changed_count"], 3)
        self.assertEqual(other["changed"], ["A01"])
        a = other["groups"]["A01"]
        self.assertAlmostEqual(a["centre_shift_mm"], 0.)
        self.assertAlmostEqual(a["shift_mm"], 24.)
        self.assertAlmostEqual(a["rotation_deg"], 180.)
        study = dict(self.report, size_shifts=out)
        self.assertIn("120%", _size_note(study, Layout("map", "", 4, 1)))
        self.assertIn("100%", _size_note(study, Layout("size-3", "", 4, 2)))
        self.assertEqual(_size_note(study, Layout("repeat-2-2", "", 4, 1, 0)), "")
        self.assertEqual(_size_note(self.report, Layout("map", "", 4, 1)), "")
        self.assertEqual(_size_note(None, Layout("sections", "", 4)), "")

    def test_shift_limit_is_strict_and_counts_members(self):
        for offset, n in ((7.999, 0), (8., 0), (8.001, 3)):
            self.other["A01"] = pose(120+offset)
            out = size_shifts(self.groups, self.report)["trials"][2]
            self.assertAlmostEqual(out["groups"]["A01"]["shift_mm"], offset)
            self.assertEqual(out["changed_count"], n)

    def test_missing_poses_do_not_imply_stability(self):
        self.report["layouts"][2] = {}
        with self.assertRaisesRegex(ValueError, "inconsistent trial"):
            size_shifts(self.groups, self.report)
        self.report["trials"][2]["count"] = 0
        self.report["preferred"] = 0
        change = size_shifts(self.groups, self.report)["trials"][1]
        self.assertEqual(change["shared_count"], 0)
        self.assertEqual(change["added_count"], 4)
        self.assertEqual(change["groups"], {})
