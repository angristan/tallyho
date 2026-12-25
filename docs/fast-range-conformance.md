# Compare fast-only ranges with Tantivy

The Tantivy 0.26.2 Python binding matched ranges on fast-only I64, U64,
F64, Date and IP fields. `Query.range_query` rejected Boolean fields.
The [optional test](../tests/fast_range_conformance.py) checks 78 ranges
against expected document IDs. Supply `th` to compare those results with
Tallyho as well.

Set `TANTIVY_PATH` to the trusted binding's `site-packages` directory.
Run either command from the project root:

```sh
python3 -ISB tests/fast_range_conformance.py --binding "$TANTIVY_PATH"
python3 -ISB tests/fast_range_conformance.py ./th --binding "$TANTIVY_PATH"
```

A separate Python process builds an in-memory Tantivy index and uses
`use_inverted_index=False`. The optional comparison runs `th commit-typed`
and `th search` on a temporary index. Both engines use `fast=true`,
`indexed=false` and `stored=false` for the fields under test. Tantivy
stores a separate ID for identifying hits.

## What the comparison checks

Each of six fields (including separate IPv4 and IPv6 fields) has five
single-value documents, two multivalued documents and one missing value.
For an ordered set of values A through E, the multivalued rows contain
`[E, C, C, A]` and `[E, A]`. An exact C query matches the first row once
and skips the second. A range spanning A through E skips the missing row.

The 13 cases per field cover all four endpoint combinations for B to D,
one-sided ranges including or excluding C, exact A, C and E, `(C, C]`
and `[A, E]`. The comparator checks total hits and sorted IDs. Scores and
hit order are outside its scope.

The comparator builds raw clauses directly. For application input, use
[`typed_fast_range`](typed-intervals.md#fast-ranges), `th typed-fast-range`
or [`FAST_RANGE`](parse-operators.md). The [CLI tests](../tests/cli_tools.py)
compare the converter and parser on fast-only I64 and IP fields.
[Native tests](../tallyho/fast_range_tests.blood) also check invalid bounds,
boosts and visibility across pending writes and compaction.

The raw `fast_number_range` clause takes `low` and `high` as signed keys.
I64 and epoch milliseconds pass through unchanged. U64 subtracts 2⁶³;
F64 uses the bits of the absolute value, negated for negative inputs.
`fast_tag_range` takes `lower` and `upper` as the IP version digit followed
by lowercase hex octets. These follow [Tallyho's schema encoding](../tallyho/schema.blood).
The test omits the unbounded key and passes both inclusion flags explicitly.

## Binding-only observations

These checks pin behavior observed with the Python binding, version 0.26.2,
index format v7. They run even when `th` is omitted.

- **Validation.** `FieldType.Boolean` raised `ValueError` for `[false, true]`.
  On I64 the binding also rejected two absent bounds and an exclusive flag
  on an absent bound. Reversing the fixture endpoints returned no hits on
  all six fields.
- **Signed zero.** Exact `-0.0` and `+0.0` queries each matched only the
  corresponding sign. Tallyho gives both zeros the same key.
- **Dates.** In a fixture with epoch offsets `[-1000, -1, 0, 1, 999, 1000]`
  milliseconds, an exact epoch query matched `-1`, `0`, `1` and `999`.
  An exact `+1 ms` query matched nothing. The comparison uses whole seconds;
  Tallyho's date keys retain milliseconds.
- **Mixed IP families.** An exact `0.0.0.0` query matched both `0.0.0.0`
  and `::ffff:0:0`. An inclusive upper bound of `0.0.0.0` also matched
  `::1`. Tallyho's version prefixes put every IPv4 key before every IPv6
  key and keep mapped IPv6 addresses distinct.
- **Outside the domain.** On IPv6, a strict lower bound at the largest
  address or a strict upper bound at `::` returned **all seven documents
  with an IPv6 value**. Both queries skipped missing values. The equivalent
  probes beyond the fixture extrema returned no hits on the other five
  fields, including I64 and U64 at their full-width limits.
