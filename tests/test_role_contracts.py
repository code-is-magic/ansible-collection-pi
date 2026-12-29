"""Exercise actual role source expressions against a second host on the controller."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

from payload_fixture import controller_sources, ROOT, render_file, role_sources
from test_payloads import ALTERNATE


def task_rows(tasks):
    for task in tasks:
        yield task
        for section in ("block", "rescue", "always"):
            yield from task_rows(task.get(section, []))


class RoleInputs(unittest.TestCase):
    def test_host_scoped_results_belong_to_the_role(self):
        # Registers and facts survive a role call, including failure paths.
        for source in (ROOT / "roles").glob("*/tasks/*.yml"):
            prefix = source.parents[1].name + "_"
            for task in task_rows(yaml.safe_load(source.read_text())):
                keys = set(task.get("ansible.builtin.set_fact", {})) - {"cacheable"}
                if "register" in task:
                    keys.add(task["register"])
                for key in keys:
                    with self.subTest(role=prefix, variable=key):
                        self.assertTrue(key.startswith(prefix))

    def test_staging_order_and_explicit_sources(self):
        sources = controller_sources()
        expected = {
            "pi_ops_evidence": ["ops", "telemetry", "maintenance", "trends"],
            "pi_recovery_lock": ["demo-restic", "demo-verify", "demo-snapshot", "demo-maintenance"],
        }
        for role, sequence in expected.items():
            tasks = yaml.safe_load((ROOT / "roles" / role / "tasks/main.yml").read_text())
            staging = next(task for task in tasks if task.get("ansible.builtin.copy", {}).get("backup"))
            self.assertEqual([item if isinstance(item, str) else item["program"]
                              for item in staging["loop"]], sequence)
            for name, filename in sources[role + "_sources"].items():
                self.assertTrue(Path(filename).is_file())
                self.assertEqual(Path(filename).name, name if name.startswith("demo-") else "demo-" + name)
        for kind in ("demo-ui", "demo-ui.service", "demo-ui-backend.socket"):
            self.assertTrue((Path(sources["pi_backend_ui_src_dir"]) / kind).is_file())
        for section in ("tasks", "templates"):
            for path in role_sources(section):
                self.assertNotRegex(path.read_text(), r"role_path[^\n]*\.\./")

    def test_derived_sources(self):
        """Render the role arguments without running their privileged actions."""
        expected = {
            sha256(render_file(source, ALTERNATE).encode()).hexdigest(): str(source.relative_to(ROOT))
            for source in role_sources("files")
            if b"@@pi." in source.read_bytes()
        }
        self.assertGreaterEqual(len(expected), 24)
        # Render each role in isolation. A relative sibling lookup must fail here.
        isolated = Path(self.enterContext(tempfile.TemporaryDirectory()))
        checks = []
        for source in sorted((ROOT / "roles").glob("*/tasks/main.yml")):
            original = source.parents[1]
            role = isolated / original.name / "standalone"
            role.mkdir(parents=True)
            if (original / "files").is_dir():
                shutil.copytree(original / "files", role / "files", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            for task in task_rows(yaml.safe_load(source.read_text())):
                content = task.get("ansible.builtin.copy", {}).get("content")
                stdin = task.get("ansible.builtin.command", {})
                if isinstance(stdin, dict) and "stdin" in stdin:
                    content = stdin["stdin"]
                if not content or "pi_render" not in content:
                    continue
                check = {
                    "name": original.name + " / " + task["name"],
                    "vars": {**task.get("vars", {}), "role_path": str(role), "rendered": content},
                    "ansible.builtin.set_fact": {
                        "outputs": "{{ outputs + [rendered | hash('sha256')] }}"
                    },
                }
                if "loop" in task:
                    check["loop"] = task["loop"]
                checks.append(check)
        checks.append({"ansible.builtin.assert": {"that": ["expected | difference(outputs) | length == 0"],
                                                  "fail_msg": "{{ expected | difference(outputs) | map('extract', paths) }}"}})
        variables = dict(**controller_sources(), pi_target=ALTERNATE, expected=list(expected), paths=expected,
                         pi_schedule_active=["speedtest", "history"], outputs=[])
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "render.yml"
            fixture.write_text(yaml.safe_dump([dict(hosts="localhost", gather_facts=False, vars=variables,
                                                    tasks=checks)]))
            result = subprocess.run(["ansible-playbook", "-i", "localhost,", "-c", "local", str(fixture)],
                                    cwd=ROOT, text=True, capture_output=True, timeout=45, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
