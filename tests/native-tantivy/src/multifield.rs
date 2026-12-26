use super::{Body, Json, Result};
use serde::Deserialize;
use std::ops::Bound::Included;
use tantivy::query::{BooleanQuery, ConstScoreQuery, Occur, Query, RangeQuery, TermQuery};
use tantivy::schema::{IndexRecordOption, Schema, FAST, STORED, STRING, TEXT};
use tantivy::{doc, Term};

#[derive(Deserialize)]
struct Stamp {
    name: String,
    value: i64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Ticket {
    id: String,
    text: [Body; 2],
    tags: [Body; 2],
    numbers: [Stamp; 1],
}

pub fn stream(root: &str) -> Result<Json> {
    let mut schema = Schema::builder();
    let id = schema.add_text_field("id", STRING | STORED);
    let title = schema.add_text_field("title", TEXT | STORED);
    let body = schema.add_text_field("body", TEXT | STORED);
    let repo = schema.add_text_field("repo", STRING | STORED);
    let owner = schema.add_text_field("owner", STRING | STORED);
    let stamp = schema.add_i64_field("stamp", FAST | STORED);
    super::ingest(root, true, schema.build(), |row: Ticket| {
        let [t, b] = row.text;
        let [r, o] = row.tags;
        let [s] = row.numbers;
        if t.name != "title"
            || b.name != "body"
            || r.name != "repo"
            || o.name != "owner"
            || s.name != "stamp"
        {
            return Err("expected title/body, repo/owner and stamp in fixture order".into());
        }
        Ok(doc!(id => row.id, title => t.value, body => b.value,
                repo => r.value, owner => o.value, stamp => s.value))
    })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Window {
    name: String,
    low: i64,
    high: i64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    clauses: Vec<Json>,
    #[serde(default)]
    tags: Vec<Body>,
    #[serde(default)]
    ranges: Vec<Window>,
    #[serde(rename = "limit")]
    _limit: usize,
    #[serde(rename = "tantivy_norms")]
    _norms: bool,
}

pub fn query(schema: &Schema, input: &Json) -> Result<Box<dyn Query>> {
    let request: Request = serde_json::from_value(input.clone())?;
    let mut terms = Vec::new();
    for clause in request.clauses {
        let name = match clause["field"].as_str() {
            Some(name @ ("title" | "body")) => name,
            _ => return Err("expected title or body".into()),
        };
        if !matches!(clause["kind"].as_str(), Some("term" | "phrase"))
            || clause.as_object().map(|o| o.len()) != Some(3)
        {
            return Err("expected field, kind (term or phrase) and text".into());
        }
        let query = super::text_clause(schema.get_field(name)?, &clause)?;
        terms.push((Occur::Should, query));
    }
    let mut required: Vec<(Occur, Box<dyn Query>)> = Vec::new();
    match terms.len() {
        0 => (),
        1 => required.push((Occur::Must, terms.pop().unwrap().1)),
        _ => required.push((Occur::Must, Box::new(BooleanQuery::new(terms)))),
    }
    // Require the whole disjunction. Making each term optional alongside
    // mandatory filters would also return tickets matching just the filters.
    for tag in request.tags {
        if !matches!(tag.name.as_str(), "repo" | "owner") {
            return Err("expected repo or owner".into());
        }
        let term = Term::from_field_text(schema.get_field(&tag.name)?, &tag.value);
        let filter = TermQuery::new(term, IndexRecordOption::Basic);
        let unscored = ConstScoreQuery::new(Box::new(filter), 0.0);
        required.push((Occur::Must, Box::new(unscored)));
    }
    for window in request.ranges {
        if window.name != "stamp" || window.low > window.high {
            return Err("invalid stamp range".into());
        }
        let stamp = schema.get_field("stamp")?;
        let bound = |v| Included(Term::from_field_i64(stamp, v));
        let filter = RangeQuery::new(bound(window.low), bound(window.high));
        let unscored = ConstScoreQuery::new(Box::new(filter), 0.0);
        required.push((Occur::Must, Box::new(unscored)));
    }
    match required.len() {
        0 => Err("empty ticket query".into()),
        1 => Ok(required.pop().unwrap().1),
        _ => Ok(Box::new(BooleanQuery::new(required))),
    }
}
