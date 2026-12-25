# Fuzzy edit distance

Set `distance` and `transpose` on a `fuzzy` or `fuzzy_prefix` clause.
The defaults allow one edit, including an adjacent swap.

```json
{"kind":"fuzzy","field":"title","text":"abcd","distance":2,"transpose":true}
```

`distance` accepts 0, 1 or 2. Zero requires an exact term or prefix.
Each insertion, deletion or substitution costs one edit. The matcher
counts Unicode scalar values after analysis, so replacing `猫` with `a`
costs one edit.

With `transpose: true`, swapping two adjacent scalars costs one edit.
The matcher uses optimal string alignment (OSA): a swap consumes both
scalars. Two disjoint swaps can change `abcd` to `badc` in two edits.
Changing `ca` to `abc` takes three because OSA cannot insert a scalar
inside an already swapped pair. Set `transpose: false` for Levenshtein
distance. Then `abcd` and `abdc` are two edits apart.

## Prefixes

`fuzzy_prefix` compares the whole query token with **any** prefix of the
indexed term. For example, `abc` matches `acbdef` at distance one even
with swaps disabled: delete `b` to obtain `ac`. The remaining suffix is
free. The empty prefix counts too, so a two-scalar query with distance
two matches every term in the selected field.

## Work per query

Version 1 segments scan the dictionary. Newer segments walk the field's
finite-state transducer in ordinal order. The default one-edit matcher
keeps its specialized state. The configurable matcher decodes the query
once and keeps two rows of edit costs. At depth `d`, only query columns
within `distance` of `d` can qualify. Each visited arc therefore requires
at most five cell updates. A dead row prunes the branch. An accepted
prefix emits the subtree's ordinal range immediately.

Traversal is iterative and saves state only for pending siblings.
Memory grows with query length, pending branches and matching ordinals.
A broad query can still return the entire dictionary.
