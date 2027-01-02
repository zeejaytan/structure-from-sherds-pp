"""An expanded search must agree with separately run contexts."""

from copy import deepcopy
from types import SimpleNamespace
import unittest

import numpy as np

from sherd_fit import flow
from sherd_fit._flow_worker import _clouds
from sherd_fit.flow_assist import _votes
from sherd_fit.flow_sections import Blocks, Unit, check_control
from sherd_fit.geometry import rigid
from sherd_fit.predict import _return_motion, _search_jobs, _search_samples


def shift(x):
    return rigid(np.eye(3), [x, 0., 0.])


def samples(n, offset):
    return dict(areas=np.arange(1, n+1, dtype=float),
                **{f"s{i}": np.full((5000, 6), float(offset+i)) for i in range(n)})


class SearchViews(unittest.TestCase):
    def setUp(self):
        self.pieces = [SimpleNamespace(name=f"{i}.ply", digest=str(i)*64, extent=20.+i,
                                      thickness=3., area=i+10.) for i in range(7)]
        self.active = [0, 1, 3, 4, 5, 6]
        self.names = [self.pieces[i].name for i in self.active]
        self.blocks = Blocks([[0, 2], [1], [3], [4, 5]], [Unit(10., 35., 4.)]*4,
                             [shift(x) for x in (1, 2, 30, 4, 5, 60)], samples(4, 20), [], set())
        self.frames = [shift(i+1) for i in range(6)]

    def jobs(self, method="garf", draws=1):
        return _search_jobs(method, self.active, self.pieces, 8, draws, [], set(),
                            self.blocks, None)

    def observation(self, job):
        out = dict(poses=[shift(100*i) for i in range(len(job["ids"]))],
                   groups=[0]*len(job["ids"]))
        return _return_motion(out, job, self.frames, self.names, self.blocks)

    def info(self):
        return dict(schema=flow.SEARCH_SCHEMA, method="garf", pose_units="mm", units="mm",
                    window=16, local_window=5, checkpoint_sha256="a"*64,
                    fixed_blocks=self.blocks.names(self.pieces, self.active),
                    inventory=flow.inventory(self.pieces),
                    predictions=[self.observation(q) for q in self.jobs()])

    def test_mixed_inputs_use_separate_samples_and_local_scales(self):
        loose = samples(6, 0)
        combined = _search_samples(loose, self.blocks)
        self.assertEqual(len(combined["areas"]), 10)
        self.assertEqual(len(loose["areas"]), 6)
        for method in ("garf", "tora"):
            jobs = self.jobs(method, 2)
            self.assertEqual({j["seed"] for j in jobs}, {8, 9})
            self.assertEqual({j["context"] for j in jobs}, {"standard", "local", "local-sections"})
            for job in jobs:
                ids = job["ids"]
                pooled = job["context"] == "local-sections"
                self.assertTrue(all((i >= 6) == pooled for i in ids))
                ref = self.blocks.arrays if pooled else loose
                keys = [i-6 for i in ids] if pooled else ids
                expected = _clouds(ref, keys)
                got = _clouds(combined, ids)
                for a, b in zip(got, expected):
                    if isinstance(a, list):
                        for x, y in zip(a, b):
                            np.testing.assert_array_equal(x, y)
                    else:
                        np.testing.assert_array_equal(a, b)
                if method == "garf":
                    span = 35. if pooled else max(self.pieces[self.active[i]].extent for i in keys)
                    self.assertEqual(job["unit_mm"], span)

    def test_mixed_frames_restore_positions_and_exclude_internal_votes(self):
        info = self.info()
        frames = flow.decode(info, self.pieces, "mm")
        loose = next(f for f in frames if f.context == "standard")
        section = next(f for f in frames if f.blocks)
        self.assertEqual(set(section.groups[0]), set(self.active))
        self.assertEqual(set(loose.groups[0]), set(self.active))
        self.assertEqual(loose.groups[0][3][0, 3], 203)
        self.assertEqual(section.groups[0][3][0, 3], 30)
        self.assertEqual(section.groups[0][6][0, 3], 360)
        self.assertIn((0, 3), [(i, j) for i, j, _ in loose.pairs()])
        self.assertNotIn((0, 3), [(i, j) for i, j, _ in section.pairs()])
        groups = [SimpleNamespace(poses={0: shift(0), 3: shift(29)}),
                  SimpleNamespace(poses={5: shift(0), 6: shift(55)})]
        check_control(frames, groups, self.active)
        groups[0].poses[3] = shift(31)
        with self.assertRaisesRegex(ValueError, "internally"):
            check_control(frames, groups, self.active)

    def test_duplicate_contexts_do_not_create_votes(self):
        jobs = _search_jobs("garf", [0, 1, 3, 4], self.pieces, 4, 3, [], set(), None, None)
        self.assertEqual([j["context"] for j in jobs], ["standard"]*3)
        points = np.eye(3)
        trial = SimpleNamespace(frames=[], samples=[points]*2, observed={
            "garf-lora": {(0, 1): [(7, shift(0))]*3 + [(8, shift(12))]}})
        self.assertEqual(_votes(trial, 0, 1, shift(0), ["garf-lora"]), 1)
        self.blocks.apart = {(i, j) for i in range(4) for j in range(i+1, 4)}
        self.assertNotIn("local-sections", {j["context"] for j in self.jobs()})

    def test_bad_contexts_and_incomplete_sections_fail_closed(self):
        original = self.info()
        for field, value in [("method", "moca"), ("window", 5), ("local_window", 16),
                             ("fixed_blocks", []), ("free_anchor", True)]:
            with self.assertRaises(ValueError):
                flow.decode(dict(original, **{field: value}), self.pieces, "mm")
        for bad in ("no-tag", "invented", "one-member", "loose-only", "one-seed"):
            info = deepcopy(original)
            row = next(x for x in info["predictions"] if x["context"] == "local-sections")
            if bad == "no-tag":
                del row["context"]
            elif bad == "invented":
                row["context"] = "unknown"
            elif bad == "one-member":
                del row["poses"]["3.ply"]
                row["groups"][0].remove("3.ply")
            elif bad == "loose-only":
                info["predictions"].remove(row)
            else:
                row["seed"] = 99
            with self.assertRaises(ValueError):
                flow.decode(info, self.pieces, "mm")
        info = deepcopy(original)
        del info["fixed_blocks"]
        info["predictions"] = [q for q in info["predictions"] if q["context"] == "standard"]
        self.assertEqual(len(flow.decode(info, self.pieces, "mm")), 1)
        with self.assertRaises(ValueError):
            flow.decode(dict(info, schema=flow.SCHEMA), self.pieces, "mm")
