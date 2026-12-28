# Parsing queries with a schema

Pass the [schema](../fields/schema.md) used for indexing to `parse_typed`. For a
[typed index](../fields/typed-index.md), take it from `index_schema(index)` on the
same snapshot you search. The CLI does this for `th query-typed INDEX TEXT`.
Use `th parse-typed` with `{schema, text, options?}` on stdin to inspect a
query without opening an index.

```blood
let query = tallyho.parse_typed(schema,
    "title:\"red kite\" AND (price:[500 TO 1000} OR labels:\"Staff Pick\")",
    tallyho.ParseOptions {})?
let page = tallyho.search(index, query)?
```

Here `title` is `Text`, `price` is `U64` and `labels` is `Keyword`.
The range includes 500 and excludes 1000. Each range is a Boolean clause,
so the `OR` applies only inside the parentheses. Even a top-level inclusive
range stays in `Query.clauses`. Use `+price:[500 TO 1000]` to require it
alongside optional terms.

## Field syntax

| Kind | Examples | Meaning |
| --- | --- | --- |
| `Text` | `title:kite*`, `title:"red kite"~2` | Configured text parser, including phrases, regexes, sets and fuzzy terms |
| `Keyword` | `labels:"Staff Pick"`, `labels:Été` | Literal, case-sensitive tag |
| `Facet` | `path:/books/art` | Full path with nonempty components |
| `FacetEscaped` | `path:/books%2Fart` | One [literal component](../aggregation/facets.md#literal-components) named `books/art` |
| `I64`, `U64` | `count:-2`, `price:18446744073709551615` | Decimal integer in the declared type's range |
| `F64` | `weight:-1.25e2` | Finite floating-point value, up to 320 bytes |
| `Bool` | `active:true`, `active:false` | Lowercase only |
| `Date` | `at:2026-03-01T10:00:00+01:00`, `at:-1` | RFC 3339 with offset, rounded down to UTC milliseconds by `date_value`, or signed Unix milliseconds |
| `Ip`, `IpMapped` | `host:192.0.2.1`, `host:2001:db8::1` | IPv4 or IPv6 address |
| `Bytes` | `digest:00FF`, `digest:"00ff"` | Hexadecimal, two digits per byte, no `0x` prefix |

Use `field:*` for indexed existence and `*` for all documents. For indexed
scalar fields, `[a TO b]` includes both ends, `{a TO b}` excludes both, and the
delimiters can mix. Use an unquoted `*` for an open end. Examples:

```text
price:{0 TO *]
at:[2026-01-01T00:00:00Z TO "2027-01-01T00:00:00Z"}
host:[::1 TO 2001:db8::1]
labels:["*" TO "Staff Pick"]
```

For non-text scalar fields, `typed_clause` and `typed_range` encode exact values
and bounds. Reversed bounds fail. Byte strings sort lexicographically.
`Ip` places IPv4 before IPv6. [`IpMapped`](../fields/schema.md#matching-ordering-and-retrieval)
places IPv4 in `::ffff:0:0/96`. By default, fuzzy and prefix suffixes
apply only to text and a slash in a keyword is literal. Enable
[`keyword_operators`](term-matching.md#keywords-and-facet-paths) for keyword and facet searches.

## Text ranges

`body:[apple TO banana}` matches a document if any indexed term in any
`body` value falls in that lexicographic interval. The clause scores its
boost once per document. `body:[* TO *]` requires at least one indexed
term, so a value containing only removed stopwords cannot match it.

`typed_range` with `.Text` bounds creates a `text_range` clause. Parsing
preserves the original bounds. At search time the [field analyzer](../analysis/field-analysis.md)
must produce exactly one term per supplied endpoint. Search checks order
**after** analysis and returns `.Invalid` for reversed terms. For example,
if a synonym maps `zero` to `apple`, `body:[zero TO banana]` is valid.
Lenient parsing cannot warn about errors that arise only at search time.

To bypass analysis, construct a `raw_text_range` clause with the indexed
spellings in order. Both kinds require `field`, use `lower` and `upper`
(up to 65,536 bytes each), and honor `include_lower` and `include_upper`.
Use `.None` for an open end and `.Some("")` for an empty spelling.

## Comparisons

Write `<`, `<=`, `>` or `>=` directly before a value, with no
intervening space. A comparison is a one-sided `typed_range`:

| Comparison | Equivalent range |
| --- | --- |
| `price:<500` | `price:[* TO 500}` |
| `price:<=500` | `price:[* TO 500]` |
| `price:>500` | `price:{500 TO *]` |
| `price:>=500` | `price:[500 TO *]` |

Field groups accept comparisons too, as in `price:(>=500 AND <1000)`.
Each comparison is a separate clause. Use a single range when the same
field value must satisfy both bounds. For example, a repeated `price` with
values 400 and 1200 matches the group above but misses `price:[500 TO 1000}`.
Supply a concrete operand, never a bare `*`. Use `price:500` for equality
and `-price:500` for exclusion.
`=`, `==`, `!=` and `<>` are invalid operators. Quote literal `<`, `>`,
`=` and `!` characters in typed values, for example `labels:">=500"`.

## Sets

Use uppercase `IN` followed by whitespace and a nonempty bracketed list
of exact values. Separate values with whitespace. Quote commas, spaces
and operator characters that belong to a value.

```text
labels:IN [red blue "Staff Pick" "*" "a,b"]
price:IN [500 750 1000]
host:IN [::1 192.0.2.1]
```

For non-text fields, any value equal to a member matches. Missing fields
never match. A matching set contributes 1
before boosts, even if a document matches several members or a member
appears twice. Field, operand and group boosts each apply once. Text fields
keep their existing `term_set` syntax and scoring.

By default, the parser expands each non-text member into an exact clause
and combines them with `OR` under one constant-score node. It uses
`Query.nodes` for Boolean structure and occurrence.

### Compact sets

Set `compact_sets: true` in either typed parser to count the entire list
as one clause. A compact set alone needs no Boolean nodes. Explanations
show one clause, and set members produce no text highlights.

```blood
let options = tallyho.ParseOptions { compact_sets: true }
let query = tallyho.parse_typed(schema, "price:IN [500 750 1000]", options)?
```

For an indexed `I64` field, you can build the same clause directly:

```blood
let prices = tallyho.typed_set(schema, "price", [.I64(500), .I64(750), .I64(1000)])?
let query = tallyho.Query { clauses: [move prices] }
```

For a required filter in a flat query, set `occur` to `"must"` and
`boost` to `0.0`.

### Values and limits

`typed_set` checks the field and encodes each value with the same rules as
`typed_clause`.
`typed_set` rejects text, JSON, unindexed fields and mismatched value types.

| Field kinds | Raw clause kind | Encoded members |
| --- | --- | --- |
| `Keyword`, `Facet`, `FacetEscaped`, `Ip`, `IpMapped`, `Bytes` | `tag_set` | `terms` contains exact string keys |
| `I64`, `U64`, `F64`, `Bool`, `Date` | `number_set` | `numbers` contains signed 64-bit index keys |

Use `typed_set` for application values. Raw clauses expect index keys,
including the sign-bit transform for `U64` and the sortable encoding for
`F64`. JSON omits `numbers` when empty.

Each compact set accepts 1–1,024 members before deduplication. Encoded
tag keys may total up to 65,536 bytes per set. Quoted empty strings are
valid `Keyword` and `Bytes` members.
The parser's input and clause limits still apply.

## Quoting and grouping

Both typed parsers accept quoted empty and punctuation-only text in
phrases, set entries and bounds. For a case-sensitive raw field, try
`code:""`, `code:"+"`, `code:IN ["" "C++"]` or `code:["" TO ""]`.
Search still validates the analyzed tokens. Only the `raw` tokenizer
indexes an empty string. The untyped `parse` rejects `code:""`.
For non-text literals, `Keyword` and `Bytes` accept `""` as an empty value.

Double quotes preserve whitespace and query punctuation. Escape `"` as
`\"` and `\` as `\\`. Use `labels:"*"` to match a literal asterisk.
Write the value immediately after `:`. Within a field group, quote values
that could be read as operators, field prefixes or occurrence signs:
`count:("-2" OR 3)` matches negative two or three; `count:(-2 3)` excludes
positive two. Complete IP addresses take precedence over field prefixes
inside an IP group, so `host:(fe80::1 OR ::1)` works.

## Options and limits

Bare text terms reserve `<`, `>`, `=` and a leading `!` to catch misplaced
operators such as `price>=500`. Quote text containing those characters.
Other unqualified terms use the configured text parser. `default_fields` and
`fuzzy_fields` accept indexed text fields only. Field boosts accept any
indexed field. Set `extended_operators: true` to allow boosts on fast-only
fields and enable [calls](parse-operators.md) such as
`price:FAST_RANGE([500 TO 1000})` and `meta:FAST_EXISTS(["p"], true)`.
Ordinary comparisons and ranges still require indexing. Boolean operators, `+`, `-`, grouping, `^` boosts and
implicit conjunction follow `parse_with_options`. Unknown or stored-only
fields, invalid schemas, malformed literals and invalid syntax fail the
whole query in `parse_typed`.

The original input may contain at most 65,536 UTF-8 bytes. The configured
parser limits still apply, including 256 leaves after default field
and set expansion (duplicates count in expanded sets), nesting depth 32
and 1,024 nodes.
Every non-text kind can repeat. The parser uses the same encoding for
single and repeated values.

## Recovering invalid operands

Use `parse_typed_lenient` when the caller can show warnings alongside
partial results. Check `warnings` before searching: dropping a required
operand or an exclusion can broaden the results.
`th parse-typed-lenient` reads `{schema, text, options?}` and returns
`{query, warnings}`.

```blood
let result = tallyho.parse_typed_lenient(schema,
    "café price:IN [500 bad 750] title:kite", tallyho.ParseOptions {})?
// result.query keeps café and title:kite.
// result.warnings[0].offset is 6, the start of price:.
```

Each warning has a `message` and a zero-based UTF-8 byte `offset` in the
original input. An operand warning points to its start, including any
`NOT`, `+` or `-` prefix. A missing closing parenthesis produces a warning
at the end of the input. An extra closing parenthesis after an operand
produces a warning at that delimiter.

The parser skips invalid literals, comparisons, ranges, boosts and text
operands. A bad set member discards the whole set. An unknown or
stored-only field discards its operand, including a scoped group. Inside
a known group, valid siblings survive: `price:(500 OR bad OR 750)` keeps
both numbers. With a facet field named `path`, `path:(/a/b/c)^bad title:ok`
discards the group and keeps `title:ok`. Inside an unknown group, recovery
treats a leading slash as a regex delimiter when it finds a complete regex
operand. An unterminated quote, list or unknown group can consume the rest
of the input.

When an operand fails between two operators, the parser keeps the join
on its left and skips the following operator. For example,
`kite AND price:bad OR red` becomes `kite AND red`. A nonblank query
with no surviving operands gets a single `none` clause and matches
nothing. Blank input keeps the strict parser's empty query. An explicit
`*` remains a match-all operand.

Invalid schemas and options still fail. The same input, expansion and
nesting limits apply. The parser returns at most 32 warnings; a 33rd
warning fails with `Error.Limit`.
