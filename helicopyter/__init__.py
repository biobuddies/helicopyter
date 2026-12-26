"""Generate Hashicorp Configuration Language (HCL) or JSON from Python."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from importlib import import_module
from json import dumps
from pathlib import Path
from re import sub
from shutil import which
from subprocess import PIPE, CalledProcessError, check_output
from typing import Any

from tap import Tap

registry: list['Block'] = []
top_level_kinds = {
    'check',
    'data',
    'import',
    'locals',
    'module',
    'moved',
    'output',
    'provider',
    'removed',
    'resource',
    'terraform',
    'variable',
}


def defines_block(value: Any) -> bool:
    """Distinguish a called (possibly empty) block from a reference like var.name."""
    return isinstance(value, Block) and (value._called or bool(value.attributes))


def quote(value: Any, depth: int = 1) -> str:
    if isinstance(value, Block):
        return value.to_hcl(depth) if defines_block(value) else str(value)
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, dict):
        pad = '  ' * (depth + 1)
        close = '  ' * depth
        inner = '\n'.join(f'{pad}{k} = {quote(v, depth + 1)}' for k, v in value.items())
        return f'{{\n{inner}\n{close}}}'
    if isinstance(value, list):
        return f'[{", ".join(quote(v, depth) for v in value)}]'
    return dumps(value)


class Block:
    """Build HCL references and register top-level block definitions."""

    def __init__(self, kind: str, *labels: str) -> None:
        self.kind = kind
        self.labels = labels
        self.attributes = {}
        self._called = False

    def __call__(self, *labels: str, **kwargs: Any) -> 'Block':  # noqa: D102
        if labels and not kwargs:
            child = Block(self.kind, *self.labels, *labels)
            try:  # noqa: SIM105 matches the try below
                object.__setattr__(child, 'parent', object.__getattribute__(self, 'parent'))
            except AttributeError:
                pass
            return child
        if kwargs:
            # PEP 8 trailing underscore avoids keywords, e.g. moved blocks' from_
            self.attributes = {key.removesuffix('_'): value for key, value in kwargs.items()}
        if labels:
            self.labels = (*self.labels, *labels)
        self._called = True
        if self.kind in top_level_kinds and self not in registry:
            registry.append(self)
        try:
            parent = object.__getattribute__(self, 'parent')
            parent.attributes[self.kind] = self
            if parent not in registry:
                registry.append(parent)
        except AttributeError:
            pass
        return self

    def __getattr__(self, name: str) -> 'Block':  # noqa: D105
        return Block(self.kind, *self.labels, name)

    def __getitem__(self, key: int | str) -> 'Block':  # noqa: D105
        return Block(f'{self}[{dumps(key)}]')

    def __setattr__(self, name: str, value: Any) -> None:  # noqa: D105
        if isinstance(value, Block):
            object.__setattr__(value, 'parent', self)
        object.__setattr__(self, name, value)

    def __str__(self) -> str:  # noqa: D105
        return '.'.join([*([] if self.kind == 'resource' else [self.kind]), *self.labels])

    def to_hcl(self, depth: int = 0) -> str:  # noqa: D102
        pad = '  ' * depth
        tags = (' ' + ' '.join(f'"{tag}"' for tag in self.labels)) if self.labels else ''
        head = f'{pad}{self.kind}{tags} {{'
        if not self.attributes:
            return f'{head}}}'
        parts = []
        for key, value in self.attributes.items():
            if defines_block(value):
                parts.append(value.to_hcl(depth + 1))
            elif isinstance(value, list) and value and all(map(defines_block, value)):
                parts.extend(item.to_hcl(depth + 1) for item in value)
            else:
                parts.append(f'{pad}  {key} = {quote(value, depth + 1)}')
        return f'{head}\n{"\n".join(parts)}\n{pad}}}'


# Unquoted type references
tbool = Block('bool')
number = Block('number')
string = Block('string')
terraform = Block('terraform')
terraform.required_providers = Block('required_providers')
terraform.backend = Block('backend')

# Block builders (attribute access chains labels; calling registers a block)
data = Block('data')
tlocals = Block('locals')
provider = Block('provider')
resource = Block('resource')
variable = Block('variable')

# Read-side references (e.g. each.key, local.cona, var.giha)
each = Block('each')
local = Block('local')
var = Block('var')


@contextmanager
def only_main() -> Iterator[None]:
    """Count each data source or resource defined inside to one in main, zero elsewhere."""
    start = len(registry)
    yield
    for block in registry[start:]:
        if block.kind in {'data', 'resource'}:
            block.attributes['count'] = Block('terraform.workspace == "main" ? 1 : 0')


cona: str = 'UNSET'


def provide(source: str, version: str, **kwargs: Any) -> Block:
    """Register R2/S3 backend and required provider blocks; return the provider block.

    R2 backend requires the following environment variables.

    AWS_ACCESS_KEY_ID     - R2 token
    AWS_SECRET_ACCESS_KEY - R2 secret
    AWS_ENDPOINT_URL_S3   - R2 location: https://ACCOUNT_ID.r2.cloudflarestorage.com
    """
    terraform.backend('s3')(
        bucket='terraform',
        key=f'{cona}.tfstate',
        region='auto',
        workspace_key_prefix=cona,
        skip_credentials_validation='true',
        skip_metadata_api_check='true',
        skip_region_validation='true',
        skip_requesting_account_id='true',
        skip_s3_checksum='true',
        use_lockfile='true',
        use_path_style='true',
    )
    name = source.rsplit('/', maxsplit=1)[-1]
    terraform.required_providers(**{name: {'source': source, 'version': version}})
    return getattr(provider, name)(**kwargs)


# ruff: noqa: T201
def multisynth(  # noqa: C901, PLR0912
    all_or_conas_or_paths: Iterable[str],
    *,
    change_directory: Path | None,
    hashicorp_configuration_language: bool,
    format_with: str,
) -> None:
    """Generate Hashicorp Configuration Language (HCL) or JSON."""
    global cona  # noqa: PLW0603 synth modules read helicopyter.cona
    if not all_or_conas_or_paths:
        print('No codenames specified. Doing nothing.')
        return

    top_directory = change_directory or Path.cwd()

    if 'all' in all_or_conas_or_paths or 'helicopyter.py' in all_or_conas_or_paths:
        conas_or_paths = {
            file.parent.parent.name
            for file in (top_directory / 'deploys').glob('**/terraform/main.py')
        }
    else:
        conas_or_paths = set(all_or_conas_or_paths)

    for cona_or_path in sorted(conas_or_paths):
        path_to_check = Path(cona_or_path)
        if (
            path_to_check.exists()
            and path_to_check.name == 'main.py'
            and path_to_check.parent.name == 'terraform'
        ):
            cona = path_to_check.parent.parent.name
        else:
            cona = cona_or_path
        module_path = f'deploys.{cona}.terraform.main'
        main = import_module(module_path)
        if not hasattr(main, 'synth'):
            hashicorp_configuration_language = True
            unformatted_body = '\n\n'.join(block.to_hcl() for block in registry)
            registry.clear()
            for singleton in (terraform, terraform.required_providers, terraform.backend, tlocals):
                singleton.attributes.clear()
                singleton._called = False
        # TODO move to cdktf.py
        if hasattr(main, 'synth'):
            try:
                stack = main.synth.__annotations__['stack'](cona)
                main.synth(stack)
            except (AttributeError, KeyError, TypeError):
                python_file = module_path.replace('.', '/') + '.py'
                print(f'`def synth(stack: HeliStack):` appears to be missing from {python_file}')
                raise
            unformatted_body = stack.to_hcl_terraform()['hcl']
        relative_path = (
            f'deploys/{cona}/terraform/main.tf{"" if hashicorp_configuration_language else ".json"}'
        )
        print(f'Generating {relative_path}')
        if hashicorp_configuration_language:
            # pyrefly: ignore[unbound-name]
            unformatted = '# AUTOGENERATED by helicopyter\n\n' + unformatted_body
            try:
                autoformatted = check_output(  # noqa: S603
                    [format_with, *([] if format_with == 'cat' else ['fmt', '-'])],
                    input=unformatted.encode(),
                    stderr=PIPE,
                ).decode()
            except CalledProcessError as error:
                print(f'which {format_with}: {which(format_with)}')
                print(f'{format_with} fmt stderr: {error.stderr}')
                print(
                    f'{format_with} --version:',
                    check_output([format_with, '--version'], stderr=PIPE).decode(),  # noqa: S603
                )
                raise
            formatted = sub(
                r'\n{3,}',
                '\n\n',
                autoformatted.replace('}\n\n\n}', '}\n}').replace('}\nresource', '}\n\nresource'),
            )
            (top_directory / relative_path).write_text(formatted.strip() + '\n')
        # TODO drop or move to cdktf.py
        else:
            dictionary = stack.to_terraform()  # pyrefly: ignore[unbound-name]
            dictionary['//']['AUTOGENERATED'] = 'by helicopyter'
            (top_directory / relative_path).write_text(
                dumps(dictionary, indent=4, sort_keys=True) + '\n'
            )


class Parameters(Tap):
    conas: list[str]  # pyright:ignore[reportUninitializedInstanceVariable]
    directory: Path | None = None
    format_with: str = 'tofu'
    hashicorp_configuration_language: bool = True

    def configure(self) -> None:  # noqa: D102
        self.add_argument('conas', help='space-separated COdeNAmes')
        self.add_argument('-C', '--directory')  # Like make and tar
