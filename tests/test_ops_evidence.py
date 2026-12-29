"""Synthetic-only checks for low-space, SQLite damage and voltage transitions."""
from contextlib import closing, redirect_stderr
import io
import json
from pathlib import Path
import runpy
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ROLES = ROOT / "roles"
api = runpy.run_path(str(ROLES / "pi_ops_evidence/files/demo-ops"))
scope = api["main"].__globals__
V = api["Voltage"]
GIB = api["GIB"]
DAY = api["DAY"]


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.dict(scope, STATE=self.root, RUN=self.root))
        self.log = self.enterContext(redirect_stderr(io.StringIO()))

    def test_defer_each_job_then_resume(self):
        fs = SimpleNamespace(f_frsize=1, f_blocks=60 * GIB, f_bavail=8 * GIB)
        with patch.object(api["os"], "statvfs", return_value=fs):
            for job in ("speedtest", "trends", "restore"):
                self.assertEqual(api["guard"](job, 100), 1)
                self.assertTrue(api["previous"](self.root / (job + ".json"))["deferred"])
                self.assertIn(job, self.log.getvalue())
            self.assertEqual(api["guard"](None, 101), 0)
            fs.f_bavail += 1
            for job in ("speedtest", "trends", "restore"):
                self.assertEqual(api["guard"](job, 102), 0)
                evidence = api["previous"](self.root / (job + ".json"))
                self.assertFalse(evidence["deferred"])
                self.assertEqual(evidence["last_deferred_ts"], 100)
            fs.f_blocks = 100 * GIB
            self.assertTrue(api["space"](103)["defer"])

    def test_optional_only_no_publish_on_deferral(self):
        files = ROLES / "pi_ops_evidence/files"
        for job in ("trends", "speedtest"):
            guard = (files / f"demo-{job}.service.d/space.conf").read_text()
            self.assertIn("ExecCondition=", guard)
            self.assertNotIn("ExecStartPost", guard)
        self.assertFalse((files / "demo-snapshot.service.d").exists())
        maintenance = runpy.run_path(str(ROLES / "pi_maintenance/files/demo-maintenance"))
        fn = maintenance["restore_locked"]
        with patch.dict(fn.__globals__, SPACE_GUARD=self.root), patch("subprocess.run") as run:
            run.return_value.returncode = 1
            state, info = fn(False, 9)
            self.assertEqual(state, "skipped")
            self.assertIn("S10", info["reason"])
            run.assert_called_once()
            run.return_value.returncode = 255
            with self.assertRaises(maintenance["Problem"]):
                fn(False, 9)

    def test_skipped_speed_does_not_claim_success(self):
        telemetry = runpy.run_path(str(ROLES / "pi_telemetry/files/demo-telemetry"))
        job = telemetry["job"]
        timer = dict(LoadState="loaded", ActiveState="active",
                     LastTriggerUSec="Thu 1970-01-01 00:01:40 UTC", RandomizedDelayUSec="0",
                     AccuracyUSec="1s", TimersCalendar="{ OnCalendar=*-*-* 08:00:00 ; }")
        guard = self.root / "speedtest.json"
        guard.write_text(json.dumps(dict(ts=101, deferred=True)))
        with patch.dict(job.__globals__, SPEED_GUARD=guard, deadlines=lambda *_: [100]):
            record, events = job("speedtest", timer, {}, [telemetry["Run"](100, 101)],
                                 {"last_success": 50}, 110, 0)
            self.assertEqual(record["last_success"], 50)
            self.assertEqual(record["state"], "deferred")
            self.assertEqual(events[0]["state"], "deferred")

    def test_integrity_retains_evidence_and_handles_missing_db(self):
        good = self.root / "good.db"
        damaged = self.root / "bad.db"
        with closing(sqlite3.connect(good)) as db:
            db.execute("CREATE TABLE observation(x INTEGER)")
        damaged.write_bytes(b"damaged SQLite fixture")
        before = {p: p.read_bytes() for p in (good, damaged)}
        with patch.dict(scope, DATABASES={"history": good, "trends": damaged, "containers": self.root / "missing"}):
            api["integrity"](100)
            path = self.root / "integrity.json"
            row = json.loads(path.read_text())
            self.assertEqual(row["databases"], {"history": "ok", "trends": "failed", "containers": "unknown"})
            self.assertEqual(before, {p: p.read_bytes() for p in before})
            self.assertFalse((self.root / "missing").exists())
            api["integrity"](1000)
            self.assertEqual(json.loads(path.read_text()), row)
            damaged.write_bytes(good.read_bytes())
            api["integrity"](100 + DAY)
            row = json.loads(path.read_text())
            self.assertEqual(row["databases"]["trends"], "ok")
            self.assertEqual(row["last_failure"], {"trends": 100})

    def test_busy_and_symlink(self):
        db = self.root / "data"
        db.write_bytes(b"fixture")
        (self.root / "data-journal").touch()
        self.assertEqual(api["quick_check"](db), "busy")
        link = self.root / "alias"
        link.symlink_to(db)
        self.assertEqual(api["quick_check"](link), "unknown")

    def test_sticky_and_edges(self):
        rows = [V(i * 60, "a", value) for i, value in enumerate(
            [0, 0x10001, 0x10001, 0x10000, 0x10000, 0x10001], 1)]
        first = api["count"]({}, rows[:5], 300)
        self.assertEqual(first["incidents"], 1)
        second = api["count"](first, rows, 360)
        self.assertEqual(second["incidents"], 2)
        self.assertEqual(second["incidents_24h"], 2)
        self.assertTrue(second["latched"])
        self.assertFalse(second["uncertain"])
        later = api["count"](second, [V(400, "b", 1)], DAY + 500)
        self.assertEqual(later["boots"], 2)
        self.assertEqual(later["incidents"], 2)
        self.assertEqual(later["incidents_24h"], 0)
        self.assertTrue(later["uncertain"])

    def test_latched_only_not_counted_as_new_incident(self):
        state = api["count"]({}, [V(10, "a", 0x10000), V(70, "a", 0x10000)], 100)
        self.assertEqual(state["incidents"], 0)
        self.assertTrue(state["uncertain"])
        self.assertTrue(state["latched"])
        self.assertFalse(state["active"])
        with self.assertRaises(ValueError):
            api["count"](state, [], 60)
