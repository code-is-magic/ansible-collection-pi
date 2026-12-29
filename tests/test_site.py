"""Parse the real graph and simulate ledger calls. Never connect to the inventory host."""
import contextlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

import deploy
from payload_fixture import controller_sources, render_file

ROOT = deploy.ROOT
SCOPES = json.loads(deploy.SCOPES.read_text())


def plan(*flags):
    return subprocess.run(["ansible-playbook", "-i", "inventory.yml", "site.yml",
                           "--list-tasks", "--list-hosts", *flags], check=True, cwd=ROOT,
                          capture_output=True, text=True, timeout=30).stdout


def tasks(output):
    return [(name.strip(), set(tags.replace(" ", "").split(",")))
            for name, tags in re.findall(r"^      (.+?)\s+TAGS: \[([^\]]*)\]", output, re.M)]


class Site(unittest.TestCase):
    def test_default_health_and_exact_inventory(self):
        output = plan()
        self.assertEqual([name for name, unused_tags in tasks(output)], [
            "Require the approved Pi and existing tailnet identity",
            "code_is_magic.pi.pi_health : Verify fresh SSH, root access, services and root filesystem headroom",
            "code_is_magic.pi.pi_health : Check that the exporter serves filesystem data over Headscale"])
        self.assertNotIn("localhost", output)
        self.assertIn("demo-pi", output)

    def test_static_bundle_and_scope_isolation(self):
        graph = yaml.safe_load((ROOT / "site.yml").read_text())
        self.assertEqual([entry["ansible.builtin.import_playbook"] for entry in graph[1:]],
                         [f"playbooks/{key}.yml" for key in (*deploy.MANAGED, "health")])
        selected = tasks(plan("--tags", "managed"))
        self.assertEqual(selected[0][1], {"always"})
        combined = []
        for scope in deploy.MANAGED:
            with self.subTest(scope=scope):
                rows = tasks(plan("--tags", scope))
                self.assertGreater(len(rows), 1)
                self.assertEqual(rows[0][1], {"always"})
                self.assertTrue(all({scope, "managed", "never"} <= tags for unused_name, tags in rows[1:]))
                if scope == "fleet":
                    # History, reliability and maintenance each select their own timer set.
                    self.assertEqual(sum(name == "code_is_magic.pi.pi_schedule : Render project timers"
                                         for name, unused_tags in rows), 3)
                combined.extend(rows[1:])
        self.assertEqual(combined, selected[1:])

    def test_cli_and_component_manifest(self):
        paths = {p.stem for p in (ROOT / "playbooks").glob("*.yml")}
        self.assertEqual(paths, set(SCOPES) | {"health", "verify"})
        for scope in SCOPES:
            self.assertEqual(deploy.arguments([scope + ".yml"])[0], scope)
            self.assertEqual(deploy.arguments(["--scope", scope])[0], scope)
            self.assertTrue((ROOT / deploy.play_args(scope)[0]).is_file())
        with contextlib.redirect_stderr(io.StringIO()):
            for args in ([], ["build.yml"], ["flash.yml"], ["--scope", "../flash"],
                         ["ui.yml", "--check"], ["dev.yml", "--scope", "managed"]):
                with self.assertRaises(SystemExit):
                    deploy.arguments(args)

    def test_host_and_template_contracts(self):
        # Controller fixtures use only local template lookups, never an inventory connection.
        inventory = json.loads(subprocess.check_output(
            ["ansible-inventory", "-i", "inventory.yml", "--host", "demo-pi"], cwd=ROOT))
        target = inventory["pi_target"]
        addr = target["tailnet_ipv4"]
        self.assertIn(f"ListenStream={addr}:80", render_file(ROOT / "roles/pi_edge/files/demo-edge.socket", target))
        routes = render_file(ROOT / "roles/pi_proxy/files/routes.yml", target)
        self.assertIn("Host(`" + target["magic_dns"] + "`)", routes)
        self.assertIn(f"Host(`{addr}`)", routes)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "templates.yml"
            tasks = []
            for name, filename, key in (("pi_maintenance", "public-images.json.j2", "devcontainer"),
                                        ("pi_reliability", "reliability.json.j2", "files")):
                role = ROOT / "roles" / name
                template = role / "templates" / filename
                tasks.append({"vars": {"role_path": str(role), "demo_sd_daily_gib": 2, "pi_target": target,
                                       **controller_sources()},
                              "ansible.builtin.assert": {"that": [
                                  f"'{key}' in (lookup('template', '{template}') | from_json)"]}})
            path.write_text(yaml.safe_dump([{"hosts": "localhost", "gather_facts": False, "tasks": tasks}]))
            result = subprocess.run(["ansible-playbook", "-c", "local", "-i", "localhost,", str(path)],
                                    cwd=ROOT, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_example_never_deploys(self):
        with patch.dict("os.environ", PI_DEPLOY_TARGET="demo-pi"), self.assertRaises(SystemExit):
            deploy.require_operator()

    @patch.object(deploy, "verified_runtime", lambda commit: contextlib.nullcontext((ROOT, {})))
    @patch.object(deploy, "require_operator", return_value="demo-pi")
    def test_managed_stops_on_error_and_keeps_successful_phase_log(self, _approved):
        calls = []

        def simulate(argv, **kwargs):
            calls.append(argv)
            if argv[0] == "ssh":
                return subprocess.CompletedProcess(argv, 0)
            stats = {"demo-pi": {"failures": 0, "unreachable": 0, "rescued": 0, "changed": 1}}
            Path(kwargs["env"]["DEMO_DEPLOY_STATS"]).write_text(json.dumps(stats))
            return subprocess.CompletedProcess(argv, int(argv[-1] == "languages"))
        with patch.object(sys, "argv", ["deploy.py", "--scope", "managed"]), \
             patch.object(deploy, "revision", return_value="a" * 12), \
             patch.object(deploy.subprocess, "run", side_effect=simulate):
            with self.assertRaisesRegex(SystemExit, "languages failed"):
                deploy.main()
        self.assertEqual([a[-2:] for a in calls if a[0] != "ssh"],
                         [["--tags", "dev"], ["--tags", "languages"]])
        self.assertEqual([a[-2:] for a in calls if "record" in a], [["dev", "a" * 12]])

    @patch.object(deploy, "verified_runtime", lambda commit: contextlib.nullcontext((ROOT, {})))
    def test_no_ledger_write_for_checks_and_ui(self):
        calls = []

        def simulate(argv, **kwargs):
            calls.append(argv)
            if argv[0] != "ssh":
                stats = {"demo-pi": {"failures": 0, "unreachable": 0, "rescued": 0, "changed": 1}}
                Path(kwargs["env"]["DEMO_DEPLOY_STATS"]).write_text(json.dumps(stats))
            return subprocess.CompletedProcess(argv, 0)
        with patch.object(deploy.subprocess, "run", side_effect=simulate):
            deploy.deploy_scope("ansible-playbook", "ui", "b" * 12, False)
            deploy.deploy_scope("ansible-playbook", "fleet", "b" * 12, True)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][-1], "playbooks/ui.yml")
        self.assertEqual(calls[1][-1], "--check")
