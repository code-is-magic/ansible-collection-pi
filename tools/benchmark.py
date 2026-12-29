"""O10. Run a synthetic, isolated dashboard capacity check. No production data."""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import resource
import runpy
import sqlite3
import subprocess
import sys
import time

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
SOURCES = {
    'ui': 'roles/pi_ui/files/demo-ui-data',
    'history': 'roles/pi_schedule/files/demo-history',
    'report': 'roles/pi_reliability/files/demo-report',
    'trends': 'roles/pi_trends/files/demo-trends',
}
DAY = 86400
MIB = 1024**2
LIMITS = dict(seconds=8, rss_bytes=128*MIB, payload_bytes=512*1024)
PYTHON = [os.path.abspath(sys.executable), '-IB', str(SCRIPT)]


def load(name):
    return runpy.run_path(str(ROOT / SOURCES[name]))


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(',', ':'))


def populate_history(base, now):
    api = load('history')
    row = api['Reading'](
        ts=now, boot='synthetic', interface='wlan0', gateway_ms=12.345, internet_ms=123.456,
        dns=True, tailscale=True, temperature_c=53.17, throttle_flags=0,
        cpu_ticks=0, idle_ticks=0, available_kib=3001234, swap_used_kib=100000,
        free_bytes=23456789012, sd_written_bytes=0, storage_errors=0, wlan_rx=0, wlan_tx=0,
        eth_rx=0, eth_tx=0, wifi_discards=0, gateway_probes=(12.345,13.4),
        internet_probes=(123.456,111.23), dns_ms=12.45, dns_status='ok',
        headscale_dns_status='ok', headscale_dns=True, headscale_dns_ms=0.123,
        eth_carrier=False, route_metric=600, headscale_resolver_status='timeout',
        headscale_resolver_ms=4000, headscale_hosts_override=True)
    with closing(sqlite3.connect(base/'demo-history/history.sqlite3')) as db, db:
        api['init'](db)

        def readings():
            for ts in range(now-90*DAY+60, now+1, 60):
                yield ts, encode(dict(vars(row), ts=ts,
                                      internet_probes=(123.456,None) if ts%3600==0 else row.internet_probes,
                                      cpu_ticks=ts*100, idle_ticks=ts*33,
                                      sd_written_bytes=ts*12345, wlan_rx=ts*11111, wlan_tx=ts*22222))

        db.executemany('INSERT INTO readings VALUES (?,?)', readings())
        db.executemany("INSERT INTO events(kind,start,end,result) VALUES('internet',?,?,'recovered')",
                       ((ts,ts+60) for ts in range(now-365*DAY, now-900, 1800)))
    with closing(sqlite3.connect(base/'demo-maintenance/containers.db')) as db, db:
        db.execute('CREATE TABLE workloads(ts INTEGER,scope TEXT,cpu REAL,memory REAL,PRIMARY KEY(ts,scope))')
        db.executemany('INSERT INTO workloads VALUES(?,?,?,?)',
                       ((now-i*900, scope, 45.87, 128.56) for i in range(2880)
                        for scope in ('files','proxy')))
    trends = load('trends')
    bucket = trends['Bucket']()
    for _ in range(60):
        bucket.add([12.34,123.45,12.45,0.12,1234567.89,987654.32,67.12,3001234,53.17],False)
        bucket.probes(row)
    bucket.lost[1] = 1
    with closing(sqlite3.connect(base/'demo-trends/hours.db')) as db, db:
        db.execute('CREATE TABLE hours(ts INTEGER PRIMARY KEY,data TEXT)')
        db.executemany('INSERT INTO hours VALUES(?,?)',
                       ((now-i*3600,encode(vars(bucket))) for i in range(1,2161)))
        (base/'demo-trends/trends.json').write_text(encode(trends['render'](db, now, False)))
        (base/'demo-trends/comparisons.json').write_text(encode(trends['comparisons'](db, now)))


