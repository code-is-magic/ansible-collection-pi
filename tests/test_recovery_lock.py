"""Only temporary helpers and a fake Restic binary are ever executed."""
from contextlib import contextmanager
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "roles/pi_local/files"
maintenance = runpy.run_path(str(ROOT / "roles/pi_maintenance/files/demo-maintenance"))
restore = maintenance["restore"]


class RecoveryLock(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.wrapper = self.work / "demo-restic"
        self.fake = self.work / "fake-restic"
        self.fake.write_text("""#!/bin/sh
set -eu
case "$2" in
    snapshots) printf '[{"time":"now","id":"%064d"}]' 0 ;;
    stats) printf '{"total_size":1}' ;;
    check) exit 0 ;;
    fail) exit 42 ;;
    *) exit 99 ;;
esac
""")
        self.fake.chmod(0o700)
        source = (SCRIPTS / "demo-restic").read_text()
        source = source.replace('/usr/bin/python3', sys.executable).replace('WAIT = 10', 'WAIT = 0.3')
        source = source.replace('/etc/demo-pi', str(self.work)).replace('/usr/bin/restic', str(self.fake))
        self.wrapper.write_text(source)
        self.wrapper.chmod(0o700)
        self.enterContext(patch.dict(restore.__globals__, LOCK_DIR=self.work, RESTIC=str(self.wrapper)))

    def command(self, *args, **options):
        return subprocess.run([self.wrapper, *args], capture_output=True, text=True, timeout=3, check=False, **options)

    @contextmanager
    def holding(self, program):
        # Run the real lock prefix. Replace the workload with a fake read and a blocking pipe.
        text = (SCRIPTS / program).read_text().split("restic=(", 1)[0]
        self.assertIn("--acquire-only 9", text)
        text = text.replace("/etc/demo-pi", str(self.work))
        text = text.replace("/usr/local/sbin/demo-restic", str(self.wrapper))
        text += f'"{self.wrapper}" --locked-fd 9 check\necho ready\nread -r line\n'
        with subprocess.Popen(["/bin/bash", "-c", text], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
            try:
                self.assertEqual(proc.stdout.readline().strip(), "ready")
                yield proc
            finally:
                proc.communicate("done\n", timeout=3)

    def test_snapshot_excludes_restore_and_direct_command(self):
        with self.holding("demo-snapshot"):
            state, details = restore(False)
            self.assertEqual(state, "skipped")
            self.assertIn("recovery lock busy", details["reason"])
            conflict = self.command("snapshots")
            self.assertEqual(conflict.returncode, 75)
            self.assertIn("S01 deferred", conflict.stderr)
        self.assertEqual(self.command("snapshots").returncode, 0)

    def test_manual_verification_excludes_restore(self):
        with self.holding("demo-verify"):
            self.assertEqual(restore(True)[0], "skipped")
        with patch.object(maintenance["shutil"], "disk_usage", return_value=type("Disk", (), {"free": 10**12})()):
            self.assertEqual(restore(True), ("ok", {"bytes": 1, "preflight_only": True}))

    def test_restore_holds_until_exit_and_releases_on_exception(self):
        def interrupted(dry, fd):
            self.assertEqual(self.command("snapshots").returncode, 75)
            raise RuntimeError("fixture")
        with patch.dict(restore.__globals__, restore_locked=interrupted):
            with self.assertRaisesRegex(RuntimeError, "fixture"):
                restore(False)
        self.assertEqual(self.command("fail").returncode, 42)
        self.assertEqual(self.command("check").returncode, 0)

    def test_waiter_retries_and_wrong_descriptor_fails(self):
        with self.holding("demo-snapshot") as owner:
            with subprocess.Popen([self.wrapper, "check"]) as waiter:
                time.sleep(0.1)
                self.assertIsNone(waiter.poll())
                owner.stdin.write("release\n")
                owner.stdin.flush()
                self.assertEqual(waiter.wait(timeout=3), 0)
        with self.fake.open() as invalid:
            fd = invalid.fileno()
            result = self.command("--locked-fd", str(fd), "check", pass_fds=(fd,))
            self.assertEqual(result.returncode, 1)
            self.assertIn("S01 unavailable", result.stderr)
