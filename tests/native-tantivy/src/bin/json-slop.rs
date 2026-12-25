// Optional reference for tests/native_json_slop.py. Emit a single JSON document on stdout.
use serde_json::json;
use std::collections::BTreeMap;
use tantivy::collector::TopDocs;
use tantivy::query::{PhraseQuery, Query, QueryParser};
use tantivy::schema::{Value, STORED, STRING, TEXT};
use tantivy::{Index, TantivyDocument, Term};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

// Parse individual words to preserve Tantivy's path and scalar type bytes.
// Parsing the whole JSON phrase would silently reset its slop to zero.
fn path_term(parser: &QueryParser, path: &str, word: &str) -> Result<Term> {
    let query = parser.parse_query(&format!("meta.{path}:{word}"))?;
    let mut terms = Vec::new();
    query.query_terms(&mut |term, _| terms.push(term.clone()));
    let [term] = terms
        .try_into()
        .map_err(|_: Vec<Term>| "expected one JSON term")?;
    Ok(term)
}

fn main() -> Result<()> {
    // Each array at the top level holds the JSON roots for one document.
    let rows = json!({
        "exact": [{"a":"red fox"}],
        "gap": [{"a":"red quick fox"}],
        "reverse": [{"a":"fox red"}],
        "single": [{"a":"red"}],
        "repeat": [{"a":"red red red fox red"}],
        "many": [{"a":"red fox red fox red"}],
        "split": [{"a":["red","fox"]}],
        "split_twice": [{"a":["red","fox","red","fox"]}],
        "empty_between": [{"a":["red","","fox"]}],
        "roots": [{"a":"red"},{"a":"fox"}],
        "separate": [{"a":"red","b":"fox"}],
        "other": [{"b":"red fox","a":"blue"}],
        "nested": [{"items":[{"a":"red"},{"a":"fox"}]}],
        "nested_reverse": [{"items":{"a":"fox red"}}],
        "missing": []
    });
    let mut builder = tantivy::schema::Schema::builder();
    let id = builder.add_text_field("id", STRING | STORED);
    builder.add_json_field("meta", TEXT);
    let schema = builder.build();
    let index = Index::create_in_ram(schema.clone());
    let mut writer = index.writer_with_num_threads::<TantivyDocument>(1, 20_000_000)?;
    for (key, roots) in rows.as_object().unwrap() {
        let doc = json!({"id": key, "meta": roots});
        writer.add_document(TantivyDocument::parse_json(&schema, &doc.to_string())?)?;
    }
    writer.commit()?;
    writer.wait_merging_threads()?;
    let searcher = index.reader()?.searcher();
    assert_eq!(searcher.segment_readers().len(), 1);
    let parser = QueryParser::for_index(&index, vec![]);
    let mut cases = Vec::new();
    for (path, text, offsets) in [
        ("a", "red fox", &[0, 1][..]),
        ("a", "fox red", &[0, 1]),
        ("a", "red red", &[0, 1]),
        ("a", "red red red", &[0, 1, 2]),
        ("a", "red fox red", &[0, 1, 2]),
        ("a", "red fox", &[0, 2]),
        ("a", "red fox red", &[0, 2, 4]),
        ("b", "red fox", &[0, 1]),
        ("items.a", "red fox", &[0, 1]),
    ] {
        let keys: Vec<_> = path.split('.').collect();
        let mut terms = Vec::new();
        for (i, word) in text.split_whitespace().enumerate() {
            terms.push((offsets[i], path_term(&parser, path, word)?));
        }
        for slop in [0, 1, 2, 3, 5] {
            let query = PhraseQuery::new_with_offset_and_slop(terms.clone(), slop);
            let top = TopDocs::with_limit(searcher.num_docs() as usize).order_by_score();
            let mut hits = BTreeMap::new();
            for (score, addr) in searcher.search(&query, &top)? {
                let doc: TantivyDocument = searcher.doc(addr)?;
                let key = doc
                    .get_first(id)
                    .and_then(|v| v.as_str())
                    .ok_or("missing id")?;
                let why = serde_json::to_value(query.explain(&searcher, addr)?)?;
                let freq = &why["details"][0]["details"][2]["details"][0];
                if !freq["description"]
                    .as_str()
                    .unwrap_or("")
                    .starts_with("freq,")
                {
                    return Err(format!("unexpected phrase explanation: {why}").into());
                }
                let hit = json!({"score": score, "tf": freq["value"]});
                assert!(hits.insert(key.to_owned(), hit).is_none());
            }
            cases.push(json!({
                "keys": keys, "text": text, "positions": offsets, "slop": slop, "hits": hits
            }));
        }
    }
    println!(
        "{}",
        json!({"version": tantivy::version_string(), "rows": rows, "cases": cases})
    );
    Ok(())
}
