"""Saved motions, missing pieces, independent groups and a separate guide."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import trimesh

from sherd_fit.cli import main
from sherd_fit.engine import inventory_id
from sherd_fit.export3d import export_model
from sherd_fit.intake import digest
from sherd_fit.layouts import choices
from sherd_fit.models import _TO_GLTF
from sherd_fit.record import dump
from sherd_fit.vessel import read_vessel


def shift(x, y=0., z=0.):
    t = np.eye(4)
    t[:3, 3] = [x, y, z]
    return t.tolist()


def history(path):
    raw = path.read_bytes()
    length = int.from_bytes(raw[12:16], "little")
    return json.loads(raw[20:20+length])["asset"]["extras"]


def names(path):
    return set(trimesh.load(path, force="scene", process=False).graph.nodes_geometry)


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root/"input"
        self.src.mkdir()
        self.saved, self.vessel, self.guide = [self.root/k for k in ("positions.json", "vessel.json", "g.ply")]
        trimesh.creation.icosphere(subdivisions=2, radius=5.).export(self.guide)
        items = []
        for i in range(6):
            f = self.src/f"shard-{i}.ply"
            m = trimesh.creation.icosphere(subdivisions=2, radius=(i+6.)*.1)
            m.export(f)
            group = ["A01", "A01", "A02", "A02", None, None][i]
            status = "placed" if group else ("possible repeat" if i == 5 else "loose")
            items.append(dict(file=f.name, colour="#b26c44", id=f"S{i+1:03}", group=group,
                              status=status, pose=shift(i*18.) if group else None,
                              area_mm2=m.area*100, sha256=digest(f)))
        groups = [dict(id="A01", members=["S001", "S002"]), dict(id="A02", members=["S003", "S004"])]
        data = dict(schema="sherd-fit/tray-1", title="</script> & Test", input_units="cm", mm_per_unit=10.,
                    pieces=items, groups=groups, tray=inventory_id([(p["file"], p["sha256"]) for p in items], "cm"))
        dump(self.saved, data)
        self.data = data
        sections = [dict(g, choice=0, pose=shift(2.), offers=[dict(pose=shift(2.))]) for g in groups[:1]]
        sections += [dict(groups[1], choice=None, pose=None, offers=[]),
                     dict(id="S005", members=["S005"], choice=None, pose=None, offers=[])]
        scans = {p["id"]: dict(section=p["group"] or p["id"], file=p["file"], sha256=p["sha256"]) for p in items}
        scans["S001"]["pose"], scans["S002"]["pose"] = shift(2.), shift(20.)
        self.study = dict(schema="sherd-fit/vessel-1", title=data["title"], tray=data["tray"],
                          input_units="cm", mm_per_unit=10., eligible=5, placements_sha256=digest(self.saved),
                          reference=read_vessel(self.guide, "cm").info, sections=sections, scans=scans,
                          trials=[dict(count=2, scale=1.1, selected={"A01": 0}, ambiguous_count=2),
                                  dict(count=1, scale=1., selected={"S005": 2}, ambiguous_count=0)],
                          preferred=0, alternative=None, layouts=[{"A01": shift(2.)}, {"S005": shift(9.)}],
                          stability={"0": {"repeats": [{"count": 2, "poses": {"A02": shift(4., 5.)}}]}})
        dump(self.vessel, self.study)

    def run_export(self, key, **kwargs):
        return export_model(self.src, self.root/key, placements=self.saved, progress=lambda msg: None,
                            layout=key, **kwargs)

    def test_overlaps_follow_the_display_translation_and_preserve_poses(self):
        self.data["pieces"][1]["pose"] = shift(10.)
        self.data["groups"][0]["contacts"] = [dict(a="S001", b="S002")]
        dump(self.saved, self.data)
        signature = digest(self.saved)
        board = self.run_export("sections")
        group = self.run_export("A01")
        self.assertEqual(digest(self.saved), signature)
        result = board["overlaps"]
        self.assertEqual(result["tested"], 2)
        self.assertEqual(result["skipped"], 0)
        self.assertEqual(len(result["warnings"]), 1)
        note = result["warnings"][0]
        self.assertEqual(note["path"], ["S001", "S002"])
        self.assertEqual(note["section"], "A01")
        self.assertIn("possible overlap", board["meaning"])
        np.testing.assert_allclose(np.array(note["point"])+board["offsets_mm"]["A01"], note["model_point_mm"])
        one = group["overlaps"]["warnings"][0]
        self.assertEqual(note["cut"], one["cut"])
        self.assertEqual(note["point"], one["model_point_mm"])
        for item, vector in zip(note["surfaces"], note["cut"]["feet_mm"]):
            self.assertGreaterEqual(item["distance"], result["minimum_mm"])
            self.assertAlmostEqual(item["distance"], np.linalg.norm(vector), places=6)
        for view in note["cut"]["views"]:
            frame = np.array(view["basis"])
            np.testing.assert_allclose(frame @ frame.T, np.eye(3), atol=1.e-9)
            self.assertAlmostEqual(np.linalg.det(frame), 1.)
            self.assertTrue(all(view["lines"]))
        self.assertIn("S001 and S002", (self.root/"sections"/"START-HERE.txt").read_text(encoding="utf8"))

    def test_indirect_pair_and_a_separate_board_section(self):
        data = self.data
        data["pieces"][1]["pose"] = shift(27.)
        data["pieces"][2].update(group="A01", pose=shift(10.))
        data["pieces"][3]["pose"] = shift(0.)
        data["pieces"][4].update(group="A02", status="placed", pose=shift(50.))
        data["groups"][0].update(members=["S001", "S002", "S003"], contacts=[
            dict(a="S001", b="S002"), dict(a="S003", b="S002")])
        data["groups"][1].update(members=["S004", "S005"])
        dump(self.saved, data)
        result = self.run_export("sections", portable=False)["overlaps"]
        self.assertEqual(result["tested"], 4)
        self.assertEqual([q["path"] for q in result["warnings"]], [["S001", "S002", "S003"]])

    def test_cut_through_parallel_faces_checks_the_independent_distance(self):
        from sherd_fit.inspection import _cuts
        from sherd_fit.geometry import Mesh
        from sherd_fit.overlap import _depth
        box = trimesh.creation.box([2., 12., 14.])
        meshes = [Mesh(box.vertices+[x, 0., 0.], box.faces) for x in [-.5, .5]]
        centre = np.zeros(3)
        hit = dict(point=centre.tolist(), surfaces=[_depth(m, centre) for m in meshes])
        cut = _cuts(meshes, hit)
        np.testing.assert_allclose(cut["feet_mm"], [[.5, 0.], [-.5, 0.]], atol=1.e-9)
        # Unequal or broken inputs must not generate a made-up intersection.
        hit["surfaces"][0]["distance"] = .1
        self.assertIsNone(_cuts(meshes, hit))

    def test_board_reverses_exactly_and_keeps_gaps(self):
        result = self.run_export("sections")
        self.assertEqual(len(result["pieces"]), 4)
        self.assertEqual([p["id"] for p in result["omitted"]], ["S005", "S006"])
        bounds = {}
        for p, original in zip(result["pieces"], self.data["pieces"]):
            delta = np.array(p["pose"])-np.array(original["pose"])
            k = p["group"]
            np.testing.assert_allclose(delta[:3, 3], result["offsets_mm"][k])
            v = trimesh.load(self.src/p["file"], process=False).vertices*10. + np.array(p["pose"])[:3, 3]
            bounds.setdefault(k, []).append(v)
        a, b = [np.vstack(vs) for vs in bounds.values()]
        self.assertGreaterEqual(max((a.min(0)-b.max(0)).max(), (b.min(0)-a.max(0)).max()),
                                result["display_gap_mm"]-1.e-6)
        folder = self.root/"sections"
        expected = {"S001", "S002", "S003", "S004"}
        for path in ["models/Sections.glb", "Sherds.glb"]:
            self.assertEqual(names(folder/path), expected)
        self.assertNotIn(self.data["title"], (folder/"review.html").read_text(encoding="utf8"))
        self.assertEqual(digest(self.saved), digest(folder/"placements.json"))
        meta = history(folder/"Sherds.glb")
        self.assertEqual(meta["placement_sha256"], digest(self.saved))
        self.assertEqual(meta["meaning"], result["meaning"])
        self.assertNotIn("study_sha256", meta)
        self.assertLess(result["max_export_error_mm"], .0002)
        self.assertFalse(result["guide"])
        self.assertFalse((folder/"With-guide.glb").exists())

    def test_hold_preserves_the_original_and_isolated_members(self):
        pairs = ["S001-S002", "S003-S004"]
        for g, k in zip(self.data["groups"], pairs):
            a, b = k.split("-")
            g["contacts"] = [dict(id=k, a=a, b=b, alternate=False, pose_id=k)]
        self.data["link_review"] = dict(flagged=pairs)
        self.data["review"] = dict(checked=pairs, positions={pairs[0]: "previous", pairs[1]: pairs[1]})
        dump(self.saved, self.data)
        self.assertEqual(choices(self.data)[-1].key, "separate-flags")
        original = self.run_export("sections")
        updated = self.run_export("separate-flags")
        self.assertEqual(updated["unchecked_links"], pairs[:1])
        self.assertTrue(updated["links_separated"])
        self.assertFalse(original["links_separated"])
        self.assertEqual(len(original["pieces"]), len(updated["pieces"]))
        self.assertEqual(updated["omitted"], original["omitted"])
        self.assertEqual(set(updated["offsets_mm"]), {"S001", "S002", "A02"})
        self.assertEqual([p["group"] for p in updated["pieces"]], [None, None, "A02", "A02"])
        for p, src in zip(updated["pieces"], self.data["pieces"]):
            delta = np.array(p["pose"])-np.array(src["pose"])
            np.testing.assert_allclose(delta[:3, 3], updated["offsets_mm"][p["group"] or p["id"]])
            np.testing.assert_array_equal(delta[:3, :3], np.zeros((3, 3)))
        self.assertEqual(digest(self.saved), digest(self.root/"separate-flags/placements.json"))
        self.data["review"]["positions"][pairs[0]] = pairs[0]
        self.assertNotIn("separate-flags", [o.key for o in choices(self.data)])

    def test_second_opinion_can_stay_together(self):
        first, second = "S001-S002", "S003-S004"
        for group, k in zip(self.data["groups"], [first, second]):
            a, b = k.split("-")
            group["contacts"] = [dict(a=a, b=b, id=k, alternate=False)]
        self.data["link_review"] = dict(flagged=[first, second], gap_flags=[first])
        dump(self.saved, self.data)
        self.assertEqual([o.key for o in choices(self.data)][-2:], ["separate-gap", "separate-flags"])
        gap = self.run_export("separate-gap")
        self.assertEqual(gap["held_links"], [first])
        self.assertEqual(gap["unchecked_links"], [first, second])
        self.assertEqual({p["group"] for p in gap["pieces"]}, {"A02", None})
        both = self.run_export("separate-flags")
        self.assertEqual(both["held_links"], [first, second])
        self.assertEqual({p["group"] for p in both["pieces"]}, {None})
        for gap_flags in ([first, second], []):
            self.data["link_review"]["gap_flags"] = gap_flags
            self.assertNotIn("separate-gap", [o.key for o in choices(self.data)])

    def test_divide_only_at_real_bridges(self):
        from sherd_fit.layouts import choose, separated_sections
        contacts = [dict(a=a, b=b, id=k, alternate=False) for k in
                    ("S001-S002", "S002-S003", "S003-S004") for a, b in [k.split("-")]]
        data = dict(groups=[dict(id="A01", members=["S004", "S003", "S001", "S002"],
                                 contacts=contacts)], link_review=dict(flagged=["S002-S003"]))
        self.assertEqual(choose(data, None, "sections").key, "A01")
        self.assertEqual(choose(data, None, None).key, "A01")
        self.assertEqual(separated_sections(data),
                         {"S001": "A01.1", "S002": "A01.1", "S003": "A01.2", "S004": "A01.2"})
        contacts.append(dict(a="S001", b="S003", id="S001-S003", alternate=True))
        with self.assertRaises(ValueError):
            separated_sections(data)
        data["link_review"]["flagged"] = ["S001-S003"]
        with self.assertRaises(ValueError):
            separated_sections(data)
        data["link_review"]["flagged"] = ["S001-S005"]
        with self.assertRaises(ValueError):
            separated_sections(data)

    def test_section_only_and_cli(self):
        dest = self.root/"one"
        self.assertEqual(main(["export", str(self.src), "--placements", str(self.saved), "--out", str(dest),
                               "--layout", "A02", "--full-only"]), 0)
        self.assertEqual(names(dest/"models/A02.glb"), {"S003", "S004"})
        self.assertFalse((dest/"Sherds.glb").exists())
        self.assertEqual(json.loads((dest/"export.json").read_text())["offsets_mm"], {})
        with self.assertRaises(FileExistsError):
            export_model(self.src, dest, placements=self.saved)

    def test_guide_separate_and_metre_conversion(self):
        result = self.run_export("map", vessel=self.vessel, reference=self.guide, workers=2)
        self.assertTrue(result["guide"])
        folder = self.root/"map"
        for name in ("models/Surviving.glb", "Sherds.glb"):
            self.assertEqual(names(folder/name), {"S001", "S002"})
        for name in ("models/Study.glb", "With-guide.glb"):
            self.assertEqual(names(folder/name), {"S001", "S002", "Reference_guide"})
        for path in ("Sherds.glb", "With-guide.glb"):
            meta = history(folder/path)
            self.assertEqual(meta["study_sha256"], digest(self.vessel))
            self.assertAlmostEqual(meta["guide_scale"], 1.1)
        g = trimesh.load(folder/"models/Study.glb", force="scene", process=False).geometry
        np.testing.assert_allclose(g["Reference_guide"].extents, [.11, .11, .11], atol=1.e-6)
        np.testing.assert_allclose(g["S002"].bounds.mean(axis=0) @ _TO_GLTF, [.02, 0., 0.], atol=1.e-6)
        for f, sha in result["models"].items():
            self.assertEqual(digest(folder/f), sha)
        for f, state in result["portable"].items():
            self.assertEqual(digest(folder/f), state["sha256"])

    def test_other_size_repeat_and_older_receipt(self):
        self.assertEqual([x.key for x in choices(self.data, self.study)],
                         ["map", "size-2", "repeat-1-2", "sections", "A01", "A02"])
        result = self.run_export("size-2", vessel=self.vessel, portable=False)
        self.assertEqual(result["pieces"][0]["pose"], shift(9.))
        self.assertFalse(result["guide"])
        self.assertEqual(names(self.root/"size-2/models/Surviving.glb"), {"S005"})
        del self.study["layouts"]
        dump(self.vessel, self.study)
        self.assertNotIn("size-2", [x.key for x in choices(self.data, self.study)])
        result = self.run_export("repeat-1-2", vessel=self.vessel, portable=False)
        self.assertEqual(result["pieces"][0]["pose"], shift(40., 5.))
        self.assertEqual(result["layout"]["count"], 2)
        self.assertEqual(names(self.root/"repeat-1-2/models/Surviving.glb"), {"S003", "S004"})

    def test_reject_wrong_guide_units_members_and_partial_maps(self):
        for change in (lambda s: s["scans"]["S001"].update(pose=shift(2.02)),
                       lambda s: s.update(placements_sha256="bad"),
                       lambda s: s.update(mm_per_unit=1.),
                       lambda s: s["sections"][0].update(members=["S001", "S006"]),
                       lambda s: s["sections"][0].update(choice=-1),
                       lambda s: s["layouts"][0].update(A01=shift(3.)),
                       lambda s: s["scans"]["S006"].update(pose=shift(2.))):
            study = deepcopy(self.study)
            change(study)
            dump(self.vessel, study)
            with self.assertRaises(ValueError):
                self.run_export("map", vessel=self.vessel)
            self.assertFalse((self.root/"map").exists())
        dump(self.vessel, self.study)
        with self.assertRaises(ValueError):
            self.run_export("map", vessel=self.vessel, reference=self.src/"shard-0.ply")
        with self.assertRaises(ValueError):
            self.run_export("A01", reference=self.guide)
        with self.assertRaises(ValueError):
            self.run_export("unknown")
        # The omitted files are still part of the source inventory.
        (self.src/"shard-5.ply").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.run_export("A01")

    def test_never_return_unbounded_geometry(self):
        with patch("sherd_fit.portable.LIMIT", 100):
            record = self.run_export("A01")
        self.assertFalse(record["portable"])
        self.assertIn("protected edges", record["notice"])
        self.assertTrue((self.root/"A01/models/A01.glb").is_file())
        self.assertFalse((self.root/"A01/Sherds.glb").exists())