def populate_reports(base, now):
    api = load('report')
    checks = encode({key:dict(status='ok',message='verified') for key in ('R6','R9','R14')})
    files = encode({str(i): 32*MIB for i in range(128)})
    with closing(sqlite3.connect(base/'daily.db')) as db, db:
        api['init'](db)
        db.executemany("INSERT INTO boots VALUES(?,?,'clean',10.5,1)",
                       ((str(i),now-i*DAY) for i in reversed(range(365))))
        db.executemany("INSERT INTO failures VALUES('test.service',?,?,'recovered')",
                       ((now-i*DAY, now-i*DAY+1) for i in range(1,91)))
        db.executemany('INSERT INTO daily VALUES(?,?,?,?,?,?,?)',
                       ((now//DAY-i, now-DAY*i, 23456789012+i*MIB, 4000, 5000, files, checks)
                        for i in range(90)))
    (base/'boot').write_text('0')
    (base/'config').write_text(encode(dict(sd_daily_gib=4)))
    (base/'stamp').touch()
    os.utime(base/'stamp', (now,now))
    for key in api['CADENCES']:
        (base/f'demo-maintenance/{key}.json').write_text(encode(dict(ts=now,status='ok')))
    # 512 recent results plus old files exercising the full directory scan.
    for i in range(10000):
        ts = now-i*5400 if i < 512 else now-34*DAY-(i-512)*3600
        date = datetime.fromtimestamp(ts,timezone.utc)
        path = base/'demo-speedtest/results'/date.strftime('%Y-%m-%dT%H%M%S.%fZ.json')
        path.write_text(encode(dict(completed_at=date.isoformat(),provider='speed.cloudflare.com',
                                    download_mbps=123.456,upload_mbps=12.34,latency_ms=33.456)))


def populate(base, now):
    for name in ('history','speedtest/results','maintenance','ops','control-pin','release','telemetry','trends'):
        (base/f'demo-{name}').mkdir(parents=True)
    populate_history(base,now)
    populate_reports(base,now)
    ui = load('ui')
    metrics = base/'prometheus/node-exporter'
    metrics.mkdir(parents=True)
    (metrics/'parents.prom').write_text(
        f'demo_pi_health_timestamp_seconds {now}\ndemo_pi_healthy 1\n' +
        ''.join(f'demo_pi_check_ok{{check="{n}"}} 1\n' for n in ui['CHECKS']))
    (metrics/'tailscaled.prom').write_text(
        f'demo_pi_client_metrics_timestamp_seconds {now}\n' +
        ''.join(f'tailscaled_{n} 123456789012\n' for n in ui['CLIENT_FIELDS']))

    def save(name, **data):
        (base/f'demo-{name}.json').write_text(encode(dict(ts=now,**data)))

    save('control-pin/status', status='ok')
    save('resilience',storage=dict(state='ok',read_only=False),clock=dict(state='ok',synced=True),
         updates=dict(state='ok',index_ts=now,install_ts=now))
    save('ops/integrity',databases=dict.fromkeys(['history','reliability','trends','containers'],'ok'))
    save('ops/voltage',incidents=1,incidents_24h=1,last_incident_ts=now,boots=2,
         active=False,latched=True,uncertain=False)
    save('ops/space',free_bytes=23456789012,reserve_bytes=8*1024*MIB,defer=False)
    for name in ('trends','speedtest','restore'):
        save('ops/'+name,deferred=False,last_deferred_ts=now-DAY)
    save('release/scopes',maintenance=['R10'])
    save('release/state',rows=[dict(ts=now-i*DAY,commit=f'{i:012x}',scope='maintenance',
                                    issues=[f'R{n}' for n in range(1,21)]) for i in range(40)])
    save('telemetry/storage',**{k+'_bytes':1234567890 for k in
                                ('root_used','snapshots','packages','releases','images','history','other')})
    save('telemetry/timers',
         jobs=[dict(name=n,state='ok',due=now-10,start=now-5,finish=now,trigger=now-6,
                    next=now+3600,last_success=now,jitter_s=60,catch_up=True) for n in sorted(ui['JOBS'])],
         events=[dict(name='reliability',state='catch_up',due=now-i*21600-60,finish=now-i*21600)
                 for i in range(120)])


def readonly(path):
    return closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True))


