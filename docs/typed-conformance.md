# Compare typed fields with Tantivy

Run [the optional test](../tests/typed_conformance.py) with the official
Tantivy 0.26.2 Python binding. Set `TANTIVY_PATH` to its trusted
`site-packages` directory, as in [the query comparison](conformance.md).

```sh
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/typed_conformance.py ./th --binding "$TANTIVY_PATH"
```

An isolated Python worker loads the binding and builds an in-memory index.
The parent runs `th` on a temporary index. Both use the same generated
documents and need no network. The test prints a summary after each commit
and exits nonzero on the first mismatch.

The first commit creates 11 documents with missing fields, repeated values
and unsorted lists. The second replaces three documents, deletes one and
attempts to delete an absent ID. Ten documents remain.

## Shared checks

- Compare live IDs and stored values after both commits. Check `get-typed`
  with source retention and `fast-values` against the stored sequences.
  [Fast keywords](fast-fields.md) keep only the first occurrence of each
  value. Byte strings and canonical IPv6 addresses repeat the first value
  after a different second value. Both stored sequences retain all three.
- Check `fast-stats` against those sequences. Each field has 24 occurrences
  after the first commit and 21 after the second. Tantivy's IP `value_count`
  agrees. IP `terms` counts each document once per address in both engines.
- For bytes, Tantivy 0.26.2 returns zero for `value_count` and no `terms`
  buckets in this fixture. The test checks those results separately and
  derives Tallyho's expected byte counts and terms from stored values.
- Compare inclusive range hits for signed and unsigned integers, floats and
  whole-second UTC dates. The binding rejects Boolean ranges, so compare a
  Boolean term with an inclusive `true` to `true` range.
- Compare exact terms and document counts for raw keywords and all three
  numeric types. Integer terms and ranges include both ends of each 64-bit
  domain. Compare count, sum, mean and extrema including repeated values.
  The `Blue` filter excludes the extreme integer rows from arithmetic to
  avoid rounding in floating-point metrics.
- Compare occupied float histogram bins directly for rows tagged `unique`.
  Each such row has two values in different bins. The interval is 1 and
  the offset is 0.25. Tantivy also emits empty bins.

## Matching Tantivy 0.26.2 on repeated values

The test compares both opt-in settings directly with Tantivy and checks
the defaults independently against the generated values.

- **Sort:** Use [`search-sorted`](sorted.md) with `mode: "first"` to match
  Tantivy's `order_by_field` for raw keywords, signed integers, unsigned integers and floats
  in both directions. The default uses the minimum ascending and maximum
  descending. Both engines must return every live ID once and place missing
  values last. The test compares key sequences so tied IDs may differ in order.
- **Histogram:** Set [`count_values: true`](numeric-buckets.md) to match
  Tantivy's counts across all rows, including duplicates. By default
  Tallyho counts each document once per bin. The
  totals were 20 versus 16 after the first commit and 17 versus 14 after
  the second. The test checks each occupied bin and its count.
