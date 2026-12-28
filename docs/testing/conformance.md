# Compare query results with Tantivy

Run the optional [query comparator](../../tests/conformance.py) from the
project root. For all three guides, set `TANTIVY_PATH` to the trusted
`site-packages` directory containing the Tantivy 0.26.2 Python binding
from the [benchmark environment](../benchmarks/methods/search.md). Build `th` once and
reuse it for the individual drivers. Python is optional for Tallyho.

```sh
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the isolated worker adds the binding directory to `sys.path`.
`-ISB` keeps the adjacent `tests/tantivy.py` and user packages off the
import path. The worker queries Tantivy in memory. The parent runs
`th` on a temporary index with the same synthetic documents. The query
comparator uses `th commit`, `search`, `top` and `aggregate` and needs
no network or input files.

## Other comparisons

For the opt-in behaviors, see [Boolean parsing and wildcard scoring](../search/boolean-compatibility.md),
[aggregation filters and empty metrics](../aggregation/compatibility.md),
[mapped IP fields](../fields/schema.md#ipv4-and-ipv6-compatibility) and [JSON projection options](../fields/json-compatibility.md).
The [native Rust JSON phrase test](../fields/json-compatibility.md#positive-phrase-slop)
checks slop that the reference Python parser drops.
For search after replacements, deletions and compaction, the
[native ranking check](../../tests/native-tantivy/README.md#check-every-matching-score)
compares every matching ID and score. The
[0.15 audit](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-015.md#complete-rankings) traces a pair
of hits whose order changes with scorer traversal and isolates the
effect of token totals on compacted tickets. The
[0.14 audit](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/parity-014.md#complete-rankings) measures the
effect of single-precision IDF rounding and the remaining differences
in addition order and token counts. The [0.12 comparison](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-012.md#where-tantivy-rankings-differ)
isolates arithmetic, field statistics and tied cutoffs. The
[0.11 results](https://github.com/angristan/tallyho/blob/79c36b69fab23940203d404da1a4b03eee1b3f93/docs/benchmarks/performance-011.md#ranking-and-score-checks)
give the double-precision baseline.

Choose a comparison:

- [Query fixtures](#fixtures) and [report](#read-the-report), [facet paths](#facet-paths)
  and [text record options](#text-record-options).
- [Analyzers](../analysis/analyzer-compatibility.md), [field overrides](#compare-field-analyzers-with-tantivy)
  and [repeated text](#compare-repeated-text-fields-with-tantivy).
- [Similar documents](../results/relevance.md#comparing-similar-documents-with-tantivy)
  from an indexed seed or supplied text.
- [Ranked prefixes and batched fast fields](../results/inspect.md#compatibility-with-tantivy-py-0262)
  before and after updates, deletions and compaction.
- [Typed fields](#compare-typed-fields-with-tantivy), [exact typed BM25](../search/scoring.md#bm25-for-exact-typed-terms),
  [numeric weighting](../search/scoring.md#weight-scores-by-a-numeric-field) and [fast ranges](#compare-fast-only-ranges-with-tantivy).
- [JSON paths](json-conformance.md) and [JSON scoring](json-conformance.md#compare-json-string-scores-with-tantivy).
- [Aggregations](aggregation-conformance.md), [metrics](aggregation-conformance.md#compare-metrics-with-tantivy),
  [composite bucket pages](../aggregation/composite.md),
  [pages per bucket](aggregation-conformance.md#compare-top_hits-pages-with-tantivy) and
  [pages with sibling metrics](aggregation-conformance.md#check-paginated-hits-and-sibling-metrics-together).

## Fixtures

Both engines run 107 searches and five aggregations after each of three
commits. The 336 comparisons include the original 309 and nine additional
searches per generation. Tantivy uses raw ID terms and deletes each
previous version before adding its replacement.

1. Index 50 documents with repeated and reversed words, spelling variants,
   a long field, missing values, multiple tags and signed integers. Five
   documents have a `title` alongside `body`.
2. Replace `d-1` and `d-3` without titles, delete `d-10` and `D-1`, and
   request deletion of an absent ID. This leaves 48 live documents.
3. Replace `d-1` again, delete `d-3` and add `missing-body` without any
   text. All rows from the second segment are now obsolete. There are
   still 48 live documents.

The cases cover Boolean occurrence and minimum match counts, boosts,
disjunction max, constant scores, phrases and phrase prefixes with
adjacent or explicitly spaced positions, prefixes,
regexes, fuzzy terms and fuzzy prefixes at distances 0–2 with swaps
enabled and disabled, and a literal fuzzy prefix containing punctuation.
They also cover all, none, field existence, exact IDs, term sets,
numeric and keyword ranges, a zero-boost range filter, an intersection
of typed predicates and a constant score over their union.
Tantivy parses keyword ranges on the raw `team` field because its Python
range constructor accepts only numeric, date and IP fields. The prefix
reference uses a whole-term regex. The ID and exact keyword references
wrap raw terms in a constant score.

Each generation includes 35 [Tantivy slop](../search/phrases.md#tantivy-phrase-slop) searches: seven
phrase and offset combinations at slops 1, 2, 3, 5 and 255. They exercise
repeated terms, gaps and reordering. A separate ordered phrase case uses
slop 1 without `tantivy_slop`.

The nine additional searches cover:

- Two unqualified phrase prefixes, compared with a Tantivy Boolean union
  over `body` and `title`. A phrase must fit inside one field. Both fields
  can contribute to the score.
- A term set in each field, requiring either one or both fields to match.
  Duplicate entries contribute no extra score.
- Separate exact matches for `Amber` and `amber` in the raw `team` field.
- Nested disjunction max with different tie breakers for the inner
  and outer queries.
- A scored `red` term with a required zero-score term set and an excluded
  team, then the same query wrapped in a constant score.

Aggregations use the `red` matches with a Tallyho page limit of one.
The comparator checks all populated terms, histogram and range bucket
counts, basic statistics, and population and sample variance and standard
deviation. It compares bucket keys independently of output order and
omits empty histogram buckets.

## Read the report

Standard output contains one JSON object. A failed comparison adds an
`error` to the case, prints a diagnostic to standard error and makes the
test exit nonzero. A build, worker or commit failure stops the run.

- Each search must return every matching ID exactly once, with the correct
  total and finite descending scores. Tallyho's `top` and `search` must
  agree on the entire ranked list.
- `strict_pairs` counts pairs with distinct scores in both engines.
  `inversions` counts opposite orders among those pairs. `tied_pairs`
  counts pairs tied in either engine; `tied_in_one` counts those tied in
  exactly one. Pair counts use exact score comparisons. Any strict
  reversal fails the case. Differences in ties are diagnostic.
- `max_abs_delta` compares scores by ID. `check_scores` requires agreement
  within relative tolerance `2e-5` or absolute tolerance `1e-6` for
  every search in all three generations, including phrase prefixes.
  The tolerance allows for Tantivy's single-precision scores.
- Each search enables `tantivy_norms` for [field lengths](../search/scoring.md)
  and `tantivy_stats` for BM25 statistics. The latter counts all rows,
  field tokens and term document frequencies in segments with live rows,
  including deleted documents. It skips fully deleted segments. Only
  live documents can appear in the results.

The fixture uses simple lowercase ASCII body tokens. It does not compare
analyzer behavior, exhaustive phrase alignments, prefix expansion
limits, text-field existence without a Tantivy fast field, pagination,
date histograms, approximate metrics or storage formats. Use the
[benchmark](../benchmarks/methods/search.md) for latency and memory measurements.

## Facet paths

```sh
python3 -ISB tests/facet_conformance.py ./th --binding "$TANTIVY_PATH"
```

The [facet comparator](../../tests/facet_conformance.py) starts with
literal component lists. It builds Tantivy facets with `Facet.from_encoded`
and NUL separators and feeds [canonical paths](../aggregation/facets.md#literal-components)
to Tallyho. Across indexing, replacement and deletion, then compaction,
it checks 27 roots in two ways: `facet-filter` and a parsed prefix. For
each, it compares IDs and totals with a Tantivy facet term query. It also
compares full-path `terms` counts by key. The Python binding lacks a
facet collector, so immediate-child counts come from separate term
queries. The test orders children by Tallyho's count and key rules.

## Text record options

Run the [separate comparison](../../tests/record_options_conformance.py)
with the same binary and binding:

```sh
python3 -ISB tests/record_options_conformance.py ./th --binding "$TANTIVY_PATH"
```

It tests all three [posting modes](../fields/text-options.md) with fieldnorms on
and off, plus a field with both settings omitted. It compares live IDs,
totals and scores after indexing, deletion and compaction. The reference
rebuilds from surviving documents for the last comparison. Tallyho enables
both `tantivy_stats` and `tantivy_norms`. A named field lacking positions
must reject a multi-token phrase at `parse-index` for parsed input or
`search` for a direct clause (`Invalid`).

The comparison checks that Tantivy 0.26.2 rejects `"be"*` because the
tokenizer produces fewer than two terms. Tallyho accepts it as a prefix.
The comparator checks IDs and scores for this spelling and the direct
one-token phrase prefixes against Tantivy's direct `phrase_prefix_query`.
Each matching field contributes its boost once, even when both `bee`
and `bear` match.

To compare strict acceptance, lenient warning counts and recovered hits
with `tantivy_phrase_prefix: true`, run the following command. Cases include
empty phrases, stopwords, raw text and mixed field analyzers.

```sh
python3 -ISB tests/parse_prefix_conformance.py ./th --binding "$TANTIVY_PATH"
```

For ordinary regex phrases the comparator enables
[`tantivy_regex_phrase`](../search/scoring.md#other-contributions) and checks
Tantivy's own scores, including repeated slots, explicit offsets and a
boosted query. It checks Tallyho's explanations against search scores
for regex phrases and parsed one-token prefixes. These regex cases use
zero slop.

For positive [regex phrase slop](../search/phrases.md#tantivy-slop), run:

```sh
python3 -ISB tests/regex_slop_conformance.py ./th --binding "$TANTIVY_PATH"
```

The comparator checks single-segment hit sets and scores against Tantivy
0.26.2's `regex_phrase_query`. It recovers frequencies from Tallyho scores
on short fields with exact norms and compares them to Tantivy explanations.
Fixtures cover slot ordering, repeated patterns, explicit offsets, transpositions
and repeated field values.

## Text field comparisons

The [mixed analyzer](../../tests/field_conformance.py) and
[repeated text](../../tests/repeated_conformance.py) drivers use temporary
typed indexes. Both compare live IDs and BM25 scores by ID after the
first commit, after replacements and a deletion, and after compaction.
For compaction they rebuild Tantivy from live rows. Both enable
`tantivy_stats` and `tantivy_norms` and use the [query report](#read-the-report)
score tolerances.

### Compare field analyzers with Tantivy

```sh
python3 -ISB tests/field_conformance.py ./th --binding "$TANTIVY_PATH"
```

The [mixed analyzer](../analysis/field-analysis.md) suite passed 58 queries per
generation (174 comparisons), covering terms, phrases, empty raw tokens
and required clauses. It also checks totals and inserts a document in
the second generation. All three `Text` fields accept repeated strings.

| Field | Analysis | Query phrase `Red the Fox` |
| --- | --- | --- |
| `title` | Inherits the simple index default | `red`, `the`, `fox` at 0, 1, 2 |
| `body` | Simple with stopword `the` | `red`, `fox` at 0, 2 |
| `code` | Case-sensitive raw, including empty strings | One term `Red the Fox` |

The worker derives query tokens and offsets for these space-separated
ASCII fixtures and runs Tantivy term or phrase queries per field.
`raw_term` and `raw_phrase` bypass analysis. For an unqualified clause,
the worker skips fields that emit no tokens, takes the union of matching
IDs and sums each ID's BM25 scores in field-name order. For example,
`the` can match `code` and `title`. A document that matches `Red` in
several fields still needs `the` to satisfy a second required clause.

### Compare repeated Text fields with Tantivy

```sh
python3 -ISB tests/repeated_conformance.py ./th --binding "$TANTIVY_PATH"
```

Each index retains source and declares `body` and `title` as `Text` with
`multiple: true`. Each value gets its own field entry, including duplicates.

#### Contract

Alongside IDs and scores, check stored order and term and phrase
membership. Enable `tantivy_slop` for positive slop.

Run default simple analysis, simple analysis with stopword `the`, and raw
analysis of nonempty values. Each field has its own cursor. With the stopword
filter, `["a","b"]` puts the terms two positions apart, `["a","","b"]` and
`["a","the the","b"]` put them three apart, and `["a","the the b"]` puts
them four apart. All four have length two.

The binding exposes relative distances through phrase queries. The driver
checks fixed and fixture-derived offsets with `raw_phrase`. It also checks
Tallyho term vectors and postings against a small position model for these
ASCII fixtures, following Tantivy's [indexing cursor](https://github.com/quickwit-oss/tantivy/blob/72d1ef9a6468aa68bbc69dcc80cdf60aaf64364d/src/postings/postings_writer.rs#L134-L159).

## Compare typed fields with Tantivy

```sh
python3 -ISB tests/typed_conformance.py ./th --binding "$TANTIVY_PATH"
```

The [typed driver](../../tests/typed_conformance.py) runs offline, prints a
summary after each commit and exits nonzero on the first mismatch.

The first commit creates 11 documents with missing fields, repeated values
and unsorted lists. The second replaces three documents, deletes one and
attempts to delete an absent ID. Ten documents remain.

### Shared checks

- Compare live IDs and stored values after both commits. Check `get-typed`
  with source retention and `fast-values` against the stored sequences.
  [Fast keywords](../fields/fast-fields.md) keep only the first occurrence of each
  value. Byte strings and canonical IPv6 addresses repeat the first value
  after a different second value. Both stored sequences retain all three.
- Check `fast-stats` against those sequences. Each field has 24 occurrences
  after the first commit and 21 after the second. Tantivy's IP `value_count`
  agrees. IP `terms` counts each document once per address in both engines.
- For bytes, Tantivy 0.26.2 returns zero for `value_count` and no `terms`
  buckets in this fixture. The test checks those results separately and
  derives Tallyho's expected byte counts and terms from stored values.
- Compare inclusive range hits for signed and unsigned integers, floats and
  whole-second UTC dates. The binding rejects Boolean ranges, so compare a
  Boolean term with an inclusive `true` to `true` range.
- Compare exact terms and document counts for raw keywords and all three
  numeric types. Integer terms and ranges include both ends of each 64-bit
  domain. Compare count, sum, mean and extrema including repeated values.
  The `Blue` filter excludes the extreme integer rows from arithmetic to
  avoid rounding in floating-point metrics.
- Compare occupied float histogram bins directly for rows tagged `unique`.
  Each such row has two values in different bins. The interval is 1 and
  the offset is 0.25. Tantivy also emits empty bins.

### Matching Tantivy 0.26.2 on repeated values

The test compares both opt-in settings directly with Tantivy and checks
the defaults independently against the generated values.

- **Sort:** Use [`search-sorted`](../results/sorted.md) with `mode: "first"` to match
  Tantivy's `order_by_field` for raw keywords, signed integers, unsigned integers and floats
  in both directions. The default uses the minimum ascending and maximum
  descending. Both engines must return every live ID once and place missing
  values last. The test compares key sequences so tied IDs may differ in order.
- **Histogram:** Set [`count_values: true`](../aggregation/histograms.md#standalone-numeric-buckets) to match
  Tantivy's counts across all rows, including duplicates. By default
  Tallyho counts each document once per bin. The
  totals were 20 versus 16 after the first commit and 17 versus 14 after
  the second. The test checks each occupied bin and its count.

## Compare fast-only ranges with Tantivy

The [fast range driver](../../tests/fast_range_conformance.py) checks 78 ranges
against expected IDs. The binding matched fast-only I64, U64, F64, Date
and IP ranges. Supply `th` to compare Tallyho as well.

```sh
python3 -ISB tests/fast_range_conformance.py --binding "$TANTIVY_PATH"
python3 -ISB tests/fast_range_conformance.py ./th --binding "$TANTIVY_PATH"
```

The worker uses `use_inverted_index=False`. The optional comparison runs `th commit-typed`
and `th search` on a temporary index. Both engines use `fast=true`,
`indexed=false` and `stored=false` for the fields under test. Tantivy
stores a separate ID for identifying hits.

### What the comparison checks

Each of six fields (including separate IPv4 and IPv6 fields) has five
single-value documents, two multivalued documents and one missing value.
For an ordered set of values A through E, the multivalued rows contain
`[E, C, C, A]` and `[E, A]`. An exact C query matches the first row once
and skips the second. A range spanning A through E skips the missing row.

The 13 cases per field cover all four endpoint combinations for B to D,
one-sided ranges including or excluding C, exact A, C and E, `(C, C]`
and `[A, E]`. The comparator checks total hits and sorted IDs. Scores and
hit order are outside its scope.

The comparator builds raw clauses directly. For application input, use
[`typed_fast_range`](../search/parse-operators.md#fast-ranges), `th typed-fast-range`
or [`FAST_RANGE`](../search/parse-operators.md). The [CLI tests](../../tests/cli_tools.py)
compare the converter and parser on fast-only I64 and IP fields.
[Native tests](../../tallyho/fields/fast_predicates_tests.blood) also check invalid bounds,
boosts and visibility across pending writes and compaction.

The raw `fast_number_range` clause takes `low` and `high` as signed keys.
I64 and epoch milliseconds pass through unchanged. U64 subtracts 2⁶³;
F64 uses the bits of the absolute value, negated for negative inputs.
`fast_tag_range` takes `lower` and `upper` as the IP version digit followed
by lowercase hex octets. These follow [Tallyho's schema encoding](../../tallyho/fields/schema.blood).
The test omits the unbounded key and passes both inclusion flags explicitly.

### Binding-only observations

These checks pin behavior observed with the Python binding, version 0.26.2,
index format v7. They run even when `th` is omitted.

- **Validation.** `FieldType.Boolean` raised `ValueError` for `[false, true]`.
  On I64 the binding also rejected two absent bounds and an exclusive flag
  on an absent bound. Reversing the fixture endpoints returned no hits on
  all six fields.
- **Signed zero.** Exact `-0.0` and `+0.0` queries each matched only the
  corresponding sign. Tallyho gives both zeros the same key.
- **Dates.** In a fixture with epoch offsets `[-1000, -1, 0, 1, 999, 1000]`
  milliseconds, an exact epoch query matched `-1`, `0`, `1` and `999`.
  An exact `+1 ms` query matched nothing. The comparison uses whole seconds;
  Tallyho's date keys retain milliseconds.
- **Mixed IP families.** An exact `0.0.0.0` query matched both `0.0.0.0`
  and `::ffff:0:0`. An inclusive upper bound of `0.0.0.0` also matched
  `::1`. The fixture uses Tallyho's `Ip` type, which puts IPv4 first
  and keeps mapped IPv6 addresses distinct. For shared keys, use
  [`IpMapped`](../fields/schema.md#ipv4-and-ipv6-compatibility).
- **Outside the domain.** On IPv6, a strict lower bound at the largest
  address or a strict upper bound at `::` returned **all seven documents
  with an IPv6 value**. Both queries skipped missing values. The equivalent
  probes beyond the fixture extrema returned no hits on the other five
  fields, including I64 and U64 at their full-width limits.
