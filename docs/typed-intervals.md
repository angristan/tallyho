# Typed IP and time ranges

Use `typed_cidr` for an indexed `Ip` field and `typed_rfc3339_range` for an
indexed `Date` field. Both return ordinary range clauses. For example, to
require both a network and a time window:

```blood
let network = tallyho.typed_cidr(schema, "ip", "2001:Db8::1/64")?
let window = tallyho.typed_rfc3339_range(schema, "at",
    .Some("2026-01-01T00:00:00.0005Z"), .Some("2026-01-02T00:00:00Z"), true, false)?
network.occur = "must"
window.occur = "must"
let query = tallyho.Query { clauses: [move network, move window] }
```

A clause matches if any value of its field falls in the range. Missing
fields never match. Unknown, unindexed or wrongly typed fields and malformed
bounds fail with `Invalid`.

## Fast ranges

Use `typed_fast_range` on a fast `I64`, `U64`, `F64`, `Date` or `Ip` field,
even with `indexed: false`. For an `I64` score strictly between 1 and 9:

```blood
let score = tallyho.typed_fast_range(schema, "score",
    .Some(.I64(1)), .Some(.I64(9)), false, false)?
```

One occurrence must satisfy both bounds. A row with `[1, 9]` misses;
`[5, 5]` earns the clause boost once. Supply at least one bound, use the
field's type and keep the bounds in ascending order. For an open end,
pass `.None` and set its inclusion flag to `true`. Date keys are UTC
milliseconds. IPv4 sorts before IPv6.

The [parser](parse-operators.md) equivalent is `score:FAST_RANGE({1 TO 9})`.
Use `score:FAST_RANGE(>1)` for a lower bound alone. Ordinary `typed_range`
and `score:{1 TO 9}` still require indexing. See the
[fast-only comparison](fast-range-conformance.md) for encoding and limits.

## CIDR

Supply an IP literal and a decimal prefix length separated by `/`. The
clause ignores host bits and includes both ends of the network. For example,
`192.0.2.200/25` matches `192.0.2.128` through `192.0.2.255`. IPv6 hex
digits can use either case. `/0` covers only the supplied address family.
`/32` for IPv4 and `/128` for IPv6 match one address each.

## RFC 3339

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
