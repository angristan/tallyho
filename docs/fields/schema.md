# Typed documents and queries

Use a [typed index](typed-index.md) to enforce field declarations across
writes. For a schemaless batch, `typed_document` converts basic schemas to
ordinary documents and leaves schema consistency to the caller. It rejects
explicit [field capabilities](#field-capabilities),
[text options](text-options.md) and
[registered JSON](json-fields.md#registered-json-fields). This example uses repeated tags.

```blood
let schema = tallyho.Schema { retain_source: true, fields: [
    tallyho.SchemaField { name: "title", kind: .Text, required: true },
    tallyho.SchemaField { name: "labels", kind: .Keyword, multiple: true },
    tallyho.SchemaField { name: "price", kind: .U64 },
    tallyho.SchemaField { name: "note", kind: .Text, indexed: false },
] }
let input = tallyho.TypedDocument { id: "book-7", stored: "shelf 4", fields: [
    tallyho.TypedField { name: "title", value: .Text("The red kite") },
    tallyho.TypedField { name: "labels", value: .Keyword("fiction") },
    tallyho.TypedField { name: "labels", value: .Keyword("children") },
    tallyho.TypedField { name: "price", value: .U64(950) },
    tallyho.TypedField { name: "note", value: .Text("Check binding") },
] }
let doc = tallyho.typed_document(schema, input)?
let index = tallyho.in_memory(tallyho.Batch { documents: [move doc] })?
defer tallyho.close(move index)
let price = tallyho.typed_range_with_options(schema, "price", .None, .Some(.U64(1000)),
    tallyho.RangeOptions { include_upper: false })?
price.occur = "must"
price.boost = 0.0
let page = tallyho.search(index, tallyho.Query { clauses: [
    tallyho.typed_filter(schema, "labels", .Keyword("fiction"))?,
    move price,
] })?
let hit = tallyho.get(index, page.hits[0].id)?
let source = std.json.decode<tallyho.TypedDocument>(hit.stored)?
assert source.stored == "shelf 4"
```

## Field mappings

`SchemaField.kind` is a `FieldKind`. Supply the corresponding `TypedValue`
variant for each occurrence, including query bounds.

| Kind | Blood payload | Index representation |
| --- | --- | --- |
| `Text` | `str` | Text analyzed with the field override or batch default |
| `Keyword` | `str` | Literal, case-sensitive tag |
| `Facet` | `str` | Full tag path such as `/art/print` |
| `FacetEscaped` | `.Facet(str)` | [Encoded components](../aggregation/facets.md#literal-components), e.g. `/art%2Fprint` for one component |
| `I64` | `i64` | Signed number |
| `U64` | `u64` | Signed number with the high bit flipped |
| `F64` | `f64` | Signed key: magnitude bits with the input sign; both zeros map to zero |
| `Bool` | `bool` | `false` = 0, `true` = 1 |
| `Date` | `i64` | UTC Unix milliseconds |
| `Ip` | `str` | `4` or `6` followed by lowercase hex of network-order octets |
| `IpMapped` | `.Ip(str)` | [IPv4-mapped IPv6 key](#ipv4-and-ipv6-compatibility) shared by both spellings of an IPv4 address |
| `Bytes` | `Vec<u8>` | Lowercase hex tag, two digits per byte |
| `Json` | `str` | One JSON object; [indexed predicates](json-fields.md#registered-json-fields) and [fast reads](json-fast.md) by path |

Use `date_value("2025-01-02T03:04:05+01:00")?` to construct a `Date`.
It uses `std.time.parse_rfc3339`, requires an offset, and rounds down to
the containing millisecond. Parsing is limited to the standard library's
signed nanosecond timestamp range. `.Date(ms)` accepts the full `i64` range.

Unsigned and finite floating-point keys preserve numeric order for ranges,
sorting and tie breaking. Decay uses the encoded key. For arithmetic in the declared
type, use schema-aware aggregations or decode values with
[typed fast fields](fast-fields.md).
For `Ip`, IPv4 sorts before IPv6 and mapped IPv6 remains IPv6. Byte ranges use
lexicographic order. Facets require a leading slash and nonempty components.
An exact query matches the full path. Use [facet aggregation](../aggregation/overview.md)
to group descendants by direct child.

## Validation and retrieval

`validate_schema(schema)?` checks declarations. `typed_document` and the
query helpers also check the schema. `Error.Invalid` covers duplicate or
invalid names, unknown fields, wrong variants, nonfinite floats, invalid IPs
and facets, and empty document IDs. Names match `[a-zA-Z_][a-zA-Z_0-9]*`.
Fields default to optional, single-valued and indexed. `required: true`
requires at least one occurrence. Every kind accepts
`multiple: true`, including stored-only fields. Repeat the name in
`TypedDocument.fields` once per value. Omit an optional field for no values.

Use `in_memory_typed`, `commit_typed` or a typed writer for repeated
numbers and [repeated text](text-options.md#repeated-text-fields). Ordinary batches reject
duplicate number and text names. A range matches when one occurrence
satisfies both bounds.

With `indexed: false` and both optional flags omitted, the schema must
retain source. See [field capabilities](#field-capabilities) for
the defaults and examples of stored-only and fast-only fields.

On indexed `Text`, [choose posting detail and length normalization](text-options.md)
with `index_option` (default `"position"`) and `fieldnorms` (default `true`).
Explicit settings require a typed write, even for these defaults.

On a `Json` field, `fast: .Some(true)` selects format 11 for the index.
Use `fast_json` to read scalar values even when `indexed: false`. Only
indexed JSON fields accept an analyzer override.

`retain_source: true` preserves every field and rejects `stored: .Some(false)`.
Only the schemaless conversion and typed formats through 8 expose that
source as JSON in `get(...).stored`. Formats 9–11 return the application
string there. See [retrieval](typed-index.md#retrieval) for the differences
between `get`, `headers` and `get_typed`.

`Schema`, `SchemaField`, `FieldKind`, `TypedDocument`, `TypedField` and
`TypedValue` derive `std.Json`. For example, a declaration can be
`{"name":"price","kind":"U64"}` and its input field
`{"name":"price","value":{"U64":{"value":950}}}`. Use a JSON reader that
preserves 64-bit integers. Decode errors are `std.json.Bad`.

`Error.Limit` covers more than 1,024 declarations, names over 1,024 bytes,
more than 65,536 field occurrences, or exceeding the 16 MiB
document limit. Indexed or fast non-text tag keys and
query terms have a 65,536-byte limit after conversion (32,768 raw bytes for
`Bytes`). Batch, analyzer and query limits still apply.

## Field capabilities

In this schema, `rank` supports sorting and [fast ranges](../search/parse-operators.md#fast-ranges)
without appearing in `get`. The stored `note` is retrievable but cannot
match a query:

```json
{"fields":[
  {"name":"body","kind":"Text","stored":false},
  {"name":"rank","kind":"U64","indexed":false,"fast":true},
  {"name":"note","kind":"Text","indexed":false,"stored":true},
  {"name":"label","kind":"Keyword","multiple":true,"fast":false}
]}
```

| Option | Default | Enables |
| --- | --- | --- |
| `indexed` | `true` | Matching, including existence, filters and ranges appropriate to the kind |
| `stored` | `true` if `retain_source` or `indexed` is true | Retrieval through `get` and `get_typed` |
| `fast` | `true` only for indexed fields other than `Text` and `Json` | Column reads, fast predicates, sorting and value aggregations appropriate to the kind |

In Blood, `stored` and `fast` take `.Some(true)`, `.Some(false)` or `.None`
(infer the default). In JSON omit a flag to infer it. With source retention
off, `indexed: false` disables both defaults, so explicitly enable storage,
fast access or both. In the example, `rank` is fast-only and `label` is
indexed and stored. Enable at least one capability per field. With
`retain_source: true` every field must be stored. Only indexed `Text` and
`Json` accept an [analyzer](../analysis/field-analysis.md).

Use a [typed batch or writer](typed-index.md). Setting either optional flag
anywhere, even to its default, selects format 9 for the whole index unless
a `Json` field selects 10 or a fast `Json` field selects 11.
`typed_document` rejects all three formats. Changing
an explicit flag to an omission also requires reindexing.

### Choosing an operation

Formats 9–11 check raw selectors against the schema, including on an
empty snapshot. An unknown name, wrong kind or disabled operation gives
`Error.Invalid`. A valid optional field can still be absent from a row.
Older indexes allow some unknown raw selectors to behave like absent fields.

- Unqualified text search considers indexed `Text`. Snippets and passages
  also require stored text. In the example `body` can match a phrase but
  cannot supply a snippet.
- `Query.tags` and `Query.ranges` use indexed fields. [Filter buckets](../aggregation/selections.md#filter-buckets)
  can also use [fast predicates](../search/parse-operators.md) such as `rank:FAST_RANGE(>=5)`. Nested
  metrics require fast access. `label` supports exact matching but cannot
  supply a terms aggregation.
- Numeric sort, tie breaking and decay require fast numeric keys. Indexed
  fields can still use internal columns for matching with `fast: false`.

**`stored: false` provides no confidentiality.** Search, fast reads and
private records used by compaction can reveal values. The application
string `TypedDocument.stored` survives independently. See the [retrieval
table](typed-index.md#retrieval) for `headers` and source retention.

### JSON roots and paths

- `indexed` enables [JSON predicates](json-fields.md#registered-json-fields), including
  `typed_json_exists(schema, "meta", [])` (`meta:*`) for a root.
- `fast` enables [fast_json](json-fast.md) (`th fast-json`) and
  `typed_fast_exists(schema, "meta")`. Fast-only JSON keeps decoded
  strings without tokens. Enabling both capabilities shares the indexed
  projection. Use the [path selector](json-fast.md#aggregate-an-exact-path)
  for scalar aggregations and [sorting](../results/sorted.md). Plain `fast_values`
  and `fast_stats` reject JSON.
- `{}` counts as present. [Missing buckets](../aggregation/selections.md#missing-fields) accept indexed
  or fast roots. Ordinary `exists` rejects JSON.
- `stored` exposes the original objects through fetches. Stored-only
  fields have no path projection. Every JSON object survives privately
  for validation and replay, even with `retain_source` and `stored` off.

### Fast text and duplicates

Set `fast: .Some(true)` on `Text` to keep whole UTF-8 strings in the same
tag storage used by keywords. Analysis affects only the indexed text.
For an indexed, fast field, the reader takes the original strings from
row tags in occurrence order. `get` exposes stored strings once, in `text`.
A raw tag predicate on `Text` is invalid.

The [builder](../storage/builder.md) counts each shared occurrence once toward the
document size and occurrence limits. A second identical value counts
again. Retained source adds its own bytes. [Writer buffering and transaction
chunking](../indexing/transactions.md#building-segments) use the same logical size.

For a repeated `title` containing `"Two Words"`, `""`, `"Two Words"`:

- `fast_values(index, id, .Typed("title"))?` returns all three `.Text`
  values in order. `fast_stats` counts three occurrences and two distinct
  values. An absent field returns an empty vector.
- `.Keyword("title")` returns two `.Keyword` values, `"Two Words"` and
  `""`, in first-seen order. The tag column keeps distinct ordinals per
  row. [Terms buckets](../aggregation/overview.md) count this document once per key.
  For fast text, `terms` rejects `Level.missing`, while `value_count` and
  `cardinality` accept a [substitute](../aggregation/metrics.md#choose-a-literal).
  Use [missing_bucket](../aggregation/selections.md#missing-fields) to count absence
  on an indexed or fast field.
- Use `kind: "keyword"` for [lexical sorting](../results/sorted.md). Fast text also
  works with [multi-terms](../aggregation/terms-and-tuples.md#standalone-tuple-collector), [top hits](../aggregation/top-hits.md) and
  keyword collapse.

[Typed fast reads](fast-fields.md) also preserve duplicates for numbers,
IPs and bytes. `Keyword` and `Facet` return distinct values in first-seen
order by default. Use `.TypedOccurrences(name)` to read every occurrence.
Stored retrieval preserves repeated occurrences for every kind.

## Query helpers

These helpers require indexed fields. For `Json`, use the
[path helpers](json-fields.md#paths-and-predicates). For example,
`typed_json_scored_term(schema, "meta", ["name"], "fox")?` ranks matches
by BM25. [`typed_json_term`](json-lexical.md) matches the same documents
and contributes 1 per matching document before boosts.

- `typed_clause(schema, name, value)?` returns a `term` for text, a `tag`
  for a literal key, or an inclusive `number_range` with equal endpoints.
  The analyzer must produce one term at query time.
- `typed_filter(schema, name, value)?` requires an indexed non-text field
  and returns an exact clause with `occur: "must"` and `boost: 0.0`.
- `typed_range(schema, name, lower, upper, include_lower, include_upper)?`
  accepts `Option<TypedValue>` bounds. Use
  `.None` for an open end. Reversed numeric and tag bounds fail with `Error.Invalid`.
  The result is a `tag_range`, `number_range` or [analyzed text range](../search/typed-parse.md#text-ranges).
  Text bounds are analyzed at query time.

Clauses and ranges use ordinary `Clause` defaults (`should`, boost 1).
Set occurrence and boost before adding them to a query as needed.

### Range endpoints

The nine range constructors for typed fields, RFC 3339 dates and JSON
paths have `_with_options` variants. They accept `RangeOptions` in place
of the final two booleans. Omit the options for a closed interval. To
match `[10, 20)`, pass `tallyho.RangeOptions { include_upper: false }`.
Use `.None` for a missing bound and leave its inclusion flag at `true`.

The original functions still accept `include_lower, include_upper` in
that order. Both forms produce the same clause, including for fast fields.

## IPv4 and IPv6 compatibility

Choose `IpMapped` on a [typed index](typed-index.md) to give IPv4 and
IPv4-mapped IPv6 addresses the same key, as in Tantivy 0.26.2. Keep `Ip`
to distinguish them. You can use both kinds in the same schema.

```json
{
  "schema": {"fields": [{"name": "host", "kind": "IpMapped"}]},
  "documents": [
    {"id": "a", "fields": [{"name": "host", "value": {"Ip": {"value": "192.0.2.1"}}}]},
    {"id": "b", "fields": [{"name": "host", "value": {"Ip": {"value": "::ffff:c000:201"}}}]}
  ]
}
```

Pass this batch to `th commit-typed INDEX`. The query
`th query-index INDEX 'host:192.0.2.1'` finds both documents.
`th get-typed INDEX a` returns `::ffff:192.0.2.1`. In Blood, declare
`.IpMapped` and supply `.Ip("192.0.2.1")` for a value or query bound.
[JSON imports](import-json.md) take ordinary address strings.

### Matching, ordering and retrieval

- `Ip` sorts every IPv4 address before every IPv6 address. `IpMapped`
  places IPv4 in `::ffff:0:0/96` and sorts all addresses by their 16
  network-order bytes. Thus `::1` precedes `0.0.0.0`, and `::192.0.2.1`
  remains distinct from `192.0.2.1`.
- Exact terms, filters, sets, indexed ranges and fast ranges use the field
  mapping. For [CIDR queries](../search/parse-operators.md) on `IpMapped`, IPv4
  still takes `/0` through `/32`: `192.0.2.0/24` covers the same keys as
  `::ffff:192.0.2.0/120`. `0.0.0.0/0` covers the mapped block; `::/0`
  covers both families.
- Sort with `search-sorted` and a `keyword` key on a fast IP field.
  Ordinary `terms` buckets count each document once per address. The raw
  key on `IpMapped` is `6` followed by 32 lowercase hex digits. Raw exact
  predicates and range bounds require that encoding. Tuple labels use
  address text; a composite `ip:` cursor accepts either IPv4 spelling.
- Typed fast reads and reconstructed stored fields use canonical IPv6
  text, preserving repeated occurrences. `retain_source: true` preserves
  the original typed input for `get_typed`, including address spelling.
  Fast reads still use canonical keys.

### Storage and migration

`IpMapped` requires a typed write. The schemaless `typed_document`
conversion rejects it. The field kind persists in `CURRENT` and each
segment layout (versions 9–11). Both frames require bit `0x10000` so
older readers and append-only writers reject the index. Existing `Ip`
formats stay unchanged. To change the kind, reindex into a new directory.
Compaction preserves the selected kind.

### Check against Tantivy

With the trusted Python binding's `site-packages` directory in
`TANTIVY_PATH`, run the [synthetic comparison](../../tests/ip_conformance.py):

```sh
blood test tallyho/fields/ip_mapped_tests.blood
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/ip_conformance.py ./th --binding "$TANTIVY_PATH"
```

The test compares stored sequences, exact hits, indexed and fast ranges,
terms, occurrence counts and composite keys in both directions before
and after Tallyho compaction. Tantivy returns dotted IPv4 for mapped
bucket labels and mapped IPv6 for stored values. The test compares bucket
identities by address. Tantivy's ordinary `terms` order by `_key` sorted
the display strings in a separate probe. Tallyho orders raw terms by
encoded key. Use composite buckets for address order in both engines.
In this fixture, `192.0.2.1` occurs five times in four documents. Both
engines count four in ordinary terms. In composite buckets Tantivy counts
five occurrences and Tallyho counts four documents.

The 0.26.2 binding rejects IP `order_by_field`, and `top_hits` returned
null sort keys. The test checks Tallyho's ascending minimum and descending
maximum document sorts against Python's IPv6 ordering.
The comparison excludes the binding's [out-of-domain fast range behavior](../testing/conformance.md#binding-only-observations).
