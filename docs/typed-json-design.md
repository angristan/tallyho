# Registered JSON fields

**Proposal.** Register one `.Json` field per object source. Give it one analyzer and one set of field options. Store a private typed projection of its paths in each segment. Paths never become physical schema fields. A new key or a change of type in a later document needs no schema update.

Start with sorted path groups per row and a constant score per matching predicate. This costs a lookup per candidate row even for rare terms. It keeps phrase boundaries, range checks and compaction simple. Measure that cost before adding segment-wide postings.

## Public contract

Proposed Blood usage:

```blood
let schema = tallyho.Schema { retain_source: true, fields: [
    tallyho.SchemaField { name: "meta", kind: .Json, required: true },
    tallyho.SchemaField { name: "json_p", kind: .Keyword },
] }
let doc = tallyho.TypedDocument { id: "p1", fields: [
    tallyho.TypedField { name: "meta", value: .Json(
        "{\"items\":[{\"price\":12,\"name\":\"red fox\"},{\"price\":\"12\"}]}"
    ) },
] }
let price = tallyho.typed_json_range(schema, "meta", ["items", "price"],
    .Some(.I64(10)), .Some(.I64(20)), true, false)?
let label = tallyho.typed_json_exact(schema, "meta", ["items", "price"], "12")?
```

Add `FieldKind.Json` and `TypedValue.Json { value: str }` with the usual `std.Json` derives. The wire payload is a string containing one complete JSON object. Preserve its bytes, including whitespace, duplicate keys and number spelling, whenever stored. Keep `TypedDocument.stored` independent. Accept `{}`. Reject scalar and array roots, trailing data and mismatched variants. `required` and `multiple` count root occurrences, even empty objects. Internal arrays and duplicate members may repeat regardless of `multiple`.

Use `TypedBatch`, typed writers and typed snapshots. Keep [the existing helpers](json-fields.md) unchanged for schemaless users. Reject JSON declarations in the public `typed_document` conversion to ordinary `Document`: that type has nowhere to carry the private projection. Split the internal projection out of `project_typed` and use it in batch, writer, replay and retained-source checks. Reject generic `typed_clause`, `typed_filter` and `typed_range` on JSON. Reindex original objects to migrate existing helper indexes.

### Path predicates

Each helper takes `(schema, name, keys, …)` and returns **one** `Clause` with the usual occurrence and boost defaults. `keys` is a `Vec<str>` of decoded, case-sensitive UTF-8 keys. No splitting, normalization, wildcard interpretation or numeric array subscripts. `["a.b"]`, `["a","b"]`, `[""]` and `[]` are distinct. Only existence accepts `[]` (root presence).

| Helper | Remaining arguments | Match |
| --- | --- | --- |
| `typed_json_exists` | none | A member is present, including `null`, `[]` and `{}`. |
| `typed_json_null` | none | At least one null at this path, including an array element. |
| `typed_json_exact` | `value: str` | Whole decoded string, including case, whitespace and empty strings. |
| `typed_json_text` | `text: str` | One analyzed phrase within one string; one token also works. |
| `typed_json_equal` | `value: TypedValue` | Numeric or Boolean equality in the requested domain. |
| `typed_json_range` | `lower, upper: Option<TypedValue>`, two inclusion flags | One value satisfies both bounds. Require at least one bound, one domain and ascending order. |

Visit every member and array element in source order. Arrays consume depth but add no key. Combine all occurrences of the same path across repeated roots. Separate predicates can match different elements: the example matches both `price` and `label`. There is no same-object join. Missing paths and absent domains yield zero matches. Unknown fields, unindexed roots and unsupported operators fail validation.

Follow `json_number` in `tallyho/json_fields.blood`. Read the number lexeme before conversion. A negative integer must fit `i64`; a nonnegative one must fit `u64`. Emit both integer keys wherever representable, including `-0`. A decimal point or exponent selects finite `f64` with binary rounding. Reuse `schema_key` for ordered signed keys, zero normalization and `false < true`. Keep the domain alongside each key. Never infer dates or coerce strings. Thus `[12,"12",12.0,true,null,{"x":1}]` supports integer, string, float, Boolean and null queries at one path plus a child `x`. The first value never determines the type of later values.

### Query representation and parser

Add an optional `json` payload to `Clause` (omitted by default), with `kind: "json"`, `field` set to the registered name, and a tagged predicate carrying keys and typed operands. Use a closed enum for the operations above. Allow ordinary occurrence and boost, and slop only for text. Reject conflicting generic fields, bounds, term lists and raw positions. Validate deserialized clauses against the pinned schema in `plan_index` even when helpers were bypassed or the index is empty. Reject JSON clauses on schemaless indexes. Reject ordinary field predicates directed at a JSON root; route root existence explicitly. Keep paths out of unqualified search, default/fuzzy fields, generic tag and term enumeration, snippets, sorting and aggregations.

Support the structured API first. Until parser support lands, reject JSON operands in `parse_typed` and issue normal operand warnings in lenient mode. Then add this explicit syntax:

