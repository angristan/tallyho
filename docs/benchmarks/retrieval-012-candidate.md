# Tallyho 0.12 retrieval candidate

This is the second freeze in the [protocol](retrieval-012-plan.md).
The 224 independent fictional questions and both public test splits
are still unscored. The earlier notes, conversations and NFCorpus
development informed these choices.

## What to compare

Run `--recall` on notes and public documents and `--passages` on both
conversation lengths. Use `lexical`, document-only `lsa` and exhaustive
`768 F32` with the [pinned encoder](../../tests/recall/encode.py),
standard title handling and search prompts. Use identical input bytes
for both versions of each run. The two public lexical and LSA runs per
version can use the plain exports. Keep every question in the denominator
even when projection fails. Use the existing lexical fallback for
document fusion. A skipped assessment counts as abstaining.

| Version | Local revision | Static benchmark SHA-256 |
| --- | --- | --- |
| 0.11 with [larger benchmark bounds](../../bench/recall.blood) only | `8452811` | `39f810d192e87fdd852779ad2f182ae2cc47573833902bfdf600db986a4d59a8` |
| 0.12 candidate | `98f717da45f318930ac3542bd1319fa6d0f1c257` | `aa1c7ef10f3167b557e3e0ec2cb950277c82d93b8348b84f49439933e64ae496` |

Use the [0.10 fusion settings](retrieval-010-plan.md#frozen-comparisons)
unchanged. The default is RRF 1:1 with constant 60. Compare relative
1:4, RRF 1:2 and 1:6 (both constant 1), and RRF 1:6 with `Auto`.
Weights are lexical:vector. Use windows of 100 for documents and 12
sources per branch for conversations, returning five sources. Include
lexical passage search with and without `Auto`.

The [preference](../../tallyho/evidence.blood) checks a single distinct
case-sensitive code among the top eight hits of each branch. An inferred
current or earlier intent can favor the other member of a close pair:
within 0.15 cosine or at least half the stronger lexical score. For a
recognized value request, prefer a reply supplying that kind of value
over one without it only if its status is at least as favorable and
unconflicted. Only explicit temporal intent uses exchange order to
break a tie. Inspect the assistant text for status or value support.
Report the primary message, second citation and adjacent context separately.

Apply the [native check](../hybrid.md#decide-whether-to-show-an-answer)
to the `Auto` document winner before trimming. Require cosine ≥0.72,
the requested code and kind of value when recognized, and no opposing
status. Normally require first cosine rank and a lead ≥0.03 over a
second vector. A literal match or unambiguous status agreement can
qualify a cosine winner without the gap, or a promoted result within
0.08 of the best rival. Count only `Show` as returned.

The four controls keep the same proposed answer. Return it whenever
present, when it also leads both branches, when the best cosine is
strictly above 0.86742982268012, or when the best two cosines differ
by strictly more than 0.11822813605538607. Test the cutoffs separately.
Count wrong targets and both classes of negative independently.

## Frozen inputs

The [notes](../../tests/recall/notes-012.json) have 112 documents
in four scopes, 80 distinct positive targets, 32 near negatives and
16 scope negatives. The [conversations](../../tests/recall/conversations-012.json)
have 24 sources, 167 exchanges and 96 distinct judged replies. The
long version has 1,703 exchanges and reuses the 96 questions. The
exports include a whole document for each conversation.

All digests are SHA-256. Encoded JSON contains machine timings.
For a timing-independent check, concatenate the raw little-endian
F32 bytes in document order followed by query order. Record the two
public vector fingerprints after encoding and before scoring them.

| Input | SHA-256 |
| --- | --- |
| Notes | `e23039c117733ec65c03e7956518e229421f33ff9734033da5f0053a2f0cbd91` |
| Notes encoded | `e8bbc13fad911d94a80a847a9024cffe0c196a4d1f25a12d5ced303bfeee5c43` |
| Notes coordinates | `3c8d0f1a7a9bd522457d1a87655f367518d3270fb7e8978bb0be4b3d28327685` |
| Conversation fixture | `705c678c075baaf04e1881d65be1c04b095cfbaca36d76bb3f1feaf1119dfea9` |
| Conversation export | `394039d3fb598c4930920909b1a1fd1deee6043e11278c3fdbae6af82cf5bbb5` |
| Conversations encoded | `63f01990896dc6af345f4b822ff9533f583a774e366be9765b1e2832eaa6e1c8` |
| Conversation coordinates | `a4d29a961482c73970e61cf874ac382475d0aa4ac8cbf7c05914dc2a23056757` |
| Long export | `4cee32ea2d189b2650a1e04e357ff1187480c2c6783496fb38c82a60017edc81` |
| Long encoded | `c3121db5aee34b8da0ac5ff212525fc49fe8c3b31b6a06b533f1af690878b587` |
| Long coordinates | `0a075e1a0302e79036077a11b16d09b2fc71146c541b0cdd42795ea254edbec0` |
| FiQA export | `30cc1da72064c6e9a13a5a774aab1ae358ac7630997c5bb812699012bc72b787` |
| SciDocs export | `08c33d1fc8a7b56c340ae4a0562998788273a192b3dd2861007e38abc5377741` |

### Public vectors, recorded before pretrained scoring

The public lexical and LSA runs and the fictional comparisons were
complete when these fingerprints became available. Both pretrained
public inputs still await scoring. Every document and question kept
its exported nonvector fields and received 768 finite coordinates with
nonzero norm. The model identifier is `eg2-ptl-048e219d702d23cf/search-v1`.
Use the two frozen binaries above for the comparison. Check the subsequent
packed cosine implementation separately against the candidate.

| Input | SHA-256 |
| --- | --- |
| FiQA encoded | `fc6235f4fc55474ad609a350ed58d24ae7ad05d24f6921034ffbc074299ce487` |
| FiQA coordinates | `37c5c648cb6ab8a0d8523bd997bd989b67eee5bc64625d4a84af90e590ad8e51` |
| SciDocs encoded | `36261a217e22355c0a8022491a60146f325407f96b39ff5769c660c19d9527c2` |
| SciDocs coordinates | `3748b0393ba22d60472611f8cede1ca1f6dcf5389b4e0b6d21a5aa5b28218a40` |
