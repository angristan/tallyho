# Search JSON objects

`json_document(id, source)` builds an ordinary `tallyho.Document`. It keeps
the original JSON in `stored`, so `get(index, id)?.stored` returns the input
including whitespace. Use `in_memory` or `commit` with an ordinary `Batch`.

These helpers are schemaless. For [fast reads by path](json-fast.md) or
[BM25 ranking with `@scored_term`](json-lexical.md), index the original
objects as [registered JSON fields](typed-json-design.md) in a typed index.

```blood
let source = "{\"items\":[{\"name\":\"Red fox\",\"price\":12},{\"name\":\"Blue jay\",\"price\":28}]}"
let doc = tallyho.json_document("order-7", source)?
let index = tallyho.in_memory(tallyho.Batch { documents: [move doc] })?
defer tallyho.close(move index)

let words = tallyho.json_text(["items", "name"], "red fox")?
let page = tallyho.search(index, tallyho.Query { clauses: move words })?
assert page.total == 1

let price = tallyho.json_range(["items", "price"], .Some(.I64(10)), .Some(.I64(20)), true, false)?
assert tallyho.count(index, tallyho.Query { clauses: [move price] })? == 1
```

Pass a nonempty `Vec<str>` of decoded object keys. `["a.b"]`, `["a", "b"]`
and `["a", "", "b"]` select different paths. JSON escapes are decoded, so
`"\u0061"` and `"a"` name the same member. Keys are case-sensitive.

Arrays add no path component. All elements and duplicate object members
contribute values, including mixed or nested arrays. Each clause matches
if **any single value** satisfies it. A range checks both bounds on the same
value. Separate clauses may match different array elements: the order above
matches both “Red fox” and price 28. Index each item as its own document
when predicates must refer to the same item.

## Query helpers

- `json_exists(path)` matches a member even if its value is `null`, `[]` or `{}`.
- `json_exact(path, value)` compares the whole decoded string, including
  case and whitespace. Empty strings are valid.
- `json_text(path, text)` returns 16 `should` phrase clauses. Each string at
  the path has its own text field and positions, so `["red", "fox"]` cannot
  match the phrase “red fox”. A single word works too. The index analyzer
  must produce 1–1,024 query tokens. Scores use statistics per occurrence
  field and can add across matching fields.
- `json_equal(path, value)` takes a `TypedValue` of `.I64`, `.U64`, `.F64` or
  `.Bool`. `json_range(path, lower, upper, include_lower, include_upper)`
  accepts the same types wrapped in `.Some`. Supply at least one bound;
  use `.None` for an open end.
  Bounds must have the same type and be in ascending order. `false < true`.

All helpers except `json_text` return one `Clause` with the default `should`
occurrence. For a required text match alongside another required clause,
group the 16 leaves under an `or` node and combine that node with the other
leaf under `and`. Adding a `must` clause to a flat query makes `should`
clauses optional. Each `json_text` call consumes 16 of the 256 query clauses.

Integer literals are indexed in every 64-bit integer type that can represent
them. For example, `12` matches `.I64(12)` and `.U64(12)`. A decimal point
or exponent selects finite `f64` with normal binary rounding: `12.0` and
`12e0` match `.F64(12.0)`. Signed zeros compare equal. Strings and booleans
remain separate from numbers.

## Storage and limits

Reserve field names beginning with `json_`. Paths append `_` and lowercase
hexadecimal UTF-8 bytes for each key. `json_p` stores paths as tags;
`json_s` stores exact strings and `json_t0` through `json_t15` hold text.
`json_i`, `json_u`, `json_f` and `json_b` store fixed-width ordered tags.
These tags support repeated values and tag ranges. Numeric sorts and
[numeric buckets](numeric-buckets.md) read number columns. For a single
value, add a separate number field to the ordinary document. To sort or
aggregate several numbers at one path, map them to a repeated numeric
field in a [typed index](typed-index.md) and write a `TypedDocument`.

The helper rejects a document as a whole if a limit is exceeded:

- 1 MiB source, 65,536 bytes for a nonempty ID, 16 MiB encoded document.
- 4,096 JSON values including the root and containers, at most 32 steps
  below the root counting both array elements and object members.
- 1,024 encoded path bytes (one separator per key plus twice its UTF-8 size).
- 16 strings per path, 65,536 bytes per decoded string or query string,
  256 bytes per number literal.

Explicit size checks return `Error.Limit`. Malformed JSON, trailing data,
a non-object root, numeric overflow, invalid query arguments and failures
of the standard JSON cursor (including its own nesting limit) return
`Error.Invalid`. Normal analyzer and index limits also apply.
