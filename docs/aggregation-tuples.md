# Tuple buckets in named aggregation trees

Use `multi_terms` to group documents by a combination of fields. Put `fields`
on the named spec in the order you want the key parts. For example, pass this
request to `th aggregate-tree INDEX` to find the five most frequent brand and
color pairs in each department and sum `units` for each pair:

```json
{
  "tree": {
    "specs": [
      {"name": "departments", "level": {"kind": "terms", "field": "department"}},
      {"name": "pairs", "parent": 0, "fields": ["brand", "color"],
       "level": {"kind": "multi_terms", "size": 5, "min_doc_count": 2}},
      {"name": "units_sold", "parent": 1, "level": {"kind": "sum", "field": "units"}}
    ]
  }
}
```

A pair can have the path `["departments","shoes","pairs","[\"Acme\",\"red\"]"]`.
Parse the last string as JSON to recover `["Acme","red"]`. Each tuple occupies
one path element, so a child metric appends `["units_sold","units"]` to that
path. JSON escaping preserves embedded quotes, commas and empty strings.

## Which documents count?

Choose 2–8 distinct fast fields. Untyped indexes use tag fields. On typed
indexes, enable `fast` explicitly for text. A document missing any requested
field contributes no tuple. Multiple values form every combination: two
brands and three colors yield six pairs. Repeated values count once per
document, and each child sees that document once per distinct pair.

All key parts are strings. Text and keyword values keep their original
spelling, facets keep their full path, bytes use lowercase hexadecimal and
IP addresses use canonical address text. Integers use exact decimal digits,
dates use signed Unix milliseconds, floats use round-trip decimal strings
and booleans use `true` or `false`.

## Ordering and limits

The default `count_desc` and `count_asc` break ties by ascending tuple key.
`key_asc` and `key_desc` compare parts in field order using their field types.
For example, numeric `9` precedes `10` in ascending order, and IP addresses
sort by family and address bytes.

To find the five pairs with the most units sold, add `"order_by": "units_sold"`
to the `pairs` spec alongside `fields` in the example above. Leave `level.order`
unset. The [child metric](agg-order.md) sorts highest first by default.
Set `"order_direction": "asc"` for lowest first. Both directions put missing
metrics last and break ties by ascending typed tuple key.

After merging shard counts and child metrics, each parent filters observed tuples by
`min_doc_count`, orders them and keeps up to `size` buckets. Omitting `size`
or setting it to zero keeps all qualifying tuples. The tree's bucket,
work and byte limits apply during collection, even for tuples later dropped
by these filters. A small `size` cannot bound a large product.

See [named aggregation trees](aggregation-tree.md) for parent indexes,
sibling order and the Blood API.
