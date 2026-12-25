# IPv4 and IPv6 compatibility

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

## Matching, ordering and retrieval

- `Ip` sorts every IPv4 address before every IPv6 address. `IpMapped`
  places IPv4 in `::ffff:0:0/96` and sorts all addresses by their 16
  network-order bytes. Thus `::1` precedes `0.0.0.0`, and `::192.0.2.1`
  remains distinct from `192.0.2.1`.
- Exact terms, filters, sets, indexed ranges and fast ranges use the field
  mapping. For [CIDR queries](parse-operators.md) on `IpMapped`, IPv4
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

## Storage and migration

`IpMapped` requires a typed write. The schemaless `typed_document`
conversion rejects it. The field kind persists in `CURRENT` and each
segment layout (versions 9–11). Both frames require bit `0x10000` so
older readers and append-only writers reject the index. Existing `Ip`
formats stay unchanged. To change the kind, reindex into a new directory.
Compaction preserves the selected kind.

## Check against Tantivy

With the trusted Python binding's `site-packages` directory in
`TANTIVY_PATH`, run the [synthetic comparison](../tests/ip_conformance.py):

```sh
blood test tallyho/ip_mapped_tests.blood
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
The comparison excludes the binding's [out-of-domain fast range behavior](fast-range-conformance.md#binding-only-observations).
