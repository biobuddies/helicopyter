"""Retire stale Jam previews from a trusted checkout."""
# ruff: noqa: S603, T201

from argparse import ArgumentParser
from datetime import UTC, datetime, timedelta
from json import dumps, loads
from os import environ
from re import fullmatch
from subprocess import check_output
from tempfile import TemporaryDirectory
from typing import Any

from helicopyter.cloudflare import fqdn


def github(endpoint: str) -> list[dict[str, Any]]:
    return [
        item
        for page in loads(
            check_output([
                'gh',
                'api',
                '--paginate',
                '--slurp',
                f'repos/{environ["RETIRE_REPO"]}/{endpoint}',
            ])
        )
        for item in page
    ]


def candidates() -> dict[str, int]:
    repo = environ['RETIRE_REPO']
    cutoff = datetime.now(UTC) - timedelta(days=7)
    protected = {'default', 'main', 'prod', 'production', 'staging'}
    protected.update(tag['name'].lower() for tag in github('tags?per_page=100'))
    branches = {}
    for branch in github('branches?per_page=100'):
        branches[branch['name']] = branch['commit']['sha']
        if branch['protected']:
            protected.add(branch['name'].lower())
    heads = set()
    for pull in github('pulls?state=all&per_page=100'):
        head = pull['head']
        name = head['ref']
        if (head['repo'] or {}).get('full_name') != repo:
            continue
        if pull['state'] == 'open':
            if branches.get(name) == head['sha']:
                heads.add((name, head['sha']))
        elif name not in branches:
            heads.add((name, head['sha']))

    latest = {}
    for deploy in github('deployments?per_page=100'):
        name = deploy['environment']
        if name not in latest or deploy['id'] > latest[name]['id']:
            latest[name] = deploy
    return {
        name: deploy['id']
        for name, deploy in latest.items()
        if fullmatch('[a-z0-9][a-z0-9-]{0,62}', name)
        and name not in protected
        and (name, deploy['sha']) in heads
        and deploy['ref'] == name
        and deploy['production_environment'] is False
        and (deploy['performed_via_github_app'] or {}).get('slug') == 'github-actions'
        and datetime.fromisoformat(deploy['created_at']) <= cutoff
    }


def project() -> str:
    return environ['RETIRE_REPO'].split('/')[1]


def tofu(*args: str, workspace: str = 'default') -> str:
    return check_output(
        [environ['INSH_TF'], f'-chdir=deploys/{project()}/terraform', *args],
        env={**environ, 'TF_WORKSPACE': workspace},
        text=True,
    )


def validate(plan: dict[str, Any], workspace: str) -> None:
    script = f'{project()}-{workspace}'
    pattern = fqdn(environ['RETIRE_DOMAIN'], workspace) + '*'
    expected = {
        'cloudflare_workers_script.this': {'script_name': script},
        'cloudflare_workers_script_subdomain.this': {'script_name': script},
        'cloudflare_workers_route.this': {'script': script, 'pattern': pattern},
    }
    for resource in plan.get('resource_changes', []):
        if resource['mode'] == 'data':
            continue
        address = resource['address']
        change = resource['change']
        if (
            address not in expected
            or change['actions'] != ['delete']
            or not expected[address].items() <= change['before'].items()
        ):
            raise ValueError(f'Unexpected change in {workspace} at {address}')


def retire(workspace: str, deployment: int, dry_run: bool) -> None:
    with TemporaryDirectory() as directory:
        path = f'{directory}/retire.tfplan'
        tofu('plan', '-destroy', '-input=false', f'-out={path}', workspace=workspace)
        validate(loads(tofu('show', '-json', path, workspace=workspace)), workspace)
        if dry_run:
            print(f'Would retire {workspace}')
            return
        if candidates().get(workspace) != deployment:
            raise ValueError(f'Preview changed during planning for {workspace}')
        tofu('apply', '-input=false', path, workspace=workspace)
    tofu('workspace', 'delete', workspace)
    check_output([
        'gh',
        'api',
        '--method',
        'POST',
        f'repos/{environ["RETIRE_REPO"]}/deployments/{deployment}/statuses',
        '-f',
        'state=inactive',
    ])
    print(f'Retired {workspace}')


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--workspace')
    args = parser.parse_args()
    if not (args.dry_run or args.list):
        endpoint = f'repos/{environ["RETIRE_REPO"]}/commits/main'
        head = check_output(['git', 'rev-parse', 'HEAD'])
        if head != check_output(['gh', 'api', endpoint, '--jq', '.sha']) or check_output([
            'git',
            'status',
            '--porcelain',
        ]):
            raise SystemExit('Retirement requires a clean checkout of current main')
    check_output(
        ['mise', 'tinit', project(), '-input=false'], env={**environ, 'TF_WORKSPACE': 'default'}
    )
    existing = tofu('workspace', 'list', '-no-color').split()
    previews = {
        name: deployment
        for name, deployment in candidates().items()
        if name in existing and (args.workspace is None or args.workspace == name)
    }
    if args.list:
        print(dumps(sorted(previews)))
        return
    for name, deployment in previews.items():
        retire(name, deployment, args.dry_run)


if __name__ == '__main__':
    main()
