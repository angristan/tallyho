# Term matching

Choose a [wildcard](#wildcard-queries) for a spelling pattern or
[fuzzy matching](#fuzzy-edit-distance) for an edit allowance. For
[keywords and facet paths](#keywords-and-facet-paths), the field kind
determines whether a prefix covers characters or whole path components.
Use [expansion limits](#limiting-dictionary-expansion) to reject text
queries that match too many dictionary entries.

## Wildcard queries

Use a wildcard to match a whole indexed term or keyword value. In query text,
use [extended operators](parse-operators.md), as in `title:WILDCARD("caf?")`.
Each helper below returns a `Clause` for a [structured query](syntax.md).

```blood
let title = tallyho.wildcard("title", "caf?")?
let tag = tallyho.typed_wildcard(schema, "tag", r"release\**")?
let city = tallyho.typed_json_wildcard(schema, "meta", ["address", "city"], "par*")?
```

- `wildcard` searches a text field. Pass `""` as the field to search across
  text fields. A named field must be a valid identifier of at most 1,024 bytes.
- `typed_wildcard` requires an indexed `Text` or `Keyword` field. Keywords
  keep their full spelling, including spaces and punctuation. The example
  matches values beginning with the literal `release*`.
- `typed_json_wildcard` requires an indexed `Json` field and a nonempty
  path of decoded keys. Each string token at that path is tested separately.

Patterns are case-sensitive and bypass analysis. With the default analyzer,
`caf?` matches the term `café` indexed from `CAFÉ noir`. A pattern cannot
span those two words. A raw tokenizer keeps the whole string together.

`?` consumes one Unicode scalar, including a newline. A letter followed by
a combining accent takes two scalars. `*` consumes zero or more scalars;
successive stars act as one. `*` matches an indexed empty token or empty
keyword. Missing fields and strings that produced no tokens cannot match.

Backslash quotes the next scalar. In Blood raw strings, use `r"\*"`,
`r"\?"` and `r"\\"` for a literal star, question mark and backslash.
All other characters, including regex punctuation such as `.` and `[`,
match literally.

### Limits and execution

An empty pattern or trailing unpaired backslash returns `.Invalid`. The
input and generated regex each have a 65,536-byte limit (`.Limit`).
The generated size includes the four-byte `(?s)` flag, escaped punctuation
and two bytes per run of unescaped stars. Planning can still return
`.Invalid` if the regex compiler refuses the expression.

The helpers use the existing `regex`, `tag_regex` and JSON `Regex` plans.
Text regexes scan the term dictionary. JSON matches consume the normal
JSON query work budget. Repeated matches in a field contribute the clause
boost only once. See [scoring](scoring.md).

## Fuzzy edit distance

Set `distance` and `transpose` on a `fuzzy` or `fuzzy_prefix` clause.
The defaults allow one edit, including an adjacent swap.

```json
{"kind":"fuzzy","field":"title","text":"abcd","distance":2,"transpose":true}
```

`distance` accepts 0, 1 or 2. Zero requires an exact term or prefix.
Each insertion, deletion or substitution costs one edit. The matcher
counts Unicode scalar values after analysis, so replacing `猫` with `a`
costs one edit.

With `transpose: true`, swapping two adjacent scalars costs one edit.
The matcher uses optimal string alignment (OSA): a swap consumes both
scalars. Two disjoint swaps can change `abcd` to `badc` in two edits.
Changing `ca` to `abc` takes three because OSA cannot insert a scalar
inside an already swapped pair. Set `transpose: false` for Levenshtein
distance. Then `abcd` and `abdc` are two edits apart.

### Prefixes

`fuzzy_prefix` compares the whole query token with **any** prefix of the
indexed term. For example, `abc` matches `acbdef` at distance one even
with swaps disabled: delete `b` to obtain `ac`. The remaining suffix is
free. The empty prefix counts too, so a two-scalar query with distance
two matches every term in the selected field.

### Work per query

Version 1 segments scan the dictionary. Newer segments walk the field's
finite-state transducer in ordinal order. The default one-edit matcher
keeps its specialized state. The configurable matcher decodes the query
once and keeps two rows of edit costs. At depth `d`, only query columns
within `distance` of `d` can qualify. Each visited arc therefore requires
at most five cell updates. A dead row prunes the branch. An accepted
prefix emits the subtree's ordinal range immediately.

Traversal is iterative and saves state only for pending siblings.
Memory grows with query length, pending branches and matching ordinals.
A broad query can still return the entire dictionary.

## Keywords and facet paths

Enable `keyword_operators` in `parse_typed` or `parse_index` to search indexed
`Keyword` values and `Facet` or `FacetEscaped` paths. The same option works in their lenient
variants. For example, find books with an author name starting with `Le `:

```blood
let query = parse_index(index, "author:\"Le \"* AND topic:/books*",
    ParseOptions { keyword_operators: true })?
```

| Typed syntax | Clause kind | Match |
| --- | --- | --- |
| `author:Le*` | `tag_prefix` | A value starting with `Le` |
| `author:/Le .+/` | `tag_regex` | A whole value matching the pattern |
| `author:Lee~1` | `tag_fuzzy` | A whole value within one edit of `Lee` |
| `author:Lee~1*` | `tag_fuzzy_prefix` | Any prefix within one edit of `Lee` |
| `topic:/books*` | `facet_prefix` | `/books` or a descendant such as `/books/art` |

Keywords retain case, punctuation, spaces and Unicode spelling. The engine
skips text analysis. A regex uses Blood's whole-value matcher; escape a
literal slash as `\/`. [Fuzzy matching](#fuzzy-edit-distance) counts Unicode scalar edits. A bare
`~` allows one edit; `~0`, `~1` and `~2` set the radius. Adjacent swaps
count as one edit by default. A fuzzy prefix can match the empty prefix
when the radius covers the entire query.

Facet matching respects `/` boundaries: `/books*` excludes `/bookstore`.
`topic:/books` still selects the exact path. `topic:/*` selects every
document with a facet value. Use `/` only as a root; other paths must
start with `/` and contain no empty components. On `FacetEscaped`,
`topic:/books%2Fart*` selects the single component `books/art` and its
descendants. See [literal components](../aggregation/facets.md#literal-components).

### Preserve literal values

The option defaults to `false`: `author:/Lee/` then searches for the
literal value `/Lee/`. With operators enabled, quote that value as
`author:"/Lee/"`. Operators inside quotes are literal, so `author:"Le*"`
matches `Le*` exactly. A suffix outside the quotes applies to the whole
quoted value. `author:*` still tests existence. Ranges and `IN` sets
retain their original grammar, including `compact_sets`.

### Build a clause directly

The helpers return a `Clause` and work independently of the parser option:

```blood
let query = Query { clauses: [
    keyword_prefix(schema, "author", "Le ")?,
    keyword_regex(schema, "author", "Le .+")?,
    keyword_fuzzy(schema, "author", "Lee", 1, true)?,
    keyword_fuzzy_prefix(schema, "author", "Lee", 1, false)?,
    facet_prefix(schema, "topic", "/books")?,
] }
```

The last two fuzzy arguments are `distance` and `transpose`. For JSON,
set `kind`, `field` and `text`, plus optional `distance` and `transpose`
on fuzzy clauses. Typed indexes require the corresponding indexed field
kind, including on older schemas. Neither storage nor fast access is required.

Each clause contributes its boost once if any value matches. The default
is one point. Boolean groups, filters and explanations use the same match.
These clauses produce no text highlights.

Operands must be nonempty. Keyword operands and the full parser input
allow up to 65,536 bytes each. Facet roots allow up to 1,024 bytes.
The [query limits](syntax.md) apply. Planning compiles regexes once per
clause and rejects invalid or refused patterns with `Invalid`. `parse_index`
runs this validation immediately; `parse_typed` and `keyword_regex` defer
it until planning.

## Limiting dictionary expansion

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
  in that segment. The [regex phrase limits](phrases.md#expansion-limits)
  still apply, including the 1,024-entry ceiling.

Other clause kinds, including tag and JSON predicates, reject this option
with `Invalid`. For [parsed queries](syntax.md), set the option on the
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
