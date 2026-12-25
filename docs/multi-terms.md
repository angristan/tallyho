# Count documents by field combinations

Call `multi_terms(index, query, request)?` to rank tuples across all live
matches. Query filters apply. Scores, offset and page size have no effect.

```blood
let request = MultiTerms { fields: ["color", "price"], size: 5 }
let buckets = multi_terms(index, query, request)?
```

On a typed index, a document with colors `red` and `blue` and integer prices
`[2, 2, 10]` contributes to four buckets. It adds one to each count, including
the bucket with key `[.Keyword("red"), .I64(2)]`. A document without a price
contributes nothing. Values combine across fields regardless of input order.

Supply 2–8 distinct field names of at most 1,024 bytes each. A schemaless
index reads keyword tags only. A typed index accepts [fast fields](fast-fields.md),
including fast `Text`. A `Json` root requires a path and scalar type, so
it cannot be a tuple dimension. Facets use the entire path. Each `MultiTermBucket` has
a `key` of typed values in request order and a `count` of matching documents.

Buckets sort by descending count. Ties sort by the first differing field,
ascending, using numeric order for numbers and byte order for encoded tags.
`size` defaults to 10. Set it to 0 to return all buckets.

## Limits

- `max_buckets` limits distinct tuples before trimming. It defaults to
  10,000 and accepts 1–100,000.
- `max_work` limits the sum of distinct combinations per document. It
  defaults to 16,777,216 and accepts 1–16,777,216. Two documents with the
  same four combinations use eight units of work and four buckets.
- The collector reads at most 16,777,216 column values from complete
  matches, including repeated numbers. It allows 256 MiB of encoded tag
  input and 16 MiB of encoded tags in returned keys, counting repetitions.

The collector checks each dimension against the remaining budget before
multiplying and visits one tuple at a time. Exceeding a limit returns
`Error.Limit` without partial results. A zero work or bucket budget returns
`Error.Invalid`.
