"""Small geometric controls. Run on a compute node without external data."""

import json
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
    def test_integral_and_edges(self):
        mesh = curved_wall((-21, 21), (-15, 15), True)
        m = Mesh(mesh.vertices, mesh.faces)
        v = measures(m)
        self.assertTrue(v["closed"])
        self.assertAlmostEqual(v["volume_mm3"], 42*30*6)
        self.assertFalse(measures(Mesh(m.v, m.f[2:]))["closed"])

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
        self.assertEqual(result["vetoes"][0]["status"], "crossing")
        self.assertEqual(result["overlap"]["found"], [])
        self.assertEqual(result["overlap"]["surface_pairs"], 1)
        self.assertEqual(result["overlap"]["tested"], 0)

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
            self.assertIn(':S001-0"', page)
            self.assertIn('"repeat1-3"', page)
            self.assertEqual(len(report["stability"]["1"]["repeats"]), 4)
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
