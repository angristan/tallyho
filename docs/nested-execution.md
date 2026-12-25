# Nested query execution

The [general matcher](collectors.md) scans each clause once per segment.
For a single AND or OR, a count of the matching clauses per row often
suffices. AND requires every clause. OR uses its `minimum`, including zero.
This shortcut applies when each clause appears once, in clause order,
with an unboosted leaf and at most one scoring field. Those conditions
preserve the tree's floating-point addition order. The root boost applies
after the threshold check. The shortcut also requires the maximum possible
number of matches to fit the segment budget.

Other trees use ordered hit lists, one per clause. An exact term in one
field already visits rows in order. The matcher copies eligible hits
directly into its list. A prefix, term set or multi-field query can visit
the same row repeatedly. For these clauses `record_match` adds field
scores in scan order, suppressing duplicates within a field. A sequential
pass gathers the completed scores in row order. The matcher still visits
the segment's rows for filtering and collection.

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
children in query order, preserving floating-point rounding.

Rows with no hits share one tree result per segment. For example,
`constant(not(fox))` with a constant boost of 4 gives every eligible row
without `fox` a base score of 4. An OR with `minimum: 0` can also match
without hits. Filtered rows stay excluded. Decay and ranking still run
per matching row when requested.

Explanations evaluate the same nodes for one document.
An overflowing branch can be rejected by an ancestor. The collector
checks the final score when ranking; an explanation can still report
overflow in a rejected branch.
