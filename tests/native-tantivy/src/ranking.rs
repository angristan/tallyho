//! Exhaustive score comparison for the two synthetic fixtures. Separate
//! from `read`: resolving every ID and sorting every hit would skew timing.
use super::{multifield, query, stored, Hits, Json, Result};
use serde_json::json;
use std::io::{self, BufReader, Read};
use tantivy::collector::{Count, TopDocs};
use tantivy::query::EnableScoring;
use tantivy::{DocAddress, Index, Searcher, TantivyDocument};

struct Hit {
    th: f64,
    tv: f32,
    id: usize,
    rank: usize,
}

fn mapping(searcher: &Searcher) -> Result<Vec<Vec<usize>>> {
    let id = searcher.schema().get_field("id")?;
    let mut seen = vec![false; searcher.num_docs() as usize];
    let mut segments = Vec::new();
    for (segment, sr) in searcher.segment_readers().iter().enumerate() {
        if sr.num_docs() != sr.max_doc() {
            return Err("expected a fixture without deletions".into());
        }
        let mut keys = Vec::with_capacity(sr.num_docs() as usize);
        for at in 0..sr.max_doc() {
            let doc: TantivyDocument = searcher.doc(DocAddress::new(segment as u32, at))?;
            let key = stored(&doc, id)?.strip_prefix('d').ok_or("invalid ID")?;
            if key.len() != 8 || !key.bytes().all(|c| c.is_ascii_digit()) {
                return Err("expected eight digits".into());
            }
            let ord = key.parse::<usize>()?;
            if ord >= seen.len() || std::mem::replace(&mut seen[ord], true) {
                return Err("out-of-range or duplicate ID".into());
            }
            keys.push(ord);
        }
        segments.push(keys);
    }
    Ok(segments)
}

// Check the actual collector against the complete unpruned score list.
// Tantivy breaks ties by address, so it may return different IDs at the
// cutoff. Its top-only collector can also round an OR score differently.
fn check_page(
    page: &Hits,
    keys: &[Vec<usize>],
    hits: &[Hit],
    limit: usize,
    top_only: bool,
) -> Result<(usize, f64)> {
    if page.len() != limit.min(hits.len()) {
        return Err("wrong Tantivy page size".into());
    }
    let mut shown = std::collections::HashMap::new();
    let mut previous = f32::INFINITY;
    for &(score, addr) in page {
        let id = keys[addr.segment_ord as usize][addr.doc_id as usize];
        if !score.is_finite() || score > previous || shown.insert(id, score).is_some() {
            return Err("invalid or duplicate page hit".into());
        }
        previous = score;
    }
    let mut lowest = f32::INFINITY;
    let mut highest_omitted = f32::NEG_INFINITY;
    let mut changed = 0;
    let mut max_delta = 0f64;
    for hit in hits {
        if let Some(score) = shown.remove(&hit.id) {
            if score != hit.tv {
                if !top_only
                    || score <= 0.0
                    || hit.tv <= 0.0
                    || score.to_bits().abs_diff(hit.tv.to_bits()) > 4
                {
                    return Err("collector score disagrees with unpruned scorer".into());
                }
                changed += 1;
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
    Ok((changed, max_delta))
}

fn summarize(hits: &mut [Hit], limit: usize) -> Json {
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
    for h in hits.iter_mut() {
        if prev != Some(h.tv) {
            prev = Some(h.tv);
            groups += 1;
        }
        h.rank = groups;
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
    let mut pos = 0;
    // The Fenwick tree counts prior hits by descending Tantivy score.
    // Query a whole group before inserting it to exclude Tallyho ties.
    for block in hits.chunk_by(|a, b| a.th == b.th) {
        for h in block {
            let gap = f64::from(h.tv) - f64::from(lowest.1);
            if gap > max_gap {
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
    json!({
        "count": hits.len(), "max_delta": max_delta, "strict_pairs": strict,
        "reversed": reversed, "tied_only_by_tv": ties,
        "max_inverted_tv_gap": max_gap, "witness": witness,
        "tallyho_page": page(hits, |h| h.th), "tantivy_page": tv_page
    })
}

pub fn audit(root: &str, data: &str) -> Result<Json> {
    let request: Json = serde_json::from_reader(io::stdin().lock())?;
    let index = Index::open_in_dir(root)?;
    let reader = index.reader()?;
    let searcher = reader.searcher();
    let n = searcher.num_docs();
    if !(1..=2_000_000).contains(&n) {
        return Err("expected 1 to 2000000 documents".into());
    }
    let schema = index.schema();
    let body = schema.get_field("body")?;
    let keys = mapping(&searcher)?;
    let mut file = BufReader::new(std::fs::File::open(data)?);
    let mut reports = Vec::new();
    for input in request["queries"].as_array().ok_or("expected queries")? {
        let q = if schema.get_field("title").is_ok() {
            multifield::query(&schema, input)?
        } else {
            query(body, input)?
        };
        let limit = input["limit"]
            .as_u64()
            .filter(|x| (1..=10000).contains(x))
            .ok_or("invalid limit")?;
        let limit = limit as usize;
        let text = !input["clauses"]
            .as_array()
            .ok_or("missing clauses")?
            .is_empty();
        let weight = q.weight(EnableScoring::enabled_from_searcher(&searcher))?;
        let mut bytes = [0; 8];
        file.read_exact(&mut bytes)?;
        let count = u64::from_le_bytes(bytes);
        if count > n {
            return Err("too many scores".into());
        }
        let mut scores = Vec::with_capacity(n as usize);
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
                let tv = scorer.score();
                let th = std::mem::replace(&mut scores[id], -1.0);
                if th < 0.0
                    || !tv.is_finite()
                    || tv < 0.0
                    || (th > 0.0) != text
                    || (tv > 0.0) != text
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
        let (page, total) = searcher.search(q.as_ref(), &(collector(), Count))?;
        if total != hits.len() {
            return Err("wrong Tantivy count".into());
        }
        check_page(&page, &keys, &hits, limit, false)?;
        let top = searcher.search(q.as_ref(), &collector())?;
        let deltas = check_page(&top, &keys, &hits, limit, true)?;
        let mut report = summarize(&mut hits, limit);
        report["tv_top_k_deltas"] = json!(deltas);
        reports.push(report);
    }
    if file.read(&mut [0])? != 0 {
        return Err("trailing scores".into());
    }
    Ok(json!(reports))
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
        let report = summarize(&mut hits, 4);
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
