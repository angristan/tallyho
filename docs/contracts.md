# Implementation contracts

Blood 0.0.19. All library modules use `namespace tallyho`. Shared types are
in `tallyho/types.blood`. Use `priv` for package helpers. The CLI is a
different package. Never expose a row or physical address to a caller.

```
codec.blood
  priv fn encode_postings(items: Vec<Posting>) -> Vec<u8> fails { Error }
  priv fn decode_postings(data: [u8], rows: u64) -> Vec<Posting> fails { Error }
lexicon.blood
  priv fn tokens(text: str) -> Vec<str>
  priv fn expand(terms: Vec<Term>, field: str, word: str, kind: str) -> Vec<u64>
builder.blood
  priv fn build_segment(batch: Batch, generation: u64) -> Segment fails { Error }
  priv fn stored_document(seg: Segment, row: u64) -> Document fails { Error }
storage.blood, index.blood
  priv fn postings(seg: Segment, term: u64) -> Vec<Posting> fails { Error }
  pub fn open_index(root: str) -> Index needs { std.sys.Fs } fails { Error }
  pub fn commit(root: str, batch: Batch) -> u64 needs { std.sys.Fs } fails { Error }
  pub fn compact(root: str) -> u64 needs { std.sys.Fs } fails { Error }
  pub fn get(index: Index, id: str) -> Document fails { Error }
  pub fn stats(index: Index) -> Stats
  pub fn empty() -> Index
  pub fn in_memory(batch: Batch) -> Index fails { Error }
parser.blood
  pub fn parse(text: str) -> Query fails { Error }
search.blood
  pub fn search(index: Index, query: Query) -> Page fails { Error }
```

Rows and positions are zero-based, strictly increasing. One posting per row
per term per field. `tokens` returns alphanumeric words, lowercase, retaining
duplicates. `expand` gets one normalized token; return indexes in the sorted
(field, word) dictionary. Empty field searches all fields. Kinds: `term`,
`prefix`, `fuzzy`, `fuzzy_prefix` (one Unicode scalar edit including adjacent
transpositions). The engine handles `phrase` itself via consecutive positions.
Clause `occur` values: `must`, `should`, `not`. `parse` supports `+required`,
`-excluded`, `field:value`, `"phrase here"`, `prefix*`, `typo~`, `typo~*`.
Multiple plain words are optional alternatives. A filter-only query matches
every live document satisfying every filter. Empty field names on documents
are illegal. Valid names match `[a-zA-Z_][a-zA-Z_0-9]*`. `valid_name` in the index
module checks that pattern. A name cannot refer to two types
within a document. Max stored bytes per document: 16 MiB. Max segment: 256 MiB.

A segment's data area contains every encoded posting list in dictionary
order followed by every stored document in row order. No gaps. All offsets
are byte offsets from the start of `Segment.data`. Every newly built row is
live. `build_segment` validates IDs, field names, per-document uniqueness and
the transaction, then writes both sections; the framing layer handles CRC,
metadata encoding and publication. `postings` validates the slice and df.
The query engine checks the last position against the row's field length.
Only phrase queries materialize positions. Other queries decode a contiguous
vector of (row, frequency, last position) per term.

CLI: `th commit ROOT`, `th search ROOT`, `th get ROOT ID`, `th stats ROOT`,
`th compact ROOT`, `th query ROOT 'text'`. `commit` reads one Batch JSON
value from stdin, `search` reads one Query. Writes emit `{"generation":N}`.
The other commands emit Page, Document or Stats JSON. No stdout on failure.
