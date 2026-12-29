from datetime import datetime, timezone
import json
import subprocess
import tempfile
from unittest.mock import Mock, patch
from dataclasses import asdict, replace
from pathlib import Path
from payload_fixture import run_payload
import sqlite3
import unittest

h = run_payload(str(Path(__file__).parents[1] / 'roles/pi_schedule/files/demo-history'))
base = h['Reading'](100, 'a', 'wlan0', 1, 7, True, True, 42, 0, 100, 60, 500, 0,
                    1000, 100, 0, 100, 500, 0, 0, 1)


class History(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        h['init'](self.db)
        self.addCleanup(self.db.close)

    def add(self, ts, **kwargs):
        h['record'](self.db, replace(base, ts=ts, **kwargs))

    def events(self):
        return self.db.execute('select kind,start,end,result from events order by id').fetchall()

    def test_outage(self):
        self.add(100)
        self.add(160, internet_ms=None)
        self.add(220, internet_ms=None, dns=False)
        self.add(280)
        self.assertEqual(self.events(), [('internet', 160, 280, 'recovered'),
                                         ('dns', 220, 280, 'recovered')])

    def test_gap(self):
        self.add(100, gateway_ms=None)
        self.add(360)
        self.add(420, boot='b')
        self.assertEqual(self.events(), [('gateway', 100, 100, 'unknown recovery'),
                                         ('monitor gap', 100, 360, 'unobserved'),
                                         ('reboot', 360, 420, 'unobserved')])

    def test_retention(self):
        self.add(100, dns=False)
        self.add(160)
        self.add(400 * 86400)
        self.assertEqual(len(self.events()), 1)
        self.assertEqual(self.db.execute('select count(*) from readings').fetchone()[0], 1)

    def test_rates(self):
        r = replace(base, ts=160, wlan_rx=6100, wlan_tx=0, cpu_ticks=200, idle_ticks=120)
        values = h['rates'](base, r)
        self.assertEqual(values['wlan_rx_kbps'], 0.8)
        self.assertNotIn('wlan_tx_kbps', values)
        self.assertEqual(values['cpu_busy_pct'], 40)
        self.assertEqual(h['rates'](base, replace(r, boot='b')), {})


class Network(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        h["init"](self.db)
        self.addCleanup(self.db.close)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.speed_dir = Path(directory.name)
        self.scope = h["network"].__globals__

    def add(self, ts, gateway=None, **fields):
        h["record"](self.db, replace(base, ts=ts, **fields), gateway)

    def summary(self, now=1200):
        return h["summary"](self.db, 1, now, self.speed_dir)

    def test_probes(self):
        with patch.dict(self.scope, run=Mock(side_effect=[
            "time=5.5 ms\ntime=7.5 ms\n", "", "time=22.0 ms", "ok", "ok", "",
            '{"BackendState":"Running"}', '[{"ifname":"eth0","flags":["UP","LOWER_UP"]}]',
        ])):
            obs = h["network"](h["Route"]("wlan0", "192.0.2.1", 20))
        self.assertEqual(obs["gateway_probes"], (5.5, 7.5))
        self.assertEqual(obs["internet_probes"], (None, None))
        self.assertEqual(obs["internet_ms"], 22.0)
        self.assertTrue(obs["eth_carrier"])
        self.add(100, **obs)
        info = self.summary()
        self.assertEqual(info["loss"]["internet"], dict(sent=2, lost=2, pct=100))
        self.assertEqual(info["latency"]["fallback"]["p50_ms"], 22)
        self.assertIsNone(info["latency"]["internet"]["p50_ms"])
        self.assertEqual(info["jitter"]["gateway"]["p50_ms"], 2)
        self.assertIsNone(info["jitter"]["internet"]["p50_ms"])
        with patch.dict(self.scope, run=Mock(return_value=None)):
            self.assertEqual(h["probe"]("192.0.2.1"), ())

    def test_dns(self):
        timeout = subprocess.TimeoutExpired("getent", 4)
        for outcomes, expected in [([timeout, timeout], "timeout"), (["", ""], "error"),
                                   ([timeout, "ok"], "ok"), (["ok"], "ok")]:
            with patch.dict(self.scope, run=Mock(side_effect=outcomes)), \
                    patch("time.monotonic", side_effect=[10, 18]):
                self.assertEqual(h["resolve"]("example.com"), (expected, 8000))
        self.add(100, dns=False, dns_ms=8000, dns_status="timeout",
                 headscale_dns=True, headscale_dns_ms=2, headscale_dns_status="ok")
        info = self.summary()
        self.assertEqual(info["latency"]["dns"]["count"], 0)
        self.assertEqual(info["latency"]["headscale_dns"]["p95_ms"], 2)

    def test_windows_and_legacy(self):
        self.assertEqual(self.summary()["samples"], 0)
        legacy = dict(list(asdict(base).items())[:21])
        self.db.execute("INSERT INTO readings VALUES(?,?)", (100, json.dumps(legacy)))
        self.assertIsNone(self.summary()["loss"]["internet"]["pct"])
        for i in range(1, 11):
            self.add(100 + 60 * i, internet_probes=(2 * i - 1, 200 if i == 10 else 2 * i))
        self.add(760, internet_probes=(None, None))
        stats = self.summary(700)
        self.assertEqual(stats["latency"]["internet"], dict(count=20, p50_ms=10, p95_ms=19, p99_ms=200))
        self.assertEqual(stats["samples"], 11)
        self.assertEqual(self.summary(4300)["samples"], 1)
        self.assertEqual(self.summary(4300)["loss"]["internet"]["pct"], 100)

    def test_symptoms(self):
        self.add(100, interface="none", gateway_ms=None, internet_ms=None)
        self.add(160, internet_ms=None, dns=False)
        self.add(220, dns=False)
        self.add(280, gateway_ms=None)
        self.add(1000)
        self.assertEqual(set(self.summary()["classifications"].values()), {1})
        self.assertEqual(self.summary()["sd_observed_seconds"], 180)

    def test_split_dns(self):
        self.assertEqual(h["classification"](replace(base, headscale_dns=False)), "reachable")
        self.assertFalse(h["host_mapping"]("127.0.0.1 localhost # controller.example.org"))
        self.assertTrue(h["host_mapping"]("192.0.2.1 CONTROLLER.EXAMPLE.ORG."))
        with patch.dict(self.scope, run=Mock(return_value="")):
            self.assertEqual(h["resolve"]("controller.example.org", dns_only=True)[0], "error")
            self.scope["run"].assert_called_once_with("getent", "-s", "dns", "ahostsv4",
                                                      "controller.example.org", expected=(0, 2))

    def test_routes(self):
        routes = [{"dev": "wlan0", "metric": 600}, {"dev": "eth0", "metric": 10}]
        with patch.dict(self.scope, run=Mock(side_effect=[json.dumps(routes), "[]", "[]"])):
            self.assertEqual(h["default_route"]().interface, "eth0")
            self.assertEqual(h["default_route"]().interface, "none")
            self.assertIsNone(h["carrier"]())
        self.add(100, "192.0.2.1", eth_carrier=False)
        self.add(160, "192.0.2.1", eth_carrier=True, interface="eth0")
        self.add(220, "192.0.2.1", eth_carrier=True, interface="eth0")
        self.add(280, "192.0.2.2", eth_carrier=True, interface="eth0")
        self.add(340, interface="none", eth_carrier=False)
        self.add(400, "192.0.2.1", eth_carrier=None)
        self.add(460, "192.0.2.1", eth_carrier=True)
        self.add(850, interface="none", eth_carrier=False)
        events = self.db.execute("SELECT kind,result FROM events ORDER BY id").fetchall()
        self.assertEqual([s for k, s in events if k == "ethernet"], ["link up", "link down"])
        self.assertEqual([s for k, s in events if k == "default route"],
                         ["wlan0 -> eth0", "gateway changed", "eth0 -> none, gateway changed",
                          "none -> wlan0, gateway changed"])
        self.assertNotIn("192.0.2.", str(events))
        self.assertNotIn("192.0.2.", str(self.db.execute("SELECT data FROM readings").fetchall()))

    def test_correlations(self):
        for i in range(11):
            self.add(100 + 60 * i, wlan_rx=7500 * i ** 2, wifi_discards=i ** 2,
                     gateway_probes=(i, i), internet_probes=(20 - i, 20 - i),
                     sd_written_bytes=i * 100)
        self.add(760, wlan_rx=0, wifi_discards=0, sd_written_bytes=1)
        self.add(820, interface="eth0")
        info = self.summary()
        self.assertEqual(info["sd_written_bytes"], 1099)
        self.assertEqual(info["congestion"]["wlan0_rx_gateway"], dict(count=10, pearson_r=1))
        self.assertEqual(info["congestion"]["wlan0_discards_internet"]["pearson_r"], -1)
        self.assertIsNone(info["congestion"]["wlan0_tx_gateway"]["pearson_r"])
        self.assertIsNone(self.summary(460)["congestion"]["wlan0_rx_gateway"]["pearson_r"])

    def test_speed(self):
        day = h["DAY"]

        def speed(i, down=100, up=50, latency=20):
            dt = datetime.fromtimestamp(i * day, timezone.utc)
            row = dict(provider="speed.cloudflare.com", completed_at=dt.isoformat(),
                       download_mbps=down, upload_mbps=up, latency_ms=latency)
            (self.speed_dir / dt.strftime("%Y-%m-%dT%H%M%S.%fZ.json")).write_text(json.dumps(row))

        self.assertEqual(self.summary()["speed"]["status"], "unavailable")
        speed(1)
        self.assertEqual(self.summary(day)["speed"]["status"], "insufficient_history")
        for i in range(2, 10):
            speed(i)
        self.assertEqual(self.summary(9 * day)["speed"]["status"], "ok")
        speed(10, down=20, latency=80)
        self.assertEqual(self.summary(10 * day)["speed"]["status"], "ok")
        speed(11, down=25, up=20, latency=60)
        info = self.summary(11 * day)["speed"]
        self.assertEqual(info["status"], "regression")
        self.assertEqual(info["regressed"], ["download_mbps", "latency_ms"])
        self.assertEqual(self.summary(13 * day)["speed"]["status"], "stale")
        speed(13)
        self.assertEqual(self.summary(13 * day)["speed"]["status"], "insufficient_history")
        speed(14, down=float("nan"))
        self.assertEqual(self.summary(14 * day)["speed"]["status"], "invalid")

    def test_paged_samples_and_summary(self):
        from contextlib import redirect_stdout
        from io import StringIO
        for i in range(1501):
            self.add(60 * (i + 1), wlan_rx=i * 7500)
        now = 1501 * 60
        self.assertEqual(h["summary"](self.db, 48, now, self.speed_dir)["samples"], 1501)
        output = StringIO()
        with redirect_stdout(output):
            h["report"](self.db, "samples", 2)
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([row["ts"] for row in rows], [now - 60, now])
        self.assertEqual(rows[0]["wlan_rx_kbps"], 1)

    def test_zero_jitter_and_partial_loss(self):
        self.add(100, gateway_probes=(1, 1), internet_probes=(3, None))
        info = self.summary()
        self.assertEqual(info["jitter"]["gateway"]["p50_ms"], 0)
        self.assertIsNone(info["jitter"]["internet"]["p50_ms"])
        self.assertEqual(info["loss"]["internet"]["pct"], 50)

    def test_unrelated_traffic(self):
        correlation = h["Correlation"]()
        for i in range(20):
            correlation.add(i % 2, (i // 2) % 2)
        self.assertEqual(correlation.result()["pearson_r"], 0)
