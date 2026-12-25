# Fielded term transducer

The v2 transducer maps a field and a word to the word's zero-based index
in `Metadata.terms`. The builder requires strictly increasing `(field, word)`
pairs. Field names live in the metadata. An empty query field selects every
field, including any run whose name is empty.

## Wire format

The segment supplies the version, byte range and checksum. Empty dictionaries have a zero-length range. For nonempty dictionaries:

1. States appear in postorder. Each contains `2 * suffix_count + final`,
   the outgoing edge count, then pairs of Unicode scalar and target byte
   offset. All numbers use canonical unsigned LEB128. Offsets start at the
   first byte of the transducer. Labels strictly increase and targets precede
   their parent. `final` is 1 if the empty suffix is accepted, otherwise 0.
2. Each field has a directory entry of two little-endian u32 values: its
   first ordinal and its root offset. Entries follow field order. The next
   ordinal boundary is the next entry's first ordinal or `terms.len()`.
3. A little-endian u32 gives the directory entry count.

For each word the builder closes the suffix beyond its common prefix with
the next word in the same field. Children already have canonical offsets
when the builder interns a state by its encoded bytes. Equal suffix languages
therefore share one state, even across fields. Only the unfinished branches
stay on the construction stack.

## Lookup and integrity

A state's suffix count includes its final marker and the counts of all
children. Its first ordinal belongs to the final marker if present. To take
an edge, add that marker and the counts of earlier siblings to the current
ordinal. For example, `ax` and `bx` can share their `x` state: entering
through `b` adds one to the ordinal. A matched prefix returns the entire
half-open ordinal interval in one step.

Lookup reads the directory and walks selected roots directly in the byte
slice. At depth `d`, a one-edit match can consume `d-1`, `d` or `d+1`
query scalars. The walker tracks those possibilities, a zero-cost path and
an unfinished adjacent swap. It discards edges with no live continuation.
It saves a frame only when siblings remain, so a long unary path needs no
recursive calls. Each path into a shared state carries its own ordinal and
edit state. Results follow dictionary order.

The caller checks the range checksum. Lookup checks bounds, descending
offsets and rank budgets on visited paths. Full integrity verification uses
`validate_fst`: it rebuilds the canonical stream from metadata and compares
every byte, including skipped subtrees and the directory. This costs a build
and its temporary state table. Keep it off the per-query path.
