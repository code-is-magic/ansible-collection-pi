"""Use deterministic PID 1 metadata, timer slots and disposable filesystem fixtures."""
from datetime import datetime, timezone
import json
from pathlib import Path
from payload_fixture import run_payload
import tempfile
import unittest
from unittest.mock import patch

PROGRAM = Path(__file__).parents[1] / "roles/pi_telemetry/files/demo-telemetry"
api = run_payload(str(PROGRAM))
scope = api["job"].__globals__
Run = api["Run"]


def stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%a %Y-%m-%d %H:%M:%S UTC")


def timer(**fields):
    return dict({"LoadState": "loaded", "ActiveState": "active", "ActiveEnterTimestamp": stamp(5),
                 "Persistent": "no", "TimersCalendar": "{ OnCalendar=*-*-* *:*:00 ; next_elapse=... }",
                 "AccuracyUSec": "1s", "LastTriggerUSec": stamp(180),
                 "RandomizedDelayUSec": "0", "NextElapseUSecRealtime": stamp(240)}, **fields)


class Telemetry(unittest.TestCase):
    def test_skipped_minute_survives_recovery(self):
        units = {"demo-history.timer": timer(), "demo-history.service": {}}
        runs = {"history": [Run(60, 65), Run(180, 185)]}
        with patch.dict(scope, manager=lambda _: units, executions=lambda *_: runs,
                        deadlines=lambda *_: [60, 120, 180]):
            data = api["observe"](["history"], {}, 190)
            self.assertEqual(data["jobs"][0]["state"], "ok")
            self.assertEqual(data["jobs"][0]["last_success"], 185)
            self.assertEqual(data["events"], [dict(name="history", state="missed", due=120, finish=None)])
            with patch.dict(scope, deadlines=lambda *_: [180]):
                later = api["observe"](["history"], data, 200)
                self.assertEqual(later["events"], data["events"])

    def test_late_daily_and_jitter(self):
        for delay, state in (("0", "late"), ("15min", "ok")):
            with patch.dict(scope, deadlines=lambda *_: [60]):
                row, unused_history = api["job"]("snapshot", timer(RandomizedDelayUSec=delay),
                                                 {}, [Run(180, 190)], {}, 200, 5)
            self.assertEqual(row["state"], state)

    def test_completion_vs_trigger(self):
        classify = api["classify"]
        for runs, expected in (([], "unknown"), ([Run(100, None)], "running"),
                               ([Run(100, 121, True)], "failed"), ([Run(100, 121)], "ok")):
            self.assertEqual(classify(100, 201, runs, 200, 6, 1, False, 100)[0], expected)
        self.assertEqual(classify(100, 201, [Run(160, 165)], 200, 6, 150, True, 160)[0], "catch_up")
        self.assertEqual(classify(100, 201, [Run(100, 105)], 200, 6, 1, False, None)[0], "unknown")
        self.assertEqual(classify(100, 101, [], 100, 6, 1, False, 1)[0], "pending")
        self.assertEqual(classify(100, 201, [Run(60, 160)], 200, 6, 1, False, 60)[0], "unknown")

    def test_initial_disabled_overdue_and_unobserved(self):
        with patch.dict(scope, deadlines=lambda *_: []):
            for item, state in ((timer(ActiveState="inactive"), "disabled"),
                                (timer(LastTriggerUSec=""), "pending"),
                                (timer(NextElapseUSecRealtime=stamp(10)), "unknown"),
                                (timer(ActiveState="failed"), "failed")):
                row, unused_history = api["job"]("health", item, {}, [], {}, 200, 10)
                self.assertEqual(row["state"], state)
            with patch.dict(scope, manager=lambda _: {"demo-health.timer": timer(),
                                                      "demo-health.service": {}},
                            executions=lambda *_: {"health": []}):
                data = api["observe"](["health"], dict(ts=10), 3600)
                self.assertEqual(data["events"][0]["state"], "unknown")

    def test_journal_metadata(self):
        entries = [{"UNIT": "demo-history.service", "MESSAGE_ID": api[kind],
                    "__REALTIME_TIMESTAMP": str(t * 1000000)} for t, kind in
                   ((10, "START"), (12, "SUCCESS"), (70, "START"), (74, "FAILURE"))]
        with patch.dict(scope, run=lambda *_: "\n".join(map(json.dumps, entries))):
            runs = api["executions"](["history"], 1)
            self.assertEqual(runs["history"], [Run(10, 12), Run(70, 74, True)])

    def test_dublin_dst_and_calendar_boundaries(self):
        first = api["timestamp"]("Sun 2026-10-25 01:30:00 IST")
        second = api["timestamp"]("Sun 2026-10-25 01:30:00 GMT")
        self.assertEqual(second - first, 3600)
        output = """  Next elapse: Sun 2026-10-25 01:30:00 IST
      (in UTC): Sun 2026-10-25 00:30:00 UTC
  Iteration #2: Sun 2026-10-25 01:30:00 GMT"""
        with patch.dict(scope, run=lambda *_: output):
            self.assertEqual(api["deadlines"]("calendar", first - 1, first + 10), [first])

    def test_allocated_without_contents_duplicate_links_or_mounts(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td).resolve()
            root = base / "root"
            root.mkdir()
            file = root / "one"
            file.write_bytes(bytes(8192))
            (root / "copy").hardlink_to(file)
            (root / "symlink").symlink_to(file)
            mount = root / "nested"
            mount.mkdir()
            (mount / "other").write_bytes(bytes(4096))
            sizes = api["allocated"]({"history": [str(root)]}, {str(mount)})
            self.assertEqual(sizes["history_bytes"], (file.stat().st_blocks + root.stat().st_blocks) * 512)
            self.assertIsNone(api["allocated"]({"history": [str(root)]}, set(), limit=1)["history_bytes"])

    def test_docker_reference_is_not_subtracted(self):
        with patch.dict(scope, run=lambda *_args, **_kw: "Images 1.932GB\nContainers 200MB",
                        allocated=lambda *_: {"snapshots_bytes": 100}, mount_points=set):
            result = api["storage"](100)
            self.assertEqual(result["images_bytes"], 1932000000)
            self.assertEqual(result["other_bytes"], result["root_used_bytes"] - 100)
