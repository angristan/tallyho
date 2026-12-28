# Tallyho 0.16 on public retrieval tasks

For general search, start with the original BM25 clauses. The
[Support clauses](../retrieval/hybrid.md#check-for-local-support) gave mixed
results: better early ranking on some collections, lower scores on
others. Where recall matters more, compare the [local sketch](../retrieval/lsa.md#try-a-lexical-sketch)
with BM25 on representative queries. Both can run on the indexed text
alone.

These are **document relevance** judgments. They tell us whether a
search found a relevant document, with no labels for which reply to
cite or whether to show an answer. See the [fictional study](retrieval-016.md)
for those decisions.

[Frozen comparisons and paired changes](public-016.json) ·
[Correction replay](public-replay-016.json) ·
[Candidate and parameters](retrieval-016-candidate.md#public-ranking-controls)

## Lexical retrieval

Each score cell gives **nDCG@10 / MRR@5 / recall@100**. The first
metric discounts lower ranks and uses the judgment grade as the gain.
The second gives zero when the first five results miss. The last is
the mean fraction of relevant documents found for each question.

`Auto` searches the analyzed words. `Questions` changes term weights
and adds variants. `Support` starts with question clauses and adds
nearby term pairs and further variants. The table uses the **lexical**
page before any evidence preference. The last column counts questions
on which `Support` raised or lowered nDCG@10 relative to `Auto`. The
remaining questions tied. Paired counts use unrounded scores.

| Export | Auto | Questions | Support | Gained / lost |
| --- | ---: | ---: | ---: | ---: |
| NFCorpus | 0.30618 / 0.50624 / 0.23596 | 0.31538 / 0.50531 / 0.23953 | 0.31543 / 0.50733 / 0.24123 | 76 / 64 |
| SciFact | 0.66345 / 0.62328 / 0.88256 | 0.66310 / 0.61822 / 0.89589 | 0.66787 / 0.62900 / 0.89256 | 31 / 43 |
| ArguAna (1,401) | 0.46610 / 0.35817 / 0.94932 | 0.42072 / 0.31250 / 0.92648 | 0.42950 / 0.31966 / 0.93219 | 298 / 437 |
| ArguAna (1,406) | 0.46444 / 0.35690 / 0.94595 | 0.41922 / 0.31139 / 0.92319 | 0.42797 / 0.31853 / 0.92888 | — |
| FiQA | 0.23734 / 0.28274 / 0.50899 | 0.23160 / 0.27114 / 0.54075 | 0.23423 / 0.26867 / 0.53908 | 135 / 135 |
| SciDocs | 0.15102 / 0.25755 / 0.34775 | 0.15004 / 0.25035 / 0.35670 | 0.15580 / 0.25898 / 0.36260 | 227 / 193 |
| Android | 0.39164 / 0.38650 / 0.67542 | 0.37288 / 0.35885 / 0.68039 | 0.38230 / 0.37613 / 0.67849 | 96 / 119 |
| Webmasters | 0.32098 / 0.31387 / 0.58210 | 0.29807 / 0.28511 / 0.57734 | 0.31824 / 0.31159 / 0.57673 | 53 / 54 |
| NFCorpus dev | 0.26752 / 0.46434 / 0.20427 | 0.28695 / 0.48741 / 0.21578 | 0.28840 / 0.48184 / 0.21628 | 87 / 53 |

`Support` raised lexical nDCG@10 relative to `Auto` on NFCorpus,
SciFact and SciDocs. It lowered it on the four other test exports.
FiQA shows why the choice depends on the use case: recall rose from
0.50899 to 0.53908, but MRR@5 fell from 0.28274 to 0.26867. On
ArguAna, all three metrics fell. Adding support clauses recovered
some of the loss from `Questions` there. On the two Stack Exchange
forums, `Support` beat `Questions` on early ranking and still trailed
`Auto`.

On SciFact, 31 questions gained and 43 lost, even as mean nDCG@10
rose. Larger gains on fewer questions can move the mean. On FiQA the
numbers of gains and losses tied at 135 each.

NFCorpus development is the eighth export. We used it while choosing
the rules, so it is excluded from that count. These are descriptive
comparisons; very small differences can come from individual queries.

## Local vectors and fusion

Each model fits 2,048 evenly spaced documents from the input. LSA
stores 16 F64 coordinates, the sketch 2,048 I8 coordinates. We used
exact vector search and the default reciprocal rank fusion: equal
weights, a rank constant of 60 and 100 candidates per branch. No
pretrained weights or approximate graph enter these runs. Vector
order is the same across the three lexical plans.

The columns use the same three metrics as above. The
[full data](public-016.json) include `Questions` with fusion,
alternative weights, relative scores, evidence preferences and
the first-hit rule.

| Export | Model | Vector alone | Auto + vector | Support + vector |
| --- | ---: | ---: | ---: | ---: |
| NFCorpus | LSA | 0.10389 / 0.18999 / 0.16210 | 0.21925 / 0.36202 / 0.26781 | 0.22552 / 0.37167 / 0.27412 |
|  | Sketch | 0.25197 / 0.41042 / 0.24083 | 0.29795 / 0.48266 / 0.24984 | 0.30456 / 0.49613 / 0.25348 |
| SciFact | LSA | 0.09244 / 0.07178 / 0.44072 | 0.27280 / 0.18861 / 0.89133 | 0.29465 / 0.20561 / 0.88967 |
|  | Sketch | 0.58669 / 0.54572 / 0.83922 | 0.62802 / 0.58344 / 0.89922 | 0.62971 / 0.58178 / 0.90089 |
| ArguAna (1,401) | LSA | 0.12518 / 0.08255 / 0.60457 | 0.30253 / 0.21124 / 0.94718 | 0.30816 / 0.21393 / 0.93433 |
|  | Sketch | 0.50559 / 0.39682 / 0.96146 | 0.49391 / 0.38798 / 0.96717 | 0.47973 / 0.36548 / 0.96288 |
| ArguAna (1,406) | LSA | 0.12474 / 0.08225 / 0.60242 | 0.30146 / 0.21049 / 0.94381 | 0.30707 / 0.21317 / 0.93101 |
|  | Sketch | 0.50379 / 0.39541 / 0.95804 | 0.49215 / 0.38661 / 0.96373 | 0.47802 / 0.36418 / 0.95946 |
| FiQA | LSA | 0.00779 / 0.00851 / 0.06357 | 0.12050 / 0.11687 / 0.45719 | 0.12001 / 0.11384 / 0.46551 |
|  | Sketch | 0.14832 / 0.17827 / 0.45447 | 0.20609 / 0.24218 / 0.53434 | 0.20456 / 0.23678 / 0.53864 |
| SciDocs | LSA | 0.01739 / 0.02967 / 0.10393 | 0.08019 / 0.12843 / 0.31797 | 0.08304 / 0.13240 / 0.32698 |
|  | Sketch | 0.12575 / 0.21182 / 0.32672 | 0.14802 / 0.25508 / 0.35965 | 0.14937 / 0.25333 / 0.36595 |
| Android | LSA | 0.05942 / 0.05424 / 0.23178 | 0.22413 / 0.19242 / 0.64033 | 0.22585 / 0.19812 / 0.64037 |
|  | Sketch | 0.34851 / 0.34032 / 0.69243 | 0.39172 / 0.38202 / 0.71268 | 0.37984 / 0.37175 / 0.70258 |
| Webmasters | LSA | 0.04121 / 0.03659 / 0.22028 | 0.17857 / 0.14832 / 0.55795 | 0.18419 / 0.15649 / 0.53292 |
|  | Sketch | 0.26480 / 0.25534 / 0.59225 | 0.31316 / 0.30471 / 0.60502 | 0.30934 / 0.29993 / 0.59584 |
| NFCorpus dev | LSA | 0.08444 / 0.15129 / 0.13851 | 0.18238 / 0.32208 / 0.22831 | 0.19187 / 0.33251 / 0.23414 |
|  | Sketch | 0.23148 / 0.41806 / 0.21865 | 0.26211 / 0.47074 / 0.23605 | 0.27245 / 0.47905 / 0.23575 |

**Fusing the sketch with `Auto` increased recall@100 on all seven
test exports.** The largest gain was on Android, from 0.67542 to
0.71268, with little change in nDCG@10. On ArguAna the sketch alone
scored 0.50559 on nDCG@10, ahead of both `Auto` (0.46610) and the
fusion (0.49391). On FiQA, fusion raised recall but reduced nDCG@10
to 0.20609. Fusing LSA with `Auto` lowered nDCG@10 across the test
exports.

## Index size and fallback

The complete index with the sketch took 3.65 to 6.82 times the space
of the lexical index. MiB here means 1,048,576 bytes. Each model column
includes the text index. `Missing LSA` counts questions for which the
model produced no query vector. The evidence check fell back to
lexical search, which could return an empty page. On NFCorpus test,
25 of 34 `Auto` fallbacks and 16 of 34 `Support` fallbacks returned
`NoMatch`. The sketch projected every query.

| Export | Documents | Queries | Missing LSA | Lexical MiB | With LSA | With sketch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| NFCorpus | 3,633 | 323 | 34 | 5.77 | 7.35 | 21.05 |
| SciFact | 5,183 | 300 | 0 | 7.66 | 9.93 | 29.51 |
| ArguAna (1,401) | 8,674 | 1,401 | 0 | 10.08 | 13.83 | 46.61 |
| FiQA | 57,638 | 648 | 0 | 51.73 | 77.71 | 294.90 |
| SciDocs | 25,657 | 1,000 | 0 | 31.31 | 42.90 | 140.10 |
| Android | 22,998 | 699 | 0 | 16.53 | 26.79 | 112.75 |
| Webmasters | 17,405 | 506 | 0 | 14.13 | 21.94 | 87.07 |
| NFCorpus dev | 3,633 | 323 | 33 | 5.77 | 7.35 | 21.05 |

## After the freeze

We replayed `Support` with lexical search and LSA after fixing how
the evidence check handles Unicode, identifiers and requested values.
The [replay](public-replay-016.json) covers 16 reports, two for each
of the eight exports. **Every lexical, vector and fusion ranking stayed
the same.** The final reader at `cc5cedf` reproduced all 16 corrected
reports after removing timings. We did not repeat the sketch runs.

Of 10,400 query records, 118 changed, covering 76 distinct questions.
The answer decision changed on 117 records, 110 of them on Android.
Eleven switched to `Show` and two switched away. The relevance labels
cannot tell us which decision was right.

The other change was an evidence preference on ArguAna question
`test-free-speech-debate-magghbcrg-con02a` with LSA. Removing the
`Earlier` promotion swapped the first two hits. The only judged target
was outside the first 100 in both cases. The answer stayed `Weak`.
All three reported relevance metrics were unchanged for every query,
including on the evidence page.

## Reproduce

Use the [pinned BEIR exports](methods/recall.md#run-a-fixture)
and the [static benchmarks](methods/search.md#prepare-the-workspace) from
`dda0bc08efd5b9627a820177cd05989bdc81c450` and
`9725ffe6171f2cd3b1036166316121208f380747`. Run the export and
[validation](../../tests/recall/report.py) tools from the 0.16 checkout.
The host ran both builds with Blood 0.0.23 on Linux x86-64.
`public-016.json` includes hashes of all eight exports, both binaries
and the per-query results. We checked 120 reports covering 78,000
query records. All 36 ranking fingerprints shared with the
[0.15 comparison](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/public-015.json) matched. The `Auto` and `Questions`
controls agreed across builds in all 48 comparisons. For three exports
we resumed the missing runs after a FiQA sketch timeout, keeping the
same inputs, flags and executables.

- We used NFCorpus development while designing the rules. Its export
  excludes a question that duplicates a test question. Keep the two
  splits separate.
- ArguAna excludes each query's own document in both branches. Lexical
  search keeps the first 256 analyzed terms. Vector search uses the
  full text. The archive lacks the sole target of five questions. The
  1,401-query row uses the reachable targets. The 1,406-query row
  includes five zeros, multiplying each mean by 1,401 / 1,406.
- FiQA retains all 38 blank texts and keeps the query and document ID
  spaces separate. SciDocs includes zero-grade judgments; only positive
  grades count toward recall.
- Android and Webmasters are separate CQADupStack subforums. We
  verified the three ZIP members for each. The two results do not
  represent the whole collection.

Point `old` and `new` at the two `bench-static` executables. Set
`exports` to the input directory and `work` to a new private directory.
Each invocation builds its own index. Allow enough time and disk space
for all 15 reports per export, particularly the FiQA sketch runs.

```bash
set -euo pipefail
export BLOOD_THREADS=4
for name in nfcorpus-dev nfcorpus scifact arguana fiqa scidocs \
            cqadupstack-android cqadupstack-webmasters; do
  input="$exports/$name.json"
  mkdir "$work/$name"
  for version in old new; do
    binary=$old
    plans=(auto questions)
    if [[ $version == new ]]; then
      binary=$new
      plans+=(support)
    fi
    reports=()
    for model in lexical lsa sketch-2048; do
      args=("$model")
      if [[ $model == sketch-2048 ]]; then args=(sketch 2048); fi
      for plan in "${plans[@]}"; do
        report="$work/$name/$version-$plan-$model.json"
        "$binary" --recall "$plan" "${args[@]}" < "$input" > "$report"
        reports+=("$report")
      done
    done
    python3 -ISB tests/recall/report.py "$input" "${reports[@]}" \
      > "$work/$name/$version-checked.json"
  done
done
```

For the correction replay use only `support` with `lexical` and `lsa`
at `4b5a00d50cdddef09d153d71f0d730fe02bd7469`. Use new output paths.
For each question, compare the ordered hits and the answer decision
separately. The ranking hash excludes the answer; the normalized report
hash includes it. See [the definitions](methods/recall.md).
