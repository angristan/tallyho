"""Exhaustive v2 CLI oracle: python3 -ISB tests/expressions.py ./th."""

import argparse
from collections import defaultdict
from itertools import combinations
import json
import math
from pathlib import Path
import random
import re
import subprocess
from tempfile import TemporaryDirectory


def field(name, value):
    return dict(name=name, value=value)


def row(i, rng):
    def text():
        return " ".join(rng.choices("red reed redder fox ox blue red".split(),
                                    k=rng.randint(2, 10)))

    # At most one alignment per start for the gapped three-word phrase.
    lines = ("red fox runs", "red gap fox runs", "red fox gap runs",
             "red gap fox gap runs", "red gap gap fox gap runs", "fox red runs",
             "red fox runs red fox runs", "red red red")
    fields = [field("body", text()), field("line", lines[i % len(lines)])]
    if i % 3:
        fields.append(field("title", text()))
    tags = [field("team", ("Red", "red", "Redwood", "Blue")[i % 4])]
    if i % 5 == 0:
        tags.extend([field("team", "Red"), field("team", "Redwood")])
    if i % 2:
        tags.append(field("state", "open"))
    nums = []
    if i % 6:
        nums.append(field("stamp", 100 - 10 * (i % 5)))
    if i % 7:
        nums.append(field("rank", i % 13 - 6))
    return dict(id=f"d{i:03}", text=fields, tags=tags, numbers=nums)


def leaf(text, kind="term", field="", boost=1.0, **extra):
    return dict(text=text, kind=kind, field=field, boost=boost, **extra)


def group(kind, *children, minimum=1, boost=1.0):
    return kind, children, minimum, boost


def query(tree, **options):
    """Serialize a recursive expression. The oracle evaluates the original tree."""
    nodes, clauses = [], []

    def emit(expr):
        if isinstance(expr, dict):
            node = dict(kind="leaf", clause=len(clauses))
            clauses.append(expr)
        else:
            kind, children, minimum, boost = expr
            node = dict(kind=kind, children=[emit(c) for c in children], boost=boost)
            if kind == "or":
                node["minimum"] = minimum
        nodes.append(node)
        return len(nodes) - 1

    emit(tree)
    return dict(nodes=nodes, clauses=clauses, **options)


def frequency(tokens, words, slop):
    if len(words) == 1:
        return tokens.count(words[0])
    return sum(pos[-1] - pos[0] + 1 - len(words) <= slop
               and [tokens[i] for i in pos] == words
               for pos in combinations(range(len(tokens)), len(words)))


def numbers(doc):
    return {f["name"]: f["value"] for f in doc["numbers"]}


