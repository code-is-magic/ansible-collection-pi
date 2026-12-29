"""Confirm private proxy behavior without exposing data in the controller logs."""
from http.client import HTTPConnection
import json
from pathlib import Path

HOST = "@@pi.magic_dns@@"
SPEED = "/speedtest/latest.json"


def check(path, *, host=HOST, method="GET", status=200):
    conn = HTTPConnection("@@pi.bridge_proxy@@", 8080, timeout=16)
    try:
        conn.request(method, path, headers={"Host": host})
        with conn.getresponse() as response:
            if response.status != status:
                raise SystemExit(f"Unexpected {response.status} on {method} {host}{path}")
            return response.read(4 * 1024 * 1024)
    finally:
        conn.close()


def main():
    for host in (HOST, "@@pi.tailnet_ipv4@@", "@@pi.hostname@@"):
        if b'id="content"' not in check("/", host=host):
            raise SystemExit("Missing dashboard markup")
    if not json.loads(check("/api/status")).get("ts"):
        raise SystemExit("Dashboard data missing")
    if b"node_filesystem_avail_bytes" not in check("/metrics"):
        raise SystemExit("Exporter metric missing")
    if check(SPEED) != Path("/var/lib/demo-published/speedtest/latest.json").read_bytes():
        raise SystemExit("Published speed test mismatch")
    for path in ("/metrics", SPEED):
        check(path, method="HEAD")
        check(path, method="POST", status=404)
        check(path, host="@@pi.tailnet_ipv4@@", status=404)
        check(path, host="other.invalid", status=404)
        check(path + "/", status=404)
    check("/dashboard/", status=404)
    check("/speedtest/", status=404)


if __name__ == "__main__":
    main()
