# Reader collectors

Use the same `Index` and `Query` as [search](query.md). These Blood APIs
evaluate live documents with the reader's analyzer, Boolean predicates,
allowed IDs, tag filters and numeric ranges. Each scan uses the existing
matcher one segment at a time. No collector reads stored document bodies.

## Count or visit matching IDs

```blood
let total = tallyho.count(index, query)?
let sample: Vec<str> = []
let visited = tallyho.visit_ids(index, query) { id =>
    sample.push(id.clone())
    sample.len() < 5
}?
```

Both calls ignore offset and limit and skip scoring. `visit_ids` lends each
stable ID to a `str -> bool` callback. Return `false` to stop. The returned
count includes that last call. Blank scans and single-list exact
matches can stop within the segment. The general matcher evaluates a whole
segment before callbacks. Both skip later segments on stop. A later error
leaves earlier callback effects visible. See [scan and CRC behavior](count.md).

IDs arrive in segment and row order, which can change after compaction.
Use a cursor for ranked results. The general matcher keeps per-row state
and limits nested queries to 16,777,216 matching clause/row pairs per
segment after filters. Exceeding that limit raises `Limit`, even for counts.

## Collapse by a single value

```blood
let brands = tallyho.collapse(index, query, .Keyword("brand"))?
let years = tallyho.collapse(index, query, .Number("year"))?
```

`CollapsedPage` contains the snapshot `generation`, the matching document
count `total`, the distinct value count `groups`, and `hits` with one winner
per returned group. The winner and the order of winners follow [search
ranking](sorted.md). Offset and limit select a slice of the sorted winners. A
zero limit or offset at least the live document count skips ranking and still
counts documents and groups. Otherwise collapse checks every matching score
for finiteness, including rows with no group.

Keyword groups use exact tag strings across segment dictionaries. Repeating
the same tag on a document counts once. Two distinct values for that field on
a matching document raise `Invalid`. Numeric groups use signed 64-bit fast
keys. Repeated equal numbers form one group; distinct numbers on one matching
row also raise `Invalid`. A document missing the selected field or type
contributes only to `total`.

Collapse keeps at most 100,000 distinct groups and allows 16 MiB combined
for distinct key bytes (decimal text for numbers) and current winner IDs.
Exceeding either budget raises `Limit`. With ranking enabled it sorts all
group winners, even for small pages.

## Page through ranked hits

Use `pages` for the usual ranking. For multiple sort keys, including
keywords and JSON paths, use [`sorted_pages`](sorted.md#page-through-a-custom-order).
Both constructors pin the reader and share the same cursor API.

```blood
let query = tallyho.Query { sort: "year", tie_break: "votes", limit: 25 }
let cursor = tallyho.pages(move index, query)
defer tallyho.close(tallyho.into_index(move cursor))
loop {
    let page = tallyho.search_after(mut cursor)?
    if page.hits.is_empty() { break }
    for hit in page.hits {
        let doc = tallyho.get(tallyho.cursor_index(cursor), hit.id)?
        // Use doc here.
    }
}
```

`SearchCursor` owns the immutable reader and a copy of the query. Use
`cursor_index` to borrow that reader between calls. `into_index` consumes
the cursor and returns the reader for reuse or closing, even after an error.
The cursor is local to the process and has no serialized token.

The first `search_after` validates the query and requires offset zero.
Each `Page` includes the full match count and generation. Limit zero returns
an empty page with the count. After exhaustion, further calls return empty
pages. A failed scan leaves the cursor in place.

Each active page scans the snapshot again. The default limit is 10. The cursor
retains up to `limit` hits and uses the previous page's last sort value, score
including decay, numeric tie breaker and stable ID as an exclusive boundary.
Memory for retained hits therefore depends on page size and ID lengths,
independent of page depth. The cursor pages through individual documents;
collapse uses offset and limit.
