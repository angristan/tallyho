# Independent confirmation for 0.14

The [first comparison](retrieval-014-candidate.md) showed a tradeoff:
on 80 answerable notes we lost six correct returns with pretrained
vectors. On the 112 conversation questions the first answer fell from
106 to 102, and from 104 to 99 after lengthening the dialogues. Keep
that comparison. Avoid changing how existing callers select citations
on the strength of the development examples alone.

## New inputs, before scoring

Two new authors worked independently of the engine, prior inputs and
runs. Separate reviewers checked the questions against the text. They
edited wording and varied the number and order of exchanges before this
freeze. These are small, synthetic evaluations, with multiple related
questions per scope or conversation.

| Fixture | Contents | SHA-256 |
| --- | --- | --- |
| [Notes](../../tests/recall/notes-014-confirm.json) | Four scopes of 28 notes and 32 questions apiece | `3db3a0a552bcf4b09c8315071dc8762154f26c4290aabc62203b2b4ac13134d2` |
| [Conversations](../../tests/recall/conversations-014-confirm.json) | 28 dialogues of 5–8 exchanges, 182 exchanges and 112 questions | `110f83ab3ceb553d8544d0f2a986e02935d2eb0f9f32cf34ec0d4199447dd94c` |

Keep the [group counts and metrics](retrieval-014-plan.md), including
all 48 negative questions and both translation directions. Each positive
has its own target. Add 64 exchanges to every dialogue for the length
control (1,974 exchanges with the same judgments). Use the same offline
encoder, two Blood versions, per-scope inputs and independent score
checks. Development continues on the earlier 0.12 fixtures. Freeze
the follow-up rules and exact comparisons in a second commit before
running **either** engine on these inputs.

## Comparisons

- **Compatibility:** compare the original clauses and `Auto` evidence
  against 0.13, including pretrained answer decisions and citation
  order. Keep the new term-based check for fitted models separate.
- **Notes:** compare 0.13 pretrained evidence to `questions 768 F32`
  with explicit expanded evidence. Report hits, correct returns,
  wrong targets, near and scope errors, abstentions, paired changes
  and the four prior answer controls. Also compare lexical, LSA and
  sketch with the same options as in the first comparison.
- **Conversations:** compare 0.13 pretrained evidence with expanded
  evidence on unchanged clauses. Also report the `questions` plan,
  both lengths and the same lexical and local controls. Count the
  first, second and adjacent opportunities separately.
- Keep the registered result for every comparison, including losses.
  Replays of the original 0.14 questions with follow-up code are
  regression checks. Do not pool them into the new evaluation.
