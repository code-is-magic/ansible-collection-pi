"""AU5 controller checks with local-only actions and synthetic data."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml
from jinja2 import TemplateSyntaxError

import deploy
from tools import check

ROOT = deploy.ROOT


class Controller(unittest.TestCase):
    def test_nested_script_and_template_gate(self):
        with tempfile.TemporaryDirectory() as scratch, patch.object(check, "ROOT", Path(scratch)):
            for name, error in (("files/image/tool.py", SyntaxError), ("templates/nested/t.j2", TemplateSyntaxError)):
                candidate = Path(scratch) / "roles/example" / name
                candidate.parent.mkdir(parents=True)
                candidate.write_text("{% if")
                with self.assertRaises(error):
                    check.scripts()
                candidate.unlink()

    def test_local_paths_templates_and_real_callback(self):
        """Use Ansible's actual implicit localhost, host_vars, tags and ledger adapter."""
        with tempfile.TemporaryDirectory() as scratch:
            work = Path(scratch)
            counts = work / "stats.json"
            play = work / "fixture.yml"
            ui = yaml.safe_load((ROOT / "playbooks/ui.yml").read_text())[0]
            directories = [t["ansible.builtin.command"]["chdir"] for t in ui["tasks"]
                           if "ansible.builtin.command" in t]
            self.assertEqual(len(directories), 4)
            host = yaml.safe_load((ROOT / "host_vars/demo-pi.yml").read_text())
            checks = [
                {"ansible.builtin.assert": {"that": [
                    "hostvars['demo-pi'].pi_target.workspace == '/home/fixture/projects'",
                    "hostvars['demo-pi'].pi_target.tailnet_ipv4 == '" + host["pi_target"]["tailnet_ipv4"] + "'",
                    "controller_paths == expected_paths"]},
                 "vars": {"controller_paths": directories,
                          "expected_paths": [str(ROOT), str(ROOT), str(ROOT / "ui"), str(ROOT / "ui/dist")]}}
            ]
            schedule = yaml.safe_load((ROOT / "group_vars/all/schedules.yml").read_text())["pi_schedule"]
            for template, values in (
                ("pi_schedule/templates/timer.j2", dict(item="history", pi_schedule=schedule)),
                ("pi_maintenance/templates/service.j2", dict(item="maintenance")),
                ("speedtest/templates/demo-speedtest.j2", dict(speedtest_user=dict(uid=500, group=501),
                                                               speedtest_image="example:1")),
            ):
                checks.append({"ansible.builtin.template": {"src": str(ROOT / "roles" / template),
                               "dest": str(work / Path(template).stem)}, "vars": values})
            checks.append({"ansible.builtin.debug": {"msg": "synthetic-hidden-value"}, "no_log": True})
            play.write_text(yaml.safe_dump([dict(hosts="localhost", connection="local",
                                                 gather_facts=False, tasks=checks, tags=["never", "fixture"])]))
            env = dict(os.environ, ANSIBLE_CALLBACK_PLUGINS=str(ROOT / "tools/deploy_callbacks"),
                       ANSIBLE_CALLBACKS_ENABLED="demo_deployment", DEMO_DEPLOY_STATS=str(counts))
            result = subprocess.run(["ansible-playbook", "-i", "inventory.yml", str(play), "--tags", "fixture"],
                                    env=env, cwd=ROOT, timeout=45, capture_output=True, text=True, check=False)
            self.assertNotIn("synthetic-hidden-value", result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            stats = json.loads(counts.read_text())
            self.assertEqual(set(stats), {"localhost"})
            self.assertEqual(stats["localhost"]["changed"], 3)
            self.assertTrue(all(isinstance(value, int) and not isinstance(value, bool) for value in stats["localhost"].values()))
            with self.assertRaisesRegex(SystemExit, "Expected one Pi deployment"):
                deploy.changed(stats)
            self.assertIn("OnCalendar=" + schedule["history"]["calendar"], (work / "timer").read_text())
            self.assertIn("TimeoutStartSec=45min", (work / "service").read_text())
            self.assertIn("500:501", (work / "demo-speedtest").read_text())
            subprocess.run(["sh", "-n", str(work / "demo-speedtest")], check=True)
