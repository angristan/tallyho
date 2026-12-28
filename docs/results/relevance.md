# Explaining relevance

Use the same `Index` snapshot for search and explanation:

```blood
let page = search(index, query)?
for hit in page.hits {
    let details = explain(index, query, hit.id)?
    assert details.matched && details.score == hit.score
}
```

`explain` returns a JSON-serializable `Explanation`. A missing or deleted ID
raises `Error.Missing`. For a live document, `matched` describes membership
before pagination, even for a count-only query. Numeric sorting and tie breaks
affect rank independently of `score`.

- `generation` and `id` identify the snapshot and document.
- `passed_filters` reports whether the ID, tag and range filters accept the row.
- `clauses` follows query order. Each entry contains the original `clause`,
  planned `words`, its independent `matched` flag and its boosted `score`
  across matching fields. A matching prohibition scores zero and excludes
  the document. Zero-boost matches still count toward Boolean requirements.
- `nodes` follows query order, with the root last. Each entry includes the
  original `node`, its Boolean result and its score after the node boost.
  A failed branch or a `not` node scores zero. A clause can appear in
  several leaves, so use the root score for a tree.
- `base` is the accepted row's score before decay. `decay_factor` is the
  multiplier applied by search, or 1 when the timestamp is absent.
  `score = base * decay_factor`. Rejected rows have zero `base` and `score`;
  their individual clause and node results remain visible.

`explain` plans with offset 0 and limit 1, then looks up the live ID.
It collects snapshot statistics but evaluates scores only for that row.
Each clause runs independently of filters and earlier prohibitions. On
block lists, single-term scans seek to the target block after the mapped
list CRC check. Phrase matching and statistics can still read other rows.
Check access before exposing details about a filtered document.

## Zero and overflowing scores

A `not` node, a zero boost or a `constant` parent suppresses descendant
scores while preserving their matches. A constant match contributes its own
boost. A shared clause can still score through another leaf. Suppressed
scores are zero with `overflowed: false`.

A nonfinite clause or node contribution appears as `score: 0.0` with
`overflowed: true` so the explanation can be encoded as JSON. For example,
a leaf can overflow inside an `and` that fails. The failed parent scores
zero and a sibling can still win. A nonfinite final score for an accepted
row raises `Error.Invalid` in ranked search or when explaining that row.
Explaining another ID can succeed even if search fails. Counting skips
scores entirely.

Use `base` for the combined score. Flat queries add each field in search
order, so summing the displayed clause subtotals can round differently.

## Finding similar documents

```blood
let related = more_like_this(index, "seed", Similarity {
    fields: ["title", "body"], max_terms: 8
})?
let page = search(index, related)?
```

By default, `more_like_this` reads a live seed by ID and excludes that ID from the
results. To find matches for text outside the index, pass values in the
same format as `Document.text`:

```blood
let text: Vec<Field> = [Field { name: "title", value: "Oak forest" }]
let related = more_like_this_text(index, text, Similarity { min_df: 1 })?
let page = search(index, related)?
```

An external seed contributes nothing to document frequencies. Use `min_df: 1`
to include terms found in just one live document. Repeated values of a field
share term counts. Values in different fields count separately. A field or
term with no live postings contributes no clauses.

Both functions return a regular `Query` with one `should` clause per selected
field and term. Keep the sorted `allowed_ids` list when adjusting pagination
or adding filters. An empty seed or a seed with no qualifying terms produces
an empty list, so search returns zero hits. Regenerate the query when you
change snapshots.

`Similarity` accepts these JSON fields:

| Field | Default | Meaning |
| --- | --- | --- |
| `tantivy_mlt` | `false` | Use the Tantivy scoring and eligibility rules below |
| `fields` | `[]` | All text fields, or up to 64 field names |
| `max_terms` | 12 | Keep 1–256 clauses across all fields |
| `min_tf` | 1 | Minimum occurrences in the seed field |
| `min_df` | 2 | Minimum live documents with the term in that field, including an indexed seed |
| `max_df` | Maximum `u64` | Inclusive upper bound on the same count |
| `min_word_len` | 0 | Minimum Unicode scalar count in the analyzed term |
| `max_word_len` | Maximum `u64` | Inclusive upper bound on the same length |
| `exclude_terms` | `[]` | Exact indexed spellings to skip across all fields |
| `boost` | 1.0 | Finite, nonnegative multiplier on each selected clause's weight |

The analyzer groups spellings before counting. For example, if it maps
`Rabbits` to `rabbit`, use `exclude_terms: ["rabbit"]`. Each `raw_term`
clause keeps the indexed spelling, bypassing a second analysis.
By default, terms rank by `(1 + ln(tf)) * idf`, using the same live field IDF as BM25.
Ties sort by field name, then indexed spelling. Search applies ordinary BM25
with the selected weight multiplied by `boost`. Zero preserves matches and
gives them zero scores.

