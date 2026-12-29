from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).parents[1] / "roles/pi_publisher/files/demo-publish-speed"
publish = runpy.run_path(str(SCRIPT))["publish"]
NOW = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)


class Publisher(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.src, self.dest = base / "source", base / "published"
        self.src.mkdir()
        self.dest.mkdir()
        self.out = self.dest / "latest.json"
        self.enterContext(patch.dict(publish.__globals__, SOURCE=self.src, OUTPUT=self.dest))
        self.errors = self.enterContext(redirect_stderr(io.StringIO()))

    def result(self, age=0, **fields):
        stamp = NOW - timedelta(hours=age)
        data = dict(provider="speed.cloudflare.com", completed_at=stamp.isoformat(),
                    latency_ms=0, upload_mbps=20.2, download_mbps=92, private="nevercopy")
        data.update(fields)
        file = self.src / stamp.strftime("%Y-%m-%dT%H%M%S.%fZ.json")
        file.write_text(json.dumps(data))
        return file

    def test_seed_newest_valid_and_unchanged(self):
        self.result(4)
        expected = self.result(2)
        self.result(1, upload_mbps=-1)
        self.result(-1)
        self.assertEqual(publish(NOW), "published")
        meta = self.out.stat()
        data = json.loads(self.out.read_text())
        self.assertEqual(set(data), {"completed_at", "latency_ms", "upload_mbps", "download_mbps"})
        self.assertEqual(data["completed_at"], json.loads(expected.read_text())["completed_at"])
        self.assertEqual(meta.st_mode & 0o777, 0o644)
        expected.unlink()
        self.assertEqual(publish(NOW), "unchanged")
        self.assertEqual(meta.st_ino, self.out.stat().st_ino)
        self.assertNotIn("nevercopy", self.errors.getvalue())

    def test_invalid_metrics_and_time(self):
        for value in [float("nan"), float("inf"), -1, "3", True, None]:
            self.result(latency_ms=value)
            with self.assertRaises(ValueError):
                publish(NOW)
        for value in ["bad", "2026-12-28T15:00:00", "2026-12-28T16:00:00+01:00",
                      "2026-12-27T15:00:00Z"]:
            self.result(completed_at=value)
            with self.assertRaises(ValueError):
                publish(NOW)
        file = self.result()
        file.write_text(file.read_text().replace("{", '{"latency_ms":42,'))
        with self.assertRaises(ValueError):
            publish(NOW)
        self.assertFalse(self.out.exists())

    def test_atomic_replace_and_failure(self):
        first = self.result(1)
        publish(NOW)
        initial = self.out.read_bytes()
        first.unlink()
        with self.assertRaises(ValueError):
            publish(NOW)
        self.result()
        with patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
            publish(NOW)
        self.assertEqual(self.out.read_bytes(), initial)
        self.assertEqual(list(self.dest.iterdir()), [self.out])
        with self.out.open("rb") as previous:
            publish(NOW)
            self.assertEqual(previous.read(), initial)
            self.assertNotEqual(self.out.read_bytes(), initial)

    def test_reject_links_fifo_oversize_and_arguments(self):
        file = self.result()
        original = file.rename(self.src / "other.json")
        file.symlink_to(original)
        with self.assertRaises(ValueError):
            publish(NOW)
        file.unlink()
        os.mkfifo(file)
        with self.assertRaises(ValueError):
            publish(NOW)
        file.unlink()
        file.write_bytes(bytes(65537))
        with self.assertRaises(ValueError):
            publish(NOW)
        self.result()
        self.out.symlink_to(original)
        with self.assertRaises(OSError):
            publish(NOW)
        self.assertTrue(self.out.is_symlink())
        alias = self.src.parent / "alias"
        alias.symlink_to(self.dest)
        with patch.dict(publish.__globals__, OUTPUT=alias), self.assertRaises(OSError):
            publish(NOW)
        with patch("sys.argv", ["publisher", "arbitrary"]), self.assertRaises(SystemExit):
            runpy.run_path(str(SCRIPT), run_name="__main__")
