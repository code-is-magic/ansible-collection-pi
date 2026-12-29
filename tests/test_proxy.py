"""No host sockets, production data or host ports. Set PI_PROXY_FIXTURE=1 for local ARM64 Docker."""
import json
import os
from pathlib import Path
from payload_fixture import render_file
import subprocess
import tempfile
import unittest

import yaml

FILES = Path(__file__).resolve().parents[1] / "roles/pi_proxy/files"


class Proxy(unittest.TestCase):
    def test_isolation(self):
        config = yaml.safe_load(render_file(FILES / "compose.yml"))
        self.assertTrue(config["networks"]["private"]["internal"])
        self.assertEqual(set(config["services"]), {"files", "traefik"})
        for service in config["services"].values():
            self.assertEqual(service["user"], "65534:65534")
            self.assertTrue(service["read_only"])
            self.assertNotIn("ports", service)
            self.assertEqual(service["cap_drop"], ["ALL"])
            self.assertRegex(service["image"], r"@sha256:[a-f0-9]{64}$")
            for mount in service["volumes"]:
                if isinstance(mount, str):
                    self.assertTrue(mount.endswith(":ro"))
                else:
                    self.assertTrue(mount["read_only"])
                    self.assertIn(mount["source"], {"/run/demo-exporter-backend",
                                  "/run/demo-ui-backend", "/var/lib/demo-published/speedtest"})
        static = yaml.safe_load(render_file(FILES / "traefik.yml"))
        self.assertNotIn("api", static)
        self.assertEqual(set(static["providers"]), {"file"})
        routes = yaml.safe_load(render_file(FILES / "routes.yml"))["http"]
        self.assertEqual(routes["middlewares"]["ingress"]["ipAllowList"]["sourceRange"], ["10.187.43.1/32"])
        for router in routes["routers"].values():
            self.assertEqual(router["middlewares"], ["ingress"])

    @unittest.skipUnless(os.getenv("PI_PROXY_FIXTURE") == "1", "requires local ARM64 fixture images")
    def test_routing(self):
        # A private test client takes the place of the Pi's bridge gateway.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for file in ("routes.yml", "nginx.conf", "traefik.yml", "check.py"):
                (root / file).write_text(render_file(FILES / file))
            route = root / "routes.yml"
            route.write_text(route.read_text().replace("10.187.43.1/32", "10.187.43.4/32"))
            config = yaml.safe_load(render_file(FILES / "compose.yml"))
            config["volumes"] = {}
            volumes = ["./fixture.py:/fixture.py:ro", "./check.py:/check.py:ro"]
            for mount in config["services"]["files"]["volumes"]:
                if isinstance(mount, dict):
                    volume = mount["source"].rsplit("/", 1)[-1]
                    volumes.append(volume + ":" + mount["source"])
                    config["volumes"][volume] = {}
                    mount["source"] = volume
                    mount["type"] = "volume"
                    del mount["bind"]
            config["services"]["client"] = {
                "image": "python:3.13-slim", "command": ["sleep", "180"],
                "networks": {"private": {"ipv4_address": "10.187.43.4"}}, "volumes": volumes,
            }
            (root / "fixture.py").write_text(FIXTURE)
            (root / "compose.yml").write_text(json.dumps(config))
            for fixture in root.iterdir():
                fixture.write_text(fixture.read_text().replace("10.187.43.", "192.0.2."))

            def compose(*args):
                subprocess.run(["docker", "compose", "-p", f"demo-test-{os.getpid()}",
                                "-f", "compose.yml", *args], cwd=root, check=True, timeout=60)
            try:
                compose("up", "--pull", "never", "-d")
                compose("exec", "-T", "client", "python", "/fixture.py")
            finally:
                try:
                    compose("logs", "--tail", "8")
                finally:
                    compose("down", "-v", "--timeout", "3")


FIXTURE = r"""
from check import check, main, SPEED
from pathlib import Path
import socketserver
from http.server import BaseHTTPRequestHandler
import threading
import time
import json

def publish(n):
    root = Path('/var/lib/demo-published/speedtest')
    tmp = root / 'new'
    tmp.write_text(json.dumps({'download_mbps': n}))
    tmp.replace(root / 'latest.json')

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def do_GET(self):
        if 'exporter' in self.server.server_address:
            assert self.path == '/metrics'
            value = b'node_filesystem_avail_bytes 100'
        else:
            assert self.headers['Host'] in ('fixture-pi.mesh.example.org', 'fixture-pi','100.91.8.9')
            value = b'{"ts":123}' if self.path == '/api/status' else b'<div id="content">'
        self.send_response(200)
        self.send_header('Content-Length',str(len(value)))
        self.end_headers()
        self.wfile.write(value)

    do_HEAD = do_GET

for name in ('ui','exporter'):
    server = socketserver.UnixStreamServer(f'/run/demo-{name}-backend/http.sock',Handler)
    Path(server.server_address).chmod(0o666)
    threading.Thread(target=server.serve_forever, daemon=True).start()
publish(10)
time.sleep(2)
main()
assert b'content' in check('/assets/index-ab.js')
publish(20)
assert json.loads(check(SPEED))['download_mbps'] == 20
"""
