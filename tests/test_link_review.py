"""Review suggestions use measurements only after assembly."""
import copy
import json
import math
import unittest

from sherd_fit.record import link_review


def row(i, gap=.01, step=.02, alternate=False, method="profile"):
    return dict(id=f"J{i:02}", evidence=method, alternate=alternate,
                gap_spread_mm=gap, wall_step_mm=step, inspect=["Only link"])


class LinkReviewTests(unittest.TestCase):
    def test_small_tray_or_missing_measurements(self):
        rows = [row(i) for i in range(18)] + [row(18, 1., 1.)]
        for i, value in enumerate([None, 0., -2., math.inf, math.nan], 19):
            rows.extend([row(i, value, 1.), row(i+5, 1., value)])
        rows.append(row(30, 4., 4., method="footprint"))
        result = link_review(rows)
        self.assertEqual(result, dict(comparable=19, minimum=20, flagged=[]))
        json.dumps(result, allow_nan=False)
        self.assertEqual(link_review([])["flagged"], [])

    def test_only_sole_links_with_both_readings_high(self):
        rows = [row(i) for i in range(16)]
        rows.extend([row(16, .3, .4, True), row(17, .3), row(18, step=.4), row(19, .3, .4)])
        earlier = copy.deepcopy(rows)
        result = link_review(rows)
        self.assertEqual(result["flagged"], ["J19"])
        self.assertEqual(result["comparable"], 20)
        self.assertNotIn("J16", result["tested"])
        self.assertEqual(len(result["tested"]), 19)
        self.assertAlmostEqual(result["log_product_limit"], math.log(.01*.02))
        self.assertEqual(link_review(reversed(rows)), result)
        self.assertEqual(rows, earlier)
        json.dumps(result, allow_nan=False)

    def test_exceeding_medians_alone_is_insufficient(self):
        rows = [row(i, .02*i, .03*i) for i in range(1, 41)]
        result = link_review(rows)
        self.assertAlmostEqual(result["median_gap_spread_mm"], .41)
        self.assertAlmostEqual(result["median_wall_step_mm"], .615)
        self.assertEqual(result["flagged"], [])

    def test_reference_includes_other_paths_and_is_scale_invariant(self):
        rows = [row(i, .03+.001*i, .02+.001*i, True) for i in range(19)]
        rows += [row(19, .5, .4), row(20, .6, .6, method="footprint")]
        for multiplier in (1., 100., .0001):
            trial = [dict(c, gap_spread_mm=c["gap_spread_mm"]*multiplier,
                          wall_step_mm=c["wall_step_mm"]*multiplier) for c in rows]
            result = link_review(trial)
            self.assertEqual(result["comparable"], 20)
            self.assertEqual(result["tested"], ["J19"])
            self.assertEqual(result["flagged"], ["J19"])
