# Nested query execution

Queries with nodes use the [general matcher](execution.md), including
for `top_k`, `count` and `visit_ids`. The [tree evaluator](../../tallyho/query/nodes.blood)
accepts up to 256 clauses and 1,024 nodes. Every clause must be a
`should` clause referenced by at least one leaf. Children precede their
parent and each non-root node has one parent. Separate leaves can name
the same clause.

The matcher excludes hidden rows and rows rejected by filters or
allowed IDs. Scoring stops below
`constant`, `not` and zero-boost nodes. A clause still needs its base
score if another leaf uses it in a scoring branch. Count and ID visits
need only membership.

## Single AND or OR

For a single AND or OR, a count of the matching clauses per row often
suffices. AND requires every clause. OR uses its `minimum`, including zero.
This shortcut applies when each clause appears once, in clause order,
with a leaf boost of 1. Each clause with a nonzero planned boost must
name a field or be `all`, `none`, `id` or `term_set`. These conditions
preserve the tree's floating-point addition order. The root boost applies
after the threshold check. If physical rows times clauses exceeds
16,777,216, the matcher falls back to hit lists and checks actual usage.

## Sparse ranking

When `search`, `search_cancellable` or `top_k` needs ranked hits, the
[sparse matcher](../../tallyho/search/sparse_nested.blood) can skip the per-row
match array on segments of at least 256 rows. It tries trees outside
the single-group shortcut that start with an exact
term in clause order. Other leaves can use single-word terms, prefixes,
fuzzy or regex expansions, `tag_contains` or `none`. Field variants and
JSON use the ordinary matcher.

The evaluator first runs the tree with empty hit lists. If it matches,
rows without hits matter and the ordinary matcher handles the segment.
Otherwise the sparse matcher checks filters at each hit. It accumulates
each field's first contribution in dictionary order, sorts the hit lists
and visits distinct row IDs in order. It evaluates every candidate,
including those outside the requested page.

The matcher tracks cumulative work across clauses: all physical postings,
including duplicates and filtered rows, plus eligible tag matches.
Two thresholds apply, each rounded down and capped at 16,777,216:

- Up to one posting per 16 physical rows, it sorts and deduplicates
  candidate IDs. A clause expanding to multiple lists must fit this budget.
- A clause resolving to one ordered list can bring the total to one
  posting per two rows. Above the sorting budget the matcher visits the
  union of candidate rows in order using a bitmap.

If a term clause would exceed its threshold, the matcher keeps completed
hit lists and the current dictionary expansion. It resumes with the
per-row accumulator at that clause. Rows reached only by earlier clauses
still participate in ranking.

A `tag_contains` scan checks each dictionary key once. If no key matches,
it skips the column. If every key matches, it visits just the rows that
have values. Otherwise a single-value column needs one ordinal lookup per
present row; a multi-value column stops at the first matching ordinal
in each row. A tag scan that crosses the sorting budget finishes once
and selects the bitmap. A later nonempty term expansion still checks its
own threshold against the cumulative total.

