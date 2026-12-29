"""Check fixed public Pi routes without logging response bodies."""
from contextlib import closing
from http.client import HTTPConnection
import json
import math
import socket

IP = '@@pi.tailnet_ipv4@@'
FQDN = '@@pi.magic_dns@@'
RESULT = '/speedtest/latest.json'


def require(condition, label):
    if not condition:
        raise ValueError(f'Invalid Pi proxy response for {label}')


def fetch(destination, host, path, method='GET', expected=(200,)):
    with closing(HTTPConnection(destination, timeout=8)) as connection:
        connection.request(method, path, headers={'Host': host})
        response = connection.getresponse()
        require(response.status in expected, f'{method} {path} (HTTP {response.status})')
        data = response.read(2**21 + 1)
        require(len(data) <= 2**21, path)
        return data


def validate_speed(data):
    result = json.loads(data)
    require(isinstance(result, dict) and set(result) == {
        'completed_at', 'latency_ms', 'download_mbps', 'upload_mbps'}, RESULT)
    for name in ('latency_ms', 'download_mbps', 'upload_mbps'):
        value = result[name]
        require(type(value) in (float, int) and math.isfinite(value) and value >= 0, name)
    require(isinstance(result['completed_at'], str) and result['completed_at'], 'completion time')


def main():
    require(socket.gethostbyname(FQDN) == IP, 'Pi MagicDNS')
    for host in (IP, FQDN, '@@pi.hostname@@'):
        require(b'@@pi.hostname@@' in fetch(IP, host, '/'), host)
        status = json.loads(fetch(IP, host, '/api/status'))
        require(isinstance(status.get('ts'), int) and not isinstance(status['ts'], bool) and status.get('timers'), 'UI status')
    validate_speed(fetch(IP, FQDN, RESULT))
    require(b'node_filesystem_avail_bytes' in fetch(IP, FQDN, '/metrics'), 'metrics')
    for path in (RESULT, '/metrics'):
        fetch(IP, FQDN, path, 'HEAD')
        fetch(IP, FQDN, path, 'POST', (404, 405))
        fetch(IP, IP, path, expected=(404, 405))
        fetch(IP, FQDN, path + '/', expected=(404, 405))
    fetch(IP, 'other.invalid', '/', expected=(404, 405))
    print('Pi dashboard, status, published result, metrics and route policy passed')


if __name__ == '__main__':
    main()
