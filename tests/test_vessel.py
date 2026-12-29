"""Small geometric controls. Run on a compute node without external data."""

import base64
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from scipy.spatial.transform import Rotation
import trimesh

from sherd_fit.geometry import Mesh, checked_pose, inverse, move, rigid
from sherd_fit.vessel import measures, prepare_skin, read_vessel, sections
from sherd_fit.vessel_search import ReferenceIndex, search


def curved_wall(xlim, ylim, flat=False):
    """Two measured skins, an irregular bend and four artificial breaks."""
    x, y = np.meshgrid(np.arange(xlim[0], xlim[1]+1.), np.arange(ylim[0], ylim[1]+1.))
    z = (8*np.sin(.079*x+.3)*np.sin(.065*y-.7) + .003*(x+y)**2
         + 16*np.exp(-((x-33)**2+(y-21)**2)/230.))
    h = 3.5 + .68*np.sin(x/18.) + .52*np.cos((x-y)/12.)
    if flat:
        z, h = x*0., x*0.+3.
    v = np.concatenate([np.column_stack((x.ravel(), y.ravel(), a.ravel()))
                        for a in [z+h, z-h]])
    seq = np.arange(x.size).reshape(x.shape)
    a, b, c, d = (t.ravel() for t in (seq[:-1, :-1], seq[:-1, 1:], seq[1:, 1:], seq[1:, :-1]))
    surface = np.vstack([np.column_stack((a, b, c)), np.column_stack((a, c, d))])
    ring = np.r_[seq[0, :-1], seq[:-1, -1], seq[-1, :0:-1], seq[:0:-1, 0]]
    j, k = ring, np.roll(ring, -1)
    edge = np.vstack([np.column_stack((j, j+x.size, k)), np.column_stack((k, j+x.size, k+x.size))])
    mesh = trimesh.Trimesh(v, np.vstack([surface, surface[:, ::-1]+x.size, edge]), process=False)
    assert mesh.is_volume
    return mesh


def make_control(root, flat=False, scale=1.):
    reference = curved_wall((-74, 74), (-54, 54), flat)
    pos = rigid(Rotation.from_rotvec([.92, -1.25, 2.17]).as_matrix(), [47., -135., 327.])
    sherd = curved_wall((-14, 53), (-18, 41), flat)
    # The source has a random orientation and translation. The reference
    # uses different units, opposite winding and a different native size.
    sherd.apply_transform(pos)
    sherd.export(root/"part.ply")
    reference.apply_scale(.1/scale)
    reference.invert()
    reference.export(root/"vessel.ply")
    target = read_vessel(root/"vessel.ply", "cm")
    part = prepare_skin((root/"part.ply", 1., {"pose": None, "id": "S001"}))
    section = sections({"groups": []}, [part])[0]
    expected = inverse(pos)
    expected[:3, 3] -= scale*target.centre
    return target, section, expected, sherd


