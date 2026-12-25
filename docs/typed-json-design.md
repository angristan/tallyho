# Registered JSON fields (formats 10 and 11)

Declare a `Json` field to query paths without declaring every key. Pass
one complete JSON object as a string per occurrence. Use a [typed
index](typed-index.md); the [schemaless JSON helpers](json-fields.md)
use a different representation. To migrate, reindex the original objects.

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

Both predicates match, each in a different array element. Arrays add no
path component. Tallyho combines occurrences across array elements,
duplicate members and repeated roots. Separate predicates cannot enforce
a same-object join. One range still requires one value satisfying both
bounds: `[4,12]` misses `[5 TO 10]`.

## Paths and predicates

For indexed fields, pass `(schema, name, keys, …)` to each helper. The result is one `Clause`
with `kind: "json"`, the registered field name and a `JsonPredicate` in
`json`. The same predicates work in [parse_typed](typed-parse.md):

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

Keys are decoded, case-sensitive strings. By default, `["a.b"]`,
`["a","b"]` and `[""]` address different members. Among these predicates, only root existence accepts
an empty vector; use `meta:*` in query text. There are no wildcard keys or array
subscripts. The key list uses JSON escapes (`"\u0061"` means `"a"`);
`@text` and `@exact` require quoted operands and use query escapes.
Boolean groups, signs and boosts work normally. Lenient parsing
reports malformed operands at their original byte offsets. Limits remain
fatal.

`@text` uses the root's [analyzer](field-analysis.md) or the snapshot
default. Unless you opt in, positions restart for each string, even across duplicate keys.
In this mode no slop or explicit gap can join `["red","fox"]` into `"red fox"`.
Exact matching bypasses analysis and accepts `""`.
Each clause above scores once per matching document
with weight 1 before boost, regardless of frequency.

Use [JSON token predicates](json-lexical.md) for term, prefix, fuzzy,
regex, term set and lexical range queries over analyzed strings.
For [BM25 ranking](json-scoring.md), replace `@term` with `@scored_term`
or `@text` with `@scored_phrase`. Each pair matches the same documents.

Only `Text` and `ScoredPhrase` accept `Clause.positions`, `slop` and
`tantivy_slop` among JSON predicates. Use [explicit offsets](phrases.md#query-positions)
to replace analyzer gaps, or [Tantivy slop](slop.md) to allow matches
such as `fox red` for `red fox` at slop 2. To span strings at one path, set
[`Clause.tantivy_json_positions`](json-lexical.md#positions-across-strings)
to `.Some(true)` on either phrase predicate.

## Scalar domains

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

Use [`@number`](json-number.md) to compare numeric domains together.
`12`, `12.0` and `1.2e1` all match `@number:12`; `"12"` does not.
The comparison preserves integer precision against the parsed binary64
value. It reads the existing projection without reindexing.

## Storage and execution

`Json` defaults to indexed, stored and `fast: false`. A JSON field selects
[format 10](format-v3.md) unless any JSON field enables fast access, which
selects 11 for the whole index. Each field keeps its own
[capabilities](field-capabilities-design.md). `required` and `multiple`
count supplied objects. `{}` counts as one. All modes reject scalar and
array roots, trailing data and malformed escapes.

| `indexed` | `fast` | Row projection and access |
| --- | --- | --- |
| true | false | Path predicates, including `meta:*`; strings carry analyzed tokens and positions |
| false | true | [Read by ID and path](json-fast.md) with `fast_json` or `th fast-json`; strings skip analysis |
| true | true | Both operations share one analyzed projection |
| false | false | Stored only; enable `stored` explicitly or set `retain_source`. No projection |

Each [projected field](../tallyho/json_projection.blood) has a root count
and sorted path groups with presence, nulls, scalar keys and decoded strings
in source order. `typed_fast_exists(schema, "meta")` tests a fast root.
[Missing buckets](missing.md) count absent indexed or fast roots. Ordinary
`exists`, `typed_clause`, `typed_filter` and `typed_range` reject JSON.

Search and fast reads use the projection without fetching stored records.
Terms, phrases and term sets can use [snapshot postings](json-lexical.md#snapshot-postings).
Paths stay outside the ordinary term dictionary, unqualified search and
snippets. A fast field supports [sorting](sorted.md) and
[aggregation](json-fast.md#aggregate-an-exact-path) by exact path and
scalar domain. Repeated paths may share a [segment dictionary](format-v3.md#json-path-dictionary).
This changes the on-disk projection size without changing query syntax.

`get_typed` returns stored objects with original whitespace, duplicate keys
and number spelling. `get` places them in `text`. `retain_source: true`
keeps the full typed document and requires every field to be stored.
With retention off, `stored: .Some(false)` hides a field from both fetches,
but **private records still contain every JSON object**. Both fetches,
live merges and `verify` [replay the source](../tallyho/json_index.blood)
and compare the packed projection, using pinned analyzers for indexed
strings. A mismatch gives `Error.Corrupt`. Verification includes superseded rows.

## Limits

[Projection budgets](../tallyho/json_projection.blood) apply across all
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
representations consume occurrence budget. [Shared text](builder.md) counts
once per occurrence. The builder checks the logical document plus the
estimated projection and again with the nonempty packed projection.
Numeric keys cost eight bytes in the estimate and can take ten when packed.
See [transaction chunking](transactions.md#building-segments) for the
separate multi-document target.

Discarded and overlapping grams count toward candidate and span limits.
During search, exact and scalar predicates charge each value inspected.
See [query work](json-lexical.md#query-work) for token and phrase costs.
