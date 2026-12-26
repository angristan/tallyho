mod multifield;
mod ranking;
mod updates;

use std::io::{self, BufRead, Read};
use std::time::Instant;

use serde_json::{json, Value as Json};
use tantivy::collector::{Count, DocSetCollector, TopDocs};
use tantivy::query::{
    BooleanQuery, EnableScoring, FuzzyTermQuery, Occur, PhraseQuery, Query, TermQuery,
};
use tantivy::schema::{Field, IndexRecordOption, Schema, Value, STORED, STRING, TEXT};
use tantivy::{doc, DocAddress, Index, Score, Searcher, TantivyDocument, Term};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
type Hits = Vec<(Score, DocAddress)>;

#[derive(serde::Deserialize)]
struct Batch<R> {
    documents: Vec<R>,
}

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct Row {
    id: String,
    text: [Body; 1],
}

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct Body {
    name: String,
    value: String,
}

trait FixtureRow: serde::de::DeserializeOwned {
    type Fields;
    fn id(&self) -> &str;
    fn validate(&self) -> Result<()>;
    fn document(self, fields: &Self::Fields) -> TantivyDocument;
}

impl FixtureRow for Row {
    type Fields = (Field, Field);

    fn id(&self) -> &str {
        &self.id
    }

    fn validate(&self) -> Result<()> {
        if self.text[0].name != "body" {
            return Err("expected one body field".into());
        }
        Ok(())
    }

    fn document(self, &(id, body): &Self::Fields) -> TantivyDocument {
        let [field] = self.text;
        doc!(id => self.id, body => field.value)
    }
}

fn body_schema() -> (Schema, Field, Field) {
    let mut schema = Schema::builder();
    let body = schema.add_text_field("body", TEXT | STORED);
    let id = schema.add_text_field("id", STRING | STORED);
    (schema.build(), id, body)
}

fn build(root: &str, publish_batches: bool) -> Result<Json> {
    let (schema, id, body) = body_schema();
    ingest(root, publish_batches, schema, |row: Row| {
        row.validate()?;
        Ok(row.document(&(id, body)))
    })
}

fn ingest<R: serde::de::DeserializeOwned>(
    root: &str,
    publish_batches: bool,
    schema: Schema,
    convert: impl Fn(R) -> Result<TantivyDocument>,
) -> Result<Json> {
    std::fs::create_dir_all(root)?;
    let index = Index::create_in_dir(root, schema)?;
    let mut writer = index.writer_with_num_threads::<TantivyDocument>(1, 128_000_000)?;

    let mut documents = 0u64;
    let mut input = io::stdin().lock();
    let mut line = Vec::new();
    let mut decode_ns = 0u128;
    let mut batches = 0u64;
    let limit = if publish_batches { 32 << 20 } else { 256 << 20 };
    loop {
        line.clear();
        if input
            .by_ref()
            .take(limit + 1)
            .read_until(b'\n', &mut line)?
            == 0
        {
            break;
        }
        if line.len() as u64 > limit && line.last() != Some(&b'\n') {
            return Err("oversized batch".into());
        }
        let start = Instant::now();
        let batch: Batch<R> = serde_json::from_slice(&line)?;
        if batch.documents.is_empty() {
            return Err("empty batch".into());
        }
        decode_ns += start.elapsed().as_nanos();
        batches += 1;
        for row in batch.documents {
            writer.add_document(convert(row)?)?;
            documents += 1;
        }
        if publish_batches {
            writer.commit()?;
        }
    }
    if documents == 0 {
        return Err("empty corpus".into());
    }
    if !publish_batches {
        writer.commit()?;
    }
    writer.wait_merging_threads()?;
    let commits = if publish_batches { batches } else { 1 };
    Ok(
        json!({"documents": documents, "batches": batches, "commits": commits, "decode_ns": decode_ns}),
    )
}

fn clause(body: Field, input: &Json) -> Result<Box<dyn Query>> {
    if input["field"] != "body" {
        return Err("only body queries are supported".into());
    }
    text_clause(body, input)
}

