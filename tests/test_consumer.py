"""Exercise an installed collection from a separate synthetic controller."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml

import deploy
from site_config import operator


ROOT = deploy.ROOT
COLLECTION = ROOT / ".collections/ansible_collections/code_is_magic/pi"


class Consumer(unittest.TestCase):
    def test_separate_host_and_revision(self):
        host = 'lab-node'
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            inventory = work / 'inventory.yml'
            inventory.write_text(yaml.safe_dump({'all': {'hosts': {host: {}}}}))
            config = yaml.safe_load((ROOT / 'host_vars/demo-pi.yml').read_text())
            config['pi_target_enabled'] = True
            config['pi_target'].update(hostname=host, magic_dns='lab-node.mesh.example.net',
                                       control_hostname='control.example.net', control_ipv4='93.184.216.34')
            settings = work / 'host_vars'
            settings.mkdir()
            (settings / (host + '.yml')).write_text(yaml.safe_dump(config))
            with patch.dict(os.environ, PI_INVENTORY=str(inventory), PI_DEPLOY_TARGET=host):
                self.assertEqual(operator()[0].hostname, host)
                args = deploy.controller_args('ansible-playbook', host)
                result = subprocess.run([*args, COLLECTION / 'site.yml', '--list-hosts'],
                                        cwd=ROOT, capture_output=True, text=True, timeout=40, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(host, result.stdout)
                self.assertNotIn("pattern: ['demo-pi']", result.stdout)
            with patch.dict(os.environ, PI_INVENTORY=str(inventory), PI_DEPLOY_TARGET='all'):
                with self.assertRaises(SystemExit):
                    operator()
            # Run only the local preflight. No remote task or real build is selected.
            ui = yaml.safe_load((COLLECTION / 'playbooks/ui.yml').read_text())[0]
            ui['tasks'] = ui['tasks'][:3]
            ui['tasks'].append({'ansible.builtin.assert': {'that': [
                'ui_revision.stdout == pi_release_revision',
                "pi_schedule_catalog_src == pi_controller_root ~ '/ui/catalog.json'"]}})
            fixture = work / 'local.yml'
            fixture.write_text(yaml.safe_dump([ui]))
            variables = dict(pi_host=host, pi_release_revision='a' * 12, pi_controller_root=str(COLLECTION))
            run = subprocess.run(['ansible-playbook', '-i', inventory, fixture, '-e', json.dumps(variables),
                                  '-e', '@' + str(COLLECTION / 'group_vars/all/sources.yml')],
                                 cwd=ROOT, capture_output=True, text=True, timeout=40, check=False)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_stats_only_accept_the_requested_device(self):
        stats = {'lab-node': dict(changed=1, failures=0, unreachable=0, rescued=0)}
        self.assertEqual(deploy.changed(stats, 'lab-node'), 1)
        with self.assertRaises(SystemExit):
            deploy.changed(stats, 'other-pi')
