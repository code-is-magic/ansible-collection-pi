"""Literal payload rendering and the dashboard projection use disposable targets."""
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

from plugins.filter.pi_payload import pi_render, pi_validate_target
from payload_fixture import controller_sources, ROOT, TARGET, render_file, role_sources, run_payload


# Exercise a different tailnet prefix and a disjoint bridge based on the synthetic inventory.
BRIDGE = IPv4Network(TARGET["bridge_subnet"])
ALTERNATE_BRIDGE = IPv4Network((BRIDGE.network_address + 256, BRIDGE.prefixlen))
ALTERNATE_IP = IPv4Address(TARGET["tailnet_ipv4"]) + (1 << 16)
ALTERNATE = dict(TARGET, hostname="sample-pi", user="operator", workspace="/home/operator/project",
                 magic_dns="sample-pi.mesh.example", tailnet_ipv4=str(ALTERNATE_IP),
                 control_hostname="control.example", control_ipv4="203.0.113.23", control_port=443,
                 bridge_subnet=str(ALTERNATE_BRIDGE), bridge_gateway=str(ALTERNATE_BRIDGE[1]),
                 bridge_proxy=str(ALTERNATE_BRIDGE[2]), bridge_files=str(ALTERNATE_BRIDGE[3]), timezone="Europe/London")


class Payloads(unittest.TestCase):
    def test_bytecode_is_not_a_payload(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            files = root / "roles/example/files"
            (files / "__pycache__").mkdir(parents=True)
            (files / "__pycache__" / "generated").write_bytes(b"\xff@@pi.user@@")
            (files / "legacy.pyc").write_bytes(b"\xff@@pi.user@@")
            (files / "program").write_text("@@pi.user@@")
            self.assertEqual(list(role_sources("files", root)), [files / "program"])

    def test_validation(self):
        self.assertTrue(pi_validate_target(TARGET))
        for changes in (dict(user="root"), dict(hostname="invalid\n"), dict(control_hostname="name;echo"),
                        dict(magic_dns="*"), dict(workspace="/home/operator/../../root"),
                        dict(workspace="/home/operator/$(id)"), dict(control_port=True),
                        dict(control_port=65536), dict(control_ipv4="0.0.0.0"), dict(timezone="Not/AZone"),
                        dict(bridge_subnet="0.0.0.0/0"), dict(bridge_proxy=str(ALTERNATE_BRIDGE[1])),
                        dict(bridge_gateway=str(ALTERNATE_BRIDGE[0])), dict(bridge_files=str(ALTERNATE_BRIDGE.broadcast_address + 1)),
                        dict(extra="hidden"), dict(tailnet_ipv4="127.0.0.1")):
            with self.subTest(field=next(iter(changes))), self.assertRaises(ValueError):
                pi_render("unchanged", dict(ALTERNATE, **changes))
        for source in ("@@pi.unexpected@@", "@@pi.hostname", "@@pi.__dict__@@"):
            with self.assertRaises(ValueError):
                pi_render(source, TARGET)
        self.assertEqual(pi_render("{{ .Label }}\n", TARGET), "{{ .Label }}\n")

    def test_rendered_scripts_and_units(self):
        for source in role_sources("files"):
            if "@@pi." not in source.read_text():
                continue
            with self.subTest(source=source.name):
                output = render_file(source, ALTERNATE)
                self.assertNotIn("@@pi", output)
                for field in ("user", "workspace", "tailnet_ipv4", "control_hostname", "magic_dns",
                              "bridge_gateway", "bridge_proxy", "bridge_files", "timezone"):
                    self.assertNotIn(TARGET[field], output)
                if source.suffix == ".py" or output.startswith("#!/usr/bin/python"):
                    compile(output, str(source), "exec")
                if output.startswith("#!/bin/bash"):
                    subprocess.run(["bash", "-n"], input=output, text=True, check=True)
                if source.suffix == ".yml":
                    yaml.safe_load(output)
        server = run_payload(ROOT / "roles/pi_ui/files/demo-ui", ALTERNATE)
        self.assertEqual(server["HOSTS"], {"sample-pi", "sample-pi.mesh.example", str(ALTERNATE_IP)})
        self.assertTrue(server["Server"].verify_request(None, None, (str(ALTERNATE_IP + 1), 80)))
        self.assertFalse(server["Server"].verify_request(None, None, (TARGET["tailnet_ipv4"], 80)))
        pin = run_payload(ROOT / "roles/pi_control_pin/files/demo-control-pin", ALTERNATE)
        self.assertIn(b"203.0.113.23 control.example", pin["BLOCK"])
        self.assertIn("User=operator", render_file(ROOT / "roles/pi_schedule/files/demo-speedtest.service", ALTERNATE))

    def test_dashboard_display_defaults(self):
        values = json.loads((ROOT / "ui/display.json").read_text())
        self.assertEqual(values, {k: TARGET[k] for k in ("hostname", "user", "workspace", "timezone")})

    def test_ansible_render_and_fingerprint(self):
        # Verify Ansible's lookup/filter boundary and R6 checksum over the exact deployed text.
        role = ROOT / "roles/pi_reliability"
        script = ROOT / "roles/pi_schedule/files/demo-history"
        expected = sha256(render_file(script, ALTERNATE).encode()).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            play = Path(directory) / "check.yml"
            variables = dict(**controller_sources(), pi_target=ALTERNATE, role_path=str(role), demo_sd_daily_gib=2,
                             source=str(script), template=str(role / "templates/reliability.json.j2"),
                             expected=expected)
            checks = ["pi_target | code_is_magic.pi.pi_validate_target",
                      "(lookup('file',source,rstrip=false) | code_is_magic.pi.pi_render(pi_target) | hash('sha256')) == expected",
                      "(lookup('template',template) | from_json).files['/usr/local/sbin/demo-history'] == expected"]
            play.write_text(yaml.safe_dump([dict(hosts="localhost", gather_facts=False, vars=variables,
                            tasks=[{"ansible.builtin.assert": {"that": checks}}])]))
            result = subprocess.run(["ansible-playbook", "-c", "local", "-i", "localhost,", str(play)],
                                    cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
