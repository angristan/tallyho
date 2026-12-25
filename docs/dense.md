# Exact term searches

After [competitive planning](execution.md), a segment with every row live
can scan one positive posting list directly, even when the query omits the
field. For OR, each list must cover at least a quarter of the rows. This
path requires a named field, positive boosts and at most eight lists on
that field. These cutoffs bound scratch space and avoid scanning large gaps
on sparse unions. Top-k searches keep MaxScore pruning.

For one list, each posting contributes one hit. The collector uses the list's
document frequency as the total after checking every frame. For OR, it
processes 512 row IDs at a time, retaining one decoded frame per list.
The first posting for a row supplies its field length and BM25 norm.
A positive length marks membership even if the score rounds to zero.
Later postings check their last position against the same length and add
scores in query order. Each occupied slot contributes one hit to the total.

Both scans use the existing list CRC and frame checks. They use token
counts as position bounds only in formats 2 and 3. All segments share the
heap and the snapshot's live BM25 statistics. Once the heap fills, both
scans compare tied scores by stable ID. Only IDs that sort before the
worst retained ID reach the collector on a tie.