```text
meta:* AND meta:["items","price"]@i64:[10 TO 20}
meta:["items","price"]@exact:"12"
meta:["items","name"]@text:"red fox"~2
meta:["a.b","","a\"b","a\\b"]@exists
meta:["flags"]@bool:true OR meta:["flags"]@null
```

After `query_field` consumes `meta:`, dispatch by schema kind. Parse a bounded JSON array of strings and track its precise end before reading `@`. Only the key list uses JSON escapes (`\u0061` equals `a`); quoted operands use existing query escapes. Require nonempty lists here. `@exists` and `@null` take no operand. Require quoted operands for `@exact` and `@text`. Use `@i64`, `@u64`, `@f64`, `@bool` for equality and ranges, reusing typed literal readers and open `*` bounds. Reject implicit types, dotted shorthand, sets, field-scoped JSON groups and path wildcards. Ordinary Boolean groups, signs and boosts still work.

Share one reader between `typed_rewrite`/`typed_collect` and `typed_configured_operand` in `tallyho/typed_parse.blood`. Preserve the existing placeholder-to-leaf mapping, consume the whole path predicate before parsing boosts and apply the root boost once. Lenient recovery must skip a malformed operand as a unit, respecting quotes and brackets, and warn at its original byte offset. Consume the remainder if no safe boundary exists. Resource limits remain fatal. Never feed untrusted keys back into query text.

## Projection and execution

1. **Separate namespaces.** Carry a private companion to each ordinary projected row through staging, segment splitting and publication. Key entries by `(schema ordinal, encoded path, domain)`. Reuse `json_child`'s `_` plus lowercase hex per decoded key; the empty byte sequence denotes the root. This is injective even for NUL, empty keys and separator characters. Store the path once per group. No generated name enters `Document.text`, tags, numbers, `RepeatedFields`, or the ordinary field dictionary. A user can declare `json_p`, `json_t0_61` or any other valid name. Two JSON roots with identical paths remain independent.
2. **Build a sorted row.** Record root occurrence counts separately. Emit presence per member, null markers, ordered scalar keys, exact strings and analyzed string occurrences. Sort by root, path bytes, domain and original occurrence ordinal. Deduplicate presence and null markers after charging for them. Use bounded vectors and sorting or a keyed map for hostile keys. Never serialize hash iteration order. Store local row offsets and framed lengths so a lookup can binary-search groups and scan only the selected values.
3. **Analyze by root.** Allow `SchemaField.analyzer` on indexed JSON. Compile once with `field_declarations` and `compile_analysis`; resolve `plan_slot` using the registered name. Use the same override or manifest default in `field_analyzer`, planning, replay and verification. Include overrides in `same_schema` using `same_analysis`. Analyze the query once per leaf, even for an unseen path. Keep `plan_fields` expansion limited to indexed `.Text`; a JSON override alone must not change unqualified queries. Exact keys, paths and scalar values bypass analysis.
4. **Preserve boundaries.** Reuse `analyze_value` with a shared `TokenStream` budget per document and root, in input order. Save each string's own ordered `(position, token)` sequence, length and extent, including zero-token occurrences. Keep local offsets, stopword holes and stacked tokens. `next_text` in `tallyho/text_values.blood` adds a gap that slop or analyzed offsets can cross. Run the phrase matcher separately per string, resetting all state, including between duplicate keys and repeated roots. Reuse ordinary phrase analysis and position validation (1–1,024 query tokens); reject unsupported token sequences consistently. The 17th string is valid within the shared limits.
5. **Execute one leaf.** Compile to a private `SearchClause` variant. In `scan_clause`, resolve the group for each eligible row, short-circuit on the first match and call `record_match` once with unit score before boost. Respect visibility, Boolean polarity and `only`. Use the same predicate for count, search, explain, filters and collectors. Exclude JSON from posting-only shortcuts until equivalent. No BM25 or per-occurrence score accumulation in this version. Bound phrase work with ordered position lists and a shared comparison counter; avoid enumerating token combinations.

## Storage, recovery and options

Flattened values cannot recover array grouping, duplicate member order, empty containers or original spelling. Store the original object for retrieval. Never synthesize JSON from paths.

- **Current schema:** require `retain_source: true` for JSON, including indexed fields. `get_typed` returns the retained typed input. Extend `retained_source` to reproject and compare the private row as well as ordinary fields. Preserve source order across all names.
- **Independent options:** use the separately defined effective `stored`, `indexed` and `fast` flags. Stored-only validates the object and keeps source without path entries. Indexed-only keeps the searchable projection and omits the object from typed retrieval. Stored plus indexed does both. Reject `fast: true` for JSON in v1; a mixed path has no single column type or reduction rule. Reject a field with no enabled capability. Follow the common source-retention policy; if full retention promises every field, reject conflicting `stored: false` settings. Never silently enable retention. Exact indexed strings can expose content even when retrieval is disabled.
- **Rewrites:** keep root counts for every enabled JSON field. When source exists, rebuild and compare on retrieval, verification and live-row merge. For indexed-only rows, copy validated projection slices during compaction, remapping row IDs; do not round-trip through `get_typed`. Verification can check structure and reanalyze exact strings in original ordinal order, but cannot prove equivalence to discarded source.