fn text_clause(body: Field, input: &Json) -> Result<Box<dyn Query>> {
    let text = input["text"].as_str().ok_or("expected query text")?;
    if text.len() > 65_536 {
        return Err("query text exceeds 65536 bytes".into());
    }
    // The synthetic fixtures pass pre-tokenized text to Tantivy. Reject
    // input that Tallyho would lowercase or split into different terms.
    // Tantivy's default RemoveLongFilter uses a strict 40-byte limit.
    let token = |word: &str| {
        (1..40).contains(&word.len())
            && word
                .bytes()
                .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
    };
    let valid = if input["kind"] == "phrase" {
        if text.split(' ').nth(1024).is_some() {
            return Err("phrase exceeds 1024 tokens".into());
        }
        text.split(' ').all(token)
    } else {
        token(text)
    };
    if !valid {
        return Err(
            "expected lowercase ASCII fixture tokens of 1–39 bytes separated by single spaces"
                .into(),
        );
    }
    let term = |word: &str| Term::from_field_text(body, word);
    match input["kind"].as_str() {
        Some("term") => Ok(Box::new(TermQuery::new(
            term(text),
            IndexRecordOption::WithFreqs,
        ))),
        Some("fuzzy_prefix") => Ok(Box::new(FuzzyTermQuery::new_prefix(term(text), 1, true))),
        Some("phrase") => {
            let terms: Vec<_> = text.split(' ').map(term).collect();
            if terms.len() < 2 {
                return Err("a phrase needs at least two terms".into());
            }
            Ok(Box::new(PhraseQuery::new(terms)))
        }
        _ => Err("unsupported clause kind".into()),
    }
}

#[test]
fn fixture_queries_require_canonical_tokens() {
    let field = body_schema().0.get_field("body").unwrap();
    let clause = |kind, text: &str| text_clause(field, &json!({"kind":kind,"text":text}));
    assert!(clause("term", "w0").is_ok());
    assert!(clause("term", &"a".repeat(39)).is_ok());
    assert!(clause("phrase", "database migration").is_ok());
    assert!(clause("phrase", "a ".repeat(1024).trim_end()).is_ok());
    assert!(clause("phrase", "a ".repeat(1025).trim_end()).is_err());
    assert!(clause("fuzzy_prefix", "migart").is_ok());
    for text in [
        "",
        "Deploy",
        "two words",
        "a-b",
        "a_b",
        "é",
        &"a".repeat(40),
    ] {
        assert!(clause("term", text).is_err());
        assert!(clause("fuzzy_prefix", text).is_err());
    }
    for text in ["one", "Deploy now", "one  two", "one two!", "one two "] {
        assert!(clause("phrase", text).is_err());
    }
}

// Match Tallyho's check_query_shape before allocating Boolean queries.
fn checked_clauses(input: &Json) -> Result<&[Json]> {
    let clauses = input["clauses"].as_array().ok_or("expected clauses")?;
    let filters = ["tags", "ranges", "tag_filters"]
        .iter()
        .filter_map(|key| input[*key].as_array())
        .map(Vec::len)
        .sum::<usize>();
    if clauses.len() > 256 || filters > 1024 {
        return Err("too many clauses or filters".into());
    }
    for key in ["tantivy_stats", "tantivy_f32"] {
        if input.get(key).is_some_and(|v| !v.is_boolean()) {
            return Err(format!("expected boolean {key}").into());
        }
    }
    if input["tantivy_f32"] == true && clauses.iter().any(|c| c["kind"] == "fuzzy_prefix") {
        return Err("single-precision replay requires term or phrase queries".into());
    }
    Ok(clauses)
}

fn query(body: Field, input: &Json) -> Result<Box<dyn Query>> {
    match checked_clauses(input)? {
        [] => Err("empty query".into()),
        [one] => clause(body, one),
        many => {
            let mut disjunction = Vec::with_capacity(many.len());
            for item in many {
                disjunction.push((Occur::Should, clause(body, item)?));
            }
            Ok(Box::new(BooleanQuery::new(disjunction)))
        }
    }
}

fn stored(doc: &TantivyDocument, field: Field) -> Result<&str> {
    doc.get_first(field)
        .and_then(|v| v.as_str())
        .ok_or_else(|| "missing stored string".into())
}