Zero `min_tf`, `min_df` or `max_terms`, reversed bounds, invalid field names,
empty exclusions and invalid boosts raise `Error.Invalid`. A missing seed ID
raises `Error.Missing`. `Error.Limit` covers the option caps above and:

- 262,144 external values and 64 distinct selected external fields.
- 256 KiB of selected field names and values combined, 1,024 bytes per field
  name and 65,536 bytes per analyzed term passing `min_tf`.
- 4,096 excluded terms totaling at most 256 KiB, each at most 65,536 bytes.
- 4,096 distinct analyzed field/term pairs before filtering.
- 65,536 candidate IDs totaling at most 4 MiB before JSON escaping.

These limits bound the seed and generated query. Computing live frequencies
and gathering IDs still requires reading postings from the index.

### Comparing similar documents with Tantivy

Pass `{"tantivy_mlt":true,"min_tf":1,"min_df":1}` to `similar` or as the
`options` object for `similar-text`. Set thresholds explicitly when comparing
engines. This switch keeps Tallyho's option defaults and changes both APIs:

- An indexed seed can match itself. Word lengths count UTF-8 bytes, so
  `café` passes a minimum of five.
- Selection uses `tf * idf`. The population is the number of live documents
  across all fields. The frequency counts physical rows in segments with
  at least one live document, including deleted rows. The `min_df` and
  `max_df` thresholds use this frequency.
- Divide each selected weight by the largest across all fields, then multiply
  by `boost`. Each matching term scores once per target field, with BM25
  length normalization using `tantivy_norms`. At scoring time both the
  population and the frequency use [physical rows](../search/scoring.md). Only live
  documents can match.

If a term's physical frequency exceeds the number of live documents,
Tantivy 0.26.2 can panic while selecting terms. Tallyho caps the frequency
at the live count for that IDF calculation. It preserves the original
frequency for the thresholds and for scoring.

Run the [optional comparison](../../tests/similarity_conformance.py) with the
[conformance environment](../testing/conformance.md):

```sh
python3 -ISB tests/similarity_conformance.py ./th --binding "$TANTIVY_PATH"
```

It compares IDs, totals and scores for 40 queries at each of three stages:
initial indexing, replacement with deletions and compaction. The reference
rebuilds from live documents for the last stage. Both seed APIs matched
on all 120 pages with a maximum absolute score difference below 0.000001.

The [native tests](../../tallyho/results/similarity_compat_tests.blood) compare scores
with Python Tantivy 0.26.2 on small text indexes, including sparse fields.
Scores can differ through rounding and analyzer choices. Tallyho keeps its
deterministic tie order and strict `max_terms` cap. With `max_query_terms=1`,
the binding sometimes retained two terms, even with unequal weights.

## Typo-tolerant BM25 for natural-language queries

Use `spelling_search` when a document matching only part of a question
should still rank. The result is a normal `Page` with an exact total.
To inspect or extend the generated `Query`, call `spelling_query` with
the same arguments and use `search` on the same snapshot.

```blood
let request = tallyho.SpellingQuery {
    field: "body", text: "How do birds maintain filght?", limit: 20
}
let page = tallyho.spelling_search(index, request)?
```

The field analyzer runs once. Each token contributes one optional raw
term unless it qualifies for correction and has live alternatives. Raw
clauses prevent a second round of stemming. Repeated terms retain their
weight. With no tokens the query matches nothing. There is no prefix
matching, query syntax, or requirement that all terms match.