The general sparse path checks every clause before filling the heap.
`search_exhaustive` always uses the ordinary nested matcher.
`search_cancellable` checks for [cancellation](../results/collectors.md#cancel-a-search)
between clauses and during candidate evaluation, including after a switch
to the per-row accumulator.

## Several leaves, one posting list

An exact term and its fuzzy prefix can resolve to the same term in a
segment. The [shared-list collector](../../tallyho/search/shared_list.blood) scans
the list once when every nonempty expansion selects that one ordinal
and no `tag_contains` key matches. The same query can use different
plans on other segments.

This shortcut applies within sparse ranking to 2–8 clauses, at most
one exact tag, no allowed-ID list, and at most 16,777,216 physical rows
times clauses. A `tag_contains` dictionary with more than 256 keys
also rules it out. A tree that matches with no hits still uses the general
matcher. If the shortcut fails, the matcher reuses completed expansions
and reports errors in ordinary clause order.

The collector checks eligibility at each hit for lists covering at most
one row in 64. For denser lists it prepares filter masks first. It
evaluates the original tree with each leaf's boost and keeps the result
by field length for single occurrences shorter than 512 tokens. Decay,
numeric weights and tie-breaking still use each row's own values.
Ranking can begin during decoding. The collector finishes validating
the list before reporting a ranking error, so a damaged later frame
still takes precedence. An error or cancellation discards the page.

## Ordered hit lists

The ordinary matcher uses ordered hit lists, one per clause. For single-word terms,
prefixes, regexes and fuzzy queries, the matcher appends eligible rows
directly when one posting list matches. With several lists it marks one
bit per row and gathers only the marked rows after the scan. Each field
contributes once per matching row in dictionary order. The frequency
decoder supplies the checked field length for [BM25](scoring.md).
`tag_contains` already visits distinct rows in order.

Other clauses, including field-specific analyzer variants, use
`record_match` and a sequential pass to gather scores. A term set
contributes once across all fields. Filtering and final collection still
visit the segment's rows.

The segment budget counts up to 16,777,216 distinct (clause index, row)
pairs after filters, including in count queries. Repeated references to
one clause share its entry. Two separate clause indices consume separate
entries even if their text is identical. The matcher checks this budget
after each clause scan so a scan or scoring error takes precedence over
`Limit`.

## Evaluating the tree

Leaves read directly from a cursor per clause. The cursor stays on a
matching row until the evaluator reaches a later row, so repeated leaves
read the same membership and base score without a separate copy. Each
leaf still applies its own boost and scoring rules. Internal nodes combine
children in query order, preserving floating-point rounding. A `dismax`
node takes the maximum matching child score and adds each other matching
score multiplied by `tie_breaker` (0 through 1), then applies its boost.

Rows with no hits share one tree result per segment. For example,
`constant(not(fox))` with a constant boost of 4 gives every eligible row
without `fox` a base score of 4. An OR with `minimum: 0` can also match
without hits. Filtered rows stay excluded. Decay and ranking still run
per matching row when requested.

Explanations evaluate the same nodes for one document.
An overflowing branch can be rejected by an ancestor. The collector
checks the final score when ranking; an explanation can still report
overflow in a rejected branch.

## Reproduce the session search benchmark

Run the [native workload](../../bench/nested.blood) from the workspace:

```sh
blood build --release --opt 3 measure.main -o ./bench-th
./bench-th --nested 512 601
./bench-th --nested 32768 61
```

The arguments are document count (256–100,000) and warm repetitions
(1–10,000). Each invocation commits synthetic sessions to a temporary index,
opens it once and runs eight queries. The score combines a fivefold exact
boost, fuzzy prefixes joined with AND, a directory substring for one-word
inputs, and a 14-day recency half-life. The title, body and directory can
match independently. `src` matches every directory and `absent missing`
matches nothing.

The JSON report gives `open_ns` and a `search` and `exhaustive` result for
each input. Both include the exact total, ranked top 20, first call and
warm p50/p95/p99 in nanoseconds. Only the first `search` starts with a new
reader. The OS may have cached the files. Each call includes planning and
ranking. Parsing, generating data and checking results happen outside the
timer. The benchmark fails if the totals, IDs, order or scores disagree
across runs or matchers. It also checks `top_k` against the page.

### Effect of sparse ranking and tag scans

Two comparisons used Blood 0.0.19 on Linux x86-64, release builds at
`--opt 3`, pinned to one logical CPU. Each ran the earlier and updated
builds in A-B-B-A-A-B order, with fresh indexes per process and the warm
repetition counts above. The earlier build used ordered hit lists without
sparse ranking and checked tag spans row by row. The updated build adds
sparse ranking, continuation and the dictionary shortcuts described above.
For each build, the table gives the median of the three warm p50s in the
second comparison, in microseconds. The final column shows the reduction
in p50 across both comparisons at 32,768 documents.

| Input | Earlier, 512 | Updated, 512 | Earlier, 32,768 | Updated, 32,768 | Reduction |
|---|---:|---:|---:|---:|---:|
| `migration` | 11.36 | 7.65 | 370.4 | 130.3 | 64.8% |
| `absent missing` | 6.52 | 3.73 | 167.6 | 3.67 | 97.8–97.9% |
| `release` | 98.0 | 91.4 | 6,155 | 5,728 | 6.9–7.2% |
| `releas` | 79.9 | 73.9 | 4,948 | 4,562 | 7.8–8.4% |
| `src` | 67.6 | 64.0 | 3,089 | 3,054 | 0.6–1.1% |
| `app` | 67.4 | 64.0 | 4,116 | 3,952 | 4.0–4.6% |
| `migration release` | 104.9 | 99.2 | 5,284 | 5,058 | 4.3–5.4% |
| `migrat releas` | 37.2 | 36.5 | 2,067 | 2,047 | 1.0–2.1% |

Both builds returned identical serialized pages and totals. Treat small
differences as noise. The `exhaustive` mode in the current binary shares
the updated tag scans, so it isolates a different comparison. These times
measure the engine on a mapped index. They exclude process startup, session
discovery and rendering the picker.
