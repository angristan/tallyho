"""Synthetic CLI checks: python3 -ISB tests/oracle.py /path/to/th [--rust /path/to/fr]."""

import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import random
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory


def field(name, value):
    return {"name": name, "value": value}


def document(key, title, body, tags=(), numbers=(), stored=""):
    return dict(id=key, text=[field("title", title), field("body", body)],
                tags=list(tags), numbers=list(numbers), stored=stored)


def clause(text, kind="term", field="", occur="should", boost=1.0):
    return dict(field=field, kind=kind, text=text, occur=occur, boost=boost)


def query(*clauses, tags=(), ranges=(), sort="", offset=0, limit=10):
    return dict(clauses=list(clauses), tags=list(tags), ranges=list(ranges),
                sort=sort, offset=offset, limit=limit)


def words(text):
    return re.findall(r"[^\W_]+", text.lower())


def near(a, b):
    """Enumerate single edits on Unicode code points, including a swap."""
    if len(a) < len(b):
        a, b = b, a
    if len(a) == len(b) + 1:
        return any(a[:i] + a[i+1:] == b for i in range(len(a)))
    if len(a) != len(b):
        return False
    if sum(x != y for x, y in zip(a, b)) <= 1:
        return True
    return any(a[:i] + a[i:i+2][::-1] + a[i+2:] == b for i in range(len(a)-1))


def expands(kind, needle, token):
    if kind == "prefix":
        return token.startswith(needle)
    if kind == "fuzzy":
        return near(needle, token)
    assert kind == "fuzzy_prefix"
    return any(near(needle, token[:n]) for n in range(len(token) + 1))


def rank(live, q):
    """Exhaustively scan current text. No segments, postings or top-k selection."""
    corpus = {key: {f["name"]: words(f["value"]) for f in doc["text"]}
              for key, doc in live.items()}

    def contribution(name, tokens, c):
        needle = words(c["text"])
        if c["kind"] not in ("term", "phrase"):
            return any(expands(c["kind"], needle[0], word) for word in tokens)
        # Test consecutive slices directly, including overlapping phrases.
        tf = sum(tokens[i:i+len(needle)] == needle for i in range(len(tokens)))
        if not tf:
            return 0
        column = [row[name] for row in corpus.values() if name in row]
        n = len(column)
        avg = sum(map(len, column)) / n
        idf = 0.0
        for term in needle:
            df = sum(term in row for row in column)
            idf += math.log1p((n - df + 0.5) / (df + 0.5))
        return idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(tokens) / avg))

    hits = []
    for key, doc in live.items():
        numbers = {v["name"]: v["value"] for v in doc["numbers"]}
        if not all(tag in doc["tags"] for tag in q["tags"]):
            continue
        if not all(r["name"] in numbers and r["low"] <= numbers[r["name"]] <= r["high"]
                   for r in q["ranges"]):
            continue
        matched = {"must": [], "should": [], "not": []}
        score = 0.0
        for c in q["clauses"]:
            weight = sum(contribution(name, tokens, c) for name, tokens in corpus[key].items()
                         if not c["field"] or name == c["field"])
            matched[c["occur"]].append(weight > 0)
            if c["occur"] != "not":
                score += weight * c["boost"]
        must, should = matched["must"], matched["should"]
        if any(matched["not"]) or not all(must) or (not must and should and not any(should)):
            continue
        value = numbers.get(q["sort"])
        hits.append((value is None, -(value or 0), -score, key))
    return [(key, -score) for _, _, score, key in sorted(hits)]


def run(binary, home, *args, data=None, reject=False):
    # Only the two explicitly supplied executables can be selected. Never
    # inherit agent paths, XDG overrides, or the caller's working directory.
    env = {"HOME": str(home), "PATH": "", "TMPDIR": str(home), "TZ": "UTC"}
    result = subprocess.run([binary, *args], cwd=home, env=env, timeout=30,
                            input="" if data is None else json.dumps(data, ensure_ascii=False),
                            capture_output=True, encoding="utf-8")
    if reject:
        assert result.returncode > 0 and not result.stdout, (args, data, result)
        return
    assert result.returncode == 0, (args, data, result.returncode, result.stderr)
    return result.stdout


