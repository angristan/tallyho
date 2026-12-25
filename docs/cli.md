# Inspect and query an index with `th`

Run `th --help` for the command list. Commands that take a request read
one JSON value from stdin. They write one JSON value to stdout, except for
`postings` and `search-after`, which stream JSON Lines. Check the exit
status before using a stream: an error can leave partial output. Errors go
to stderr and return status 1. Input is limited to 256 MiB.

Use hyphens or underscores in command names. For example, `field_stats`
and `field-stats` are equivalent. Each index read opens a fresh snapshot,
so results from separate commands may reflect different commits.

## Preview tokens and queries

These commands run without an index:

```sh
echo '{"text":"Red fox","tokenizer":{"kind":"raw","lowercase":false}}' | th tokenize
echo '{"text":"Red fox","analyzer":{"synonyms":[{"name":"fox","value":"vixen"}]}}' | th analyze-tokens
echo '{"text":"body:red"}' | th parse
echo '{"text":"red-fox","options":{"default_fields":["body"]}}' | th parse
echo '{"text":"fox bad~3"}' | th parse-lenient
```

`tokenize` and `analyze-tokens` return arrays of tokens with text, byte
offsets (`start` inclusive, `end` exclusive), `position` and `position_length`.
Omit `tokenizer` or `analyzer` for the defaults. To reproduce an index's
analysis, pass the output of `th analyzer INDEX` as `analyzer`.

To split compound words and then build adjacent pairs:

```sh
parts=$(echo '{"text":"Raincoat sale","dictionary":["rain","coat"]}' | th split-compounds)
printf '{"tokens":%s,"width":2}\n' "$parts" | th shingles
```

`split-compounds` uses the default tokenizer unless you supply `tokens`
alongside the original `text`. It splits a token only when dictionary
words cover it completely. `shingles` joins 2–4 consecutive positions.
Here it returns tokens for `rain coat` and `coat sale`.

Both [token filters](filter-tokens.md) accept `preserve_original`
(default `false`). Leave it off when chaining them: both require
nonoverlapping byte spans, increasing positions and `position_length` 1.

`parse` returns a query you can pipe into `th search INDEX`. Omitting
`options` uses the parser from `th query INDEX TEXT`, which rejects
`red-fox`. Passing `"options":{}` enables punctuation handling by default
and parses `red-fox` as a phrase. Both forms reject malformed syntax.
`parse-lenient` uses the same `ParseOptions` defaults as `{}` and returns
`query` and `warnings`. The last example keeps `fox` and reports the bad
operand at byte offset 4.

## Inspect text

Create a temporary index with two documents:

```sh
tmp=$(mktemp -d)
idx="$tmp/index"
th commit "$idx" <<'JSON'
{"documents":[
  {"id":"a","text":[{"name":"body","value":"Red fox red"}],
   "tags":[{"name":"team","value":"alpha"},{"name":"region","value":"west"}]},
  {"id":"b","text":[{"name":"body","value":"red rose"}],
   "tags":[{"name":"team","value":"alpha"}]}
]}
JSON

echo '{"field":"body"}' | th field-stats "$idx"
echo '{"field":"body","term":"red"}' | th term-stats "$idx"
echo '{"field":"body","prefix":"r","limit":1}' | th terms "$idx"
echo '{"field":"body","prefix":"r","after":"red"}' | th terms "$idx"
echo '{"field":"body","term":"red"}' | th postings "$idx"
```

`field-stats` reports two live documents and five tokens. `term-stats`
reports two documents and three occurrences of `red`. Pass the analyzed
term exactly as `terms` returns it. A missing term gives zero counts and
an empty postings stream.

`terms` returns an array in lexical order. The default limit is 100 and
the maximum is 10,000. To continue, pass the last term as `after` with
the same optional prefix. A nonempty `after` must start with the prefix.

`postings` (alias `visit-postings`) writes one live posting per line in
snapshot order. Positions start at zero within each field:

```jsonl
{"id":"a","frequency":2,"positions":[0,2]}
{"id":"b","frequency":1,"positions":[0]}
```

## Highlight matches

```sh
echo '{"id":"a","field":"body","query":{"clauses":[{"text":"fox"}]}}' | th snippet "$idx"
echo '{"id":"a","field":"body","query":{"clauses":[{"text":"fox"}]},"width":3}' | th best-passage "$idx"
```

`snippet` centers the excerpt on the first match. [`best-passage`](passages.md)
selects the window with the highest sum of matched token weights. It returns
the original byte range, excerpt, relative spans, HTML and score. Only pass
trusted markup to `open` and `close`: the renderer inserts them verbatim.

Both commands return `value_index`, the zero-based position among values
of the requested field (0 for a single value). With repeated text,
`snippet` uses the first matching value and `best-passage` scores windows
across all values. Each excerpt stays within one value, and passage byte
offsets start at the beginning of that value.

## Compare documents

```sh
echo '{"id":"a","fields":["body"]}' | th term-vector "$idx"
echo '{"left":"a","right":"b"}' | th document-similarity "$idx"
```

