# Search keywords and facet paths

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
literal slash as `\/`. Fuzzy matching counts Unicode scalar edits. A bare
`~` allows one edit; `~0`, `~1` and `~2` set the radius. Adjacent swaps
count as one edit by default. A fuzzy prefix can match the empty prefix
when the radius covers the entire query.

Facet matching respects `/` boundaries: `/books*` excludes `/bookstore`.
`topic:/books` still selects the exact path. `topic:/*` selects every
document with a facet value. Use `/` only as a root; other paths must
start with `/` and contain no empty components. On `FacetEscaped`,
`topic:/books%2Fart*` selects the single component `books/art` and its
descendants. See [literal components](facet-collector.md#literal-components).

## Preserve literal values

The option defaults to `false`: `author:/Lee/` then searches for the
literal value `/Lee/`. With operators enabled, quote that value as
`author:"/Lee/"`. Operators inside quotes are literal, so `author:"Le*"`
matches `Le*` exactly. A suffix outside the quotes applies to the whole
quoted value. `author:*` still tests existence. Ranges and `IN` sets
retain their original grammar, including `compact_sets`.

## Build a clause directly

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
The [query limits](query.md) apply. Planning compiles regexes once per
clause and rejects invalid or refused patterns with `Invalid`. `parse_index`
runs this validation immediately; `parse_typed` and `keyword_regex` defer
it until planning.
