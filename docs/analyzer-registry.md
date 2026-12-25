# Reusing analyzers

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
copies of `exact`. A JSON binding applies to strings throughout the registered
field. Bind the field name, not a path inside its value.

Resolution preserves field order, inline configurations and the original
declaration spelling, including synonym pairs and stopword order. Even a
binding equal to the default stays explicit. Resolution validates the resulting
schema. Existing writers store the concrete analyzers in the usual formats;
registry names are local to the caller. Reopening requires no registry.
Changing a name alone has no effect on index compatibility.

## Validation and limits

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
