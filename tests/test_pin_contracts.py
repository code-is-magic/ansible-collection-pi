"""Offline release review. Parse literals without running the proposal file."""

import ast
import json
from pathlib import Path
import re
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
MARKERS = {
    "UV": ("github-releases", "astral-sh/uv"),
    "NODE": ("github-tags", "nodejs/node"),
    "PNPM": ("github-releases", "pnpm/pnpm"),
    "TAILSCALE": ("github-tags", "tailscale/tailscale"),
    "WORKSPACE": ("docker", "mcr.microsoft.com/devcontainers/python"),
    "VERIFY": ("docker", "hello-world"),
}
DIGEST = r"[a-f0-9]{64}"


def read_yaml(path):
    return yaml.safe_load((ROOT / path).read_text())


def candidates(source: str) -> dict[str, str]:
    """Require one literal per shared Renovate Python marker and a matching approval."""
    tree = ast.parse(source)
    statements = tree.body[1:] if ast.get_docstring(tree) else tree.body
    pins = {}
    for statement in statements:
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
            raise ValueError("Only literal assignments belong in pin_candidates.py")
        target = statement.targets[0]
        if not isinstance(target, ast.Name) or target.id in pins:
            raise ValueError("Expected one assignment per pin")
        pins[target.id] = ast.literal_eval(statement.value)
    if set(pins) != {*MARKERS, "APPROVED"}:
        raise ValueError("Missing or unexpected pin")
    for key, (datasource, package) in MARKERS.items():
        value = pins[key]
        pattern = (r"v?\d+\.\d+\.\d+" if datasource != "docker" else
                   re.escape(package) + r":[^\s@]+@sha256:" + DIGEST)
        marker = f'# renovate: datasource={datasource} depName={package}\n{key} = "{value}"'
        if not isinstance(value, str) or not re.fullmatch(pattern, value) or source.count(marker) != 1:
            raise ValueError(f"Invalid release marker for {key}")
        if datasource != "docker" and value.startswith("v") != (key != "UV"):
            raise ValueError(f"Incorrect tag prefix for {key}")
    approved = pins.pop("APPROVED")
    if not isinstance(approved, dict) or len(approved) != 5 or not all(
        isinstance(h, str) and re.fullmatch(DIGEST, h) for h in approved.values()
    ):
        raise ValueError("Expected five reviewed SHA256 values")
    for tool in ("UV", "NODE", "PNPM", "TAILSCALE"):
        name = f"{tool.lower()}-{pins[tool].removeprefix('v')}"
        if name not in approved:
            raise ValueError(f"Review the ARM64 checksum for {name}")
    return {**pins, **approved}


class PinContracts(unittest.TestCase):
    source = (ROOT / "pin_candidates.py").read_text()

    def setUp(self):
        self.pins = candidates(self.source)

    def test_incomplete_proposals_stop(self):
        for tool in ("UV", "NODE", "PNPM", "TAILSCALE"):
            with self.subTest(tool=tool), self.assertRaisesRegex(ValueError, "checksum"):
                update = ("v" if tool != "UV" else "") + "999.0.0"
                candidates(self.source.replace(f'{tool} = "{self.pins[tool]}"', f'{tool} = "{update}"'))
        for invalid in (self.source.replace("# renovate:", "# disabled:", 1),
                        self.source + "\nUV = 'bad'", self.source + "\nrun()"):
            with self.assertRaises(ValueError):
                candidates(invalid)

    def test_language_archives_and_symlinks(self):
        uv, node, pnpm = (self.pins[k] for k in ("UV", "NODE", "PNPM"))
        expected = {
            f"uv-{uv}": (f"https://github.com/astral-sh/uv/releases/download/{uv}/uv-aarch64-unknown-linux-gnu.tar.gz", ["uv", "uvx"]),
            f"node-{node[1:]}": (f"https://nodejs.org/dist/{node}/node-{node}-linux-arm64.tar.xz", ["bin/node", "bin/npm", "bin/npx"]),
            f"pnpm-{pnpm[1:]}": (f"https://github.com/pnpm/pnpm/releases/download/{pnpm}/pnpm-linux-arm64.tar.gz", ["pnpm"]),
        }
        install, = [task for task in read_yaml("roles/pi_languages/tasks/main.yml")
                    if "releases" in task.get("vars", {})]
        releases = install["vars"]["releases"]
        self.assertCountEqual([r["name"] for r in releases], expected)
        for release in releases:
            name = release["name"]
            url, commands = expected[name]
            self.assertEqual(release["url"], url)
            self.assertEqual(release["entry"], commands[0])
            self.assertEqual(release["archive"], name + (".tar.xz" if name.startswith("node-") else ".tar.gz"))
            self.assertEqual(release["sha256"], self.pins[name])
        fetch, = [task["ansible.builtin.get_url"] for task in install["block"] if "ansible.builtin.get_url" in task]
        self.assertEqual(fetch["checksum"], "sha256:{{ item.sha256 }}")
        links, = [task["loop"] for task in install["block"] if task.get("ansible.builtin.file", {}).get("state") == "link"]
        self.assertCountEqual(links, [f"{name}/{cmd}" for name in expected for cmd in expected[name][1]])

    def test_media_and_client(self):
        date, = [key.removeprefix("raspios-") for key in self.pins if key.startswith("raspios-")]
        self.assertRegex(date, r"^\d{4}-\d{2}-\d{2}$")
        version = self.pins["TAILSCALE"][1:]
        digest = self.pins[f"tailscale-{version}"]
        host = read_yaml("host_vars/demo-pi.yml")
        self.assertEqual((host["pi_tailscale_version"], host["pi_tailscale_sha256"]), (version, digest))
        client, = [task["ansible.builtin.get_url"] for task in read_yaml("roles/pi_tailscale/tasks/main.yml")
                   if "ansible.builtin.get_url" in task]
        self.assertEqual(client["checksum"], "sha256:{{ pi_tailscale_sha256 }}")
        self.assertEqual(client["url"], "https://pkgs.tailscale.com/stable/tailscale_{{ pi_tailscale_version }}_arm64.tgz")
        build, = [task for task in read_yaml("build.yml")[0]["tasks"] if "ansible.builtin.get_url" in task]
        self.assertEqual(build["ansible.builtin.get_url"]["checksum"], "sha256:{{ item.sha }}")
        self.assertCountEqual(build["loop"], [
            {"file": "ts.tgz", "url": f"https://pkgs.tailscale.com/stable/tailscale_{version}_arm64.tgz", "sha": digest},
            {"file": "base.img.xz", "sha": self.pins[f"raspios-{date}"],
             "url": f"https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-{date}/{date}-raspios-trixie-arm64-lite.img.xz"},
        ])

    def test_immutable_images(self):
        workspace = json.loads((ROOT / "templates/python-dev/.devcontainer/devcontainer.json").read_text())
        self.assertEqual(workspace["image"], self.pins["WORKSPACE"])
        self.assertRegex(self.pins["VERIFY"], "^hello-world:latest@sha256:" + DIGEST + "$")
        verify = read_yaml("playbooks/verify.yml")[0]["roles"][0]["pi_verify_image"]
        self.assertEqual(verify, self.pins["VERIFY"].replace(":latest@", "@"))
        base = (ROOT / "roles/speedtest/files/image/Dockerfile").read_text().splitlines()[0]
        self.assertRegex(base, r"^FROM python:[^@ ]+@sha256:" + DIGEST + "$")
