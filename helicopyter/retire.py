"""Retire stale JAM previews."""
# ruff: noqa: S603, T201

from argparse import ArgumentParser
from datetime import UTC, datetime, timedelta
from json import loads
from os import environ
from re import findall
from subprocess import check_call, check_output
from typing import Any

CONA = environ['CONA']
SKIP = {'default', 'main', 'prod'}
REPOSITORY = f'{environ["ORGN"]}/{CONA}'


def github(endpoint: str) -> list[dict[str, Any]]:
    return [
        item
        for page in loads(
            check_output(['gh', 'api', '--paginate', '--slurp', f'repos/{REPOSITORY}/{endpoint}'])
        )
        for item in page
    ]


def destroy(workspace: str, *, dry_run: bool) -> None:
    if not workspace or workspace.lower() in SKIP:
        raise ValueError(f'Refusing to destroy {workspace!r}')
    if dry_run:
        check_call(['mise', 'tact', 'plan', CONA, workspace, '-destroy', '-input=false'])
        return
    check_call(['mise', 'tact', 'destroy', CONA, workspace, '-auto-approve', '-input=false'])
    check_call(['mise', 'tact', 'workspace', CONA, 'main', 'delete', workspace])


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if not args.dry_run and (
        check_output(['git', 'status', '--porcelain'])
        or check_output(['git', 'rev-parse', 'HEAD'])
        != check_output(['gh', 'api', f'repos/{REPOSITORY}/commits/main', '--jq', '.sha'])
    ):
        raise SystemExit('Retirement requires a clean checkout of current main')
    listing = check_output(
        ['mise', 'tact', 'workspace', CONA, 'main', 'list', '-no-color'], text=True
    )
    workspaces = set(findall(r'(?m)^[* ]+([a-z0-9][a-z0-9-]{0,62})$', listing)) - SKIP
    tags = {tag['name'].lower() for tag in github('tags?per_page=100')}
    branches = {branch['name']: branch for branch in github('branches?per_page=100')}
    deployments = github('deployments?per_page=100')
    pulls = github('pulls?state=all&per_page=100')
    cutoff = datetime.now(UTC) - timedelta(days=7)
    for workspace in sorted(workspaces - tags):
        branch = branches.get(workspace)
        latest = max(
            (item for item in deployments if item['environment'] == workspace),
            key=lambda item: item['id'],
            default=None,
        )
        if (
            (branch and branch['protected'])
            or latest is None
            or latest['ref'] != workspace
            or latest['production_environment'] is not False
            or (latest['performed_via_github_app'] or {}).get('slug') != 'github-actions'
            or datetime.fromisoformat(latest['created_at']) > cutoff
            or not any(
                pull['head']['ref'] == workspace
                and (pull['head']['repo'] or {}).get('full_name') == REPOSITORY
                and pull['head']['sha'] == latest['sha']
                and (
                    branch is not None and branch['commit']['sha'] == latest['sha']
                    if pull['state'] == 'open'
                    else branch is None
                )
                for pull in pulls
            )
        ):
            continue
        destroy(workspace, dry_run=args.dry_run)
        if args.dry_run:
            print(f'Would retire {workspace}')
            continue
        check_call([
            'gh',
            'api',
            '--method',
            'POST',
            f'repos/{REPOSITORY}/deployments/{latest["id"]}/statuses',
            '-f',
            'state=inactive',
        ])
        print(f'Retired {workspace}')


if __name__ == '__main__':
    main()
