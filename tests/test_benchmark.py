"""O10 guardrails. The full benchmark is an explicit, separate command."""
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from tools import benchmark


class Capacity(unittest.TestCase):
    def test_production_limits(self):
        ui = benchmark.ROOT / 'roles/pi_ui/files'
        unit = (ui / 'demo-ui-data@.service').read_text().splitlines()
        limits = benchmark.LIMITS
        self.assertIn(f"RuntimeMaxSec={limits['seconds']}s", unit)
        self.assertIn(f"MemoryMax={limits['rss_bytes'] // benchmark.MIB}M", unit)
        self.assertIn(f"len(payload) > {limits['payload_bytes'] // 1024}*1024 - 1",
                      (ui / 'demo-ui-data').read_text())

    def test_no_remote_execution(self):
        import sys
        result = subprocess.run([sys.executable, '-IB', benchmark.SCRIPT, '--pi'],
                                capture_output=True, timeout=10, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'Usage:', result.stderr)

    def test_abort_before_creating_any_samples(self):
        for free, inodes in ((0, 1000000), (10**12, 10)):
            fs = SimpleNamespace(f_bavail=free, f_frsize=1, f_favail=inodes)
            with patch('os.statvfs', return_value=fs), patch.object(benchmark, 'populate') as generate:
                with self.assertRaisesRegex(SystemExit, 'insufficient temporary space or inodes'):
                    benchmark.benchmark(Path.cwd())
                generate.assert_not_called()

    def test_invalid_snapshot_fails(self):
        with self.assertRaisesRegex(ValueError, 'incomplete history'):
            benchmark.validate(dict(history=[]))
