"""D07 offline daily speed and hourly packet coverage fixtures."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import runpy
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

ROLES = Path(__file__).resolve().parents[1] / 'roles'
UI = runpy.run_path(str(ROLES / 'pi_ui/files/demo-ui-data'))
HISTORY = runpy.run_path(str(ROLES / 'pi_schedule/files/demo-history'))
DAY = 86400
END = 20000 * DAY


class Broadband(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.lib = Path(temp.name)
        self.speed = self.lib / 'demo-speedtest/results'
        self.speed.mkdir(parents=True)
        self.cache = self.lib / 'demo-trends/hours.db'
        self.cache.parent.mkdir()
        self.enterContext(patch.dict(UI['snapshot'].__globals__, LIB=self.lib))

    def result(self, ts):
        date = datetime.fromtimestamp(ts, timezone.utc)
        path = self.speed / date.strftime('%Y-%m-%dT%H%M%S.%fZ.json')
        path.write_text(json.dumps(dict(provider='speed.cloudflare.com', completed_at=date.isoformat(),
                                        download_mbps=56, upload_mbps=12, latency_ms=20, host='private')))

    def hours(self, records):
        with closing(sqlite3.connect(self.cache)) as db:
            with db:
                db.execute('CREATE TABLE hours(ts INTEGER PRIMARY KEY,data TEXT)')
                db.executemany('INSERT INTO hours VALUES(?,?)', ((ts, json.dumps(v)) for ts, v in records))

    def test_daily_distinct_dates_and_multiple_same_day_retries(self):
        for i in range(1, 32):
            self.result(END - i * DAY + 3600)
        for i in range(46):
            self.result(END + i)
        recent, status, daily = UI['speed'](END + 45, HISTORY)
        self.assertEqual(status['status'], 'ok')
        self.assertEqual(len(recent), 40)
        self.assertEqual([row['ts'] for row in daily],
                         [END - i * DAY + 3600 for i in reversed(range(1, 30))] + [END + 45])
        self.assertEqual(set(daily[0]), {'ts', 'download_mbps', 'upload_mbps', 'latency_ms'})

    def test_partial_speed_coverage_and_future_test(self):
        self.result(END - 5 * DAY)
        self.result(END - DAY)
        self.assertEqual([v['ts'] for v in UI['speed'](END, HISTORY)[2]], [END - 5 * DAY, END - DAY])
        self.result(END + 60)
        recent, status, daily = UI['speed'](END, HISTORY)
        self.assertEqual(status['status'], 'invalid')
        self.assertEqual(daily, [])
        self.assertFalse(any(row['ts'] > END for row in recent))

    def test_completed_utc_hours_boundary_gaps_and_legacy(self):
        row = dict(samples=58, sent=[100, 116], lost=[2, 7], raw='private')
        self.hours([(END, row), (END - 3600, row), (END - 7 * DAY, row), (END - 7 * DAY - 3600, row),
                    (END - 30 * DAY, dict(samples=45)), (END - 31 * DAY, row)])
        windows = UI['broadband_windows'](END + 3599)
        self.assertEqual(windows['7'], dict(start=END - 7 * DAY, end=END, samples=116,
                                            gateway_sent=200, gateway_lost=4,
                                            internet_sent=232, internet_lost=14))
        self.assertEqual(windows['30']['samples'], 219)
        self.assertEqual(windows['30']['internet_sent'], 348)
        self.assertNotIn('private', json.dumps(windows))

    def test_unavailable_not_success(self):
        self.assertIsNone(UI['broadband_windows'](END))
        self.assertFalse(self.cache.exists())
        self.hours([(END - 3600, dict(samples=0, sent=[0, 0], lost=[0, 0]))])
        result = UI['broadband_windows'](END)['7']
        self.assertEqual(result['samples'], 0)
        self.assertEqual(result['gateway_sent'], 0)

    def test_invalid_counts_and_unsafe_database(self):
        self.hours([(END - 3600, dict(samples=1, sent=[1, 0], lost=[2, 0]))])
        with self.assertRaises(ValueError):
            UI['broadband_windows'](END)
        self.cache.symlink_to(self.cache.rename(self.cache.parent / 'test.db'))
        with self.assertRaises(ValueError):
            UI['broadband_windows'](END)
