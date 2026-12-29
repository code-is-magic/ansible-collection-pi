import json
from pathlib import Path
from payload_fixture import run_payload
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

api = run_payload(str(Path(__file__).parents[1] / 'roles/pi_control_pin/files/demo-control-pin'))
scope = api['begin'].__globals__


class Pin(unittest.TestCase):
    def test_answers(self):
        row = dict(type=1, name=api['NAME'] + '.', data=api['IP'])
        api['validate_answer'](dict(Status=0, Answer=[row]))
        for rows in ([], [row, dict(row, data='192.0.2.1')], [dict(row, name='unknown.invalid')]):
            with self.assertRaises(api['Mismatch']):
                api['validate_answer'](dict(Status=0, Answer=rows))

    def test_conflicts(self):
        for content in (b'0.0.0.0 alias CONTROLLER.EXAMPLE.ORG.\n', api['BLOCK'] * 2,
                        api['BLOCK'].splitlines(keepends=True)[0], b'missing newline'):
            with self.assertRaises(api['Mismatch']):
                api['check_content'](content)

    def test_arm_before_edit_and_rollback_preserving_unrelated_changes(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            files = [base / 'hosts', base / 'template']
            for f in files:
                f.write_bytes(b'127.0.0.1 localhost\n')
            calls = []

            def run(*args):
                self.assertFalse(any(api['BLOCK'] in f.read_bytes() for f in files))
                calls.append(args)

            with patch.dict(scope, FILES=files, BASE=base, PENDING=base / 'pending', run=run,
                            public_check=Mock(), normal_check=Mock(), contents=lambda path: path.read_bytes()):
                api['begin']()
                self.assertTrue(any('--on-active=300s' in args for args in calls))
                self.assertTrue(all(api['check_content'](p.read_bytes()) for p in files))
                with files[0].open('ab') as file:
                    file.write(b'# unrelated\n')
                api['rollback']()
                self.assertFalse((base / 'pending').exists())
                self.assertEqual(files[0].read_bytes(), b'127.0.0.1 localhost\n# unrelated\n')
                self.assertEqual(files[1].read_bytes(), b'127.0.0.1 localhost\n')

    def test_verification_failure_removes_both(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            files = [base / 'hosts', base / 'template']
            for f in files:
                f.write_bytes(b'127.0.0.1 localhost\n')
            with patch.dict(scope, FILES=files, BASE=base, PENDING=base / 'pending', run=Mock(),
                            public_check=Mock(), normal_check=Mock(side_effect=RuntimeError),
                            contents=lambda path: path.read_bytes()):
                with self.assertRaises(RuntimeError):
                    api['begin']()
                self.assertTrue(all(p.read_bytes() == b'127.0.0.1 localhost\n' for p in files))
                self.assertFalse((base / 'pending').exists())

    def test_samples(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE readings(ts INTEGER, data TEXT)')
        for stamp in [100, 160, 220]:
            data = dict(ts=stamp, headscale_hosts_override=True, headscale_dns_status='ok',
                        headscale_resolver_status='timeout', dns_status='ok', tailscale=stamp != 220)
            db.execute('insert into readings values (?,?)', (stamp, json.dumps(data)))
            self.assertEqual(api['samples_ready'](db, 99, stamp + 1), stamp == 160)
            self.assertFalse(api['samples_ready'](db, stamp - 1, stamp + 1))
