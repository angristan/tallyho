# Field suggestions and typo search

These native APIs borrow an open `Index`. Both use its snapshot, including
replacement rows and tombstones. They do not change `search`, the query parser,
the on-disk format, or the Tantivy compatibility modes.

```blood
let request = tallyho.SuggestQuery { field: "title", text: "sumemr Re", limit: 5 }
let options = tallyho.suggest(index, request)?
let page = tallyho.typo_search(index, request)?
```

With a live title `summer reading`, the proposed text is `summer Reading`.
Unchanged tokens, spaces and punctuation retain the user's spelling. A literal
prefix keeps its original case when completion is enabled and simple
lowercasing matches the analyzed prefix. Corrections use the indexed
spelling, which can be a stem or canonical synonym. Before returning a
proposal, `suggest` analyzes the complete text again. It omits text over
1,024 bytes and proposals that no longer yield the selected terms in
nonoverlapping spans. For example, the English analyzer maps `closings`
to `clos`, but submitting `clos` yields `clo`. A typo search can match the
original document even when that correction cannot be offered as text.
Use a simple text field for display-quality suggestions.

The CLI accepts the same request on stdin for both operations:

```sh
printf '%s\n' '{"field":"title","text":"sumemr Re","limit":5}' | th suggest "$idx"
printf '%s\n' '{"field":"title","text":"sumemr Re","limit":5}' | th typo-search "$idx"
```

For longer queries where some words may be missing, use
[spelling repair with BM25](relevance.md#typo-tolerant-bm25-for-natural-language-queries).

## Request and results

`SuggestQuery` and `Suggestion` derive `std.Json`. For example:

```json
{"field":"title","text":"sumemr Re","limit":5,"prefix":true,"max_edits":2,"allowed_ids":["a","b"]}
```

- `field` and `text` are required strings. Select one indexed text field.
  Typed schemas reject other selectors. A valid but absent untyped field has
  no matches. The field analyzer supplies normalized tokens and byte spans.
  Empty analysis yields no matches; overlapping or empty spans are invalid.
- `prefix` defaults to `true`. Only a token ending at the last input byte can
  be completed. A trailing separator closes it. There is no prediction of a
  new word after whitespace. Set `prefix: false` for whole-word correction.
- `max_edits` defaults to 2. Zero disables typos and still allows completion.
  Tokens of one or two Unicode scalars allow no edits; three through six allow
  one; longer tokens allow two. Each insertion, deletion, substitution or
  non-overlapping adjacent transposition costs one. A completion suffix is free.
  For scoring, count suffix scalars after the longest prefix that achieves
  the minimum edit distance.
- `allowed_ids` defaults to unrestricted. An empty list admits nothing.
  Both APIs apply this restriction to matches **and** document frequencies.
  For other access rules supply the authorized IDs yourself. There are no
  tag, range, JSON, or arbitrary query filters. Work limits and timing depend
  on the physical dictionary and postings, including hidden rows.
- `limit` defaults to 10. Zero returns no suggestions or hits; `typo_search`
  still reports the matching document count.

`suggest(index: Index, request: SuggestQuery) -> Vec<Suggestion> fails { Error }`
returns `text: str`, `score: f64`, `documents: u64` and `edits: u64` for each
distinct proposed string. The unchanged query can be the best suggestion.
Each document contributes the best correction for each earlier token and
every qualifying final term. `documents` counts these live supporting documents,
not occurrences. A bounded logarithmic support bonus favors spellings that
occur together. Ties sort by ascending text.

`typo_search(index: Index, request: SuggestQuery) -> Page fails { Error }`
returns `generation`, `total`, and ranked `hits`. Each analyzed token must
match in the same document field. Order and adjacency are unrestricted;
a posting can satisfy multiple tokens, including repeated words. Only the
best alternative per token contributes. Exact terms score above literal
completions, then one- and two-edit alternatives. Shorter suffixes, a shared
first scalar for corrections, and visible document frequency refine the score.
Search also uses a capped term-frequency bonus adjusted for field length.
Ties sort by ascending document ID. These scores are specific to these APIs;
do not mix them with BM25 scores.

## Cost and limits

Modern segments use the existing FST and banded edit-distance traversal.
Single-token suggestions on fully live, unrestricted segments read dictionary
frequencies directly. Otherwise posting readers count visible rows as needed;
multiword suggestions and searches intersect rows in sparse per-segment
state. No stored text, external model, or side index is required.

Requests over 1,024 bytes each for field or text, eight analyzed tokens,
256 bytes per analyzed token, 100 results, 65,536 allowed IDs or 4 MiB of
ID bytes fail with `Limit`. `max_edits > 2` is `Invalid`. Empty and over-256-byte
dictionary terms are excluded. The engine allows up to 1,024 segments,
16,384 physical term expansions across all tokens and segments, 4 million
posting visits and 128 MiB of posting data (including frequency passes),
262,144 candidate rows per segment, and 16,384 distinct proposals.
`typo_search` checks a 16 MiB budget for retained IDs before copying each
winner. Replacing a hit releases its ID budget. Reanalysis of distinct
proposals shares a token stream budget (262,144 token candidates and
16 MiB each of source, output, synonym and filter work).
Multiword rendering charges input bytes plus 256 bytes per token against
32 MiB for each supporting combination. Legacy v1 segments with more than
16,384 terms are rejected. These bounds limit materialization; FST traversal
time still depends on vocabulary and branching. Exceeding a budget fails
with `Limit` instead of returning an incomplete ranking. For very broad
prefixes, request more characters or reduce `max_edits`.