def peak():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss if sys.platform == 'darwin' else rss*1024


def worker(kind, now):
    base = Path.cwd()
    history = base/'demo-history/history.sqlite3'
    speed = base/'demo-speedtest/results'
    children = {}

    def child(name, timeout):
        result = subprocess.run([*PYTHON,name,str(now)], timeout=timeout, capture_output=True, text=True)
        if result.returncode:
            raise SystemExit(f'{name} process failed')
        children.update(json.loads(result.stderr))
        return result

    def path(name):
        if name == '/var/backups/demo-pi.last-success':
            return base/'stamp'
        if name == '/proc/sys/kernel/random/boot_id':
            return base/'boot'
        if not Path(name).is_relative_to(base):
            raise ValueError('unexpected host path')
        return Path(name)

    if kind == 'history':
        with readonly(history) as db:
            print(encode(load('history')['summary'](db,24,now,speed)))
    elif kind == 'report':
        report = load('report')
        report['summary'].__globals__.update(
            Path=path, HISTORY=history, HEALTH=base/'prometheus/node-exporter/parents.prom',
            MAINTENANCE=base/'demo-maintenance', PIN=base/'demo-control-pin/status.json',
            STAMP=base/'stamp', CONFIG=base/'config', SPEED_DIR=speed,
            reboot_required=lambda: report['reboot_required'](base),
            next_runs=lambda: {n:(now+DAY,) for n in ('speedtest','reliability')},
            command=lambda *args: child('history',3).stdout)
        with readonly(base/'daily.db') as db:
            report['show'](report['summary'](db,now),True)
    else:
        ui = load('ui')

        class Commands:
            @staticmethod
            def run(argv, **options):
                if argv[0] == ui['TOOLS']/'demo-report':
                    return child('report', options['timeout'])
                if argv[:2] == ['/usr/bin/systemctl','list-timers']:
                    output = encode([dict(unit=f'demo-{job}.timer',last=now*10**6,next=(now+3600)*10**6)
                                     for job in ui['JOBS']])
                elif argv[:2] == ['/usr/bin/systemctl','show']:
                    output = '\n\n'.join(
                        f'Id={name}\nActiveState=active\nPersistent=yes\nRandomizedDelayUSec=60s\n'
                        'TimersCalendar=OnCalendar=*-*-* 00:00:00 ;' if name.endswith('.timer') else
                        f'Id={name}\nActiveState=inactive\nResult=success\nInactiveEnterTimestamp=@{now}'
                        for name in argv[5:])
                else:
                    raise ValueError('unexpected command')
                return subprocess.CompletedProcess(argv,0,output)

        ui['snapshot'].__globals__.update(
            LIB=base, OPS_RUNTIME=base/'demo-ops', RESILIENCE=base/'demo-resilience.json',
            subprocess=Commands, Path=path, history_api=lambda:load('history'),release=lambda:'a'*64,
            system_info=lambda:dict(uptime_s=864000,memory_total_kib=4000000,disk_total_bytes=32000000000),
            versions=lambda:dict.fromkeys(('os','docker','python','kernel','tailscale','node','pnpm','uv'),'10.12.34'))
        print(encode(ui['snapshot'](now)))
    cpu = resource.getrusage(resource.RUSAGE_SELF)
    children[kind] = dict(rss_bytes=peak(), cpu_seconds=round(cpu.ru_utime+cpu.ru_stime,5))
    print(encode(children), file=sys.stderr)


