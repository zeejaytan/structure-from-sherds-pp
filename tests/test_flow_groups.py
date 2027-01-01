import copy
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from sherd_fit.flow_export import inspection_layout
from sherd_fit.flow_groups import TrialGraph
from sherd_fit.flow_inspection import _combined
from sherd_fit.geometry import inverse
from sherd_fit.layouts import choices, choose, inspection_members


def offset(mm):
    pose = np.eye(4)
    pose[0, 3] = mm
    return pose.tolist()


def valid():
    return dict(skipped=0, warnings=[])


def match(a, b, distance, n=2):
    return dict(a=a, b=b, state="review", pose=offset(distance), length_mm=25.,
                support={"garf": dict(near=n)}, inspection=valid())


def collection():
    rows = [("a", "A01", 10.), ("b", "A01", 15.), ("c", "A02", 20.),
            ("d", "A02", 21.), ("e", None, None)]
    return dict(pieces=[dict(id=i, file=i+".ply", pose=None if mm is None else offset(mm),
                             status="placed" if g else "loose", group=g, area_mm2=10.)
                        for i, g, mm in rows],
                groups=[dict(id="A01", members=["a", "b"]), dict(id="A02", members=["c", "d"])],
                review=dict(apart=[]), mm_per_unit=1.,
                flow=dict(held=[match("c", "b", -3.), match("d", "e", 3., n=3)],
                          conflicts=[], seats=[], observations=[]))


def probe(ids):
    return np.array([[0., 1., 1.], [2., 1., 1.]])


class CombinedTrials(unittest.TestCase):
    def test_unchanged_fit_and_independent_export(self):
        d = collection()
        original = copy.deepcopy(d)
        old = choices(d)
        self.assertEqual(len(old), 3)
        with patch("sherd_fit.flow_inspection._summary", return_value=valid()):
            _combined(Path("."), d, {}, lambda s: None)
        self.assertEqual(old, choices(d))
        self.assertEqual(d["pieces"], original["pieces"])
        self.assertEqual(d["groups"], original["groups"])
        self.assertEqual(d["flow"]["held"], original["flow"]["held"])
        key = "flow-group-1"
        opt = choose(d, None, key)
        rows, msg = inspection_layout(d, opt)
        self.assertEqual(inspection_members(d, key), list("abcde"))
        self.assertIn("trial", msg)
        self.assertEqual([r["pose"][0][3] for r in rows], [10., 15., 18., 19., 22.])
        a, b, c, f, _ = [np.asarray(r["pose"]) for r in rows]
        np.testing.assert_allclose(inverse(a) @ b, offset(5.))
        np.testing.assert_allclose(inverse(c) @ f, offset(1.))
        trial = d["flow"]["combinations"][0]
        trial["poses"]["e"][0][3] += .01
        with self.assertRaisesRegex(ValueError, "changed"):
            inspection_layout(d, opt)
        trial["members"].pop()
        with self.assertRaisesRegex(ValueError, "members"):
            inspection_members(d, key)

    def test_does_not_pool_starts_or_include_an_open_or_warned_pair(self):
        for test in ("starts", "warnings", "open"):
            d = collection()
            r = d["flow"]["held"][0]
            if test == "starts":
                r["support"] = {"garf": dict(near=1), "garf-lora": dict(near=1)}
            elif test == "open":
                r["inspection"]["skipped"] = 1
            else:
                r["inspection"]["warnings"] = [dict(first="b", second="c")]
            self.assertFalse(list(TrialGraph(d).candidates(probe)))

    def test_excludes_hidden_conflicts_after_chaining(self):
        for source in ("review", "cuts"):
            d = collection()
            if source == "review":
                d["review"]["apart"] = [["a.ply", "e.ply"]]
            else:
                d["separations"] = [dict(a="a", b="e")]
            [(_, result, reason)] = TrialGraph(d).candidates(probe)
            self.assertIsNone(result)
            self.assertEqual(reason, "separation")
        for skip in (True, False):
            d = collection()
            verdict = dict(skipped=int(skip), warnings=[] if skip else [dict(first="a", second="e")])
            with patch("sherd_fit.flow_inspection._summary", return_value=verdict):
                _combined(Path("."), d, {}, lambda s: None)
            self.assertFalse(d["flow"]["combinations"])
            self.assertEqual(d["flow"]["combination_holds"][0]["reason"], "open" if skip else "overlap")

    def test_cycles_and_priority_of_two_contact_seat(self):
        d = collection()
        d["flow"]["held"].append(match("c", "e", 4.))
        d["flow"]["seats"] = [dict(piece="e", section=["c", "d"], pose=offset(24.1),
                                    contacts=[dict(neighbour=k, length_mm=25.) for k in "cd"],
                                    inspection=valid())]
        [(r, result, reason)] = TrialGraph(d).candidates(probe)
        self.assertIsNone(reason)
        self.assertIn("seat-1", r["links"])
        self.assertEqual(len(r["checks"]), 2)
        self.assertAlmostEqual(result["e"][0, 3], 22.1)
        d["flow"]["held"].append(match("a", "e", 40.))
        [(_, poses, reason)] = TrialGraph(d).candidates(probe)
        self.assertEqual(reason, "disagreement")
        self.assertIsNone(poses)
