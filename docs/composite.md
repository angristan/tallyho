# Page through composite buckets

Use `composite` in a [named tree](aggregation-tree.md) to visit combinations
of fast fields in key order. For example, pass this to `th aggregate-tree INDEX`
to group sales by brand, then by descending price band:

```json
{
  "tree": {
    "specs": [
      {
        "name": "sales",
        "level": {"kind": "composite", "size": 2},
        "sources": [
          {"kind": "terms", "field": "brand", "missing_bucket": true},
          {"kind": "histogram", "field": "price", "interval": 5, "order": "desc"}
        ]
      },
      {"name": "units", "parent": 0, "level": {"kind": "sum", "field": "units"}}
    ]
  }
}
```

## Read a page

Each bucket occupies one path element containing a JSON array of strings
in source order. The bucket `["sales","[\"str:Acme\",\"f64:15\"]"]` counts
documents with brand `Acme` and a price in `[15,20)`. Its sum row appends
`["units","units"]` to that path.

A full page begins with a metadata row (`count: 0`). For example, if the
last key is Acme's 10–15 band, the metadata path is:

```json
["sales", "after_key", "[\"str:Acme\",\"f64:10\"]"]
```

Parse the final path element as JSON. Put the resulting array on the
`sales` spec alongside `sources` as `"after": ["str:Acme","f64:10"]`.
Keep the index snapshot, query and sources unchanged. The next page starts
**strictly after** that key; the key need not exist. Stop when the metadata
row is absent. An exactly full final page has a cursor and yields an empty
next page. Metadata consumes one bucket slot in addition to the page.

Nested composites apply the same cursor separately to each surviving
parent. Each full page has its own metadata row prefixed by the parent
path. To continue just one parent, restrict the query to that parent
where possible and read only its subtree. There is no single cursor for
a whole tree of independent pages.

## Sources and ordering

Set `level.size` to 1–100,000 and give the spec 1–8 ordered `sources`.
Each `CompositeSource` has `kind`, `field` and optional `order` (`asc`
by default or `desc`). Keys compare lexicographically by source, using
numeric values for numbers and dates, and address family then network
bytes for IP addresses. A field may appear more than once.

| Kind | Typed fast field | Options |
| --- | --- | --- |
| `terms` | Any except JSON | Exact value, with text spelling preserved |
| `histogram` | `I64`, `U64`, `F64` | Positive finite `interval`; bins start at multiples of that width |
| `date_histogram` | `Date` | One positive `fixed_interval` in milliseconds or `calendar_interval`: `week`, `month` or `year` |

Schemaless indexes use tags for terms and signed numbers for histograms,
including Unix milliseconds for dates. Fixed dates align to the Unix
epoch. Calendar dates use UTC and weeks begin on Monday. Numeric histograms
convert to binary64 and use Tallyho's [fractional bin checks](fractional-histogram.md).
Large integers can round during conversion; use `terms` for exact integer keys.
Only occupied buckets appear. Leave `level.field`, `level.order`, `min_doc_count`,
`order_by`, `fields` and other level options unset. Source offsets, bounds,
time zones, scripts, metric ordering and JSON paths are unsupported.

By default, a document missing any part contributes nothing. Set
`missing_bucket: true` on a source to include a missing part. The
`missing_order` default (`default`) puts missing values first in ascending
order and last in descending order. Use `first` or `last` to override it.
All combinations of a document's **distinct** source values or bins count
once. Each child receives the original document once per combination,
including all its metric values.

Cursor components carry type prefixes. Use the tokens verbatim:

- `null:` is absent; `str:` is an empty string. Text, keywords, facet
  paths and lowercase hexadecimal bytes use `str:`. Addresses use `ip:`.
- `i64:`, `u64:`, `f64:` and `bool:` encode numeric and boolean terms.
  Integral float terms in the signed 64-bit range use `i64:`. Numeric
  histogram edges always use `f64:`.
- `dt:` carries signed Unix **nanoseconds**, including date histogram
  edges. Tallyho dates have millisecond resolution. Cursor dates must be
  millisecond-aligned and returned dates must fit signed 64-bit nanoseconds.

## Collection and limits

Use `AggSpec.sources` and `AggSpec.after` with `aggregate_tree`,
`aggregate_tree_combined` or `MultiRequest.tree`. With
`aggregate_tree_shard` and `reduce_aggregation_trees`, keep source
definitions, field types and schema mode identical. Reduction can change
`size` and `after`. A missing or empty `after` starts at the beginning.

The collector keeps all groups and their child state before pagination.
It checks each document's product against available slots plus existing
keys under that parent. The [tree limits](aggregation-tree.md#blood-api-and-limits)
apply to all collected keys, child metrics, input values, encoded key copies,
sorting inputs and cursor paths, including keys skipped by `after`. Source
definitions and cursor components share a separate 16 MiB encoded budget.
Small pages do not reduce collection cost.

## Compare with Tantivy

Run `python3 -ISB tests/composite_conformance.py ./th --binding "$TANTIVY_PATH"`
with a trusted Tantivy 0.26.2 site-packages directory. The test maps
positional sources to named sources, compares page keys, counts, child sums
and typed cursors, and checks the same tree through `multi-collect`.

The binding counts repeated values and repeated bins per occurrence.
Tallyho follows its tree convention of one count per document per key.
The binding can restart pagination after a descending calendar page ending
in a missing date; Tallyho always excludes keys through the cursor.
Float spelling can differ for extreme values, and Tallyho retains float
tokens beyond signed integer range to avoid saturation. Use each engine's
own cursor.
