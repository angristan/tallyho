# V2 implementation interfaces

All modules use `namespace tallyho`. Shared public declarations are in
`types.blood`. Use `priv` helpers. Keep existing APIs and v1 decoding unless
stated. Tests obtaining an Index need `defer close(move index)`; tests
building a Segment need `defer close_segment(move seg)`. Both types are
linear. `segment_bytes(seg: Segment) -> [u8]` borrows the data section.
`seg.version` is 1 or 2. `seg.meta` is still Metadata; `index.segments`
is a Vec, `index.analyzer` is the common Analyzer. `search(index, query)`
always returns an exact Page. `search_exhaustive(index,query)` is the
reference fallback. `top_k(index,query)` returns Vec<Hit>. All three fail
with Error. `empty()` returns an empty Index. Keep old stored JSON stable.

## Codec and dictionary

- `priv fn encode_blocks(items: Vec<Posting>) -> Vec<u8> fails { Error }`
- `priv fn decode_blocks(data: [u8], rows: u64) -> Vec<Posting> fails { Error }`
- `priv fn block_counts(data: [u8], rows: u64) -> Vec<Frequency> fails { Error }`
- `priv fn skip_blocks(data: [u8], rows: u64, start: u64, end: u64) -> Vec<Frequency> fails { Error }`
  (half-open; verified slice; avoid decoding all prior blocks).
- `priv fn block_bounds(data: [u8], rows: u64) -> Vec<BlockBound> fails { Error }`
  BlockBound is defined by parent. Frequency is in codec.blood. Counts
  must include `last` (last position) without decoding the position stream.
- `priv fn encode_fst(terms: Vec<Term>) -> Vec<u8> fails { Error }`
- `priv fn fst_expand(data: [u8], terms: Vec<Term>, field: str, word: str, kind: str) -> Vec<u64> fails { Error }`
  Data is just the encoded transducer. `term`, `prefix`, `fuzzy`,
  `fuzzy_prefix` match the existing `expand` semantics. Parent implements
  `lookup_terms(seg: Segment, field: str, word: str, kind: str) -> Vec<u64> fails { Error }`
  including v1 dispatch and regex. Use parent `term_bytes(seg, ordinal) -> [u8] fails { Error }`
  for checked raw posting lists.

## Analysis, parser and query evaluation

- `priv fn validate_analyzer(analyzer: Analyzer) fails { Error }`
- `pub fn analyze(text: str, analyzer: Analyzer) -> Vec<str> fails { Error }`
  Default returns exactly `tokens`. Canonicalize single-token synonyms.
- `pub fn snippet(index: Index, id: str, field: str, query: Query, width: u64) -> Snippet fails { Error }`.
  Snippet and Span in types. Escaped html with <mark> tags. Original
  document via `get(index,id)?`. No filesystem access.
- `pub fn parse(text: str) -> Query fails { Error }` preserve all v1 cases.
  Parentheses and explicit AND/OR/NOT compile to Query.nodes. Nodes are in
  postorder, last is root; kind `leaf`, `and`, `or`, `not`. A leaf references
  `clause` in query.clauses. Internal `children` reference earlier nodes.
  Do not set occur on nested leaves. NOT is unary. Slop is the maximum sum
  of forward gaps in an ordered phrase. `regex` operates on a whole term.
  `tag_contains` is a literal substring over a named keyword field; `tag`
  is equality. For typed filters `query.tags` and `query.ranges` are ANDed.
- `priv fn matches_for(index: Index, query: Query) -> Vec<Address> fails { Error }`
  supplied by parent. Addresses have `segment` and `row`. Unpaginated.
- `priv fn competitive(index: Index, query: Query, exact: bool) -> Option<Page> fails { Error }`
  returns None for unsupported semantics (nested, numeric sort/filter,
  recency, clauses other than optional exact terms, legacy segments, etc).
  Parent calls from search and top_k. Avoid recursion. `prepare_query(query,
  count)`, `collect_stats(index,plan)`, `field_weight`, `bm25`, `offer`,
  `page_hits` preserve current signatures. Check analyzer default. Use <=
  only for row endpoints, strict < threshold for score pruning. Expose
  counters in `Execution` returned by a sibling function for tests.

## Columns and aggregations

- `priv fn build_columns(rows: Vec<Row>) -> Columns` (define Columns in
  columns.blood); `seg.columns` is set by parent on open and build.
- `priv fn column_accepts(columns: Columns, row: u64, query: Query) -> bool`
  checks only Query.tags and Query.ranges. `priv fn column_number(columns:
  Columns, row:u64, name:str) -> Option<i64>`. Preserve row metadata.
- `pub fn aggregate(index: Index, query: Query, request: Aggregation) ->
  Vec<Bucket> fails { Error }`. Parent supplies matches_for above. Nested
  output is flat, one Bucket per path; each path component is a string.
  "terms" counts distinct documents per keyword value, "histogram" for i64
  with positive interval floor, "stats" for numeric min/max/avg/sum. Missing
  fields excluded. Equal buckets sorted by key, histogram numerically.
  No high-cardinality runaway; enforce limits across levels.