`term-vector` reanalyzes a live document and returns its generation, ID,
token count and terms with field names, frequencies and positions.
`document-similarity` returns the generation, a weighted cosine score
and the number of shared field/term pairs. Omit `fields` or use `[]` for
all text fields.

To search for related documents, supply an indexed ID or an array of
text fields:

```sh
echo '{}' | th similar "$idx" a
echo '{"text":[{"name":"body","value":"fox"}],"options":{"min_df":1}}' | th similar-text "$idx"
```

Both commands return a search page. `similar` excludes the seed document,
so the first example returns `b`. `similar-text` leaves every document
eligible. The second example returns `a`: only that document contains
`fox`, so we lower the default minimum document frequency from 2 to 1.
Pass similarity options directly to `similar` or under the optional
`options` key for `similar-text`. Use `min_word_len`, `max_word_len` and
`exclude_terms` to filter analyzed terms. An empty seed or a seed with
no eligible terms returns no hits. A `boost` of 0 keeps matches with zero scores.

## Count, group and page through matches

```sh
echo '{"clauses":[{"field":"body","text":"red"}]}' | th count "$idx"
echo '{"kind":"keyword","field":"team","query":{}}' | th collapse "$idx"
echo '{"keys":[{"kind":"id","field":"","ascending":true}]}' | th search-sorted "$idx"
echo '{"field":"team","per_group":1}' | th top-hits "$idx"
echo '{"limit":1}' | th search-after "$idx"
```

- `count` accepts a search query and returns `{"total":2}` here. Offset
  and limit do not change the count.
- `collapse` selects the best hit per `keyword` or `number` value.
  `query` defaults to `{}`. The response includes `generation`, `total`
  (all matches), `groups` (distinct values) and `hits` (paged winners).
  Missing values contribute only to `total`. Multiple distinct keywords
  on a matching document cause an error.
- [`search-sorted`](sorted.md) orders hits by up to eight keys.
  `top-hits` returns groups with a key, count and the best hits in each.
  The example returns one hit for `alpha` with a count of two.
- `search-after` keeps one snapshot open and writes a search page per
  line until exhausted. Each page includes `generation`, `total` and
  `hits`. Use offset zero. `limit` sets the page size (default 10).
  Zero matches or a zero limit produces one page with empty `hits`.
  Each page rescans the matches, so small pages can be expensive.
  The cursor lasts for this invocation only.

## Count matches in buckets

These commands count all live matches of the optional `query`, regardless
of pagination. Omit `query` to include all live documents.

```sh
th filter-buckets "$idx" <<'JSON'
{"buckets":{"filters":[{"name":"foxes","query":{"clauses":[{"field":"body","text":"fox"}]}}],
            "other":"rest","nested":{"levels":[{"kind":"terms","field":"team"}]}}}
JSON
echo '{"aggregation":{"levels":[{"kind":"terms","field":"region","order":"key_asc","min_doc_count":1,"missing":"unknown"}]}}' | th aggregate "$idx"
echo '{"field":"region"}' | th missing-bucket "$idx"
echo '{"buckets":{"fields":["team","region"],"size":5}}' | th multi-terms "$idx"
```

- [`filter-buckets`](filter-buckets.md) returns one entry per named
  query in request order. A document can match several filters. `other`
  names the optional final bucket for matches outside all filters.
  Here `foxes` and `rest` each count one document. Each entry's `buckets`
  array contains the results of the optional `nested` aggregation.
- A `terms` level in `aggregate` can group documents without a value under
  `missing`. Here the keys are `unknown` and `west`. Buckets below
  `min_doc_count` are removed before the size limit. Set `order` to
  `count_desc` (default), `count_asc`, `key_asc` or `key_desc`.
- [`missing-bucket`](missing.md) returns one entry for documents without
  an indexed value: `{"name":"region","count":1,"buckets":[]}`. Pass
  `nested` alongside `field` to aggregate those documents.
- [`multi-terms`](multi-terms.md) counts each distinct combination of
  2–8 fields once per document. Only document `a` has both tags, so the
  sole key is `[{"Keyword":{"value":"alpha"}},{"Keyword":{"value":"west"}}]`.
  Schemaless indexes use tags. Typed indexes accept indexed fields
  except `Text`. Results sort by descending count, then ascending key.
  `size` defaults to 10; use 0 for all combinations.

## Compute several metrics per bucket

