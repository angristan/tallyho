//! Exhaustive score comparison for the two synthetic fixtures. Separate
//! from `read`: resolving every ID and sorting every hit would skew timing.
//! Run native-tantivy audit ROOT SCORES < REQUEST with ranked.blood's
//! request. Omit both ID fields for a dense, deletion-free fixture.
//! For mixed fixtures supply original_documents (live count to 10M) and
//! live_ids (path from cwd, one binary 0/1 byte per original ID starting at
//! d00000000; replacements stay live). Each score block uses that same
//! universe, including -1.0 for every deleted ID.
use super::{multifield, query, stored, Hits, Json, Result};
use serde_json::json;
use std::cell::RefCell;
use std::collections::{BTreeMap, HashMap};
use std::io::{self, BufReader, Read};
use tantivy::collector::{Count, TopDocs};
use tantivy::query::{Bm25StatisticsProvider, EnableScoring};
use tantivy::schema::Field;
use tantivy::Term;
use tantivy::{DocAddress, Index, Searcher, TantivyDocument};

// Weights are built separately for the traversal and each collector.
// Cache exactly the statistics Tantivy requests, including phrase terms.
struct Stats<'a> {
    searcher: &'a Searcher,
    docs: u64,
    tokens: RefCell<HashMap<Field, u64>>,
    df: RefCell<HashMap<Term, u64>>,
    overrides: &'a HashMap<Field, u64>,
}

impl Bm25StatisticsProvider for Stats<'_> {
    fn total_num_docs(&self) -> tantivy::Result<u64> {
        Ok(self.docs)
    }

    fn total_num_tokens(&self, field: Field) -> tantivy::Result<u64> {
        let mut tokens = self.tokens.borrow_mut();
        if let std::collections::hash_map::Entry::Vacant(slot) = tokens.entry(field) {
            slot.insert(self.searcher.total_num_tokens(field)?);
        }
        Ok(self
            .overrides
            .get(&field)
            .copied()
            .unwrap_or(tokens[&field]))
    }

    fn doc_freq(&self, term: &Term) -> tantivy::Result<u64> {
        let mut df = self.df.borrow_mut();
        if let Some(&n) = df.get(term) {
            return Ok(n);
        }
        let n = self.searcher.doc_freq(term)?;
        df.insert(term.clone(), n);
        Ok(n)
    }
}

impl Stats<'_> {
    fn report(&self) -> Json {
        let schema = self.searcher.schema();
        let mut native = BTreeMap::new();
        let mut effective = BTreeMap::new();
        for (&field, &n) in self.tokens.borrow().iter() {
            let name = schema.get_field_name(field);
            native.insert(name, n);
            effective.insert(name, self.overrides.get(&field).copied().unwrap_or(n));
        }
        let mut df = json!({});
        for (term, &n) in self.df.borrow().iter() {
            // The fixture only uses text and raw string term queries.
            df[schema.get_field_name(term.field())][term.value().as_str().unwrap()] = json!(n);
        }
        json!({"total_docs": self.docs, "total_num_tokens": native,
               "effective_token_totals": effective, "doc_freq": df})
    }
}

fn token_totals(searcher: &Searcher, request: &Json) -> Result<HashMap<Field, u64>> {
    let mut totals = HashMap::new();
    if let Some(value) = request.get("token_totals") {
        for (name, value) in value.as_object().ok_or("expected token_totals object")? {
            if !matches!(name.as_str(), "body" | "title") {
                return Err("expected body or title in token_totals".into());
            }
            let n = value
                .as_u64()
                .filter(|&n| n > 0)
                .ok_or("invalid token total")?;
            totals.insert(searcher.schema().get_field(name)?, n);
        }
    }
    Ok(totals)
}

struct Hit {
    th: f64,
    tv: f32,
    id: usize,
    rank: usize,
}

const MAX_DOCUMENTS: u64 = 10_000_000;
// Bound the address-to-ID map independently of the live ID universe.
// A deleted version still occupies a physical slot until a merge.
const MAX_PHYSICAL: u64 = 2 * MAX_DOCUMENTS;
const DELETED: u32 = u32::MAX;

