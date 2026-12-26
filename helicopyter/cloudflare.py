"""Compose Cloudflare building blocks."""

from os import environ
from pathlib import Path
from re import fullmatch
from urllib.parse import urlsplit

import helicopyter
from helicopyter import Block, data, resource, terraform

DNS_LABEL = r'[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?'


def fqdn(url: str, envi: str) -> str:
    """Name where workspace `envi` serves `url/`: main at `url`, others at previews.

    Subdomains prefix their label, as in `rivertide-branch.biobuddi.es/`; apexes prepend one, as
    in `branch.cov.ing/covey/`.
    """
    parts = urlsplit(url if '//' in url else f'//{url}')
    hostname = parts.hostname or ''
    if envi == 'main':
        return f'{hostname}{parts.path}'
    first, _, parent = hostname.partition('.')
    # dup jam()
    label, apex = (f'{first}-{envi}', parent) if '.' in parent else (envi, hostname)
    if not fullmatch(DNS_LABEL, label):
        raise ValueError(f'Expected one DNS label for Universal SSL, got {label!r}')
    return f'{label}.{apex}{parts.path}'


def jam(
    url: str,
    *,
    account_id: str = '',
    api: bool = False,
    compatibility_date: str = '2026-08-28',
    zone_id: str = '',
) -> Block:
    """Serve `site/` from a Worker named after the codename, scriptless unless `api`.

    With `api`, only `/api/` runs a placeholder script. Assets answer all else: misses load
    `site/404.html`, or below a path like `cov.ing/covey/`, `site/covey/404.html`.

    The main workspace routes `url`, such as `rivertide.biobuddi.es/` or `cov.ing/covey/`; other
    workspaces route siblings, such as `rivertide-branch.biobuddi.es/`, or apex subdomains, such
    as `branch.cov.ing/covey/`. Foundational networking, which changes less often, owns the
    proxied DNS records, such as apex and `*` `100::`, that routes require.

    `staff@admin.cov.ing/` requires Access to `*.cov.ing`, which covers previews and production;
    wildcards skip apexes, so apexes stay public. Other users raise.

    Private repositories should pass literal IDs; public ones may fall back to environment
    variables for obscurity.
    """
    parts = urlsplit(url if '//' in url else f'//{url}')
    hostname = parts.hostname or ''
    first, _, parent = hostname.partition('.')
    # Wildcards cover subdomains but not apexes
    subdomain = '.' in parent
    # dup fqdn()
    label, apex = (
        ('%s-${terraform.workspace}' % first, parent)
        if subdomain
        else ('${terraform.workspace}', hostname)
    )
    if parts.username not in {None, 'staff'} or (parts.username and not subdomain):
        raise ValueError(f'Expected no user, or staff@ on a subdomain, not {url}')
    account_id = account_id or environ['CLOUDFLARE_ACCOUNT_ID']
    zone_id = zone_id or environ['CLOUDFLARE_ZONE_ID']

    # Routes only see proxied traffic
    data.cloudflare_dns_records.this(
        lifecycle=Block('lifecycle')(
            postcondition=Block('postcondition')(
                condition=Block(
                    f'anytrue([for record in self.result : contains({terraform.workspace} == "main"'
                    f' ? {f'["{hostname}", {f'"*.{apex}"'}]' if subdomain else f'["{hostname}"]'}'
                    f' : [{f'"*.{apex}"'}], record.name)])'
                ),
                error_message=f'Proxied DNS record for {hostname} or its previews not found',
            )
        ),
        name={'endswith': apex},
        proxied=True,
        zone_id=zone_id,
    )

    bindings = {}
    if parts.username:
        # Look up, never manage, Allowedflare-style wildcard Access with an allow policy, plus a
        # tunnel; bind the audience, so a script can validate Access JSON Web Tokens itself
        domain = f'*.{apex}'
        application = data.cloudflare_zero_trust_access_application.this(
            account_id=account_id,
            filter={'domain': domain, 'exact': True},
            lifecycle=Block('lifecycle')(
                postcondition=Block('postcondition')(
                    condition=Block(
                        'try(anytrue([for policy in self.policies : policy.decision == "allow"]),'
                        ' false)'
                    ),
                    error_message=f'Access application {domain} needs an allow policy',
                )
            ),
        )
        data.cloudflare_zero_trust_tunnel_cloudflared.this(
            account_id=account_id,
            filter={'is_deleted': False, 'name': apex},
            lifecycle=Block('lifecycle')(
                postcondition=Block('postcondition')(
                    condition=Block('self.id != null'), error_message=f'Tunnel {apex} not found'
                )
            ),
        )
        if api:
            bindings = {
                'bindings': [
                    {'name': 'ALLOWEDFLARE_AUDIENCE', 'text': application.aud, 'type': 'plain_text'}
                ]
            }
    not_found = f'site{parts.path.rstrip("/")}/404.html'
    script = resource.cloudflare_workers_script.this(
        account_id=account_id,
        # Hash assets so the provider replans etag, which it otherwise wrongly expects to stay:
        # https://github.com/cloudflare/terraform-provider-cloudflare/issues/7532
        annotations={
            'workers_tag': Block(
                'sha256(join("", [for name in fileset("../../../site", "**") :'
                ' "${name}${filesha256("../../../site/${name}")}"]))'
            )
        },
        assets={
            'config': {
                'not_found_handling': '404-page',
                **({'run_worker_first': ['/api/*']} if api else {}),
            },
            'directory': '../../../site',
        },
        **bindings,
        compatibility_date=compatibility_date,
        **({'content': (Path(__file__).parent / 'worker.js').read_text()} if api else {}),
        lifecycle=Block('lifecycle')(
            precondition=Block('precondition')(
                condition=Block('fileexists("${path.module}/../../../%s")' % not_found),
                error_message=f'{not_found} is required',
            )
        ),
        **({'main_module': 'worker.js'} if api else {}),
        script_name='%s-${%s}' % (helicopyter.cona, terraform.workspace),
    )
    # Focus on the custom domain because workers.dev URLs might require additional Access
    # configuration or duplicate content from SEO perspective
    resource.cloudflare_workers_script_subdomain.this(
        account_id=account_id, enabled=False, previews_enabled=False, script_name=script.script_name
    )
    resource.cloudflare_workers_route.this(
        pattern=Block(
            f'{terraform.workspace} == "main" ? "{fqdn(url, "main")}*"'
            f' : "{label}.{apex}{parts.path}*"'
        ),
        lifecycle=Block('lifecycle')(
            precondition=Block('precondition')(
                condition=Block(
                    f'terraform.workspace == "main" || can(regex("^{DNS_LABEL}$", "{label}"))'
                ),
                error_message='Preview hostname must fit one DNS label under the zone apex',
            )
        ),
        script=script.script_name,
        zone_id=zone_id,
    )
    return script
