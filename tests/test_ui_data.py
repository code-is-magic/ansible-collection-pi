"""Offline dashboard fixtures using the deployed history calculations."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import runpy
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace


ROLES = Path(__file__).resolve().parents[1] / "roles"
ui = runpy.run_path(str(ROLES / "pi_ui/files/demo-ui-data"))
history = runpy.run_path(str(ROLES / "pi_schedule/files/demo-history"))
globals_ = ui["snapshot"].__globals__


class Dashboard(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        history["init"](self.db)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_full_day_and_bound(self):
        rows = []
        for idx in range(1441):
            reading = history["Reading"](idx * 60, "private-boot-id", "wlan0", 2, 10, True, True,
                                         45, 0, idx * 100, idx * 60, 4000, 0, 45000, idx * 10,
                                         0, idx * 6000, 0, 0, 0, 0, gateway_probes=(2, None),
                                         internet_probes=(9, 10), dns_status="ok", headscale_dns_status="timeout")
            rows.append((reading.ts, json.dumps(vars(reading))))
        self.db.executemany("INSERT INTO readings VALUES (?,?)", rows)
        series, summary = ui["readings"](self.db, 86400, history)
        self.assertEqual(summary["samples"], 1440)
        self.assertEqual(summary["lookup_failures"], 1440)
        self.assertEqual(summary["last_lookup_failure_ts"], 86400)
        self.assertEqual(summary["last_issue_ts"], 86400)
        self.assertEqual(len(series), 241)
        self.assertEqual(summary["loss"]["gateway"]["pct"], 50)
        self.assertEqual(summary["latency"]["internet"]["p95_ms"], 10)
        self.assertEqual(series[-1]["ts"], 86400)
        self.assertEqual(series[-1]["cpu_busy_pct"], 40)
        self.assertEqual(series[-1]["wlan_rx_kbps"], 0.8)
        self.assertIsNone(series[0]["cpu_busy_pct"])
        encoded = json.dumps(series)
        self.assertNotIn("private-boot-id", encoded)
        self.assertLess(len(encoded), 200 * 1024)

    def test_events_and_report_exclude_details(self):
        self.db.execute("INSERT INTO events VALUES(NULL, 'default route', 15, 15, 'private-name')")
        self.db.execute("INSERT INTO events VALUES(NULL, 'private-name', 15, 15, 'open')")
        self.assertEqual(ui["events"](self.db),
                         [dict(kind="default route", start=15, end=15, result="changed")])
        raw = {"R4": {"status": "review", "message": "private-name"},
               "R999": {"status": "ok", "message": "private-name"},
               "R7": {"status": "learning", "evidence": {"observed": 9, "required": 20,
                                                         "budget_gib": "private-name", "extra": 77}},
               "R10": {"status": "pending", "evidence": {"earliest_ts": 10}},
               "R8": {"status": "private-name"}}
        with patch("subprocess.run", return_value=SimpleNamespace(returncode=1, stdout=json.dumps(raw))):
            rows = {r["id"]: r for r in ui["report"]()}
        self.assertNotIn("private-name", json.dumps(rows))
        self.assertNotIn("R999", rows)
        self.assertEqual(rows["R7"]["evidence"], dict(observed=9, required=20))
        self.assertEqual(rows["R8"]["status"], "unavailable")
        self.assertEqual(rows["R4"]["status"], "review")
        self.assertEqual(rows["R10"]["status"], "pending")

    def test_no_follow_and_file_limit(self):
        file = self.folder / "item"
        file.write_bytes(bytes(65537))
        with self.assertRaises(ValueError):
            ui["small"](file)
        link = self.folder / "link"
        link.symlink_to(file)
        with self.assertRaises(OSError):
            ui["small"](link)

    def test_missing_sources_stay_visible(self):
        with patch.dict(globals_, LIB=self.folder, history_api=lambda: history, timers=lambda: [],
                        system_info=lambda: {}, report=lambda: [], manager=lambda: {},
                        versions=lambda: {}, release=lambda: None, client_metrics=lambda: {}), redirect_stderr(io.StringIO()):
            result = ui["snapshot"](1800)
        self.assertEqual(result["history"], [])
        self.assertIsNone(result["latest"])
        self.assertEqual(result["summary"]["samples"], 0)
        self.assertIsNone(result["health"]["ok"])
        self.assertEqual(set(result["errors"]), {"history", "health", "speed"})
        self.assertFalse((self.folder / "demo-history/history.sqlite3").exists())

    def test_timer_units_microseconds(self):
        result = SimpleNamespace(stdout=json.dumps([
            dict(unit="demo-speedtest.timer", last=0, next=5000000),
            dict(unit="demo-private.timer", last=0, next=9000000)]))
        with patch("subprocess.run", return_value=result):
            rows = ui["timers"]()
        self.assertNotIn("private", json.dumps(rows))
        self.assertIn(dict(name="speedtest", active=True, last=None, next=5), rows)
        self.assertIn(dict(name="history", active=False, last=None, next=None), rows)

    def test_daily_pin_audit_and_structured_report_integration(self):
        report = runpy.run_path(str(ROLES / "pi_reliability/files/demo-report"))
        timers = SimpleNamespace(stdout=json.dumps([dict(
            unit="demo-control-pin.timer", last=1000000, next=60000000)]))
        with patch("subprocess.run", return_value=timers):
            self.assertIn(dict(name="control-pin", active=True, last=1, next=60), ui["timers"]())
        audit = self.folder / "demo-control-pin/status.json"
        audit.parent.mkdir()
        audit.write_text(json.dumps({"status": "mismatch", "ts": 123, "unsafe": "private-name"}))
        sample = dict(ts=125, dns_status="ok", dns_ms=2, headscale_dns_status="ok", headscale_dns_ms=1,
                      headscale_hosts_override=True, headscale_resolver_status="timeout", tailscale=True)
        with patch.dict(report["dns"].__globals__, PIN=audit):
            results = {"R1": report["dns"](sample)}
        output = io.StringIO()
        with redirect_stdout(output):
            code = report["show"](results, as_json=True)
        with patch.dict(globals_, LIB=self.folder), patch("subprocess.run",
                                                          return_value=SimpleNamespace(returncode=code, stdout=output.getvalue())):
            row = next(r for r in ui["report"]() if r["id"] == "R1")
        self.assertEqual(row["status"], "review")
        self.assertEqual(row["evidence"], dict(ts=125, local_override=1, resolver_ok=0,
                                               pin_status="mismatch", pin_ts=123))
        self.assertNotIn("private-name", json.dumps(row))

    def test_live_schedule_format_and_state(self):
        row = dict(active=True)
        ui["schedule"](row, {"TimersCalendar": "{ OnCalendar=Sun *-*-* 04:30:00 ; next_elapse=... }",
                             "RandomizedDelayUSec": "15min", "Persistent": "yes", "ActiveState": "inactive"})
        self.assertEqual(row, dict(active=False, calendar="Sun *-*-* 04:30:00", jitter_s=900, catch_up=True))
        self.assertEqual(ui["service_state"]({})[0]["state"], "unknown")

    def test_freshness_unknown_stale_future(self):
        for stamp, state in ((None, "missing"), (0, "missing"), (5, "stale"), (1000, "ok"), (2000, "future")):
            self.assertEqual(ui["freshness"](stamp, 1000, 900)["status"], state)

    def test_no_identifiers_in_telemetry(self):
        with patch.dict(globals_, small=lambda path: """demo_pi_client_metrics_timestamp_seconds 100
tailscaled_inbound_bytes_total 1536
tailscaled_health_messages 1
tailscaled_home_derp_region_id 99
tailscaled_outbound_packets_total{peer="private"} 500
"""):
            values = ui["client_metrics"]()
            self.assertEqual(values["inbound_bytes_total"], 1536)
            self.assertIsNone(values["outbound_packets_total"])
            self.assertNotIn("private", json.dumps(values))
            self.assertNotIn("region", json.dumps(values))
