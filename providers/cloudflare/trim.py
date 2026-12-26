"""Register only the given services so the provider builds on a stock GitHub runner.

Usage: python -m trim provider.go service...

All 389 services need over 20 GB of Go build cache.
"""

import sys
from pathlib import Path
from re import match

path, *services = sys.argv[1:]
Path(path).write_text(
    ''.join(
        line
        for line in Path(path).read_text().splitlines(keepends=True)
        if not (
            matched := match(
                r'\t"github.com/cloudflare/terraform-provider-cloudflare/internal/services/(\w+)"$'
                r'|\t\t(\w+)\.New\w*,( *// deprecated\.)?$',
                line.rstrip('\n'),
            )
        )
        or (matched[1] or matched[2]) in services
    )
)
