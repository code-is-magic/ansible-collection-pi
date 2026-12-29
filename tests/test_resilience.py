"""Read-only evidence fixtures. No mount changes, system clock changes or package operations."""
from contextlib import redirect_stderr
import io
from pathlib import Path
from payload_fixture import run_payload
import tempfile
import unittest
from unittest.mock import patch, Mock

API = run_payload(str(Path(__file__).parents[1] / "roles/pi_resilience/files/demo-resilience"))
SCOPE = API["collect"].__globals__
DAY = 86400


class Resilience(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.mounts = self.root / "mountinfo"
        self.card = self.root / "ro"
        self.mounts.write_text("1 2 179:2 / / rw,noatime - ext4 /dev/mmcblk0p2 rw\n")
        self.card.write_text("0\n")
        self.enterContext(patch.dict(SCOPE, MOUNTS=self.mounts, CARD=self.card, APT=self.root))
        self.enterContext(redirect_stderr(io.StringIO()))

    def test_read_only_mount_and_superblock(self):
        self.assertEqual(API["storage"](), {"state": "ok", "read_only": False})
        for flags in ("ro,noatime - ext4 /dev/root rw", "rw,noatime - ext4 /dev/root ro"):
            self.mounts.write_text(f"1 2 179:2 / / {flags}\n")
            self.assertEqual(API["storage"](), {"state": "failed", "read_only": True})

    def test_missing_data_is_not_success(self):
        self.mounts.unlink()
        self.assertEqual(API["storage"](), {"state": "unknown", "read_only": None})
        self.card.write_text("1")
        self.assertEqual(API["storage"](), {"state": "failed", "read_only": True})

    def test_clock_backwards_and_recovery(self):
        with patch.dict(SCOPE, command=lambda *_: "yes"):
            old = dict(ts=1000, mono=100, clock=dict(checked=100, synced=True))
            row = API["clock"](940, 160, old)
            self.assertEqual(row["state"], "failed")
            self.assertEqual((row["jump_s"], row["unreliable_from"], row["unreliable_to"]), (-120, 940, 1060))
            restored = API["clock"](1300, 520, dict(ts=940, mono=160, clock=row))
            self.assertEqual(restored["state"], "ok")
            self.assertEqual(restored["jump_s"], -120)
            aged = API["clock"](1300 + DAY, 520 + DAY, dict(ts=1300, mono=520, clock=restored))
            self.assertIsNone(aged["jump_s"])

    def test_sync_loss_and_missing_clock(self):
        for answer, state in (("no", "failed"), ("yes", "ok"), ("", "unknown")):
            with patch.dict(SCOPE, command=lambda *_: answer):
                self.assertEqual(API["clock"](1000, 500, {})["state"], state)

    def test_collection_is_independent_of_history_and_caches_slow_checks(self):
        command = Mock(return_value="yes")
        delivery = Mock(return_value=dict(state="ok", install_ts=100, index_ts=100, failed_ts=None))
        with patch.dict(SCOPE, command=command, updates=delivery):
            row = API["collect"](1000, 100, {})
            self.card.write_text("1")
            row = API["collect"](1060, 160, row)
            self.assertEqual(row["storage"]["state"], "failed")
            self.assertEqual((command.call_count, delivery.call_count), (1, 1))
            row = API["collect"](1300, 400, row)
            self.assertEqual((command.call_count, delivery.call_count), (2, 1))
            API["collect"](4600, 3700, row)
            self.assertEqual(delivery.call_count, 2)

    def test_real_security_evidence(self):
        lists = self.root / "lists"
        lists.mkdir()
        prefix = "deb.debian.org_debian-security_dists_trixie-security_"
        release = lists / (prefix + "InRelease")
        release.write_text("Origin: Debian\nLabel: Debian-Security\nCodename: trixie-security\n"
                           "Date: Mon, 28 Dec 2026 01:13:00 UTC\nValid-Until: Mon, 04 Jan 2027 01:13:00 UTC\n")
        package = lists / (prefix + "main_binary-arm64_Packages")
        package.write_bytes(b"index")
        periodic = self.root / "periodic"
        periodic.mkdir()
        for key in ("update-stamp", "upgrade-stamp"):
            (periodic / key).touch()
        now = 1798480669
        cycles = {name: ("inactive", "success", now - 100)
                  for name in ("apt-daily.service", "apt-daily-upgrade.service")}
        with patch.dict(SCOPE, cycles=lambda: cycles, stamp=lambda _: now - 101):
            self.assertEqual(API["updates"](now)["state"], "ok")
            self.assertEqual(API["updates"](now + 2 * DAY)["state"], "stale")
            self.assertFalse(API["security_index"](now + 8 * DAY))
            package.unlink()
            self.assertEqual(API["updates"](now)["state"], "unknown")
            cycles["apt-daily-upgrade.service"] = ("failed", "exit-code", now - 100)
            result = API["updates"](now)
            self.assertEqual((result["state"], result["failed_ts"]), ("failed", now - 100))

    def test_older_stamp_exposes_failure_despite_successful_outer_service(self):
        now = 1798480669
        cycles = {name: ("inactive", "success", now - 100)
                  for name in ("apt-daily.service", "apt-daily-upgrade.service")}
        with patch.dict(SCOPE, cycles=lambda: cycles):
            self.assertEqual(API["updates"](now)["state"], "unknown")
            with patch.dict(SCOPE, stamp=lambda _: now - DAY):
                self.assertEqual(API["updates"](now)["state"], "failed")
