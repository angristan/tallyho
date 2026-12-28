# Compare registered JSON fields with Tantivy

Follow the [shared setup](conformance.md) with Python 3.14 and the
[official signed Nix package for Tantivy 0.26.2](../benchmarks/methods/search.md).
Use the [path driver](../../tests/json_conformance.py) for membership and
the [score driver](../../tests/json_score_conformance.py) for ranking.

```sh
python3 -ISB tests/json_conformance.py ./th --binding "$TANTIVY_PATH"
```

The parent writes the synthetic rows to a temporary format 10 index
with `commit-typed`. It compares totals and sorted document IDs after the
initial commit, after a replacement, insertion and deletion, and after
`compact`. The worker rebuilds the last snapshot from live rows. Scores
and result order are outside the comparison.

## Shared queries

Each case pairs Tantivy syntax with a `th query-typed` expression.
For example, `meta.items.name:red` searches `meta:["items","name"]@text:"red"`,
while `meta.items\.name:red` searches the single key `meta:["items.name"]@text:"red"`.
The phrase `"red fox"` occurs in one string on one row and across two
array elements on another. An integer range over `[1, 9]` checks that
one element must satisfy both bounds of `[2 TO 7]`. The 18 shared queries
per generation include four [mixed numeric ranges](../fields/json-fields.md#search-across-json-number-types):
`meta:["x"]@number:[1 TO 10]` and `meta:["x"]@number:{1 TO 2}` both
match `1.5`. The other two cover a negative number and an array of objects.

The suite also checks Boolean values, signed integers, floats, Boolean
groups and filters on ordinary `title` and `team` fields. The `raw` JSON
field uses a case-sensitive raw tokenizer for whole strings. `2024-02-29`
is a literal string; the suite makes no claims about date parsing.

## Differences checked separately

- **Numeric ranges.** Tantivy's `meta.x:[1 TO 10]` matches `1.5`.
  In `th`, `meta:["x"]@i64:[1 TO 10]` excludes it and
  `meta:["x"]@f64:[1 TO 10]` includes it.
- **Path existence.** Tantivy 0.26.2 rejects `meta.x:*` with
  `Unsupported query: Range query need to target a specific field.`
  In `th`, `meta:["x"]@exists` matches `1.5`, `null` and `[]` and
  skips rows without `x`.

## Compare JSON string scores with Tantivy

```sh
python3 -ISB tests/json_score_conformance.py ./th --binding "$TANTIVY_PATH"
```

The worker checks Tantivy scores against hand-counted frequencies.
The parent sends queries like this to `th search`:

```json
{"tantivy_stats":true,"clauses":[{"field":"meta","kind":"json","json":{"ScoredPhrase":{"keys":["a"],"text":"red blue"}}}]}
```

At each of four generations the driver compares six term queries
(`Term` and `ScoredTerm`) and 14 exact phrase queries (`Text` and
`ScoredPhrase`). Each pair must return the same IDs and total as Tantivy.
`Term` and `Text` must score every hit `1`. The scored predicates must
preserve rank, allowing ties in either order, and match each score within
[the query tolerances](conformance.md#read-the-report). The driver also
checks every scored phrase hit and selected term hits against `th explain`.
The reference worker returned 18, 32, 28 and 28 scores across the 20
cases in successive generations. To check just those reference results,
run `python3 -ISB tests/json_score_conformance.py --worker "$TANTIVY_PATH"`.

### Positive slop and value boundaries

The Tantivy Python 0.26.2 binding did not expose a direct phrase query
with slop for a JSON path. In a separate check, parsing
`meta.a:"red fox"~2` ignored the slop. The same happened with `~1`,
`~5` and `~255`. `Query.phrase_query` rejected `meta.a` as an unknown
field and rejected dictionary terms such as `{"a":"red"}` on `meta`.
The driver covers eight adjacent and six gapped phrases at zero slop.

The driver uses the parser to supply gaps. With the default JSON
analyzer, parse this query in the worker's Tantivy index:

```python
query = index.parse_query('meta.p:"red ' + 'x' * 50 + ' blue"')
```

Tantivy drops the 50-character token but keeps offsets `[0, 2]` at slop
zero. The query matched `{"p":"red x blue"}`, `{"p":["red","blue"]}`
and two `meta` roots `{"p":"red"}` and `{"p":"blue"}` in one document.
Changing the path to `meta.items.p` also matched
`{"items":[{"p":"red"},{"p":"blue"}]}`. The driver sends the surviving
words, explicit offsets and
[`tantivy_json_positions`](../fields/json-lexical.md#positions-across-strings) to Tallyho:

```json
{"tantivy_stats":true,"clauses":[{"field":"meta","kind":"json","positions":[0,2],"tantivy_json_positions":true,"json":{"ScoredPhrase":{"keys":["p"],"text":"red blue"}}}]}
```

For `["red","blue","red","blue"]` the driver checks two starts at
`[0,2]` and one at `[0,6]`. An intervening empty string shifts the second
word to offset 3; intervening numbers, Booleans and nulls leave it at 2.
In separate probes a dropped trailing 50-character token in the first
string left the distance at 2, while a dropped leading token in the
second string increased it to 3. These checks use the default Tantivy
analyzer. Duplicate keys are covered locally only.

For positive [Tantivy slop](../search/phrases.md#tantivy-phrase-slop), the [reference index](../../tests/conformance.py)
uses compatible ordinary text cases. The [local JSON tests](../../tallyho/json/json_positions_tests.blood)
compare single-string frequencies with Tallyho's ordinary text matcher,
with and without cached JSON postings. The [JSON compatibility driver](../fields/json-compatibility.md#positive-phrase-slop)
also compares JSON hits with a repeated Tantivy text field. The independent
[native Rust probe](../../tests/native-tantivy/src/bin/json-slop.rs) exercises
JSON phrase scores and frequencies directly, with slop from 0 to 5.
By default Tallyho keeps each JSON string separate, even at maximum
slop and across duplicate keys or repeated roots.

### What affects the score

With Tantivy 0.26.2's default JSON field, the observed BM25 document
length is `1`. Term frequency counts matching tokens at the requested
path, including repeats across array elements and JSON roots. Document
frequency counts each matching document once at that path.

For an exact phrase, the worker sums the inverse document frequencies of
the words at the requested path, including repeated words. Frequency in
the document counts matching phrase starts, including overlaps: `red red`
occurs twice in `red red red`. At adjacent offsets,
`["red", "red blue", "RED"]` matches `red blue` once and
never matches `red red` or `blue red`.

Average length uses the whole field. Each indexed string token, number
and Boolean contributes one; nulls contribute zero. Documents missing
`meta` still count in the denominator. The first two commits give averages
of `20/7` and `50/17`. The second commit replaces an empty row. The third
deletes one row from each segment. Both segments remain partially live,
so the deleted rows still contribute to statistics even though their hits
disappear. For example, `a:"red red"` loses one hit and the surviving
hit keeps its score. For the fourth generation the worker rebuilds from
live rows to model `th compact` and checks the new average of `40/14`.
