# Exact intersection for ranked Must queries

`search` and `top_k` intersect posting lists for flat queries with two to
eight `must` clauses, each a `term` or `raw_term` that plans to one exact
word. The query needs a nonzero limit and an offset below the live document
count. Every segment must use block postings (version 2 or later).

Named fields can differ. A fieldless term qualifies only on a schemaless
index where each segment's dictionary contains at most one field. Otherwise
a word could match multiple lists in the same segment, and counting lists
would give the wrong answer when another required word is absent.

Other queries retain the existing dispatch, including competitive scoring
for eligible Should queries. `search_exhaustive` remains the reference.
The count API is unchanged.

## Execution

The shortest list in each segment supplies candidate rows. Each other
cursor advances to the candidate or the next larger row. A cursor can skip
a frame whose last row is too small. The engine checks mapped list CRCs
when opening the cursors and validates the postings it decodes. Skipped
frames do not undergo full posting validation during search.

A missing list rules out the segment. For a common row, the usual live,
ID, tag and range checks determine membership. `search` counts every
accepted row, including those outside the page. Both APIs score all
accepted rows in clause order, including repeated terms, using the same
field statistics, term frequency options and length normalization as
`search_exhaustive`. Sort keys, ties and decay use the existing ranking
helpers. `top_k` discards the total.

Each list retains one frame of up to 128 frequencies and field lengths.
The intersection avoids allocating match state for every document. Dense
queries still decode most frames, and partially deleted segments can
require a separate frequency scan for live BM25 statistics.
