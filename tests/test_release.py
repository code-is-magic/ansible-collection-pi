"""Offline release, rollback, inventory and attendance fixtures. No Pi access."""
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
from payload_fixture import TARGET, run_payload
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import deploy

ROOT = Path(__file__).resolve().parents[1] / 'roles'
FILES = ROOT / 'pi_ui/files'
release = run_payload(str(FILES / 'demo-release'))
ui = run_payload(str(FILES / 'demo-ui-data'))
history = run_payload(str(ROOT / 'pi_schedule/files/demo-history'))
prior, target = '1' * 64, '2' * 64


class Releases(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        live = root / 'current'
        data = root / 'collector'
        self.root = root
        state = root / 'state.json'
        for name in [prior, target]:
            site = root / name
            (site / 'assets').mkdir(parents=True)
            (site / 'index.html').write_text(
                '<main id="content"></main><script src="/assets/file.js"></script><link href="/assets/file.css">')
            for ext in ['js', 'css']:
                (site / 'assets' / ('file.' + ext)).write_text(name)
        live.symlink_to(prior)
        data.write_bytes(b'old')
        (root / 'candidate').write_bytes(b'new')
        (root / 'scopes.json').write_bytes(deploy.SCOPES.read_bytes())

        class Fixture(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return  # Keep fixture request logs out of test output.

            def do_GET(self):
                if self.path == '/api/status':
                    payload = dict(ts=int(time.time()), release=live.readlink().name, errors=[],
                                   timers=[{}], report=[] if data.read_bytes() == b'broken' else [{}])
                    body = json.dumps(payload).encode()
                else:
                    body = (live / (self.path[1:] or 'index.html')).read_bytes()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

        server = HTTPServer(('127.0.0.1', 0), Fixture)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.calls = []

        def run(*args):
            if args[0] == 'curl':
                local = args[-1].replace("http://" + TARGET["tailnet_ipv4"], f'http://127.0.0.1:{server.server_port}')
                return subprocess.check_output([*args[:-1], local], timeout=5)
            self.calls.append(args)
            return b''

        changes = patch.dict(release['main'].__globals__, HOME=root, LIVE=live,
                             DATA=data, WEB=root, STATE=state, run=run, transport=lambda: 'fixture')
        changes.start()
        self.addCleanup(changes.stop)

    def invoke(self, *argv):
        with redirect_stdout(io.StringIO()) as output:
            release['main'](argv)
        return output.getvalue().strip()

    def assert_prior(self):
        self.assertEqual((self.root / 'current').readlink().name, prior)
        self.assertEqual((self.root / 'collector').read_bytes(), b'old')
        self.assertEqual(self.invoke('history'), '[]')
        self.assertFalse(json.loads(self.invoke('status'))['pending'])
        release['verify'](release['pair'](prior, b'old'))

    def test_bad_bundle_and_collector_restore_both(self):
        index = self.root / target / 'index.html'
        good = index.read_bytes()
        index.write_bytes(b'wrong page')
        with self.assertRaises(ValueError):
            self.invoke('begin', target, 'a' * 12)
        self.assert_prior()
        index.write_bytes(good)
        (self.root / 'candidate').write_bytes(b'broken')
        with self.assertRaises(ValueError):
            self.invoke('begin', target, 'b' * 12)
        self.assert_prior()

    def test_guard_and_interrupted_boot(self):
        for mode in ['timeout', 'recover', 'abort']:
            self.assertEqual(self.invoke('begin', target, 'a' * 12), 'pending')
            self.assertEqual(self.calls[0][0], 'systemd-run')
            self.invoke(mode)
            self.assert_prior()

    def test_successful_changes_only(self):
        self.assertEqual(self.invoke('begin', target, 'a' * 12), 'pending')
        self.invoke('confirm')
        self.assertEqual(self.invoke('begin', target, 'b' * 12), 'unchanged')
        self.invoke('record', 'recovery_lock', 'c' * 12)
        entries = json.loads(self.invoke('history'))
        self.assertEqual([r['commit'] for r in entries], ['c' * 12, 'a' * 12])
        self.assertEqual(entries[0]['issues'], ['S01'])
        self.assertEqual(json.loads(deploy.SCOPES.read_text())['ui'], entries[1]['issues'])
        with self.assertRaises(ValueError):
            self.invoke('record', 'ui', 'c' * 12)
        self.invoke('rollback')
        self.assertEqual((self.root / 'current').readlink().name, prior)
        self.assertEqual((self.root / 'collector').read_bytes(), b'old')

    def test_changed_gate(self):
        record = dict(changed=0, unreachable=0, failures=0, rescued=0)
        self.assertEqual(deploy.changed({'demo-pi': record}), 0)
        self.assertEqual(deploy.changed({'demo-pi': dict(record, changed=3)}), 3)
        for field in ('failures', 'unreachable', 'rescued'):
            with self.assertRaises(SystemExit):
                deploy.changed({'demo-pi': dict(record, **{field: 1})})


class Projection(unittest.TestCase):
    def test_history_is_allowlisted_and_bounded(self):
        with tempfile.TemporaryDirectory() as path, patch.dict(ui['deployments'].__globals__, LIB=Path(path)):
            folder = Path(path) / 'demo-release'
            folder.mkdir()
            (folder / 'scopes.json').write_bytes(deploy.SCOPES.read_bytes())
            state = folder / 'state.json'
            rows = [dict(ts=1000 - i, commit='a' * 12, scope='ui', issues=['F02'], url='private') for i in range(40)]
            state.write_text(json.dumps(dict(rows=rows)))
            self.assertEqual(len(ui['deployments']()), 40)
            self.assertNotIn('private', json.dumps(ui['deployments']()))
            rows[0]['commit'] = 'private'
            state.write_text(json.dumps(dict(rows=rows)))
            with self.assertRaises(ValueError):
                ui['deployments']()

    def test_completions_not_triggers(self):
        good = dict(Result='success', ActiveState='inactive', InactiveEnterTimestamp='@1800000000')
        units = {'demo-health.service': good, 'demo-history.service': dict(good, Result='failed'),
                 'demo-snapshot.service': dict(good, ActiveState='activating')}
        self.assertEqual(ui['completions'](units), [dict(name='health', ts=1800000000)])

    def test_dense_day_and_replays(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        history['init'](db)
        for i in range(1441):
            r = history['Reading'](i * 60, 'private', 'eth0', 1, 2, True, True, 42, 0, i * 100, i * 10,
                                   333, 0, 10**10, i, 0, i, 0, 0, 0, 0, dns_status='ok')
            db.execute('INSERT INTO readings VALUES(?,?)', (r.ts, json.dumps(vars(r))))
        db.executemany("INSERT INTO events(kind,start,end) VALUES('gateway',?,?)",
                       [(i * 60, i * 60 + 60) for i in range(20, 61)])
        coverage = {}
        events = ui['observations'](db, 86400, history, coverage)
        self.assertTrue(coverage['events_truncated'])
        self.assertEqual(len(events), 40)
        self.assertEqual(len(events[0]['replay']), 31)
        self.assertEqual(events[0]['replay'][15][0], events[0]['start'])
        self.assertNotIn('replay', events[10])
        readings, summary = ui['readings'](db, 86400, history)
        payload = json.dumps([readings, summary, events, coverage])
        self.assertNotIn('private', payload)
        self.assertLess(len(payload), 300 * 1024)