def validate(data):
    expected = dict(history=241,events=40,speed=40,deployments=40,operations=6,
                    report=len(load('ui')['LABELS']),completed=len(load('ui')['JOBS']))
    for name,size in expected.items():
        if len(data[name]) != size:
            raise ValueError(f'incomplete {name} fixture ({len(data[name])})')
    if data['errors'] or any(x['status'] in ('unknown','unavailable','failed') for x in data['report']):
        raise ValueError('missing or invalid report evidence')
    if (data['summary']['samples'] != 1440 or data['summary']['loss']['internet']['lost'] != 24
            or data['summary']['speed']['status']!='ok' or len(data['job_history']['events'])!=120
            or any(len(e['replay'])!=31 for e in data['events'][:10])
            or any(len(v)!=168 for v in data['workloads']['week']['groups'].values())
            or any(row[1]==0 for v in data['trends']['ranges'].values() for row in v['rows'])
            or len(data['comparisons']['windows'])!=4):
        raise ValueError('incomplete dashboard evidence')
    month = data['broadband']['windows']['30']
    if (month['samples'] != 43200 or month['internet_lost'] != 720
            or len(data['broadband']['daily']) != 30):
        raise ValueError('incomplete broadband evidence')
    coverage = data['coverage']
    if coverage['last_ts'] - coverage['first_ts'] != 90*DAY-60:
        raise ValueError('history window must span 90 days')


def check_space(directory):
    fs = os.statvfs(directory)
    on_root = directory.stat().st_dev == Path('/').stat().st_dev
    reserve = 8192 if on_root else 512
    if fs.f_bavail*fs.f_frsize < (reserve+384)*MIB or 0 <= fs.f_favail < 20000:
        raise SystemExit('insufficient temporary space or inodes for O10')
    if sys.platform.startswith('linux'):
        ram = next(int(s.split()[1]) for s in Path('/proc/meminfo').read_text().splitlines()
                   if s.startswith('MemAvailable:'))
        if ram < 1024*1024:
            raise SystemExit('O10 requires 1 GiB available RAM')


def benchmark(base):
    check_space(base)
    start = time.monotonic()
    now = int(time.time())//3600*3600
    populate(base,now)
    fixture_bytes = sum(f.stat().st_blocks*512 for f in base.rglob('*'))
    setup = time.monotonic()-start
    begin = time.monotonic()
    result = subprocess.run([*PYTHON,'collector',str(now)], cwd=base, timeout=10,capture_output=True)
    elapsed = time.monotonic()-begin
    if result.returncode:
        raise SystemExit('O10 collector failed or timed out during nested reads')
    processes = json.loads(result.stderr)
    if set(processes) != {'collector','report','history'}:
        raise ValueError('missing worker memory measurement')
    validate(json.loads(result.stdout))
    used = dict(seconds=round(elapsed,5),rss_bytes=sum(p['rss_bytes'] for p in processes.values()),
                payload_bytes=len(result.stdout))
    cpu = round(sum(p['cpu_seconds'] for p in processes.values()),5)
    remaining = {k:round(v-used[k],5) for k,v in LIMITS.items()}
    print(encode(dict(platform=sys.platform,machine=os.uname().machine,fixture_ts=now,
                      setup_seconds=round(setup,3),fixture_disk_bytes=fixture_bytes,processes=processes,cpu_seconds=cpu,
                      used=used,limits=LIMITS,remaining=remaining)))
    if any(x<0 for x in remaining.values()):
        raise SystemExit('O10 collector exceeds service budget')


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args or args == ['--staged']:
        import tempfile
        parent = None
        if args:
            parent = Path.cwd()
            if sys.platform != 'linux' or subprocess.check_output(
                    ['findmnt', '-n', '-T', str(parent), '-o', 'FSTYPE'], text=True).strip() != 'tmpfs':
                raise SystemExit('Staged benchmark requires a Linux tmpfs working directory')
        with tempfile.TemporaryDirectory(dir=parent) as work:
            benchmark(Path(work).resolve())
    elif len(args) == 2 and args[0] in ('history','report','collector'):
        worker(args[0],int(args[1]))
    else:
        raise SystemExit('Usage: python3 tools/benchmark.py [--staged]')