class Snapshot:
    def __init__(self, live):
        self.live = live
        self.text = {}
        self.columns = defaultdict(list)
        for key, doc in live.items():
            self.text[key] = {}
            for f in doc["text"]:
                tokens = f["value"].lower().split()
                self.text[key][f["name"]] = tokens
                self.columns[f["name"]].append(tokens)

    def evaluate(self, expr, doc):
        # None means rejected. A successful negative or zero boost scores zero.
        if isinstance(expr, tuple):
            kind, children, minimum, boost = expr
            scores = [self.evaluate(c, doc) for c in children]
            if kind == "not":
                return 0.0 if scores == [None] else None
            matched = [s for s in scores if s is not None]
            required = len(children) if kind == "and" else minimum
            return sum(matched) * boost if len(matched) >= required else None

        kind, text, name = expr["kind"], expr["text"], expr["field"]
        if kind in ("tag", "tag_contains"):
            values = [f["value"] for f in doc["tags"] if f["name"] == name]
            found = text in values if kind == "tag" else any(text in v for v in values)
            return expr["boost"] if found else None

        scores = []
        for field_name, tokens in self.text[doc["id"]].items():
            if name and name != field_name:
                continue
            if kind in ("regex", "prefix"):
                if any(re.fullmatch(text, w) if kind == "regex" else w.startswith(text)
                       for w in tokens):
                    scores.append(1.0)
                continue
            words = text.lower().split()
            tf = frequency(tokens, words, expr.get("slop", 0))
            if tf:
                column = self.columns[field_name]
                n = len(column)
                avg = sum(map(len, column)) / n
                dfs = [sum(w in line for line in column) for w in words]
                idf = sum(math.log1p((n - df + 0.5) / (df + 0.5)) for df in dfs)
                scores.append(idf * 2.2 * tf / (tf + 1.2 * (0.25 + 0.75 * len(tokens) / avg)))
        return sum(scores) * expr["boost"] if scores else None

    def rank(self, tree, q):
        hits = []
        for key, doc in self.live.items():
            nums = numbers(doc)
            if "allowed_ids" in q and key not in q["allowed_ids"]:
                continue
            if not all(t in doc["tags"] for t in q.get("tags", [])):
                continue
            if not all(r["name"] in nums and r["low"] <= nums[r["name"]] <= r["high"]
                       for r in q.get("ranges", [])):
                continue
            score = self.evaluate(tree, doc)
            if score is None:
                continue
            decay = q.get("decay")
            if decay and decay["field"] in nums:
                age = decay["now"] - nums[decay["field"]]
                score *= 1 + decay["amplitude"] * 2 ** (-max(age, 0) / decay["half_life"])
            tie = nums.get(q.get("tie_break"))
            hits.append((-score, tie is None, -(tie or 0), key))
        return [(key, -score) for score, _, _, key in sorted(hits)]


LEVELS = [dict(kind="terms", field="team"),
          dict(kind="histogram", field="rank", interval=3),
          dict(kind="stats", field="stamp")]


