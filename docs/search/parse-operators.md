# Extended typed query operators

Set `ParseOptions { extended_operators: true }` for `parse_typed`,
`parse_index` or their lenient variants to use the calls below.
The option defaults to `false`. Plain parsing ignores it, and
`keyword_operators` stays independent. Direct clause helpers work
without parser options.

```blood
let options = ParseOptions { extended_operators: true }
let query = parse_index(index, r#"title:WILDCARD("fox?")^2 AND ip:CIDR("192.0.2.0/24") AND rank:FAST_EXISTS()"#, options)?
```

Use uppercase names with `(` immediately after the name. Specify the
field directly or inherit it from an indexed field group, as in
`tag:(WILDCARD("EU-*") OR local)`. Default fields do not supply a field
for these calls. A bare name such as `tag:WILDCARD` remains a literal.

| Query | Matches |
| --- | --- |
| `title:WILDCARD("caf?")` | A whole indexed `Text` token or `Keyword` value. `?` matches one Unicode scalar and `*` matches zero or more. The parser preserves the pattern's case and spacing. Use the [indexed spelling](term-matching.md#wildcard-queries). |
| `ip:CIDR("2001:db8::1/32")` | Indexed IP addresses in the same [network](#cidr). |
| `rank:FAST_RANGE({1 TO 9})` | One [fast value](#fast-ranges) strictly between 1 and 9. |
| `rank:FAST_EXISTS()` | At least one [fast value](#fast-field-presence), including zero. |
| `meta:FAST_EXISTS(["p"])` | A [JSON scalar](#match-json-scalars) at exactly `["p"]`. |

Quoted `WILDCARD` and `CIDR` arguments accept `\"` and `\\`. The wildcard matcher then reads a backslash as an escape for the next scalar. In query text, write `tag:WILDCARD("a\\*b")` for the literal value `a*b`, `\\?` for a literal question mark, and `\\\\` for a literal backslash.

Field boosts multiply explicit boosts. With this option enabled, a fast-only field can also have a field boost. Lenient parsing discards malformed operands and reports their starting byte offsets. Resource limits still fail the query.

## Indexed IP and time ranges

Use `typed_cidr` for an indexed `Ip` or `IpMapped` field and
`typed_rfc3339_range` for an indexed `Date` field. Both return ordinary
range clauses. For example, to require both a network and a time window:

```blood
let network = tallyho.typed_cidr(schema, "ip", "2001:Db8::1/64")?
let window = tallyho.typed_rfc3339_range_with_options(schema, "at",
    .Some("2026-01-01T00:00:00.0005Z"), .Some("2026-01-02T00:00:00Z"),
    tallyho.RangeOptions { include_upper: false })?
network.occur = "must"
window.occur = "must"
let query = tallyho.Query { clauses: [move network, move window] }
```

A clause matches if any value of its field falls in the range. Missing
fields never match. Unknown, unindexed or wrongly typed fields and malformed
bounds fail with `Invalid`.

### CIDR

Supply an IP literal and a decimal prefix length separated by `/`.
IPv4 accepts `/0` through `/32`; IPv6 accepts `/0` through `/128`.
The clause ignores host bits and includes both ends of the network.
For example, `ip:CIDR("192.0.2.200/25")` matches `192.0.2.128` through `192.0.2.255`. IPv6 hex
digits can use either case. `/32` for IPv4 and `/128` for IPv6 match
one address each.

On `Ip`, `/0` covers only the supplied address family. On
[`IpMapped`](../fields/schema.md#matching-ordering-and-retrieval), `0.0.0.0/0`
covers the mapped IPv4 block and `::/0` covers both families.

### RFC 3339

Pass lower and upper timestamps followed by `include_lower` and
`include_upper`, in that order. Use `.None` for an open end. Timestamps
must parse with Blood's `std.time.parse_rfc3339`. The helper applies UTC
offsets and compares bounds before rounding, including fractional digits
beyond nanoseconds. A reversed range fails with `Invalid`. An ordered
range containing no whole millisecond matches nothing.

Each indexed value represents the instant at the start of its UTC
millisecond. At a whole millisecond the inclusion flag decides equality.
Between milliseconds either lower flag selects the next millisecond as
the first possible match; either upper flag selects the preceding one as
the last. In the example the first possible match is `00:00:00.001Z`.
The same rule applies before 1970.

These helpers use the existing `tag_range` and `number_range` encodings.
They require no reindexing. `date_value` and the [typed parser](typed-parse.md)
still floor timestamps to milliseconds. The original fraction of an indexed
timestamp cannot be recovered from its date key.

## Fast ranges

Use `typed_fast_range` on a fast `I64`, `U64`, `F64`, `Date`, `Ip` or
`IpMapped` field, even with `indexed: false`. For an `I64` score strictly
between 1 and 9:

```blood
let score = tallyho.typed_fast_range(schema, "score",
    .Some(.I64(1)), .Some(.I64(9)), false, false)?
```

One occurrence must satisfy both bounds. A row with `[1, 9]` misses;
`[5, 5]` earns the clause boost once. Supply at least one bound, use the
field's type and keep the bounds in ascending order. For an open end,
pass `.None` and set its inclusion flag to `true`. Date keys are UTC
milliseconds. `Ip` sorts IPv4 before IPv6. `IpMapped` compares all
addresses as IPv6, placing IPv4 in `::ffff:0:0/96`.

The parser equivalent is `score:FAST_RANGE({1 TO 9})`.
Use `score:FAST_RANGE(>1)` or `rank:FAST_RANGE(>=5)` for a lower bound alone. Ordinary `typed_range`
and `score:{1 TO 9}` still require indexing. See the
[fast-only comparison](../testing/conformance.md#compare-fast-only-ranges-with-tantivy) for encoding and limits.

## Fast-field presence

Use `typed_fast_exists` to match documents with at least one value in a
[fast field](../fields/fast-fields.md). For example, a rank can be fast-only:

```blood
let schema = tallyho.Schema { fields: [
    tallyho.SchemaField { name: "rank", kind: .I64, indexed: false, fast: .Some(true) },
] }
let ranked = tallyho.typed_fast_exists(schema, "rank")?
let query = tallyho.Query { clauses: [ranked] }
let total = tallyho.count(index, query)?
```

Zero, false, empty text and empty keywords all count as present. A repeated
field matches once per document. A missing field or a list with no values
doesn't match. The query adds no highlights to snippets.

For a [fast JSON field](../fields/json-fast.md), `typed_fast_exists(schema, "meta")`
checks the root count in the row projection. Even `{}` matches. To check a
path in one document, read `present` from `fast_json`.

### Match JSON scalars

Use `typed_json_fast_exists(schema, "meta", ["p"], false)?` to find a
string, number or Boolean at exactly `["p"]`. Pass `true` for `subpaths`
to include descendants. Both work with `indexed: false`. Arrays add no
path components. Nulls and empty containers contribute no scalars.

Write each path component as a JSON string. The optional second argument
`subpaths` defaults to `false`.

| Query | Matches |
| --- | --- |
| `meta:FAST_EXISTS()` | Any root object, including `{}` |
| `meta:FAST_EXISTS(["p"])` | `{"p":[null,false]}` or `{"p":0}` |
| `meta:FAST_EXISTS(["p"], true)` | Both exact-path examples and `{"p":{"x":""}}`. Keys `"pa"` and `"p.x"` are separate siblings. |
| `meta:FAST_EXISTS([], true)` | Any scalar anywhere in the object |
| `meta:FAST_EXISTS([])` | Nothing: the object root itself cannot be a scalar |

For structural presence, indexed `meta:["p"]@exists` also matches
`{"p":null}`. See the [synthetic cases](../../tallyho/json/json_fast_predicates_tests.blood)
for repeated objects, literal dots and empty keys.

### Field validation

The rank example produces `Clause { kind: "fast_exists", field: "rank" }`.
Query planning checks the index schema again, including on older
indexes. Schemaless indexes, unknown fields and fields without fast access
return `Error.Invalid`. Indexed fields other than `Text` and `Json` default to
fast access. Both `Text` and `Json` require `fast: .Some(true)`.

The query `meta:*` requires indexed JSON and tests root existence.
For other kinds, `field:*` produces an ordinary `exists` clause.
For example, `rank:*` requires indexing even when `rank:FAST_EXISTS()`
can use a fast-only field.
