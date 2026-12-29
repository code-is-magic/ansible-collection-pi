"""Offline long-range summaries and bounded projections with synthetic data."""
from contextlib import closing
import json
from pathlib import Path
import runpy
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

ROLES = Path(__file__).resolve().parents[1] / 'roles'
history = runpy.run_path(str(ROLES / 'pi_schedule/files/demo-history'))
trends = runpy.run_path(str(ROLES / 'pi_trends/files/demo-trends'))
ui = runpy.run_path(str(ROLES / 'pi_ui/files/demo-ui-data'))
DAY = 86400
END = 20000 * DAY


def sample(ts):
    # Legacy-compatible rows omit all newer optional fields.
    return json.dumps(dict(ts=ts, boot='private-boot', interface='wlan0',
                           gateway_ms=1, internet_ms=2, dns=True, tailscale=True,
                           dns_status='ok', dns_ms=3, headscale_dns_ms=4000,
                           headscale_dns_status='timeout', temperature_c=51.5, throttle_flags=0,
                           cpu_ticks=ts * 10, idle_ticks=ts * 3, available_kib=3001234,
                           swap_used_kib=100, free_bytes=10**9, sd_written_bytes=ts * 100,
                           storage_errors=0, wlan_rx=ts * 1000, wlan_tx=ts * 2000, eth_rx=0, eth_tx=0,
                           wifi_discards=0))


def encoded(value):
    return json.dumps(value, separators=(',', ':'), allow_nan=False)


class Trends(unittest.TestCase):
    def test_ninety_days(self):
        with closing(sqlite3.connect(':memory:')) as source, closing(sqlite3.connect(':memory:')) as cache:
            history['init'](source)
            source.executemany('INSERT INTO readings VALUES (?,?)',
                               ((ts, sample(ts)) for ts in range(END - 90 * DAY, END, 60)
                                if not END - 2 * DAY <= ts < END - DAY))
            for i in range(13):
                backfill = trends['refresh'](source, cache, END, history)
                self.assertEqual(backfill, i < 12)
                self.assertLessEqual(cache.execute('SELECT count(*) FROM hours').fetchone()[0], 168 * (i + 1))
            payload = trends['render'](cache, END, False)
            self.assertEqual(ui['trend_report'](payload), payload)
            self.assertLess(len(encoded(payload)), 128 * 1024)
            self.assertNotIn('private-boot', encoded(payload))
            for window in payload['ranges'].values():
                rows = window['rows']
                self.assertLessEqual(len(rows), 360)
                missing = [r for r in rows if r[1] == 0]
                self.assertEqual(len(missing), DAY // window['step'])
                self.assertTrue(all(r[2] and all(v is None for v in r[3:]) for r in missing))
                self.assertEqual(rows[-1][3:], [1, 2, 3, None, 8, 16, 70, 3001234, 51.5])
            # Full data projections should fit without loading the 90-day database per request.
            source.executemany("INSERT INTO events(kind,start,end,result) VALUES('internet',?,?,'recovered')",
                               ((END - 7200 - i * 120, END - 7140 - i * 120) for i in range(40)))
            coverage = {}
            events = ui['observations'](source, END, history, coverage)
            raw, summary = ui['readings'](source, END, history)
            jobs = dict(ts=END, jobs=[dict(name=n, state='ok') for n in ui['JOBS']],
                        events=[dict(name='health', state='late', due=END, finish=END)] * 120)
            combined = dict(history=raw, summary=summary, events=events, trends=payload,
                            job_history=ui['job_report'](jobs), coverage=coverage)
            start = time.monotonic()
            result = encoded(combined)
            self.assertLess(time.monotonic() - start, 8)
            self.assertLess(len(result), 400 * 1024)
            # Only the newly completed hour is queried next.
            with patch.dict(trends['refresh'].__globals__, aggregate=unittest.mock.Mock(
                    wraps=trends['aggregate'])):
                trends['refresh'](source, cache, END + 3600, history)
                trends['refresh'].__globals__['aggregate'].assert_called_once_with(
                    source, END, END + 3600, history)
            self.assertEqual(cache.execute('SELECT count(*) FROM hours').fetchone()[0], 2160)

    def test_partial_hour_gap_and_older_data(self):
        with closing(sqlite3.connect(':memory:')) as db, closing(sqlite3.connect(':memory:')) as cache:
            history['init'](db)
            for ts in [END - 1800, END - 1200, END - 1140, END + 1]:
                db.execute('INSERT INTO readings VALUES(?,?)', (ts, sample(ts)))
            self.assertFalse(trends['refresh'](db, cache, END + 15, history))
            data = trends['render'](cache, END + 15, False)
            out = ui['trend_report'](data)
            self.assertEqual(out['ranges']['7']['rows'][-1][1:3], [3, True])
            self.assertEqual(out['ts'], END + 15)
            self.assertEqual(ui['freshness'](out['ts'], END + 8000, 7200)['status'], 'stale')
            data['ranges']['30']['rows'][-1][-1] = 'private'
            with self.assertRaises(ValueError):
                ui['trend_report'](data)

    def test_allowlists_and_unconfigured(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'report.json'
            self.assertIsNone(ui['optional_report'](path, ui['job_report']))
            row = dict(name='history', state='late', last_success=END, command='secret')
            path.write_text(encoded(dict(ts=END, jobs=[row], events=[], extra='private')))
            allowed = ui['optional_report'](path, ui['job_report'])
            self.assertEqual(allowed['jobs'][0]['last_success'], END)
            self.assertNotIn('secret', encoded(allowed))
            self.assertNotIn('private', encoded(allowed))
            row['name'] = 'other'
            with self.assertRaises(ValueError):
                ui['job_report'](dict(ts=END, jobs=[row], events=[]))
            storage = dict(ts=END, extra='private', root_used_bytes=2048, snapshots_bytes=10,
                           releases_bytes=40, packages_bytes=60, images_bytes=None,
                           history_bytes=30, other_bytes=1908)
            self.assertNotIn('private', encoded(ui['storage_report'](storage)))
            self.assertIsNone(ui['storage_report'](storage)['images_bytes'])
            storage['other_bytes'] = float('nan')
            with self.assertRaises(ValueError):
                ui['storage_report'](storage)
