# Wildcard queries

Use a wildcard to match a whole indexed term or keyword value. Each helper
returns a `Clause` for a [structured query](query.md).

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

## Limits and execution

An empty pattern or trailing unpaired backslash returns `.Invalid`. The
input and generated regex each have a 65,536-byte limit (`.Limit`).
The generated size includes the four-byte `(?s)` flag, escaped punctuation
and two bytes per run of unescaped stars. Planning can still return
`.Invalid` if the regex compiler refuses the expression.

The helpers use the existing `regex`, `tag_regex` and JSON `Regex` plans.
Text regexes scan the term dictionary. JSON matches consume the normal
JSON query work budget. Repeated matches in a field contribute the clause
boost only once. See [scoring](scoring.md).
