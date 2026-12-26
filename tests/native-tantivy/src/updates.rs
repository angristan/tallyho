use std::collections::HashSet;
use std::io::{self, Read};
use std::time::Instant;

use super::{body_schema, multifield, query, stored, FixtureRow, Hits, Json, Result, Row};
use serde::Deserialize;
use serde_json::json;
use tantivy::collector::{Count, TopDocs};
use tantivy::merge_policy::NoMergePolicy;
use tantivy::schema::Field;
use tantivy::{Index, ReloadPolicy, Searcher, TantivyDocument, Term};

// Match tests/updates.blood: bound each collector, including open and compact.
const MAX_HITS: usize = 16_384;
const MAX_ID_BYTES: usize = 64;

fn limit(input: &Json) -> Result<usize> {
    let n = input["limit"]
        .as_u64()
        .filter(|x| (1..=100).contains(x))
        .ok_or("invalid limit")?;
    Ok(n as usize)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request<R> {
    queries: Vec<Json>,
    batches: Vec<Changes<R>>,
    #[serde(default)]
    compact: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
#[serde(bound(deserialize = "R: Deserialize<'de>"))]
struct Changes<R> {
    #[serde(default)]
    documents: Vec<R>,
    #[serde(default)]
    deletes: Vec<String>,
}

impl<R: FixtureRow> Changes<R> {
    fn validate(&self) -> Result<()> {
        let mut ids = HashSet::new();
        for row in &self.documents {
            row.validate()?;
        }
        for id in self
            .deletes
            .iter()
            .map(String::as_str)
            .chain(self.documents.iter().map(FixtureRow::id))
        {
            if id.is_empty() || id.len() > MAX_ID_BYTES || !ids.insert(id) {
                return Err("empty, oversized or duplicate ID".into());
            }
        }
        if ids.is_empty() {
            return Err("empty batch".into());
        }
        Ok(())
    }
}

fn stored_hits(searcher: &Searcher, id: Field, page: Hits) -> Result<Vec<Json>> {
    let mut hits = Vec::with_capacity(page.len());
    for (score, addr) in page {
        if !score.is_finite() {
            return Err("invalid score".into());
        }
        let doc = searcher.doc::<TantivyDocument>(addr)?;
        let key = stored(&doc, id)?;
        if key.len() > MAX_ID_BYTES {
            return Err("oversized stored ID".into());
        }
        hits.push(json!({"id": key, "score": score}));
    }
    Ok(hits)
}

fn probe(
    searcher: Searcher,
    queries: &[Json],
    phase: &str,
    write_ns: u128,
    reload_ns: u128,
) -> Result<Json> {
    let schema = searcher.schema();
    let body = schema.get_field("body")?;
    let id = schema.get_field("id")?;
    let mut samples = Vec::new();
    for input in queries {
        let q = if schema.get_field("title").is_ok() {
            multifield::query(schema, input)?
        } else {
            // The body query builder ignores unsupported filters. Reject
            // them here before committing any changes to the fixture.
            for (key, value) in input.as_object().ok_or("expected query")? {
                match key.as_str() {
                    "limit" | "clauses" => (),
                    "tantivy_norms" | "tantivy_stats" | "tantivy_f32" if value.is_boolean() => (),
                    "offset" if value.as_u64() == Some(0) => (),
                    _ => return Err("unsupported body query option".into()),
                }
            }
            for clause in super::checked_clauses(input)? {
                if clause.as_object().map(|o| o.len()) != Some(3) {
                    return Err("expected field, kind and text".into());
                }
            }
            query(body, input)?
        };
        let limit = limit(input)?;
        let both = (TopDocs::with_limit(limit).order_by_score(), Count);
        let top = TopDocs::with_limit(limit).order_by_score();
        let start = Instant::now();
        let (page, total) = searcher.search(q.as_ref(), &both)?;
        let counted_ns = start.elapsed().as_nanos();
        let start = Instant::now();
        let ranked = searcher.search(q.as_ref(), &top)?;
        let top_ns = start.elapsed().as_nanos();
        if ranked.len() != page.len() || page.len() != limit.min(total) {
            return Err("wrong page size".into());
        }
        // Opposite tie choices and small f32 rounding differences are possible.
        samples.push(json!({
            "counted_ns": counted_ns, "top_ns": top_ns, "total": total,
            "hits": stored_hits(&searcher, id, page)?, "top": stored_hits(&searcher, id, ranked)?
        }));
    }
    Ok(json!({
        "phase":phase, "documents":searcher.num_docs(), "segments":searcher.segment_readers().len(),
        "write_ns":write_ns, "reload_ns":reload_ns, "samples":samples
    }))
}

pub fn run(root: &str) -> Result<Json> {
    let mut buf = Vec::new();
    io::stdin()
        .lock()
        .take((32 << 20) + 1)
        .read_to_end(&mut buf)?;
    if buf.len() > 32 << 20 {
        return Err("oversized request".into());
    }
    let start = Instant::now();
    let index = Index::open_in_dir(root)?;
    let open_ns = start.elapsed().as_nanos();
    execute(index, &buf, open_ns)
}

fn execute(index: Index, buf: &[u8], open_ns: u128) -> Result<Json> {
    let (schema, id, body) = body_schema();
    if index.schema() == schema {
        return apply::<Row>(index, buf, open_ns, (id, body));
    }
    let (schema, fields) = multifield::schema();
    if index.schema() != schema {
        return Err("unsupported update schema".into());
    }
    apply::<multifield::Ticket>(index, buf, open_ns, fields)
}

fn apply<R: FixtureRow>(
    index: Index,
    buf: &[u8],
    open_ns: u128,
    fields: R::Fields,
) -> Result<Json> {
    let request: Request<R> = serde_json::from_slice(buf)?;
    if !(1..=16).contains(&request.queries.len()) || request.batches.len() > 1000 {
        return Err("invalid query or update count".into());
    }
    let steps = 1 + request.batches.len() + usize::from(request.compact);
    let per_step = request.queries.iter().map(limit).sum::<Result<usize>>()?;
    if steps * per_step > MAX_HITS {
        return Err("oversized update report".into());
    }
    for batch in &request.batches {
        batch.validate()?;
    }
    let start = Instant::now();
    let reader = index
        .reader_builder()
        .reload_policy(ReloadPolicy::Manual)
        .try_into()?;
    let mut results = vec![probe(
        reader.searcher(),
        &request.queries,
        "open",
        0,
        open_ns + start.elapsed().as_nanos(),
    )?];
    let schema = index.schema();
    let id = schema.get_field("id")?;
    let mut writer = index.writer_with_num_threads::<TantivyDocument>(1, 128_000_000)?;
    writer.set_merge_policy(Box::new(NoMergePolicy));
    let mut reload = |phase: &str, elapsed: u128| -> Result<()> {
        let start = Instant::now();
        reader.reload()?;
        results.push(probe(
            reader.searcher(),
            &request.queries,
            phase,
            elapsed,
            start.elapsed().as_nanos(),
        )?);
        Ok(())
    };
    for batch in request.batches {
        let start = Instant::now();
        for key in batch.deletes {
            writer.delete_term(Term::from_field_text(id, &key));
        }
        for row in batch.documents {
            writer.delete_term(Term::from_field_text(id, row.id()));
            writer.add_document(row.document(&fields))?;
        }
        writer.commit()?;
        reload("commit", start.elapsed().as_nanos())?;
    }
    if request.compact {
        let start = Instant::now();
        let ids = index.searchable_segment_ids()?;
        if !ids.is_empty() {
            writer.merge(&ids).wait()?;
        }
        reload("compact", start.elapsed().as_nanos())?;
    }
    writer.wait_merging_threads()?;
    Ok(Json::Array(results))
}

#[test]
fn rejects_ambiguous_edits() {
    for data in [
        r#"{}"#,
        r#"{"deletes":["a","a"]}"#,
        r#"{"deletes":[""]}"#,
        r#"{"deletes":["a"],"documents":[{"id":"a","text":[{"name":"body","value":"b"}]}]}"#,
        r#"{"documents":[{"id":"a","text":[{"name":"title","value":"b"}]}]}"#,
    ] {
        assert!(serde_json::from_str::<Changes<Row>>(data)
            .unwrap()
            .validate()
            .is_err());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ticket(id: &str, title: &str) -> Json {
        json!({
            "id":id,
            "text":[{"name":"title","value":title},{"name":"body","value":"ticket"}],
            "tags":[{"name":"repo","value":"db"},{"name":"owner","value":"a"}],
            "numbers":[{"name":"stamp","value":42}]
        })
    }

    fn filtered() -> Json {
        json!({
            "limit":2, "tantivy_norms":true, "tantivy_stats":true,
            "clauses":[{"field":"title","kind":"term","text":"deploy"}],
            "tags":[{"name":"repo","value":"db"},{"name":"owner","value":"a"}],
            "ranges":[{"name":"stamp","low":42,"high":42}]
        })
    }

    #[test]
    fn query_shape_limits() -> Result<()> {
        let schema = multifield::schema().0;
        let body = schema.get_field("body")?;
        let clause = json!({"field":"body","kind":"term","text":"deploy"});
        let mut q = json!({"limit":1,"tantivy_norms":true,"clauses":vec![clause.clone();256]});
        query(body, &q)?;
        multifield::read_query(&schema, &q)?;
        q["tantivy_f32"] = json!(true);
        multifield::query(&schema, &q)?;
        assert!(multifield::read_query(&schema, &q).is_err());
        q["tantivy_f32"] = json!("true");
        assert!(multifield::query(&schema, &q).is_err());
        assert!(query(body, &q).is_err());
        q["tantivy_f32"] = json!(true);
        q["clauses"][0]["kind"] = json!("fuzzy_prefix");
        assert!(query(body, &q).is_err());
        q["clauses"][0]["kind"] = json!("term");
        q.as_object_mut().unwrap().remove("tantivy_f32");
        q["clauses"].as_array_mut().unwrap().push(clause);
        assert!(query(body, &q).is_err());
        assert!(multifield::read_query(&schema, &q).is_err());
        let mut q = filtered();
        let tag = q["tags"][0].clone();
        q["tags"] = json!(vec![tag.clone(); 1023]);
        multifield::query(&schema, &q)?;
        q["tags"].as_array_mut().unwrap().push(tag);
        assert!(multifield::query(&schema, &q).is_err());
        Ok(())
    }

    #[test]
    fn oversized_phrase_fails_before_first_commit() -> Result<()> {
        for (schema, row) in [
            (
                body_schema().0,
                json!({"id":"a","text":[{"name":"body","value":"deploy"}]}),
            ),
            (multifield::schema().0, ticket("a", "deploy")),
        ] {
            let index = Index::create_in_ram(schema);
            let phrase = "a ".repeat(1024) + "a";
            let request = json!({
                "queries":[{"limit":1,"tantivy_norms":true,
                    "clauses":[{"field":"body","kind":"phrase","text":phrase}]}],
                "batches":[{"documents":[row]}]
            });
            let err = execute(index.clone(), &serde_json::to_vec(&request)?, 0).unwrap_err();
            assert_eq!(err.to_string(), "phrase exceeds 1024 tokens");
            assert_eq!(index.reader()?.searcher().num_docs(), 0);
        }
        Ok(())
    }

    #[test]
    fn report_limits_apply_before_first_commit() -> Result<()> {
        let index = Index::create_in_ram(multifield::schema().0);
        let mut q = filtered();
        q["limit"] = json!(100);
        // 10 queries fit for open + 15 commits, but not with compact.
        let batch = json!({"documents":[ticket("a", "deploy")]});
        let request =
            json!({"queries":vec![q; 10],"batches":vec![batch.clone(); 15],"compact":true});
        let err = execute(index.clone(), &serde_json::to_vec(&request)?, 0).unwrap_err();
        assert_eq!(err.to_string(), "oversized update report");
        let long = ticket(&"é".repeat(33), "deploy");
        let request = json!({"queries":[filtered()],"batches":[batch,{"documents":[long]}]});
        assert!(execute(index.clone(), &serde_json::to_vec(&request)?, 0).is_err());
        assert_eq!(index.reader()?.searcher().num_docs(), 0);
        Ok(())
    }

    #[test]
    fn ticket_updates_replace_delete_and_merge() -> Result<()> {
        let (schema, _) = multifield::schema();
        assert!(multifield::read_query(&schema, &filtered()).is_err());
        let index = Index::create_in_ram(schema);
        let request = json!({
            "queries":[filtered()],
            "batches":[
                {"documents":[ticket("a","deploy"),ticket("b","deploy")]},
                {"documents":[ticket("a","other"),ticket("c","deploy")],"deletes":["b"]}
            ],
            "compact":true
        });
        let result = execute(index, &serde_json::to_vec(&request)?, 0)?;
        for (i, total) in [0, 2, 1, 1].into_iter().enumerate() {
            assert_eq!(result[i]["samples"][0]["total"], total);
        }
        for i in [2, 3] {
            for page in ["hits", "top"] {
                assert_eq!(result[i]["samples"][0][page][0]["id"], "c");
            }
        }
        Ok(())
    }

    #[test]
    fn invalid_ticket_edits_fail_before_first_commit() -> Result<()> {
        let index = Index::create_in_ram(multifield::schema().0);
        let row = ticket("a", "deploy");
        let mut malformed = row.clone();
        malformed["tags"][0]["name"] = json!("owner");
        for bad in [
            json!({"documents":[malformed]}),
            json!({"documents":[row,row]}),
            json!({"documents":[row],"deletes":["a"]}),
            json!({"documents":[{"id":"a","text":[{"name":"body","value":"test"}]}]}),
        ] {
            let request = json!({"queries":[filtered()],"batches":[{"documents":[row]},bad]});
            assert!(execute(index.clone(), &serde_json::to_vec(&request)?, 0).is_err());
            assert_eq!(index.reader()?.searcher().num_docs(), 0);
        }
        let mut q = filtered();
        q["tantivy_stats"] = json!("true");
        assert!(multifield::query(&index.schema(), &q).is_err());
        Ok(())
    }

    #[test]
    fn body_updates_still_replace_by_id() -> Result<()> {
        let index = Index::create_in_ram(body_schema().0);
        let row = |word| json!({"id":"a","text":[{"name":"body","value":word}]});
        let request = json!({
            "queries":[{"limit":1,"tantivy_f32":true,"tantivy_stats":true,
                        "clauses":[{"field":"body","kind":"term","text":"test"}]}],
            "batches":[{"documents":[row("test")]},{"documents":[row("other")]}]
        });
        let result = execute(index, &serde_json::to_vec(&request)?, 0)?;
        assert_eq!(result[1]["samples"][0]["total"], 1);
        assert_eq!(result[2]["samples"][0]["total"], 0);
        assert_eq!(result[2]["documents"], 1);
        Ok(())
    }
}