class Index:
    def __init__(self, binary, home):
        self.binary = binary
        self.home = home
        self.live = {}
        self.generation = self.segments = self.checks = 0

    def cli(self, command, *args, **kwargs):
        raw = run(self.binary, self.home, command, self.home / "index", *args, **kwargs)
        if raw is not None:
            return json.loads(raw)

    def publish(self, documents=(), deletes=(), *, compact=False):
        if compact:
            result = self.cli("compact")
            self.segments = 1
        else:
            result = self.cli("commit", data=dict(documents=documents, deletes=deletes))
            self.segments += 1
            self.live.update((doc["id"], doc) for doc in documents)
            for key in deletes:
                self.live.pop(key, None)
        assert result["generation"] > self.generation, result
        self.generation = result["generation"]
        stats = self.cli("stats")
        assert stats["generation"] == self.generation and stats["segments"] == self.segments, stats
        assert stats["documents"] == len(self.live) and stats["bytes"] > 0, stats
        for doc in documents:
            assert self.cli("get", doc["id"]) == doc, doc["id"]
        for key in deletes:
            self.cli("get", key, reject=True)

    def check(self, q, raw=None):
        expected = rank(self.live, q)
        page = self.cli("search", data=q)
        context = (self.generation, q, expected, page)
        assert page["generation"] == self.generation and page["total"] == len(expected), context
        start = q["offset"]
        wanted = expected[start:start + q["limit"]]
        ids = [hit["id"] for hit in page["hits"]]
        assert ids == [key for key, _ in wanted], context
        for hit, (_, score) in zip(page["hits"], wanted):
            assert math.isclose(hit["score"], score, rel_tol=1e-8, abs_tol=1e-9), context
        if raw is not None:
            assert self.cli("query", raw) == page, (raw, page)
        self.checks += 1
        return page


def cases():
    yield query(limit=100), None
    yield query(sort="priority", limit=100), None
    yield query(clause("alpha"), limit=100), None
    yield query(clause("obsolete"), clause("vanished")), "obsolete vanished"
    yield query(clause("ALPHA", field="body"), clause("delta")), "body:ALPHA delta"
    yield query(clause("alpha", occur="must"), clause("beta", occur="not"),
                clause("gamma")), "+alpha -beta gamma"
    yield query(clause("v2", occur="must"), clause("alp", "prefix", "body", "must"),
                limit=100), None
    yield query(clause("delta", occur="not")), "-delta"
    yield query(clause("fast lane", "phrase")), '"fast lane"'
    yield query(clause("echo echo", "phrase", "body")), 'body:"echo echo"'
    yield query(clause("alpha beta", "phrase"), limit=100), None
    yield query(clause("alpha beta", "phrase"), offset=1, limit=2), None
    yield query(clause("alpha beta", "phrase", occur="not"), limit=100), None
    yield query(clause("mig", "prefix")), "mig*"
    yield query(clause("migartion", "fuzzy")), "migartion~"
    yield query(clause("migrtion", "fuzzy"), clause("migrration", "fuzzy"), limit=100), None
    yield query(clause("migrta", "fuzzy_prefix")), "migrta~*"
    yield query(clause("cafe", "fuzzy"), clause("東亰", "fuzzy")), None
    yield query(clause("alpha", boost=3.0), clause("alp", "prefix", boost=0.5),
                clause("beta", field="title", occur="not"), sort="priority", limit=100), None
    yield query(tags=[field("color", "blue"), field("color", "red")], limit=100), None
    yield query(ranges=[dict(name="priority", low=-1, high=1)], limit=100), None
    yield query(clause("alpha"), tags=[field("color", "red")],
                ranges=[dict(name="priority", low=-2, high=0)], sort="priority"), None
    for offset, limit in [(0, 0), (0, 3), (3, 3), (6, 8), (99, 5), (2**64 - 2, 8)]:
        yield query(clause("alpha"), offset=offset, limit=limit), None


