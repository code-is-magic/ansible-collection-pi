"""Project checks. No inventory play execution or device access."""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise SystemExit(reason)


def dependencies(docker: bool) -> None:
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        name, _, pin = line.partition("==")
        try:
            actual = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            raise SystemExit(f"Missing {name}. Run make controller-setup.") from None
        require(actual == pin, f"Expected {name}=={pin}. Run make controller-setup.")
    for tool in ["sh", "bash", "curl", "xz", "node", "npm"] + (["docker"] if docker else []):
        require(shutil.which(tool) is not None, f"Missing required command {tool}")
    for tool in ("ansible-inventory", "ansible-playbook"):
        require(os.access(Path(sys.executable).with_name(tool), os.X_OK),
                f"Missing {tool} beside project Python. Run make controller-setup.")
    if docker:
        endpoint = os.environ.get("DOCKER_HOST") or subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True)
        require(endpoint.startswith("unix://") and not os.environ.get("DOCKER_CONTEXT"),
                "Docker routing test requires a local Unix socket and no DOCKER_CONTEXT override")
        subprocess.run(["docker", "compose", "version"], check=True)


def validate_inventory(inventory: dict) -> None:
    hosts = inventory.get("_meta", {}).get("hostvars", {})
    require(set(hosts) == {"demo-pi"}, "Inventory must resolve to demo-pi only")
    pi = hosts["demo-pi"]
    require(pi.get("ansible_user") == "{{ pi_target.user }}" and
            pi.get("pi_target", {}).get("hostname") == "fixture-pi" and
            pi.get("pi_target", {}).get("user") == "fixture" and
            "pi_target_enabled" not in pi and
            pi.get("ansible_python_interpreter") == "/usr/bin/python3" and
            pi.get("ansible_connection") == "{{ 'ssh' if pi_target_enabled | default(false) and pi_target.hostname == inventory_hostname else 'profile_required' }}" and
            pi.get("ansible_host") == "{{ inventory_hostname if pi_target_enabled | default(false) and pi_target.hostname == inventory_hostname else 'offline.invalid' }}" and
            pi.get("ansible_ssh_common_args", "").split() ==
            ["-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes"],
            "Inventory requires an offline fixture and strict private SSH settings")


def ansible() -> None:
    inventory = subprocess.check_output(["ansible-inventory", "-i", "inventory.yml", "--list"])
    validate_inventory(json.loads(inventory))
    plays = sorted(str(path.relative_to(ROOT)) for pattern in ("*.yml", "playbooks/**/*.yml")
                   for path in ROOT.glob(pattern) if path.name not in ("inventory.yml", "galaxy.yml", ".copier-answers.yml", "zizmor.yml"))
    require(bool(plays), "Missing Ansible plays")
    subprocess.run(["ansible-playbook", "-i", "inventory.yml", "--syntax-check", *plays], check=True)


def scripts() -> None:
    # Parse role templates before deployment. Rendered lookups and generated shell
    # syntax are exercised with the synthetic controller inventory in test_controller.
    from jinja2 import Environment
    parser = Environment()
    for path in ROOT.glob("roles/*/templates/**/*.j2"):
        parser.parse(path.read_text(), name=str(path), filename=str(path))
    for pattern in ("*.py", "*.sh", "plugins/**/*.py", "tools/**/*.py", "roles/*/files/**/*"):
        for path in ROOT.glob(pattern):
            if (not path.is_file() or path.is_symlink() or path.name.startswith('.env')
                    or '__pycache__' in path.parts):
                continue
            raw = path.read_bytes()
            header = raw.partition(b"\n")[0]
            if path.suffix == ".py" or header.startswith(b"#!/usr/bin/python"):
                compile(raw, str(path), "exec")
            elif header in (b"#!/bin/sh", b"#!/bin/bash"):
                subprocess.run([header[2:].decode(), "-n", str(path)], check=True)


def python_tests(docker: bool) -> None:
    require((ROOT / "tests/test_ui_catalog.py").is_file(), "Missing dashboard Guide tests")
    os.environ["PI_PROXY_FIXTURE"] = "1" if docker else "0"
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner().run(suite)
    require(result.wasSuccessful() and result.testsRun > 0, "Python tests failed or empty")
    expected = set() if docker else {"test_proxy.Proxy.test_routing"}
    require({test.id() for test, _ in result.skipped} == expected, "Unexpected Python test skips")
    if not docker:
        print("Docker routing fixture excluded. Run make check-full to include it.", flush=True)


def dashboard() -> None:
    require(any((UI / "tests").glob("*.test.js")), "Missing dashboard tests")
    for command in (["npm", "ci", "--engine-strict", "--ignore-scripts", "--no-audit", "--no-fund"],
                    ["npm", "test"], ["npm", "run", "build"]):
        subprocess.run(command, cwd=UI, check=True)
    subprocess.run([sys.executable, str(ROOT / "ui_release.py")], cwd=UI / "dist", check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
    dependencies(args.docker)
    ansible()
    scripts()
    python_tests(args.docker)
    dashboard()


if __name__ == "__main__":
    main()
