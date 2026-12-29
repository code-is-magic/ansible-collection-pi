from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from payload_fixture import TARGET, run_payload
from ipaddress import IPv4Address
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from ui_release import release_id

UI = run_payload(str(Path(__file__).parents[1] / "roles/pi_ui/files/demo-ui"))
GLOBALS = UI["main"].__globals__


class Dashboard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "site"
        self.root.mkdir()
        (self.root / "index.html").write_text("dashboard")
        (self.root / "assets").mkdir()
        (self.root / "assets/main-1.js").write_text("main")
        self.patch = patch.dict(GLOBALS, SITE=self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.server = UI["Server"](("", 0), UI["Handler"], bind_and_activate=False)
        self.server.socket.close()
        self.server.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.socket.bind(("127.0.0.1", 0))
        self.server.socket.listen()
        self.server.cache = UI["Cache"]()
        self.addCleanup(self.server.server_close)

    def start(self):
        self.assertFalse(self.server.verify_request(None, (TARGET["bridge_gateway"], 80)))
        self.assertTrue(self.server.verify_request(None, (str(IPv4Address(TARGET["tailnet_ipv4"]) + 1), 80)))
        self.server.verify_request = lambda request, address: True
        self.assertEqual(self.server.timeout, 90)
        self.server.timeout = 0.3

        def handle():
            while not self.server.idle:
                self.server.handle_request()

        worker = threading.Thread(target=handle, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        return worker

    def fetch(self, path, host="fixture-pi", method="GET"):
        with closing(HTTPConnection(*self.server.socket.getsockname(), timeout=2)) as conn:
            conn.request(method, path, headers={"Host": host})
            response = conn.getresponse()
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
            return response.status, response.read()

    def test_site_and_idle_exit(self):
        worker = self.start()
        self.assertEqual(self.fetch("/", "fixture-pi.mesh.example.org:80"), (200, b"dashboard"))
        self.assertEqual(self.fetch("/assets/main-1.js", TARGET["tailnet_ipv4"]), (200, b"main"))
        self.assertEqual(self.fetch("/", method="HEAD"), (200, b""))
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertTrue(self.server.idle)

    def test_restricted_routes(self):
        self.start()
        (self.root / "assets/link.js").symlink_to(Path(__file__))
        for path in ("/.env", "/index.html/..", "/assets/link.js", "/../etc/passwd",
                     "/assets/%2e%2e/secret.js", "/assets/", "/api/status/details", "/api/file"):
            self.assertEqual(self.fetch(path)[0], 404)
        self.assertEqual(self.fetch("/api/status", "other.test")[0], 403)
        self.assertEqual(self.fetch("/api/status", method="POST")[0], 501)

    def test_coalesced_requests_and_failure(self):
        self.start()

        def slow():
            time.sleep(0.08)
            return b'{"ts":123}'
        collector = Mock(side_effect=slow)
        with patch.dict(GLOBALS, collect=collector):
            with ThreadPoolExecutor(4) as pool:
                results = list(pool.map(self.fetch, ["/api/status"] * 4))
            self.assertEqual(results, [(200, b'{"ts":123}')] * 4)
            collector.assert_called_once_with()
        self.server.cache.expires = 0
        broken = Mock(side_effect=TimeoutError)
        with patch.dict(GLOBALS, collect=broken), self.assertLogs(level="WARNING"):
            self.assertEqual(self.fetch("/api/status")[0], 503)
            self.assertEqual(self.fetch("/api/status")[0], 503)
            broken.assert_called_once_with()

    def test_private_socket_no_request_body(self):
        address = str(self.root.parent / "test.sock")
        with socket.socket(socket.AF_UNIX) as listener, patch.dict(GLOBALS, SOCKET=address):
            listener.bind(address)
            listener.listen()

            def deliver(body):
                with listener.accept()[0] as connection:
                    connection.sendall(body)
                    connection.shutdown(socket.SHUT_WR)
                    return connection.recv(32)
            with ThreadPoolExecutor(1) as pool:
                sent = pool.submit(deliver, b'{"ts":123}')
                self.assertEqual(UI["collect"](), b'{"ts":123}')
                self.assertEqual(sent.result(), b"")
                sent = pool.submit(deliver, b'{"ts":"bad"}')
                with self.assertRaises(ValueError):
                    UI["collect"]()
                self.assertEqual(sent.result(), b"")

    def test_build_rejects_unwanted_files(self):
        original = release_id(self.root)
        (self.root / "index.html").write_text("updated")
        self.assertNotEqual(release_id(self.root), original)
        (self.root / "assets/bad.js").symlink_to(Path(__file__))
        with self.assertRaises(ValueError):
            release_id(self.root)
        (self.root / "assets/bad.js").unlink()
        (self.root / "bad.map").touch()
        with self.assertRaises(ValueError):
            release_id(self.root)