class MeasureTest(unittest.TestCase):
    def test_search_mask_changes_correspondences_but_preserves_the_drawing(self):
        from sherd_fit.vessel import sample_vessel
        from sherd_fit.vessel_search import wall_readings
        from sherd_fit.vessel_recheck import _reordered
        from sherd_fit.mapping import Tray
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"patches.ply"
            # Two distinct patches. Mark just one corner of the first.
            header = ("ply\nformat ascii 1.0\nelement vertex 6\nproperty float x\nproperty float y\n"
                      "property float z\nproperty uchar guessed\nelement face 2\n"
                      "property list uchar int vertex_indices\nend_header\n")
            body = ("0 0 0 1\n20 0 0 0\n0 20 0 0\n60 0 0 0\n80 0 0 0\n60 20 0 0\n"
                    "3 0 1 2\n3 3 4 5\n")
            path.write_text(header+body, encoding="ascii")
            full = read_vessel(path, "mm")
            subset = read_vessel(path, "mm", ignore_marked=True)
            self.assertEqual(subset.flagged.tolist(), [True, False])
            self.assertEqual(subset.info["flagged_share"], .5)
            np.testing.assert_array_equal(full.mesh.v, subset.mesh.v)
            np.testing.assert_array_equal(full.mesh.f, subset.mesh.f)
            cloud, faces = sample_vessel(full, 100, 22)
            np.testing.assert_array_equal(faces, sample_vessel(subset, 100, 22)[1])
            self.assertTrue(wall_readings(ReferenceIndex(full), 1., cloud, 1.)[1].all())
            tray = Tray({}, [], {}, {}, set(), {})
            _, reordered = _reordered(tray, subset, 13)
            for guide in (subset, reordered):
                index = ReferenceIndex(guide)
                for idx in (index.coarse, index.fine):
                    self.assertFalse(guide.flagged[idx.faces].any())
                _, hit, close, flagged, _ = wall_readings(index, 1., cloud, 1.)
                np.testing.assert_array_equal(hit, faces == 1)
                np.testing.assert_array_equal(hit, close)
                self.assertFalse(flagged.any())
            for initial, replacement, message in [("60 0 0 0", "60 0 0 1", "no unmarked"),
                                                  ("0 0 0 1", "0 0 0 0", "no marked")]:
                path.write_text(header+body.replace(initial, replacement), encoding="ascii")
                with self.assertRaisesRegex(ValueError, message):
                    read_vessel(path, "mm", ignore_marked=True)
            path = Path(tmp)/"shape.obj"
            trimesh.creation.box().export(path)
            with self.assertRaisesRegex(ValueError, "guessed"):
                read_vessel(path, "mm", ignore_marked=True)

    def test_integral_and_edges(self):
        mesh = curved_wall((-21, 21), (-15, 15), True)
        m = Mesh(mesh.vertices, mesh.faces)
        v = measures(m)
        self.assertTrue(v["closed"])
        self.assertAlmostEqual(v["volume_mm3"], 42*30*6)
        self.assertFalse(measures(Mesh(m.v, m.f[2:]))["closed"])

    def test_closed_edges_do_not_guarantee_usable_volume(self):
        from sherd_fit.vessel_clay import clay_check
        from sherd_fit.vessel_surface import self_crossing
        first = trimesh.creation.box([10., 8., 12.])
        second = trimesh.creation.box([5., 7., 6.])
        second.apply_translation([3.5, 1.4, .23])
        folded = trimesh.util.concatenate([first, second])
        mesh = Mesh(folded.vertices, folded.faces)
        single = Mesh(first.vertices, first.faces)
        info = measures(mesh)
        self.assertTrue(info["closed"])
        self.assertIsNotNone(info["self_crossing_mm"])
        self.assertIsNone(self_crossing(single))
        # Just touching along an edge cannot establish a proper crossing.
        other = second.copy()
        other.apply_translation([4., 6.1, 0.])
        pair = trimesh.util.concatenate([first, other])
        self.assertIsNone(self_crossing(Mesh(pair.vertices, pair.faces)))
        limit = clay_check({"S001": single}, info, [dict(scale=1., volume_mm3=5000.)])
        self.assertFalse(limit["guide_usable"])
        self.assertIsNone(limit["sizes"][0]["exceeds_enclosures"])

    def test_confirmed_crossings_need_two_strict_interiors(self):
        from sherd_fit.vessel_surface import _exact_hit
        tri = [[0., 0., 0.], [4., 0., 0.], [0., 4., 0.]]
        self.assertTrue(_exact_hit([[1., 1., -1.], [1., 1., .25]], tri))
        self.assertFalse(_exact_hit([[2., 2., -1.], [2., 2., 1.]], tri))
        self.assertFalse(_exact_hit([[1., 1., 0.], [1., 1., 1.]], tri))
        self.assertFalse(_exact_hit([[1., 1., -1.], [1., 1., -.25]], tri))
        self.assertFalse(_exact_hit([[0., 0., 0.], [2., 2., 0.]], tri))

    def test_a_self_crossing_retains_a_warning_without_a_solid_claim(self):
        from sherd_fit.mapping import classify_overlaps
        hit = dict(first="S001", second="S002", radius_mm=.8, status="inside", units=["A01", "A01"])
        data = dict(found=[hit], suspected=[])
        parts = {"S001": dict(self_crossing_mm=None), "S002": dict(self_crossing_mm=[2., 3., 1.])}
        classify_overlaps(data, parts)
        self.assertEqual(data["found"], [])
        self.assertEqual(data["suspected"][0]["clearance_mm"], .8)
        self.assertEqual(data["suspected"][0]["self_crossing"], ["S002"])
        self.assertNotIn("radius_mm", data["suspected"][0])
        self.assertEqual(data["suspected"][0]["units"], ["A01", "A01"])

    def test_band_envelopes_include_cut_edges_and_the_real_offset(self):
        from sherd_fit.vessel_bounds import boundary_limits, MARGINS
        from sherd_fit.vessel_clay import clay_check
        box = trimesh.creation.box([13., 18., 29.])
        real = Mesh(box.vertices, box.faces)
        # No vertices in any interior band. Intersections still define its rectangle.
        test = boundary_limits(real, count=32)
        for d, v in zip(MARGINS, test, strict=True):
            axes = [13., 18., 29.]
            limits = [(x+2*d)*(a*b+2*d*(a+b)+np.pi*d*d)
                      for x, a, b in (np.roll(axes, i) for i in range(3))]
            self.assertAlmostEqual(v, min(limits), places=6)
        translation = rigid(Rotation.from_rotvec([.4, .1, .2]).as_matrix(), [340., 781., -132.])
        shifted = Mesh(move(translation, real.v), box.faces)
        np.testing.assert_allclose(boundary_limits(shifted, count=32), test, atol=1.e-6)
        scans = {"S001": real, "S002": shifted}
        stats = {k: {"boundary_limits_mm3": test} for k in scans}
        v = 2*test[3]
        result = clay_check(scans, measures(real), [dict(scale=1., volume_mm3=v)], stats)
        self.assertAlmostEqual(result["margins"][3]["upper_mm3"], v)
        self.assertTrue(result["sizes"][0]["exceeds_enclosures"])
        self.assertEqual(result["sizes"][0]["exceeds_bands"][:4], [True, True, True, False])
        stats["S002"]["boundary_limits_mm3"] = None
        self.assertFalse(clay_check(scans, measures(real), [], stats)["margins"])

    def test_upper_estimate_includes_each_active_scan_once(self):
        from sherd_fit.vessel_clay import clay_check
        box = trimesh.creation.box(extents=[2., 4., 3.])
        whole = Mesh(box.vertices, box.faces)
        # Missing triangles, same full extents and an unrelated scanner origin.
        open_part = Mesh(box.vertices + [3.e6, 2.e6, 1.e6], box.faces[2:])
        trials = [dict(scale=s, volume_mm3=48.*s**3) for s in (.9, 1., 1.1)]
        guide = dict(closed=True, volume_mm3=48.)
        active = {"S001": whole, "S002": open_part}
        result = clay_check(active, guide, trials)
        self.assertAlmostEqual(result["total_mm3"], 48.)
        self.assertEqual([x["exceeds_enclosures"] for x in result["sizes"]], [False, False, True])
        guide["closed"] = False
        self.assertTrue(all(x["exceeds_enclosures"] is None for x in clay_check(active, guide, trials)["sizes"]))

    def test_flat_piece_does_not_produce_a_false_shortage(self):
        from sherd_fit.vessel_clay import clay_check
        box = trimesh.creation.box()
        flat = Mesh(box.vertices*[1., 1., 0.], box.faces)
        report = clay_check({"S001": flat, "S002": Mesh(box.vertices, box.faces)},
                            dict(closed=True, volume_mm3=400.), [dict(scale=1., volume_mm3=400.)])
        self.assertIsNone(report["total_mm3"])
        self.assertEqual(report["unavailable"], ["S001"])
        self.assertIsNone(report["sizes"][0]["exceeds_enclosures"])

    def test_held_rigid_in_a_bigger_shell(self):
        with TemporaryDirectory() as tmp:
            ref, group, truth, part = make_control(Path(tmp), scale=1.2)
            self.assertTrue(ref.info["closed"])
            self.assertFalse(ref.info["has_flags"])
            self.assertTrue(group.eligible)
            rows = search(ReferenceIndex(ref), group, 1.2, 2.)
            pose = checked_pose(rows[0]["pose"], "S001")
            error = np.linalg.norm(move(pose, part.vertices)-move(truth, part.vertices), axis=1)
            self.assertGreater(rows[0]["support"], .92)
            self.assertLess(np.quantile(error, .95), 1.5)

    def test_a_local_feature_can_differ(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref, group, truth, part = make_control(root, scale=1.2)
            drawing = trimesh.load(root/"vessel.ply", process=False)
            x, y = drawing.vertices[:, :2].T*12.
            drawing.vertices[:, 2] += 14.*np.exp(-((x-5.)**2+(y-10.)**2)/120.)/12.
            drawing.export(root/"different.ply")
            changed = read_vessel(root/"different.ply", "cm")
            truth[:3, 3] -= 1.2*(changed.centre-ref.centre)
            row = search(ReferenceIndex(changed), group, 1.2, 2.)[0]
            error = np.linalg.norm(move(np.array(row["pose"]), part.vertices)-move(truth, part.vertices), axis=1)
            self.assertLess(np.quantile(error, .95), 1.5)
            self.assertGreater(row["support"], .75)
            self.assertLess(row["support"], .95)

    def test_an_unmarked_plane_has_alternatives(self):
        with TemporaryDirectory() as tmp:
            ref, group, _, _ = make_control(Path(tmp), flat=True)
            rows = search(ReferenceIndex(ref), group, 1., 2.)
            self.assertGreaterEqual(sum(r["support"] > .9 for r in rows), 2)


class LayoutTest(unittest.TestCase):
    def test_one_size_for_all_and_native_comparator(self):
        from sherd_fit.mapping import sizes_to_scales
        self.assertEqual(sizes_to_scales("85,85,125"), [.85, 1., 1.25])
        self.assertEqual(sizes_to_scales([100]), [1.])
        for value in ("", "0", "NaN", "-1", "inf", "501", "a", []):
            with self.assertRaises(ValueError):
                sizes_to_scales(value)

    def test_fixed_position_checks_keep_the_measured_denominator(self):
        from sherd_fit.mapping import sensitivity
        trial = dict(selected={"S001": 0}, on_guess=.6, observed_support=.9,
                     offers={"S001": [dict(support=.9, guessed=.6, close=.75,
                                      members={"S001": dict(fraction=.9, on_guess=.6, close=.75)})]})
        report = sensitivity(trial)
        self.assertEqual(report["without_marked"]["count"], 0)
        self.assertEqual(report["at_2mm"]["count"], 1)
        self.assertAlmostEqual(report["marked_share"], 2/3)
        self.assertEqual(trial["selected"], {"S001": 0})
        empty = sensitivity(dict(selected={}, on_guess=0., observed_support=0.))
        self.assertIsNone(empty["marked_share"])

    def test_direction_check_rejects_two_parallel_sides(self):
        from types import SimpleNamespace
        from sherd_fit.vessel import Samples
        from sherd_fit.vessel_turns import _pairs
        points = np.array([[0., 0, 0], [35., 0, 6.]])
        normals = np.array([[0., 0, 1.], [0., 0, -1.]])
        parts = [SimpleNamespace(test=Samples(points, normals), area=2.)]
        group = SimpleNamespace(parts=parts, area=2.)
        self.assertEqual(len(_pairs(group)[1]), 0)
        normals[1] = [1., 0., 0.]
        self.assertGreater(len(_pairs(group)[1]), 30000)
        points[1] = [1., 0., 6.]
        self.assertEqual(len(_pairs(group)[1]), 0)

    def test_repeat_distinguishes_a_return_a_shift_and_an_absence(self):
        from types import SimpleNamespace
        from sherd_fit.vessel import Samples
        from sherd_fit.vessel_recheck import summarize
        samples = Samples(np.array([[10., 0., 0.], [20., 0., 0.]]), np.ones((2, 3)))
        group = SimpleNamespace(key="S001", parts=[SimpleNamespace(test=samples)])
        start = dict(selected={"S001": 0}, offers={"S001": [dict(pose=np.eye(4).tolist())]})
        shifts = [dict(poses={"S001": rigid(np.eye(3), [d, 0., 0.]).tolist()}) for d in (1., 15.)]
        shifts.append(dict(poses={"S001": rigid(np.eye(3), [0., 4., 3.]).tolist()}))
        shifts.append(dict(poses={}))
        record = summarize([group], start, shifts)
        self.assertEqual(record["consistent_count"], 0)
        self.assertEqual(record["groups"]["S001"], dict(seen=3, returned=2, rms_mm=[1., 15., 5., None],
                                                       z_rms_mm=[0., 0., 3., None]))

    def test_open_surface_crossing_vetoes_a_layout_and_tries_another_pose(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from sherd_fit.vessel_layout import place
        from sherd_fit.vessel_surface import Surface, crossing
        f = np.array([[0, 1, 2]])
        left = Mesh(np.array([[0., 0, 0], [4., 0, 0], [0., 4., 0]]), f)
        right = Mesh(np.array([[1., 1., -2.], [1., 1., 1.], [1., 4., -1.]]), f)
        a, b = Surface("S001", left, False), Surface("S002", right, False)
        self.assertIsNotNone(crossing(a, b))
        self.assertIsNotNone(crossing(b, a))
        self.assertIsNone(crossing(a, Surface("S002", Mesh(right.v+[0., 0., 2.], f), False)))
        self.assertIsNone(crossing(a, a))
        def group(key):
            return SimpleNamespace(key=key, area=10., parts=[SimpleNamespace(key=key, stats={"closed": False})])
        poses = [dict(pose=np.eye(4).tolist()), dict(pose=rigid(np.eye(3), [20., 0., 0.]).tolist())]
        choices = (["S001", "S002", "S002"], [0, 0, 1], [10., 9., 7.], set())
        with patch("sherd_fit.vessel_layout.candidates", return_value=choices):
            result = place([group("S001"), group("S002")], dict(S001=poses[:1], S002=poses), set(),
                           dict(S001=left, S002=right))
        self.assertEqual(result["selected"], {"S001": 0, "S002": 1})
        self.assertAlmostEqual(result["separate_fit"], .95)
        self.assertAlmostEqual(result["objective"], .85)
        self.assertEqual(result["vetoes"][0]["status"], "crossing")
        self.assertEqual(result["overlap"]["found"], [])
        self.assertEqual(result["overlap"]["surface_pairs"], 1)
        self.assertEqual(result["overlap"]["tested"], 0)

    def test_every_layout_is_distinct_from_same_sherd(self):
        from sherd_fit.vessel_recheck import area_classes
        owners = np.array([[1, 0, 1, 1, 2], [1, 0, 2, 0, 2], [1, 0, 1, 1, 0]])
        info, classes = area_classes(owners, np.array([True, False, False, True, False]))
        self.assertEqual(classes.tolist(), [3, 0, 2, 1, 1])
        self.assertEqual(info, dict(samples=5, layouts=3, visits=[1, 0, 2, 2],
                                    counts=[1, 2, 1, 1], on_marked=[0, 1, 0, 1], first=4))

    def test_omitting_a_section_preserves_the_indices_of_all_other_sherds(self):
        from types import SimpleNamespace as Row
        from sherd_fit.vessel import Samples
        from sherd_fit.vessel_layout import footprint_owners
        guide = Samples(np.array([[x, 0., 0.] for x in [0., 5., 5.51, 5., 5.5]]),
                        np.array([[0., 0., 1.]]*3 + [[0., 1., 0.], [0., 0., 1.]]))
        part = Row(train=guide.take([0]))
        groups = [Row(key=k, parts=[part]) for k in ("a", "b")]
        poses = dict(b=rigid(np.eye(3), [10., 0., 0.]))
        def owners():
            return footprint_owners(guide, 2., groups, poses, 1.).tolist()
        self.assertEqual(owners(), [0, 2, 0, 0, 2])
        poses.update(a=np.eye(4))
        self.assertEqual(owners(), [1, 2, 0, 0, 2])
        poses.clear()
        self.assertEqual(owners(), [0]*5)

    def test_packing_beats_greedy(self):
        from sherd_fit.vessel_layout import packing
        chosen, _ = packing(["A01", "A01", "A02", "S010"], [10, 6, 5, 4], {(0, 2), (0, 3)})
        self.assertEqual(set(chosen), {1, 2, 3})
        self.assertEqual(packing([], [], set()), ([], "empty"))

    def test_crossing_and_open_solids(self):
        from sherd_fit.vessel_layout import paired_witnesses
        box = trimesh.creation.box([18, 12, 9])
        m, n = (Mesh(box.vertices+[x, 0., 0.], box.faces) for x in [0., 15.])
        items = [("S001", "A01", m, True), ("S002", "A01", n, True),
                 ("S003", "A02", None, False)]
        check = paired_witnesses(items, False)
        self.assertEqual(len(check["found"]), 1)
        self.assertGreater(check["found"][0]["radius_mm"], .35)
        self.assertEqual(paired_witnesses(items, True)["skipped"], 2)

    def test_a_wide_base_cannot_hide_a_missed_rim(self):
        from sherd_fit.vessel_layout import qualified
        self.assertFalse(qualified(dict(support=.86, weakest=.03)))
        self.assertTrue(qualified(dict(support=.86, weakest=.52)))

    def test_one_different_feature_does_not_break_a_group(self):
        from sherd_fit.vessel_layout import compatible, qualified
        row = dict(support=.78, weakest=.08, members={
            "S001": {"fraction": .97}, "S002": {"fraction": .95}, "S003": {"fraction": .08}})
        self.assertTrue(compatible(row))
        self.assertFalse(qualified(row))
        row["members"]["S002"]["fraction"] = .45
        self.assertFalse(compatible(row))


class MapProductTest(unittest.TestCase):
    def _tray(self, root):
        from sherd_fit.engine import inventory_id
        from sherd_fit.intake import digest
        src = root/"scans"
        src.mkdir()
        _, _, truth, part = make_control(root, scale=1.2)
        shard = src/"part.ply"
        shard.write_bytes((root/"part.ply").read_bytes())
        fingerprint = digest(shard)
        data = dict(schema="sherd-fit/tray-1", title="A tray </script> & a test",
                    input_units="mm", mm_per_unit=1, tray=inventory_id([(shard.name, fingerprint)], "mm"),
                    pieces=[dict(id="S001", file=shard.name, sha256=fingerprint, colour="#942c16",
                                 group=None, status="loose", pose=None)], groups=[])
        (root/"placements.json").write_text(json.dumps(data), encoding="utf-8")
        return src, truth, part

    def test_map_with_local_exclusion_preserves_guide_and_assembly(self):
        from sherd_fit.cli import main
        from sherd_fit.intake import digest
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, _, _ = self._tray(root)
            guide = root/"vessel.ply"
            saved = root/"placements.json"
            before = saved.read_bytes()
            areas = root/"areas.json"
            request = dict(schema="sherd-fit/regions-1", guide_sha256=digest(guide), units="cm",
                           boxes=[[[0., 0., 0.], [.12, 1., 1.]]])
            areas.write_text(json.dumps(request), encoding="utf8")
            out = root/"masked"
            rc = main(["map", str(src), "--out", str(out), "--placements", str(saved),
                       "--reference", str(guide), "--reference-units", "cm", "--regions", str(areas),
                       "--workers", "2", "--quality", "quick", "--tolerance-mm", "2", "--sizes", "120"])
            self.assertEqual(rc, 0)
            self.assertEqual((out/"placements.json").read_bytes(), before)
            self.assertEqual(digest(guide), request["guide_sha256"])
            record = json.loads((out/"vessel.json").read_text(encoding="utf8"))
            ref = record["reference"]
            self.assertEqual(ref["regions"], request)
            self.assertTrue(0. < ref["region_share"] < 1.)
            self.assertAlmostEqual(ref["region_share"]+ref["fit_share"], 1.)
            self.assertEqual(ref["volume_mm3"], read_vessel(guide, "cm").info["volume_mm3"])
            self.assertLess(record["guide_error_mm"], .002)
            html = (out/"review.html").read_text(encoding="utf8")
            self.assertNotIn("/*AREA_SCRIPT*/", html)
            self.assertIn('id="area-save"', html)
            data = json.loads(html.split('id="payload">')[1].split('</script>')[0])
            views = data["gallery"]["region_views"]
            self.assertEqual([v["axes"] for v in views], [[0, 1], [0, 2], [1, 2]])
            for view in views:
                for n, ax in zip(view["dims"], view["axes"]):
                    self.assertGreaterEqual(n, view["ppm"]*ref["extent_mm"][ax])

    def test_cli_to_verified_models_and_offline_review(self):
        from sherd_fit.cli import main
        from sherd_fit.intake import digest
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, truth, part = self._tray(root)
            before = (root/"placements.json").read_bytes()
            out = root/"study"
            rc = main(["map", str(src), "--out", str(out), "--placements", str(root/"placements.json"),
                       "--reference", str(root/"vessel.ply"), "--reference-units", "cm",
                       "--workers", "2", "--quality", "quick", "--tolerance-mm", "2", "--sizes", "120"])
            self.assertEqual(rc, 0)
            self.assertEqual((out/"placements.json").read_bytes(), before)
            report = json.loads((out/"vessel.json").read_text(encoding="utf-8"))
            self.assertEqual(report["placements_sha256"], digest(root/"placements.json"))
            self.assertEqual(report["reference"]["sha256"], digest(root/"vessel.ply"))
            self.assertEqual(report["preferred"], 1)
            selected = report["trials"][report["preferred"]]
            self.assertEqual(selected["count"], 1)
            self.assertGreater(selected["observed_support"], .92)
            self.assertLess(selected["footprint"]["fraction"], .45)
            pose = checked_pose(report["scans"]["S001"]["pose"], "S001")
            error = np.linalg.norm(move(pose, part.vertices)-move(truth, part.vertices), axis=1)
            self.assertLess(np.quantile(error, .95), 1.5)
            page = (out/"review.html").read_text(encoding="utf-8")
            self.assertNotIn("A tray </script>", page)
            self.assertNotIn("/*PAYLOAD*/", page)
            self.assertIn("data:image/", page)
            ids = re.findall(r'\sid="([^"]+)"', page.split('id="payload">')[0])
            self.assertEqual(len(ids), len(set(ids)), "Duplicate controls can hide the editor")
            self.assertIn('<dialog id="guide-areas"', page)
            self.assertIn('<img id="area-model"', page)
            self.assertIn('id="credit-rows"', page)
            self.assertNotIn("/*CREDIT_SCRIPT*/", page)
            self.assertIn('id="map-margin"', page)
            self.assertIn('id="table-margin"', page)
            self.assertEqual(len(report["clay"]["margins"]), 8)
            self.assertIn("guide_exceeds_upper_at_1mm", (out/"sizes.csv").read_text())
            self.assertIn("too_short_rigid", (out/"sizes.csv").read_text())
            self.assertEqual(report["span"]["strongest"], "S001")
            self.assertIn('id="span-check"', page)
            self.assertIn('"spans":{"guide":{"image":"data:image/', page)
            self.assertIn(':S001-0"', page)
            self.assertIn('"repeat1-3"', page)
            self.assertEqual(len(report["stability"]["1"]["repeats"]), 4)
            check = report["stability"]["1"]["surface"]
            self.assertEqual(check["first"], selected["footprint"]["covered"])
            self.assertEqual(check["layouts"], 5)
            self.assertEqual(check["counts"][2], 0)  # only one sherd
            self.assertGreater(check["counts"][3], 0)
            self.assertEqual(check["nearest"]["S001"]["points"], check["counts"][3])
            self.assertEqual(check["nearest"]["S001"]["on_marked"], check["on_marked"][3])
            self.assertEqual(sum(check["counts"]), 75000)
            self.assertEqual(sum(check["visits"]), 75000)
            payload = json.loads(page.split('id="payload">')[1].split('</script>')[0])
            gallery = payload["gallery"]
            bundle = gallery["models"]
            self.assertEqual(bundle["study_sha256"], digest(out/"vessel.json"))
            self.assertEqual(bundle["layouts"][0]["layout"]["key"], "map")
            expected = sum(t["count"] > 0 for t in report["trials"])
            expected += sum(t["count"] > 0 for c in report["stability"].values() for t in c["repeats"])
            self.assertEqual(len(bundle["layouts"]), expected)
            self.assertEqual(set(bundle["layouts"][0]["transforms"]), {"S001"})
            self.assertIn('id="model-open"', page)
            self.assertNotIn("/*MODEL_SCRIPT*/", page)
            self.assertEqual(len(gallery["contacts"]), len(report["trials"]))
            for t, tables in zip(report["trials"], gallery["contacts"]):
                self.assertEqual(len(tables), t["count"])
                for k, observation in tables.items():
                    n = len(base64.b64decode(observation["xyz"]))//6
                    self.assertLessEqual(observation["marked"], n)
                    self.assertLessEqual(n, observation["samples"])
                    self.assertAlmostEqual(n/observation["samples"], t["observed_support"])
                    self.assertAlmostEqual(observation["marked"]/observation["samples"], t["on_guess"])
            self.assertEqual(set(gallery["areas"]), set(gallery["basic"]))
            for layers in gallery["areas"].values():
                self.assertEqual(len(layers["1"]), 3)
                self.assertTrue(all(uri.startswith("data:image/png;base64,") for uri in layers["1"]))
            self.assertIn('"dots":"data:image/png;base64,', page)
            self.assertEqual(selected["sensitivity"]["without_marked"]["count"], 1)
            self.assertIn(b'"alphaMode":"BLEND"', (out/"models/Study.glb").read_bytes())
            self.assertIn('"section":{"image":', page)
            self.assertTrue(all((out/f).is_file() for f in report["models"]))
            self.assertIn("models/Study.glb", report["models"])
            self.assertTrue((out/"preview.png").is_file())
            self.assertEqual(len((out/"map.csv").read_text().splitlines()), 2)
            self.assertEqual(len((out/"sizes.csv").read_text().splitlines()), 3)

    def test_empty_layout_still_shows_a_guide(self):
        from sherd_fit.mapping import map_vessel
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, _, _ = self._tray(root)
            # A small flat *open* patch cannot accommodate the curved sherd.
            guide = trimesh.Trimesh(vertices=[[0., 0., 0.], [3., 0., 0.], [0., 3., 0.]],
                                    faces=[[0, 1, 2]], process=False)
            guide.export(root/"open.ply")
            out = root/"study"
            map_vessel(src, out, placements=root/"placements.json", reference=root/"open.ply",
                       reference_units="mm", sizes="100", quality="quick", tolerance=.5,
                       progress=lambda _: None)
            report = json.loads((out/"vessel.json").read_text(encoding="utf-8"))
            self.assertEqual(report["trials"][0]["count"], 0)
            self.assertEqual(report["stability"], {})
            self.assertIn('"areas":{}', (out/"review.html").read_text(encoding="utf-8"))
            self.assertIsNone(report["turn_check"]["preferred"])
            self.assertIsNone(report["clay"]["sizes"][0]["exceeds_enclosures"])
            self.assertTrue((out/"models/Study.glb").exists())
            self.assertFalse((out/"models/Surviving.obj").exists())
            self.assertTrue((out/"preview.png").exists())

    def test_refuse_wrong_inventory_or_same_piece(self):
        from sherd_fit.mapping import map_vessel
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, _, _ = self._tray(root)
            out = root/"study"
            args = dict(placements=root/"placements.json", reference_units="mm")
            with self.assertRaisesRegex(ValueError, "outside"):
                map_vessel(src, out, reference=src/"part.ply", **args)
            with self.assertRaisesRegex(ValueError, "duplicates"):
                map_vessel(src, out, reference=root/"part.ply", **args)
            (src/"other.ply").write_bytes((root/"part.ply").read_bytes())
            with self.assertRaisesRegex(ValueError, "differ"):
                map_vessel(src, out, reference=root/"vessel.ply", **args)
            self.assertFalse(out.exists())