def synthetic(index):
    rng = random.Random(20261224)
    vocabulary = "alpha Alpha ALPHA alpine alps beta gamma delta echo v2 migration migrate".split()

    def text():
        return "".join(rng.choice(vocabulary) + rng.choice((" ", " / ", ".", "_", "\n"))
                       for _ in range(rng.randint(1, 12)))

    def row(i):
        tags = [field("color", "red" if i % 2 else "blue")]
        if i % 5 == 0:
            tags.append(field("color", "blue" if i % 2 else "red"))
        numbers = [field("priority", i % 5 - 2)] if i % 4 else []
        return document(f"d{i:02}", text(), text(), tags, numbers, f"revision {rng.randrange(10000)}")

    docs = [row(i) for i in range(32)]
    rng.shuffle(docs)
    fixtures = [
        document("z", "fast", "lane echo gap echo"),
        document("a", "Fast, lane", "echo echo echo"),
        document("u", "café 東京", "migration migraines migrate migration"),
        document("old", "obsolete alpha", "alpha alpha beta"),
        document("gone", "alpha", "vanished"),
    ]
    for batch, deletes in [
        (fixtures, []),
        (docs[:1], []),
        (docs[1:12], []),
        (docs[12:], []),
        ([document("old", "new", "replacement")] + [row(i) for i in range(7)],
         ["gone", "d08", "absent"]),
        ([], ["d00", "d09", "d10"]),
        ([row(8), row(9)], ["d11"]),
    ]:
        index.publish(batch, deletes)
        for q, raw in cases():
            index.check(q, raw)

    # Rejected batches must leave the published snapshot intact.
    before = index.cli("stats")
    for batch, deletes in [([row(0), row(0)], []), ([row(1)], ["d01"])]:
        index.cli("commit", data=dict(documents=batch, deletes=deletes), reject=True)
        assert index.cli("stats") == before
    for bad in ['"unclosed', "title:", "alpha**"]:
        index.cli("query", bad, reject=True)
    pages = [index.check(q, raw)["hits"] for q, raw in cases()]
    index.publish(compact=True)
    assert [index.check(q)["hits"] for q, _ in cases()] == pages
    for key, doc in index.live.items():
        assert index.cli("get", key) == doc, key
    index.cli("get", "gone", reject=True)
    index.publish([row(0)], ["old"])
    for q, raw in cases():
        index.check(q, raw)
    print(f"Tallyho: {index.checks} pages checked through generation {index.generation}")


def differential(index, rust):
    """Compare IDs and totals. fr exposes no scores and uses its own tie-breaker."""
    home = index.home
    version = run(rust, home, "--version").split()
    assert version[-1] == "2.17.0", version
    rows = [
        ("ses_z", "Storage", "migration migration migration"),
        ("ses_b", "Release", "migration"),
        ("ses_a", "Review", "check migration before deploying the database schema"),
        ("ses_c", "Network", "constraint verification"),
    ]
    db = home / ".local/share/opencode/opencode.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    stamp = 1784110800000
    with closing(sqlite3.connect(db)) as con, con:
        con.executescript("""
            CREATE TABLE session_v2(id TEXT PRIMARY KEY, parent_id TEXT, directory TEXT,
                title TEXT, time_created INTEGER, time_updated INTEGER);
            CREATE TABLE session_message(id TEXT PRIMARY KEY, session_id TEXT, type TEXT,
                seq INTEGER, time_created INTEGER, time_updated INTEGER, data TEXT);
        """)
        for key, title, body in rows:
            con.execute("INSERT INTO session_v2 VALUES (?,NULL,?,?,?,?)",
                        (key, "/repo/db", title, stamp, stamp))
            con.execute("INSERT INTO session_message VALUES (?,?,'user',0,?,?,?)",
                        ("msg_" + key, key, stamp, stamp, json.dumps({"text": body})))
    index.publish([document(*row) for row in rows])
    listing = json.loads(run(rust, home, "--json", "--all", "--rebuild"))
    full = index.check(query())
    assert listing["meta"]["total"] == full["total"]
    assert sorted(s["id"] for s in listing["sessions"]) == [h["id"] for h in full["hits"]]
    for term, offset, limit in [
        ("migration", 0, 10), ("migration", 1, 1), ("migration", 3, 2),
        ("network", 0, 10), ("constraint", 0, 10), ("verif", 0, 10),
        ("constarint", 0, 10), ("unrelated", 0, 10),
    ]:
        # fr 2.17.0 combines a 5x exact clause with a fuzzy prefix for one word.
        q = query(clause(term, boost=5.0), clause(term, "fuzzy_prefix"),
                  offset=offset, limit=limit)
        page = index.check(q)
        ref = json.loads(run(rust, home, "--json", "--no-refresh", "--offset", str(offset),
                             "--limit", str(limit), term))
        assert ref["meta"]["total"] == page["total"], (term, ref, page)
        assert [s["id"] for s in ref["sessions"]] == [h["id"] for h in page["hits"]], (
            term, offset, ref, page)
    print(f"fast-resume 2.17.0: {index.checks} differential pages checked")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--rust", type=Path, help="path to Rust fast-resume 2.17.0")
    args = parser.parse_args()
    if not __debug__:
        parser.error("checks require Python assertions")
    binary = args.binary.resolve(strict=True)
    with TemporaryDirectory(prefix="tallyho-") as tmp:
        synthetic(Index(binary, Path(tmp)))
    if args.rust:
        with TemporaryDirectory(prefix="tallyho-fr-") as tmp:
            differential(Index(binary, Path(tmp)), args.rust.resolve(strict=True))
