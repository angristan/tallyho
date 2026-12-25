# Extended statistics

Use `extended_stats` as a terminal level on a numeric field or numeric JSON
selector. For example, with values 1 and 3:

```json
{"levels":[{"kind":"extended_stats","field":"price","sigma":1.5}]}
```

The row has `avg: 2`, `sum_of_squares: 10` and population bounds of 0.5
and 3.5. `sigma` defaults to 2 and must be finite and nonnegative. Zero
sets all defined bounds to the average. Only `extended_stats` accepts
`sigma`. You can change it when reducing shards: Tallyho computes the
bounds after merging the counts, totals and scaled moments.

- `variance_population` and `std_deviation_population` repeat `variance`
  and `std_deviation`. The `_sampling` statistics use divisor `count - 1`.
- `std_deviation_bounds.lower` and `.upper` equal `avg ± sigma ×
  std_deviation` (minus for lower). `lower_population` and `upper_population`
  repeat those bounds. `lower_sampling` and `upper_sampling` use
  `std_deviation_sampling`.
- `sum_of_squares` accumulates scaled squares separately from the mean.
  Each product contributes its rounding error via a fused multiply-add.
  Shards merge both the running sum and its correction at a common scale.
  This improves accuracy near overflow and underflow; results still have
  finite `f64` precision.
  If the result overflows, the field is absent (`.None`). Each overflowing
  bound is `null`. Existing overflow errors for sum and variance still apply.

## Differences from Tantivy

Synthetic probes of the Tantivy 0.26.2 Python binding confirmed the field
names, default multiplier and fractional and zero sigma behavior above.
The binding accepts negative sigma and reverses the bounds; Tallyho rejects
it. For two values of `1e154`, the binding returned infinity for
`sum_of_squares`; Tallyho omits that field and keeps the finite statistics.

Tallyho emits no metric row for zero values. For one value it keeps zero
population variance and deviation, sets population bounds to the value and
returns null sample statistics and sample bounds. The binding returned a
zero-count result for no values and null variances, deviations and bounds
for both zero and one value. The [metric comparison](metric-conformance.md)
checks these differences alongside ordinary and JSON metrics. The
[native tests](../tallyho/extended_stats_tests.blood) also exercise sums
at the largest finite value and the smallest subnormal, directly and
after merging shards.