fn check_slots(counts: impl Iterator<Item = u32>) -> Result<()> {
    let mut remaining = MAX_PHYSICAL;
    for count in counts {
        remaining = remaining
            .checked_sub(u64::from(count))
            .ok_or("too many physical document slots for audit")?;
    }
    Ok(())
}

#[test]
fn audit_budget_counts_deleted_slots_across_segments() {
    let n = MAX_DOCUMENTS as u32;
    assert!(check_slots([n, n].into_iter()).is_ok());
    assert!(check_slots([n, n, 1].into_iter()).is_err());
    assert!(check_slots([u32::MAX].into_iter()).is_err());
}

fn live_ids(request: &Json, live: u64) -> Result<Option<Vec<u8>>> {
    if !(1..=MAX_DOCUMENTS).contains(&live) {
        return Err("expected 1 to 10000000 live documents".into());
    }
    let n = &request["original_documents"];
    let path = &request["live_ids"];
    if n.is_null() && path.is_null() {
        return Ok(None);
    }
    let n = n
        .as_u64()
        .filter(|n| (live..=MAX_DOCUMENTS).contains(n))
        .ok_or("invalid original_documents")?;
    let file = std::fs::File::open(path.as_str().ok_or("expected live_ids path")?)?;
    let mut bits = Vec::with_capacity(n as usize);
    file.take(n + 1).read_to_end(&mut bits)?;
    if bits.len() != n as usize || bits.iter().any(|&b| b > 1) {
        return Err("expected one 0/1 byte per original ID".into());
    }
    Ok(Some(bits))
}

fn mapping(searcher: &Searcher, expected: Option<Vec<u8>>) -> Result<Vec<Vec<u32>>> {
    check_slots(searcher.segment_readers().iter().map(|sr| sr.max_doc()))?;
    let id = searcher.schema().get_field("id")?;
    let clean = expected.is_none();
    let mut pending = expected.unwrap_or_else(|| vec![1; searcher.num_docs() as usize]);
    let mut segments = Vec::new();
    for (segment, sr) in searcher.segment_readers().iter().enumerate() {
        if clean && sr.num_docs() != sr.max_doc() {
            return Err("expected a fixture without deletions".into());
        }
        // Scorers and collectors address physical slots, including gaps.
        let mut keys = vec![DELETED; sr.max_doc() as usize];
        for at in sr.doc_ids_alive() {
            let doc: TantivyDocument = searcher.doc(DocAddress::new(segment as u32, at))?;
            let key = stored(&doc, id)?.strip_prefix('d').ok_or("invalid ID")?;
            if key.len() != 8 || !key.bytes().all(|c| c.is_ascii_digit()) {
                return Err("expected eight digits".into());
            }
            let ord = key.parse::<usize>()?;
            if ord >= pending.len() || std::mem::replace(&mut pending[ord], 0) != 1 {
                return Err("out-of-range, unexpected or duplicate live ID".into());
            }
            keys[at as usize] = ord as u32;
        }
        segments.push(keys);
    }
    if pending.iter().any(|&b| b != 0) {
        return Err("missing live ID".into());
    }
    Ok(segments)
}

