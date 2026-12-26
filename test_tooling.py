"""Integration tests for tools and configuration."""

from os import environ, getenv
from pathlib import Path
from re import match
from subprocess import check_output, run


def test_just():
    assert check_output(['.venv/bin/just', 'cona']) == b'helicopyter\n'

    assert (
        check_output(['.venv/bin/just', 'envi']) == b'github\n'
        if getenv('GITHUB_ACTIONS')
        else b'local\n'
    )

    giha = check_output(['.venv/bin/just', 'giha'])
    assert match(rb'^[0-9a-f]{40}(-dirty)?\n$', giha)
    if check_output(['git', 'status', '--porcelain', '--untracked-files=no']):
        assert giha.endswith(b'-dirty\n')
    else:
        assert not giha.endswith(b'-dirty\n')

    assert check_output(['.venv/bin/just', 'orgn']) == b'biobuddies\n'


def test_autoformat_j2_html():
    test_path = Path('tmp-test-djlint.j2.html')
    test_path.write_text(
        '<html><body>\n{% for item in items %}<div>{{item}}</div>{% endfor %}\n</body></html>\n'
    )
    check_output(['git', 'add', str(test_path)])
    try:
        # The final djlint --lint step rejects this fragment for lacking lang, title, etc.
        run(['mise', 'autoformat-j2-html'], check=False, env={**environ, 'AUTOFORMAT_EXCLUDES': ''})
        assert test_path.read_text() == (
            '<html>\n'
            '    <body>\n'
            '        {% for item in items %}<div>{{ item }}</div>{% endfor %}\n'
            '    </body>\n'
            '</html>\n'
        )
    finally:
        check_output(['git', 'rm', '--force', '--quiet', str(test_path)])
