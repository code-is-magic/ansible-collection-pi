"""Protect the hosted workflow and offline scenario boundaries."""
from pathlib import Path
import re
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


class Automation(unittest.TestCase):
    def test_read_only_workflow(self):
        text = (ROOT / ".github/workflows/check.yml").read_text()
        # BaseLoader preserves GitHub's unquoted on key as text.
        workflow = yaml.load(text, Loader=yaml.BaseLoader)
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        self.assertEqual(workflow["on"], {"pull_request": "", "push": {"branches": ["main"]}})
        self.assertEqual(list(workflow["jobs"]), ["check"])
        job = workflow["jobs"]["check"]
        self.assertEqual(job["runs-on"], "ubuntu-24.04")
        self.assertNotIn("permissions", job)
        self.assertNotIn("secrets.", text)
        self.assertEqual([step["run"].strip() for step in job["steps"] if "run" in step],
                         ["uv python install 3.14\nmake setup-dev", "make ci", "make collection-release"])
        actions = [step for step in job["steps"] if "uses" in step]
        self.assertEqual([step["uses"].split("@")[0] for step in actions],
                         ["actions/checkout", "astral-sh/setup-uv", "actions/setup-node"])
        for step in actions:
            self.assertRegex(step["uses"], r"@[a-f0-9]{40}$")
        self.assertEqual(actions[0]["with"]["persist-credentials"], "false")

    def test_molecule_local_only(self):
        for name in ("workspace", "client"):
            root = ROOT / "molecule" / name
            hosts = "editor-a,editor-b" if name == "workspace" else "localhost"
            config = yaml.safe_load((root / "molecule.yml").read_text())
            self.assertEqual(config["scenario"]["test_sequence"],
                             ["syntax", "converge", "idempotence", "verify"])
            self.assertEqual(config["ansible"]["executor"]["args"]["ansible_playbook"],
                             [f"--inventory={hosts},", "--connection=local"])
            for path in ("converge.yml", "verify.yml"):
                plays = yaml.safe_load((root / path).read_text())
                for play in plays:
                    self.assertEqual(play["hosts"], hosts)
                    self.assertEqual(play["connection"], "local")
                    self.assertFalse(play.get("become"))

    def test_dev_lock_retains_controller_pins(self):
        def pinned(filename):
            return set(re.findall(r"^[-a-zA-Z0-9_.]+==[^\s;]+", (ROOT / filename).read_text(), re.M))
        self.assertTrue(pinned("requirements.txt") <= pinned("requirements-dev.txt"))
        self.assertTrue(pinned("requirements-dev.in") <= pinned("requirements-dev.txt"))