fn measure(
    searcher: &Searcher,
    id: Field,
    repeats: usize,
    first_cold: bool,
    search: impl Fn() -> tantivy::Result<(Hits, Option<usize>)>,
) -> Result<Json> {
    let start = Instant::now();
    let expected = search()?;
    let first_ns = start.elapsed().as_nanos();
    let mut samples = Vec::with_capacity(repeats);
    for _ in 0..repeats {
        let start = Instant::now();
        let actual = search()?;
        samples.push(start.elapsed().as_nanos());
        if actual != expected {
            return Err("unstable Tantivy ranking, scores or count".into());
        }
    }
    samples.sort_unstable();
    let percentile = |p: usize| samples[(p * repeats - 1) / 100];
    let (ranking, total) = expected;
    let mut hits = Vec::with_capacity(ranking.len());
    for (score, addr) in ranking {
        if !score.is_finite() {
            return Err("non-finite score".into());
        }
        let doc: TantivyDocument = searcher.doc(addr)?;
        hits.push(json!({"id": stored(&doc, id)?, "score": score}));
    }
    Ok(json!({
        "first_ns": first_ns, "first_cold": first_cold, "total": total, "hits": hits,
        "p50_ns": percentile(50), "p95_ns": percentile(95), "p99_ns": percentile(99)
    }))
}

fn read(root: &str, multi: bool) -> Result<Json> {
    let request: Json = serde_json::from_reader(io::stdin().lock())?;
    let repeats = request["repeats"]
        .as_u64()
        .filter(|n| (1..=100_000).contains(n))
        .ok_or("expected repeats in 1..=100000")? as usize;
    let queries = request["queries"].as_array().ok_or("expected queries")?;

    let start = Instant::now();
    let index = Index::open_in_dir(root)?;
    let reader = index.reader()?;
    let searcher = reader.searcher();
    let open_ns = start.elapsed().as_nanos();

    let schema = index.schema();
    let id = schema.get_field("id")?;
    let body = schema.get_field("body")?;
    let mut exact = Vec::new();
    let mut top_k = Vec::new();
    for input in queries {
        let q = if multi {
            multifield::read_query(&schema, input)?
        } else {
            query(body, input)?
        };
        let limit = input["limit"]
            .as_u64()
            .filter(|n| (1..=u32::MAX as u64).contains(n))
            .ok_or("expected positive 32-bit limit")? as usize;
        let both = (TopDocs::with_limit(limit).order_by_score(), Count);
        let top = TopDocs::with_limit(limit).order_by_score();
        exact.push(measure(&searcher, id, repeats, exact.is_empty(), || {
            let (hits, count) = searcher.search(q.as_ref(), &both)?;
            Ok((hits, Some(count)))
        })?);
        top_k.push(measure(&searcher, id, repeats, false, || {
            Ok((searcher.search(q.as_ref(), &top)?, None))
        })?);
    }
    Ok(json!({
        "version": tantivy::version_string(), "open_ns": open_ns,
        "documents": searcher.num_docs(), "segments": searcher.segment_readers().len(),
        "exact": exact, "top_k": top_k
    }))
}

// Compare the union of disagreeing result pages outside all search timers.
// Each lookup uses the original weight and segment, with no score-changing filter.
fn score(root: &str) -> Result<Json> {
    let request: Json = serde_json::from_reader(io::stdin().lock())?;
    let index = Index::open_in_dir(root)?;
    let reader = index.reader()?;
    let searcher = reader.searcher();
    let id = index.schema().get_field("id")?;
    let body = index.schema().get_field("body")?;
    let q = if index.schema().get_field("title").is_ok() {
        let mut input = request.clone();
        input
            .as_object_mut()
            .ok_or("expected query")?
            .remove("allowed_ids");
        multifield::query(&index.schema(), &input)?
    } else {
        query(body, &request)?
    };
    let weight = q.weight(EnableScoring::enabled_from_searcher(&searcher))?;
    let ids = request["allowed_ids"]
        .as_array()
        .ok_or("expected allowed_ids")?;
    if ids.len() > 10_000 {
        return Err("too many rescore IDs".into());
    }
    let mut hits = Vec::new();
    for key in ids {
        let name = key.as_str().ok_or("expected string ID")?;
        let term = Term::from_field_text(id, name);
        let by_id = TermQuery::new(term, IndexRecordOption::Basic);
        let mut matches = searcher.search(&by_id, &DocSetCollector)?.into_iter();
        let addr = matches.next().ok_or("missing fixture id")?;
        if matches.next().is_some() {
            return Err("duplicate fixture id".into());
        }
        let mut scorer = weight.scorer(searcher.segment_reader(addr.segment_ord), 1.0)?;
        if scorer.doc() > addr.doc_id || scorer.seek(addr.doc_id) != addr.doc_id {
            return Err("rescore ID does not match".into());
        }
        let score = scorer.score();
        if !score.is_finite() {
            return Err("non-finite rescore".into());
        }
        hits.push(json!({"id": key, "score": score}));
    }
    Ok(json!({"hits": hits}))
}