// Check the actual collector against the complete unpruned score list.
// Tantivy breaks ties by address, so it may return different IDs at the
// cutoff. Its top-only collector can also round an OR score differently.
fn check_page(
    page: &Hits,
    keys: &[Vec<u32>],
    hits: &[Hit],
    limit: usize,
    counted: Option<&HashMap<usize, f32>>,
) -> Result<((usize, f64), Option<Json>)> {
    if page.len() != limit.min(hits.len()) {
        return Err("wrong Tantivy page size".into());
    }
    let mut shown = HashMap::new();
    let mut previous = f32::INFINITY;
    for &(score, addr) in page {
        let id = keys[addr.segment_ord as usize][addr.doc_id as usize];
        if id == DELETED {
            return Err("deleted page hit".into());
        }
        let id = id as usize;
        if !score.is_finite() || score > previous || shown.insert(id, score).is_some() {
            return Err("invalid or duplicate page hit".into());
        }
        previous = score;
    }
    let mut lowest = f32::INFINITY;
    let mut highest_omitted = f32::NEG_INFINITY;
    let mut changed = 0;
    let mut witness = None;
    let mut max_delta = 0f64;
    for hit in hits {
        if let Some(score) = shown.remove(&hit.id) {
            if score != hit.tv {
                let counted = counted.ok_or("counted score disagrees with unpruned scorer")?;
                if score <= 0.0 || hit.tv <= 0.0 || score.to_bits().abs_diff(hit.tv.to_bits()) > 4 {
                    return Err("collector score disagrees with unpruned scorer".into());
                }
                changed += 1;
                // At a tied cutoff this ID may be absent from the counted page.
                if witness.is_none() {
                    if let Some(other) = counted.get(&hit.id) {
                        witness = Some(json!({
                            "id": format!("d{:08}", hit.id),
                            "counted_bits": other.to_bits(), "top_bits": score.to_bits()
                        }));
                    }
                }
                max_delta = max_delta.max((f64::from(score) - f64::from(hit.tv)).abs());
            }
            lowest = lowest.min(hit.tv);
        } else {
            highest_omitted = highest_omitted.max(hit.tv);
        }
    }
    if !shown.is_empty() || highest_omitted > lowest {
        return Err("nonmatching hit or better result omitted".into());
    }
    Ok(((changed, max_delta), witness))
}

type ScorePair = [(f64, f32, usize); 2];

fn summarize(hits: &mut [Hit], limit: usize) -> (Json, Option<ScorePair>) {
    let page = |hits: &[Hit], score: fn(&Hit) -> f64| {
        hits.iter()
            .take(limit)
            .map(|h| json!({"id": format!("d{:08}", h.id), "score": score(h)}))
            .collect::<Vec<_>>()
    };
    hits.sort_unstable_by(|a, b| b.tv.total_cmp(&a.tv).then(a.id.cmp(&b.id)));
    let tv_page = page(hits, |h| f64::from(h.tv));
    let mut groups = 0;
    let mut prev = None;
    let mut max_delta = 0f64;
    let mut exact_f64 = 0;
    let mut equal_f32 = 0;
    let mut max_f32_ulps = 0;
    for h in hits.iter_mut() {
        if prev != Some(h.tv) {
            prev = Some(h.tv);
            groups += 1;
        }
        h.rank = groups;
        let rounded = h.th as f32;
        exact_f64 += usize::from(h.th == f64::from(h.tv));
        equal_f32 += usize::from(rounded == h.tv);
        // Nonnegative scores have monotone bit patterns; normalize signed zero.
        max_f32_ulps = max_f32_ulps.max(rounded.abs().to_bits().abs_diff(h.tv.abs().to_bits()));
        max_delta = max_delta.max((h.th - f64::from(h.tv)).abs());
    }

    hits.sort_unstable_by(|a, b| b.th.total_cmp(&a.th).then(a.id.cmp(&b.id)));
    let mut reversed = 0u64;
    let mut strict = 0u64;
    let mut ties = 0u64;
    let mut tree = vec![0u64; groups + 1];
    let mut lowest = (0.0, f32::INFINITY, 0);
    let mut max_gap = 0.0;
    let mut witness = None;
    let mut first = None;
    let mut pos = 0;
    // The Fenwick tree counts prior hits by descending Tantivy score.
    // Query a whole group before inserting it to exclude Tallyho ties.
    for block in hits.chunk_by(|a, b| a.th == b.th) {
        for h in block {
            let gap = f64::from(h.tv) - f64::from(lowest.1);
            if gap > max_gap {
                first.get_or_insert([lowest, (h.th, h.tv, h.id)]);
                max_gap = gap;
                witness = Some((lowest, (h.th, h.tv, h.id)));
            }
            let prefix = |mut i: usize| {
                let mut sum = 0;
                while i > 0 {
                    sum += tree[i];
                    i &= i - 1;
                }
                sum
            };
            let at_least = prefix(h.rank);
            let equal = at_least - prefix(h.rank - 1);
            ties += equal;
            strict += pos - equal;
            reversed += pos - at_least;
        }
        for h in block {
            if h.tv < lowest.1 {
                lowest = (h.th, h.tv, h.id);
            }
            let mut i = h.rank;
            while i <= groups {
                tree[i] += 1;
                i += i & i.wrapping_neg();
            }
            pos += 1;
        }
    }
    let report = json!({
        "exact_f64": exact_f64, "equal_f32": equal_f32, "max_f32_ulps": max_f32_ulps,
        "count": hits.len(), "max_delta": max_delta, "strict_pairs": strict,
        "reversed": reversed, "tied_only_by_tv": ties,
        "max_inverted_tv_gap": max_gap, "witness": witness,
        "tallyho_page": page(hits, |h| h.th), "tantivy_page": tv_page
    });
    (report, first)
}

