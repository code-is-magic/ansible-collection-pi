"""Exercise the scheduler preflight with local synthetic paths, never the inventory."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


class Schedule(unittest.TestCase):
    def test_optional_services(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            schedule = yaml.safe_load((ROOT / "group_vars/all/schedules.yml").read_text())["pi_schedule"]
            tasks = yaml.safe_load((ROOT / "roles/pi_schedule/tasks/main.yml").read_text())[:4]
            tasks[1]["ansible.builtin.stat"]["path"] = temp + "/demo-{{ item }}.service"
            for key, row in schedule.items():
                if "executable" in row:
                    row["executable"] = str(directory / key)
            (directory / "demo-reliability.service").touch()
            schedule["reliability"]["executable"] = "/bin/sh"
            (directory / "inventory.yml").write_text(yaml.safe_dump({
                "all": {"hosts": {"demo-pi": {"ansible_connection": "local"}}}
            }))

            def check(jobs=None):
                variables = {"pi_schedule": schedule, "pi_target": {"hostname": "demo-pi"}}
                if jobs:
                    variables["scheduled_jobs"] = jobs
                play = [{"hosts": "demo-pi", "gather_facts": False, "vars": variables,
                         "tasks": tasks + [{"ansible.builtin.assert": {"that": [
                             "pi_schedule_active == ['health', 'history', 'reliability', 'snapshot', 'speedtest']"
                         ]}}]}]
                (directory / "play.yml").write_text(yaml.safe_dump(play, sort_keys=False))
                return subprocess.run(["ansible-playbook", "-i", "inventory.yml", "play.yml"],
                                      cwd=temp, capture_output=True, text=True, timeout=60, check=False)

            result = check()
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            # Explicit selection requires a service even if its program exists.
            schedule["maintenance"]["executable"] = "/bin/sh"
            missing = check(["maintenance"])
            self.assertIn("Require explicitly selected units", missing.stdout)
            self.assertIn("failed=1", missing.stdout)
            self.assertNotIn("Select existing schedules", missing.stdout)
            # A deployed unit with a missing executable is a partial rollout.
            (directory / "demo-containers.service").touch()
            partial = check()
            self.assertIn("failed=1", partial.stdout)
            self.assertNotIn("Select existing schedules", partial.stdout)
