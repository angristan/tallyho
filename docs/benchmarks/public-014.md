# Public retrieval checks for Tallyho 0.14

For general search, start with the original BM25 clauses. The optional
question clauses improved nDCG@10 on NFCorpus (0.30618 → 0.31538), came
close on SciFact and SciDocs, and reduced it on FiQA and ArguAna.
Recall at 100 improved on all five test collections except ArguAna.

The [local sketch](../lsa.md#try-a-lexical-sketch) ranked more relevant
documents near the top than local LSA on every collection. It beat
original BM25 on nDCG@10 only on ArguAna (0.46610 → 0.50559). There,
fusing the sketch with the question clauses reduced nDCG@10 to 0.47125.
On NFCorpus, the same fusion improved recall at 100 over original BM25
(0.2360 → 0.2532) while reducing nDCG@10 to 0.3019. The sketch also
increased storage and the work per exhaustive vector search.

These are familiar BEIR collections. We used NFCorpus development during
design. The five test splits measure retrieval against existing relevance
judgments. For false returns, abstentions, translations and citation
selection, see [the separate fictional studies](retrieval-014.md).
The [full results](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/public-014.json) include input and ranking hashes,
index sizes, promotion counts and additional fusion settings.
See [final validation](validation-014.md#what-changed-after-the-retrieval-freezes)
for the replay after the two frozen comparisons.

## Lexical retrieval

Each cell gives **nDCG@10 / MRR@5 / recall@100**. `Q` means
[question clauses](../hybrid.md#search-short-notes-without-a-vector).
Original BM25 reproduced the 0.13 ranking digest in both builds.
The first and follow-up runs use the same Q ranking before evidence
selection. The last two columns include lexical evidence selection.

| Collection | Original BM25 | Q BM25 | Q evidence, first | Q evidence, follow-up |
| --- | ---: | ---: | ---: | ---: |
| NFCorpus | 0.30618 / 0.50624 / 0.23596 | 0.31538 / 0.50531 / 0.23953 | 0.31538 / 0.50531 / 0.23953 | 0.31538 / 0.50531 / 0.23953 |
| SciFact | 0.66345 / 0.62328 / 0.88256 | 0.66310 / 0.61822 / 0.89589 | 0.66969 / 0.62711 / 0.89589 | 0.66969 / 0.62711 / 0.89589 |
| FiQA | 0.23734 / 0.28274 / 0.50899 | 0.23160 / 0.27114 / 0.54075 | 0.23134 / 0.27037 / 0.54075 | 0.23134 / 0.27037 / 0.54075 |
| SciDocs | 0.15102 / 0.25755 / 0.34775 | 0.15004 / 0.25035 / 0.35670 | 0.15016 / 0.25085 / 0.35670 | 0.15016 / 0.25085 / 0.35670 |
| ArguAna (1,401) | 0.46610 / 0.35817 / 0.94932 | 0.42072 / 0.31250 / 0.92648 | 0.41544 / 0.30534 / 0.92648 | 0.41544 / 0.30534 / 0.92648 |
| ArguAna (1,406) | 0.46444 / 0.35690 / 0.94595 | 0.41922 / 0.31139 / 0.92319 | 0.41396 / 0.30426 / 0.92319 | 0.41396 / 0.30426 / 0.92319 |
| NFCorpus dev | 0.26752 / 0.46434 / 0.20427 | 0.28695 / 0.48741 / 0.21578 | 0.28689 / 0.48689 / 0.21578 | 0.28689 / 0.48689 / 0.21578 |

## Local vectors and fusion

Each cell uses the same three measures. **Default** is reciprocal rank
fusion with equal weights and constant 60. The two **evidence** columns
use a 1:6 lexical-to-vector ratio and constant 1, then apply evidence
selection. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/public-014.json) also give the 1:6 result before
that selection, weighted 1:2 RRF and 1:4 relative fusion. Each branch
contributes up to 100 hits. All vector searches are exhaustive.

`Original LSA` uses the 0.14 implementation with the original clauses.
The first candidate changed evidence selection even for this control.
Its ranking digest differed from 0.13 on FiQA, SciDocs and ArguAna;
only ArguAna's aggregate measures changed (evidence nDCG@10
0.16404 → 0.16378, MRR@5 0.09247 → 0.09211). The follow-up restored
the original `Auto` ranking. The digests omit answer decisions.
The 0.13 result appears in both comparison columns for reference.

| Collection | Run | Vector | Default | Evidence, first | Evidence, follow-up |
| --- | --- | ---: | ---: | ---: | ---: |
| NFCorpus | 0.13 LSA | 0.10389 / 0.18999 / 0.16210 | 0.21925 / 0.36202 / 0.26781 | 0.12508 / 0.21533 / 0.24863 | 0.12508 / 0.21533 / 0.24863 |
|  | Original LSA | 0.10389 / 0.18999 / 0.16210 | 0.21925 / 0.36202 / 0.26781 | 0.12508 / 0.21533 / 0.24863 | 0.12508 / 0.21533 / 0.24863 |
|  | Q LSA | 0.10389 / 0.18999 / 0.16210 | 0.22471 / 0.36904 / 0.27402 | 0.12582 / 0.22203 / 0.25234 | 0.12582 / 0.22203 / 0.25234 |
|  | Q sketch | 0.25197 / 0.41042 / 0.24083 | 0.30192 / 0.49592 / 0.25319 | 0.26126 / 0.41331 / 0.24763 | 0.26126 / 0.41331 / 0.24763 |
| SciFact | 0.13 LSA | 0.09244 / 0.07178 / 0.44072 | 0.27280 / 0.18861 / 0.89133 | 0.20331 / 0.15000 / 0.86433 | 0.20331 / 0.15000 / 0.86433 |
|  | Original LSA | 0.09244 / 0.07178 / 0.44072 | 0.27280 / 0.18861 / 0.89133 | 0.20331 / 0.15000 / 0.86433 | 0.20331 / 0.15000 / 0.86433 |
|  | Q LSA | 0.09244 / 0.07178 / 0.44072 | 0.28967 / 0.20017 / 0.89133 | 0.21062 / 0.15267 / 0.85667 | 0.21062 / 0.15267 / 0.85667 |
|  | Q sketch | 0.58669 / 0.54572 / 0.83922 | 0.62678 / 0.58394 / 0.90422 | 0.61944 / 0.57633 / 0.88089 | 0.61944 / 0.57633 / 0.88089 |
| FiQA | 0.13 LSA | 0.00779 / 0.00851 / 0.06357 | 0.12050 / 0.11687 / 0.45719 | 0.01356 / 0.00872 / 0.35549 | 0.01356 / 0.00872 / 0.35549 |
|  | Original LSA | 0.00779 / 0.00851 / 0.06357 | 0.12050 / 0.11687 / 0.45719 | 0.01356 / 0.00872 / 0.35549 | 0.01356 / 0.00872 / 0.35549 |
|  | Q LSA | 0.00779 / 0.00851 / 0.06357 | 0.12319 / 0.12055 / 0.45701 | 0.01340 / 0.00903 / 0.35062 | 0.01340 / 0.00903 / 0.35062 |
|  | Q sketch | 0.14832 / 0.17827 / 0.45447 | 0.20648 / 0.23832 / 0.52677 | 0.16210 / 0.18300 / 0.49028 | 0.16210 / 0.18300 / 0.49028 |
| SciDocs | 0.13 LSA | 0.01739 / 0.02967 / 0.10393 | 0.08019 / 0.12843 / 0.31797 | 0.02271 / 0.03205 / 0.23650 | 0.02271 / 0.03205 / 0.23650 |
|  | Original LSA | 0.01739 / 0.02967 / 0.10393 | 0.08019 / 0.12843 / 0.31797 | 0.02271 / 0.03205 / 0.23650 | 0.02271 / 0.03205 / 0.23650 |
|  | Q LSA | 0.01739 / 0.02967 / 0.10393 | 0.08050 / 0.12757 / 0.32445 | 0.02338 / 0.03170 / 0.23835 | 0.02338 / 0.03170 / 0.23835 |
|  | Q sketch | 0.12575 / 0.21182 / 0.32672 | 0.14681 / 0.24953 / 0.36280 | 0.13055 / 0.21523 / 0.33842 | 0.13055 / 0.21523 / 0.33842 |
| ArguAna (1,401) | 0.13 LSA | 0.12518 / 0.08255 / 0.60457 | 0.30253 / 0.21124 / 0.94718 | 0.16404 / 0.09247 / 0.87081 | 0.16404 / 0.09247 / 0.87081 |
|  | Original LSA | 0.12518 / 0.08255 / 0.60457 | 0.30253 / 0.21124 / 0.94718 | 0.16378 / 0.09211 / 0.87081 | 0.16404 / 0.09247 / 0.87081 |
|  | Q LSA | 0.12518 / 0.08255 / 0.60457 | 0.30682 / 0.21242 / 0.92719 | 0.15990 / 0.08967 / 0.85225 | 0.15990 / 0.08967 / 0.85225 |
|  | Q sketch | 0.50559 / 0.39682 / 0.96146 | 0.47125 / 0.36148 / 0.96360 | 0.49958 / 0.38872 / 0.96288 | 0.49931 / 0.38837 / 0.96288 |
| ArguAna (1,406) | 0.13 LSA | 0.12474 / 0.08225 / 0.60242 | 0.30146 / 0.21049 / 0.94381 | 0.16346 / 0.09214 / 0.86771 | 0.16346 / 0.09214 / 0.86771 |
|  | Original LSA | 0.12474 / 0.08225 / 0.60242 | 0.30146 / 0.21049 / 0.94381 | 0.16320 / 0.09179 / 0.86771 | 0.16346 / 0.09214 / 0.86771 |
|  | Q LSA | 0.12474 / 0.08225 / 0.60242 | 0.30573 / 0.21166 / 0.92390 | 0.15933 / 0.08936 / 0.84922 | 0.15933 / 0.08936 / 0.84922 |
|  | Q sketch | 0.50379 / 0.39541 / 0.95804 | 0.46958 / 0.36019 / 0.96017 | 0.49780 / 0.38734 / 0.95946 | 0.49754 / 0.38698 / 0.95946 |
| NFCorpus dev | 0.13 LSA | 0.08444 / 0.15129 / 0.13851 | 0.18238 / 0.32208 / 0.22831 | 0.09764 / 0.16873 / 0.20162 | 0.09764 / 0.16873 / 0.20162 |
|  | Original LSA | 0.08444 / 0.15129 / 0.13851 | 0.18238 / 0.32208 / 0.22831 | 0.09764 / 0.16873 / 0.20162 | 0.09764 / 0.16873 / 0.20162 |
|  | Q LSA | 0.08444 / 0.15129 / 0.13851 | 0.19003 / 0.32967 / 0.23561 | 0.10142 / 0.17239 / 0.21022 | 0.10142 / 0.17239 / 0.21022 |
|  | Q sketch | 0.23148 / 0.41806 / 0.21865 | 0.26835 / 0.47456 / 0.23712 | 0.23982 / 0.42023 / 0.22759 | 0.23982 / 0.42023 / 0.22759 |

## What the runs cost

Sizes are verified index bytes divided by 1,048,576, including text
and metadata. Each model trains on 2,048 evenly spaced documents from
the same input, combining title and body. LSA used 16 F64 coordinates;
the sketch used 2,048 I8 coordinates. The runs used no pretrained model.

| Collection | Documents | Questions | Missing LSA projections | BM25 MiB | LSA MiB | Sketch MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| NFCorpus | 3,633 | 323 | 34 | 5.77 | 7.35 | 21.05 |
| SciFact | 5,183 | 300 | 0 | 7.66 | 9.93 | 29.51 |
| FiQA | 57,638 | 648 | 0 | 51.73 | 77.71 | 294.90 |
| SciDocs | 25,657 | 1,000 | 0 | 31.31 | 42.90 | 140.10 |
| ArguAna (1,401) | 8,674 | 1,401 | 0 | 10.08 | 13.83 | 46.61 |
| NFCorpus dev | 3,633 | 323 | 33 | 5.77 | 7.35 | 21.05 |

No sketch query lacked a projection. For missing LSA projections the
vector page was empty and fusion used the lexical page. Q still ran
lexical evidence checks. No run reported a skipped evidence check.
We kept every question in each mean, including missing projections.

## Reproduce

1. Use 0.13 `13a6a31`, the [first candidate](retrieval-014-candidate.md)
   `f6e50bf` and [follow-up](retrieval-014-follow-up.md) `34741d2`.
   Keep each revision's own `bench/` driver. Use only the toolchain
   and flags from the [historical build recipe](performance-013.md#reproduce):
   Blood 0.0.23, generic x86-64 Linux, static musl,
   `--release --opt 3 --lto off`. The [data](https://github.com/angristan/tallyho/blob/507d6cab2cb7bb8f5229b0fedd99ddae9749f470/docs/benchmarks/public-014.json) give full
   revisions and binary hashes.
2. Follow the [archive and export instructions](../recall-benchmark.md#run-a-fixture)
   for each input. ArguAna excludes each query's own ID, truncates
   lexical analysis to 256 tokens and passes the entire text to the
   encoder. Five of 1,406 targets are absent. The second row for ArguAna
   counts those as misses by multiplying each mean by 1,401/1,406.
   FiQA retains all 38 blank documents, including a judged positive.
   NFCorpus development omits one question duplicated in test.
3. For each candidate, set `old` and `candidate` to the two static
   benchmark executables, `input` to one export and `work` to a new
   private directory. Use the 0.14 [checker](../../tests/recall/report.py).
   It recomputes the metrics from ranked IDs and judgments. It checks
   lexical scores and order within each clause plan, and compares exact
   vector ID order across runs with the same model, dimensions and storage.

```bash
set -euo pipefail
reports=()
for version in old candidate; do
  forms=(lexical lsa)
  if [[ $version == candidate ]]; then
    forms+=(questions-lexical questions-lsa questions-sketch-2048)
  fi
  for form in "${forms[@]}"; do
    IFS=- read -ra args <<< "$form"
    out="$work/$version-$form.json"
    "${!version}" --recall "${args[@]}" < "$input" > "$out"
    reports+=("$out")
  done
done
python3 -ISB tests/recall/report.py "$input" "${reports[@]}" > "$work/checked.json"
```

### Check the lexical comparison

To inspect the five test splits without downloading any datasets,
run this from the repository root. The two columns of changes are
question clauses minus original clauses, before evidence selection.
ArguAna uses the 1,401 reachable questions here.

```sh
git show 507d6cab2cb7bb8f5229b0fedd99ddae9749f470:docs/benchmarks/public-014.json |
jq '
  .datasets | to_entries[] | select(.key != "nfcorpus-dev") |
  .value.follow_up as $runs |
  $runs["plain-lexical"].metrics.lexical as $original |
  $runs["questions-lexical"].metrics.lexical as $q |
  {collection:.key, ndcg10:($q[0] - $original[0]), recall100:($q[2] - $original[2])}
'
```