// Keep the actual traversal score. Seek just the two witness documents
// with individual clause weights; their addition order can differ in an OR.
fn reversal(
    pair: ScorePair,
    keys: &[Vec<u32>],
    clauses: &[Json],
    stats: &Stats<'_>,
) -> Result<Json> {
    let mut entries = Vec::new();
    for (th, tv, id) in pair {
        let (segment, doc) = keys
            .iter()
            .enumerate()
            .find_map(|(segment, ids)| {
                ids.iter()
                    .position(|&n| n == id as u32)
                    .map(|doc| (segment, doc as u32))
            })
            .ok_or("missing reversal ID")?;
        let searcher = stats.searcher;
        let mut bits = Vec::new();
        for clause in clauses {
            let field = searcher
                .schema()
                .get_field(clause["field"].as_str().ok_or("missing field")?)?;
            let q = super::text_clause(field, clause)?;
            let weight = q.weight(EnableScoring::enabled_from_statistics_provider(
                stats, searcher,
            ))?;
            let mut scorer = weight.scorer(searcher.segment_reader(segment as u32), 1.0)?;
            let score = if scorer.doc() <= doc && scorer.seek(doc) == doc {
                scorer.score()
            } else {
                0.0
            };
            bits.push(score.to_bits());
        }
        entries.push(json!({
            "id": format!("d{id:08}"), "th_score": th, "th_f32_bits": (th as f32).to_bits(),
            "tv_bits": tv.to_bits(), "clause_bits": bits
        }));
    }
    Ok(json!(entries))
}

pub fn audit(root: &str, data: &str) -> Result<Json> {
    let request: Json = serde_json::from_reader(io::stdin().lock())?;
    let index = Index::open_in_dir(root)?;
    let reader = index.reader()?;
    let file = BufReader::new(std::fs::File::open(data)?);
    let searcher = reader.searcher();
    let expected = live_ids(&request, searcher.num_docs())?;
    compare(&searcher, &request, expected, file)
}

