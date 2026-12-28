# Boolean queries with Tantivy semantics

Set `tantivy_boolean: true` in [ParseOptions](syntax.md#configuring-the-blood-parser)
to use Tantivy 0.26.2's Boolean conventions. The option defaults to `false`.
Use [index parsing](index-parse.md) to account for stopwords and the
analyzers on the snapshot you search:

```sh
echo '{"text":"fox AND -blue","options":{"default_fields":["body"],"tantivy_boolean":true}}' |
  th parse-index "$idx"
```

`parse_with_options`, `parse_typed` and their lenient variants also accept
the option. They cannot prune ordinary stopwords using a snapshot's analyzer.
All return the usual `Query` or `LenientQuery`; Boolean structure and boosts
can appear in `nodes`. Direct queries and `parse(text)` keep their existing
behavior.

## Combining terms

With `body` as the default field and `the` filtered out:

| Input | Result |
| --- | --- |
| Empty input or `the` | No hits |
| `fox AND -blue` or `fox NOT blue` | Require `fox` and exclude `blue` |
| `fox AND NOT blue` | No hits: `NOT blue` forms a required negative-only subquery |
| `fox OR -blue` | Only `fox` can supply hits |
| `fox AND red OR -blue` | Require both `fox` and `red` |
| `+fox OR red` | Require `fox`; a match on `red` adds score |
| `fox AND the` | Require `fox` |
| `fox AND the^2` | No hits: the boosted empty operand remains required |

A run of explicit `AND`s forms one alternative. With
`conjunction_by_default: true`, unmarked neighbors are required. For
example, `fox OR red blue` requires `blue`; `fox` and `red` can add score.
Use explicit parentheses when combining operators.

Strict parsing rejects an exclusion-only root such as `-fox` or `the -fox`.
`parse-index-lenient` warns and adds a match-all alternative, so `-fox`
returns documents without `fox`. Check the warnings before running
recovered queries: `-the` and even `the the` can return every document.
A trailing `AND` can become a literal term without a warning. Offsets count
UTF-8 bytes from zero.

## Scores and limits

- `fox fox` scores once. `fox +fox`, `fox OR "fox"` and `(fox fox)^2`
  retain both contributions. Boosting a group preserves duplicates inside it.
  Nested boosts multiply: `((fox fox)^0.5)^2` scores twice as much as `fox`.
- A standalone `*` matches all documents. `fox AND *` scores like `fox`.
  In `(fox AND *)^2`, the wildcard contributes one before multiplication.
  Write `(*)^2` to boost a standalone wildcard: the 0.26.2 Python binding
  can panic on strict `*^2`.
- Strict and lenient scores can differ even with no warnings. For example,
  strict parsing flattens `+fox (* OR blue)` and drops the redundant
  wildcard. Lenient parsing keeps the inner alternative and its score.
- Wildcard scoring uses each segment's physical term dictionary. For
  `blue AND (* OR foo)`, a segment without postings for `foo` scores like
  `blue`. Where `foo` has postings, the wildcard adds one and a matching
  `foo` adds its own score. The same rule applies to `blue AND (* -foo)`:
  a surviving `blue` gets the extra point only in segments containing
  `foo`. Filtering out the `foo` rows leaves the dictionary unchanged.
  Deleted postings also count until the segment is rewritten. For a phrase,
  all words must have postings in one field, even if no row matches the phrase.
  Scored JSON terms and phrases use the physical postings at the requested
  field and path. A word present only at another path does not count.
- Tallyho's [query limits](syntax.md#representation-and-limits) still apply.
  Duplicate leaves and default-field expansions consume the 256-clause
  budget before deduplication. Parsing allows 1,024 syntax nodes and
  32 warnings. Invalid options and resource limits also fail lenient parsing.

You can parse before opening an index and reuse the query across snapshots.
Keep the full returned JSON: `Query.tantivy_boolean` enables per-segment
scoring when a wildcard remains in a tree, and `Node.tantivy_optional`
distinguishes optional terms combined with exclusions from requirements.
Both fields are omitted for default parsing. Search and explanations
use the same scoring decisions without changing the query or which
documents match.

The option covers Boolean grouping, occurrences, deduplication and recovery.
Tallyho retains its own [typed literals](typed-parse.md), prefix and fuzzy
operators. Select `tantivy_phrase_prefix` and `tantivy_slop` separately.

## Check against 0.26.2

Use the [conformance environment](../testing/conformance.md) and a release build:

```sh
python3 -ISB tests/parse_boolean_conformance.py ./th --binding "$TANTIVY_PATH"
```

The [comparison](../../tests/parse_boolean_conformance.py) checks strict
acceptance, lenient warning counts, exclusion-only errors, hit IDs, totals
and scores for each mode independently. It uses synthetic documents and
enables `tantivy_stats` and `tantivy_norms` at search time. It also checks
scores and explanations before and after a second commit introduces a
previously absent term.
