from contextlib import closing
import os
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
from pathlib import Path
import sqlite3
import sys
from payload_fixture import render_file
import tempfile
import subprocess
import yaml
import unittest
from unittest.mock import Mock, patch

script = Path(__file__).parents[1] / 'roles/pi_maintenance/files/demo-maintenance'
loader = SourceFileLoader('pi_maintenance', str(script))
api = module_from_spec(spec_from_loader(loader.name, loader))
sys.modules[loader.name] = api
exec(compile(render_file(script), str(script), 'exec'), api.__dict__)


class Maintenance(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.run_cmd = self.enterContext(patch.object(api, 'run'))
        self.enterContext(patch.object(api, 'ROOT', self.root))

    def test_selected_jobs_use_own_units(self):
        repo = script.parents[3]
        play = yaml.safe_load((repo / 'playbooks/maintenance.yml').read_text())[0]
        jobs = play['roles'][1]['scheduled_jobs']
        self.assertEqual(set(jobs), set(api.JOBS))
        config = yaml.safe_load((repo / 'group_vars/all/schedules.yml').read_text())['pi_schedule']
        tasks = yaml.safe_load((repo / 'roles/pi_schedule/tasks/main.yml').read_text())[:4]
        tasks[1]['ansible.builtin.stat']['path'] = str(self.root / 'demo-{{ item }}.service')
        for job in jobs:
            self.assertEqual(config[job]['executable'], '/usr/local/sbin/demo-maintenance')
            config[job]['executable'] = '/bin/sh'
            (self.root / f'demo-{job}.service').touch()
        for job in ['docker-cache', 'apt-cache']:
            self.assertFalse(config[job].get('catch_up'))
        tasks.append({'ansible.builtin.assert': {'that': ['pi_schedule_active == scheduled_jobs | sort']}})
        (self.root / 'check.yml').write_text(yaml.safe_dump([{
            'hosts': 'demo-pi', 'gather_facts': False, 'connection': 'local',
            'vars': {'scheduled_jobs': jobs, 'pi_schedule': config, 'pi_target': {'hostname': 'demo-pi'}}, 'tasks': tasks}]))
        result = subprocess.run(['ansible-playbook', '-i', 'demo-pi,', 'check.yml'],
                                cwd=self.root, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_cache_below_floor(self):
        self.run_cmd.return_value = '{"Type":"Build Cache","Reclaimable":"0B"}'
        self.assertFalse(api.docker_cache(False)[1]['prune_invoked'])
        self.run_cmd.assert_called_once()

    def test_cache_guard_and_dry_run(self):
        self.run_cmd.return_value = '{"Type":"Build Cache","Reclaimable":"1.8GB (80%)"}'
        self.assertTrue(api.docker_cache(True)[1]['above_floor'])
        self.run_cmd.assert_called_once()
        self.run_cmd.side_effect = [self.run_cmd.return_value, '--keep-storage', '']
        api.docker_cache(False)
        self.run_cmd.assert_called_with('docker', 'builder', 'prune', '--force',
                                        '--filter', 'until=720h', '--keep-storage',
                                        '1073741824', timeout=240)

    def test_cache_missing_inventory(self):
        self.run_cmd.return_value = ''
        with self.assertRaises(api.Problem):
            api.docker_cache(False)

    def test_apt(self):
        self.run_cmd.side_effect = ['active', 'inactive', 'inactive', 'Del old.deb']
        self.assertEqual(api.apt_cache(False)[0], 'skipped')
        self.assertEqual(api.apt_cache(True)[1]['archives'], 1)
        self.assertEqual(self.run_cmd.call_args.args[-2:], ('--simulate', 'autoclean'))

    def test_restore_missing_and_low_space(self):
        self.run_cmd.side_effect = ['[]']
        with self.assertRaisesRegex(api.Problem, 'No local'):
            api.restore_locked(False, 9)
        self.run_cmd.side_effect = [json.dumps([dict(id='a' * 64, time='today')]),
                                    '{"total_size":1}']
        with patch.object(api.shutil, 'disk_usage', return_value=Mock(free=1)):
            with self.assertRaisesRegex(api.Problem, 'Insufficient'):
                api.restore_locked(False, 9)

    def test_restore_uses_same_id_and_private_temp(self):
        def commands(*args, **kwargs):
            self.assertEqual(kwargs['recovery_fd'], 9)
            if args[1] == 'snapshots':
                return json.dumps([dict(id='b' * 64, time='today')])
            if args[1] == 'stats':
                return '{"total_size":1}'
            if args[1] == 'restore':
                self.assertEqual(args[2], 'b' * 64)
                self.assertIn('--verify', args)
                self.scratch = Path(args[4])
                self.assertEqual(self.scratch.stat().st_mode & 0o777, 0o700)
                (self.scratch / 'home/fixture/projects').mkdir(parents=True)
            return ''
        self.run_cmd.side_effect = commands
        original = tempfile.TemporaryDirectory
        with patch.object(api.tempfile, 'TemporaryDirectory', side_effect=lambda **kw: original(dir=self.root)), \
                patch.object(api.shutil, 'disk_usage', return_value=Mock(free=10 * api.GIB)):
            self.assertTrue(api.restore_locked(False, 9)[1]['verified'])
        self.assertFalse(self.scratch.exists())

    def test_delegates_only_local_check(self):
        self.assertEqual(api.audit(False)[0], 'ok')
        self.assertIn('--check', self.run_cmd.call_args.args)
        self.assertIn('localhost,', self.run_cmd.call_args.args)
        self.run_cmd.side_effect = api.Problem('verification failed')
        with self.assertRaises(api.Problem):
            api.audit(False)

    def test_container_stats_empty_active_unavailable(self):
        self.run_cmd.return_value = ''
        self.assertEqual(api.containers(False)[1]['running'], 0)
        self.run_cmd.return_value = '0123456789ab 102.2% 10.5%'
        self.assertEqual(api.containers(False)[1]['peak_cpu_pct'], 102.2)
        self.run_cmd.return_value = '0123456789ab 0.0% 0.2%'
        self.assertEqual(api.containers(True)[1]['peak_cpu_pct'], 0)
        with closing(sqlite3.connect(self.root / 'containers.db')) as db:
            self.assertEqual(db.execute('select count(*) from stats').fetchone()[0], 1)
        self.run_cmd.side_effect = api.Problem('docker failure')
        with self.assertRaises(api.Problem):
            api.containers(False)

    def test_image_states(self):
        pin = 'sha256:' + '1' * 64
        pins = json.dumps({'python': pin, 'devcontainer': pin})
        with patch.object(Path, 'read_text', return_value=pins), patch.object(api, 'public_digest') as digest:
            digest.return_value = pin
            self.assertEqual(api.images(False)[0], 'ok')
            digest.return_value = 'sha256:' + '2' * 64
            self.assertEqual(api.images(False)[0], 'review')
            digest.return_value = None
            self.assertEqual(api.images(False)[0], 'failed')

    def test_vscode_protects_active_and_unknown(self):
        root = self.root / 'code'
        proc = self.root / 'proc'
        (proc / '1').mkdir(parents=True)
        for name in ('a' * 40, 'b' * 40, 'unknown'):
            path = root / 'bin' / name
            path.mkdir(parents=True)
            os.utime(path, (1, 1))
        (proc / '1' / 'exe').symlink_to(root / 'bin' / ('a' * 40) / 'node')
        result, counts = api.code_inventory(False, root, proc)
        self.assertEqual(result, 'review')
        self.assertEqual(counts['older_inactive'], 1)
        self.assertEqual(counts['active'], 1)
        self.assertEqual(len(list((root / 'bin').iterdir())), 3)

    def test_tool_versions(self):
        with patch.object(api, 'metadata', return_value=[
                {'version': 'v26.9.1', 'lts': True}, {'version': 'v27.2.3', 'lts': True},
                {'version': 'v26.15.1', 'lts': True}]):
            self.assertEqual(api.newest('node', '26.9.1'), '26.15.1')
        with patch.object(api, 'metadata', return_value={'tag_name': '0.14.0'}):
            self.assertEqual(api.newest('uv', '0.13.0'), '0.14.0')
        with self.assertRaises(api.Problem):
            api.version('unsupported')

    def test_dry_run_produces_no_reports(self):
        self.run_cmd.return_value = ''
        self.addCleanup(os.chdir, os.getcwd())
        self.addCleanup(os.umask, os.umask(0o077))
        with patch.object(sys, 'argv', ['maintenance', 'containers', '--dry-run']):
            self.assertEqual(api.main(), 0)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_baseline_simulates_once_without_replacing_real_evidence(self):
        self.run_cmd.side_effect = ['{"Type":"Build Cache","Reclaimable":"2GB"}',
                                    'inactive', 'inactive', 'Del obsolete.deb']
        self.assertEqual(api.baseline(), 0)
        self.assertEqual(api.baseline(), 0)
        self.assertEqual(self.run_cmd.call_count, 4)
        self.assertIn('--simulate', self.run_cmd.call_args.args)
        self.assertFalse((self.root / 'R10.json').exists())
        record = json.loads((self.root / 'baseline-R10.json').read_text())
        self.assertFalse(record['details']['prune_invoked'])
        self.assertNotIn('last_success', record)
        self.assertTrue(json.loads((self.root / 'baseline-R11.json').read_text())['details']['simulation'])


if __name__ == '__main__':
    unittest.main()
