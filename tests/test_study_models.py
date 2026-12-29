"""Reconstruct every displayed coordinate from one set of local meshes."""
from base64 import b64decode
import copy
from io import BytesIO
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation
import trimesh

from sherd_fit.geometry import Mesh, move, rigid
from sherd_fit.models import _TO_GLTF
from sherd_fit.study_models import _transform, study_models, wall_moments


class SavedStudyTest(TestCase):
    def setUp(self):
        self.a = rigid(Rotation.from_euler("xyz", [.3, .6, .8]).as_matrix(), [1., -28., 45.])
        self.b = rigid(np.diag([-1., -1., 1.]), [51., 8., 25.])
        self.body = Mesh(np.asarray([[100., 0., 0.], [110., 0., 0.], [100., 1., 0.], [100., 0., 5.]]),
                         np.array([[0, 1, 2], [0, 2, 3], [0, 3, 1], [1, 3, 2]], np.int32))
        self.guide = SimpleNamespace(mesh=self.body)
        pieces = [dict(id=k, file=k+".ply", colour="#123456", group=None, status="loose", sha256=k)
                  for k in ["S001", "S002"]]
        base = dict(pieces=pieces, input_units="mm", mm_per_unit=1., tray="id", groups=[])
        self.tray = SimpleNamespace(record=base, groups=[], meshes={p["id"]: self.body for p in pieces},
                                    pieces={p["id"]: {"area_mm2": 84.} for p in pieces})
        poses = [dict(S001=self.a.tolist()), dict(S002=self.b.tolist())]
        parts, scans = [], {}
        for p in pieces:
            key = p["id"]
            s = dict(id=key, members=[key], choice=None, pose=None, offers=[])
            scans[key] = dict(section=key, file=p["file"], sha256=key)
            if key in poses[0]:
                s.update(choice=0, pose=poses[0][key], offers=[dict(pose=poses[0][key])])
                scans[key]["pose"] = s["pose"]
            parts.append(s)
        self.study = dict(schema="sherd-fit/vessel-1", placements_sha256="source", tray="id",
                          input_units="mm", mm_per_unit=1., eligible=2, preferred=0,
                          trials=[dict(count=1, scale=1., selected=dict(S001=0)),
                                  dict(count=1, scale=1.1, selected=dict(S002=0))],
                          layouts=poses, sections=parts, scans=scans,
                          stability={"0": dict(repeats=[dict(count=1, poses=dict(S001=self.b.tolist()))])})

    def build(self):
        return study_models(self.tray, self.guide, self.study, "saved", 1, lambda _: None)

    def test_millimetres_to_glb_rotates_about_the_local_centre(self):
        centre = [123., 78., -1250.]
        delta = self.body.v
        mat = _transform(self.a, centre)
        expected = move(self.a, centre+delta) @ _TO_GLTF.T/1000
        actual = move(np.array(mat), delta @ _TO_GLTF.T/1000)
        np.testing.assert_allclose(actual, expected, atol=1.e-12)

    def test_displacement_agrees_with_all_original_wall_points(self):
        def part(points):
            return SimpleNamespace(test=SimpleNamespace(points=points))
        points = np.vstack((self.body.v, [[14., -67., 8.]]))
        group = SimpleNamespace(key="S001", parts=[part(points[:4]), part(points[4:])])
        other = SimpleNamespace(key="S002", parts=[part(np.empty((0, 3)))])
        self.tray.groups = [group, other]
        stats = self.build()["wall_moments"]
        self.assertEqual(stats, wall_moments([group]))
        self.assertEqual(stats["S001"]["count"], 5)
        d = self.a[:3, :3]-self.b[:3, :3]
        t = self.a[:3, 3]-self.b[:3, 3]
        item = stats["S001"]
        squared = np.linalg.norm(d @ item["mean_mm"]+t)**2 + np.trace(d @ item["covariance_mm2"] @ d.T)
        expected = np.mean(np.sum((move(self.a, points)-move(self.b, points))**2, 1))
        self.assertAlmostEqual(squared, expected, places=8)

    def test_stored_once_with_correct_inventory_and_units_in_each_layout(self):
        before = copy.deepcopy(self.study)
        bundle = self.build()
        self.assertEqual(self.study, before)
        self.assertEqual(bundle["study_sha256"], "saved")
        self.assertEqual(set(bundle["checks"]), {"S001", "S002"})
        scene = trimesh.load(BytesIO(b64decode(bundle["binary"])), file_type="glb", process=False,
                             force="scene")
        self.assertEqual(set(scene.graph.nodes_geometry), {"S001", "S002", "Reference_guide"})
        for item, key, pose in zip(bundle["layouts"], ["S001", "S002", "S001"],
                                   [self.a, self.b, self.b], strict=True):
            self.assertEqual(list(item["transforms"]), [key])
            _, mesh = scene.graph[key]
            x = scene.geometry[mesh]
            actual = move(np.array(item["transforms"][key]), x.vertices) @ _TO_GLTF * 1000.
            np.testing.assert_allclose(actual, move(pose, self.body.v), atol=.00002)
            np.testing.assert_array_equal(x.faces, self.body.f)
        self.assertEqual([r["layout"]["key"] for r in bundle["layouts"]],
                         ["map", "size-2", "repeat-1-2"])
        json.dumps(bundle, allow_nan=False)

    def test_reject_non_rigid_layout_and_never_return_oversize_geometry(self):
        with patch("sherd_fit.study_models.LIMIT", 32):
            self.assertEqual(set(self.build()), {"notice"})
        self.study["layouts"][1]["S002"][0][0] = 3.
        with self.assertRaises(ValueError):
            self.build()
