# Inspect and query an index with `th`

Run `th --help` for the command list. Commands that take a request read
one JSON value from stdin. They write one JSON value to stdout, except for
`postings`, `visit-fast-json`, `search-after` and `search-sorted-after`,
which stream JSON Lines.
Check the exit status before using a stream: an error can leave partial output. Errors go
to stderr and return status 1. Input is limited to 256 MiB.
A write can succeed even if [its receipt is missing](#recover-a-missing-write-receipt).

Use hyphens or underscores in command names. For example, `field_stats`
and `field-stats` are equivalent. Each index read opens a fresh snapshot,
so results from separate commands may reflect different commits.

For [short questions](retrieval/hybrid.md#search-short-notes-without-a-vector),
`th question-clauses` reads a question and returns weighted lexical
clauses. Pass the clauses, any filters and the original question to
`th search-notes INDEX`. Check `answer` before showing the first hit
as an answer. The ranked list remains available after abstention.

To try [local support](retrieval/hybrid.md#check-for-local-support), use
`th support-clauses` on a field with positions. Both builders take
`text` (up to 8,192 UTF-8 bytes), optional `field` (default `body`) and
optional `analyzer`. Use the [field's analyzer](#preview-tokens-and-queries).
For example:

```sh
echo '{"text":"How many canvas bags?"}' | th support-clauses
```

Use the returned array as `lexical.clauses`. To opt into the evidence
check separately, pass `"evidence":{"text":"How many canvas bags?","intent":"Support"}`
to `search-notes` or `search-passages`. Keep access filters in `lexical`.

For semantic search, use [external vectors](retrieval/hybrid.md) with
`commit-vectors`, `knn` and `hybrid`, or [train a local encoder](retrieval/lsa.md)
with `train-model`, `model-info`, `encode-text`, `commit-text` and
`search-text`. A model path is separate from the index directory.
`commit-vectors` defaults to bit-preserving `F64` and accepts
[compact coordinates](retrieval/hybrid.md#coordinate-precision) via `storage`.
`min_cosine` is an inclusive bound on vector evidence, including in
[hybrid queries](retrieval/hybrid.md#ranking-and-filters).
For [approximate search](retrieval/ann.md#try-the-cli), use `build-ann`, `sync-ann`,
`ann-knn` and `ann-hybrid` with a separate `.ann` file. For text input,
use [`suggest` or `typo-search`](results/suggestions.md) for short queries and
[`spelling-search`](results/relevance.md#typo-tolerant-bm25-for-natural-language-queries)
for longer queries. `th header INDEX ID` retrieves tags and numbers
without reading the stored text.

For [long conversations](retrieval/conversations.md), preview message boundaries
with `split-passages`. Use `plan-passages INDEX` and `commit-passages INDEX`
to replace conversations, then `search-passages INDEX` or
`ann-passages INDEX GRAPH.ann` to find evidence grouped by conversation.
Reserve a separate index directory for this schema and its checkpoint.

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
Omit `tokenizer` or `analyzer` for the defaults. `th analyzer INDEX` returns
the index default. For an indexed `Text` or `Json` field, check its entry
in `th schema INDEX` first. If it has an `analyzer`, pass that object to
`analyze-tokens` as `analyzer`. The [field override](analysis/field-analysis.md)
replaces the entire default. Otherwise, pass the output of `th analyzer INDEX`.

To split compound words and then build adjacent pairs:

```sh
parts=$(echo '{"text":"Raincoat sale","dictionary":["rain","coat"]}' | th split-compounds)
printf '{"tokens":%s,"width":2}\n' "$parts" | th shingles
```

`split-compounds` uses the default tokenizer unless you supply `tokens`
alongside the original `text`. It splits a token only when dictionary
words cover it completely. `shingles` joins 2–4 consecutive positions.
Here it returns tokens for `rain coat` and `coat sale`.

Both [token filters](analysis/filter-tokens.md) accept `preserve_original`
(default `false`). Leave it off when chaining them: both require
nonoverlapping byte spans, increasing positions and `position_length` 1.

`parse` returns a query you can pipe into `th search INDEX`. Omitting
`options` uses the parser from `th query INDEX TEXT`, which rejects
`red-fox`. Passing `"options":{}` enables punctuation handling by default
and parses `red-fox` as a phrase. Both forms reject malformed syntax.
`parse-lenient` uses the same `ParseOptions` defaults as `{}` and returns
`query` and `warnings`. The last example keeps `fox` and reports the bad
operand at byte offset 4.

On a typed index, `query-index INDEX TEXT` parses with the snapshot's
analyzers and searches it. `parse-index INDEX` and `parse-index-lenient
INDEX` read `{text, options?}` and return a query or a query with warnings.
See [parsing with the index analyzer](search/index-parse.md) for stopwords,
multi-token input and field-specific analysis.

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
echo '{"field":"body","limit":1}' | th terms-with-prefix "$idx"
echo '{"field":"body","prefix":"r","filter":{"allowed_ids":["b"]}}' | th terms-with-prefix "$idx"
echo '{"field":"body","term":"red"}' | th postings "$idx"
```

`field-stats` reports two live documents and five tokens. `term-stats`
reports two documents and three occurrences of `red`. Pass the analyzed
term exactly as `terms` returns it. A missing term gives zero counts and
an empty postings stream.

`terms` returns an array in lexical order. The default limit is 100 and
the maximum is 10,000. To continue, pass the last term as `after` with
the same optional prefix. If supplied, `after` must start with the prefix.

[`terms-with-prefix`](results/inspect.md#compatibility-with-tantivy-py-0262) ranks the full prefix
by document count and breaks ties alphabetically by UTF-8 bytes.
The first request returns `red` with two documents and three occurrences.
Filtering to `b` gives `red` and `rose`, each with one document and one
occurrence. `filter` can be any `Query`; its offset and limit do not
restrict the count. Here `after` sets a lexical lower bound before ranking.

Both dictionary commands count live documents by default. Add `"physical":true`
to include deleted and superseded rows in document and occurrence counts.
This can reveal terms unique to those rows until compaction. A supplied
`filter`, even `{}`, always selects live matches in `terms-with-prefix`.

`postings` (alias `visit-postings`) writes one live posting per line in
snapshot order. Positions start at zero within each field:

```jsonl
{"id":"a","frequency":2,"positions":[0,2]}
{"id":"b","frequency":1,"positions":[0]}
```

## Highlight matches

Use `search-highlighted` to search and render excerpts from the same
snapshot. Pass a `query` and 1–16 distinct fields:

```sh
th search-highlighted "$idx" <<'JSON'
{"query":{"clauses":[{"text":"fox"}]},
 "fields":[{"field":"body","width":3}]}
JSON
```

The page keeps the `generation`, `total` and hit order from `search`.
Each entry in `hits` contains the original `hit` and a `highlights` array
in request order. Here `hits[0].hit.id` is `a` and
`hits[0].highlights[0].passage.html` is `<mark>fox</mark>`.

Each field defaults to `mode: "passage"`, `width: 160` UTF-8 bytes
(range 1–65,536) and `boundary: "scalar"`. Passages also accept `"word"`
and `"sentence"` boundaries. Use `mode: "snippet"` for the first match.
Each highlight includes `field`, `passage` and `snippet`. The unused
mode is null. Both are null when the hit lacks that field. Typed indexes
require stored, indexed text fields even when the page is empty.

To render just one field by document ID:

```sh
echo '{"id":"a","field":"body","query":{"clauses":[{"text":"fox"}]}}' | th snippet "$idx"
echo '{"id":"a","field":"body","query":{"clauses":[{"text":"fox"}]},"width":3}' | th best-passage "$idx"
```

`snippet` centers the excerpt on the first match. [`best-passage`](results/passages.md)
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

Both commands return a search page. By default `similar` excludes the seed document,
so the first example returns `b`. `similar-text` leaves every document
eligible. The second example returns `a`: only that document contains
`fox`, so we lower the default minimum document frequency from 2 to 1.
Pass similarity options directly to `similar` or under the optional
`options` key for `similar-text`. Use `min_word_len`, `max_word_len` and
`exclude_terms` to filter analyzed terms. An empty seed or a seed with
no eligible terms returns no hits. A `boost` of 0 keeps matches with zero scores.

For [Tantivy-style similarity](results/relevance.md#comparing-similar-documents-with-tantivy),
set `tantivy_mlt: true`. This lets an indexed seed match itself.

## Count, group and page through matches

```sh
echo '{"clauses":[{"field":"body","text":"red"}]}' | th count "$idx"
echo '{"kind":"keyword","field":"team","query":{}}' | th collapse "$idx"
echo '{"keys":[{"kind":"id","field":"","ascending":true}]}' | th search-sorted "$idx"
echo '{"field":"team","per_group":1}' | th top-hits "$idx"
echo '{"limit":1}' | th search-after "$idx"
echo '{"query":{"limit":1},"keys":[{"kind":"keyword","field":"team"}]}' | th search-sorted-after "$idx"
```

- `count` accepts a search query and returns `{"total":2}` here. Offset
  and limit do not change the count.
- `collapse` selects the best hit per `keyword` or `number` value.
  `query` defaults to `{}`. The response includes `generation`, `total`
  (all matches), `groups` (distinct values) and `hits` (paged winners).
  Missing values contribute only to `total`. Multiple distinct keywords
  on a matching document cause an error.
- [`search-sorted`](results/sorted.md) orders hits by up to eight keys.
  `top-hits` returns groups with a key, count and the best hits in each.
  The example returns one hit for `alpha` with a count of two.
- `search-after` takes a query. `search-sorted-after` takes the same
  `keys` and optional `query` as [`search-sorted`](results/sorted.md#page-through-a-custom-order).
  Both keep one snapshot open and write one JSON page per line until exhausted.
  Each page includes `generation`, `total` and `hits`. Use offset zero.
  `limit` sets the page size (default 10).
  Zero matches or a zero limit produces one page with empty `hits`.
  Each page rescans the matches, so small pages can be expensive.
  The cursor lasts for this invocation only. A second command can see
  different rankings even after a merge. See
  [continuing in another process](results/collectors.md#continuing-in-another-process).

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

- [`filter-buckets`](aggregation/selections.md#filter-buckets) returns one entry per named
  query in request order. A document can match several filters. `other`
  names the optional final bucket for matches outside all filters.
  Here `foxes` and `rest` each count one document. Each entry's `buckets`
  array contains the results of the optional `nested` aggregation.
- A `terms` level in `aggregate` can group documents without a value under
  `missing`. Here the keys are `unknown` and `west`. Buckets below
  `min_doc_count` are removed before the size limit. Set `order` to
  `count_desc` (default), `count_asc`, `key_asc` or `key_desc`.
- [`missing-bucket`](aggregation/selections.md#missing-fields) returns one entry for documents without
  an indexed value: `{"name":"region","count":1,"buckets":[]}`. Pass
  `nested` alongside `field` to aggregate those documents.
- [`multi-terms`](aggregation/terms-and-tuples.md#standalone-tuple-collector) counts each distinct combination of
  2–8 fields once per document. Only document `a` has both tags, so the
  sole key is `[{"Keyword":{"value":"alpha"}},{"Keyword":{"value":"west"}}]`.
  Schemaless indexes use tags. Typed indexes accept fast fields
  except `Json`. Results sort by descending count, then ascending key.
  `size` defaults to 10; use 0 for all combinations.

## Compute several metrics per bucket

Use [`th aggregate-tree INDEX`](aggregation/trees.md) to run named
aggregations over the same matches. Pass `tree.specs` and an optional
`query`. `parent` is the zero-based index of an earlier spec. Siblings
run on the same bucket. The result is a depth-first array of rows whose
`path` pairs each spec name with its key or metric field.
The [runnable example](aggregation/trees.md#example) computes a sum and
an average for each topic.

## Return hits and aggregations together

```sh
th multi-collect "$idx" <<'JSON'
{"query":{"limit":1,"clauses":[{"text":"red"}]},
 "aggregations":[{"name":"teams","aggregation":{"levels":[{"kind":"terms","field":"team"}]}}],
 "tree":{"specs":[{"name":"by_team","level":{"kind":"terms","field":"team"}},
                  {"name":"best","parent":0,"level":{"kind":"top_hits","size":1}}]}}
JSON
```

[`multi-collect`](aggregation/multi-collect.md) returns `page` and `aggregations` from
one search, plus `tree` when requested. Here `page.hits` contains one hit.
Both matches contribute to `page.total`, the `alpha` bucket in
`aggregations[0].buckets` and the `best` row's count in `tree`. Supply
`query` even for a match-all request (`{}`). The named linear aggregations
and tree are both optional and share the request's `max_buckets` budget.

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

[`collect-facets`](aggregation/facets.md) accepts an optional `query` beside
`facets`. It counts each matching document once per root and immediate
child. `facet-filter` produces a query for a path and all its descendants.
Only document `1` matches `/books`.

For [escaped facets](aggregation/facets.md#literal-components), convert
literal components without opening an index:

```sh
echo '["a/b","100%"]' | th encode-facet   # "/a%2Fb/100%25"
echo '"/a%2Fb/100%25"' | th decode-facet  # ["a/b","100%"]
```

## Persist a typed batch

Use a separate index for typed documents. The first `commit-typed` or
`import-json` pins the [schema](fields/schema.md) and analyzer. Supply the same schema and analyzer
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
echo '{"field":"price","ids":["a","a"]}' | th fast-field-values "$typed"
echo '{"field":"price"}' | th fast-stats "$typed"
echo '{"buckets":{"field":"price"}}' | th numeric-buckets "$typed"
echo '{"aggregation":{"levels":[{"kind":"stats","field":"price"}]}}' | th typed-aggregate "$typed"
```

`get-typed` restores the document from stored fields or returns the
original document if the schema has `retain_source: true`. `typed-aggregate`
takes the same request as `aggregate` (`aggregation` and an optional
`query`) and resolves field types from the snapshot's schema. Here
`min_u64` and `max_u64` are both 950. On an index created with `commit`,
`schema` returns `null` and `get-typed`, `query-typed` and `typed-aggregate` fail.

`parse-typed` converts text to a query using the supplied schema.
[`parse-typed-lenient`](search/typed-parse.md#recovering-invalid-operands) takes
the same input and returns `query` and `warnings`. Check the warnings:
dropping an invalid exclusion or requirement can broaden a search.
`query-typed` uses the index schema and runs the query. `fast-values`
reads one document's values and `fast-stats` summarizes the field.
Both default to `kind: "typed"`; use `"number"` or `"keyword"` for
schemaless columns. [`numeric-buckets`](aggregation/histograms.md#standalone-numeric-buckets) counts
documents per distinct value. For `F64` histograms, set `interval` and
optionally `count_values: true` to count repeated values separately.

[`fast-field-values`](fields/fast-fields.md) reads the first numeric value for
each ID in order. The example returns two copies of `{"U64":{"value":950}}`.
An absent value gives `null`; an unknown or deleted ID fails the request.

## Project fields for bucket winners

On the typed index above, request fast values alongside the winning hits:

```sh
th aggregate-tree "$typed" <<'JSON'
{"tree":{"specs":[
  {"name":"best","level":{"kind":"top_hits","field":"price","size":1},
   "docvalue_fields":["price"]}
]}}
JSON
```

The first row's `hits[0].id` is `a`. Its `hit_fields[0]` is
`[{"name":"price","values":[{"U64":{"value":950}}]}]`. List up to 64
distinct [typed fast fields](fields/fast-fields.md) on the spec in the order
you want them returned. Missing fields have empty `values`. Omit
`docvalue_fields` to omit `hit_fields`. The same tree works in `multi-collect`.
For `Json`, select a path separately as shown below.

## Search and read JSON paths

Pass each JSON object as a string inside `Json.value`. Indexing enables
path queries. `fast: true` enables reads and sorting on this field and
selects [format 11](storage/format.md). You can use fast access alone by setting
`indexed: false`. Rebuild to change these settings on an existing index.

```sh
items=$(mktemp -d)/index
th commit-typed "$items" <<'JSON'
{"schema":{"fields":[{"name":"meta","kind":"Json","fast":true,"stored":false}]},
 "documents":[
  {"id":"a","fields":[{"name":"meta","value":{"Json":{"value":"{\"title\":\"red red red\",\"price\":[7,null,7]}"}}}]},
  {"id":"b","fields":[{"name":"meta","value":{"Json":{"value":"{\"title\":\"red red\",\"price\":8}"}}}]},
  {"id":"c"}]}
JSON
th query-index "$items" 'meta:["title"]@scored_term:"red"'
th query-index "$items" 'meta:["title"]@scored_phrase:"red red"'
echo '{"clauses":[{"kind":"json","field":"meta","json":{"ScoredPhrase":{"keys":["title"],"text":"red red"}}}]}' | th explain "$items" a
```

Both [scored queries](fields/json-lexical.md#rank-json-strings-with-bm25) rank `a` first. The phrase has
two overlapping starts in `a` and one in `b`. A phrase cannot cross
strings. Use `ScoredTerm` for the first query in JSON. For constant scores
use `@term` (`Term`) or `@text` (`Text`).

```sh
echo '{"id":"a","field":"meta","keys":["price"],"kind":"U64"}' | th fast-json "$items"
echo '{"field":"meta","keys":["price"],"kind":"U64"}' | th fast-json-stats "$items"
echo '{"selector":{"field":"meta","keys":["price"],"kind":"U64"}}' | th visit-fast-json "$items"
echo '{"keys":[{"kind":"json","field":"","json":{"field":"meta","keys":["price"],"kind":"U64"}}]}' | th search-sorted "$items"
```

Each [selector](fields/json-fast.md) names a field, literal object keys and a
scalar kind (`Text`, `I64`, `U64`, `F64` or `Bool`). Arrays add no key.
`fast-json` returns the `projection` shown in the first line below.
`visit-fast-json` writes one line per live match in snapshot order,
including absent paths. An optional `query` beside `selector` filters
the rows. Sorting, offset and limit do not affect the stream.

```jsonl
{"id":"a","projection":{"present":true,"has_null":true,"values":[{"U64":{"value":7}},{"U64":{"value":7}}]}}
{"id":"b","projection":{"present":true,"has_null":false,"values":[{"U64":{"value":8}}]}}
{"id":"c","projection":{"present":false,"has_null":false,"values":[]}}
```

`fast-json-stats` covers the whole snapshot. Here `present` counts two
documents and `has_null` counts one. The nested `values` summary reports
`documents: 3`, `missing: 1`, `count: 3` and `cardinality: 2`. A present
path with no scalar of the selected kind also counts toward `missing`.

The [JSON sort key](results/sorted.md) requires an empty outer `field` and a
nonempty path in `json.keys`. The example returns `b`, `a`, `c`: maximum
price descending, missing last. Ascending uses the minimum. Override
with `mode: "first"`, `"min"` or `"max"` and `missing_first: true`.

## Save a checkpoint with a batch

`commit-with-payload`, `commit-typed-with-payload` and `import-json-with-payload`
publish a batch and a string checkpoint atomically. Set `batch` to a
`Batch`, `TypedBatch` or [JsonBatch](fields/import-json.md), respectively.
The receipt includes the resulting `generation`.

```sh
th commit-typed-with-payload "$typed" <<'JSON'
{"batch":{"schema":{"fields":[{"name":"price","kind":"U64"}]},"deletes":["a"]},
 "payload":"orders:42"}
JSON
th payload "$typed"
```

`payload` returns a JSON string, initially `""`. `commit`, `commit-typed`
and `import-json` preserve the checkpoint. Pass an empty string to a
payload command to clear it.

## Append independent documents

`th append INDEX` accepts a nonempty batch. It prints the committed
`generation` and an `ids` array in input order. For example, on a fresh
index this records two separate openings and publishes checkpoint `2`:

```sh
th append "$tmp/events" <<'JSON'
{"expected_generation":0,"payload":"2","documents":[
  {"Plain":{"document":{"id":"","stored":"opened"}}},
  {"Plain":{"document":{"id":"","stored":"opened"}}}
]}
JSON
```

Supply `analyzer` for a nondefault analyzer. For a typed index, pass
`schema` on every call and use `Typed` with a `document` whose `id` is
empty, or `Json` with a `source` string:

```sh
th append "$tmp/log" <<'JSON'
{"schema":{"fields":[{"name":"action","kind":"Keyword"}]},"documents":[
  {"Typed":{"document":{"id":"","fields":[{"name":"action","value":{"Keyword":{"value":"opened"}}}]}}},
  {"Json":{"source":"{\"action\":\"opened\"}"}}
]}
JSON
```

Omitting `payload` preserves the previous checkpoint. Use the optional
`expected_generation` to protect a read-modify-write operation. A stale
generation or a competing commit aborts the batch.
See [generated IDs and writer limits](indexing/writer.md#append-independent-documents).

## Recover a missing write receipt

`th` writes the receipt after the index operation succeeds. If stdout
fails at that point, `th` exits with status 1 and reports the operation's
generation on stderr. For example:

```text
th: append succeeded at generation 1 but could not write the receipt to stdout
```

The append is already committed. **Do not resend it to recover the IDs.**
An unguarded retry can create another set of documents with new IDs.
The same diagnostic applies to `commit` and its variants, `import-json`
with or without a payload, `compact` and a `maintain` or `maintain-report`
that published a merge. An unchanged `commit-passages` can report the
existing generation. See [maintenance outcomes](indexing/maintenance.md#merge-small-segments)
for the selected and staged segment counts.

If publication was [uncertain](indexing/transactions.md#publication-and-recovery)
or the process stopped without a diagnostic, check `th stats INDEX` and
`th payload INDEX` against your source checkpoint before retrying. Other
writers can advance the generation between reads. For `append`, keep the
original `expected_generation` on a retry so it fails if the index has
advanced. A stale result alone doesn't tell you which writer committed.

### Model and graph files

If stdout fails after a file save, `th` exits with status 1. For `train-model`,
stderr gives the saved model ID. Compare it with `th model-info MODEL`.
For `build-ann` and `sync-ann`, stderr gives the index generation used to
build the graph. Saving the graph leaves the index generation unchanged.

If `th` reports a **directory sync failure**, it replaced the file but the
replacement might not survive a crash. Check the model ID before using
the file. For a graph, run `th sync-ann INDEX GRAPH.ann` to save a fresh
copy. If the file is missing or unreadable, [rebuild it](retrieval/ann.md#try-the-cli)
from the index with the original options.

## Clean up after an interrupted commit

After checking the generation and checkpoint, use `th gc-staging INDEX`
for [abandoned builds](indexing/maintenance.md#collect-abandoned-staging-files).
It skips active transactions and preserves unmarked or unrecognized files.

For segments already in the index root, use `th gc INDEX` on a
trusted, dedicated index. Collection verifies every referenced segment
and each candidate under the exclusive lock. It leaves the generation
unchanged. Check `skipped`, `failed` and `synced` in the
[collection report](indexing/maintenance.md#collect-unreferenced-segments) even when the command succeeds.

## Import objects and search fast-only fields

[`import-json`](fields/import-json.md) takes one batch. Pass each object's text
as a `source` string so repeated keys survive. A bad row rejects the entire
batch, including deletes. The receipt gives the published generation.

```sh
maps=$(mktemp -d)/index
th import-json "$maps" <<'JSON'
{"schema":{"fields":[
  {"name":"score","kind":"I64","multiple":true,"indexed":false,"fast":true},
  {"name":"j","kind":"Json","indexed":false,"fast":true,"stored":false}]},
 "documents":[
  {"id":"a","source":"{\"score\":[1,9],\"j\":{\"a.b\":false}}"},
  {"id":"b","source":"{\"score\":5,\"score\":5,\"j\":{\"a\":{\"b\":\"map\"}}}"}]}
JSON
th parse-index "$maps" <<'JSON' | th search "$maps"
{"text":"score:FAST_RANGE({1 TO 9}) AND j:FAST_EXISTS([\"a\"], true)",
 "options":{"extended_operators":true}}
JSON
```

Only `b` matches. Its two scores of 5 count once, and `["a","b"]` is
below `["a"]`. In `a`, both scores are excluded endpoints and `"a.b"`
is one literal key. `query-index` and `query-typed` use default options.
Use `parse-index` or `parse-typed` to enable [extended operators](search/parse-operators.md).

The [synthetic import comparison](../tests/typed_import_conformance.py)
checks per-field values and order for five documents across eight field
kinds. The [CLI tests](../tests/cli_tools.py) also cover duplicate keys
and rejection of a batch with a bad final row.

## Convert typed input

The following commands run without an index. Supply the same
[schema](fields/schema.md) for documents and queries. The examples insert a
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
required, zero-boost filter on a non-text field. `typed-range` returns an
indexed range clause. `typed-fast-range` takes the same request and returns
a [fast range clause](search/parse-operators.md#fast-ranges) for a typed index.
Omit `lower` or `upper` for an open end. Both
`include_lower` and `include_upper` default to true. Preserve 64-bit
integers when passing converted values between commands.
