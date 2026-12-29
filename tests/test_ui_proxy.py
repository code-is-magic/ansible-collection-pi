"""Offline interface and dashboard transport contract checks."""
from pathlib import Path
from payload_fixture import TARGET, render_file, run_payload
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
UI = run_payload(str(ROOT / 'roles/pi_ui/files/demo-ui'))
EDGE = ROOT / 'roles/pi_edge/files'
CHECK = run_payload(str(EDGE / 'check_edge.py'))


class DashboardProxy(unittest.TestCase):
    def test_private_http_without_client_ip(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / 'index.html').write_text('fixture-pi')
            name = str(root / 'http.sock')
            with UI['Server'](name, UI['Handler'], bind_and_activate=False) as server:
                server.socket.bind(name)
                server.socket.listen()
                server.timeout = 2
                with patch.dict(UI['main'].__globals__, SITE=root):
                    for host, response in [('fixture-pi', b'200 OK'), ('bad.invalid', b'403 Forbidden')]:
                        worker = threading.Thread(target=server.handle_request)
                        worker.start()
                        with socket.socket(socket.AF_UNIX) as client:
                            client.settimeout(2)
                            client.connect(name)
                            client.sendall(f'GET / HTTP/1.0\r\nHost: {host}\r\n\r\n'.encode())
                            with client.makefile('rb') as stream:
                                output = stream.read()
                            self.assertIn(response, output)
                        worker.join(2)
                        self.assertFalse(worker.is_alive())

    def test_listener_ownership_and_scope(self):
        unit = render_file(EDGE / 'demo-edge.socket')
        self.assertEqual([x for x in unit.splitlines() if x.startswith('Listen')],
                         [f"ListenStream={TARGET['tailnet_ipv4']}:80"])
        self.assertIn('BindToDevice=tailscale0', unit)
        self.assertIn('sys-subsystem-net-devices-tailscale0.device', unit)
        self.assertIn(f"--exit-idle-time=90s {TARGET['bridge_proxy']}:8080",
                      render_file(EDGE / 'demo-edge.service'))
        backend = (ROOT / 'roles/pi_ui/files/demo-ui-backend.socket').read_text()
        self.assertIn('ListenStream=/run/demo-ui-backend/http.sock', backend)
        self.assertIn('SocketMode=0660', backend)
        self.assertIn('SocketGroup=nogroup', backend)

    def test_switch_order_and_failback(self):
        control = (EDGE / 'demo-edge-control').read_text()
        self.assertLess(control.index('--on-active=120s'), control.index('stop demo-ui.socket'))
        self.assertLess(control.index('start demo-edge.socket'), control.index('disable demo-ui.socket'))
        self.assertLess(control.index('enable --now demo-ui.socket'),
                        control.index('disable --now demo-proxy.service'))
        for unrelated in ('tailscaled.service', 'docker.service', 'demo-speedtest', 'demo-history'):
            self.assertNotIn(unrelated, control)

    def test_speed_schema(self):
        payload = b'{"completed_at":"2026-12-28T08:00:01+00:00","latency_ms":0,"download_mbps":1,"upload_mbps":2}'
        CHECK['validate_speed'](payload)
        for bad in [payload.replace(b':2}', b':true}'), payload.replace(b':2}', b':-1}'),
                    payload.replace(b':2}', b':NaN}'), payload.replace(b':2}', b':2,"other":0}')]:
            with self.assertRaises(ValueError):
                CHECK['validate_speed'](bad)

    def test_controller_checks_positive_and_negative_paths(self):
        seen = []

        def response(ip, host, path, method='GET', expected=(200,)):
            self.assertEqual(ip, CHECK['IP'])
            seen.append((host, path, method, expected))
            if method != 'GET' or expected != (200,):
                return b''
            return {'/': b'fixture-pi', '/api/status': b'{"ts":1,"timers":[1]}',
                    '/metrics': b'node_filesystem_avail_bytes', CHECK['RESULT']:
                        b'{"completed_at":"today","latency_ms":0,"download_mbps":1,"upload_mbps":2}'}[path]
        with patch.dict(CHECK['main'].__globals__, fetch=response), patch.object(
                socket, 'gethostbyname', return_value=CHECK['IP']):
            CHECK['main']()
        for path in (CHECK['RESULT'], '/metrics'):
            self.assertIn((CHECK['FQDN'], path, 'HEAD', (200,)), seen)
            self.assertIn((CHECK['IP'], path, 'GET', (404, 405)), seen)
            self.assertIn((CHECK['FQDN'], path, 'POST', (404, 405)), seen)