Introduce a new manifest feature version for any JSON declaration and a matching segment version for the private section, including empty and delete-only segments. Coordinate version allocation with field options. Compute the maximum required feature version across declarations and defaults; replace early returns and equality checks in `storage.blood` that would let analyzer selection mask JSON. Preserve prior layouts for existing indexes. Bind the section to segment integrity checks and the publication lease, including staged writers and recovery. No path catalog in the manifest.

On open, extend `check_schema_rows` with structural checks independent of stored reads: row counts and offsets, declared JSON ordinals, root multiplicity and requiredness, indexed permissions, canonical paths and parent presence, sorted unique groups, legal domain keys, exact/text occurrence correspondence, position order, tokenizer width and extents. Check lengths against remaining bytes before allocating or slicing. Reject projection without a root and unexpected or missing sections. `verify` checks even superseded rows. Report damaged data as `.Corrupt` and unknown versions as `.Unsupported`.

## Resource limits and failures

Proposed initial ceilings, inclusive. Keep lower existing analyzer, writer and file limits.

| Scope | Ceiling |
| --- | --- |
| Typed document, all JSON roots combined | 1 MiB source; 4,096 visited values including roots, containers and array elements |
| One traversal | 32 steps below root, counting array elements; 1,024 encoded path bytes |
| One value | 65,536 decoded string bytes; 256 number literal bytes |
| Document expansion | 65,536 ordinary plus projected occurrences before deduplication; 16 MiB combined ordinary projection and private encoded row; 262,144 emitted JSON tokens |
| Query | 65,536 parser input bytes; 256 expanded leaves, depth 32, 1,024 nodes; share `VariantBudget` input/output ceilings of 16 MiB each across ordinary variants and JSON |
| Execution | 10 million JSON phrase position comparisons per request across rows, segments and leaves; fail the request on exhaustion |
| Persistence | Existing 16 MiB typed input, 1 MiB framed manifest and 256 MiB framed segment caps |

Check source lengths before copying, encoding or parsing. Use `std.json.Cursor` for strict validation and ordered traversal, as in `json_document`. Require one object and end of input. Confirm cursor skipping is depth-bounded before using `skip_value` or child extraction on hostile input; otherwise preflight nesting with a bounded quote/escape-aware byte scan. Enforce depth before descending. Check key length before hex expansion. Reject malformed escapes, invalid Unicode, integer overflow and nonfinite numbers. Apply source validation even when indexing is disabled.

Charge each marker, both integer encodings, both string representations and each copied path before insertion. Charge token bytes, position records, headers and temporary sort entries incrementally, with a separate 16 MiB scratch budget per document. Pass remaining limits into token emission so synonyms and ngrams cannot allocate a full allowance per value. Use checked arithmetic and subtraction from remaining budgets. Include private bytes in batch staging and split estimates. Stream or flush bounded segment buffers. Apply equivalent checks to direct API requests, parser expansion and disk decoding. Never truncate values, paths or query results. Return `.Invalid` for malformed input or unsupported combinations and `.Limit` for explicit budget failures. Stage a complete row before changing writer state; a rejected batch publishes nothing.

## Implementation and test plan

1. **Projection oracle.** Extract shared cursor and numeric routines without changing `json_document`. Compare both implementations on overlapping inputs. Test two roots, colliding ordinary names, duplicate and escaped keys, NUL, empty paths, nested arrays, empty containers, mixed domains, integer extrema, `-0`, exponents and float overflow. Check byte-identical projections on repeated builds.
2. **Registered writes and reads.** Exercise required and repeated roots, mismatched variants, every option combination, payload preservation and exact source bytes. Compare memory, disk, staged writes, replacements, deletes, pinned readers, recovery and compaction. Reject schema and analyzer drift, including empty generations. Confirm old indexes still open.
3. **Execution.** Compare against a direct traversal oracle. `[4,12]` misses `[5 TO 10]` but satisfies separate lower and upper predicates. `["red","fox"]` misses `"red fox"` with slop and `"red the fox"` with a stopword gap. Test 17 strings, fully filtered strings, raw empty tokens, synonyms, stacked ngrams, repeated roots and two different root analyzers. Compare search, count, explanation and collector results before and after merge. Check ordinary unqualified scores remain unchanged.
4. **Parser and abuse.** Compare helper, serialized clause, strict and lenient parser results. Cover escaped quotes, `]`, `@`, fake Boolean operators inside keys, unknown roots, invalid domains, malformed operands and UTF-8 warning offsets. Test each budget at and just above its boundary, including aggregate limits across many small roots, deeply nested invalid input, long shared paths, synonym expansion and costly phrases. Assert unchanged writer state and generation after failure.
5. **Persistence and cost.** Mutate checksummed fixtures with recomputed checksums to exercise semantic validation: forged ordinals, lengths, missing parents, bad numeric keys, crossed string boundaries and source disagreement. Measure rare and common predicates, wide objects and large arrays in release builds. Record bytes per row, peak build memory and query latency before deciding whether to add path postings.
