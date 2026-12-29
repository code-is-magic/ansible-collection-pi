"""Check standalone navigation, fixture privacy and fail-closed configuration."""
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import yaml

import wifi_source
from plugins.filter.pi_payload import Target


ROOT = Path(__file__).resolve().parents[1]


class Standalone(unittest.TestCase):
    def test_links_and_guide(self):
        pages = [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]
        for page in pages:
            for href in re.findall(r"\]\(([^)\s]+)\)", page.read_text()):
                path = (page.parent / href.partition("#")[0]).resolve()
                self.assertTrue(path.is_relative_to(ROOT) and path.exists())
        guide = (ROOT / "docs/guide.md").read_text()
        for key, row in json.loads((ROOT / "ui/catalog.json").read_text()).items():
            self.assertIn(f"## {key} {row['title']}", guide)
        architecture = (ROOT / "docs/architecture.md").read_text()
        for name in json.loads((ROOT / "roles/pi_ui/files/deploy-scopes.json").read_text()):
            self.assertIn(f"`{name}`", architecture)
        for role in (ROOT / "roles").iterdir():
            if role.is_dir():
                self.assertIn(f"../roles/{role.name}/", architecture)

    def test_no_live_inventory(self):
        config = yaml.safe_load((ROOT / "host_vars/demo-pi.yml").read_text())
        self.assertNotIn("pi_target_enabled", config)
        self.assertIn("offline.invalid", config["ansible_host"])
        self.assertIn("profile_required", config["ansible_connection"])
        self.assertTrue(config["pi_target"]["control_hostname"].endswith(".example.org"))
        self.assertTrue(config["pi_target"]["magic_dns"].endswith(".example.org"))

    def test_fixture_ip_forbidden_for_live_target(self):
        config = yaml.safe_load((ROOT / "host_vars/demo-pi.yml").read_text())
        Target.parse(config["pi_target"])
        with self.assertRaises(ValueError):
            Target.parse(dict(config["pi_target"], hostname="demo-pi"))

    def test_local_build_asserts_explicit_target(self):
        first = yaml.safe_load((ROOT / "playbooks/ui.yml").read_text())[0]
        self.assertEqual(first["hosts"], "localhost")
        checks = first["tasks"][0]["ansible.builtin.assert"]["that"]
        self.assertIn("hostvars[pi_host | default('demo-pi')].pi_target_enabled | default(false)", checks)

    def test_explicit_input_only(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(SystemExit):
            wifi_source.read_wifi()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fixture"
            with patch.dict(os.environ, PI_WIFI_FILE=str(path)):
                path.write_text(json.dumps(dict(ssid="demo", password="test" * 3)))
                path.chmod(0o644)
                with self.assertRaises(SystemExit):
                    wifi_source.read_wifi()
                path.chmod(0o600)
                self.assertEqual(wifi_source.read_wifi(), ("demo", "test" * 3))
                path.write_text("{}")
                with self.assertRaises(SystemExit):
                    wifi_source.read_wifi()
