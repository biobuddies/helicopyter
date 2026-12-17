"""Exercise the retirement command with simulated GitHub and OpenTofu responses."""

from contextlib import nullcontext
from datetime import UTC, datetime
from json import dumps
from runpy import run_module
from subprocess import CalledProcessError
from unittest.mock import patch

from pytest import MonkeyPatch, fixture, mark, raises


@fixture(autouse=True)
def preview(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv('ORGN', 'org')
    monkeypatch.setenv('CONA', 'cona')
    monkeypatch.setenv('INSH_TF', 'tofu')
    monkeypatch.setenv('RETIRE_DOMAIN', 'cona.example.com/docs/')
    monkeypatch.setattr('sys.argv', ['helicopyter.retire', '--workspace', 'flan'])


@mark.parametrize(
    'scenario',
    (
        'closed',
        'open',
        'dry-run',
        'branch',
        'tag',
        'building',
        'protected',
        'production',
        'changed',
        'new',
        'foreign',
        'redeployed',
        'wrong-route',
        'dns',
        'failed',
    ),
)
def test_retire(scenario: str, monkeypatch: MonkeyPatch):
    dry = scenario == 'dry-run'
    if dry:
        monkeypatch.setattr('sys.argv', ['helicopyter.retire', '--dry-run'])
    branches = []
    if scenario in {'branch', 'open', 'building', 'protected'}:
        branches.append({
            'name': 'flan',
            'protected': scenario == 'protected',
            'commit': {'sha': 'def' if scenario == 'building' else 'abc'},
        })
    pull = {
        'head': {
            'ref': 'flan',
            'sha': 'abc',
            'repo': {'full_name': 'fork/cona' if scenario == 'foreign' else 'org/cona'},
        },
        'state': 'open' if scenario in {'open', 'building', 'protected'} else 'closed',
    }
    deployment = {
        'id': 2,
        'environment': 'flan',
        'ref': 'flan',
        'sha': 'abc',
        'created_at': datetime.now(UTC).isoformat()
        if scenario == 'new'
        else '2020-01-01T00:00:00Z',
        'production_environment': scenario == 'production',
        'performed_via_github_app': {'slug': 'github-actions'},
    }
    deployments = [deployment]
    if scenario == 'changed':
        deployments.append({**deployment, 'id': 99, 'sha': 'def'})
    github = [
        dumps([[{'name': 'flan'}]] if scenario == 'tag' else [[]]),
        dumps([branches]),
        dumps([deployments]),
        dumps([[pull]]),
    ]
    route = {
        'mode': 'managed',
        'address': 'cloudflare_workers_route.this',
        'change': {
            'actions': ['delete'],
            'before': {
                'script': 'cona-flan',
                'pattern': 'example.com/*'
                if scenario == 'wrong-route'
                else 'cona-flan.example.com/docs/*',
            },
        },
    }
    resources = [route]
    if scenario == 'dns':
        resources.append({**route, 'address': 'cloudflare_dns_record.this'})
    recheck = github.copy()
    if scenario == 'redeployed':
        recheck[2] = dumps([[{**deployment, 'id': 3}]])
    with (
        patch(
            'subprocess.check_output',
            autospec=True,
            side_effect=[
                *([] if dry else [b'', b'abc\n', b'abc\n']),
                b'',
                '  default\n* main\n  prod\n  flan\n',
                *github,
                '',
                dumps({'resource_changes': resources}),
                *recheck,
                CalledProcessError(1, 'apply') if scenario == 'failed' else '',
                '',
                b'',
            ],
        ) as command,
        {
            'wrong-route': raises(ValueError, match='Unexpected'),
            'dns': raises(ValueError, match='Unexpected'),
            'redeployed': raises(ValueError, match='changed'),
            'failed': raises(CalledProcessError),
        }.get(scenario, nullcontext()),
    ):
        run_module('helicopyter.retire', run_name='__main__')
    commands = [call.args[0] for call in command.call_args_list]
    tofu = [args[2:] for args in commands if args[0] == 'tofu']
    if scenario in {'closed', 'open'}:
        assert [
            call.kwargs['env']['TF_WORKSPACE']
            for call in command.call_args_list
            if call.args[0][0] in {'mise', 'tofu'}
        ] == ['main', 'main', 'flan', 'flan', 'flan', 'main']
        listing, saved, show, apply, delete = tofu
        assert listing == ['workspace', 'list', '-no-color']
        assert saved[-1] == f'-out={show[-1]}'
        assert apply == ['apply', '-input=false', show[-1]]
        assert delete == ['workspace', 'delete', 'flan']
        assert commands[-1][-1] == 'state=inactive'
    else:
        assert all('POST' not in args for args in commands)
        if scenario == 'failed':
            assert tofu[-1][0] == 'apply'
        elif scenario in {'dry-run', 'wrong-route', 'dns', 'redeployed'}:
            assert [args[0] for args in tofu] == ['workspace', 'plan', 'show']
        else:
            assert tofu == [['workspace', 'list', '-no-color']]


def test_forbid_default(monkeypatch: MonkeyPatch):
    monkeypatch.setattr('sys.argv', ['helicopyter.retire', '--workspace', 'default'])
    with patch('subprocess.check_output', autospec=True) as command, raises(SystemExit) as error:
        run_module('helicopyter.retire', run_name='__main__')
    assert error.value.code == 2
    command.assert_not_called()
