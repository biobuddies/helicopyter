"""Test the helicopyter module."""

from pathlib import Path
from sys import modules
from textwrap import dedent

from pytest import MonkeyPatch

from helicopyter import (
    Block,
    data,
    each,
    local,
    multisynth,
    number,
    only_main,
    provide,
    provider,
    quote,
    registry,
    resource,
    string,
    tbool,
    terraform,
    tlocals,
    var,
    variable,
)
from helicopyter.stubgen import annotate, generate


def test_ref_str() -> None:
    assert str(Block('string')) == 'string'
    assert str(Block('terraform').workspace) == 'terraform.workspace'
    assert str(local.cona) == 'local.cona'
    assert str(var.giha) == 'var.giha'
    assert str(string) == 'string'
    assert str(tbool) == 'bool'
    assert str(number) == 'number'


def test_block_str() -> None:
    assert str(resource.null_resource.this) == 'null_resource.this'
    assert str(resource.null_resource.this.id) == 'null_resource.this.id'
    assert str(data.github_repository.helicopyter) == 'data.github_repository.helicopyter'


def test_compile_locals() -> None:
    tlocals(cona='demo', envi=terraform.workspace)
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert hcl == 'locals {\n  cona = "demo"\n  envi = terraform.workspace\n}'


def test_compile_variable() -> None:
    variable.giha(type=string)
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert hcl == 'variable "giha" {\n  type = string\n}'


def test_compile_resource_with_nested_dict() -> None:
    resource.null_resource.this(triggers={'cona': local.cona})
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert hcl == (
        'resource "null_resource" "this" {\n  triggers = {\n    cona = local.cona\n  }\n}'
    )


def test_compile_data() -> None:
    data.github_repository.helicopyter(name='helicopyter')
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert hcl == ('data "github_repository" "helicopyter" {\n  name = "helicopyter"\n}')


def test_compile_provider() -> None:
    provider.aws(region='us-east-1')
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert hcl == 'provider "aws" {\n  region = "us-east-1"\n}'


def test_compile_multiple_blocks() -> None:
    tlocals(cona='demo')
    variable.giha(type=string)
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert 'locals' in hcl
    assert 'variable "giha"' in hcl
    assert hcl.index('locals') < hcl.index('variable')


def test_clear_registry() -> None:
    tlocals(cona='demo')
    first = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert first != ''
    second = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert second == ''


def test_prototype_not_mutated() -> None:
    """Calling a builder must not mutate the prototype for subsequent calls."""
    resource.null_resource.first(triggers={'giha': 'a'})
    resource.null_resource.second(triggers={'giha': 'b'})
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert '"first"' in hcl
    assert '"second"' in hcl


def test_compile_nested_block() -> None:
    """Block values in attrs render as nested blocks without = sign."""
    s3 = Block('backend', 's3')
    s3.attributes = {'bucket': 'terraform', 'key': 'test.tfstate', 'region': 'auto'}
    terraform(backend=s3)
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert 'terraform {' in hcl
    assert '  backend "s3" {' in hcl
    assert '    bucket = "terraform"' in hcl
    assert '    key = "test.tfstate"' in hcl


def test_terraform_nested_blocks_via_parent() -> None:
    """Pre-assigned children auto-attach via parent when called."""
    terraform.backend('s3')(bucket='terraform', key='foundation.tfstate', region='auto')
    terraform.required_providers(github={'source': 'integrations/github', 'version': '6.6.0'})
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert 'terraform {' in hcl
    assert '  backend "s3" {' in hcl
    assert '    bucket = "terraform"' in hcl
    assert '    key = "foundation.tfstate"' in hcl
    assert '  required_providers {' in hcl
    assert '    github = {' in hcl
    assert 'source = "integrations/github"' in hcl
    assert 'version = "6.6.0"' in hcl


def test_provider_github() -> None:
    provider.github(owner='biobuddies')
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert hcl == 'provider "github" {\n  owner = "biobuddies"\n}'


def test_resource_label_chain() -> None:
    """Labels-only __call__ creates child without mutating prototype."""
    resource.github_repository('repo1')(name='repo1', description='First repo')
    resource.github_repository('repo2')(name='repo2', description='Second repo')
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert '"repo1"' in hcl
    assert '"repo2"' in hcl
    assert 'name = "repo1"' in hcl
    assert 'name = "repo2"' in hcl


def test_only_main() -> None:
    """Only data sources and resources inside gain the count guard."""
    guard = 'count = terraform.workspace == "main" ? 1 : 0'
    with only_main():
        resource.github_membership.coving_tron(role='admin', username='covingtron')
        data.github_user.coving_tron(username='covingtron')
    resource.github_membership.always(role='admin', username='always')
    rendered = {str(block): block.to_hcl() for block in registry}
    registry.clear()
    assert guard in rendered['github_membership.coving_tron']
    assert guard in rendered['data.github_user.coving_tron']
    assert guard not in rendered['github_membership.always']


