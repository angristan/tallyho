# Field capabilities (formats 9–11)

Choose which operations each [typed field](schema.md) supports. For example,
let `rank` sort results without exposing it through `get` or accepting range
queries, and return `note` without making it searchable:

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
| `fast` | `true` only for indexed fields other than `Text` and `Json` | Column reads, sorting and value aggregations appropriate to the kind |

In Blood, `stored` and `fast` take `.Some(true)`, `.Some(false)` or `.None`
(infer the default). In JSON omit a flag to infer it. With source retention
off, `indexed: false` disables both defaults, so explicitly enable storage,
fast access or both. In the example, `rank` is fast-only and `label` is
indexed and stored. Enable at least one capability per field. With
`retain_source: true` every field must be stored. Only indexed `Text` and
`Json` accept an [analyzer](field-analysis.md).

Use a [typed batch or writer](typed-index.md). Setting either optional flag
anywhere, even to its default, selects format 9 for the whole index unless
a `Json` field selects 10 or a fast `Json` field selects 11.
`typed_document` rejects all three formats. Changing
an explicit flag to an omission also requires reindexing.

## Choosing an operation

Formats 9–11 check raw selectors against the schema, including on an
empty snapshot. An unknown name, wrong kind or disabled operation gives
`Error.Invalid`. A valid optional field can still be absent from a row.
Older indexes allow some unknown raw selectors to behave like absent fields.

- Unqualified text search considers indexed `Text`. Snippets and passages
  also require stored text. In the example `body` can match a phrase but
  cannot supply a snippet.
- `Query.tags`, `Query.ranges` and [filter buckets](filter-buckets.md) use
  indexed fields. Check nested metrics separately: they require fast fields.
  `label` supports exact matching but cannot supply a terms aggregation.
- Numeric sort, tie breaking and decay require fast numeric keys. Indexed
  fields can still use internal columns for matching with `fast: false`.

**`stored: false` provides no confidentiality.** Search, fast reads and
private records used by compaction can reveal values. The application
string `TypedDocument.stored` survives independently. See the [retrieval
table](typed-index.md#retrieval) for `headers` and source retention.

## JSON roots and paths

- `indexed` enables [JSON predicates](typed-json-design.md), including
  `typed_json_exists(schema, "meta", [])` (`meta:*`) for a root.
- `fast` enables [fast_json](json-fast.md) (`th fast-json`) and
  `typed_fast_exists(schema, "meta")`. Fast-only JSON keeps decoded
  strings without tokens. Enabling both capabilities shares the indexed
  projection. Use the [path selector](json-fast.md#aggregate-an-exact-path)
  for scalar aggregations and [sorting](sorted.md). Plain `fast_values`
  and `fast_stats` reject JSON.
- `{}` counts as present. [Missing buckets](missing.md) accept indexed
  or fast roots. Ordinary `exists` rejects JSON.
- `stored` exposes the original objects through fetches. Stored-only
  fields have no path projection. Every JSON object survives privately
  for validation and replay, even with `retain_source` and `stored` off.

## Fast text and duplicates

Set `fast: .Some(true)` on `Text` to keep whole UTF-8 strings in the same
tag storage used by keywords. Analysis affects only the indexed text.
For an indexed, fast field, the reader takes the original strings from
row tags in occurrence order. `get` exposes stored strings once, in `text`.
A raw tag predicate on `Text` is invalid.

The [builder](builder.md) counts each shared occurrence once toward the
document size and occurrence limits. A second identical value counts
again. Retained source adds its own bytes. [Writer buffering and transaction
chunking](transactions.md#building-segments) use the same logical size.

For a repeated `title` containing `"Two Words"`, `""`, `"Two Words"`:

- `fast_values(index, id, .Typed("title"))?` returns all three `.Text`
  values in order. `fast_stats` counts three occurrences and two distinct
  values. An absent field returns an empty vector.
- `.Keyword("title")` returns two `.Keyword` values, `"Two Words"` and
  `""`, in first-seen order. The tag column keeps distinct ordinals per
  row. [Terms buckets](analytics.md) count this document once per key.
  `Level.missing` substitution is invalid for `Text`. Use
  [missing_bucket](missing.md) for absence if the field is indexed.
- Use `kind: "keyword"` for [lexical sorting](sorted.md). Fast text also
  works with [multi-terms](multi-terms.md), [top hits](top-hits.md) and
  keyword collapse.

[Typed fast reads](fast-fields.md) also preserve duplicates for numbers,
IPs and bytes. `Keyword` and `Facet` return distinct values in first-seen
order by default. Use `.TypedOccurrences(name)` to read every occurrence.
Stored retrieval preserves repeated occurrences for every kind.