fn compare(
    searcher: &Searcher,
    request: &Json,
    expected: Option<Vec<u8>>,
    mut file: impl Read,
) -> Result<Json> {
    let live = searcher.num_docs();
    let n = expected.as_ref().map_or(live as usize, Vec::len);
    let schema = searcher.schema();
    let body = schema.get_field("body")?;
    let overrides = token_totals(searcher, request)?;
    let mut unused = overrides.clone();
    let keys = mapping(searcher, expected)?;
    let mut reports = Vec::new();
    let queries = request["queries"]
        .as_array()
        .filter(|qs| !qs.is_empty())
        .ok_or("expected queries")?;
    for input in queries {
        if input.get("offset").is_some_and(|v| v.as_u64() != Some(0)) {
            return Err("expected zero offset".into());
        }
        let q = if schema.get_field("title").is_ok() {
            multifield::query(schema, input)?
        } else {
            query(body, input)?
        };
        let limit = input["limit"]
            .as_u64()
            .filter(|x| (1..=10000).contains(x))
            .ok_or("invalid limit")?;
        let limit = limit as usize;
        let clauses = input["clauses"].as_array().ok_or("missing clauses")?;
        let text = !clauses.is_empty();
        let single = input["tantivy_f32"] == true;
        let stats = Stats {
            searcher,
            docs: searcher.total_num_docs()?,
            tokens: RefCell::default(),
            df: RefCell::default(),
            overrides: &overrides,
        };
        let scoring = || EnableScoring::enabled_from_statistics_provider(&stats, searcher);
        let weight = q.weight(scoring())?;
        unused.retain(|field, _| !stats.tokens.borrow().contains_key(field));
        let mut bytes = [0; 8];
        file.read_exact(&mut bytes)?;
        let count = u64::from_le_bytes(bytes);
        if count > live {
            return Err("too many scores".into());
        }
        let mut scores = Vec::with_capacity(n);
        for _ in 0..n {
            file.read_exact(&mut bytes)?;
            let score = f64::from_le_bytes(bytes);
            if !score.is_finite() || (score < 0.0 && score != -1.0) {
                return Err("invalid score".into());
            }
            scores.push(score);
        }
        let mut hits = Vec::with_capacity(count as usize);
        for (sr, ids) in searcher.segment_readers().iter().zip(&keys) {
            let mut scorer = weight.scorer(sr, 1.0)?;
            while scorer.doc() != tantivy::TERMINATED {
                let id = ids[scorer.doc() as usize];
                if id == DELETED {
                    scorer.advance();
                    continue;
                }
                let id = id as usize;
                let tv = scorer.score();
                let th = std::mem::replace(&mut scores[id], -1.0);
                // Membership comes from the traversal and the -1 sentinel.
                // A very common term's single-precision IDF can be zero.
                if th < 0.0
                    || !tv.is_finite()
                    || tv < 0.0
                    || (!text && (th != 0.0 || tv != 0.0))
                    || (text && th == 0.0 && !single)
                {
                    return Err("unexpected match or invalid score".into());
                }
                hits.push(Hit {
                    th,
                    tv,
                    id,
                    rank: 0,
                });
                scorer.advance();
            }
        }
        if hits.len() as u64 != count || scores.iter().any(|&s| s != -1.0) {
            return Err("count or membership mismatch".into());
        }
        let collector = || TopDocs::with_limit(limit).order_by_score();
        let (page, total) =
            searcher.search_with_statistics_provider(q.as_ref(), &(collector(), Count), &stats)?;
        if total != hits.len() {
            return Err("wrong Tantivy count".into());
        }
        check_page(&page, &keys, &hits, limit, None)?;
        let top = searcher.search_with_statistics_provider(q.as_ref(), &collector(), &stats)?;
        let counted = page
            .iter()
            .map(|&(score, addr)| {
                (
                    keys[addr.segment_ord as usize][addr.doc_id as usize] as usize,
                    score,
                )
            })
            .collect();
        let (deltas, witness) = check_page(&top, &keys, &hits, limit, Some(&counted))?;
        let (mut report, first) = summarize(&mut hits, limit);
        report["first_reversal"] = match first {
            Some(pair) => reversal(pair, &keys, clauses, &stats)?,
            None => Json::Null,
        };
        report["tv_top_k_deltas"] = json!(deltas);
        report["tv_top_k_witness"] = json!(witness);
        report["tv_stats"] = stats.report();
        reports.push(report);
    }
    if !unused.is_empty() {
        return Err("unused token_totals field".into());
    }
    if file.read(&mut [0])? != 0 {
        return Err("trailing scores".into());
    }
    Ok(json!(reports))
}

