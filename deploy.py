"""Run a supported project deployment and record successful Pi changes only."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from site_config import inventory_path, operator

ROOT = Path(__file__).resolve().parent
SCOPES = ROOT / 'roles/pi_ui/files/deploy-scopes.json'


def revision():
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()
    if git('status', '--porcelain', '--untracked-files=all'):
        raise SystemExit('Commit or set aside local changes before a deployment')
    full = git('rev-parse', '--verify', 'HEAD^{commit}')
    short = full[:12]
    if git('rev-parse', '--disambiguate=' + short) != full:
        raise SystemExit('Ambiguous deployment revision')
    return short


def changed(stats, host='demo-pi'):
    if not isinstance(stats, dict) or host not in stats or set(stats) - {'localhost', host}:
        raise SystemExit('Expected one Pi deployment')
    for record in stats.values():
        if not isinstance(record, dict) or any(type(record.get(field)) is not int or record[field] != 0
                                               for field in ('failures', 'unreachable', 'rescued')):
            raise SystemExit('Deployment incomplete')
    count = stats[host].get('changed')
    if type(count) is not int or count < 0:
        raise SystemExit('Missing deployment result count')
    return count


# Keep this order in lockstep with site.yml. Each phase retains its existing log identity.
MANAGED = ('dev', 'languages', 'containers', 'fleet', 'telemetry', 'resilience', 'wave4', 'client_metrics')


def arguments(argv=None):
    choices = tuple(json.loads(SCOPES.read_text()))
    parser = argparse.ArgumentParser(description=__doc__)
    selector = parser.add_mutually_exclusive_group(required=True)
    selector.add_argument('play', nargs='?', choices=[k + '.yml' for k in choices],
                          help='legacy component name, e.g. dev.yml')
    selector.add_argument('--scope', choices=(*choices, 'managed'),
                          help='apply one scope or the ordered managed bundle')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--revision', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    scope = args.scope or args.play[:-4]
    if args.check and scope == 'ui':
        parser.error('UI releases require a real paired build. Run the offline UI tests instead.')
    return scope, args


def play_args(scope):
    if scope in MANAGED:
        return ['site.yml', '--tags', scope]
    return ['playbooks/' + scope + '.yml']


def controller_args(program, host):
    return [program, '-i', str(inventory_path()),
            '-e', '@' + str(ROOT / 'group_vars/all/sources.yml'),
            '-e', '@' + str(ROOT / 'group_vars/all/schedules.yml'),
            '-e', 'pi_host=' + host,
            '-e', json.dumps({'pi_controller_root': str(ROOT)})]


def deploy_scope(program, scope, commit, check, host='demo-pi'):
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', host,
           'sudo', '-n', '/usr/local/sbin/demo-release']
    if not check and scope != 'ui':
        subprocess.run([*ssh, 'validate', scope], check=True)
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / 'counts.json'
        env = dict(os.environ, ANSIBLE_PIPELINING='true',
                   ANSIBLE_CALLBACK_PLUGINS=str(ROOT / 'tools/deploy_callbacks'),
                   ANSIBLE_CALLBACKS_ENABLED='demo_deployment', DEMO_DEPLOY_STATS=str(path))
        argv = [*controller_args(program, host), *play_args(scope)]
        if check:
            argv.append('--check')
        run = subprocess.run(argv, cwd=ROOT, env=env)
        if run.returncode or not path.is_file():
            raise SystemExit(f'{scope} failed or did not produce deployment statistics')
        count = changed(json.loads(path.read_text()), host)
    if check or count == 0 or scope == 'ui':
        return  # UI transactions record their own deployment only at confirmation.
    if revision() != commit:
        raise SystemExit('Checkout changed during deployment. No history row added.')
    subprocess.run([*ssh, 'record', scope, commit], check=True)


def require_operator():
    target, _ = operator()
    return target.hostname


def main():
    scope, args = arguments()
    commit = revision()
    if args.revision:
        print(commit)
        return
    host = require_operator()
    program = Path(sys.executable).with_name('ansible-playbook')
    if not program.is_file():
        raise SystemExit('Use .venv/bin/python after installing project dependencies')
    for selected in MANAGED if scope == 'managed' else (scope,):
        if revision() != commit:
            raise SystemExit('Checkout changed between deployment scopes.')
        deploy_scope(program, selected, commit, args.check, host)
    if scope == 'managed' and not args.check:
        # No deployment event for a read-only end-to-end health check.
        subprocess.run([*controller_args(program, host), 'site.yml'], cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
