"""Fixture-only tests. Do not inspect or change the host."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
from payload_fixture import run_payload
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

api = run_payload(str(Path(__file__).parents[1] / "roles/pi_reliability/files/demo-report"))
GIB = api["GIB"]
DAY = api["DAY"]
Result = api["Result"]


class Reliability(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        api["init"](self.db)

    def test_dns_preserves_timeout_and_working_control(self):
        sample = dict(dns_status="ok", dns_ms=30, headscale_dns_status="timeout",
                      headscale_dns_ms=4000, tailscale=True)
        row = api["dns"](sample)
        self.assertEqual(row.status, "review")
        self.assertIn("example.com ok 30 ms", row.message)
        self.assertIn("controller.example.org timeout 4000 ms", row.message)
        self.assertIn("client running=True", row.message)
        self.assertEqual(api["dns"]({}).status, "unknown")

    def test_reboot(self):
        check = api["reboot_required"]
        self.assertEqual(check(self.root).status, "ok")
        path = self.root / "reboot-required"
        path.touch()
        self.assertIn("unavailable", check(self.root).message)
        (self.root / "reboot-required.pkgs").write_text("linux\nlibc\n")
        self.assertIn("2 package", check(self.root).message)
        with patch.object(Path, "open", side_effect=PermissionError):
            self.assertEqual(check(self.root).status, "unknown")

    def test_boot_baseline_unknown_and_orderly(self):
        save = api["boot_record"]
        save(self.db, "a", 11, 0)
        self.assertEqual(self.db.execute("SELECT previous,seconds FROM boots").fetchall(),
                         [("baseline", None)])
        save(self.db, "a", 12, 21300000)
        save(self.db, "a", 13, 0)
        save(self.db, "b", 30, 0)
        self.db.execute("UPDATE boots SET stopping=35 WHERE boot='b'")
        save(self.db, "c", 45, 7000000)
        self.assertEqual(self.db.execute("SELECT previous,seconds FROM boots ORDER BY rowid").fetchall(),
                         [("baseline", 21.3), ("unknown", None), ("orderly", 7.0)])

    def test_failures_recover_and_gaps(self):
        for now, last, failed in [(1, 0, True), (300, 1, True), (600, 300, False),
                                  (900, 600, True), (2100, 900, True), (2200, 0, False)]:
            api["transitions"](self.db, {"docker.service"} if failed else set(), now, last)
        rows = self.db.execute("SELECT start,end,outcome FROM failures ORDER BY rowid").fetchall()
        self.assertEqual(rows, [(1, 600, "recovered"), (900, 900, "unknown"), (2100, 2100, "unknown")])

    def test_drift_and_restore(self):
        file = self.root / "fixture"

        def check():
            return api["drift"]({str(file): hashlib.sha256(b"original").hexdigest()})

        self.assertIn("missing", check().message)
        file.write_bytes(b"different")
        self.assertIn("modified", check().message)
        file.write_bytes(b"original")
        self.assertEqual(check().status, "ok")

    def test_sd_missing_intervals_and_reset(self):
        check = api["writes"]
        self.assertEqual(check(3 * GIB, DAY - 60, 2).status, "review")
        self.assertEqual(check(GIB, DAY - 60, 2).status, "ok")
        self.assertEqual(check(0, 60, 2).status, "unknown")
        self.assertEqual(check(-1, DAY, 2).status, "unknown")
        history = run_payload(str(Path(__file__).parents[1] / "roles/pi_schedule/files/demo-history"))
        from types import SimpleNamespace
        sample = dict(boot="a", cpu_ticks=1, idle_ticks=0, wifi_discards=0,
                      wlan_rx=1, wlan_tx=1, eth_rx=1, eth_tx=1)
        first = SimpleNamespace(**sample, ts=60, sd_written_bytes=2000)
        second = SimpleNamespace(**sample, ts=120, sd_written_bytes=0)
        self.assertIsNone(history["rates"](first, second)["sd_interval_bytes"])

    def test_forecast(self):
        points = [(0, 12 * GIB), (DAY, 11 * GIB), (2 * DAY, 10 * GIB)]
        self.assertEqual(api["forecast"](points).status, "review")
        self.assertIn("2.0 days to", api["forecast"](points).message)
        self.assertEqual(api["forecast"](points[:2]).status, "unknown")
        self.assertEqual(api["forecast"](points + [(5 * DAY, 10 * GIB)]).status, "unknown")
        self.assertEqual(api["forecast"]([(t, 10 * GIB) for t, unused_size in points]).status, "ok")

    def test_growth_metadata_only(self):
        file = self.root / "large"
        with file.open("wb") as f:
            f.truncate(20 * 1024**2)
        hidden = self.root / "excluded"
        hidden.mkdir()
        with (hidden / "other").open("wb") as f:
            f.truncate(GIB)
        (self.root / "link").symlink_to(hidden / "other")
        with patch.object(Path, "is_mount", lambda path: path == hidden):
            before, ok = api["scan"]([self.root])
            self.assertTrue(ok)
            self.assertEqual(list(before.values()), [20 * 1024**2])
            self.assertEqual(api["growth"](before, before, ok).status, "ok")
            with file.open("wb") as f:
                f.truncate(100 * 1024**2)
            after, ok = api["scan"]([self.root])
            self.assertEqual(api["growth"](before, after, ok).status, "review")
            self.assertFalse(api["scan"]([self.root], limit=1)[1])

    def test_journal_dropin(self):
        config = (Path(__file__).parents[1] / "roles/pi_reliability/files/journal.conf").read_text()
        with patch.dict(api["journal_limits"].__globals__, command=lambda *args: config):
            self.assertEqual(api["journal_limits"]().status, "ok")
            config += "RuntimeMaxUse=0\n"
            self.assertEqual(api["journal_limits"]().status, "review")

    def test_inodes(self):
        self.assertEqual(api["inode_status"](0, 0).status, "unknown")
        self.assertEqual(api["inode_status"](0, 100).status, "review")
        self.assertEqual(api["inode_status"](15, 100).status, "ok")

    def test_summary_freshness_and_exit(self):
        report = self.root / "R12.json"
        globals_ = api["maintenance"].__globals__
        with patch.dict(globals_, MAINTENANCE=self.root), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            def status(now):
                return api["checked"]("R12", api["maintenance"], "R12", now)
            self.assertEqual(status(1).status, "unknown")
            report.write_text(json.dumps({"status": "ok", "ts": 1}))
            self.assertEqual(api["show"]({"R12": status(5)}), 0)
            self.assertEqual(status(11 * DAY).status, "stale")
            report.write_text(json.dumps({"status": "failed", "ts": 2}))
            self.assertEqual(api["show"]({"R12": status(5)}), 1)

    def test_rollup_keeps_one_row_per_utc_day(self):
        config = self.root / "config.json"
        config.write_text(json.dumps(dict(files={}, sd_daily_gib=2)))
        day = 50 * DAY
        source = self.root / "history.sqlite3"
        with contextlib.closing(sqlite3.connect(source)) as history:
            with history:
                history.execute("CREATE TABLE readings(ts INTEGER PRIMARY KEY, data TEXT)")
                history.execute("INSERT INTO readings VALUES(?,?)", (day - DAY, '{"free_bytes":409600}'))
        data = {"last_ts": day, "sd_written_bytes": GIB, "sd_observed_seconds": DAY - 60,
                "samples": 1440, "speed": {"status": "ok"}, "classifications": {
                    "reachable": 1440, "local_suspected": 0, "upstream_suspected": 0,
                    "resolver_suspected": 0, "ambiguous": 0},
                "loss": {key: {"sent": 1440, "lost": 0} for key in ("gateway", "internet")}}
        with patch.dict(api["collect"].__globals__, CONFIG=config, HISTORY=source,
                        next_runs=lambda: {"reliability": (day + DAY, 0)},
                        speed_progress=lambda *args: Result("ok", "speed"),
                        command=lambda *args: json.dumps(data), scan=lambda: ({}, True)), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(api["collect"](self.db, day), 0)
            self.assertEqual(api["collect"](self.db, day + 120), 0)
            self.assertEqual(self.db.execute("SELECT ts FROM daily").fetchall(), [(day + 120,)])

    def test_coverage_and_mature_gaps(self):
        writes = api["writes"]
        self.assertEqual(writes(1, 7200, 2, 100, 7300).status, "learning")
        self.assertEqual(writes(1, 7200, 2, 100, DAY + 100).status, "unavailable")
        self.assertEqual(writes(3 * GIB, 7200, 2, 100, 7300).status, "review")
        self.assertEqual(writes(1, 77760, 2, 100, 77860).status, "ok")

    def test_reports_only_numeric_evidence(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = api["show"]({"R7": Result("learning", "private", {"observed": 4}),
                              "R10": Result("pending", "private")}, True)
        self.assertEqual(rc, 0)
        self.assertNotIn("private", out.getvalue())
        self.assertEqual(json.loads(out.getvalue())["R7"]["evidence"]["observed"], 4)

    def test_earliest_forecast_obeys_span(self):
        first = DAY // 2
        due = DAY + 8 * 3600
        with patch.dict(api["trend"].__globals__, absolute_points=lambda *_: [(first, 10 * GIB)]):
            row = api["trend"](self.db, first, due)
            self.assertEqual(row.status, "learning")
            self.assertEqual(row.evidence["earliest_ts"], due + 2 * DAY)
        with patch.dict(api["trend"].__globals__,
                        absolute_points=lambda *_: [(first, 10 * GIB), (first + 3 * DAY, 9 * GIB)]):
            self.assertEqual(api["trend"](self.db, first + 3 * DAY, due + 3 * DAY).status, "unavailable")

    def test_growth_needs_distinct_valid_days(self):
        now = 4 * DAY
        for day in (4, 5):
            self.db.execute("INSERT INTO daily(day,files) VALUES(?,?)", (day, "{}"))
            row = api["growth_progress"](self.db, day * DAY, (day + 1) * DAY)
            self.assertEqual(row.status, "learning" if day == 4 else "ok")
        self.db.execute("UPDATE daily SET files='null' WHERE day=5")
        self.assertEqual(api["growth_progress"](self.db, now + DAY, now + 2 * DAY).status, "unavailable")

    def test_two_speed_days_not_two_tests(self):
        data = dict(status="insufficient_history", latest={"ts": 10 * DAY}, baseline_days=0)
        for date in ("1970-01-10T080000", "1970-01-11T090000", "1970-01-11T080000"):
            (self.root / (date + ".000000Z.json")).touch()
        with patch.dict(api["speed_progress"].__globals__, SPEED_DIR=self.root):
            row = api["speed_progress"](data, 10 * DAY, 11 * DAY)
        self.assertEqual(row.status, "learning")
        self.assertEqual(row.evidence["observed"], 2)
        self.assertEqual(row.evidence["earliest_ts"], 17 * DAY)
        self.assertEqual(api["speed_progress"]({"status": "invalid"}, 10 * DAY, None).status, "failed")

    def test_first_run_preflight_cannot_hide_failure(self):
        (self.root / "baseline-R11.json").write_text(json.dumps(
            dict(ts=5, status="baseline", details={"archives": 0})))
        timer = {"apt-cache": (50, 0)}
        with patch.dict(api["maintenance"].__globals__, MAINTENANCE=self.root):
            row = api["maintenance"]("R11", 10, timer)
            self.assertEqual(row.status, "pending")
            self.assertEqual(row.evidence["archives"], 0)
            self.assertEqual(api["maintenance"]("R11", 10, {}).status, "unavailable")
            (self.root / "R11.json").write_text(json.dumps(dict(ts=8, status="failed")))
            self.assertEqual(api["maintenance"]("R11", 10, timer).status, "failed")

    def test_network_reacts_to_loss_even_with_reply(self):
        counts = dict(reachable=3, local_suspected=0, upstream_suspected=0,
                      resolver_suspected=0, ambiguous=0)
        row = dict(samples=3, classifications=counts, loss={
            key: dict(lost=0, sent=6) for key in ("gateway", "internet")})
        self.assertEqual(api["network"](row).status, "ok")
        row["loss"]["gateway"]["lost"] = 1
        self.assertEqual(api["network"](row).status, "review")