#[test]
fn mixed_ranking_uses_only_live_versions() -> Result<()> {
    use tantivy::schema::{Schema, STORED, STRING, TEXT};
    use tantivy::{doc, Term};

    let mut schema = Schema::builder();
    let id = schema.add_text_field("id", STRING | STORED);
    let body = schema.add_text_field("body", TEXT);
    let index = Index::create_in_ram(schema.build());
    let mut writer = index.writer_with_num_threads(1, 20_000_000)?;
    writer.set_merge_policy(Box::new(tantivy::merge_policy::NoMergePolicy));
    for key in ["d00000000", "d00000001", "d00000002"] {
        writer.add_document(doc!(id => key, body => "test"))?;
    }
    writer.commit()?;
    for key in ["d00000000", "d00000001"] {
        writer.delete_term(Term::from_field_text(id, key));
    }
    writer.add_document(doc!(id => "d00000001", body => "other"))?;
    writer.commit()?;
    let searcher = index.reader()?.searcher();
    assert!(mapping(&searcher, None).is_err());
    assert!(mapping(&searcher, Some(vec![1, 0, 1])).is_err());
    assert!(mapping(&searcher, Some(vec![1, 1, 1])).is_err());
    let request = json!({"queries":[{"limit": 2, "clauses":[
        {"field":"body", "kind":"term", "text":"test"}
    ]}]});
    let mut scores = 1u64.to_le_bytes().to_vec();
    for score in [-1.0f64, -1.0, 1.0] {
        scores.extend(score.to_le_bytes());
    }
    let report = compare(&searcher, &request, Some(vec![0, 1, 1]), scores.as_slice())?;
    assert_eq!(report[0]["tantivy_page"][0]["id"], "d00000002");
    assert_eq!(report[0]["tv_stats"]["total_docs"], 4);
    assert_eq!(report[0]["tv_stats"]["doc_freq"]["body"]["test"], 3);
    scores[8..16].copy_from_slice(&1f64.to_le_bytes());
    assert!(compare(&searcher, &request, Some(vec![0, 1, 1]), scores.as_slice()).is_err());
    writer.add_document(doc!(id => "d00000002", body => "duplicate"))?;
    writer.commit()?;
    assert!(mapping(&index.reader()?.searcher(), Some(vec![0, 1, 1])).is_err());
    Ok(())
}

#[test]
fn all_short_rankings_agree_with_pairwise_comparison() {
    // Every way to give four IDs a score of 0, 1 or 2 in each engine.
    for mut pattern in 0..9u32.pow(4) {
        let mut hits: Vec<_> = (0..4)
            .map(|id| {
                let th = (pattern % 3) as f64;
                let tv = (pattern / 3 % 3) as f32;
                pattern /= 9;
                Hit {
                    th,
                    tv,
                    id,
                    rank: 0,
                }
            })
            .collect();
        let mut strict = 0;
        let mut reversed = 0;
        let mut ties = 0;
        let mut gap = 0f32;
        for a in &hits {
            for b in hits.iter().filter(|h| h.th < a.th) {
                if a.tv == b.tv {
                    ties += 1;
                } else {
                    strict += 1;
                }
                if a.tv < b.tv {
                    reversed += 1;
                    gap = gap.max(b.tv - a.tv);
                }
            }
        }
        let (report, first) = summarize(&mut hits, 4);
        assert_eq!(first.is_some(), reversed > 0);
        assert_eq!(report["strict_pairs"], strict);
        assert_eq!(report["reversed"], reversed);
        assert_eq!(report["tied_only_by_tv"], ties);
        assert_eq!(report["max_inverted_tv_gap"], gap);
        if gap == 0.0 {
            assert!(report["witness"].is_null());
        } else {
            let pair = &report["witness"];
            let [a, b] = [&pair[0], &pair[1]];
            assert!(a[0].as_f64() > b[0].as_f64());
            assert_eq!(
                b[1].as_f64().unwrap() - a[1].as_f64().unwrap(),
                f64::from(gap)
            );
            for entry in [a, b] {
                assert!(hits.iter().any(|h| entry == &json!([h.th, h.tv, h.id])));
            }
        }
        for key in ["tallyho_page", "tantivy_page"] {
            for pair in report[key].as_array().unwrap().windows(2) {
                let [a, b] = [&pair[0], &pair[1]];
                assert!(
                    a["score"].as_f64() > b["score"].as_f64()
                        || (a["score"] == b["score"] && a["id"].as_str() < b["id"].as_str())
                );
            }
        }
    }
}

