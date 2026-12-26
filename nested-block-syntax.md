# Nested Block Syntax Options

Nested blocks currently repeat their type: the keyword names it, then `Block()` names it again.

```python
resource.github_repository_ruleset.main(
    bypass_actors=[Block('bypass_actors')(actor_id=1), Block('bypass_actors')(actor_id=2)],
    lifecycle=Block('lifecycle')(),
    rules=Block('rules')(
        deletion=True, pull_request=Block('pull_request')(required_approving_review_count=0)
    ),
)
```

HCL distinguishes blocks (`rules { ... }`) from object attributes (`rules = { ... }`), and
OpenTofu rejects one written as the other, so a plain `dict` cannot stand in for a block without
more information. Every option below renders the same HCL as the example above.

## A. `nest(...)` named by its keyword

```python
resource.github_repository_ruleset.main(
    bypass_actors=[nest(actor_id=1), nest(actor_id=2)],
    lifecycle=nest(),
    rules=nest(deletion=True, pull_request=nest(required_approving_review_count=0)),
)
```

`nest` is a `Block` without a type; `Block.__call__` assigns each `nest` (or list of them) the
keyword it arrived under. About ten lines, prototyped. Reads most like HCL and repeats cleanly.
The type appears only once, so a typo in the keyword is a typo in the block type, same as today.

## B. `**Nest(...)` splatting `{type: block}`

```python
resource.github_repository_ruleset.main(
    bypass_actors=[Block('bypass_actors')(actor_id=1), Block('bypass_actors')(actor_id=2)],
    **Nest('lifecycle'),
    **Nest('rules', deletion=True, **Nest('pull_request', required_approving_review_count=0)),
)
```

`Nest(kind, **kwargs)` returns `{kind: Block(kind)(**kwargs)}`. A three-line function, prototyped.
Repeated blocks cannot use it: Python rejects the same keyword twice, so they keep `Block` lists.
Splats can also hide keywords from type checkers and readers skimming for `rules=`.

## C. Provider schema decides

```python
resource.github_repository_ruleset.main(
    bypass_actors=[{'actor_id': 1}, {'actor_id': 2}],
    lifecycle={},
    rules={'deletion': True, 'pull_request': {'required_approving_review_count': 0}},
)
```

`multisynth` reads `tofu providers schema -json` and renders a `dict` as a block wherever the
schema says block. Shortest Python, and it catches unknown block types early. But synthesis would
need `tofu init` and provider downloads first, `lifecycle` and other meta-arguments need a
built-in table, and output silently depends on the provider version. Largest change by far.

## D. Keep `Block(...)`

Explicit and already working, including repeated and empty blocks. The repetition costs a few
characters per nested block; deployments here nest two or three levels at most.

## Recommendation

A, if the repetition is worth removing; otherwise D. B saves little and cannot repeat. C trades
the repetition for a slower, provider-dependent synthesis.
