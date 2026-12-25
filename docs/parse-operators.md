# Typed query operators

Set `ParseOptions { extended_operators: true }` for `parse_typed`, `parse_index`, or their lenient variants. The option defaults to `false`. Plain parsing ignores it, and `keyword_operators` stays independent.

```blood
let options = ParseOptions { extended_operators: true }
let query = parse_index(index, r#"title:WILDCARD("fox?")^2 AND ip:CIDR("192.0.2.0/24") AND rank:FAST_EXISTS()"#, options)?
```

Use uppercase names with `(` immediately after the name. Specify the field directly or inherit it from an indexed field group, as in `tag:(WILDCARD("EU-*") OR local)`. Default fields do not supply a field for these calls. A bare name such as `tag:WILDCARD` remains a literal.

| Query | Matches |
| --- | --- |
| `title:WILDCARD("caf?")` | A whole indexed Text token or Keyword value. `?` matches one Unicode scalar and `*` matches zero or more. The parser preserves the pattern's case and spacing. Use the spelling produced by the field analyzer. |
| `ip:CIDR("2001:db8::1/32")` | Indexed IP addresses in the same family with the same leading bits. Host bits are ignored. IPv4 accepts `/0` through `/32`; IPv6 accepts `/0` through `/128`. |
| `rank:FAST_EXISTS()` | At least one value in a fast field, including zero or an empty string. The field can be fast-only. `rank:*` still requires an indexed field. |
| `rank:FAST_RANGE({1 TO 9})` | One value strictly between 1 and 9 in a fast `I64`, `U64`, `F64`, `Date` or `Ip` field. [Fast ranges](typed-intervals.md#fast-ranges) also accept comparisons such as `rank:FAST_RANGE(>=5)`. |
| `meta:FAST_EXISTS(["p"])` | A scalar at exactly `["p"]` in a fast `Json` field. The optional second argument defaults to `false`. |
| `meta:FAST_EXISTS(["p"], true)` | A scalar at `["p"]` or a descendant path. Use `meta:FAST_EXISTS([], true)` for any scalar and `meta:FAST_EXISTS()` for any [root object](fast-exists.md), including `{}`. |

JSON path components are JSON strings. Quoted `WILDCARD` and `CIDR` arguments accept `\"` and `\\`. The wildcard matcher then reads a backslash as an escape for the next scalar. In query text, write `tag:WILDCARD("a\\*b")` for the literal value `a*b`, `\\?` for a literal question mark, and `\\\\` for a literal backslash.

Field boosts multiply explicit boosts. With this option enabled, a fast-only field can also have a field boost. Lenient parsing discards malformed operands and reports their starting byte offsets. Resource limits still fail the query.
