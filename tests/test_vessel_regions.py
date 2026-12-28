"""Region selections must leave the original shape and existing flags intact."""
import base64
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import trimesh

from sherd_fit.geometry import Mesh
from sherd_fit.intake import digest
from sherd_fit.mapping import Tray
from sherd_fit.vessel import Samples, read_vessel, sample_vessel
from sherd_fit.vessel_gallery import _guide_contacts
from sherd_fit.vessel_options import region_record
from sherd_fit.vessel_recheck import _reordered
from sherd_fit.vessel_regions import partition, material_groups
from sherd_fit.vessel_search import ReferenceIndex, wall_readings


CENTRE = [[.25, .25, 0.], [.75, .75, 1.]]


def record(path, *boxes):
    return dict(schema="sherd-fit/regions-1", guide_sha256=digest(path), units="mm", boxes=list(boxes))


def areas(mesh):
    a, b, c = mesh.v[mesh.f].transpose(1, 0, 2)
    return np.cross(b-a, c-a)/2.


class RegionTests(unittest.TestCase):
    def test_contacts_follow_guide_coordinates_and_preserve_missing_wall(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"guide.obj"
            path.write_text("v 10 20 3\nv 110 20 3\nv 110 120 3\nv 10 120 3\n"
                            "f 1 2 3\nf 3 4 1\n", encoding="ascii")
            model = read_vessel(path, "mm")
            guide = replace(model, flagged=np.array([True, False]))
            index = ReferenceIndex(guide)
            xy = np.array([[41., 0.], [-31., 19.], [-40., 0.]])
            for scale in (.7, 1., 1.4):
                sample = Samples(np.column_stack((xy*scale, [1., -2., 6.])),
                                 np.tile(model.normals[0], (3, 1)))
                result = wall_readings(index, scale, sample, 4., projections=True)
                *evidence, contacts = result
                for before, after in zip(wall_readings(index, scale, sample, 4.), evidence):
                    np.testing.assert_array_equal(before, after)
                _, hit, _, flags, _ = evidence
                np.testing.assert_array_equal(hit, [True, True, False])
                np.testing.assert_allclose(contacts[:, :2], scale*xy, atol=1.e-9)
                np.testing.assert_allclose(contacts[:, 2], 0., atol=1.e-10)
                row = _guide_contacts(guide, scale, contacts[hit], flags[hit], len(hit))
                self.assertEqual((row["samples"], row["marked"]), (3, 1))
                code = np.frombuffer(base64.b64decode(row["xyz"]), dtype="<u2").reshape(-1, 3)
                expected = np.array([[.19, .69, .5], [.91, .50, .50]])
                np.testing.assert_allclose(code/65535., expected, atol=.50001/65535., rtol=0)
            empty = _guide_contacts(guide, scale, contacts[:0], flags[:0], 3)
            self.assertEqual(empty, dict(samples=3, marked=0, xyz=""))
            with self.assertRaises(RuntimeError):
                _guide_contacts(guide, 1., contacts*20., flags, 3)

    def test_area_on_a_coarse_wall_and_nested_boxes(self):
        square = Mesh(np.array([[0., 0., 0.], [100., 0., 0.], [100., 100., 0.], [0., 100., 0.]]),
                      np.array([[0, 1, 2], [2, 3, 0]]))
        corner = [[0., 0., 0.], [.5, .5, 1.]]
        for boxes, expected in [([CENTRE], 2500.), ([CENTRE, CENTRE], 2500.),
                                ([CENTRE, corner], 4375.), ([corner, CENTRE], 4375.),
                                ([[[.25, 0., 0.], [.75, 1., 1.]]], 5000.)]:
            split = partition(square, boxes)
            a = areas(split.mesh)[:, 2]
            self.assertTrue((a > 0.).all())
            self.assertAlmostEqual(a[split.hidden].sum(), expected)
            self.assertAlmostEqual(a[~split.hidden].sum(), 10000.-expected)
            np.testing.assert_allclose(np.bincount(split.parent, weights=a), [5000., 5000.])
        self.assertEqual(len(square.f), 2)

    def test_arbitrary_triangle_orientation_and_overlapping_windows(self):
        rng = np.random.default_rng(11)
        mesh = Mesh(rng.normal(size=(180, 3)), np.arange(180).reshape(-1, 3))
        boxes = np.sort(rng.uniform(.12, .86, size=(6, 2, 3)), axis=1)
        split = partition(mesh, boxes.tolist())
        actual = areas(split.mesh)
        original = areas(mesh)
        total = np.zeros_like(original)
        np.add.at(total, split.parent, actual)
        np.testing.assert_allclose(original, total, atol=1.e-10, rtol=1.e-11)
        self.assertTrue((np.sum(actual*original[split.parent], axis=1) > 0.).all())
        limits = mesh.v.min(axis=0) + boxes*np.ptp(mesh.v, axis=0)
        for weights in [[.33, .33, .34], [.998, .001, .001], [.001, .998, .001], [.001, .001, .998]]:
            p = np.einsum("ijk,j->ik", split.mesh.v[split.mesh.f], weights)
            selected = np.logical_or.reduce([np.all((p >= lo) & (p <= hi), axis=1)
                                             for lo, hi in limits])
            np.testing.assert_array_equal(selected, split.hidden)

    def test_validated_region_record(self):
        request = dict(schema="sherd-fit/regions-1", guide_sha256="a"*64, units="mm", boxes=[CENTRE])
        self.assertEqual(region_record(request, "mm", "a"*64), request)
        for bad in [None, {}, dict(request, units="m"), dict(request, schema="old"),
                    dict(request, name="part"), dict(request, guide_sha256="b"*64)]:
            with self.assertRaises(ValueError):
                region_record(bad, "mm", "a"*64)
        for boxes in [[], [1], [CENTRE]*13, [[[]]], [[[0., 0.], [1., 1.]]],
                      [[[0., 0., 0.], [0., 1., 1.]]], [CENTRE[::-1]]]:
            with self.assertRaises(ValueError):
                region_record(dict(request, boxes=boxes), "mm")
        for high in [1.001, -.1, None, True, "1", np.inf, np.nan]:
            with self.assertRaises(ValueError):
                region_record(dict(request, boxes=[[[0., 0., 0.], [1., high, 1.]]]), "mm")
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"areas.json"
            p.write_text(json.dumps(request), encoding="utf-8-sig")
            self.assertEqual(region_record(p, "mm"), request)
            p.write_text(" "*16385+json.dumps(request))
            with self.assertRaises(ValueError):
                region_record(p, "mm")

    def test_virtual_cut_preserves_volume_and_blocks_projections(self):
        with TemporaryDirectory() as tmp:
            example = trimesh.creation.box(extents=[100., 100., 10.])
            for extension in ("obj", "ply", "stl"):
                path = Path(tmp)/("guide."+extension)
                example.export(path)
                full = read_vessel(path, "mm")
                request = record(path, CENTRE)
                cut = read_vessel(path, "mm", regions=request)
                np.testing.assert_array_equal(cut.mesh.v, full.mesh.v)
                np.testing.assert_array_equal(cut.mesh.f, full.mesh.f)
                self.assertEqual(cut.info["volume_mm3"], full.info["volume_mm3"])
                self.assertAlmostEqual(cut.info["region_share"], 5000./24000.)
                self.assertAlmostEqual(cut.info["fit_share"], 1.-5000./24000.)
                self.assertEqual(cut.info["regions"], request)
                real = sample_vessel(full, 3500, 66)
                view = sample_vessel(cut, 3500, 66)
                np.testing.assert_array_equal(real[0].points, view[0].points)
                np.testing.assert_array_equal(real[1], view[1])
                models, selections = material_groups(cut)
                self.assertTrue(np.all(np.sum(selections, axis=0) == 1))
                self.assertEqual(len(selections[2]), len(models.f))
                face = np.array([[0., 0., 1.]]*3)
                pts = np.array([[0., 0., 5.], [35., 0., 5.], [0., -36., 5.]])
                index = ReferenceIndex(cut)
                for scale in (.8, 1., 1.5):
                    probe = Samples(pts*scale, face)
                    hit = wall_readings(index, scale, probe, 1.)[1]
                    np.testing.assert_array_equal(hit, [False, True, True])
                for patch, expected in [([[[0., 0., 0.], [1., 1., 1.]]], "no guide surface"),
                                        ([[[.4, .4, .4], [.5, .5, .5]]], "miss the surface")]:
                    with self.assertRaisesRegex(ValueError, expected):
                        read_vessel(path, "mm", regions=record(path, *patch))
                with self.assertRaisesRegex(ValueError, "different guide"):
                    read_vessel(path, "mm", regions=dict(request, guide_sha256="a"*64))

    def test_amber_and_regions_remain_independent_in_each_repeat(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"plane.obj"
            path.write_text("v 0 0 0\nv 100 0 0\nv 100 100 0\nv 0 100 0\n"
                            "f 1 2 3\nf 3 4 1\n", encoding="ascii")
            obj = read_vessel(path, "mm", regions=record(path, CENTRE))
            tray = Tray({}, [], {}, {}, set(), {})
            for ignore in (False, True):
                settings = dict(obj.info, has_flags=True, flagged_share=.5, ignore_marked=ignore,
                                fit_share=.375 if ignore else .75)
                base = replace(obj, flagged=np.array([True, False]), info=settings)
                for model in (base, _reordered(tray, base, 31)[1]):
                    cloud, faces = sample_vessel(model, 2500, 432, for_fit=True)
                    p = cloud.points
                    self.assertFalse((np.abs(p[:, :2]) < 25.).all(axis=1).any())
                    np.testing.assert_array_equal(model.flagged[faces], p[:, 0] > p[:, 1])
                    self.assertEqual(model.flagged[faces].any(), not ignore)
                    probe = Samples(np.array([[35., 0., 0.], [-38., 1., 0.], [0., 0., 0.]]),
                                    np.tile(model.normals[0], (3, 1)))
                    index = ReferenceIndex(model)
                    _, hit, _, flagged, _ = wall_readings(index, 1., probe, 1.)
                    np.testing.assert_array_equal(hit, [not ignore, True, False])
                    np.testing.assert_array_equal(flagged[hit], [True, False] if not ignore else [False])
