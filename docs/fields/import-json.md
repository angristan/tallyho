# Import JSON objects into a typed index

`th import-json INDEX` reads one `JsonBatch` from standard input. Supply
each document's ID separately and put the original object text in `source`
as a JSON string. This preserves duplicate keys and their order.

```sh
th import-json maps <<'JSON'
{
  "schema": {"fields": [
    {"name":"title","kind":"Text","required":true},
    {"name":"tag","kind":"Keyword","multiple":true}
  ]},
  "documents": [
    {"id":"map-7","source":"{\"title\":\"Trail map\",\"tag\":\"north\",\"tag\":\"lake\"}"}
  ],
  "deletes": ["map-6"]
}
JSON
th get-typed maps map-7
```

The receipt gives the published generation, for example `{"generation":1}`.
`schema` is required. `analyzer` defaults to `{}`; `documents` and `deletes`
default to `[]`. For an existing [typed index](typed-index.md), supply the
same schema and a compatible analyzer, including for a delete-only batch.

## Choose a write path

- `commit_json(root, batch)?` takes the same `JsonBatch` as the CLI and
  returns the generation. Each `JsonDocument` has `id` and `source` strings.
  IDs must be nonempty and unique across both lists. A bad row rejects
  the whole batch, including deletes. A successful commit preserves the
  previous checkpoint. To publish a new checkpoint atomically, call
  `commit_json_with_payload(root, batch, checkpoint)?` or use
  [`th import-json-with-payload`](../cli.md#save-a-checkpoint-with-a-batch).
  For a stream of imports, `auto_commit_json` can also schedule
  [background maintenance](../indexing/maintenance.md#automatic-maintenance-during-batch-writes).
- `upsert_json(mut writer, id, source)?` buffers one change in a writer
  opened with `open_typed_writer`. A valid replacement supersedes the
  previous change for that ID. A failed replacement leaves it intact.
  Use [writer commits](../indexing/writer.md) to publish the buffer, including
  `commit_checkpoint` to advance a checkpoint with the changes.
- `typed_json_document(schema, id, source)?` validates one object and
  returns a `TypedDocument` without writing it. For example:

```blood
let schema = Schema { fields: [
    SchemaField { name: "title", kind: .Text, required: true },
    SchemaField { name: "tag", kind: .Keyword, multiple: true },
    SchemaField { name: "meta", kind: .Json },
] }
let source = "{\"title\":\"Trail map\",\"tag\":[\"north\",null],\"tag\":\"lake\",\"meta\":{\"km\":4}}"
let doc = typed_json_document(schema, "map-7", source)?
```

The four fields in `doc` are `title`, `tag` (`north`), `tag` (`lake`) and
`meta`, in that order. Pass the original text to preserve duplicate keys.
Decoding into a map first can discard earlier occurrences.

## Field rules

Every decoded top-level key must match a registered name, including keys
with null values. `id` and `stored` inside the object follow the same rule
as any other field. Neither overrides the caller's ID or sets `doc.stored`.

- A singleton accepts one assignment. Repeating its key fails even if one
  value is null. Arrays require `multiple: true`, including empty arrays.
- A multiple field accepts repeated keys, individual values and flat arrays
  in any combination. Each array element occupies its place in source order.
- Import skips null assignments and null array elements. A required field
  needs at least one non-null value. An empty array contributes no values.

| Field kind | Accepted JSON value |
| --- | --- |
| `Text`, `Keyword` | String |
| `Facet` | String containing a valid facet path, such as `"/maps/local"` |
| `FacetEscaped` | String with a [canonical path](../aggregation/facets.md#literal-components), such as `"/maps%2Flocal"` |
| `I64`, `U64` | In-range integer literal for the declared signed or unsigned type |
| `F64` | Number that decodes to a finite double |
| `Bool` | `true` or `false` |
| `Date` | Signed 64-bit integer milliseconds since the Unix epoch, or an RFC 3339 string with a zone and an exact millisecond instant |
| `Ip`, `IpMapped` | IPv4 or IPv6 address string using the [declared mapping](schema.md#ipv4-and-ipv6-compatibility) |
| `Bytes` | Hex string, two digits per byte, either case, without separators or a prefix (`"00ff"` encodes two bytes) |
| `Json` | Object, including `{}`. Its members can contain arrays, nested objects and nulls. |

Integer fields reject decimal points, exponents and quoted numbers.
RFC 3339 dates must fit the standard parser's signed nanosecond range.
`"1969-12-31T23:59:59.999Z"` and `-1` produce the same UTC millisecond.
Extra fractional digits must be zero.

## Storage and limits

`typed_json_document` returns all supplied non-null values, including
unstored fields. Its `stored` string is empty. Each `Json` value preserves
the original text from `{` through `}`, including duplicate members and
internal whitespace. The [typed index](typed-index.md) applies its normal
visibility and source retention rules. Retaining source preserves the typed
document. The outer JSON text is never added as an application payload.
`stored: false` hides a field from retrieved documents. Indexed values can
still match queries, and the engine may retain them on disk for merges.

Malformed JSON, unpaired surrogate escapes, invalid field values and schema
mismatches fail with `.Invalid`. Resource limits fail with `.Limit`:

- 16 MiB of input and at most 33 open containers, counting the outer object
  and any array of occurrences.
- 65,536 occurrences across the document. Each scalar, object or array
  element counts once, including nulls. An empty array costs one occurrence.
- Normal typed document and projection size limits still apply. All `Json`
  fields share the [registered JSON budgets](json-fields.md#registered-json-fields).
