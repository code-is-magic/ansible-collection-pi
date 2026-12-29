"""Exercise privacy and partial availability using a private runtime fixture."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


DATA = runpy.run_path(str(Path(__file__).parents[1] / "roles/pi_ui/files/demo-ui-data"))
NOW = 1798480000


class RuntimeProjection(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.state = self.root / "status.json"
        variables = patch.dict(DATA["snapshot"].__globals__, RESILIENCE=self.state, LIB=self.root)
        variables.start()
        self.addCleanup(variables.stop)
        self.record = dict(
            ts=NOW, mono=1234, secret='private',
            storage=dict(state='failed', read_only=True, raw='private'),
            clock=dict(state='failed', checked=123, synced=False, jump_at=1234,
                       jump_s=-120, unreliable_from=NOW - 120, unreliable_to=NOW),
            updates=dict(state='ok', checked=123, index_ts=NOW - 100, install_ts=NOW - 80, failed_ts=None))

    def read(self, now=NOW):
        self.state.write_text(json.dumps(self.record))
        return DATA["resilience"](now)

    def test_projection_and_clock(self):
        self.assertIsNone(DATA["resilience"](NOW))
        data = self.read()
        self.assertEqual(data["clock"]["jump_s"], -120)
        self.assertEqual(data["updates"]["state"], "ok")
        self.assertTrue(data["storage"]["read_only"])
        for marker in ('private', 'checked', 'mono', 'jump_at'):
            self.assertNotIn(marker, json.dumps(data))
        self.assertEqual(self.read(NOW + 180)["freshness"]["status"], "ok")
        self.assertEqual(self.read(NOW + 181)["freshness"]["status"], "stale")
        self.assertEqual(self.read(NOW - 61)["freshness"]["status"], "future")

    def test_malformed_fields_do_not_hide_storage_warning(self):
        self.record.update(clock=dict(state="private", jump_s="private", synced=1), updates="private", ts=False)
        self.record["storage"]["state"] = "ok"
        data = self.read()
        self.assertEqual(data['storage'], {'state': 'failed', 'read_only': True})
        self.assertNotIn("private", json.dumps(data))
        self.assertIsNone(data['clock']['synced'])
        self.assertIsNone(data['clock']['jump_s'])
        self.assertEqual(data['updates']['state'], 'unknown')
        self.assertEqual(data['freshness']['status'], 'missing')

    def test_unavailable_sd_sources(self):
        self.read()

        def unavailable():
            raise OSError("private")
        with patch.dict(DATA['snapshot'].__globals__, history_api=unavailable, report=unavailable,
                        versions=unavailable, system_info=unavailable, timers=lambda: [], manager=lambda: {},
                        release=unavailable), redirect_stderr(io.StringIO()) as errors:
            data = DATA['snapshot'](NOW)
        self.assertEqual(data['resilience']['storage']['state'], 'failed')
        self.assertEqual(data['history'], [])
        self.assertIn('history', data['errors'])
        self.assertNotIn('private', json.dumps(data) + errors.getvalue())

    def test_bounds_and_symlink(self):
        self.state.write_text('x' * 4097)
        with self.assertRaises(ValueError):
            DATA['resilience'](NOW)
        self.state.unlink()
        self.state.symlink_to(self.root / 'other')
        with self.assertRaises(OSError):
            DATA['resilience'](NOW)

    def test_absent_or_invalid_values_do_not_become_zero(self):
        self.record['clock'] = {"synced": None, "state": "ok"}
        self.record['updates']['index_ts'] = False
        self.record['storage'] = {"state": "ok", "read_only": 0}
        data = self.read()
        for key in ('clock', 'storage', 'updates'):
            self.assertEqual(data[key]['state'], 'unknown')
        self.assertIsNone(data['updates']['index_ts'])
        self.assertIsNone(data['storage']['read_only'])
