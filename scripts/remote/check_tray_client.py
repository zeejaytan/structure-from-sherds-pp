"""No connection, no scans. Run on Windows with python -B check_tray_client.py."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import tray_client as client


REV = "a"*40
TAG = "fit-0123456789"
RUN = "20261216-0110_aaaaaaa_"+TAG


class ClientChecks(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)/"Tray 03 – α"
        self.folder.mkdir()

    def test_timeout_and_reset_are_retryable_only_on_safe_transfers(self):
        failures = [subprocess.TimeoutExpired("scp", 1),
                    subprocess.CompletedProcess([], 255, b"", b"Connection reset by peer"),
                    subprocess.CompletedProcess([], 0, b"done", b"")]
        with patch.object(client.time, "sleep"), patch.object(subprocess, "run", side_effect=failures):
            self.assertEqual("done", client.call(["scp"], retry=True))
        with patch.object(subprocess, "run", side_effect=failures) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                client.call(["ssh"])
            self.assertEqual(run.call_count, 1)

    def test_lost_submission_reply(self):
        with patch.object(client, "remote", side_effect=[RuntimeError(), RUN+" 123"]) as remote:
            self.assertEqual(client._receipt("submit once", REV, TAG, lambda s: None), (RUN, "123"))
            self.assertEqual(remote.call_count, 2)
            self.assertIn("index.tsv", remote.call_args.args[0])
            self.assertIn(REV, remote.call_args.args[0])
        for bad in ["", RUN+" 123\n"+RUN+" 456", RUN.replace("aaaaaaa", "bbbbbbb")+" 123"]:
            with patch.object(client, "remote", side_effect=["", bad]):
                with self.assertRaisesRegex(RuntimeError, "Check the run index"):
                    client._receipt("submit once", REV, TAG, lambda s: None)

    def test_export_separate_flags_keeps_inventory(self):
        p = self.folder/"placements.json"
        data = dict(groups=[dict(id="A01", members=["S001", "S002"],
                                 contacts=[dict(id="S001-S002", a="S001", b="S002", alternate=False)])],
                    link_review=dict(flagged=["S001-S002"]))
        client._write(p, data)
        opt = client._export_request(data, p, "separate-flags", None, None)
        self.assertEqual(opt["ids"], ["S001", "S002"])
        self.assertEqual(opt["count"], 2)
        data["link_review"]["flagged"] = []
        with self.assertRaises(ValueError):
            client._export_request(data, p, "separate-flags", None, None)

    def test_export_recovers_layout_and_uploads_only_receipts(self):
        p, v = self.folder/"placements.json", self.folder/"vessel.json"
        members = ["S001", "S002"]
        section = dict(id="A01", members=members)
        data = dict(schema="sherd-fit/tray-1", tray="a"*64, title="Test", input_units="m",
                    pieces=[dict(id=k) for k in members], groups=[section])
        client._write(p, data)
        guide = "/project/Guide 2; study.ply"
        study = dict(schema="sherd-fit/vessel-1", tray=data["tray"], input_units="m",
                     placements_sha256=client._digest(p), reference=dict(sha256="b"*64), preferred=0,
                     sections=[section], trials=[dict(scale=1.4, count=2, selected={"A01": 3})])
        client._write(v, study)
        row = dict(complete=True, mapped=True, source="/project/scans", guide=dict(path=guide),
                   title="Test", units="m", tray=data["tray"],
                   sha256={f.name: client._digest(f) for f in (p, v)})
        self.assertEqual([o.key for o in client.export_choices(self.folder, row)], ["map", "A01"])
        section_only = client.export_options(self.folder, row, "A01")
        self.assertIsNone(section_only["vessel"])
        self.assertIsNone(section_only["overlay"])
        with self.assertRaises(ValueError):
            client.export_options(self.folder, row, "A01", True)
        options = client.export_options(self.folder, row, "map", True)
        self.assertEqual(options["overlay"], guide)
        with patch.object(client, "_poll_command"), patch.object(client, "ARTIFACTS", self.folder), \
                patch.object(client, "call", return_value=REV), patch.object(client, "remote") as setup, \
                patch.object(client, "_upload") as send, patch.object(client, "_receipt",
                return_value=(RUN, "124")) as submit:
            dest = client.submit(**options, progress=lambda msg: None)
        self.assertEqual([x.args[0] for x in send.call_args_list], [p, v])
        self.assertNotIn(guide, submit.call_args.args[0])
        cfg = json.loads(setup.call_args.args[1])
        self.assertFalse(cfg["rebuild"])
        self.assertIsNone(cfg["guide"])
        self.assertEqual(cfg["export"]["overlay"], guide)
        self.assertEqual(cfg["export"]["ids"], members)
        self.assertEqual(cfg["export"]["vessel_sha256"], client._digest(v))
        self.assertEqual(cfg["export"], json.loads((dest/"job.json").read_text(encoding="utf8"))["export"])
        client._write(v, dict(study, title="edited"))
        with self.assertRaises(ValueError):
            client.export_choices(self.folder, row)
        with patch.object(client, "_poll_command"), self.assertRaises(ValueError):
            client.submit(**options, preview=True)

    def test_save_display_respects_existing_files_and_integrity(self):
        p = self.folder/"Sherds.glb"
        p.write_bytes(b"x"*96)
        dest = self.folder/"A 01.glb"
        info = dict(exported=dict(portable={p.name: dict(sha256=client._digest(p), bytes=96)}))
        client.save_display(p, info, dest)
        self.assertEqual(dest.read_bytes(), p.read_bytes())
        with self.assertRaises(ValueError):
            client.save_display(p, info, dest)
        with self.assertRaises(ValueError):
            client.save_display(p, info, self.folder/"model.txt")
        p.write_bytes(b"w"*96)
        with self.assertRaises(ValueError):
            client.save_display(p, info, self.folder/"changed.glb")
        self.assertFalse((self.folder/"changed.glb").exists())
        with self.assertRaises(ValueError):
            client._verify_glb(p, ["S001"])

    def test_new_comparison_uses_pinned_gpu_script_and_keeps_options(self):
        with patch.object(client, "_poll_command"), patch.object(client, "ARTIFACTS", self.folder), \
                patch.object(client, "call", return_value=REV), patch.object(client, "remote") as setup, \
                patch.object(client, "_receipt", return_value=(RUN, "124")) as submit:
            dest = client.submit("/project/input", units="m", models="compare", draws=2,
                                 progress=lambda s: None)
        expected = dict(models="compare", draws=2, extend=False)
        self.assertEqual(json.loads(setup.call_args.args[1])["prediction"], expected)
        self.assertEqual(json.loads((dest/"job.json").read_text(encoding="utf8"))["prediction"], expected)
        self.assertIn(REV+":hpc/sbatch/tray_models.sbatch", submit.call_args.args[0])
        for args in [dict(models="unknown"), dict(extend=True), dict(models="free", draws=0),
                     dict(models="garf", placements=Path("positions.json"))]:
            with self.assertRaises(ValueError):
                client.submit("/project/input", **args)

    def test_extended_search_sets_one_strategy_per_model(self):
        for profile in client.PROFILES.values():
            if isinstance(profile.context, tuple):
                self.assertEqual(len(profile.models), len(profile.context))
            for model in profile.models:
                self.assertIsInstance(profile.context_for(model), str)
        combined = client.PROFILES["combined"]
        self.assertEqual({k: combined.context_for(k) for k in combined.models},
                         {"garf-lora": "explore", "tora": "sections", "moca": "standard"})
        self.assertEqual(client.PROFILES["explore"].context_for("garf-lora"), "explore")
        with self.assertRaises(ValueError):
            combined.context_for("tora-lora")
        self.assertFalse(client.model_request("combined")["extend"])

    def test_flow_draw_selection_has_no_dependency_on_mesh_processing(self):
        members = ["S001", "S002"]
        row = dict(poses={i: [] for i in members}, method="garf-lora", seed=102)
        data = dict(schema="sherd-fit/tray-1", tray="a"*64, input_units="mm",
                    pieces=[dict(id=k, status="loose") for k in members], groups=[],
                    flow=dict(observations=[row]))
        path = self.folder/"placements.json"
        client._write(path, data)
        meta = dict(complete=True, tray=data["tray"], units="mm", source="/project/scans", title="Example")
        options = client.export_choices(self.folder, meta)
        self.assertEqual([o.key for o in options], ["flow-draw-1"])
        expected = client._export_request(data, path, options[0].key, None, None)
        self.assertEqual(expected["ids"], members)
        data["pieces"][0]["status"] = "possible repeat"
        with self.assertRaises(ValueError):
            client._export_request(data, path, options[0].key, None, None)

    def test_folder_selection(self):
        for k in range(100):
            (self.folder/f"fragment {k}.PlY").touch()
        (self.folder/"nest").mkdir()
        (self.folder/"nest"/"sub.obj").touch()
        (self.folder/".hidden.stl").touch()
        (self.folder/"metadata.csv").touch()
        scans = client.scan_list(self.folder)
        self.assertEqual(len(scans), 100)
        self.assertEqual([len(batch) for batch in client._chunks(scans)], [30, 30, 30, 10])
        expected = client.selection(scans)
        scans[0].write_text("changed")
        with patch.object(client, "_poll_command"), patch.object(client, "remote") as remote:
            with self.assertRaisesRegex(ValueError, "changed"):
                client.submit(self.folder, local=True, confirmed=expected)
            remote.assert_not_called()

    def test_sftp_one_connection(self):
        with patch.object(client.shutil, "which", return_value="sftp"), patch.object(client, "call") as call:
            client._get("/run", self.folder, client.FILES)
            self.assertEqual(call.call_count, 1)
            self.assertEqual(call.call_args.kwargs["cwd"], self.folder)
            self.assertEqual(call.call_args.args[1].count(b"get "), len(client.FILES))

    def test_reject_changed_report_and_duplicate_member(self):
        counts = dict(tray=2, groups=1, placed=2, loose=0, joins=1)
        data = dict(schema="sherd-fit/tray-1", input_units="mm", tray="b"*64, counts=counts,
                    pieces=[dict(id=k, group="A01") for k in ("S001", "S002")],
                    groups=[dict(id="A01", members=["S001", "S002"], contacts=[{}])])
        summary = dict(counts=counts, run=RUN, commit=REV, tray=data["tray"], units="mm")
        record = dict(run=RUN, revision=REV, units="mm", rebuild=False)
        files = (*client.FILES, "preview.png")
        for name in files:
            (self.folder/name).write_bytes(b"a"*2000)
        def publish():
            client._write(self.folder/"placements.json", data)
            summary["sha256"] = {f: client._digest(self.folder/f) for f in files if f != "spartan.json"}
        publish()
        client._verify(self.folder, files, record, summary)
        (self.folder/"review.html").write_bytes(b"a"*1999)
        with self.assertRaisesRegex(RuntimeError, "changed"):
            client._verify(self.folder, files, record, summary)
        data["groups"][0]["members"][1] = "S001"
        publish()
        with self.assertRaisesRegex(RuntimeError, "do not agree"):
            client._verify(self.folder, files, record, summary)

    def test_offline_comparison_uses_only_compatible_receipts(self):
        from sherd_fit.compare_maps import comparison, VIEWS
        import base64

        def saved(label, sha, joins="1"*64, tolerance=4., checked=True, tray="2"*64, material=False):
            dest = self.folder/label
            dest.mkdir()
            turns = dict(preferred=None, min_mm=20., angle_deg=70., draws=65536, population={"S001": 0})
            record = dict(schema="sherd-fit/vessel-1", title="Clay </script>", tray=tray,
                          placements_sha256=joins, mm_per_unit=1., eligible=1, preferred=0,
                          reference=dict(file=label, sha256=sha, has_flags=False), tolerance_mm=tolerance,
                          internal=dict(crossings=[], suspected=[]) if checked else {}, turn_check=turns,
                          sections=[dict(id="S001", members=["S001"])],
                          scans={"S001": dict(section="S001", sha256="3"*64)},
                          trials=[dict(scale=1., extent_mm=[3, 3, 0], count=0, ambiguous_count=0,
                                       selected={}, departures={}, states={"S001": "weak"},
                                       observed_support=0., close_support=0., footprint=dict(fraction=0.),
                                       sensitivity=dict(at_2mm={"count": 0}, without_marked={"count": 0}),
                                       overlap=dict(surface_pairs=0, found=[]), turns=dict(fraction=None))])
            if material:
                record["reference"]["self_crossing_mm"] = None
                record["trials"][0]["volume_mm3"] = 950.
                record["clay"] = dict(total_mm3=1000., guide_usable=True,
                                      margins=[dict(margin_mm=.5, upper_mm3=900.)],
                                      sizes=[dict(exceeds_enclosures=False, exceeds_bands=[True])])
                record["stability"] = {"0": dict(
                    radius_mm=8., consistent_count=0, repeats=[dict(poses={})],
                    groups={"S001": dict(seen=0, returned=0, rms_mm=[], z_rms_mm=[])})}
            gallery = dict(dims=[700, 540], cameras=dict.fromkeys(VIEWS, [0, 0, 1, [0, 0, 0]]),
                           backgrounds=dict.fromkeys(VIEWS, "data:image/png;base64,AAAA"),
                           frames=dict(size0=dict(views=dict.fromkeys(VIEWS))))
            raw = json.dumps(dict(record=record, gallery=gallery)).replace("<", "\\u003c")
            page = dest/"review.html"
            page.write_text('<script type="application/json" id="payload">' + raw +
                            '</script><script>arbitraryText()</script>', encoding="utf8")
            return dest, dict(complete=True, mapped=True, surface_checks=checked,
                              placements_sha256=joins, tray=tray, mapping=dict(sha256=sha),
                              guide=dict(tolerance_mm=tolerance, units="cm"),
                              sha256={"review.html": client._digest(page)})

        a = saved("A", "a"*64, material=True)
        b = saved("B", "b"*64)
        changed = saved("Revision", "c"*64, joins="4"*64)
        distance = saved("Distance", "d"*64, tolerance=1.)
        other = saved("Other tray", "e"*64, tray="5"*64)
        old = saved("Earlier", "f"*64, checked=False)
        duplicate = saved("Duplicate", "a"*64)
        edited = saved("Edited", "b"*64)
        (edited[0]/"review.html").write_bytes(b"edited")
        absent = (self.folder/"Moved", edited[1])
        records = [old, other, distance, duplicate, edited, absent, b, changed, a]
        with patch.object(client, "ARTIFACTS", self.folder/"archive"):
            with patch.object(client, "call", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "receipt"):
                    client.compare_saved(edited, records)
                view = client.compare_saved(a, records)
                self.assertEqual(view, client.compare_saved(a, records))
            self.assertNotIn(view.parent, {s[0] for s in records})
            html = view.read_text(encoding="utf8")
            self.assertNotIn("Clay </script>", html)
            self.assertNotIn("arbitraryText()", html)
            self.assertNotIn("<script src=", html)
            self.assertNotIn('rel="stylesheet"', html)
            inline = html.rsplit("<script>", 1)[1].split("</script>", 1)[0]
            pin = base64.b64encode(client.sha256(inline.encode()).digest()).decode()
            self.assertIn(f"script-src 'sha256-{pin}'", html)
            pair = json.loads(html.split('id="initial">', 1)[1].split("</script>", 1)[0])
            self.assertEqual([m["record"]["reference"]["file"] for m in pair], ["A", "B"])
            inventory = pair[0]["record"]
            self.assertEqual(inventory["clay"]["margins"][0]["upper_mm3"], 900.)
            self.assertEqual(inventory["clay"]["sizes"][0]["exceeds_bands"], [True])
            self.assertEqual(inventory["trials"][0]["volume_mm3"], 950.)
            self.assertEqual(inventory["stability"]["0"]["count"], 1)
            self.assertNotIn("repeats", inventory["stability"]["0"])
            self.assertNotIn("clay", pair[1]["record"])
            for candidate in (changed, distance, other, old):
                with self.assertRaises(ValueError):
                    comparison([a[0]/"review.html", candidate[0]/"review.html"])
            for _, info in records:
                self.assertEqual(len(info["sha256"]), 1)
            with self.assertRaisesRegex(ValueError, "receipt"):
                client.compare_saved((a[0], dict(a[1], sha256={})), [])
            view.write_bytes(b"changed locally")
            with self.assertRaisesRegex(ValueError, "saved comparison changed"):
                client.compare_saved(a, records)
            self.assertEqual(view.read_bytes(), b"changed locally")

    def test_local_guide_stays_outside_scan_inventory(self):
        path = self.folder/"a guide α.stl"
        path.write_bytes(b"mock input")
        selected = client.selection([path])
        row = client.reference_request(path, True, "cm", "80,120", 4., "/input", selected)
        self.assertEqual(row["path"], "/input/guide.stl")
        self.assertEqual(row["file"], path.name)
        self.assertEqual(row["sizes"], [80., 100., 120.])
        self.assertEqual(row["sha256"], client._digest(path))
        path.write_bytes(b"changed input")
        with self.assertRaisesRegex(ValueError, "changed"):
            client.reference_request(path, True, "cm", "100", 4., "/input", selected)
        for name in ("local.ply", "/project/folder", "/x.ply\n", "/x.something"):
            with self.assertRaises(ValueError):
                client.reference_request(name, False, "cm", "100", 4., "/input")
        for units, sizes, tol in [(None, "100", 4.), ("m", "1.3", 4.), ("mm", "100", float("nan"))]:
            with self.assertRaises(ValueError):
                client.reference_request("/project/model.obj", False, units, sizes, tol, "/input")

    def test_mask_requires_a_ply_and_its_own_request(self):
        row = client.reference_request("/a/tray.ply", False, "cm", "100", 4., "/input", ignore_marked=True)
        self.assertTrue(row["ignore_marked"])
        with self.assertRaisesRegex(ValueError, "PLY"):
            client.reference_request("/a/tray.stl", False, "cm", "100", 4., "/input", ignore_marked=True)

    def test_saved_areas_match_the_guide_and_units(self):
        model = self.folder/"wall.obj"
        model.write_bytes(b"first guide")
        selection = dict(schema="sherd-fit/regions-1", guide_sha256=client._digest(model),
                         units="cm", boxes=[[[0., 0., .5], [.75, .3, 1.]]])
        saved = self.folder/"areas.json"
        saved.write_text(json.dumps(selection), encoding="utf8")
        row = client.reference_request(model, True, "cm", "100", 4., "/input", regions=saved)
        self.assertEqual(row["regions"], selection)
        self.assertFalse(row["ignore_marked"])
        other = client.reference_request("/a/drawing.stl", False, "cm", "100", 4., "/input",
                                         regions=selection)
        self.assertEqual(other["regions"], selection)
        with self.assertRaisesRegex(ValueError, "same guide units"):
            client.reference_request(model, True, "mm", "100", 4., "/input", regions=saved)
        model.write_bytes(b"second guide")
        with self.assertRaisesRegex(ValueError, "different guide"):
            client.reference_request(model, True, "cm", "100", 4., "/input", regions=selection)

    def test_map_reuses_original_receipt_but_verifies_its_own_positions(self):
        from types import SimpleNamespace
        p = self.folder/"placements.json"
        piece = dict(id="S001", sha256="f"*64, status="loose", group=None)
        counts = dict(tray=1, groups=0, placed=0, joins=0, loose=1, repeats=0)
        recipe = dict(schema="sherd-fit/tray-1", tray="b"*64, title="Trial", input_units="m",
                      counts=counts, pieces=[piece], groups=[])
        client._write(p, recipe)
        guide = "/project/Guide 1; a drawing.ply"
        with patch.object(client, "_poll_command"), patch.object(client, "ARTIFACTS", self.folder), \
                patch.object(client, "call", return_value=REV), patch.object(client, "remote") as setup, \
                patch.object(client, "_upload") as send, patch.object(client, "_receipt",
                return_value=(RUN, "1234")) as submit, patch.object(client.uuid, "uuid4",
                return_value=SimpleNamespace(hex="0123456789"*3+"01")):
            dest = client.submit("/project/scans", units="m", placements=p, reference=guide,
                                 reference_units="cm", sizes="100", progress=lambda msg: None)
        self.assertEqual(send.call_count, 1)
        self.assertNotIn(guide, submit.call_args.args[0])
        self.assertEqual(json.loads(setup.call_args.args[1])["guide"]["path"], guide)
        saved = json.loads((dest/"job.json").read_text(encoding="utf8"))
        self.assertTrue(saved["mapped"])
        self.assertFalse(saved["rebuild"])
        for name in client.MAP_FILES:
            (dest/name).write_bytes(p.read_bytes() if name == "placements.json" else b"a"*2000)
        metadata = dict(reference=saved["guide"]["file"], count=1, eligible=1, ambiguous=1,
                        scale=1., sha256="a"*64)
        returned = dict(counts=counts, run=RUN, commit=REV, tray=recipe["tray"], units="m",
                        mapped=True, surface_checks=True, mapping=metadata)
        study = dict(schema="sherd-fit/vessel-1", tray=recipe["tray"], preferred=0, tolerance_mm=4.,
                     placements_sha256=client._digest(p), eligible=1, scans={"S001": dict(piece, pose=[1])},
                     trials=[dict(count=1, scale=1., ambiguous_count=1, selected={"S001": 0},
                                  overlap=dict(surface_pairs=0, found=[]))],
                     sections=[dict(id="S001", choice=0, members=["S001"])],
                     reference=dict(file=saved["guide"]["file"], units="cm", sha256="a"*64))
        client._write(dest/"vessel.json", study)
        returned["sha256"] = {f: client._digest(dest/f) for f in client.MAP_FILES if f != "spartan.json"}
        client._verify(dest, client.MAP_FILES, saved, returned)
        saved["guide"]["regions"] = dict(schema="sherd-fit/regions-1", guide_sha256="a"*64,
                                          units="cm", boxes=[[[0., 0., 0.], [.25, .25, 1.]]])
        with self.assertRaisesRegex(RuntimeError, "does not agree"):
            client._verify(dest, client.MAP_FILES, saved, returned)
        saved["guide"]["regions"] = None
        saved["guide"]["ignore_marked"] = True
        with self.assertRaisesRegex(RuntimeError, "does not agree"):
            client._verify(dest, client.MAP_FILES, saved, returned)
        saved["guide"]["ignore_marked"] = False
        returned["surface_checks"] = False
        with self.assertRaisesRegex(RuntimeError, "Missing surface checks"):
            client._verify(dest, client.MAP_FILES, saved, returned)
        returned["surface_checks"] = True
        returned["mapping"]["count"] = 2
        with self.assertRaisesRegex(RuntimeError, "does not agree"):
            client._verify(dest, client.MAP_FILES, saved, returned)

    def test_receipt_paths(self):
        client._write(self.folder/"job.json", dict(run=RUN, job="1; echo invalid"))
        with patch.object(client, "_poll_command") as poll:
            with self.assertRaises(ValueError):
                client.collect(self.folder)
            poll.assert_not_called()


if __name__ == "__main__":
    unittest.main()
