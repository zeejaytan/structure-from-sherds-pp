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
