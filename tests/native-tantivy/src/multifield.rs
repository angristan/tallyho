use super::{Body, FixtureRow, Json, Result};
use serde::Deserialize;
use std::ops::Bound::Included;
use tantivy::query::{BooleanQuery, ConstScoreQuery, Occur, Query, RangeQuery, TermQuery};
use tantivy::schema::{Field, IndexRecordOption, Schema, FAST, STORED, STRING, TEXT};
use tantivy::{doc, TantivyDocument, Term};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Stamp {
    name: String,
    value: i64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Ticket {
    id: String,
    text: [Body; 2],
    tags: [Body; 2],
    numbers: [Stamp; 1],
}

pub(super) struct Fields {
    id: Field,
    title: Field,
    body: Field,
    repo: Field,
    owner: Field,
    stamp: Field,
}

pub(super) fn schema() -> (Schema, Fields) {
    let mut schema = Schema::builder();
    let id = schema.add_text_field("id", STRING | STORED);
    let title = schema.add_text_field("title", TEXT | STORED);
    let body = schema.add_text_field("body", TEXT | STORED);
    let repo = schema.add_text_field("repo", STRING | STORED);
    let owner = schema.add_text_field("owner", STRING | STORED);
    let stamp = schema.add_i64_field("stamp", FAST | STORED);
    (
        schema.build(),
        Fields {
            id,
            title,
            body,
            repo,
            owner,
            stamp,
        },
    )
}

impl FixtureRow for Ticket {
    type Fields = Fields;

    fn id(&self) -> &str {
        &self.id
    }

    fn validate(&self) -> Result<()> {
        let [t, b] = &self.text;
        let [r, o] = &self.tags;
        let [s] = &self.numbers;
        if t.name != "title"
            || b.name != "body"
            || r.name != "repo"
            || o.name != "owner"
            || s.name != "stamp"
        {
            return Err("expected title/body, repo/owner and stamp in fixture order".into());
        }
        Ok(())
    }

    fn document(self, fields: &Fields) -> TantivyDocument {
        let [t, b] = self.text;
        let [r, o] = self.tags;
        let [s] = self.numbers;
        doc!(fields.id => self.id, fields.title => t.value, fields.body => b.value,
             fields.repo => r.value, fields.owner => o.value, fields.stamp => s.value)
    }
}

pub fn stream(root: &str) -> Result<Json> {
    let (schema, fields) = schema();
    super::ingest(root, true, schema, |row: Ticket| {
        row.validate()?;
        Ok(row.document(&fields))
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
struct Tag {
    name: String,
    value: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    clauses: Vec<Json>,
    #[serde(default)]
    tags: Vec<Tag>,
    #[serde(default)]
    ranges: Vec<Window>,
    #[serde(rename = "limit")]
    _limit: usize,
    #[serde(rename = "tantivy_norms")]
    _norms: bool,
}

pub fn query(schema: &Schema, input: &Json) -> Result<Box<dyn Query>> {
    // Tantivy always uses physical statistics and single precision.
    // Keep multi-read's input contract unchanged.
    super::checked_clauses(input)?;
    let mut input = input.clone();
    for key in ["tantivy_stats", "tantivy_f32"] {
        if let Some(flag) = input.as_object_mut().and_then(|o| o.remove(key)) {
            if !flag.is_boolean() {
                return Err(format!("expected boolean {key}").into());
            }
        }
    }
    compile(schema, serde_json::from_value(input)?)
}

pub(super) fn read_query(schema: &Schema, input: &Json) -> Result<Box<dyn Query>> {
    super::checked_clauses(input)?;
    compile(schema, serde_json::from_value(input.clone())?)
}

fn compile(schema: &Schema, request: Request) -> Result<Box<dyn Query>> {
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