Use [`th aggregate-tree INDEX`](aggregation-tree.md) to run named
aggregations over the same matches. Pass `tree.specs` and an optional
`query`. Children with the same `parent` run on the same bucket.
The [runnable example](aggregation-tree.md#example) computes a sum and
an average for each topic.

## Return hits and aggregations together

```sh
th multi-collect "$idx" <<'JSON'
{"query":{"limit":1,"clauses":[{"text":"red"}]},
 "aggregations":[{"name":"teams","aggregation":{"levels":[{"kind":"terms","field":"team"}]}}]}
JSON
```

[`multi-collect`](multi-collect.md) returns `page` and `aggregations` from
one search. Here `page.hits` contains one hit. Both matches contribute to
`page.total` and to the `alpha` bucket in `aggregations[0].buckets`.

## Browse a facet tree

```sh
catalog="$tmp/catalog"
th commit "$catalog" <<'JSON'
{"documents":[
  {"id":"1","tags":[{"name":"topic","value":"/books/art"}]},
  {"id":"2","tags":[{"name":"topic","value":"/bookstore"}]}
]}
JSON
echo '{"facets":{"field":"topic","roots":["/","/books"]}}' | th collect-facets "$catalog"
echo '{"field":"topic","path":"/books"}' | th facet-filter "$catalog" | th search "$catalog"
```

[`collect-facets`](facet-collector.md) accepts an optional `query` beside
`facets`. It counts each matching document once per root and immediate
child. `facet-filter` produces a query for a path and all its descendants.
Only document `1` matches `/books`.

## Persist a typed batch

Use a separate index for typed documents. The first `commit-typed` pins
the [schema](schema.md) and analyzer. Supply the same schema and analyzer
on later batches, including deletes. The analyzer defaults to `{}`.

```sh
typed=$(mktemp -d)/index
th commit-typed "$typed" <<'JSON'
{"schema":{"fields":[{"name":"price","kind":"U64"}]},
 "documents":[{"id":"a","fields":[{"name":"price","value":{"U64":{"value":950}}}]}]}
JSON
th schema "$typed"
th analyzer "$typed"
th get-typed "$typed" a
echo '{"schema":{"fields":[{"name":"price","kind":"U64"}]},"text":"price:950"}' | th parse-typed
th query-typed "$typed" 'price:950'
echo '{"field":"price","id":"a"}' | th fast-values "$typed"
echo '{"field":"price"}' | th fast-stats "$typed"
echo '{"buckets":{"field":"price"}}' | th numeric-buckets "$typed"
echo '{"aggregation":{"levels":[{"kind":"stats","field":"price"}]}}' | th typed-aggregate "$typed"
```

`get-typed` restores the document from indexed fields or returns the
original document if the schema has `retain_source: true`. `typed-aggregate`
takes the same request as `aggregate` (`aggregation` and an optional
`query`) and resolves field types from the snapshot's schema. Here
`min_u64` and `max_u64` are both 950. On an index created with `commit`,
`schema` returns `null` and `get-typed`, `query-typed` and `typed-aggregate` fail.

`parse-typed` converts text to a query using the supplied schema.
[`parse-typed-lenient`](typed-parse.md#recovering-invalid-operands) takes
the same input and returns `query` and `warnings`. Check the warnings:
dropping an invalid exclusion or requirement can broaden a search.
`query-typed` uses the index schema and runs the query. `fast-values`
reads one document's values and `fast-stats` summarizes the field.
Both default to `kind: "typed"`; use `"number"` or `"keyword"` for
schemaless columns. [`numeric-buckets`](numeric-buckets.md) counts
documents per distinct value. For `F64` histograms, set `interval` and
optionally `count_values: true` to count repeated values separately.

## Save a checkpoint with a batch

`commit-with-payload` and `commit-typed-with-payload` publish a batch and
a string checkpoint atomically. Use a `Batch` or `TypedBatch`, respectively,
as the value of `batch`. All commit commands return the new `generation`.

```sh
th commit-typed-with-payload "$typed" <<'JSON'
{"batch":{"schema":{"fields":[{"name":"price","kind":"U64"}]},"deletes":["a"]},
 "payload":"orders:42"}
JSON
th payload "$typed"
```

`payload` returns a JSON string, initially `""`. Ordinary `commit` and
`commit-typed` preserve the checkpoint. Pass an empty string to a
payload command to clear it.

## Convert typed input

The following commands run without an index. Supply the same
[schema](schema.md) for documents and queries. The examples insert a
document and search for it using the converted clause.

```sh
doc=$(th typed-document <<'JSON'
{"schema":{"fields":[{"name":"price","kind":"U64"}]},
 "document":{"id":"c","fields":[{"name":"price","value":{"U64":{"value":950}}}]}}
JSON
)
printf '{"documents":[%s]}\n' "$doc" | th commit "$idx"

clause=$(th typed-clause <<'JSON'
{"schema":{"fields":[{"name":"price","kind":"U64"}]},
 "field":"price","value":{"U64":{"value":950}}}
JSON
)
printf '{"clauses":[%s]}\n' "$clause" | th search "$idx"

th typed-range <<'JSON'
{"schema":{"fields":[{"name":"price","kind":"U64"}]},
 "field":"price","upper":{"U64":{"value":1000}},"include_upper":false}
JSON
```

`typed-filter` takes the same request as `typed-clause` and creates a
required, zero-boost filter on a non-text field. `typed-range` also
returns a clause. Omit `lower` or `upper` for an open end. Both
`include_lower` and `include_upper` default to true. Preserve 64-bit
integers when passing converted values between commands.
