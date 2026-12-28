# Query syntax

`title:(database OR "schema change"~2)^1.5 AND NOT draft year:[2020 TO *]`
searches titles, excludes drafts and requires a year of at least 2020.

Separate clauses with whitespace. Uppercase `NOT` binds first, then `AND`,
then `OR`. Whitespace between alternatives means `OR`. Parentheses group
expressions. A field applies to the next operand or group.
An inner field overrides the group field.

| Example | Meaning |
| --- | --- |
| `cat`, `cat*` | Exact term, prefix |
| `cat~`, `cat~2*` | Fuzzy term or prefix. Use `~0`, `~1` or `~2` for the edit distance. Bare `~` means one edit. |
| `"red fo"*`, `"red fo"*~2` | Prefix on the last word of an ordered phrase. Slop may also precede the star: `"red fo"~2*`. |
| `*`, `title:*` | All documents, or documents with a title |
| `title:IN [cat dog "C++"]` | Match any analyzed term in the set |
| `"red fox"`, `"red fox"~2` | Adjacent words, or ordered words with at most two skipped positions in total. Bare `~` allows one. |
| `body:/colou?r/` | Regex over a whole normalized term |
| `+cat dog -bird` | Require cat, score dog if present, exclude bird |
| `(cat OR dog)^2` | Multiply the group score by two |
| `n:[-5 TO 10]` | Inclusive numeric filter |
| `n:{-5 TO 10]`, `n:[0 TO 10}` | Numeric clauses for −5 < n ≤ 10 and 0 ≤ n < 10 |
| `tag:["A" TO "D"}` | Keyword clause from A up to, but excluding, D |

Attach signs, fields and suffixes without spaces. Use `\"` and `\\` in
quoted values. Escape `/` as `\/` in regexes. Other regex escapes pass through
to the engine. Boosts accept nonnegative decimal numbers.

Separate set entries with whitespace. Use uppercase `IN` followed by
whitespace and `[` in a field or field group. Without the bracket, `title:IN`
searches for the word IN. Inside a set, `AND`, `OR` and `NOT` are words. Bare
words are alphanumeric. The parser preserves case and passes punctuation in
quoted entries and phrases to the analyzer. Each set entry should analyze to
one term. Use `raw_fuzzy_prefix` for an indexed spelling containing literal
punctuation. Raw clauses preserve case.

## Signs and alternatives

Signs apply within the nearest enclosing parentheses, or the whole query
at the top level. Whitespace and explicit `OR` follow the same rules:

- `+` requires the entire `AND` alternative. Both `+cat AND dog bird`
  and `+cat AND dog OR bird` require cat and dog. Bird adds score if present.
  To allow bird alone, use `(cat AND dog) OR bird`.
- `-` excludes matches across all alternatives in the group. In
  `-cat AND dog OR bird`, a document must contain dog or bird and must
  exclude cat. Use `NOT cat AND dog OR bird` to allow bird with cat.
- All alternatives marked with `+` must match. In `+cat +dog bird`, only
  bird is optional. Without a `+`, at least one alternative must match
  if any remain after removing exclusions. A query with only exclusions
  matches every document that passes them.

Use one sign per operand. `NOT -cat` and `NOT +cat` are invalid, including
after repeated `NOT`. Use parentheses to negate a group, as in `NOT (+cat dog)`.

## Ranges

