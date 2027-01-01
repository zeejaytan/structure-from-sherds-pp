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

    def test_windows_cover_awkward_remainders(self):
        for n in [2, 19, 20, 21, 38, 40, 99, 100]:
            pieces = [SimpleNamespace(thickness=i/10 or None) for i in range(n)]
            active = list(range(n))
            for size in [2, 7, 16, 20]:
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
