"""Model-independent checks for the portable flow boundary."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from sherd_fit import flow
from sherd_fit._flow_worker import fit_points, _clouds
from sherd_fit.geometry import inverse, move, rigid
from sherd_fit.predict import _restore, windows


def example():
    pieces = [SimpleNamespace(name=f"{i}.ply", digest=str(i)*64) for i in range(4)]
    poses = {p.name: rigid(np.eye(3), [i, 0, 0]).tolist() for i, p in enumerate(pieces)}
    row = dict(seed=9, poses=poses, groups=[["0.ply", "1.ply"], ["2.ply", "3.ply"]])
    data = dict(schema=flow.SCHEMA, units="m", pose_units="mm", inventory=flow.inventory(pieces),
                checkpoint_sha256="a"*64, method="moca", predictions=[row])
    return pieces, data


class FlowInput(unittest.TestCase):
    def test_sections_cannot_credit_their_inputs_or_change_the_control(self):
        from sherd_fit.assembly import Group
        from sherd_fit.flow_sections import check_control

        pieces, data = example()
        rows = data["predictions"]
        row = dict(rows[0], groups=[[p.name for p in pieces]])
        info = dict(data, method="garf", schema=flow.SECTION_SCHEMA, predictions=[row],
                    fixed_blocks=rows[0]["groups"])
        frames = flow.decode(info, pieces, "m")
        pairs = {(i, j) for i, j, _ in frames[0].pairs()}
        self.assertEqual(pairs, {(0, 2), (0, 3), (1, 2), (1, 3)})
        shift = rigid(np.eye(3), [1., 0., 0.])
        groups = [Group({i: np.eye(4), i+1: shift}, []) for i in (0, 2)]
        check_control(frames, groups, range(4))
        with self.assertRaisesRegex(ValueError, "sections changed"):
            check_control(frames, groups[:1], range(4))
        frames[0].groups[0][3][1, 3] += .05
        with self.assertRaisesRegex(ValueError, "internally"):
            check_control(frames, groups, range(4))
        partial = dict(row, groups=[["0.ply", "1.ply", "2.ply"]],
                       poses={k: v for k, v in row["poses"].items() if k != "3.ply"})
        for bad in [dict(info, predictions=[partial]), dict(info, schema=flow.SCHEMA),
                    dict(info, method="moca"), dict(info, fixed_blocks=[["0.ply"], ["0.ply"]]),
                    dict(info, fixed_blocks=[["0.ply"], ["1.ply"]])]:
            with self.assertRaises(ValueError):
                flow.decode(bad, pieces, "m")

    def test_section_sampler_round_trip(self):
        from sherd_fit.assembly import Group
        from sherd_fit.flow_sections import pool

        active = [0, 2, 3]
        pieces = [SimpleNamespace(area=100., thickness=4., extent=8.) for _ in range(4)]
        group_pose = rigid(Rotation.from_euler("x", .3).as_matrix(), [-4., 8., 2.])
        groups = [Group({0: np.eye(4), 3: group_pose}, [])]
        frames = [rigid(Rotation.from_euler("y", j).as_matrix(), [j, 1., -2.]) for j in active]
        rng = np.random.default_rng(77)
        arrays = {f"s{i}": rng.uniform(-1., 1., (5000, 6)) for i in range(3)}
        prop = SimpleNamespace(i=2, j=3, quality=9., span=8.)
        blocks = pool(pieces, active, groups, [prop], {(2, 3)}, frames, arrays, 7)
        self.assertEqual(blocks.members, [[0, 2], [1]])
        self.assertEqual(blocks.apart, {(0, 1)})
        self.assertEqual((blocks.offers[0].i, blocks.offers[0].j), (1, 0))
        self.assertEqual(blocks.arrays["s0"].shape, (5000, 6))
        np.testing.assert_equal(blocks.arrays["s1"], arrays["s1"])
        result = dict(poses=[frames[2], np.eye(4)], groups=[0, 0])
        job = dict(seed=8, ids=[0, 1], unit_mm=10.)
        expanded, plan = blocks.expand(result, job)
        restored = _restore(expanded, plan, blocks.frames, list("abc"))
        x = {k: np.asarray(v) for k, v in restored["poses"].items()}
        np.testing.assert_allclose(inverse(x["a"]) @ x["c"], group_pose, atol=1.e-9)
        with self.assertRaises(ValueError):
            blocks.expand(dict(result, groups=[0, 1]), job)

    def test_one_seed_shared_by_adaptations_is_one_vote(self):
        from sherd_fit.flow_assist import Search, _votes
        pieces, data = example()
        with self.assertRaises(ValueError):
            flow.decode(dict(data, adapter_sha256="9"*64), pieces, "m")
        row = dict(data['predictions'][0], groups=[[p.name for p in pieces]])
        base = dict(data, method="garf", predictions=[row])
        adapted = dict(base, adapter_sha256="9"*64)
        with TemporaryDirectory() as tmp:
            a, b, c = [Path(tmp)/x for x in ("a", "b", "c")]
            for path, info in [(a, base), (b, adapted), (c, dict(adapted, adapter_sha256="8"*64))]:
                path.write_text(json.dumps(info), encoding="utf-8")
            frames = flow.load([a, b], pieces, "m")
            self.assertEqual([x.method for x in frames], ["garf", "garf-lora"])
            with self.assertRaises(ValueError):
                flow.load([b, c], pieces, "m")
        options = {m.method: {(0, 1): [(m.seed, np.eye(4))]} for m in frames}
        trial = Search(frames, [np.zeros((3, 3))]*2, options, {}, {}, set())
        self.assertEqual(_votes(trial, 0, 1, np.eye(4), options), 1)
        options["garf-lora"][0, 1].append((123, np.eye(4)))
        self.assertEqual(_votes(trial, 0, 1, np.eye(4), options), 2)

    def test_garf_centre_uses_anonymous_samples_and_a_shared_frame(self):
        from sherd_fit.predict import _assign_offsets

        eye = np.eye(4)
        spin = rigid(Rotation.from_euler("z", .9).as_matrix(), [19., -3., 0.])
        frames = [rigid(np.eye(3), [0., 4., 0.]), eye]
        # The two scans' sample means in the GARF frame are (0,0,0) and (10,0,0).
        relative = rigid(np.eye(3), [10., 0., 0.])
        job = dict(ids=[0, 1], seed=3)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"tiny.npz"
            pts = np.zeros((5000, 6))
            np.savez(path, areas=np.array([3., 1.]), s0=pts+[0., 4., 0., 0., 0., 0.], s1=pts)
            for common in [eye, spin]:
                poses = {3: common, 1: common @ relative}
                garf = flow.Frame("garf-lora", 3, [poses], "a"*64, "b"*64)
                _assign_offsets(path, [garf], [job], [3, 1], frames)
                # 20 each plus 3:1 of 4960. Second piece gets 1260 points.
                np.testing.assert_allclose(job["anchor_offset_mm"], [-2.52, 0., 0.], atol=1.e-8)
            for model, wrong in [(garf, dict(job, seed=4)), (garf, dict(job, ids=[1])),
                                 (flow.Frame("tora", 3, [poses], "b"*64), job)]:
                with self.assertRaises(ValueError):
                    _assign_offsets(path, [model], [wrong], [3, 1], frames)

    def test_garf_estimate_and_tora_same_seed_cannot_confirm_each_other(self):
        from sherd_fit.flow_assist import Search, _votes

        pieces, data = example()
        row = dict(data["predictions"][0], groups=[[p.name for p in pieces]])
        refs = flow.decode(dict(data, method="garf", predictions=[row]), pieces, "m")
        anchored = dict(data, method="tora", predictions=[dict(row, anchor_offset_mm=[1., 2., 3.])],
                        anchor_sha256="c"*64)
        other = flow.decode(anchored, pieces, "m")
        self.assertIn("garf-centred", other[0].context)
        for bad in [dict(anchored, method="garf"), dict(anchored, free_anchor=True),
                    dict(anchored, anchor_sha256=None), dict(anchored, predictions=[row]),
                    dict(anchored, predictions=[dict(row, anchor_offset_mm=[float("nan"), 0., 1.])])]:
            with self.assertRaises(ValueError):
                flow.decode(bad, pieces, "m")
        options = {m: {(0, 1): [(9, np.eye(4))]} for m in ("garf", "tora")}
        trial = Search(refs+other, [np.zeros((4, 3))]*2, options, {}, {}, set())
        self.assertEqual(_votes(trial, 0, 1, np.eye(4), options), 1)
        other[0].context = "standard"
        self.assertEqual(_votes(trial, 0, 1, np.eye(4), options), 2)

    def test_an_existing_neighbour_can_rule_out_a_review_pair(self):
        from unittest.mock import patch
        from sherd_fit import assembly, flow_assist as assist

        # One fitted pair is plausible alone, but the loose sherd collides
        # with the second member of a fixed section.
        t = rigid(np.eye(3), [3., 4., 5.])
        f = SimpleNamespace(i=0, j=2, score=6., length=18., wall_step=.2, gap=.1, pose=t)
        g = assembly.Group({0: np.eye(4), 1: np.eye(4)}, [])
        frame = flow.Frame("garf", 7, [{0: np.eye(4), 2: t}], "2"*64)
        idx = [0, 1, 2]
        trial = assist.Search([frame], [np.zeros((3, 3))]*3, {"garf": {(0, 2): [(7, t)]}},
                              {"garf": 1}, {"garf": [f]}, set())
        with patch.object(assist, "usable", return_value=True), \
                patch.object(assist, "validate_partition"), \
                patch.object(assembly, "clashes", side_effect=[0, 12]) as collisions:
            _, report = assist.finish([g], idx, idx, trial, audit=True)
        self.assertEqual(report["held"], [])
        ids = {i: f"S{i+1:03}" for i in idx}
        record = assist.by_accession(report, ids)
        self.assertEqual(record["conflicts"], [dict(pair=["S001", "S003"],
                                                   collision=["S002", "S003"])])
        np.testing.assert_allclose(collisions.call_args.args[-1], t)

    def test_adapter_rejects_changed_base_or_inactive_update(self):
        try:
            import torch
        except ImportError:
            self.skipTest("model Python required for weight checks")
        from sherd_fit._flow_worker import _check_frozen, _check_lora
        a, b = torch.ones((1, 4)), torch.ones((3, 1))
        base = {"part.weight": torch.ones((3, 4))}
        saved = {"part.lora_A": a, "part.lora_B": b}
        _check_lora(torch, saved, saved)
        trained = {"part.base.weight": base["part.weight"], **saved}
        _check_frozen(torch, base, trained)
        with self.assertRaises(ValueError):
            _check_frozen(torch, base, {"part.base.weight": base["part.weight"]+1, **saved})
        for other in [b*0, b*float("nan")]:
            changed = {**saved, "part.lora_B": other}
            with self.assertRaises(ValueError):
                _check_lora(torch, changed, changed)
        with self.assertRaises(ValueError):
            _check_lora(torch, saved, {"part.lora_A": a})

    def test_only_within_group_and_once(self):
        pieces, data = example()
        with TemporaryDirectory() as tmp:
            file = Path(tmp)/"flow.json"
            file.write_text(json.dumps(data), encoding="utf8")
            frames = flow.load([file, file], pieces, "m")
        self.assertEqual(len(frames), 1)
        self.assertEqual([(i, j) for i, j, _ in frames[0].pairs()], [(0, 1), (2, 3)])
        affinity = flow.affinities(frames, 4)
        self.assertEqual((affinity[0, 1], affinity[1, 2]), (1., 0.))

    def test_wrong_scan_units_scale_reflection_repeated_piece(self):
        pieces, data = example()
        with self.assertRaises(ValueError):
            flow.decode(data, pieces, "mm")
        pieces[0].digest = "9"*64
        with self.assertRaises(ValueError):
            flow.decode(data, pieces, "m")
        for bad in [-1, 1.01, float("nan")]:
            pieces, data = example()
            data["predictions"][0]["poses"]["1.ply"][0][0] = bad
            with self.assertRaises(ValueError):
                flow.decode(data, pieces, "m")
        pieces, data = example()
        data["predictions"][0]["groups"][1].append("0.ply")
        with self.assertRaises(ValueError):
            flow.decode(data, pieces, "m")

    def test_unrotate_and_cancel_common_frame(self):
        rng = np.random.default_rng(29)
        transforms = [rigid(Rotation.random(random_state=rng).as_matrix(), rng.random(3)*1e4)
                      for _ in range(5)]
        a, b, global_pose, f, g = transforms
        row = dict(poses=[global_pose @ a @ inverse(f), global_pose @ b @ inverse(g)],
                   groups=[4, 4])
        record = _restore(row, dict(seed=3, ids=[1, 0], unit_mm=80.),
                          [g, f], ["b", "a"])
        p, q = [np.array(record["poses"][name]) for name in ("a", "b")]
        np.testing.assert_allclose(inverse(p) @ q, inverse(a) @ b, atol=1e-9)

    def test_point_fit_never_rescales(self):
        source = np.random.default_rng(12).normal(size=(100, 3))
        ref = rigid(Rotation.from_rotvec([.1, .8, .3]).as_matrix(), [6., 13., -7.])
        np.testing.assert_allclose(fit_points(source, move(ref, source)), ref, atol=1e-10)
        warped = fit_points(source, move(ref, source * [-2, 1, 1]))
        self.assertAlmostEqual(np.linalg.det(warped[:3, :3]), 1.)
        np.testing.assert_allclose(inverse(warped) @ warped, np.eye(4), atol=1e-10)

    def test_local_context_is_reproducible_and_obeys_apart(self):
        from sherd_fit.predict import neighbourhoods
        parts = [SimpleNamespace(thickness=3.) for _ in range(6)]
        candidates = [SimpleNamespace(i=i, j=j, quality=300., span=22.)
                      for i, j in [(0, 1), (1, 2), (1, 5), (4, 5)]]
        args = ([0, 1, 2, 4, 5], parts, 3, 56, candidates, {(1, 5)})
        groups = neighbourhoods(*args)
        self.assertEqual(groups, neighbourhoods(*args))
        self.assertIn([0, 1, 2], groups)
        self.assertEqual({i for g in groups for i in g}, {0, 1, 2, 4, 5})
        self.assertFalse(any(1 in g and 5 in g for g in groups))
        self.assertEqual(len(groups), len(set(map(tuple, groups))))
        with self.assertRaises(ValueError):
            neighbourhoods([1, 5], parts, 4, 1, [], {(1, 5)})

    def test_windows_cover_awkward_remainders(self):
        for n in [2, 19, 20, 21, 38, 40, 99, 100]:
            pieces = [SimpleNamespace(thickness=i/10 or None) for i in range(n)]
            active = list(range(n))
            for size in [2, 7, 16, 20, 64, 100]:
                batches = windows(active, pieces, size, 6)
                self.assertEqual(set(active), set().union(*batches))
                self.assertEqual(batches, windows(active, pieces, size, 6))
                for batch in batches:
                    self.assertTrue(2 <= len(set(batch)) == len(batch) <= size)

    def test_cloud_budget(self):
        data = {"areas": np.array([.01, 400., 1.])}
        for i in range(3):
            data[f"s{i}"] = np.ones((5000, 6))
        sizes, points, centres, normals = _clouds(data, [1, 0, 2])
        self.assertEqual(sum(sizes), 5000)
        self.assertTrue(min(sizes) >= 20)
        np.testing.assert_allclose(np.vstack(points), 0.)
        np.testing.assert_allclose(centres, 1.)
        self.assertEqual(normals.shape, (5000, 3))

    def test_attention_respects_part_boundaries_and_scale(self):
        try:
            import torch
        except ImportError:
            self.skipTest("model Python required for the CPU attention reference")
        from sherd_fit._flow_worker import _variable_attention
        gen = torch.Generator().manual_seed(42)
        qkv = torch.randn((14, 3, 2, 8), generator=gen)
        offsets = torch.tensor([0, 5, 9, 14], dtype=torch.int32)
        actual = _variable_attention(qkv, offsets, 5, softmax_scale=.26)
        expected = []
        for part in torch.split(qkv, [5, 4, 5]):
            q, k, v = part.permute(1, 2, 0, 3)
            w = torch.softmax(.26 * q @ k.transpose(1, 2), dim=-1)
            expected.append((w @ v).transpose(0, 1))
        torch.testing.assert_close(actual, torch.cat(expected))
        qkv[:5] *= 100
        changed = _variable_attention(qkv, offsets, 5, softmax_scale=.26)
        torch.testing.assert_close(actual[5:], changed[5:])
        with self.assertRaises(ValueError):
            _variable_attention(qkv, offsets, 4)


class FlowAssembly(unittest.TestCase):
    def setUp(self):
        from test_sherd_fit import panel
        from sherd_fit.intake import digest

        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.paths = []
        poses = {}
        for i in [0, 1]:
            path = self.root / f"part-{i}.ply"
            t = rigid(Rotation.from_rotvec([.8-i, .5, i]).as_matrix(), [20.*i, -5., 4.])
            mesh = panel(bool(i))
            mesh.vertices = move(t, mesh.vertices)
            mesh.export(path)
            self.paths.append(path)
            poses[path.name] = inverse(t).tolist()
        self.data = dict(schema=flow.SCHEMA, method="garf", units="mm", pose_units="mm",
                         inventory=[[p.name, digest(p)] for p in self.paths],
                         checkpoint_sha256="2"*64,
                         predictions=[dict(seed=s, poses=poses, groups=[list(poses)])
                                      for s in [123, 124]])
        self.path = self.root/"flow.json"
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.data), encoding="utf8")

    def test_audit_preserves_control_and_identifies_the_same_pose(self):
        from sherd_fit.engine import solve
        from sherd_fit.record import manifest, save_records

        ordinary = manifest(solve(self.paths), "control")
        record = manifest(solve(self.paths, flow=[self.path, self.path], audit_only=True), "check")
        self.assertEqual(ordinary['groups'], record['groups'])
        self.assertEqual(ordinary['pieces'], record['pieces'])
        self.assertNotIn('flow', ordinary)
        self.assertEqual(record['flow']['models']['garf']['windows'], 2)
        self.assertEqual(record['flow']['models']['garf']['matched'], 1)
        self.assertEqual(record['flow']['contacts'][0]['support']['garf']['near'], 2)
        save_records(self.root, record)
        self.assertIn("control,garf,2,2", (self.root/"flow.csv").read_text(encoding="utf8"))

    def test_flow_does_not_override_a_decision(self):
        from sherd_fit.engine import Decisions, solve

        a, b = [p.name for p in self.paths]
        for review in [Decisions(aside={a}), Decisions(apart={(a, b)})]:
            result = solve(self.paths, decisions=review, flow=[self.path])
            self.assertEqual(result.flow['models']['garf']['pairs'], 0)
            self.assertEqual(result.flow['held'], [])
            self.assertFalse(result.groups)

    def test_only_geometry_can_recover_a_suppressed_candidate(self):
        from sherd_fit import flow_assist
        from sherd_fit.intake import prepare

        pieces, indices = prepare(self.paths, 1., 1, lambda s: None)
        frames = flow.load([self.path], pieces, "mm")
        trial = flow_assist.search([], indices, [0, 1], set(), [], frames, 1, lambda s: None)
        self.assertEqual(trial.offered["garf"], 1)
        self.assertEqual(flow_assist.finish([], indices, [0, 1], trial, audit=True)[0], [])
        groups, report = flow_assist.finish([], indices, [0, 1], trial)
        self.assertEqual(report["added_joins"], 1)
        self.assertEqual(len(groups[0].poses), 2)
        # Rename a repeated context to a fresh window with the *same* seed.
        self.data["predictions"][1]["seed"] = 123
        self.save()
        frames = flow.load([self.path], pieces, "mm")
        trial = flow_assist.search([], indices, [0, 1], set(), [], frames, 1, lambda s: None)
        self.assertFalse(flow_assist.finish([], indices, [0, 1], trial)[0])
        # Strong agreement at a physically disconnected position has no force.
        self.data["predictions"][1]["seed"] = 124
        self.data["predictions"][0]["poses"][self.paths[0].name][0][3] += 200.
        self.save()
        frames = flow.load([self.path], pieces, "mm")
        trial = flow_assist.search([], indices, [0, 1], set(), [], frames, 1, lambda s: None)
        self.assertEqual(trial.offered["garf"], 0)
        self.assertFalse(flow_assist.finish([], indices, [0, 1], trial)[0])

    def test_inspection_and_export_share_a_position(self):
        from sherd_fit.engine import solve
        from sherd_fit.export3d import export_model
        from sherd_fit.flow_gallery import prepare
        from sherd_fit.layouts import choose, choices
        from sherd_fit.record import manifest, save_records

        record = manifest(solve(self.paths, flow=[self.path], audit_only=True), "check")
        self.assertEqual(choose(record, None, None).key, "A01")
        self.assertEqual(len(choices(record, include_flow=True)), 3)
        frame = record["flow"]["observations"][0]
        self.assertEqual(set(frame["poses"]), {"S001", "S002"})
        for bad in ["flow-draw-0", "flow-seat-1", "flow-draw-01", "flow-draw-../1"]:
            with self.assertRaises(ValueError):
                choose(record, None, bad)
        pack = prepare(self.root, record, 1, lambda s: None)
        self.assertIn("garf", pack["pairs"]["S001-S002"])
        self.assertEqual(len(pack["frames"]), 2)
        save_records(self.root, record)
        with TemporaryDirectory() as temp:
            result = export_model(self.root, Path(temp)/"raw", placements=self.root/"placements.json",
                                  layout="flow-draw-1", progress=lambda s: None)
            self.assertIn("Raw model", result["meaning"])
            for p in result["pieces"]:
                np.testing.assert_allclose(p["pose"], frame["poses"][p["id"]], atol=1.e-8)
            self.assertLess(result["max_export_error_mm"], .001)

    def test_review_pair_moves_both_attached_sections_rigidly(self):
        from sherd_fit.flow_export import inspection_layout
        from sherd_fit.flow_gallery import _layouts
        from sherd_fit.layouts import choose, inspection_members

        turn = Rotation.from_euler("y", .72).as_matrix()
        fixed = [rigid(turn, [i*10., 5., i]) for i in range(4)]
        shift = rigid(turn.T, [15., 4., 1.])
        pieces = [dict(id=k, file=k+".ply", group="X" if i < 2 else "Y",
                       pose=fixed[i].tolist(), status="placed") for i, k in enumerate("ABCD")]
        groups = [dict(id="X", members=["A", "B"]), dict(id="Y", members=["C", "D"])]
        held = dict(state="review", a="B", b="C", pose=shift.tolist(), support={})
        audit = dict(contacts=[], held=[held], observations=[], seats=[], conflicts=[])
        data = dict(groups=groups, pieces=pieces, flow=audit, review=dict(apart=[]))
        self.assertEqual(choose(data, None, None).key, "sections")
        option = choose(data, None, "flow-context-1")
        self.assertEqual(inspection_members(data, option.key), list("ABCD"))
        rows, meaning = inspection_layout(data, option)
        self.assertIn("Trial only", meaning)
        a, b, c, d = [np.asarray(p["pose"]) for p in rows]
        for actual, expected in [(a, fixed[0]), (b, fixed[1]), (inverse(b) @ c, shift),
                                 (inverse(c) @ d, inverse(fixed[2]) @ fixed[3])]:
            np.testing.assert_allclose(actual, expected, atol=1.e-9)
        self.assertEqual(pieces[3]["pose"], fixed[3].tolist())
        views = _layouts(data, {k: np.zeros(3) for k in "ABCD"})["pairs"]["B-C"]
        self.assertEqual(set(views["neighbours"]), set("ABCD"))
        self.assertEqual(views["fit"]["C"], views["neighbours"]["C"])
        data["review"]["apart"] = [["A.ply", "D.ply"]]
        with self.assertRaisesRegex(ValueError, "apart"):
            inspection_layout(data, option)
        audit["conflicts"].append(dict(pair=["C", "B"]))
        with self.assertRaisesRegex(ValueError, "overlap"):
            inspection_layout(data, option)
        del audit["conflicts"]
        with self.assertRaises(ValueError):
            choose(data, None, option.key)

    def test_original_triangle_check_follows_the_larger_trial(self):
        from unittest.mock import patch
        from sherd_fit.flow_inspection import inspect_trials

        pose = np.eye(4).tolist()
        pieces = [dict(id=k, file=k+".ply", group=None if k == "A" else "X",
                       pose=None if k == "A" else pose, status="loose" if k == "A" else "placed")
                  for k in "ABC"]
        held = dict(state="review", a="A", b="B", pose=pose, support={})
        seat = dict(piece="A", section=["B", "C"], pose=pose,
                    contacts=[dict(neighbour=x) for x in "BC"])
        audit = dict(contacts=[], held=[held], observations=[], seats=[seat], conflicts=[])
        data = dict(groups=[dict(id="X", members=["B", "C"])], pieces=pieces,
                    flow=audit, review=dict(apart=[]), mm_per_unit=1.)
        ok = dict(found=[], suspected=[], crossings=[], tested=3, skipped=0)
        hit = dict(first="A", second="C", status="inside", point=[0, 1, 2], radius_mm=.4)
        with (patch("sherd_fit.flow_inspection._check", return_value=dict(closed=True)) as check,
              patch("sherd_fit.flow_inspection._load"),
              patch("sherd_fit.flow_inspection.section_screen", side_effect=[ok, dict(ok, found=[hit])]) as test):
            inspect_trials(Path("."), data, 1, lambda _: None)
        self.assertEqual(check.call_count, 3)
        self.assertEqual([x[0] for x in test.call_args.args[0]], list("ABC"))
        self.assertEqual(held["inspection"]["layout"], "flow-context-1")
        self.assertEqual(held["inspection"]["warnings"][0]["second"], "C")
        self.assertAlmostEqual(held["inspection"]["warnings"][0]["clearance_mm"], .4)
        self.assertEqual(seat["inspection"]["warnings"], [])
        self.assertIsNone(pieces[0]["pose"])

    def test_no_implicit_trial_or_inactive_scan(self):
        from sherd_fit.flow_export import inspection_layout, seat_poses, pair_poses
        from sherd_fit.layouts import choose

        pose = np.eye(4).tolist()
        p = dict(id="S001", file="a", group=None, pose=None, status="set aside")
        obs = dict(poses={"S001": pose}, seed=7, method="garf")
        data = dict(groups=[], pieces=[p], flow=dict(observations=[obs]))
        with self.assertRaises(ValueError):
            choose(data, None, None)
        with self.assertRaises(ValueError):
            inspection_layout(data, choose(data, None, "flow-draw-1"))
        g = dict(members=["S002", "S003"])
        other = dict(p, group="A01", pose=pose, status="placed")
        pieces = {"S001":dict(p, status="loose"), "S002":other, "S003":other}
        links = [dict(neighbour=i) for i in g["members"]]
        seat = dict(piece="S001", pose=pose, section=g["members"], contacts=links)
        self.assertEqual(len(seat_poses(seat, pieces, [g])), 3)
        with self.assertRaises(ValueError):
            seat_poses(dict(seat, contacts=links[:1]*2), pieces, [g])
        bad = np.eye(4)
        bad[0, 0] = -1
        with self.assertRaises(ValueError):
            pair_poses(dict(state="review", a="S001", b="S002", pose=bad), pieces)
        t = rigid(np.eye(3), [10., 0., 0.])
        row = dict(state="review", a="S001", b="S002", pose=t.tolist())
        trial = pair_poses(row, pieces)
        np.testing.assert_allclose(trial["S001"], inverse(t))