def test_terraform_children_stay_out_of_registry() -> None:
    """Blocks that are attr values in other blocks only render nested."""
    terraform.backend('s3')(bucket='tf', key='cona.tfstate', region='auto')
    terraform.required_providers(github={'source': 'integrations/github', 'version': '~> 6.0'})
    assert registry == [terraform]
    hcl = terraform.to_hcl()
    registry.clear()
    assert hcl.startswith('terraform {')
    assert hcl.count('backend "s3" {') == 1
    assert hcl.count('required_providers {') == 1
    assert '  backend "s3" {' in hcl
    assert '  required_providers {' in hcl


def test_provide(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr('helicopyter.cona', 'demo')
    registry.clear()
    terraform.attributes.clear()
    provider_hcl = provide('integrations/github', '6.6.0', owner='biobuddies').to_hcl()
    terraform_hcl = terraform.to_hcl()
    registry.clear()
    terraform.attributes.clear()
    assert provider_hcl == 'provider "github" {\n  owner = "biobuddies"\n}'
    assert 'key = "demo.tfstate"' in terraform_hcl
    assert 'use_lockfile = "true"' in terraform_hcl
    assert 'workspace_key_prefix = "demo"' in terraform_hcl
    assert 'source = "integrations/github"' in terraform_hcl


def test_multisynth_isolates_deploys(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    """Each deploy's terraform block must render in its own call order, not a predecessor's."""
    registry.clear()
    terraform.attributes.clear()
    for cona, body in {
        'aaa': """
            from helicopyter import terraform
            terraform.required_providers(github={'source': 'integrations/github'})
            terraform.backend('s3')(bucket='tf', key='aaa.tfstate')
        """,
        'bbb': """
            from helicopyter import terraform
            terraform.backend('s3')(bucket='tf', key='bbb.tfstate')
            terraform.required_providers(github={'source': 'integrations/github'})
        """,
    }.items():
        (tmp_path / 'deploys' / cona / 'terraform').mkdir(parents=True)
        (tmp_path / 'deploys' / cona / 'terraform' / 'main.py').write_text(dedent(body).lstrip())
    (tmp_path / 'deploys' / '__init__.py').write_text('')
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.delitem(modules, 'deploys', raising=False)
    multisynth(
        ['aaa', 'bbb'],
        change_directory=tmp_path,
        hashicorp_configuration_language=True,
        format_with='cat',
    )
    for name in [module for module in modules if module.startswith('deploys')]:
        del modules[name]
    assert (tmp_path / 'deploys' / 'aaa' / 'terraform' / 'main.tf').read_text() == dedent("""
        # AUTOGENERATED by helicopyter

        terraform {
          required_providers {
            github = {
              source = "integrations/github"
            }
          }
          backend "s3" {
            bucket = "tf"
            key = "aaa.tfstate"
          }
        }
    """).lstrip()
    assert (tmp_path / 'deploys' / 'bbb' / 'terraform' / 'main.tf').read_text() == dedent("""
        # AUTOGENERATED by helicopyter

        terraform {
          backend "s3" {
            bucket = "tf"
            key = "bbb.tfstate"
          }
          required_providers {
            github = {
              source = "integrations/github"
            }
          }
        }
    """).lstrip()


def test_boolean_unquoted() -> None:
    assert quote(True) == 'true'  # noqa: FBT003
    assert quote(False) == 'false'  # noqa: FBT003


def test_list_quoting() -> None:
    assert quote(['a', 'b', 3]) == '["a", "b", 3]'


def test_string_escaping() -> None:
    assert quote('"first"\nsecond') == '"\\"first\\"\\nsecond"'


def test_labels_plus_kwargs() -> None:
    """__call__ with both labels and kwargs mutates self in place."""
    block = terraform.backend('s3')(bucket='tf', key='x.tfstate')
    registry.clear()
    assert block.kind == 'backend'
    assert block.labels == ('s3',)
    assert block.attributes == {'bucket': 'tf', 'key': 'x.tfstate'}


def test_empty_attrs_block() -> None:
    empty = Block('empty')
    empty()
    registry.clear()
    assert empty.to_hcl() == 'empty {}'


def test_list_attribute_in_block() -> None:
    variable('myvar')(kind='list', default=['a', 'b', 'c'])
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert '["a", "b", "c"]' in hcl


def test_labels_and_kwargs_in_one_call() -> None:
    """Single __call__ with labels+kwargs creates child without mutating prototype."""
    first = resource('null_resource', 'first', count=1)
    second = resource('null_resource', 'second', count=2)
    backend = terraform.backend('s3', bucket='tf')
    blocks, nested = registry.copy(), terraform.attributes.copy()
    registry.clear()
    terraform.attributes.clear()
    assert blocks == [first, second, terraform]
    assert nested == {'backend': backend}
    assert (first.labels, first.attributes) == (('null_resource', 'first'), {'count': 1})
    assert (second.labels, second.attributes) == (('null_resource', 'second'), {'count': 2})
    assert (backend.labels, backend.attributes) == (('s3',), {'bucket': 'tf'})
    assert resource.labels == terraform.backend.labels == ()


def test_for_each_moved() -> None:
    """Each references, from_ keyword, and instance addresses render for_each with moved."""
    Block('moved')(from_=resource.null_resource.old, to=resource.null_resource.this['new'])
    resource.null_resource.this(for_each={'new': 1}, triggers={'value': each.value})
    hcl = '\n\n'.join(block.to_hcl() for block in registry)
    registry.clear()
    assert '  from = null_resource.old' in hcl
    assert '  to = null_resource.this["new"]' in hcl
    assert '    value = each.value' in hcl


def test_nested_blocks_repeat_empty_and_stay_out_of_registry() -> None:
    """Lists of blocks repeat, empty blocks keep braces, and only top-level blocks register."""
    resource.github_repository_ruleset.this(
        bypass_actors=[Block('bypass_actors')(actor_id=1), Block('bypass_actors')(actor_id=2)],
        lifecycle=Block('lifecycle')(),
        rules=Block('rules')(creation=Block('creation')()),
    )
    assert [block.kind for block in registry] == ['resource']
    hcl = registry[0].to_hcl()
    registry.clear()
    assert hcl.count('  bypass_actors {') == 2
    assert '  lifecycle {}' in hcl
    assert '    creation {}' in hcl
    assert ' = [' not in hcl


GITHUB_SCHEMAS = {
    'registry.opentofu.org/integrations/github': {
        'provider': {'block': {'attributes': {'owner': {'type': 'string', 'optional': True}}}},
        'resource_schemas': {
            'github_repository': {
                'block': {
                    'attributes': {
                        'description': {'type': 'string', 'optional': True},
                        'etag': {'type': 'string', 'computed': True, 'optional': True},
                        'full_name': {'type': 'string', 'computed': True},
                        'name': {'type': 'string', 'required': True},
                        'topics': {'type': ['set', 'string'], 'optional': True},
                    },
                    'block_types': {'pages': {'nesting_mode': 'list', 'block': {}}},
                }
            }
        },
        'data_source_schemas': {
            'github_repository': {
                'block': {'attributes': {'name': {'type': 'string', 'optional': True}}}
            }
        },
    }
}


def test_stubgen_generate() -> None:
    """Resources become Args TypedDicts and Call Protocols; computed-only attributes drop."""
    stub = generate(GITHUB_SCHEMAS)
    compile(stub, '__init__.pyi', 'exec')
    assert 'class GithubRepositoryArgs(TypedDict, total=False):' in stub
    assert '    name: Required[str | Block]' in stub
    assert '    topics: list[str | Block] | str | Block' in stub
    assert '    etag: str | Block' in stub
    assert 'full_name' not in stub
    assert '    pages: Block | dict[str, Any] | list[Any]' in stub
    call = '    def __call__(self, **attributes: Unpack[GithubRepositoryArgs]) -> Block: ...'
    assert call in stub
    assert '    github_repository: Builder[GithubRepositoryCall]' in stub
    assert '    github_repository: Builder[DataGithubRepositoryCall]' in stub
    assert '    github: GithubProviderCall' in stub
    assert stub.index('class Block:') < stub.index('class GithubProviderArgs')


def test_stubgen_annotate() -> None:
    assert annotate('bool') == 'bool | str | Block'
    assert annotate(['map', 'string']) == 'dict[str, str | Block] | str | Block'
    assert annotate(['object', {'id': 'string'}]) == 'dict[str, Any]'
    assert annotate('dynamic') == 'Any'


def test_stubgen_skips_keywords() -> None:
    """Python keywords cannot be keyword arguments, so they stay out of TypedDicts."""
    stub = generate(
        {
            'x/y/z': {
                'resource_schemas': {
                    'z_thing': {
                        'block': {
                            'attributes': {
                                'class': {'type': 'string', 'optional': True},
                                'valid': {'type': 'string', 'optional': True},
                            }
                        }
                    }
                }
            }
        }
    )
    compile(stub, '__init__.pyi', 'exec')
    assert 'class:' not in stub
    assert '    valid: str | Block' in stub
