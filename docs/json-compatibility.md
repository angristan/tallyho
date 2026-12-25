# Expand dotted JSON keys and infer dates

Set `expand_dots` and `infer_dates` independently on a registered `Json`
field. Both default to false. Each requires indexing, fast access or both.
They change the projection, so reindex the original objects when changing
either declaration. The [schemaless helpers](json-fields.md) are unchanged.

```sh
th commit-typed index <<'JSON'
{"schema":{"retain_source":true,"fields":[
  {"name":"meta","kind":"Json","fast":true,"expand_dots":true,"infer_dates":true}
]},"documents":[{"id":"a","fields":[{"name":"meta","value":{"Json":{
  "value":"{\"event.at\":\"1970-01-01T01:00:00.250+01:00\"}"
}}}]}]}
JSON
th query-typed index 'meta:["event","at"]@date:1970-01-01T00:00:00Z'
th query-typed index 'meta:["event","at"]@date:[250 TO 250]'
echo '{"id":"a","field":"meta","keys":["event","at"],"kind":"Date"}' | th fast-json index
th get-typed index a
```

Both queries match `a`. The fast read returns `{"Date":{"value":250}}`
in `values`. The stored object still has the dotted key and original
offset. [Storage settings](typed-json-design.md#storage-and-execution)
control retrieval. Compaction replays the original JSON, including
duplicate keys and whitespace.

## Keys

`expand_dots` splits a decoded member name at every ASCII dot, including
`\u002e`. For `{"a.b":1,"a":{"b":2}}`, read `["a","b"]` to get both
values in source order. The query key array always names exact components:
`["a.b"]` selects the literal key and finds neither value with expansion
enabled. With expansion off, the two paths return `1` and `2` separately.

Empty components survive: `.a.` becomes `["","a",""]`. Synthesized
parents satisfy `@exists`. A fast existence test on the parent needs
`subpaths: true` to see descendant scalars. Each extra component consumes
one level and one value from the [document limits](typed-json-design.md#limits).

## Dates

`infer_dates` applies Blood's `date_value` to decoded timestamp strings.
It converts RFC 3339 timestamps with an offset to signed Unix milliseconds,
rounding down even before 1970. Date-only strings, invalid dates and strings
the parser cannot represent remain ordinary text. An inferred date contributes
one value to indexed field length. It has no string tokens and does not
match `@exact`, text queries or numeric selectors. A path can contain
dates, numbers and ordinary strings together.

- `@date:` accepts an RFC 3339 timestamp or signed milliseconds.
  A bare term and `typed_json_equal(..., .Date(ms))` compare whole seconds
  truncated toward zero, as observed for JSON date terms in Tantivy 0.26.2.
  Around the epoch, `-500`, `0` and `250` all match the same term.
- A range, including `[250 TO 250]`, compares **milliseconds**. The two
  endpoints must match one occurrence. `typed_json_range` uses indexed
  access. `typed_json_fast_range` and the `FastRange` predicate work on
  fast-only fields too. Supply `.Date(ms)` bounds to either helper.
- For [fast reads and aggregations](json-fast.md), select
  `{"field":"meta","keys":["event","at"],"kind":"Date"}`. Use the same
  selector as `json` on a sort key with `kind: "json"` and `field: ""`.
  Terms use decimal milliseconds; metrics and `date_histogram` use the
  same units as ordinary `Date` fields. Missing values follow the existing
  JSON sort and bucket rules.

Tantivy's date columns can retain finer precision. Values and query bounds
below one millisecond can collapse in Tallyho. Tantivy's parser can also
search a text alternative alongside a date term. Use an explicit `OR` to
include such text in Tallyho.

## Storage compatibility

The base formats remain 10 and 11. Declaring either option, including
explicit `false`, sets `0x20000` in `CURRENT` and each segment. Older
readers reject this extension. Field layout bits 13–14 encode `expand_dots`
and 15–16 encode `infer_dates` (0 omitted, 1 false, 2 true). Groups with
dates set bit 1 in the null flag byte and append a nonempty signed key
vector after the strings. Bit 0 retains the null marker. The inline and
dictionary layouts share this encoding. With both declarations omitted,
the existing bytes and defaults remain unchanged.

## Comparison with Tantivy 0.26.2

Run the [synthetic driver](../tests/json_options_conformance.py) with
the trusted [Python binding](benchmark.md) and a release CLI:

```sh
python3 -ISB tests/json_options_conformance.py ./th --binding "$TANTIVY_PATH"
```

The worker builds an in-memory reference. The driver checks the same
documents before and after `compact`. It compares IDs for dotted and nested
paths, text, date terms and ranges. It converts date bucket keys from
UTC strings and statistics from nanoseconds to milliseconds. It checks
one-second histogram buckets and ascending date order on the five rows
selected by a fast range. The Python search API rejects the dynamic
`order_by_field` path; Tantivy's `top_hits` aggregation accepts it and
provides the reference order.

### Positive phrase slop

The Python parser reports `slop: 0` for `meta.event.text:"red fox"~1`
and `~2`. `Query.phrase_query` rejects both the dynamic path as a field
and string terms on the JSON root. The driver therefore also indexes each
string in a repeated ordinary Tantivy text field. It compares nine
positive-slop hit sets and frequencies from that field to Tallyho JSON
`ScoredPhrase`
with `tantivy_slop` and `tantivy_json_positions` enabled. These controls
cover gaps, transposition, repeated words and arrays. The driver recovers
Tallyho frequencies from BM25 using the hand-counted average field length
and checks them against Tantivy explanations. At zero slop it compares
three JSON phrase queries and their scores directly. Direct positive-slop
JSON scores and frequencies remain unverified.

For a direct Rust probe against the matching Tantivy crate:

1. Index the driver's `ROWS` in one segment with a stored raw `id` and
   indexed JSON `meta` with positions and dot expansion. Use the same
   `event.text` values and no intervening analysis filters.
2. Parse `meta.event.text:red` and `meta.event.text:fox` separately.
   Use `Query::query_terms` to clone each sole JSON string term, preserving
   its path and type bytes. Assemble `(offset, term)` pairs in phrase
   order, cloning `red` again for repeated words.
3. Call `PhraseQuery::new_with_offset_and_slop` for `red fox`, `red red`
   and `red fox red` at slops 0 through 3. Collect every hit with `TopDocs`
   and compare stored IDs and scores to Tallyho with `tantivy_stats: true`
   and the two clause flags above. Check `red fox` at slop 1 includes
   `epoch` and `next`, and at slop 2 also includes `offset`. Compare
   explanation frequencies for repeated words. Keep the zero-slop run
   as a control for the JSON path and analyzer.
