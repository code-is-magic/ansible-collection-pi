"""Offline regressions for checkout revision and installed collection binding."""
import io
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import deploy
from tools.collection import PREFIX


class CheckoutBinding(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.install = self.root / '.collections' / PREFIX
        self.role = Path('roles/probe/tasks/main.yml')
        self.commit = 'b' * 12
        self.files = {
            self.role: b"- ansible.builtin.assert:\n    that: selected == 'B'\n",
            Path('ansible.cfg'): b'[defaults]\n',
            Path('site.yml'): b'- hosts: localhost\n  gather_facts: false\n  roles: [code_is_magic.pi.probe]\n',
        }
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w') as tar:
            for name, body in self.files.items():
                dest = self.install / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(body)
                info = tarfile.TarInfo(name.as_posix())
                info.size = len(body)
                tar.addfile(info, io.BytesIO(body))
        self.enterContext(patch.object(deploy, 'ROOT', self.root))
        self.enterContext(patch.object(deploy, 'revision', return_value=self.commit))
        self.archive = self.enterContext(patch.object(subprocess, 'check_output', return_value=data.getvalue()))
        self.enterContext(patch.dict(os.environ, ANSIBLE_COLLECTIONS_PATH=str(self.root / 'override'),
                                     ANSIBLE_COLLECTIONS_SCAN_SYS_PATH='true',
                                     ANSIBLE_CONFIG=str(self.root / 'unexpected.cfg')))

    def test_old_role_at_new_commit_never_reaches_ssh_or_play(self):
        (self.install / self.role).write_text("- ansible.builtin.debug: msg=A\n")
        with patch.object(subprocess, 'run') as run:
            for scope, check in [('dev', False), ('dev', True), ('ui', False)]:
                with self.assertRaisesRegex(SystemExit, 'make collection-release'):
                    deploy.deploy_scope('ansible-playbook', scope, self.commit, check)
            run.assert_not_called()
        self.archive.assert_called_with(['git', 'archive', '--format=tar', self.commit], cwd=self.root)

    def test_matching_snapshot_ignores_override_and_survives_reinstall(self):
        shadow = self.root / 'override' / PREFIX / self.role
        shadow.parent.mkdir(parents=True)
        shadow.write_text('- ansible.builtin.fail: msg=unexpected\n')
        with deploy.verified_runtime(self.commit) as (root, env):
            self.assertEqual(Path(env['ANSIBLE_COLLECTIONS_PATH']) / PREFIX, root)
            self.assertEqual(env['ANSIBLE_COLLECTIONS_SCAN_SYS_PATH'], 'false')
            self.assertEqual(env['ANSIBLE_CONFIG'], str(root / 'ansible.cfg'))
            (self.install / self.role).write_text('- ansible.builtin.fail: msg=changed\n')
            result = subprocess.run(['ansible-playbook', '-i', 'localhost,', '-c', 'local',
                                     'site.yml', '-e', 'selected=B'], cwd=root, env=env,
                                    capture_output=True, text=True, timeout=30, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('ok=1', result.stdout)
        self.assertFalse(root.exists())
