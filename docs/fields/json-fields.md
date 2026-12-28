# Search JSON objects

Choose how to index your objects before writing queries:

- Use [schemaless helpers](#schemaless-json-helpers) with an ordinary
  `Document` for presence, string, numeric and Boolean queries.
- Use [registered JSON fields](#registered-json-fields) in a [typed index](typed-index.md)
  for [fast reads by path](json-fast.md), [BM25 ranking](json-lexical.md),
  mixed numeric ranges or [dotted keys and date inference](json-compatibility.md).
  You declare the field once, without declaring every key.

The two representations differ. To migrate, reindex the original objects.

Both APIs take decoded, case-sensitive object keys. By default, `["a.b"]`,
`["a", "b"]`, `["a", "", "b"]` and `[""]` select different paths.
JSON escapes are decoded, so `"\u0061"` and `"a"` name the same member.
Arrays add no path component. All elements and duplicate members contribute
values, including mixed or nested arrays.

A range requires **one value** to satisfy both bounds: `[4,12]` misses
`[5 TO 10]`. Separate clauses may match different array elements. Index
each item as its own document when predicates must refer to the same item.

## Schemaless JSON helpers

`json_document(id, source)` builds an ordinary `tallyho.Document`. It keeps
the original JSON in `stored`, so `get(index, id)?.stored` returns the input
including whitespace. Use `in_memory` or `commit` with an ordinary `Batch`.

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

Pass a nonempty `Vec<str>` of keys. In the example above, the order
matches both “Red fox” and price 28, even though they belong to different
items.

### Query helpers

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

These helpers follow the same [numeric rules](#scalar-domains) as registered
fields.
For example, `12` matches `.I64(12)` and `.U64(12)`, while `12.0` and
`12e0` match `.F64(12.0)`. Strings and booleans remain separate from numbers.

### Storage and limits

Reserve field names beginning with `json_`. Paths append `_` and lowercase
hexadecimal UTF-8 bytes for each key. `json_p` stores paths as tags;
`json_s` stores exact strings and `json_t0` through `json_t15` hold text.
`json_i`, `json_u`, `json_f` and `json_b` store fixed-width ordered tags.
These tags support repeated values and tag ranges. Numeric sorts and
[numeric buckets](../aggregation/histograms.md#standalone-numeric-buckets) read number columns. For a single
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

## Registered JSON fields

Declare a `Json` field and pass one complete JSON object as a string per
occurrence. Tallyho combines values across repeated roots as well as
array elements and duplicate members.

```blood
let schema = tallyho.Schema { fields: [
    tallyho.SchemaField { name: "meta", kind: .Json, required: true },
] }
let doc = tallyho.TypedDocument { id: "p1", fields: [
    tallyho.TypedField { name: "meta", value: .Json(
        "{\"items\":[{\"price\":12,\"name\":\"red fox\"},{\"price\":\"12\"}]}"
    ) },
] }
let index = tallyho.in_memory_typed(tallyho.TypedBatch {
    schema: schema.clone(), documents: [move doc],
})?
defer tallyho.close(move index)
let price = tallyho.typed_json_range(schema, "meta", ["items", "price"],
    .Some(.I64(10)), .Some(.I64(20)), true, false)?
let label = tallyho.typed_json_exact(schema, "meta", ["items", "price"], "12")?
price.occur = "must"
label.occur = "must"
assert tallyho.count(index, tallyho.Query { clauses: [move price, move label] })? == 1
```

Both predicates match, each in a different array element.

### Paths and predicates

For indexed fields, pass `(schema, name, keys, …)` to each helper.
The result is one `Clause` with `kind: "json"`, the registered field name
and a `JsonPredicate` in `json`. The same predicates work in [parse_typed](../search/typed-parse.md):

| Helper and remaining arguments | Query | Matches |
| --- | --- | --- |
| `typed_json_exists` with `keys: []` | `meta:*` | Any root, including `{}` |
| `typed_json_exists` | `meta:["items"]@exists` | Member present, including `null`, `[]` or `{}` |
| `typed_json_null` | `meta:["x"]@null` | At least one null, including in an array |
| `typed_json_exact(value)` | `meta:["items","price"]@exact:"12"` | Whole decoded string, including case and whitespace |
| `typed_json_text(text)` | `meta:["items","name"]@text:"red fox"~2` | Analyzed phrase within one string, here with slop 2 |
| `typed_json_equal(value)` | `meta:["ok"]@bool:true` | Equality in one scalar domain |
| `typed_json_range(lower, upper, include_lower, include_upper)` | `meta:["items","price"]@i64:[10 TO 20}` | Integer at least 10 and below 20 |
| `typed_json_number(value)` | `meta:["items","price"]@number:12` | Numeric equality across integer and floating-point domains |
| `typed_json_number_range(lower, upper, include_lower, include_upper)` | `meta:["items","price"]@number:[10 TO 12.5}` | Numeric range with mixed endpoints |

Use a nonempty key vector except for root existence (`meta:*`).
There are no wildcard keys or array subscripts. The key list uses JSON
escapes; `@text` and `@exact` require quoted operands and use query escapes.
Boolean groups, signs and boosts work normally. Lenient parsing
reports malformed operands at their original byte offsets. Limits remain
fatal.

`@text` uses the root's [analyzer](../analysis/field-analysis.md) or the snapshot
default. Unless you opt in, positions restart for each string, even across duplicate keys.
In this mode no slop or explicit gap can join `["red","fox"]` into `"red fox"`.
Exact matching bypasses analysis and accepts `""`.
Each clause above scores once per matching document
with weight 1 before boost, regardless of frequency.

Use [JSON token predicates](json-lexical.md) for term, prefix, fuzzy,
regex, term set and lexical range queries over analyzed strings.
For [BM25 ranking](json-lexical.md#rank-json-strings-with-bm25), replace `@term` with `@scored_term`
or `@text` with `@scored_phrase`. Each pair matches the same documents.

Only `Text` and `ScoredPhrase` accept `Clause.positions`, `slop` and
`tantivy_slop` among JSON predicates. Use [explicit offsets](../search/phrases.md#query-positions)
to replace analyzer gaps, or [Tantivy slop](../search/phrases.md#tantivy-phrase-slop) to allow matches
such as `fox red` for `red fox` at slop 2. To span strings at one path, set
[`Clause.tantivy_json_positions`](json-lexical.md#positions-across-strings)
to `.Some(true)` on either phrase predicate.

### Scalar domains

The source spelling selects the domain for each value independently.
A path may contain all of these types at once:

- Integer literals must fit `i64` if negative or `u64` otherwise. Tallyho
  indexes every representable integer domain: `12` and `-0` match both
  `@i64` and `@u64`; `-1` matches only `@i64`.
- A decimal point or exponent selects finite `@f64`, with binary rounding.
  `12.0` and `12e0` match `@f64:12` and miss `@i64:12`. Both zeros compare
  equal within the domain.
- `@bool` orders `false` before `true`. Strings stay strings by default.
- [JSON compatibility options](json-compatibility.md) enable dotted key
  expansion and RFC 3339 inference independently. With `infer_dates`,
  use `@date` or `.Date` for timestamp terms and ranges.

Supply `.I64`, `.U64`, `.F64`, `.Bool` or an enabled `.Date` to
`typed_json_equal` and `typed_json_range`.
Use `Option<TypedValue>` for bounds, with `.None` for an open end.
Supply at least one bound, use the same domain and put the lower bound
first. Query syntax also accepts `@u64:>=3`, `@f64:<1e2` and open ends
such as `@i64:{3 TO *]`. Missing paths and absent domains give no matches.
For mixed numeric domains, use [`@number`](#search-across-json-number-types).

### Search across JSON number types

Use `@number` when producers write the same quantity in different ways.
For example, `meta:["price"]@number:12` matches `12`, `12.0` and `1.2e1`. It skips
`"12"`, booleans and nulls. Use `@i64`, `@u64` or `@f64` to restrict the
search to an explicit domain.

| Query | Match |
| --- | --- |
| `meta:["price"]@number:[10 TO 12.5}` | At least 10 and below 12.5 |
| `meta:["price"]@number:>=10` | At least 10 |
| `meta:["price"]@number:[* TO 10]` | At most 10 |

Brackets include endpoints and braces exclude them. One value must
satisfy both bounds, so `[8, 15]` misses the first range. A document
scores once per clause even when several values match.

```blood
let equal = tallyho.typed_json_number(schema, "meta", ["price"], .U64(12))?
let range = tallyho.typed_json_number_range(schema, "meta", ["price"],
    .Some(.I64(10)), .Some(.F64(12.5)), true, false)?
```

Supply at least one endpoint. Use `.None` for an open end. Each endpoint
can be `.I64`, `.U64` or a finite `.F64`. Both helpers produce a
`JsonPredicate.NumberRange` clause. `typed_json_equal` and
`typed_json_range` keep their single-domain behavior.

Query literals follow JSON number syntax with a 256-byte limit per
number. Integers must fit in the range −2⁶³ through 2⁶⁴−1. A decimal
point or exponent selects binary64, with the same rounding as ingestion.
Comparisons use the resulting values exactly: `9007199254740993` is
greater than `9007199254740992.0`, while `9007199254740993.0` rounds to
`9007199254740992.0`. Signed zeros compare equal.

The query reads the existing integer and floating-point projections.
Existing indexes need no rebuild.

### Storage and execution

`Json` defaults to indexed, stored and `fast: false`. A JSON field selects
[format 10](../storage/format.md) unless any JSON field enables fast access, which
selects 11 for the whole index. Each field keeps its own
[capabilities](schema.md#field-capabilities). `required` and `multiple`
count supplied objects. `{}` counts as one. All modes reject scalar and
array roots, trailing data and malformed escapes.

| `indexed` | `fast` | Row projection and access |
| --- | --- | --- |
| true | false | Path predicates, including `meta:*`; strings carry analyzed tokens and positions |
| false | true | [Read by ID and path](json-fast.md) with `fast_json` or `th fast-json`; strings skip analysis |
| true | true | Both operations share one analyzed projection |
| false | false | Stored only; enable `stored` explicitly or set `retain_source`. No projection |

Each [projected field](../../tallyho/json/json_projection.blood) has a root count
and sorted path groups with presence, nulls, scalar keys and decoded strings
in source order. `typed_fast_exists(schema, "meta")` tests a fast root.
[Missing buckets](../aggregation/selections.md#missing-fields) count absent indexed or fast roots. Ordinary
`exists`, `typed_clause`, `typed_filter` and `typed_range` reject JSON.

Search and fast reads use the projection without fetching stored records.
Terms, phrases and term sets can use [snapshot postings](json-lexical.md#snapshot-postings).
Paths stay outside the ordinary term dictionary, unqualified search and
snippets. A fast field supports [sorting](../results/sorted.md) and
[aggregation](json-fast.md#aggregate-an-exact-path) by exact path and
scalar domain. Repeated paths may share a [segment dictionary](../storage/format.md#json-path-dictionary).
This changes the on-disk projection size without changing query syntax.

`get_typed` returns stored objects with original whitespace, duplicate keys
and number spelling. `get` places them in `text`. `retain_source: true`
keeps the full typed document and requires every field to be stored.
With retention off, `stored: .Some(false)` hides a field from both fetches,
but **private records still contain every JSON object**. Both fetches,
live merges and `verify` [replay the source](../../tallyho/json/json_index.blood)
and compare the packed projection, using pinned analyzers for indexed
strings. A mismatch gives `Error.Corrupt`. Verification includes superseded rows.

### Limits

[Projection budgets](../../tallyho/json/json_projection.blood) apply across all
JSON fields and repeated roots in one document. Exceeding a budget gives
`Error.Limit`.

| Scope | Limit |
| --- | --- |
| Source | 1 MiB and 4,096 visited values, counting roots, containers and array elements |
| Path | 32 steps below the root, including array steps; 1,024 encoded bytes (one separator per key plus two hex digits per UTF-8 byte) |
| Scalar | 65,536 decoded string bytes; 256 bytes per number literal |
| Document | 16 MiB for the logical document plus JSON projection; 65,536 occurrences including ordinary fields, roots and projection entries before deduplication |
| String analysis | 262,144 candidates and 262,144 emitted tokens; separate 16 MiB limits for candidate spans, output and synonym replacements |
| Projection scratch space | 16 MiB shared by sort events and candidate capacity |
| Query | 65,536 parser input bytes; 256 clauses; 65,536 bytes per exact or text operand |
| Query planning | 16 MiB each for input and output, shared with field variants; up to 1,024 analyzed tokens per phrase |
| Phrase slop | Up to 1,024; with `tantivy_slop` and three or more analyzed tokens, up to 255 |
| JSON statistics, weights and matching | 10 million work units shared across clauses, segments and strings in a scan |

Presence markers, both encodings of a shared integer and both string
representations consume occurrence budget. [Shared text](../storage/builder.md) counts
once per occurrence. The builder checks the logical document plus the
estimated projection and again with the nonempty packed projection.
Numeric keys cost eight bytes in the estimate and can take ten when packed.
See [transaction chunking](../indexing/transactions.md#building-segments) for the
separate multi-document target.

Discarded and overlapping grams count toward candidate and span limits.
During search, exact and scalar predicates charge each value inspected.
See [query work](json-lexical.md#query-work) for token and phrase costs.
