"""Exercise real local grouping and chart projections with isolated records."""
from contextlib import closing
import json
from pathlib import Path
import runpy
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'roles'
UI = runpy.run_path(str(ROOT / 'pi_ui/files/demo-ui-data'))
JOBS = runpy.run_path(str(ROOT / 'pi_maintenance/files/demo-maintenance'))
TREND = runpy.run_path(str(ROOT / 'pi_trends/files/demo-trends'))
END = 20000 * 86400


class Wave4(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.lib = Path(root.name)
        self.maintenance = self.lib / 'demo-maintenance'
        self.maintenance.mkdir()
        self.cache = self.lib / 'demo-trends'
        self.cache.mkdir()
        self.enterContext(patch.dict(UI['snapshot'].__globals__, LIB=self.lib))

    def test_labels_only_and_zero_is_observed(self):
        db_path = self.maintenance / 'containers.db'
        with closing(sqlite3.connect(db_path)) as db:
            with db:
                db.execute('CREATE TABLE stats(ts INTEGER,id TEXT,cpu REAL,memory REAL)')
                db.execute('INSERT INTO stats VALUES(?,?,?,?)', (END - 900, 'private', 91, 15))
        self.assertIsNone(UI['workloads'](END))

        def run(*args, **kwargs):
            if args[1] == 'stats':
                return '0123456789ab 0.0% 2.5%\n123456789abc 104.2% 12%\n23456789abcd 1% 2%'
            self.assertIn('label=com.docker.compose.project=demo-proxy', args)
            return '0123456789ab traefik\n123456789abc files\n23456789abcd private'
        with patch.dict(JOBS['containers'].__globals__, ROOT=self.maintenance, run=run), patch(
                'time.time', return_value=END):
            JOBS['containers'](False)
        result = UI['workloads'](END)
        self.assertEqual(result['groups']['proxy'][-1], [END, 0, 2.5])
        self.assertEqual(result['groups']['files'][-1], [END, 104.2, 12])
        self.assertEqual(result['groups']['proxy'][-2], [END - 900, None, None])
        self.assertEqual(result['week']['groups']['files'][-1][-1], 1)
        for forbidden in ('0123456789ab', 'private', 'traefik'):
            self.assertNotIn(forbidden, json.dumps(result))

    def test_full_month_indexed_windows(self):
        with closing(sqlite3.connect(self.maintenance / 'containers.db')) as db:
            with db:
                db.execute('CREATE TABLE workloads(ts INTEGER,scope TEXT,cpu REAL,memory REAL,PRIMARY KEY(ts,scope))')
                db.executemany('INSERT INTO workloads VALUES(?,?,?,?)',
                               ((END - 900 * i, name, i % 100, 42.22) for name in ('proxy', 'files') for i in range(2880)))
        start = time.monotonic()
        result = UI['workloads'](END)
        self.assertLess(time.monotonic() - start, 2)
        self.assertLess(len(json.dumps(result)), 24000)
        self.assertEqual(len(result['groups']['proxy']), 96)
        self.assertEqual(len(result['week']['groups']['files']), 168)
        self.assertEqual(result['week']['groups']['files'][-2], [END - 3600, 2.5, 42.22, 4])

    def test_means_counts_and_legacy_cache(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE hours(ts INTEGER PRIMARY KEY,data TEXT NOT NULL)')
            for i in range(336):
                bucket = TREND['Bucket']()
                for unused_minute in range(60 if i != 1 else 1):
                    bucket.add((1, 2, 3, 4, 0, 0, 35, 1000000, i + 1), False)
                    bucket.probes(type('Probe', (), dict(gateway_probes=(1, None), internet_probes=(2, 3))))
                record = vars(bucket)
                if i == 25:
                    del record['sent'], record['lost']
                db.execute('INSERT INTO hours VALUES(?,?)', (END - (i + 1) * 3600, json.dumps(record)))
            windows = TREND['comparisons'](db, END)
            windows['private'] = 'private'
            (self.cache / 'comparisons.json').write_text(json.dumps(windows))
        projections = UI['compare_periods']()
        self.assertNotIn('private', json.dumps(projections))
        hour = projections['windows']['1']
        self.assertEqual(hour['current']['gateway_sent'], 120)
        self.assertEqual(hour['current']['gateway_lost'], 60)
        self.assertEqual(hour['hour']['counts']['temperature_c'], 1)
        self.assertEqual(hour['week']['temperature_c'], 169)
        self.assertEqual(hour['day']['temperature_c'], 25)
        self.assertNotIn('day', projections['windows']['168'])
        self.assertEqual(projections['windows']['6']['current']['temperature_c'], round((60 * 19 + 2) / 301, 2))
        self.assertEqual(projections['windows']['6']['day']['internet_sent'], 600)
        self.assertLess(len(json.dumps(projections)), 6000)

    def test_status_redaction(self):
        record = dict(ts=END, boot='private', incidents=3, incidents_24h=1, boots=2,
                      latched=True, active=False, uncertain=False, recent=[END])
        out = UI['operation_report']('voltage', record)
        self.assertNotIn('private', json.dumps(out))
        self.assertNotIn('recent', out)
        self.assertEqual(out['incidents_24h'], 1)
        record['databases'] = dict(history='failed', containers='private', extra='private')
        status = UI['operation_report']('integrity', record)
        self.assertEqual(status['databases']['containers'], 'unknown')
        self.assertEqual(status['databases']['history'], 'failed')
        self.assertNotIn('private', json.dumps(status))
        with self.assertRaises(ValueError):
            UI['operation_report']('space', dict(ts=END, defer='true'))

    def test_deferred_run_is_not_success(self):
        completed = [dict(name="health", ts=END), dict(name="speedtest", ts=END)]
        skip = UI['operation_report']('speedtest', dict(ts=END - 1, deferred=True))
        self.assertEqual(UI['successful_jobs'](completed, dict(speedtest=skip)), completed[:1])
        skip['ts'] = END - 86400
        self.assertEqual(UI['successful_jobs'](completed, dict(speedtest=skip)), completed)