- Keep every spelling already present in a live row of the field.
  For an unknown word, try distance one using [Unicode optimal string
  alignment](../search/term-matching.md#fuzzy-edit-distance), including adjacent swaps. `max_edits` defaults
  to 1. Set it to 0 for exact words or 2 to allow a second edit for
  analyzed words of at least eight scalars when distance one finds no
  live alternatives.
- Only simple tokenization enables correction. Both source and analyzed
  tokens must be alphabetic, at least four scalars and at most 256 bytes.
  The analyzed word may have at most 64 scalars. Skip words with uppercase
  letters after the initial or next to `_`, `-`, `/` or `@`. Alternatives
  must be alphabetic. These heuristics cannot identify every opaque ID.
  Use exact lookups for identifiers; even with edits disabled, an analyzer
  can split or normalize them.
- Use only the nearest nonempty radius. Order distinct spellings by
  descending live document frequency across segments, then ascending
  spelling. Keep up to `max_alternatives` (default 2, valid range 1–8).
  Split one unit of boost evenly among the selected raw BM25 clauses.
  Matching multiple alternatives adds their contributions. With no
  candidate, retain the original term. Ties in document scores use ID.

`limit` defaults to 10 and accepts 0–10,000. The API accepts up to 16 KiB
of input, a 1,024-byte field name, 1,024 segments and 256 analyzed tokens.
It reserves a clause for each token, assigning any spare slots in input
order up to the query limit of 256 clauses. Expansion allows 256 physical
dictionary matches per token per radius and 4,096 across the query,
including duplicates across segments. The query also allows 4,096
segment expansion calls, 262,144 dictionary entries for version 1 scans
and 4 million postings or 128 MiB of lists to check live frequencies in
partially deleted segments. Dictionary traversal can visit more keys
than it accepts. Exceeding a work budget returns `Error.Limit`. The API
does not silently substitute another ranking.

## Search quality on judged queries

Use the same normalized collection for every revision. Save the input, its
checksum, the source split and the rule used to convert source judgments to
grades. Include every query in the chosen evaluation split and the full
document collection. The benchmark cannot detect omissions upstream.

```sh
blood test --release tallyho/results/spelling_tests.blood bench/relevance*_tests.blood
blood build --release --opt 3 measure.main -o ./bench-th
./bench-th --relevance < collection.json > report.json
```

### Input

Supply one UTF-8 JSON object on stdin. All fields below are required.
Use `""` for a missing title. IDs are strings, including numeric identifiers.

```json
{
  "documents": [
    {"id":"a","title":"Flight","body":"Jet propulsion"},
    {"id":"b","title":"","body":"Ship propulsion"}
  ],
  "queries": [
    {"id":"1","text":"Flight?","judgments":[{"id":"a","grade":2},{"id":"b","grade":0}]}
  ]
}
```

- Provide 1–10,000 documents and 1–512 queries. IDs must be nonempty,
  unique within each list and at most 128 bytes.
- Each query must have at least one positive judgment. Each judgment
  must reference a distinct document within that query. Grades are
  integers from 0 to 255, higher meaning more relevant. Map any inverse
  scale or negative sentinel explicitly before running.
- The input limit is 32 MiB. Each query allows 4,096 bytes and must yield
  1–256 terms. The batch, in-memory index and report must fit in memory.
  Engine limits still apply. Invalid data, limits or a failed search fail
  the run (exit 1). Discard output on failure.

### Retrieval and perturbation

Tallyho indexes `title`, a newline and `body` together in one `body` field.
The default simple analyzer processes both the document and query. Query
punctuation follows tokenization rules; query-language operators have no
special meaning. Repetitions and stopwords remain. There is no stemming.

Each mode returns up to 100 results. The engine orders ties by document ID.
The first two use `tallyho.top_k` with one optional clause per analyzed term.

- `lexical`: exact terms with the default BM25 scoring.
- `fuzzy`: keep exact terms if present in the index or shorter than four
  bytes. For other terms, use a [one-edit fuzzy clause](../search/term-matching.md#fuzzy-edit-distance)
  including transpositions, with the default constant score and a limit
  of 128 matching dictionary entries. Exceeding the limit fails the run.
  This fallback misses typos that produce another indexed word.
- `typo_search`: pass all terms joined with spaces to `tallyho.typo_search`
  with `field: "body"`, `limit: 100`, `prefix: false` and default edit
  limits. This requires a match for every term. If the engine returns
  `Limit` (including queries longer than eight tokens) or zero hits, run
  exact BM25 on the same variant. Each query records `fallback` as
  `"limit"`, `"empty"` or `""` (no fallback). Other errors fail the run.
  Nonempty results stand as returned, even if fewer than 100 match.
  Check the fallback counts before interpreting the aggregate scores.
- `spelling`: send the same space-joined terms to `spelling_search` with
  the default one edit and two alternatives. Only `Limit` triggers an
  exact BM25 fallback, marked `"limit"`. Empty results count as misses.
  The benchmark supplies normalized tokens to both typo APIs, so these
  runs do not exercise original case or punctuation safeguards.

Each mode runs `clean` and `typo` on the same queries. For `typo`, select
the longest token in bytes with two adjacent, different lowercase ASCII
letters strictly inside it. Resolve ties by first occurrence and swap the
first eligible pair (`flight` → `filght`). Eligibility uses only the analyzed
query. A query with no eligible pair stays in both variants unchanged.
This measures one specific error pattern. It does not estimate the
frequency or mix of errors in user traffic.

### Output and verification

Stdout contains one JSON object. `documents` and `queries` are input
counts; `changed` counts queries whose tokens changed. Each element of
`runs` has `mode`, `variant`, `mean` and `queries`. For example, the
`lexical`/`clean` query record above is:

```json
{"id":"1","terms":["flight"],"relevant":1,"fallback":"",
 "ranking":{"metrics":{"ndcg10":1,"mrr10":1,"recall100":1},
            "hits":[{"id":"a","grade":2}]}}
```

Query records follow input order. `relevant` counts positive judgments.
`hits` lists document IDs and grades in rank order, starting at rank 1.
For an independent check, join IDs to the original judgments, treating
unjudged hits as zero. Use all judgments to compute the ideal and recall
denominator, including documents missing from the results.

- `ndcg10`: sum `grade / log2(rank + 1)` through rank 10, divided by
  the same sum for all judgments sorted by decreasing grade and cut at 10.
  Gain is linear.
- `mrr10`: reciprocal of the first positive rank through rank 10, or zero.
- `recall100`: positives through rank 100 divided by `relevant`.

`mean` contains the arithmetic mean of each metric over every query,
including empty rankings (all three metrics zero). Compare modes within
each variant and the change from clean to typo within each mode.

### Check two public collections

The optional `tests/ir.py` harness uses only the Python standard library.
Supply local archives and a release build. It checks SHA-256 before reading
members in memory. Blood builds the index, analyzes and perturbs queries,
searches and scores the hits. Python prints a summary after verifying the
report. Keep archives and full reports outside the checkout.

```sh
python3 tests/ir.py cranfield "$data/cran.tar.gz" --bench ./bench-th \
  --save "$scratch/cran.json"
python3 tests/ir.py scifact "$data/scifact.zip" --bench ./bench-th \
  --save "$scratch/scifact.json"
python3 tests/ir.py cranfield "$data/cran.tar.gz" --verify "$scratch/cran.json"
```

`--save` is optional and requires a new path. `native_seconds` measures
wall time from launching the child through reading stdout, including
JSON I/O. It excludes Python preparation and verification.

- [Cranfield](https://ir.dcs.gla.ac.uk/resources/test_collections/cran/):
  1,400 documents, 225 topics, 1,837 judgments, 1,612 positives.
  Use the `.I` document IDs, `.T` title and all `.W` sections, retaining
  repeated titles in the text and the two empty records. Number queries
  1–225 in file order because their `.I` tags have gaps. The relevance
  scale in `cranqrel.readme` runs from complete answers (1) to minimal
  interest (4); map 1–4 to 4–1. The readme leaves `-1` undefined. We
  assume the 225 such judgments identify unscored source documents and
  assign zero gain. These documents remain retrievable and consume ranks.
  The pinned `cran.tar.gz` is a plain tar despite its name. SHA-256:
  `8a1b4594aab4f49cf9227af4c1262c4c52c6a8969d019211736fd9c03963dea9`.
- [BEIR SciFact](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip):
  all 5,183 documents, with titles and text. Select the 300 queries in
  `qrels/test.tsv` in query file order. All 339 judgments have grade 1.
  SHA-256: `536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165`;
  MD5: `5f7d1de60b170fc8027bb7898e2efca1`.

The verifier checks both variants for each mode, including additional
modes. It checks topic coverage and order, consistent term lists across
modes, changed count, hit limits, document membership, duplicate IDs,
grades, positive counts and BM25 fallback rankings. It recomputes every
topic metric and macro-average from the source labels and returned order
with absolute tolerance `1e-10`. It does not independently reproduce
retrieval or determine which documents the engine should have returned.

### Measured quality

These [release-build results](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/scale/relevance.json) use both
pinned collections above, the [measured benchmark binary](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/scale.md#reproduce)
and the default settings. Each cell gives **clean / typo**. Every topic had an
eligible swap. The verifier checked all 4,200 rankings.

| Collection | Mode | nDCG@10 | MRR@10 | Recall@100 | BM25 fallbacks |
|---|---|---:|---:|---:|---:|
| Cranfield | lexical | .3437 / .3304 | .4959 / .4760 | .6959 / .6704 | — |
| Cranfield | fuzzy | .3437 / .3327 | .4958 / .4838 | .6959 / .6805 | — |
| Cranfield | typo_search | .3318 / .3210 | .4985 / .4763 | .6714 / .6503 | 217 / 218 |
| Cranfield | spelling | .3434 / .3442 | .4958 / .4960 | .6955 / .6953 | 0 / 0 |
| SciFact | lexical | .6634 / .6356 | .6309 / .6044 | .8826 / .8726 | — |
| SciFact | fuzzy | .6647 / .6446 | .6326 / .6103 | .8826 / .8842 | — |
| SciFact | typo_search | .6548 / .6317 | .6248 / .6032 | .8684 / .8584 | 285 / 285 |
| SciFact | spelling | .6654 / .6654 | .6349 / .6336 | .8826 / .8826 | 0 / 0 |

Of 225 Cranfield and 300 SciFact topics, 203 and 233 respectively exceed
the eight-token limit of `typo_search`. Its other fallbacks were empty
results. `spelling` completed all topics directly. Zero fallbacks does
not imply every typo was repaired. Correcting unknown words also changes
clean queries: clean Cranfield nDCG@10 dropped by 0.00036 from BM25.
These are aggregate observations for one perturbation rule.
