# Choosing an analyzer for each field

Set `SchemaField.analyzer` on indexed `Text` or `Json` to replace the
entire index default for that field. Omit it to inherit `TypedBatch.analyzer`.
Other kinds and unindexed fields reject analyzer declarations.

```blood
let schema = Schema { fields: [
    SchemaField { name: "title", kind: .Text },
    SchemaField { name: "body", kind: .Text, analyzer: .Some(Analyzer {
        tokenizer: .Some(Tokenizer { stopwords: ["the"] }),
    }) },
    SchemaField { name: "code", kind: .Text, analyzer: .Some(Analyzer {
        tokenizer: .Some(Tokenizer { kind: "raw", lowercase: false }),
    }) },
] }
```

Use `index_analyzer(index)` for the default and `field_analyzer(index, name)`
for the effective configuration. On a typed snapshot the latter rejects
unknown names and fields that cannot declare an analyzer. On an untyped
snapshot it returns the default for any valid field name. An explicit
`.Some(Analyzer {})` stays distinct from inheritance on append, even if
the default is identical. See [analyzer compatibility](analyzer-compatibility.md).

An override replaces [compounds and shingles](filter-tokens.md) too.
For example, with a default `Analyzer { shingle_width: .Some(2) }`,
`title` inherits pairs while `body` and `code` still emit single tokens.

Each [repeated text value](repeated-text.md) starts a new tokenization
pass with a gap in the field's positions. For [JSON](typed-json-design.md),
one declaration covers all string paths under the root. Each string has
independent positions by default. [JSON token predicates](json-lexical.md)
can opt into shared positions at one exact path. Unqualified search skips JSON and fast-only text.

## Searching across fields

With the simple default, the unqualified phrase `"Red the Fox"` gives
search three ways to match:

| Field | Indexed spellings at relative positions |
| --- | --- |
| `title` | `red` at 0, `the` at 1, `fox` at 2 |
| `body` | `red` at 0, `fox` at 2, so `Red swift Fox` matches |
| `code` | One case-sensitive term `Red the Fox` at 0 |

Search analyzes unqualified terms, prefixes, fuzzy terms, fuzzy prefixes,
phrases and phrase prefixes separately for each indexed text field.
`parse_index` can promote an ordinary term that splits into several
words to a phrase. Direct term clauses and JSON terms require a single
output token. A phrase must match in one field. Scores from matching
fields add in field-name order. Together they satisfy one Boolean clause, even for
`or.minimum`. A prohibition excludes a match in any field. Inspect
`field_words` in `explain` for each alternative's spellings and offsets.

Search skips an alternative that returns `.Invalid`, for example when
`body` drops the sole term `the` or a term produces several tokens.
If none survives, search returns `.Invalid`. A `.Limit` error in any
field rejects the entire query. Expansion allows 8,192 field attempts
per query, with separate 16 MiB budgets for expanded input, output and
[compound and shingle work](filter-tokens.md#work-limits).

An explicit `body:the` fails here. Setting `ParseOptions.default_fields`
also creates explicitly named clauses, so each must pass validation.
[Raw clauses](query.md#how-search-plans-a-query) bypass analysis.
Empty exact spellings still require a field that indexes empty strings.

[Snippets and passages](analysis.md#rendering-a-preview) require indexed,
stored text and use only the rendered field's alternative. For example,
`the` can highlight `title`
but adds no mark in `body`. See the [Tantivy comparison](field-conformance.md)
for the repeated-value fixtures.
