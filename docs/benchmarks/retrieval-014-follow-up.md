# Follow-up candidate for 0.14

This commit freezes the implementation for the [confirmation
set](retrieval-014-confirm.md). Neither engine has scored those
questions yet. Keep the results of the [earlier
candidate](retrieval-014-candidate.md) separate.

## What changes

- Keep the 0.13 `Auto` rules for choosing a note or citation and
  assessing a pretrained answer. Check each eligible hit, score,
  citation and decision in the original-clause pretrained runs
  against 0.13, ignoring timing. The original LSA arm still uses the
  new term test for assessment.
- Select `EvidenceIntent.Expanded` explicitly for additional time,
  status and value cues. Skip an ambiguous `avant de`, trailing
  `first` and common passive forms of `used to` as historical
  signals. Apply the more specific count, unit and date tests for
  expanded evidence and for term confidence. The latter runs after
  ranking so the choice of confidence test alone cannot reorder hits.
- For a close cosine winner above the floor, expanded evidence can
  accept a compatible value corroborated by the term test. With no
  code or clear status this requires a second vector, at least two
  topical stems covering at least half the question's topical stems,
  and a positive lexical runner-up behind the winner by a factor
  of at least 1.4. No exception for a lower-ranked vector.
- Only expanded evidence with inferred time intent and no single
  distinct code can consider passages three and four. Require cosine
  within 0.08 of the original winner for those ranks. Keep 0.15 for
  the runner-up and the half-score lexical floor throughout.

See [intent](../../tallyho/evidence.blood), [answer
assessment](../../tallyho/answer.blood), [measurements](../../tallyho/quantity.blood)
and [citation selection](../../tallyho/passage_choice.blood) at this
commit for exact rules. Development checks used earlier fixtures.
The earlier 0.14 losses motivated the opt-in policy.

## Matched runs

Retain the [first study's methods, settings and
controls](retrieval-014-candidate.md#matched-comparisons) with:

| Version and prefix | Notes | Conversations, both lengths | Evidence |
| --- | --- | --- | --- |
| 0.13 | `lexical`, `lsa`, `768 F32` | same | 0.13 `Auto` |
| 0.14 | `lexical`, `lsa`, `768 F32` | same | `Auto` |
| 0.14 `expanded` | — | `lexical`, `768 F32` | `Expanded` |
| 0.14 `questions` | `lexical`, `lsa`, `sketch 2048`, `768 F32` | same | `Expanded` |

The primary comparisons are `questions 768 F32` for notes and
`expanded 768 F32` for conversations against the respective 0.13
pretrained runs. `questions` changes the clause builder as well.
Repeat the six familiar public controls separately. No changes to
the scope partition, weights, fitting, measurement denominators,
pretrained inference or verification limits. Report losses even if
the default compatibility checks pass. No further tuning on either
0.14 set.

## Frozen bytes

The [fixture freeze](retrieval-014-confirm.md) records the source
hashes. The following SHA-256 digests use the [same byte
orders](retrieval-014-candidate.md#frozen-bytes) as the first study.

| Input | Encoded JSON | Coordinates |
| --- | --- | --- |
| Notes | `d6d1ceb0b4f1e8a7ba6437c1d86b01683c53fe1a92f7994c2f2c4dd9ebbf3f77` | `7f0599f0b3556f12762c0cc0054f29a8a572e2869b602c3193e1477a2e2a6f42` |
| Conversations | `7ce4e5b4f26a1bffb233f4c034e8b1470fd1e3f442b4d3cea26d4aec647c2fb0` | `14a8f3b6d110e81fd62031eafba1d2606688c254e2441ea72b2bca92220eee7a` |
| Longer conversations | `e820dca82e42487131e635ace8088fd9929344fe5f7760fa0ee12cfa3789d43b` | `c84234ea4ce5ec0c7e0e19b631a5341da6d62b9093ad8e79a276eb4bff56f7a6` |

Use the [same 0.13 binaries](retrieval-014-candidate.md#matched-comparisons)
for the matched Blood 0.0.23 control. The SHA-256 digests for the
new static host builds are:

```text
ffb7c2636849251204e76f8b201fc7dc8bbd2e8df1fd3ece2745397f9b541444  benchmark
e78b67802fb5fce2afe7ac4d8e4065b2155ead57cc8792efbb064d43004e43f9  CLI
```
