from contextlib import redirect_stderr
import io
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

script = Path(__file__).parents[1] / "roles/pi_client_metrics/files/demo-client-metrics"
api = runpy.run_path(str(script))
render = api["render"]
payload = "".join(f'{name}{{path="direct"}} 2\n{name}{{path="relay"}} 1.1e+01\n'
                  for name in sorted(api["COUNTERS"]))


class ClientMetrics(unittest.TestCase):
    def test_valid_prometheus_format_and_redaction(self):
        data = render(payload + '''
# HELP tailscaled_health_messages private-value
tailscaled_health_messages{type="private-value"} 1
tailscaled_home_derp_region_id 10
tailscaled_peer{ip="192.0.2.33"} 4
tailscaled_inbound_dropped_packets_total{reason="private-value"} 100
''', 120)
        self.assertTrue(data.endswith("\n"))
        lines = data.splitlines()
        self.assertEqual(len(lines), 12)
        for meta, sample in zip(lines[::2], lines[1::2]):
            self.assertRegex(sample, r"^[a-z_]+ [0-9]+$")
            name, value = sample.split()
            kind = "counter" if name in api["COUNTERS"] else "gauge"
            self.assertEqual(meta, f"# TYPE {name} {kind}")
            self.assertEqual(int(value), {api["STAMP"]: 120, api["HEALTH"]: 1}.get(name, 13))
        for secret in ("private", "relay", "region", "192.", "peer", "direct", "reason"):
            self.assertNotIn(secret, data)

    def test_no_partial_samples(self):
        self.assertNotIn(api["HEALTH"], render(payload, 50))
        for value in ("NaN", "-1", "+Inf", "1.1", "2 12345", "4e999"):
            with self.assertRaises(ValueError):
                render(payload.replace(" 2\n", f" {value}\n"), 50)
        for bad in ("", payload * 2, payload.replace("path=", "peer="), payload.splitlines()[0]):
            with self.assertRaises(ValueError):
                render(bad, 50)

    def test_probe_bounded(self):
        popen = subprocess.Popen
        for command in (["/bin/sh", "-c", "exit 1"], ["/usr/bin/head", "-c", "70000", "/dev/zero"]):
            with patch.object(subprocess, "Popen", side_effect=lambda _, **kw: popen(command, **kw)):
                with self.assertRaises(ValueError):
                    api["probe"]()
        with patch("select.select", return_value=([], [], [])), \
                patch.object(subprocess, "Popen", side_effect=lambda _, **kw: popen(["/bin/cat"], **kw)):
            with self.assertRaises(TimeoutError):
                api["probe"]()

    def test_check_mode_atomic_permissions_and_failure(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "tailscaled.prom"
            with patch.dict(api["main"].__globals__, OUTPUT=path, probe=lambda: payload):
                with patch("sys.argv", ["collector", "--check"]):
                    self.assertEqual(api["main"](), 0)
                    self.assertFalse(path.exists())
                with patch("sys.argv", ["collector"]):
                    self.assertEqual(api["main"](), 0)
                    self.assertEqual(path.stat().st_mode & 0o777, 0o644)
                    with path.open() as previous:
                        api["publish"](render(payload, 300))
                        self.assertNotEqual(previous.read(), path.read_text())
                    saved = path.read_text()
                    with patch("os.replace", side_effect=OSError("private")), redirect_stderr(io.StringIO()) as log:
                        self.assertEqual(api["main"](), 1)
                        self.assertNotIn("private", log.getvalue())
                    self.assertEqual(path.read_text(), saved)
                    self.assertEqual(list(path.parent.iterdir()), [path])
