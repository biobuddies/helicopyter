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
    monkeypatch.setenv('ORGN', 'biobuddies')
    monkeypatch.setenv('CONA', 'speedrun')
    monkeypatch.setenv('INSH_TF', 'tofu')
    monkeypatch.setattr('sys.argv', ['helicopyter.retire'])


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
        'production-flag',
        'changed',
        'new',
        'foreign',
        'redeployed',
        'wrong-route',
        'private',
        'unverified-route',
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
            'name': 'toolbump',
            'protected': scenario == 'protected',
            'commit': {'sha': 'def' if scenario == 'building' else 'abc'},
        })
    pull = {
        'head': {
            'ref': 'toolbump',
            'sha': 'abc',
            'repo': {
                'full_name': 'fork/speedrun' if scenario == 'foreign' else 'biobuddies/speedrun'
            },
        },
        'state': 'open' if scenario in {'open', 'building', 'protected'} else 'closed',
    }
    deployment = {
        'id': 2,
        'environment': 'toolbump',
        'ref': 'toolbump',
        'sha': 'abc',
        'created_at': datetime.now(UTC).isoformat()
        if scenario == 'new'
        else '2020-01-01T00:00:00Z',
        'production_environment': scenario == 'production-flag',
        'performed_via_github_app': {'slug': 'github-actions'},
    }
    deployments = [deployment]
    if scenario == 'changed':
        deployments.append({**deployment, 'id': 99, 'sha': 'def'})
    github = [
        dumps([[{'name': 'toolbump'}]] if scenario == 'tag' else [[]]),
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
                'script': 'speedrun-toolbump',
                'pattern': 'example.com/*'
                if scenario == 'wrong-route'
                else 'speedrun-toolbump.example.com/docs/*',
            },
        },
    }
    resources = [route]
    monkeypatch.setenv(
        'UQDN', '' if scenario in {'private', 'unverified-route'} else 'speedrun.example.com/docs/'
    )
    if scenario == 'private':
        resources = [
            {
                'mode': 'managed',
                'address': 'cloudflare_workers_script.this',
                'change': {'actions': ['delete'], 'before': {'script_name': 'speedrun-toolbump'}},
            }
        ]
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
                '  default\n* main\n  prod\n  toolbump\n',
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
            'unverified-route': raises(ValueError, match='Unexpected'),
            'wrong-route': raises(ValueError, match='Unexpected'),
            'dns': raises(ValueError, match='Unexpected'),
            'redeployed': raises(ValueError, match='changed'),
            'failed': raises(CalledProcessError),
        }.get(scenario, nullcontext()),
    ):
        run_module('helicopyter.retire', run_name='__main__')
    commands = [call.args[0] for call in command.call_args_list]
    tact = [args[2:] for args in commands if args[:2] == ['mise', 'tact']]
    if scenario in {'closed', 'open', 'private'}:
        listing, saved, show, apply, delete = tact
        assert listing == ['workspace', 'speedrun', 'main', 'list', '-no-color']
        assert saved == [
            'plan',
            'speedrun',
            'toolbump',
            '-destroy',
            '-input=false',
            f'-out={show[-1]}',
        ]
        assert show[:-1] == ['show', 'speedrun', 'toolbump', '-json']
        assert apply == ['apply', 'speedrun', 'toolbump', '-input=false', show[-1]]
        assert delete == ['workspace', 'speedrun', 'main', 'delete', 'toolbump']
        assert commands[-1][-1] == 'state=inactive'
    else:
        assert all('POST' not in args for args in commands)
        if scenario == 'failed':
            assert tact[-1][0] == 'apply'
        elif scenario in {'dry-run', 'wrong-route', 'unverified-route', 'dns', 'redeployed'}:
            assert [args[0] for args in tact] == ['workspace', 'plan', 'show']
        else:
            assert tact == [['workspace', 'speedrun', 'main', 'list', '-no-color']]
