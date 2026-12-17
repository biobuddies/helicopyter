"""Retire stale JAM previews."""
# ruff: noqa: S603, T201

from argparse import ArgumentParser
from datetime import UTC, datetime, timedelta
from json import loads
from os import environ
from re import findall
from subprocess import check_output
from tempfile import TemporaryDirectory
from typing import Any

from helicopyter.cloudflare import fqdn

CONA = environ['CONA']
REPOSITORY = f'{environ["ORGN"]}/{CONA}'


def github(endpoint: str) -> list[dict[str, Any]]:
    return [
        item
        for page in loads(
            check_output(['gh', 'api', '--paginate', '--slurp', f'repos/{REPOSITORY}/{endpoint}'])
        )
        for item in page
    ]


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--workspace')
    args = parser.parse_args()
    if args.workspace == 'default':
        parser.error('The default workspace is forbidden')
    if not args.dry_run and (
        check_output(['git', 'status', '--porcelain'])
        or check_output(['git', 'rev-parse', 'HEAD'])
        != check_output(['gh', 'api', f'repos/{REPOSITORY}/commits/main', '--jq', '.sha'])
    ):
        raise SystemExit('Retirement requires a clean checkout of current main')
    listing = check_output(
        ['mise', 'tact', 'workspace', CONA, 'main', 'list', '-no-color'], text=True
    )
    workspaces = set(findall(r'(?m)^[* ]+([a-z0-9][a-z0-9-]{0,62})$', listing))
    for workspace in sorted(
        name
        for name in workspaces - {'default', 'main', 'prod', 'production', 'staging'}
        if args.workspace is None or args.workspace == name
    ):
        with TemporaryDirectory() as directory:
            path = f'{directory}/retire.tfplan'
            deployment = None
            for recheck in (False, True):
                cutoff = datetime.now(UTC) - timedelta(days=7)
                protected = any(
                    tag['name'].lower() == workspace for tag in github('tags?per_page=100')
                )
                branches = {branch['name']: branch for branch in github('branches?per_page=100')}
                branch = branches.get(workspace)
                latest = max(
                    (
                        item
                        for item in github('deployments?per_page=100')
                        if item['environment'] == workspace
                    ),
                    key=lambda item: item['id'],
                    default=None,
                )
                eligible = (
                    not protected
                    and not (branch and branch['protected'])
                    and latest is not None
                    and latest['ref'] == workspace
                    and latest['production_environment'] is False
                    and (latest['performed_via_github_app'] or {}).get('slug') == 'github-actions'
                    and datetime.fromisoformat(latest['created_at']) <= cutoff
                    and any(
                        pull['head']['ref'] == workspace
                        and (pull['head']['repo'] or {}).get('full_name') == REPOSITORY
                        and pull['head']['sha'] == latest['sha']
                        and (
                            branch is not None and branch['commit']['sha'] == latest['sha']
                            if pull['state'] == 'open'
                            else branch is None
                        )
                        for pull in github('pulls?state=all&per_page=100')
                    )
                )
                if recheck:
                    if not eligible or latest is None or latest['id'] != deployment:
                        raise ValueError(f'Preview changed during planning for {workspace}')
                    check_output(['mise', 'tact', 'apply', CONA, workspace, '-input=false', path])
                    check_output(['mise', 'tact', 'workspace', CONA, 'main', 'delete', workspace])
                    check_output([
                        'gh',
                        'api',
                        '--method',
                        'POST',
                        f'repos/{REPOSITORY}/deployments/{deployment}/statuses',
                        '-f',
                        'state=inactive',
                    ])
                    print(f'Retired {workspace}')
                    break
                if not eligible or latest is None:
                    break
                deployment = latest['id']
                check_output([
                    'mise',
                    'tact',
                    'plan',
                    CONA,
                    workspace,
                    '-destroy',
                    '-input=false',
                    f'-out={path}',
                ])
                plan = loads(check_output(['mise', 'tact', 'show', CONA, workspace, '-json', path]))
                script = f'{CONA}-{workspace}'
                uqdn = environ.get('UQDN')
                routes = (
                    {
                        'cloudflare_workers_route.this': {
                            'script': script,
                            'pattern': fqdn(uqdn, workspace) + '*',
                        }
                    }
                    if uqdn
                    else {}
                )
                expected = {
                    'cloudflare_workers_script.this': {'script_name': script},
                    'cloudflare_workers_script_subdomain.this': {'script_name': script},
                    **routes,
                }
                unexpected = next(
                    (
                        resource['address']
                        for resource in plan.get('resource_changes', [])
                        if resource['mode'] != 'data'
                        and (
                            resource['address'] not in expected
                            or resource['change']['actions'] != ['delete']
                            or not expected[resource['address']].items()
                            <= resource['change']['before'].items()
                        )
                    ),
                    None,
                )
                if unexpected is not None:
                    raise ValueError(f'Unexpected change in {workspace} at {unexpected}')
                if args.dry_run:
                    print(f'Would retire {workspace}')
                    break


if __name__ == '__main__':
    main()
