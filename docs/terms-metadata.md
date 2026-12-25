# Exact terms metadata

Set `terms_metadata: true` on a `terms` level to see how much the result left out.
For example, send this request to `th aggregate INDEX`:

```json
{"aggregation":{"levels":[{"kind":"terms","field":"topic","size":1,"min_doc_count":2,"terms_metadata":true}]}}
```

With counts of 5 for `a`, 3 for `b` and 1 for `c`, the first row reports
`sum_other_doc_count: 4`. The size limit excludes `b` and the minimum excludes
`c`. The next row has `path: ["a"]` and `count: 5`.

- Identify a summary by the presence of `sum_other_doc_count`, including zero.
  Its `count` is always zero. The summary precedes the ordinary buckets, even
  when none survive. No term string is reserved.
- The summary path is the parent path (at the root, `[]`). In a named tree it
  also includes the aggregation name, for example `["topics","a","colors"]`.
  Only retained parents get child summaries. A linear child summary shares
  its parent's path, so check the metadata field before indexing rows by path.
- Each omitted bucket contributes its full count. A document with several
  distinct terms can contribute more than once. Repeating one value in the
  same document counts once. A configured `missing` key follows ordinary
  bucket rules and combines with matching literal values.
- `doc_count_error_upper_bound` is zero. Tallyho merges all buckets before
  applying the minimum, order and size. You can enable metadata at reduction
  time. A size of zero keeps every bucket that meets the minimum.

Each summary uses one `max_buckets` slot in addition to the collected buckets,
including those omitted from the result. Shared work and output limits apply.
Omit the option or set it to false to keep the original output. Other level
kinds, including `facet` and `multi_terms`, reject the option.