fn get(root: &str, count: usize, seed: u64) -> Result<Json> {
    let index = Index::open_in_dir(root)?;
    let reader = index.reader()?;
    let searcher = reader.searcher();
    let n = searcher.num_docs();
    if !(1..=100_000_000).contains(&n) || !(1..=1_000_000).contains(&count) || seed >= 2147483647 {
        return Err("invalid fixture size, count or seed".into());
    }
    let id = index.schema().get_field("id")?;
    let body = index.schema().get_field("body")?;
    let mut state = seed;
    let mut keys = Vec::with_capacity(count);
    for i in 0..count {
        state = (state * 48271) % 2147483647;
        let number = if seed == 0 { i as u64 % n } else { state % n };
        keys.push(format!("d{number:08}"));
    }

    let fetch = || -> Result<(u64, u32)> {
        let mut bytes = 0u64;
        let mut crc = crc32fast::Hasher::new();
        for key in &keys {
            let term = Term::from_field_text(id, key);
            let query = TermQuery::new(term, IndexRecordOption::Basic);
            let mut matches = searcher.search(&query, &DocSetCollector)?.into_iter();
            let addr = matches.next().ok_or("missing fixture id")?;
            let doc: TantivyDocument = searcher.doc(addr)?;
            if matches.next().is_some() || stored(&doc, id)? != key {
                return Err("duplicate or mismatched fixture id".into());
            }
            let text = stored(&doc, body)?;
            bytes += text.len() as u64;
            crc.update(key.as_bytes());
            crc.update(text.as_bytes());
        }
        Ok((bytes, crc.finalize()))
    };
    let expected = fetch()?;
    let start = Instant::now();
    let actual = fetch()?;
    let elapsed_ns = start.elapsed().as_nanos();
    if actual != expected {
        return Err("unstable store digest".into());
    }
    Ok(json!({
        "mode": if seed == 0 { "sequential" } else { "random" },
        "documents": n, "segments": searcher.segment_readers().len(),
        "count": count, "repeats": 1, "seed": seed, "elapsed_ns": elapsed_ns,
        "digest": {"body_bytes": actual.0, "crc32": actual.1}
    }))
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let report = match args.as_slice() {
        [cmd, root] if cmd == "build" => build(root, false)?,
        [cmd, root] if cmd == "stream" => build(root, true)?,
        [cmd, root] if cmd == "read" => read(root, false)?,
        [cmd, root] if cmd == "updates" => updates::run(root)?,
        [cmd, root] if cmd == "multi-stream" => multifield::stream(root)?,
        [cmd, root] if cmd == "multi-read" => read(root, true)?,
        [cmd, root] if cmd == "score" => score(root)?,
        [cmd, root, scores] if cmd == "audit" => ranking::audit(root, scores)?,
        [cmd, root, count, seed] if cmd == "get" => get(root, count.parse()?, seed.parse()?)?,
        _ => {
            return Err(
                "usage: native-tantivy {build|stream|read|score|updates|multi-stream|multi-read} ROOT, audit ROOT SCORES or get ROOT COUNT SEED"
                    .into(),
            )
        }
    };
    println!("{report}");
    Ok(())
}
