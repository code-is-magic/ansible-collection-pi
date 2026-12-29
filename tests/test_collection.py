"""Validate the installed distribution without controller-local roles or filters."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

from tools import namespace


ROOT = Path(__file__).resolve().parents[1]
COLLECTION = Path("ansible_collections/code_is_magic/pi")
INSTALLED = ROOT / ".collections" / COLLECTION


class Collection(unittest.TestCase):
    def test_archive_identity_and_dependencies(self):
        metadata = json.loads((INSTALLED / "MANIFEST.json").read_text())["collection_info"]
        self.assertEqual((metadata["namespace"], metadata["name"]), ("code_is_magic", "pi"))
        artifact = ROOT / "dist" / f"code_is_magic-pi-{metadata['version']}.tar.gz"
        self.assertEqual(Path(str(artifact) + ".sha256").read_text(),
                         f"{sha256(artifact.read_bytes()).hexdigest()}  {artifact.name}\n")
        self.assertEqual(metadata["dependencies"], {})
        for name in ("site.yml", "group_vars/all/sources.yml", "docs/guide.md", "ui/package-lock.json",
                     "plugins/filter/pi_payload.py", "templates/python-dev/.devcontainer/devcontainer.json",
                     "tools/namespace.py", "tests/test_ui_catalog.py"):
            self.assertEqual((INSTALLED / name).read_bytes(), (ROOT / name).read_bytes())

    def test_installed_roles_and_filters(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            dest = root / COLLECTION
            shutil.copytree(INSTALLED, dest, ignore=shutil.ignore_patterns("__pycache__"))
            env = dict(os.environ, ANSIBLE_COLLECTIONS_PATH=str(root),
                       ANSIBLE_ROLES_PATH=str(root / "absent"), ANSIBLE_COLLECTIONS_SCAN_SYS_PATH="false",
                       ANSIBLE_CONFIG=str(root / "ansible.cfg"), PIP_NO_INDEX="1", ANSIBLE_NOCOLOR="1")
            (root / "ansible.cfg").write_text("[defaults]\n")

            def run(*args, cwd=root):
                proc = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True, timeout=45, check=False)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                return proc.stdout
            names = sorted("code_is_magic.pi." + p.parent.parent.name
                           for p in (dest / "roles").glob("*/tasks/main.yml"))
            self.assertEqual(len(names), 26)
            play = root / "roles.yml"
            play.write_text(yaml.safe_dump([dict(hosts="localhost", gather_facts=False, roles=names)]))
            plan = run("ansible-playbook", "-i", "localhost,", "--list-tasks", str(play))
            for name in names:
                self.assertIn(name + " :", plan)
            target = yaml.safe_load((dest / "host_vars/demo-pi.yml").read_text())["pi_target"]
            task = {"ansible.builtin.assert": {"that": [
                "example | code_is_magic.pi.pi_validate_target",
                "('@@pi.user@@' | code_is_magic.pi.pi_render(example)) == example.user"]}}
            play.write_text(yaml.safe_dump([dict(hosts="localhost", connection="local", gather_facts=False,
                                                 vars=dict(example=target), tasks=[task])]))
            run("ansible-playbook", "-i", "localhost,", str(play))
            for plugin in ("pi_render", "pi_validate_target"):
                run("ansible-doc", "-t", "filter", "code_is_magic.pi." + plugin)
            result = run("ansible-test", "sanity", "--local", "--test", "compile", "--python", "3.14", cwd=dest)
            self.assertIn('Running sanity test "compile"', result)

    def test_namespace_mapping(self):
        self.assertEqual(namespace.render_name("roles/pi_ui/files/demo-ui", "lab2"),
                         "roles/pi_ui/files/lab2-ui")
        template = "demo-pi demo_pi DEMO_PI Demo Pi Demo-Pi @@pi.user@@"
        self.assertEqual(namespace.render_text(template, "demo"), template)
        self.assertEqual(namespace.render_text(template, "lab"),
                         "lab-pi lab_pi LAB_PI Lab Pi Lab-Pi @@pi.user@@")
        for invalid in ("../x", "/x", "x//b", "a\\b", "./sample", "", "."):
            with self.assertRaises(ValueError):
                namespace.render_name(invalid, "demo")
        for invalid in ("", "9bad", "shell;", "bad-input", "demo\n", "a" * 32):
            with self.assertRaises(ValueError):
                namespace.render_text(template, invalid)
