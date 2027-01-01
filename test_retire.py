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
    monkeypatch.setattr('sys.argv', ['helicopyter.retire'])


@mark.parametrize('dry_run', (False, True))
@mark.parametrize('workspace', ('', 'default', 'main', 'Main', 'prod'))
def test_destroy_refuses_skip(workspace: str, dry_run: bool) -> None:
    destroy = run_module('helicopyter.retire')['destroy']
    with (
        patch.dict(destroy.__globals__, check_call=None),
        raises(ValueError, match='Refusing to destroy'),
    ):
        destroy(workspace, dry_run=dry_run)


@mark.parametrize('workspace', ('default', 'main', 'prod', 'toolbump'))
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
        'failed',
    ),
)
def test_retire(scenario: str, workspace: str, monkeypatch: MonkeyPatch) -> None:
    dry = scenario == 'dry-run'
    if dry:
        monkeypatch.setattr('sys.argv', ['helicopyter.retire', '--dry-run'])
    branches = []
    if scenario in {'branch', 'open', 'building', 'protected'}:
        branches.append({
            'name': workspace,
            'protected': scenario == 'protected',
            'commit': {'sha': 'def' if scenario == 'building' else 'abc'},
        })
    pull = {
        'head': {
            'ref': workspace,
            'sha': 'abc',
            'repo': {
                'full_name': 'fork/speedrun' if scenario == 'foreign' else 'biobuddies/speedrun'
            },
        },
        'state': 'open' if scenario in {'open', 'building', 'protected'} else 'closed',
    }
    deployment = {
        'id': 2,
        'environment': workspace,
        'ref': workspace,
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
    retire = workspace == 'toolbump' and scenario in {'closed', 'open', 'dry-run', 'failed'}
    with (
        patch(
            'subprocess.check_output',
            autospec=True,
            side_effect=[
                *([] if dry else [b'', b'abc\n', b'abc\n']),
                '  default\n* main\n  prod\n  toolbump\n',
                dumps([[{'name': workspace}]] if scenario == 'tag' else [[]]),
                dumps([branches]),
                dumps([deployments]),
                dumps([[pull]]),
            ],
        ),
        patch(
            'subprocess.check_call',
            autospec=True,
            side_effect=CalledProcessError(1, 'destroy') if scenario == 'failed' else None,
        ) as command,
        raises(CalledProcessError) if retire and scenario == 'failed' else nullcontext(),
    ):
        run_module('helicopyter.retire', run_name='__main__')
    destroy = ['mise', 'tact', 'destroy', 'speedrun', 'toolbump', '-auto-approve', '-input=false']
    delete = ['mise', 'tact', 'workspace', 'speedrun', 'main', 'delete', 'toolbump']
    deactivate = [
        'gh',
        'api',
        '--method',
        'POST',
        'repos/biobuddies/speedrun/deployments/2/statuses',
        '-f',
        'state=inactive',
    ]
    assert [call.args[0] for call in command.call_args_list] == (
        {
            'dry-run': [
                ['mise', 'tact', 'plan', 'speedrun', 'toolbump', '-destroy', '-input=false']
            ],
            'failed': [destroy],
        }.get(scenario, [destroy, delete, deactivate])
        if retire
        else []
    )