def buckets(docs):
    teams = defaultdict(list)
    for doc in docs:
        for team in {t["value"] for t in doc["tags"] if t["name"] == "team"}:
            teams[team].append(numbers(doc))
    for team in sorted(teams, key=lambda t: (-len(teams[t]), t)):
        yield dict(path=[team], count=len(teams[team]))
        groups = defaultdict(list)
        for nums in teams[team]:
            if "rank" in nums:
                groups[nums["rank"] // 3 * 3].append(nums)
        for edge, rows in sorted(groups.items()):
            path = [team, str(edge)]
            yield dict(path=path, count=len(rows))
            stamps = [r["stamp"] for r in rows if "stamp" in r]
            if stamps:
                yield dict(path=path + ["stamp"], count=len(stamps), min=min(stamps),
                           max=max(stamps), sum=sum(stamps), avg=sum(stamps) / len(stamps))


def cases(rng):
    red = leaf("red", boost=1.5)
    fox = leaf("fox", field="title")
    exact = leaf("Red", "tag", "team", 2.0)
    contains = leaf("Red", "tag_contains", "team")
    regex = leaf("re(e|d).*", "regex", boost=0.5)
    prefix = leaf("re", "prefix")
    negative = group("not", group("or", exact, fox))
    optional = group("or", leaf("red", field="body"), fox, minimum=0, boost=0.5)
    decay = dict(field="stamp", now=100, half_life=10.0, amplitude=2.0)
    filtered = dict(tags=[field("state", "open")],
                    ranges=[dict(name="rank", low=-3, high=3)])
    allowed = ["d001", "d003", "d005", "d007", "d009", "d011", "d013", "absent"]
    yield red, {}
    yield leaf("red red", "phrase", "line"), {}
    for slop in range(3):
        yield leaf("red fox runs", "phrase", "line", slop=slop), {}
    yield leaf("re.", "regex"), {}
    yield group("or", regex, prefix, boost=2.0), {}
    yield exact, {}
    yield contains, dict(tie_break="stamp")
    yield negative, dict(tie_break="rank")
    yield group("not", negative), {}
    yield optional, {}
    yield group("and", contains, optional, boost=1.5), dict(decay=decay)
    yield group("or", red, fox, contains, minimum=2, boost=2.0), {}
    yield group("or", group("and", red, fox), contains), {}
    yield group("or", negative, leaf("red", boost=0.0), minimum=2), {}
    yield group("or", exact, fox, minimum=0), dict(decay=decay, tie_break="stamp")
    yield optional, dict(allowed_ids=[])
    yield optional, dict(allowed_ids=allowed, **filtered)
    yield group("or", contains, negative, red), dict(limit=0, **filtered)

    def random_expr(depth):
        if depth == 0 or rng.random() < 0.25:
            return rng.choice([red, fox, exact, contains, regex, prefix, negative,
                               leaf("red fox runs", "phrase", "line", slop=1)])
        if rng.random() < 0.2:
            return group("not", random_expr(depth - 1))
        children = [random_expr(depth - 1) for _ in range(rng.randint(2, 3))]
        return group(rng.choice(["and", "or"]), *children,
                     minimum=rng.randint(0, len(children)), boost=rng.choice([0.0, 0.5, 2.0]))

    for i in range(8):
        options = dict(offset=rng.randrange(12), limit=rng.randint(1, 8), tie_break="stamp")
        if i % 2:
            options.update(filtered)
        if i % 3 == 0:
            options["decay"] = decay
        yield group("or", random_expr(3), contains, minimum=i % 2), options


def check(cli, snapshot, generation, tree, options):
    q = query(tree, **({"offset": 0, "limit": 200} | options))
    ranked = snapshot.rank(tree, q)
    start = q["offset"]
    wanted = ranked[start:start + q["limit"]]
    page = cli("search", q)
    context = generation, q, len(ranked), wanted, page
    assert page["generation"] == generation and page["total"] == len(ranked), context
    top = cli("top", q)
    for hits in (page["hits"], top):
        assert [h["id"] for h in hits] == [k for k, _ in wanted], (context, hits)
        for hit, (_, score) in zip(hits, wanted):
            assert math.isclose(hit["score"], score, rel_tol=1e-8, abs_tol=1e-9), (context, hit)

    if "allowed_ids" in q or q["limit"] == 0:
        expected = list(buckets(snapshot.live[key] for key, _ in ranked))
        actual = cli("aggregate", dict(query=q, aggregation=dict(levels=LEVELS)))
        assert len(actual) == len(expected), (generation, q, expected, actual)
        for got, want in zip(actual, expected):
            for name, value in want.items():
                ok = math.isclose(got[name], value) if name == "avg" else got[name] == value
                assert ok, (generation, q, want, got)


def exercise(binary, home):
    def cli(command, data=None):
        result = subprocess.run(
            [binary, command, home / "index"], cwd=home, timeout=30,
            env={"HOME": str(home), "PATH": "", "TMPDIR": str(home), "TZ": "UTC"},
            input=json.dumps(data) if data is not None else "", capture_output=True, text=True)
        assert result.returncode == 0, (command, data, result.returncode, result.stderr)
        return json.loads(result.stdout)

    rng = random.Random(20261224)
    live = {}
    checks = 0
    generation = 0
    for ids, deletes in [
        (range(72), []),
        ([0, 1, 2, 5, 7, 72, 73], ["d003", "d009", "d011", "d017"]),
        ([], ["d001", "d002", "d013", "d070"]),
        ([3, 9, 11, 74], ["d005"]),
        ([], []),
    ]:
        if ids or deletes:
            docs = [row(i, rng) for i in ids]
            rng.shuffle(docs)
            result = cli("commit", dict(documents=docs, deletes=deletes))
            live.update((doc["id"], doc) for doc in docs)
            for key in deletes:
                del live[key]
            queries = list(cases(rng))
        else:
            # Replay the same random pages on the merged snapshot.
            result = cli("compact")
        assert result["generation"] > generation, result
        generation = result["generation"]
        snapshot = Snapshot(live)
        for tree, options in queries:
            check(cli, snapshot, generation, tree, options)
            checks += 1
    print(f"Tallyho v2: {checks} search/top pairs checked through generation {generation}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("checks require Python assertions")
    with TemporaryDirectory(prefix="tallyho-expressions-") as tmp:
        exercise(args.binary.resolve(strict=True), Path(tmp))