For [typed queries](typed-parse.md#text-ranges), the schema determines
the bound type. The following rules apply to the untyped parser.

Use uppercase `TO` between bounds. Square brackets include an endpoint;
braces exclude it. `*` leaves a side open. Unquoted bounds are signed
64-bit integers. Quote keyword bounds, including numeric-looking strings
and a literal `"*"`. Keyword comparisons use lexicographic order and
preserve case. Both bounds must have the same type and appear in order.
With two open ends, the parser assumes a numeric field.

A positive, inclusive numeric range at the top level stays in `Query.ranges`
for compatibility. It filters the whole query, contributes no score and
accepts a redundant `+`. For example, `+cat AND year:[2020 TO *] dog`
requires cat and scores dog if present. `-cat AND year:[2020 TO *] dog`
excludes cat and requires dog. Both require a year of at least 2020.

Other ranges are ordinary clauses (`number_range` or `tag_range`), so
signs, boosts and Boolean operators apply. Use parentheses to choose
the scope of an inclusive numeric range:

- `(cat OR dog) year:[2020 TO *]` filters both alternatives.
- `cat OR (year:[2020 TO *])` lets the year alone satisfy the query.
- `cat OR year:[2020 TO *]` is invalid: a top-level `OR` cannot share
  a group with a global range filter.
- `cat AND NOT year:[2020 TO *]` excludes matches in the range.
- `cat year:{2020 TO *]` accepts either alternative. Use `AND` to require both.

## Representation and limits

`parse` keeps simple queries flat. Groups and Boolean operators produce
postorder `nodes` with the root last. Signs constrain alternatives in their
group. With a required alternative, optional matches contribute score via
an `or` node with `minimum: 0`.

Limits: 65,536 input bytes, 256 clauses and ranges combined,
256 entries per term set (one clause), 32 levels of parentheses and
`NOT`, 1,024 nodes, 1,024 skipped phrase positions and 320 bytes per boost.

## Configuring the Blood parser

Use `parse_with_options(text, options)` to get a `Query` or a Tallyho
`Error`. `ParseOptions` supports JSON. This example requires both words,
allows each word in either field and gives title matches twice the weight:

```blood
let options = ParseOptions {
    conjunction_by_default: true,
    default_fields: ["title", "body"],
    field_boosts: [FieldBoost { field: "title", boost: 2.0 }],
    fuzzy_fields: [FuzzyField { field: "body", distance: 1 }]
}
let query = parse_with_options("red fox", options)?
```

- `conjunction_by_default` defaults to `false`. Set it to `true` for
  implicit `AND` at every nesting level. Explicit `OR` still separates
  alternatives: `red fox OR cat` means `(red AND fox) OR cat`.
- `tantivy_slop` enables [Tantivy's phrase matching rules](phrases.md#tantivy-phrase-slop) for
  quoted phrases with a positive slop. For example, `"red fox"~2` then
  accepts `fox red`. Phrase prefixes keep ordered positions.
- `tantivy_phrase_prefix: true` requires at least two analyzed tokens for
  quoted text prefixes, as in Tantivy 0.26.2. For example, `"be"*` fails
  strict parsing with simple analysis. Lenient parsing drops the operand
  and warns at its UTF-8 byte offset. The default still accepts `"be"*`.
  This option leaves `be*`, unquoted compounds and direct clauses unchanged.
  `parse_with_options` uses simple analysis; `parse_typed` honors field
  overrides. Use [`parse_index`](index-parse.md) for the snapshot default.
- `default_fields` defaults to `[]`, leaving unqualified terms open to
  all fields. With a list, each unqualified text operand becomes a choice
  across those fields. A sign applies to the whole choice. A phrase
  must match within one field. Explicit fields and scoped groups override
  the list. A standalone `*` still matches every document.
- `field_boosts` multiply each named clause's boost, including explicit
  fields. Use finite, nonnegative values. Global range filters have no score.
- `fuzzy_fields` affect plain terms in the named fields. Defaults are
  `distance: 1` (allowed: 0–2), `transpose: true` and `prefix: false`.
  Explicit `~` and `*` suffixes take precedence. Phrases stay phrases.
  Both field settings require a resolved name. Include the field in
  `default_fields` to apply them to unqualified input.
- `punctuation` defaults to `true`. For an unquoted operand, one run of
  Unicode letters and numbers becomes a term (`C++` → `C`). Multiple
  runs become an ordered phrase (`red-fox` → `"red-fox"`). A trailing
  `*` selects a phrase prefix. An operand with no words is invalid.
  Query delimiters retain their syntax, including leading signs and
  a leading `/` for regexes. The parser uses these rules before the
  index analyzer runs. Use `parse(text)` or `ParseOptions { punctuation: false }` for the original alphanumeric grammar.

Each option list accepts up to 256 unique field names, each up to 256
bytes. Names use ASCII letters, digits and underscores and cannot start
with a digit. Each field alternative counts toward the clause limit.

### Recovering from typing errors

`parse_lenient(text, options)` returns a `LenientQuery` with `query` and
`warnings`. Each `ParseWarning` has a `message` and a zero-based UTF-8 byte
`offset`. An offset at the input length indicates missing syntax at the end.
For example, `cat bad~3 dog` keeps `cat` and `dog` and warns at byte 4.

Recovery skips malformed operands and unexpected operators, ignores extra
closing parentheses and closes unfinished groups at the end. An unclosed
quote can consume the rest of the input. If `OR` shares a group with a
global range filter, the filter applies to all alternatives and the parser
warns. Blank input still matches all documents. Nonblank input with no
surviving operands or filters yields a `none` clause.

Dropping an operand can broaden a search. Use strict parsing when every
constraint must hold. Invalid options and resource limits still fail the
call. A 33rd warning returns `Limit`. Search may still reject a parsed
query, for example if a regex fails to compile.

## How search plans a `Query`

Parsing produces a `Query` without consulting the index. Search validates
it against the snapshot's analyzers, even on an empty index or with `limit: 0`.
`Query {}` matches all live rows with offset 0 and limit 10. A `Clause`
defaults to `kind: "term"`, `occur: "should"`, boost 1 and all text fields.

- In a flat query every `must` must match and every `not` must fail. If
  there are `should` clauses and no `must`, at least one `should` must
  match. Matching several fields satisfies a clause once.
- `allowed_ids` defaults to unrestricted. An explicit empty list accepts
  no rows. Every [global filter](#global-filters) must also pass.
- With `nodes`, every clause must be a `should` referenced by at least
  one leaf. Each non-root node must have exactly one parent and precede
  it. Leaves can reuse a clause. `and` and `or` sum matching scores;
  `or.minimum` defaults to 1 and can be zero. `dismax` takes the best
  matching score plus `tie_breaker` times the rest (default 0, range 0–1).
  `not` inverts one child and scores zero. `constant` retains one child's
  membership and scores 1 before its boost. Clause and node boosts must
  be finite and nonnegative.
- Analyzed terms, prefixes, fuzzy operands and individual set entries
  must each produce one token. A phrase needs 1–1,024 tokens. With
  [field analyzers](../analysis/field-analysis.md), search skips invalid alternatives
  of an unqualified clause and sums matching field scores. No valid
  alternative means `.Invalid`; any `.Limit` rejects the query.
- `raw_` term, phrase and set variants bypass analysis:
  supply `text` for one spelling or `terms` for a phrase or set. Sets
  require a field and deduplicate spellings. Empty spellings in exact
  terms, sets and [phrase slots](phrases.md) require the `raw` tokenizer.
  Prefix and fuzzy operands, including the final slot of a phrase prefix,
  must be nonempty.
- [Text ranges](typed-parse.md#text-ranges) require a field. Use
  `text_range` to analyze the bounds or `raw_text_range` to compare
  indexed spellings directly.
- Fuzzy distance counts edits on Unicode scalars. `transpose: true` (default)
  counts an adjacent swap as one edit, with no overlapping swaps.
  Set it to `false` for insertions, deletions and substitutions only.
  A fuzzy prefix can match the empty prefix if the radius covers the
  entire query. Explicit fuzzy suffixes use the clause defaults for
  transpositions even when a `FuzzyField` disables them for plain terms.

Direct `Query` construction allows 256 clauses, 1,024 nodes and 1,024
entries across `tags`, `tag_filters` and `ranges` combined. Each `TagFilter`
allows 1,024 entries across `include` and `exclude` combined.
Each clause allows 65,536 bytes of `text` and
up to 1,024 `terms` totaling 65,536 bytes. Regex phrases have a lower
[slot limit](phrases.md). The parser has its own limits above.

## Query planning limits

Each query plan allows **16 MiB of input**, **16 MiB of planned output**,
**8,192 field expansion attempts** and **16,777,216 units of analyzer
filter work**. Exceeding any limit returns
`Error.Limit`. In `filter_buckets`, `aggregate_tree`, `aggregate_tree_shard`
and [multi_collect](../aggregation/multi-collect.md), the base query and all selections
share these allowances on each index, even an empty one. This includes
each named filter and the predicate generated for `missing`. `other`
uses no additional plan.

Only configured compound and shingle filters spend the shared
`VariantBudget.filter_work` allowance:

- Each time the planner compiles a compound dictionary, it charges each
  entry's byte length plus one. During analysis, it also charges the byte
  length of every prefix it inspects.
- Each shingle window costs the byte length of its joined text, including
  spaces. For example, the overlapping windows `red fox` and `fox cub`
  cost 14 units in total.

Discarding a field alternative leaves the work already spent on it charged.

For ordinary clauses, including raw clauses and queries without a schema:

- Input counts the bytes of `text`, each supplied term and each string range
  endpoint, plus 24 bytes per term and 8 bytes per explicit position.
- Output counts the field name, retained words and string range endpoints
  in bytes, plus 24 bytes per word, 8 bytes per position and 4 bytes per
  Unicode scalar cached for fuzzy keyword matching. Sets count all supplied
  terms on input and distinct spellings on output.

For example, if a synonym replaces `x` with a 256-byte word, the phrase
`x x` costs 3 input bytes. With two positions and no field name it costs
576 output bytes: twice the sum of 256, 24 and 8.

[Field expansion](../analysis/field-analysis.md) charges input for each attempted
field and output for each retained alternative. A discarded alternative
still costs one attempt. A named field and a clause planned once with
the default analyzer use no expansion attempts.

When all text fields inherit one analyzer, a single-token operand stays
unqualified even if some fields omit positions. A multi-token phrase in
that schema spends one attempt and one input copy per indexed text field
when it needs to exclude fields without positions. Analysis runs once;
only positional fields contribute words to the output budget.

[JSON predicates](../fields/json-fields.md#registered-json-fields) charge the encoded clause once
on input. Output includes the encoded path, exact value, range endpoints,
words and the scoring key for a [scored term](../fields/json-lexical.md), as
applicable. Add 24 bytes per word, 8 per position or ordering entry and
4 per cached scalar. A JSON base clause and an ordinary text filter
therefore draw from the same byte limits.

Planning has separate counters from [JSON execution](../fields/json-fields.md#limits),
tree filter declarations and [shard signatures](../aggregation/trees.md#combining-shards).
[Reducing zero shards](../aggregation/selections.md#validation-without-shards)
checks filter structure without building executable plans.

## Global filters

Use Tallyho 0.7 or newer for `tag_filters` and `Range.exclude`.
The [0.6 CLI](../compatibility.md) drops `tag_filters` and treats an
excluded numeric range as an inclusion, even on a compatible index.

`tags`, `tag_filters` and `ranges` apply to the whole query and add no score.
Each `tags` entry requires an exact name and value. To accept alternatives
or rule out values, add a `TagFilter`:

```json
{
  "tag_filters": [{"name":"label","include":["red","blue"],"exclude":["draft"]}],
  "ranges": [{"name":"price","low":0,"high":10,"exclude":true}]
}
```

This accepts `red` or `blue`. A row with both `red` and `draft` fails.
A missing price passes, but prices `[5, 20]` fail because 5 is in range.

- A nonempty `include` requires at least one match. Any `exclude` match
  rejects the row. Both lists default to empty. A missing tag passes
  only when `include` is empty. Separate filters on the same field can
  match different values.
- `TagFilter` compares raw tags on untyped indexes. Every typed schema
  requires an indexed `Keyword` field for `TagFilter`. Matching is
  case-sensitive and exact by default. Set `substring: true` for literal
  containment in both lists.
- `Range` takes inclusive `i64` index keys with `low <= high`. By default
  at least one value must fall inside the interval. Set `exclude: true`
  (`.Some(true)` in Blood) to reject any such row. Both forms use the
  same indexed numeric field rules.

## Execution and pagination

`search` returns a `Page` with generation, exact total and ranked hits.
`top_k` returns just the hits. Both retain at most `offset + limit` hits,
using saturating addition and capping at the live row count. A zero limit
or an offset at least that count disables ranking. Membership still runs
for the total. See [count and streaming visits](../results/collectors.md#count-or-visit-matching-ids) for a separate
path that ignores pagination.

The planner suppresses scores for prohibitions, zero boosts and descendants
of `not` or `constant`. A clause shared with a scoring leaf still needs
its score there. Only active [BM25 clauses](scoring.md) need collection
statistics. See [explanations](../results/relevance.md) for overflow behavior.

With default analysis and no v1 segments, a flat disjunction of ordinary
`should` terms can use block score bounds. It requires default decay and
no filters, numeric sort or tie field. `search` counts the live union even
when it can skip scoring. `top_k` can also skip decoding losing blocks.
Opening a mapped block list still checks its full CRC. Both fall back to
`search_exhaustive` for other plans. That path can scan one exact list
directly; the general matcher keeps per-row state for one segment at a
time. Nested plans also store matching [clause/row pairs](../results/collectors.md).
