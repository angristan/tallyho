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
the default is identical. See [append checks](analyzer-compatibility.md#appending-to-an-index).

An override replaces [compounds and shingles](filter-tokens.md) too.
For example, with a default `Analyzer { shingle_width: .Some(2) }`,
`title` inherits pairs while `body` and `code` still emit single tokens.

For [JSON](../fields/json-fields.md#registered-json-fields), one declaration covers all string paths
under the root. See [positions and field length](analysis.md#positions-and-field-length)
for repeated text and JSON boundaries.

## Reusing analyzers

Use `named_analyzer` to select an index default or to analyze a string directly.
Use `resolve_analyzers` to apply the same declaration to several schema fields.
Both functions borrow their inputs and return owned values.

```blood
let declarations: Vec<NamedAnalyzer> = [
    NamedAnalyzer { name: "english", analyzer: Analyzer { language: "en" } },
    NamedAnalyzer { name: "exact", analyzer: Analyzer {
        tokenizer: .Some(Tokenizer { kind: "raw", lowercase: false }),
    } },
]
let schema = Schema { fields: [
    SchemaField { name: "body", kind: .Text },
    SchemaField { name: "code", kind: .Text },
    SchemaField { name: "metadata", kind: .Json },
] }
let batch = TypedBatch {
    analyzer: named_analyzer(declarations, "english")?,
    schema: resolve_analyzers(schema, declarations, [
        AnalyzerBinding { field: "code", name: "exact" },
        AnalyzerBinding { field: "metadata", name: "exact" },
    ])?,
}
```

Here `body` inherits the batch default. The other fields receive explicit
copies of `exact`. Bind the root JSON field name, not a path inside its value.

Resolution preserves field order, inline configurations and the original
declaration spelling, including synonym pairs and stopword order. Even a
binding equal to the default stays explicit. Resolution validates the resulting
schema. Existing writers store the concrete analyzers in the usual formats;
registry names are local to the caller. Reopening requires no registry.
Changing a name alone has no effect on index compatibility.

### Validation and limits

Both calls validate every declaration, including unused ones. Names are
case-sensitive ASCII identifiers (`[A-Za-z_][A-Za-z0-9_]*`) up to 1,024 bytes.
Duplicate declarations, unknown references and duplicate field bindings fail
with `Invalid`. Bindings require indexed text or JSON fields with no inline
analyzer, even when the inline value matches. Ordinary analyzer and schema
validation errors propagate.

Each call accepts up to 1,024 declarations. Resolution also accepts up to
1,024 fields and 1,024 bindings. Before copying analyzer payloads, the registry
checks two independent budgets of 4,194,304 units each:

- Declarations: count each name in bytes and each declared analyzer once.
- Resolved schema: count each field name in bytes and each explicit analyzer
  once per field, including inline analyzers. Inherited defaults cost nothing
  beyond the field name.

Each analyzer costs 512 units plus 64 units and the byte length of each
string it owns. Regex tokenizers add 65,536 units for matcher compilation.
Each analyzer string is limited to 256 bytes, with up to 256 synonym pairs,
1,024 stopwords and 1,024 compound entries. Exceeding a limit returns `Limit`.
These units estimate copying and validation work. Encoded manifest and
segment limits still apply when writing the index.

## Searching across fields

Unqualified search skips JSON and fast-only text. With the simple default
and the [inline overrides above](#choosing-an-analyzer-for-each-field),
the unqualified phrase `"Red the Fox"` gives search three ways to match:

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
[Raw clauses](../search/syntax.md#how-search-plans-a-query) bypass analysis.
Empty exact spellings still require a field that indexes empty strings.

[Snippets and passages](analysis.md#rendering-a-preview) require indexed,
stored text and use only the rendered field's alternative. For example,
`the` can highlight `title` but adds no mark in `body`. See the
[Tantivy comparison](../testing/conformance.md#compare-field-analyzers-with-tantivy)
for the repeated-value fixtures.
