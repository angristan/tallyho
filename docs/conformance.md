# Compare query results with Tantivy

Run [the optional comparator](../tests/conformance.py) with a release build
of `th` and the trusted Tantivy 0.26.2 Python binding from the
[benchmark environment](benchmark.md). Set `TANTIVY_PATH` to its
`site-packages` directory. The test needs no network or input files.

```sh
blood build --release --opt 3 th.main -o ./th
python3 -ISB tests/conformance.py ./th --binding "$TANTIVY_PATH"
```

Only the isolated worker adds the binding directory to `sys.path`.
`-ISB` keeps the adjacent `tests/tantivy.py` and user packages off the
import path. The worker builds an in-memory Tantivy index and runs
Tantivy queries directly. The parent uses `th commit`, `search`, `top`
and `aggregate` on a temporary index. Python is optional for Tallyho.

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

Each generation includes 35 [Tantivy slop](slop.md) searches: seven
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
- Each search enables `tantivy_norms` for [field lengths](scoring.md)
  and `tantivy_stats` for BM25 statistics. The latter counts all rows,
  field tokens and term document frequencies in segments with live rows,
  including deleted documents. It skips fully deleted segments. Only
  live documents can appear in the results.

The fixture uses simple lowercase ASCII body tokens. It does not compare
analyzer behavior, exhaustive phrase alignments, prefix expansion
limits, text-field existence without a Tantivy fast field, pagination,
date histograms, approximate metrics or storage formats. Use the
[benchmark](benchmark.md) for latency and memory measurements.
