"""Format multiline BASH run scripts in Mise configurations and templates."""

from pathlib import Path
from re import Match, sub
from subprocess import check_output
from sys import argv


def format_bash(match: Match[str]) -> str:
    """Keep TOML delimiters outside shfmt."""
    return match[0].replace(
        match['script'],
        check_output(
            [
                'shfmt',
                '--binary-next-line',
                '--case-indent',
                '--simplify',
                '--indent',
                '4',
                '--language-dialect',
                'bash',
            ],
            input=match['script'],
            text=True,
        ),
    )


for path in map(Path, argv[1:]):
    source = path.read_text()
    result = sub(
        r"""(?ms)^run *= *(?P<quote>'{3}|"{3})\n(?P<script>#![^\n]*\bbash\b.*?\n)^(?P=quote)""",
        format_bash,
        source,
    )
    if result != source:
        path.write_text(result)
