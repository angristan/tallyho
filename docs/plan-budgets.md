# Query planning limits

Each query plan allows **16 MiB of input**, **16 MiB of planned output**,
**8,192 field expansion attempts** and **16,777,216 units of analyzer
filter work**. Exceeding any limit returns
`Error.Limit`. In `filter_buckets`, `aggregate_tree`, `aggregate_tree_shard`
and [multi_collect](multi-collect.md), the base query and all selections
share these allowances on each index, even an empty one. This includes
each named filter and the predicate generated for `missing`. `other`
uses no additional plan.

Only configured compound and shingle filters spend the shared
`VariantBudget.filter_work` allowance:

- Each time the planner compiles a compound dictionary, it charges each
  entry's byte length plus one. During analysis, it also charges the byte
  length of every prefix it inspects.
- Each shingle window costs the byte length of its joined text, including
  spaces. For example, the overlapping windows `red fox` and `fox cub`
  cost 14 units in total.

Discarding a field alternative leaves the work already spent on it charged.

For ordinary clauses, including raw clauses and queries without a schema:

- Input counts the bytes of `text`, each supplied term and each string range
  endpoint, plus 24 bytes per term and 8 bytes per explicit position.
- Output counts the field name, retained words and string range endpoints
  in bytes, plus 24 bytes per word, 8 bytes per position and 4 bytes per
  Unicode scalar cached for fuzzy keyword matching. Sets count all supplied
  terms on input and distinct spellings on output.

For example, if a synonym replaces `x` with a 256-byte word, the phrase
`x x` costs 3 input bytes. With two positions and no field name it costs
576 output bytes: twice the sum of 256, 24 and 8.

[Field expansion](field-analysis.md) charges input for each attempted
field and output for each retained alternative. A discarded alternative
still costs one attempt. A named field and a clause planned once with
the default analyzer use no expansion attempts.

When all text fields inherit one analyzer, a single-token operand stays
unqualified even if some fields omit positions. A multi-token phrase in
that schema spends one attempt and one input copy per indexed text field
when it needs to exclude fields without positions. Analysis runs once;
only positional fields contribute words to the output budget.

[JSON predicates](typed-json-design.md) charge the encoded clause once
on input. Output includes the encoded path, exact value, range endpoints,
words and the scoring key for a [scored term](json-lexical.md), as
applicable. Add 24 bytes per word, 8 per position or ordering entry and
4 per cached scalar. A JSON base clause and an ordinary text filter
therefore draw from the same byte limits.

Planning has separate counters from [JSON execution](typed-json-design.md#limits),
tree filter declarations and [shard signatures](aggregation-tree.md#combining-shards).
[Reducing zero shards](aggregation-selections.md#validation-without-shards)
checks filter structure without building executable plans.
