# Limiting dictionary expansion

Set `Clause.max_expansions` to reject a broad text clause with `Limit`.
For example, this query accepts `car` and `cat` in the same segment.
If `cart` also appears in that dictionary, the search fails.

```json
{"clauses":[{"kind":"prefix","field":"title","text":"ca","max_expansions":2}]}
```

In Blood, use `max_expansions: .Some(2)`. Omit the option (`.None`) to
keep the usual limits. Zero permits only expansions that find no terms.
A successful search retains all matches and their usual scores.

The budget starts over for each clause, field and segment. It counts
matching dictionary entries before checking positions, live rows, filters
or pagination. A term with many postings costs one entry. Deleted rows can
leave terms in the dictionary, and merging segments can change whether a
query fits.

- `prefix`, `fuzzy`, `fuzzy_prefix`, their `raw_` forms and `regex` count
  each matching term once. A one-word phrase prefix follows the prefix rule.
- `phrase_prefix` and `raw_phrase_prefix` with multiple words count only
  the final prefix in fields where the first word occurs. The existing
  ceiling of 1,024 suffixes still applies.
- `regex_phrase` shares the budget across all slots. Two `ca.*` slots
  matching two terms each cost four entries. An empty slot stops expansion
  in that segment. The [regex phrase limits](regex-phrase.md#expansion-limits)
  still apply, including the 1,024-entry ceiling.

Other clause kinds, including tag and JSON predicates, reject this option
with `Invalid`. For [parsed queries](query.md), set the option on the
resulting clauses.

Search, count and aggregation filters enforce the bound as they expand
each clause. A streaming visitor can receive IDs from earlier segments
before a later segment fails. Standalone snippets and passages validate
the option and highlight matching tokens in stored text without enforcing
a dictionary budget. Use `count` to check a query against the index.

The number of keys inspected, postings read and documents returned can
exceed this limit. For a `regex` such as `^car[0-9]+`, the reader can seek
directly to `car` in each field's dictionary, then apply the compiled
matcher to the candidate terms. It scans the field when the leading
literal is uncertain, including alternatives, flags and optional letters.
For example, `car?` can also match `ca`. Regex phrases retain their
separate work limits.
