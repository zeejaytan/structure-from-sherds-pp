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

    def test_receipt_paths(self):
        client._write(self.folder/"job.json", dict(run=RUN, job="1; echo invalid"))
        with patch.object(client, "_poll_command") as poll:
            with self.assertRaises(ValueError):
                client.collect(self.folder)
            poll.assert_not_called()


if __name__ == "__main__":
    unittest.main()
