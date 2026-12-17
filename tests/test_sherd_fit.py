"""Run on a compute node. No dataset, answer files or network access required."""

import csv
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np
from scipy.spatial.transform import Rotation
import trimesh

from sherd_fit.assembly import Group, permitted
from sherd_fit.bridges import separate
from sherd_fit.cli import main
from sherd_fit.comparison import compare, _groups, _links
from sherd_fit.contact import Index
from sherd_fit.engine import Decisions, solve
from sherd_fit.geometry import Mesh, inverse, move, rigid
from sherd_fit.intake import UNITS, digest, paths_in
from sherd_fit.models import _read_obj
from sherd_fit.proposals import _modes
from sherd_fit.record import manifest, read_decisions
from sherd_fit.sections import plane, section
from sherd_fit.slide import _supported
from sherd_fit import patches, solid
from sherd_fit.walls import trace
from sherd_fit.validation import validate_partition
from sherd_fit.workbench import assemble, rebuild


def silent(message):
    pass


def panel(left, shift=0.):
    """Independent waves through a 6 mm wall, two opposite sides of one break."""
    y = np.linspace(-28., 28., 113)
    sign = -1 if left else 1
    u, z = np.meshgrid(y, np.linspace(-3., 3., 13))
    x = (2.8*np.sin(.29*u) + .7*np.cos(.78*u+.3*z) - .2*np.cos(1.89*u+.54*z)
         + np.sin(.68*z+.34*u) + sign*(.06+shift))
    near = np.stack((x, u, z), axis=2)
    far = near.copy()
    far[:, :, 0] = sign*30
    coords = np.array([near, far])
    ix = np.arange(coords.size//3).reshape(coords.shape[:3])
    faces = []
    for grid in (ix[0], ix[1], ix[:, 0], ix[:, -1], ix[:, :, 0], ix[:, :, -1]):
        for a, b in zip(grid, grid[1:]):
            faces.extend(zip(a[:-1], a[1:], b[:-1]))
            faces.extend(zip(a[1:], b[1:], b[:-1]))
    mesh = trimesh.Trimesh(coords.reshape(-1, 3), faces, process=False)
    mesh.fix_normals()
    assert mesh.is_volume
    return mesh


class TrayTests(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.src = self.root/"scans with spaces"
        self.src.mkdir()
        self.dest = self.root/"fit"

    def tray(self, units="mm"):
        for i, name in enumerate(("right.obj", "left.obj")):
            m = panel(bool(i))
            t = rigid(Rotation.from_rotvec([1.1-i, .4+i, -.2+i]).as_matrix(),
                      np.array([39, 76, -24])*(1-2*i))
            m.vertices = move(t, m.vertices)/UNITS[units]
            m.export(self.src/name, include_normals=False, digits=12)

    def fit(self, **kwargs):
        return assemble(self.src, self.dest, units="mm", progress=silent, quality="quick", **kwargs)

    def test_round_trip(self):
        self.tray()
        before = {f.name: digest(f) for f in paths_in(self.src)}
        data = self.fit(title="Museum </script> <img src=x onerror=alert(1)>", workers=2)
        self.assertEqual(data["counts"]["placed"], 2)
        self.assertEqual(data["groups"][0]["members"], ["S001", "S002"])
        self.assertLess(data["groups"][0]["max_export_error_mm"], .0002)
        html = (self.dest/"review.html").read_text(encoding="utf8")
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("/*PAYLOAD*/", html)
        self.assertIn("data:image/", html)
        self.assertIn("Save review", html)
        self.assertNotIn("/*SECTION_SCRIPT*/", html)
        self.assertNotIn("/*SHEET_SCRIPT*/", html)
        self.assertNotIn("/*COMPARISON_SCRIPT*/", html)
        self.assertIn("Compare fits", html)
        self.assertIn("Bench sheet", html)
        self.assertIn("Joins across the tray", html)
        self.assertIn("function openFromTable(", html)
        self.assertNotIn("/*JOIN_SCRIPT*/", html)
        payload = json.loads(html.split('id="payload">', 1)[1].split("</script>", 1)[0])
        contact = data["groups"][0]["contacts"][0]
        self.assertEqual((contact["smaller_side"], contact["larger_side"]), (1, 1))
        self.assertIn("Add to note", html)
        basis = np.asarray(contact["section"]["basis"])
        np.testing.assert_allclose(basis @ basis.T, np.eye(3), atol=1.e-9)
        self.assertAlmostEqual(np.linalg.det(basis), 1.)
        pair = payload["gallery"]["pairs"][contact["id"]]
        self.assertEqual(len(pair["images"]), 2)
        self.assertEqual(len(pair["sections"]), 3)
        self.assertEqual(pair["sections"][1]["offset"], 0.)
        centre = pair["sections"][1]
        contact = data["groups"][0]["contacts"][0]
        self.assertEqual(contact["centre_cut_samples"], len(centre["samples"]))
        self.assertAlmostEqual(contact["centre_cut_mm"], centre["median_mm"], places=4)
        with (self.dest/"joins.csv").open(encoding="utf-8-sig", newline="") as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(float(row["centre_cut_mm"]), contact["centre_cut_mm"])
        for a, b in (s["lines"] for s in pair["sections"]):
            self.assertGreater(len(a), 8)
            self.assertGreater(len(b), 8)
            self.assertEqual(len(a) % 4 + len(b) % 4, 0)
        self.assertTrue((self.dest/"preview.png").is_file())
        rebuilt = self.root/"new"
        recipe = self.dest/"placements.json"
        rebuild(self.src, rebuilt, placements=recipe, progress=silent)
        self.assertEqual((self.dest/"models/A01.obj").read_bytes(),
                         (rebuilt/"models/A01.obj").read_bytes())
        self.assertEqual(before, {f.name: digest(f) for f in paths_in(self.src)})
        # Independent test of pose convention on all referenced vertices.
        by_id = dict(_read_obj(rebuilt/"models/A01.obj"))
        for p in data["pieces"]:
            mesh = Mesh.read(self.src/p["file"])
            np.testing.assert_allclose(move(inverse(np.array(p["pose"])), by_id[p["id"]].v),
                                       mesh.v, atol=2.e-8)
            np.testing.assert_array_equal(by_id[p["id"]].f, mesh.f)
        # Reject path traversal, sherd reuse, reflections and edits to scans.
        for change in ("path", "pose", "reuse"):
            bad = json.loads(recipe.read_text())
            if change == "path":
                bad["groups"][0]["id"] = "../outside"
            elif change == "pose":
                bad["pieces"][0]["pose"][0] = [-v for v in bad["pieces"][0]["pose"][0]]
            else:
                bad["groups"][0]["members"] = ["S001", "S001"]
            modified = self.root/"bad.json"
            modified.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                rebuild(self.src, self.root/change, placements=modified, progress=silent)
            self.assertFalse((self.root/change).exists())
        with (self.src/"left.obj").open("a") as s:
            s.write("\n# changed\n")
        with self.assertRaises(ValueError):
            rebuild(self.src, self.root/"new2", placements=recipe, progress=silent)

    def test_terminal_contact(self):
        # A block fits a right-angle corner with two independent supports.
        # Each face has a 0.58 mm gap. One face alone must fail.
        def block(size, pos):
            cube = trimesh.creation.box(size)
            return Index(trace(Mesh(cube.vertices+pos, cube.faces), seed=128))

        indices = [block([16, 18, 14], [0, 0, 0]),
                   block([12, 18, 14], [-14.58, 0, 0]),
                   block([16, 12, 14], [0, -15.58, 0])]
        self.assertGreaterEqual(len(patches.extract(indices[0])), 6)
        def inspect(ids):
            group = Group({i: np.eye(4) for i in ids}, [])
            space = solid._cloud(group, indices, .47)
            target = solid._Target(group, [], space, space)
            return solid._inspect(0, np.eye(4), target, indices)
        self.assertIsNone(inspect([1]))
        result = inspect([1, 2])
        self.assertIsNotNone(result)
        score, group, pose, links = result
        self.assertEqual({f.i for f in links}, {1, 2})
        for f in links:
            self.assertTrue(f.verified)
            self.assertAlmostEqual(f.gap, .58, places=5)
            self.assertGreater(f.area, 150)
            np.testing.assert_allclose(f.frame @ f.frame.T, np.eye(3), atol=1.e-9)
        # Refuse a rival assembly or reversed position at comparable support.
        scan = indices[0].scan
        reversed_pose = rigid(np.diag([-1., -1., 1.]), np.zeros(3))
        self.assertIsNone(solid._choice([result, (.91*score, group, reversed_pose, links)], scan))
        self.assertIsNone(solid._choice([result, (.92*score, Group({}, []), pose, links)], scan))
        self.assertIs(solid._choice([result, (.5*score, group, reversed_pose, links)], scan), result)
        group.poses[0] = pose
        group.joins = links
        validate_partition([group], 3, ())
        with self.assertRaises(RuntimeError):
            validate_partition([group], 3, {(0, 1)})
        del group.poses[2]
        group.joins = [f for f in links if f.i == 1]
        with self.assertRaisesRegex(RuntimeError, "second neighbour"):
            validate_partition([group], 3, ())

    def test_triangle_section(self):
        m = Mesh(np.array([[-1., -2., 1.], [3., 2., 1.], [-1., 2., 5.]]),
                 np.array([[0, 1, 2]]))
        self.assertEqual(plane(m, 0., 4.), [1000, 1000, -1000, 3000])
        self.assertEqual(plane(m, 1., 4.), [2000, 1000, -1000, 4000])
        self.assertEqual(plane(m, -3., 4.), [])
        self.assertEqual(plane(m, 0., .5), [])

    def test_signed_reading_from_the_first_facing_outline(self):
        def plane_at(x, sign, low=-2.):
            v = np.array([[x, -1., low], [x, 1., low], [x, 1., 2.], [x, -1., 2.]])
            return Mesh(v, np.array([[0, 1, 2], [0, 2, 3]])[:, ::sign])

        left = plane_at(-.03, 1)
        for value in (.211387, 0., -.13):
            cut = section([left, plane_at(-.03+value, -1)], 0., 12., 4.)
            self.assertEqual(len(cut["samples"]), 11)
            self.assertAlmostEqual(cut["median_mm"], value, places=9)
        # An opening, a sparse remnant, a distant surface and a back
        # face in front of another face are all unsuitable for a median.
        near, far = plane_at(.05, 1), plane_at(.25, -1)
        folded = Mesh(np.vstack([near.v, far.v]), np.vstack([near.f, far.f+4]))
        for right in (near, folded, plane_at(8., -1), plane_at(.2, -1, low=.21)):
            self.assertIsNone(section([left, right], 0., 12., 4.)["median_mm"])
        self.assertEqual(section([left, far], 5., 12., 4.)["samples"], [])

    def test_review_follows_relative_position(self):
        self.tray()
        result = solve(paths_in(self.src))
        data = manifest(result, "A")
        c = data["groups"][0]["contacts"][0]
        result.decisions.checked.add(c["id"])
        result.decisions.positions[c["id"]] = c["pose_id"]
        result.decisions.notes[c["id"]] = "Compare both sides"
        g = result.groups[0]
        common = rigid(Rotation.from_rotvec([1., .3, 2.]).as_matrix(), np.array([40., 30., 10.]))
        g.poses = {i: common @ t for i, t in g.poses.items()}
        self.assertEqual(manifest(result, "B")["review"]["checked"], [c["id"]])
        g.poses[0][0, 3] += .01
        revised = manifest(result, "C")
        self.assertEqual(revised["review"]["checked"], [])
        self.assertEqual(revised["checks_reset"], 1)
        self.assertEqual(revised["review"]["notes"], result.decisions.notes)

    def test_revisit_keeps_another_section_after_repeated_rim_votes(self):
        # Five disjoint translations. The final one has fewer votes,
        # but they come from a full section with independent stations.
        sizes = (12, 11, 10, 9, 8)
        x = np.concatenate([np.arange(n) for n in sizes])
        shift = np.repeat(np.arange(5)*20., sizes)
        points = np.column_stack((x, np.zeros((len(x), 2))))
        edges = [SimpleNamespace(p=points + np.outer(shift, [0, 1, 0])),
                 SimpleNamespace(p=points)]
        ids = np.arange(len(x))
        args = (0, 1, edges, ids, ids, np.tile(np.eye(3), (len(x), 1, 1)), x*0.)
        self.assertEqual([p.votes for p in _modes(*args)], list(sizes[:4]))
        extra = list(_modes(*args, revisit=True))
        self.assertEqual([p.votes for p in extra], list(sizes))
        np.testing.assert_allclose(extra[-1].pose[:3, 3], [0., 80., 0.])

    def test_sliding_match_needs_slope_or_continuous_walls(self):
        # A thin but convincing shared arc measured on two different pots.
        f = SimpleNamespace(scatter=.04, texture_score=9.04, length=28.88, coverage=1.,
                            normal_corr=.071, agreement=.208, wall_coverage=1.,
                            wall_step=.142, wall_angle=.080)
        self.assertFalse(_supported(f))
        f.normal_corr = .21
        self.assertTrue(_supported(f))
        f.normal_corr, f.agreement = .02, .56
        self.assertTrue(_supported(f))
        f.agreement, f.wall_step, f.wall_angle = .04, .055, .04
        self.assertTrue(_supported(f))
        f.wall_coverage = .48
        self.assertFalse(_supported(f))
        f.normal_corr, f.scatter = .8, .15
        self.assertFalse(_supported(f))

    def test_single_join_between_curved_sections(self):
        # Two belts of wall, four sherds each. A turn or a gap along one
        # axis must not divide them. Moving a whole belt to another axis
        # must never change the pose or membership of a retained neighbour.
        rng = np.random.default_rng(7811)
        indices = []
        for i in range(8):
            angle = (i % 4 + rng.random(500))*np.pi/2
            normal = np.column_stack([np.cos(angle), np.sin(angle), np.zeros(len(angle))])
            points = 47*normal
            points[:, 2] = 23*rng.random(len(points))
            scan = SimpleNamespace(surface=points, normals=normal, area=1500)
            indices.append(SimpleNamespace(scan=scan))
        loop = [(i, (i+1)%4) for i in range(4)]
        pairs = loop+[(i+4, j+4) for i, j in loop]+[(3, 4)]
        edges = [SimpleNamespace(i=i, j=j) for i, j in pairs]
        for x, expected in [(0., 1), (140., 2)]:
            t = rigid(Rotation.from_rotvec([0, 0, .31]).as_matrix(), np.array([x, 0., 23.]))
            poses = {i: np.eye(4) if i < 4 else t for i in range(8)}
            groups, cuts = separate([Group(poses, edges)], indices)
            self.assertEqual(len(groups), expected)
            self.assertEqual(len(cuts), expected-1)
            self.assertEqual(sum(len(g.poses) for g in groups), 8)
            for g in groups:
                for i in g.poses:
                    np.testing.assert_array_equal(g.poses[i], poses[i])
        self.assertEqual((cuts[0]["i"], cuts[0]["j"]), (3, 4))
        self.assertAlmostEqual(cuts[0]["offset_mm"], 140.)
        # A second independent support or inadequate wall coverage disables this veto.
        extra = SimpleNamespace(i=1, j=6)
        self.assertFalse(separate([Group(poses, edges+[extra])], indices)[1])
        self.assertFalse(separate([Group(poses, edges)], indices[:4]+[indices[0]]*4)[1])

    def test_profile_rejects_the_root_of_a_projecting_wall(self):
        rng = np.random.default_rng(4632)
        indices = []
        for i in range(9):
            az = ((i+rng.random(500))*np.pi/3 if i < 6
                  else rng.uniform(-.1, .1, 500))
            n = np.column_stack((np.cos(az), np.sin(az), 0*az))
            p = 55*n
            p[:, 2] = rng.uniform(-25, 25, 500)
            indices.append(SimpleNamespace(scan=SimpleNamespace(surface=p, normals=n, area=1700)))
        chain = [(i, (i+1)%6) for i in range(6)]+[(7, 8), (6, 7), (0, 6)]
        joins = [SimpleNamespace(i=i, j=j) for i, j in chain]
        poses = {i: np.eye(4) for i in range(9)}
        self.assertFalse(separate([Group(poses, joins)], indices)[1])
        # A narrow section at unobserved heights cannot be excluded by
        # the known profile. At the same height it grossly contradicts it.
        for h, expected in [(100., 1), (0., 2)]:
            for i in range(6, 9):
                poses[i] = rigid(np.eye(3), np.array([20., 58., h]))
            groups, cuts = separate([Group(poses, joins)], indices)
            self.assertEqual(len(groups), expected)
        self.assertEqual((cuts[0]["i"], cuts[0]["j"]), (0, 6))
        self.assertGreater(cuts[0]["profile_mm"], 30)
        self.assertEqual([set(g.poses) for g in groups], [set(range(6)), {6, 7, 8}])
        # Round appendages can legitimately project beyond the wall.
        for i in range(6, 9):
            az = np.linspace(0., 2*np.pi, 500)
            indices[i].scan.normals = np.column_stack((np.cos(az), np.sin(az), 0*az))
        self.assertFalse(separate([Group(poses, joins)], indices)[1])

    def test_compare_revisions(self):
        self.tray()
        first = self.fit()
        saved = json.loads((self.dest/"review.json").read_text(encoding="utf8"))
        base = saved["baseline"]
        self.assertEqual(sorted(base), ["S001", "S002"])
        camera = rigid(Rotation.from_rotvec([.4, .2, -2]).as_matrix(), np.array([5, -13, 62]))
        for key in base:
            base[key] = ["A09", (camera @ base[key][1]).tolist()]
        same = compare(self.src, first, base, 1, silent)
        self.assertEqual(same["same"], [{"before": "A09", "after": "A01"}])
        self.assertFalse(same["changed"])
        self.assertEqual((same["seated"], same["released"]), ([], []))
        base["S002"][1][0][3] += .75
        review = self.root/"changed.json"
        review.write_text(json.dumps(saved))
        dest = self.root/"again"
        revised = assemble(self.src, dest, units="mm", review=review, quality="quick", progress=silent)
        self.assertEqual(first["pieces"], revised["pieces"])
        self.assertEqual(first["groups"], revised["groups"])
        html = (dest/"review.html").read_text(encoding="utf8")
        payload = json.loads(html.split('id="payload">', 1)[1].split("</script>", 1)[0])
        row, = payload["gallery"]["comparison"]["changed"]
        self.assertEqual(list(row["motion"].values()), [.75])
        self.assertEqual(len(row["views"]), 4)
        self.assertTrue(all(a and b for a, b in row["views"]))
        # The next comparison must start at this fit, never its predecessor.
        self.assertNotEqual(json.loads((dest/"review.json").read_text())["baseline"], base)

    def test_extend_keeps_numbers_when_the_new_file_sorts_first(self):
        self.tray()
        # First delivery is just the right half. The next file sorts before it.
        old = self.root/"earlier"
        old.mkdir()
        shutil.copyfile(self.src/"right.obj", old/"right.obj")
        assemble(old, self.dest, units="mm", progress=silent, quality="quick")
        earlier = json.loads((self.dest/"review.json").read_text())
        self.assertEqual(earlier["inventory"], ["right.obj"])
        with self.assertRaisesRegex(ValueError, "different scans"):
            solve(paths_in(self.src), decisions=read_decisions(self.dest/"review.json"))
        earlier.update(allow_additions=True, notes={"S001": "Rim sample"})
        review = self.root/"extend.json"
        review.write_text(json.dumps(earlier))
        current = self.root/"current"
        data = assemble(self.src, current, units="mm", review=review, quality="quick", progress=silent)
        self.assertEqual([(p["id"], p["file"], bool(p.get("added"))) for p in data["pieces"]],
                         [("S001", "right.obj", False), ("S002", "left.obj", True)])
        self.assertEqual(data["counts"]["placed"], 2)
        self.assertEqual(data["review"]["notes"], {"S001": "Rim sample"})
        self.assertNotEqual(data["tray"], solve(paths_in(self.src)).tray_id)
        html = (current/"review.html").read_text(encoding="utf8")
        payload = json.loads(html.split('id="payload">', 1)[1].split("</script>", 1)[0])
        pair, = payload["gallery"]["comparison"]["changed"]
        self.assertEqual(pair["after_only"], ["S001", "S002"])
        self.assertEqual(payload["gallery"]["comparison"]["seated"], ["S001"])
        self.assertFalse(payload["gallery"]["comparison"]["released"])
        # The option only applies to one handover. Renumbering must not
        # reattach a note or a check mark to an unrelated scan.
        strict = json.loads((current/"review.json").read_text())
        self.assertFalse(strict.get("allow_additions"))
        following = solve(paths_in(self.src), decisions=read_decisions(current/"review.json"))
        self.assertEqual(following.tray_id, data["tray"])
        self.assertEqual(manifest(following, "")["pieces"][0]["file"], "right.obj")
        recovered = self.root/"recovered"
        rebuild(self.src, recovered, placements=current/"placements.json", progress=silent)
        for model in (current/"models").iterdir():
            self.assertEqual(model.read_bytes(), (recovered/"models"/model.name).read_bytes())
        strict["inventory"].reverse()
        review.write_text(json.dumps(strict))
        with self.assertRaisesRegex(ValueError, "different scans"):
            solve(paths_in(self.src), decisions=read_decisions(review))

    def test_extension_refuses_changed_files_units_and_unseen_decisions(self):
        self.tray()
        old = self.fit()["review"]
        extra = self.src/"another.obj"
        shutil.copyfile(self.src/"right.obj", extra)
        review = self.root/"extend.json"
        for change in ({"inventory": []}, {"inventory": ["right.obj"]},
                       {"inventory": ["right.obj", "right.obj"]},
                       {"allow_additions": "yes"}, {"notes": {"S003": "unseen"}},
                       {"aside": ["another.obj"]}):
            review.write_text(json.dumps({**old, "allow_additions": True, **change}))
            with self.assertRaises(ValueError):
                solve(paths_in(self.src), decisions=read_decisions(review))
        review.write_text(json.dumps(dict(old, allow_additions=True)))
        with self.assertRaisesRegex(ValueError, "different scans"):
            solve(paths_in(self.src), units="cm", decisions=read_decisions(review))
        with (self.src/"right.obj").open("a") as stream:
            stream.write("\n# changed bytes\n")
        with self.assertRaisesRegex(ValueError, "different scans"):
            solve(paths_in(self.src), decisions=read_decisions(review))

    def test_compare_splits_merges_and_invalid_poses(self):
        a = {"A01": dict.fromkeys("abcd"), "A02": dict.fromkeys("ef"),
             "A03": dict.fromkeys("gh")}
        b = {"A01": dict.fromkeys("ab"), "A02": dict.fromkeys("cdef"),
             "A03": dict.fromkeys("ij")}
        self.assertEqual(list(_links(a, b)), [("A01", "A01"), ("A01", "A02"),
                                             ("A02", "A02"), ("A03", None), (None, "A03")])
        for invalid in (["A01", np.diag([1, -1, 1, 1])], ["A01", np.zeros((4, 4))],
                        ["<html>", np.eye(4)], ["A01", [False]]):
            with self.assertRaises(ValueError):
                _groups({"S001": invalid}, {"S001"})
        with self.assertRaises(ValueError):
            _groups({}, {"S001"})

    def test_reviewer_apart_and_aside(self):
        self.tray()
        choices = self.fit()["review"]
        choices.update(apart=[["right.obj", "left.obj"]], notes={"S001": "check inside"})
        review = self.root/"decisions.json"
        review.write_text(json.dumps(choices))
        revised = solve(paths_in(self.src), decisions=read_decisions(review))
        self.assertEqual(revised.loose, [0, 1])
        self.assertEqual(revised.decisions.notes, choices["notes"])
        with self.assertRaisesRegex(ValueError, "different scans"):
            solve(paths_in(self.src), "cm", decisions=read_decisions(review))
        all_aside = solve(paths_in(self.src), decisions=Decisions(aside={"left.obj", "right.obj"}))
        self.assertEqual(all_aside.counts["placed"], 0)
        self.assertEqual(all_aside.counts["set_aside"], 2)
        self.assertFalse(permitted(Group({0: None, 2: None}, []), Group({1: None}, []), [(1, 2)]))
        with self.assertRaisesRegex(RuntimeError, "separation"):
            validate_partition([Group({0: None, 1: None}, [])], 2, [(0, 1)])

    def test_duplicate_and_override(self):
        a, b = self.src/"A.ply", self.src/"B.ply"
        panel(True).export(a)
        shutil.copyfile(a, b)
        scans = paths_in(self.src)
        r = solve(scans)
        self.assertEqual(r.counts["repeats"], 1)
        self.assertTrue(r.repeats[0].identical)
        self.assertEqual(len(r.loose), 2)
        r = solve(scans, decisions=Decisions(distinct={(a.name, b.name)}))
        self.assertEqual(r.counts["repeats"], 0)
        m = panel(True)
        m.apply_transform(rigid(Rotation.from_rotvec([-1.1, .6, 2.4]).as_matrix(),
                                np.array([-64., 37., 98.])))
        m.export(b)
        self.assertEqual(solve(scans).counts["repeats"], 1)

    def test_unit_scale_and_order(self):
        self.tray("in")
        scans = paths_in(self.src)
        first = solve(scans, "in")
        second = solve(reversed(scans), "in", workers=2)
        self.assertEqual(first.counts["placed"], 2)
        self.assertEqual(first.tray_id, second.tray_id)
        self.assertAlmostEqual(first.pieces[0].thickness, 6., delta=.3)
        for i, pose in first.groups[0].poses.items():
            np.testing.assert_allclose(second.groups[0].poses[i], pose, atol=1.e-8)

    def test_open_sheet_and_csv(self):
        scan = self.src/"=4+4.obj"
        scan.write_text("v 0 0 0\nv 20 0 0\nv 0 25 0\nf 1 2 3\n")
        (self.src/"notes.txt").write_text("ignored")
        (self.src/".hidden.stl").write_text("ignored")
        result = self.fit()
        self.assertEqual(result["counts"]["tray"], 1)
        self.assertEqual(result["pieces"][0]["status"], "insufficient edge")
        self.assertFalse((self.dest/"models").exists())
        with (self.dest/"inventory.csv").open(encoding="utf-8-sig") as stream:
            self.assertEqual(next(csv.DictReader(stream))["file"], "'=4+4.obj")
        with self.assertRaises(FileExistsError):
            self.fit()
        with self.assertRaises(ValueError):
            assemble(self.src, self.src/"out", units="mm")

    def test_unreadable_and_degenerate(self):
        with self.assertRaisesRegex(ValueError, "no OBJ"):
            self.fit()
        (self.src/"x.obj").write_text("v 0 0 0\nv 10 0 0\nv 20 0 0\nf 1 2 3\n")
        with self.assertRaisesRegex(ValueError, "no measurable"):
            self.fit()
        self.assertFalse(self.dest.exists())
        self.assertEqual(main(["assemble", str(self.src), "--out", str(self.dest), "--units", "mm"]), 1)

    def test_formats(self):
        m = panel(False)
        for unit in UNITS:
            for ext in (".ply", ".stl", ".obj"):
                path = self.src/(unit+ext)
                m.copy().apply_scale(1./UNITS[unit]).export(path)
                mesh = Mesh.read(path, UNITS[unit])
                self.assertEqual(len(mesh.f), len(m.faces))
                np.testing.assert_allclose(np.ptp(mesh.v, axis=0), m.extents, atol=1.e-4)


if __name__ == "__main__":
    unittest.main()