#[test]
fn score_precision_and_collector_witness() -> Result<()> {
    let next = 1.0f32.next_up();
    let mut hits = [
        Hit {
            th: 1.0,
            tv: 1.0,
            id: 0,
            rank: 0,
        },
        Hit {
            th: 1.0 + f64::EPSILON,
            tv: 1.0,
            id: 1,
            rank: 0,
        },
        Hit {
            th: 1.0,
            tv: next,
            id: 2,
            rank: 0,
        },
        Hit {
            th: -0.0,
            tv: 0.0,
            id: 3,
            rank: 0,
        },
    ];
    let (report, first) = summarize(&mut hits, 4);
    let [(high, _, _), (low, _, _)] = first.unwrap();
    assert!(high > low && high as f32 == low as f32);
    assert_eq!(report["exact_f64"], 2);
    assert_eq!(report["equal_f32"], 3);
    assert_eq!(report["max_f32_ulps"], 1);
    let top = vec![(next, DocAddress::new(0, 0))];
    let keys = [vec![0]];
    let counted = HashMap::from([(0, 1.0)]);
    let hit = hits.iter().find(|h| h.id == 0).unwrap();
    let one = std::slice::from_ref(hit);
    assert!(check_page(&top, &keys, one, 1, None).is_err());
    let (_, witness) = check_page(&top, &keys, one, 1, Some(&counted))?;
    assert_eq!(
        witness.unwrap(),
        json!({
            "id":"d00000000", "top_bits":next.to_bits(), "counted_bits":1f32.to_bits()
        })
    );
    Ok(())
}

#[test]
fn audit_overrides_only_requested_bm25_fields() -> Result<()> {
    use tantivy::doc;
    use tantivy::schema::{Schema, STORED, STRING, TEXT};
    let mut schema = Schema::builder();
    let id = schema.add_text_field("id", STRING | STORED);
    let body = schema.add_text_field("body", TEXT);
    schema.add_text_field("title", TEXT);
    let index = Index::create_in_ram(schema.build());
    let mut writer = index.writer_with_num_threads(1, 20_000_000)?;
    writer.add_document(doc!(id => "d00000000", body => "a b"))?;
    writer.add_document(doc!(id => "d00000001", body => "a b c"))?;
    writer.commit()?;
    let searcher = index.reader()?.searcher();
    let mut request = json!({"queries":[{"limit":2, "tantivy_norms":true, "clauses":[
        {"field":"body","kind":"phrase","text":"a b"},
        {"field":"body","kind":"term","text":"a"}
    ]}]});
    let mut scores = 2u64.to_le_bytes().to_vec();
    scores.extend(1f64.to_le_bytes());
    scores.extend(2f64.to_le_bytes());
    let run = |req: &Json| compare(&searcher, req, None, scores.as_slice());
    let native = run(&request)?;
    let mut zero = scores.clone();
    zero[8..16].copy_from_slice(&0f64.to_le_bytes());
    assert!(compare(&searcher, &request, None, zero.as_slice()).is_err());
    let mut single = request.clone();
    single["queries"][0]["tantivy_f32"] = json!(true);
    let report = compare(&searcher, &single, None, zero.as_slice())?;
    assert_eq!(report[0]["count"], 2);
    assert_eq!(report[0]["tallyho_page"][1]["score"], 0.0);
    zero[8..16].copy_from_slice(&(-1f64).to_le_bytes());
    assert!(compare(&searcher, &single, None, zero.as_slice()).is_err());
    request["token_totals"] = json!({"body":50});
    let changed = run(&request)?;
    assert_ne!(native[0]["tantivy_page"], changed[0]["tantivy_page"]);
    assert_eq!(
        changed[0]["tv_stats"],
        json!({
            "total_docs":2, "total_num_tokens":{"body":5}, "effective_token_totals":{"body":50},
            "doc_freq":{"body":{"a":2,"b":2}}
        })
    );
    let pair = &changed[0]["first_reversal"];
    assert_eq!(pair[0]["id"], "d00000001");
    for i in 0..2 {
        let sum: f32 = pair[i]["clause_bits"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| f32::from_bits(v.as_u64().unwrap() as u32))
            .sum();
        assert_eq!(pair[i]["tv_bits"], sum.to_bits());
    }
    for bad in [
        json!(null),
        json!([]),
        json!({"body":0}),
        json!({"body":-1}),
        json!({"body":1.5}),
        json!({"id":4}),
        json!({"other":2}),
        json!({"title":1}),
    ] {
        request["token_totals"] = bad;
        assert!(run(&request).is_err());
    }
    Ok(())
}
