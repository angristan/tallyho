"""Optional Boolean parser differential tests against Tantivy 0.26.2."""

import argparse
import json
import math
import subprocess
import sys
import tempfile


ROWS = ["", "the", "fox", "blue", "fox blue", "red", "red blue", "red fox", "red fox blue", "dog",
        "and", "or", "not", "fox and", "fox or", "fox not"]
# Keep term statistics comparable while making field selection observable.
TITLES = ROWS[::-1]
SCHEMA = dict(fields=[
    dict(name="body", kind="Text", analyzer=dict(tokenizer=dict(stopwords=["the"]))),
    dict(name="title", kind="Text"),
])


def cases():
    simple = [
        '', 'the', '+the', '-the', 'the the', 'the AND the', 'the^1', 'the^2', 'fox', '-fox', 'NOT fox',
        'NOT NOT fox', '*', '* AND -fox', '-fox AND -blue', 'fox NOT blue', 'fox AND -blue',
        'fox AND NOT blue', 'fox OR -blue', 'fox OR NOT blue', 'fox AND NOT the', 'fox (NOT blue)',
        'fox AND (-blue)', 'fox OR (NOT blue)', '-fox OR fox', '-fox OR -blue', 'fox -fox',
        'fox AND -fox', 'NOT fox AND NOT red', 'NOT fox OR NOT red', 'the AND NOT fox', 'the -fox',
        'the AND -fox', 'the NOT fox', 'the +fox', 'the OR -the', '-the OR the', 'the AND NOT the',
        '(the -fox)', '(the -fox) blue', '+(the -fox) blue', '+(NOT fox) +the blue',
        'the AND (the -fox)', 'fox AND (the the)', 'fox AND the^2', 'the^2 -fox', 'the^2 AND -fox',
        'fox AND (the^2)', 'the NOT fox^2', 'the AND (the the)', 'fox AND red OR -blue',
        'fox AND red OR NOT blue', '-fox AND blue OR red', '+fox AND red OR blue', 'fox OR red AND blue',
        'fox AND blue red', 'fox red OR blue', 'fox OR red blue', 'fox OR red OR blue', 'fox red blue',
        'red OR +fox', 'red +fox OR blue', 'red +fox AND blue', 'red AND +fox blue', 'red -fox OR blue',
        '-fox AND blue red', 'fox -blue AND red', '-fox blue AND red', '-fox -blue OR red',
        'fox OR +red OR blue', 'fox OR +the', '-fox OR +red', 'blue NOT fox OR red',
        'blue NOT fox AND red', 'blue (+fox)', 'blue +fox', 'blue (NOT fox) red',
        '(fox AND -red) (NOT blue)', 'fox OR the AND -blue', 'NOT (NOT fox) AND blue',
        'NOT (fox OR blue)', '-(-fox) red', '-(-fox)', '(NOT fox)^0', 'NOT fox^2', '-fox^2',
        '(NOT fox)^2 red', 'NOT (fox^2) red', 'fox NOT blue^2', 'fox^2 red', 'fox^2 fox^2',
        '(the -fox)^2', '(fox^2)^0.5', '(fox red)^2 blue', '(fox OR red)^2 AND blue',
        '(fox AND blue) OR (fox AND blue)', 'fox fox', 'fox AND fox', 'fox OR fox', 'fox red fox',
        'fox +fox fox', 'fox OR (fox)', '(fox OR fox) blue', '(fox AND fox) blue', 'fox OR fox blue fox',
        'fox OR fox AND fox', 'fox OR FOX', 'fox OR "fox"', 'body:fox OR fox', 'body:(fox OR red) blue',
        'title:(the OR body:fox)', 'body:"red fox" OR blue', 'bad:x', '-bad:x', 'bad:x bad:y',
        'bad:a -fox', 'fox AND bad:x OR red', 'fox OR bad:x AND blue', 'fox AND (bad:x)', '"a"* -fox',
        'fox OR "a"*', '(-fox)', 'NOT (NOT fox)', '-the OR -fox', 'the -fox OR red',
        'the AND blue OR -fox', 'fox AND the OR blue', '+the blue', 'fox (+blue)', '-fox -blue',
        'NOT fox OR NOT blue', 'NOT fox AND NOT blue', '+(NOT fox) +the -blue', '(-fox) (-blue)',
        'blue OR (red OR -fox)', 'NOT (red OR blue)', 'red OR -fox AND blue', 'fox AND +red blue',
        'fox AND red OR blue', 'fox AND red blue', '* OR -fox', '+* -fox', '-*', 'fox AND body:fox',
        'fox^2 fox', '(fox OR red)^2 blue^0.5', 'NOT fox^2 red', '(the^2)^2',
        'body:"red fox" OR title:blue', 'body:"red the blue" OR fox', 'body:(fox blue)',
        'body:(fox OR title:the)', 'body:(fox OR blue)^2', 'bad:x -fox', 'bad:x OR blue AND red',
        'fox OR body:"a"*', 'body:"a"* AND blue',
    ]
    # Malformed joins, partial operands and grouped duplicates. A strict rejection
    # can recover without a syntax warning (for example, a trailing AND).
    simple += [
        'AND', 'OR', 'NOT', '-', '+', '()', '( )', '(())', 'AND OR', 'AND fox', 'OR fox', 'NOT AND fox',
        'fox AND', 'fox OR', 'fox NOT', 'fox AND NOT', 'fox AND AND blue', 'fox OR OR blue',
        'fox AND OR blue', 'fox OR AND blue', 'fox OR AND blue red', 'fox AND OR blue red', 'fox AND ()',
        'fox OR ()', 'fox () blue', 'fox -()', '-()', 'NOT ()', '() ()', '() OR ()', '(bad:x)',
        '(bad:x bad:y)', 'bad:x bad:x', 'bad:x OR bad:x', 'bad:x AND bad:x', 'bad:x AND -bad:x',
        'bad:x^2', 'bad:x^2 AND fox', 'bad:x^2 -fox', 'bad:x AND -blue', 'bad:x OR -blue', 'bad:x -blue',
        'bad:x AND fox OR blue', 'fox OR bad:x blue', 'fox bad:x AND blue', 'fox AND bad:x blue',
        'fox AND bad:x OR blue', 'fox AND bad:x AND -blue', 'NOT -fox', '-+fox', '--fox', '++fox',
        '+-fox', '-NOT fox', 'NOT +fox', 'NOT NOT', '(fox', 'fox)', '(fox OR)', 'fox (OR blue)',
        'fox AND (OR blue)', 'fox OR (AND blue)', 'bad:(x y)', 'bad:(fox AND blue)',
        'bad:(fox OR title:blue)', '-bad:(x y)', '("a"* "a"*)', 'foo^', 'fox^x blue',
        'fox OR () AND red', 'foo::bar -blue', 'bad:x OR bad:y AND -fox', 'bad:x^1', '"x"* "x"*', 'foo:',
        'foo: bar', 'fox +', 'fox -', 'fox AND -', '"foo', 'NOT (', ')', '))', 'AND OR NOT',
        '(red fox)^2bad blue', 'fox AND : AND red', 'fox AND () OR red', 'fox () AND red', 'the AND',
        'the OR', 'the ()', '-fox AND', '-fox OR', 'NOT NOT NOT fox', '(fox OR fox) AND blue',
        'red AND (fox AND fox)', 'NOT the AND -red', '+(fox) red', '(+fox) red', 'fox AND +red OR blue',
        'bad:(fox title:blue) OR red', 'bad:(x y) title:blue', 'bad:(x OR y) bad:x', 'bad:(x OR y)^2',
        'bad:x^2 -bad:x^2', '"a"* "b"*', 'body:"a"* body:"a"*', '("a"* OR "a"*) AND blue', '((x)) x',
        '((x)^2)^3 x^6', 'fox^1 fox', 'fox^2.0 fox^2', '(the^2)^0.5', 'fox OR (fox^1)',
        'NOT fox NOT fox', 'NOT fox -fox', '+the -fox', 'NOT NOT -fox', '* AND bad:x',
        'bad:(x OR fox) -blue', 'a:foo AND title:fox', 'a:foo b:foo', 'bad:x AND bad:x OR -blue',
        'fox AND (the the)^2', 'fox AND (the OR the)', '(fox^2)^3 fox^6', 'fox AND (the -fox)^2',
        '() AND -fox', '+()', 'fox AND () OR -blue', '() ( )', 'NOT ""', 'title:(x OR title:x)',
        'body:(fox OR body:fox)', '(the AND fox) (fox AND the)', 'fox OR (fox OR fox)', 'body:"a"* "a"*',
        'a:IN [fox blue] red', 'bad:IN [fox blue] -red', 'bad:(x OR title:fox) AND blue', '() () ()',
        '( ) )', '() AND ()', 'fox () ()', '-foo NOT', '() +fox', '(fox ()', '()fox', 'fox ()^2',
        'fox AND ()^2', '()^2', 'fox AND (-blue) OR red', 'the OR -the^2', 'the OR the^2',
        '-fox AND -fox', 'foo AND bar AND', 'NOT OR', 'OR -fox', 'AND -fox', 'NOT (bad:x)',
        'foo: bar AND blue', 'body: fox', 'body: (fox OR red)', 'bad:(fox bad:x) title:the',
        'body: IN [fox blue]', 'bad:x^2 bad:x^2', 'bad:x bad:x^2', 'bad:x +bad:x', '+bad:x',
        'fox - blue', 'fox + blue', '+ fox', '- fox', 'fox^', 'fox^x', 'fox^2.', '(red fox)^bad blue',
        'fox AND : red', 'fox OR - blue', 'fox AND NOT -blue', 'foo (( ))', 'NOT () AND fox',
        'bad:x -bad:x', '(bad:x) (bad:x)', 'bad:x (bad:x)', 'NOT bad:x NOT bad:x', 'fox AND ', 'fox OR ',
        'NOT ', 'fox NOT ', 'fox )) red', 'body:NOT fox', 'body:AND', 'AND blue red', 'OR fox red',
        'AND fox AND red', 'OR fox AND blue red', 'foo: (title:fox)', '(fox fox)^2',
        '(fox OR fox)^2 red', '(fox fox) fox', '(fox AND fox) AND fox', 'fox fox OR fox',
        'fox OR fox fox', 'fox (fox fox)', 'fox AND (fox fox)', '(fox fox) AND (fox fox)',
        'fox AND (fox OR fox)', 'fox fox (fox) (fox OR fox)', 'red AND (fox fox)^2', '(bad:x^2)^3',
        '(bad:x bad:x)^2', 'bad:x bad:x^1', 'bad:x (bad:x)^2', 'fox AND -blue red',
        'fox AND blue NOT red', 'fox AND (blue OR )', 'fox AND (bad:x OR title:blue)',
        'fox AND (bad:x OR -red)', 'bad:(x)^2', 'fox + +red', 'fox NOT -red', 'bad:(fox bad:fox)',
        '"red fox', 'fox^1^2 OR blue', 'fox AND () AND red', 'bad:x^1 AND red', 'fox AND (bad:x^2)',
        'bad:IN [fox blue] red', 'foo AND bad:x^2', 'bad:x^2 AND fox red', '(fox fox)', '(fox fox)^1',
        '(fox OR fox) fox', '(foo foo)^2 (foo foo)^2', 'foo (foo foo)', 'foo AND (foo foo)',
        '(foo foo) AND (foo foo)', 'foo:x foo:(x)', '(+blue) fox', '(blue) fox', '(-blue) fox',
        '(foo foo) +foo', 'NOT (foo foo)', 'NOT (foo OR foo)^2', 'fox OR fox OR fox', 'fox^1.0 fox',
        'NOT   fox', 'foo AND  ', 'foo AND )', 'foo OR ()', 'foo OR -', 'fox AND  -', 'red AND AND fox',
        'AND fox red', 'foo AND (blue OR )', 'foo bad:', '+ foo', 'AND ', '+NOT fox', 'foo:OR blue',
        'foo: NOT fox', 'foo:+fox', 'NOT fox AND NOT fox', 'body:fox body:(fox)',
        'foo foo (foo) (foo OR foo)', 'fox AND (fox AND fox)', '((fox fox) fox) red', 'foo^1.00 foo',
        'foo::bar', 'foo:-', 'body: -', 'fox--red', '(fox)blue', '-fox OR blue -red', 'bad:(title:fox)',
        'body:fox OR body:(fox)', 'fox) red', 'NOT AND', 'fox OR -', ' ( ) ', 'fox^2.2x', 'fox^^2 red',
        'fox^bad red', 'bad: IN [fox blue] red', 'bad: (fox OR title:blue)', 'fox foo:', 'foo: OR blue',
        'foo: AND blue', 'fox^1^2 AND blue', 'fox^1^2 blue', 'foo^1^2^3 OR blue', 'fox^2^3x OR blue',
        'fox^1^red blue', 'fox ^2 OR blue', 'fox^2^3', 'fox^2^3^4 blue', 'fox^2 ^3 blue',
        'fox^2^x OR blue', 'fox^2^ red', 'fox^2. blue', '^red', '^2', '^2 OR blue', 'fox OR ^2',
        'fox AND ^2 blue', '(fox)^2^3 OR blue', 'fox AND *', '* AND fox', '* AND *', '* AND * AND fox',
        'fox +*', '+fox +*', '+fox *', '(fox AND *)^2', 'fox AND * AND -blue', 'fox AND (* OR blue)',
        'fox^1^2^3 OR blue', 'fox^2^red blue', 'fox^2.red OR blue', 'fox^2.2.red OR blue',
        '(fox^2^3 OR blue)', '* AND the', '+the *', '* the', '+* *', '* +*', '+fox * OR blue',
        '* AND (the the)', 'the AND * AND -blue', '* AND -blue', '+* -blue', '* AND fox^2', '(+fox *)^2',
        '(* AND (+blue *))^2', '+fox * *', '+* * +fox', '+* * blue', '* AND (fox OR blue)',
        '* AND (fox AND blue)', '+fox (* OR blue)', '(* AND fox)^2', '(* AND fox) OR blue',
        '+fox * OR -blue', 'fox AND * OR *', '* AND NOT fox', '* AND (* OR blue)', '* AND * OR blue',
        '* OR * AND fox', '+* * AND fox', '(* AND fox)^1', '* +blue * -red', '* AND (bad:x OR blue)',
        'the AND * OR blue', '((fox AND *) OR blue)^2', 'fox AND (*)', '(* AND -blue) AND fox',
        '(* AND *)^2', '(fox AND * AND *)^2', 'fox AND * AND (-blue)', 'fox AND -blue AND *',
        '-blue AND *', 'fox AND * OR (red AND *)', 'fox +* blue', 'fox^2 AND *', 'fox AND * AND blue',
        '(* OR fox) AND *', '* AND -blue OR red', '* AND -blue AND -fox',
    ]
    expanded = [
        "the", "the -fox", "title:the OR body:the", "body:the AND -blue",
        "fox fox", "fox OR body:fox", "+fox red", "fox AND -blue", "fox AND NOT blue",
        "fox OR red blue", "(fox AND blue)^2 red", 'body:"red fox" OR title:the',
        "(*)^2", "fox AND *", "+fox (* OR blue)", "(* AND red)^2", "* OR (* OR blue)",
        "body:(fox OR blue) AND title:red", "(the -fox) blue", "the^2", "NOT fox",
    ]
    for conjunction in (False, True):
        ordinary = dict.fromkeys(simple)
        for join in (" ", " AND ", " OR "):
            for left in ("fox", "+fox", "-fox", "NOT fox"):
                for right in ("blue", "+blue", "-blue", "NOT blue"):
                    ordinary[left + join + right] = None
        for outer in ("fox AND ", "+fox ", "* OR ", "+* ", "* AND ", "fox OR "):
            for inner in ("* *", "* AND *", "* OR *", "* the", "* AND the", "* AND -the",
                          "* OR blue", "* OR the", "* OR -blue", "* OR bad:x", "* AND -blue",
                          "* OR (blue OR red)", "* OR (blue -red)"):
                ordinary[outer + "(" + inner + ")"] = None
        for operand in ("fox", "(red OR fox)", "(fox AND *)", "-fox", "NOT fox"):
            for boost in ("^2.", "^1^2.", "^2^3.", "^.5", "^+2", "^-2", "^1e3", "^0.5", "^0"):
                ordinary[operand + boost + " OR blue"] = None
        for operand in ("fox AND *", "+* *", "* AND *", "fox fox", "fox NOT blue",
                        "* OR *", "fox (blue OR *)", "+fox (* OR blue)"):
            for boost in ("^2", "^0.5", "^0", "^1"):
                ordinary[f"(({operand}){boost})^2"] = None
                ordinary[f"(({operand}){boost} OR red)^2"] = None
        for sign in ("NOT blue", "-blue", "(-blue)", "(+blue)", "(NOT blue)"):
            for left in ("fox", "*", "+*", "+fox", "NOT fox"):
                ordinary[f"({left} {sign})^2"] = None
                ordinary[f"red OR ({left} {sign})^0.5"] = None
        for branch in ("fox AND NOT blue", "fox AND the^2", "* AND (the -fox)^0.5"):
            for alternative in (" OR *", " +*", " OR * OR NOT red"):
                ordinary[f"({branch}{alternative}) AND blue"] = None
                ordinary[f"+blue ({branch}{alternative})"] = None
        for excluded in ("(the AND -fox)", "(NOT blue)", "bad:x^2", "the^2",
                         "(blue AND NOT red)", "(+blue -* +red)", "(blue -blue)"):
            ordinary[f"blue AND (* -{excluded})"] = None
            ordinary[f"+blue (* AND -{excluded})"] = None
            ordinary[f"* OR (* OR {excluded})"] = None
        # No document contains foo. Empty scorers change wildcard scoring
        # only within the containing segment, including negated operands.
        for term in ("(foo)", "foo", "body:foo", "foo^2", '"foo"', '"blue foo"',
                     "(foo OR the)", "(foo AND red)", "(foo AND -blue)"):
            for pattern in ("blue AND (* -{})", "+blue (* AND -{})", "* OR (* -{})",
                            "* OR (* AND -{})", "blue AND (* OR {})", "* OR (* OR {})",
                            "* OR (* AND {})", "+blue (* OR {}) red"):
                ordinary[pattern.format(term)] = None
        for near_one in ("0.999999910", "0.999999911", "1.00000005", "1.00000006"):
            for expression in ("fox", "(fox fox)", "(fox AND *)", "the"):
                ordinary[expression + "^" + near_one] = None
            ordinary["fox^" + near_one + " fox"] = None
        for text in ordinary:
            yield text, ["body"], {}, conjunction
        for text in expanded:
            yield text, ["body", "title"], {"title": 1.5}, conjunction

        for text in [
            'fox', 'the', '+the fox', 'the AND fox', 'the OR red', 'the -blue', '-fox', 'fox AND -blue',
            'fox AND NOT blue', 'body:the AND -fox', '(fox OR red)^2', 'title:the OR body:the',
            'body:(red fox) OR title:blue', 'body:"red fox"^2 OR blue',
        ]:
            yield text, ["body", "title"], {"body": 1.5, "title": 2.0}, conjunction


# Reuse parsed queries across a commit. Only the second segment contains foo.
BATCHES = (["blue", "red", "dog"], ["blue", "foo", "blue foo", "red foo"])
SEGMENT_CASES = [
    "blue AND (* OR foo)", "blue AND (* -foo)", "+blue (* AND -foo)", "* OR (* -foo)",
    "* OR (* AND -foo)", "* OR (* OR foo)", "+blue (* OR foo) red", "blue AND (* OR (red AND foo))",
    "blue AND (* OR \"blue foo\")", "blue AND (* OR foo^2)", "(blue AND (* OR foo))^2",
    "blue AND (* OR (foo -red))", "blue AND (* OR (foo AND -red))", "blue AND (* OR (+foo -red))",
    "blue AND (* OR (-foo -red))", "blue AND (* -(-foo -red))", "blue AND (* OR (-foo -missing))",
    "blue AND (* OR (foo -foo))", "(* OR foo) AND (* OR dog)", "blue AND (* -(foo OR red))",
]


def segment_reference(tv):
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    builder.add_text_field("body")
    index = tv.Index(builder.build())
    writer = index.writer(num_threads=1)
    queries = []
    for generation, rows in enumerate(BATCHES, 1):
        for i, row in enumerate(rows):
            writer.add_document(tv.Document(id=f"{generation}-{i}", body=row))
        writer.commit()
        index.reload()
        searcher = index.searcher()
        if searcher.num_segments != generation:
            raise ValueError((generation, searcher.num_segments))
        if generation == 1:
            for text in SEGMENT_CASES:
                queries.append(index.parse_query(text, ["body"]))
                query, errors = index.parse_query_lenient(text, ["body"])
                if errors:
                    raise ValueError((text, errors))
                queries.append(query)
        yield [{searcher.doc(addr).get_first("id"): score
                for score, addr in searcher.search(q, limit=20).hits} for q in queries]
    writer.wait_merging_threads()


def compare_segments(cli, snapshots):
    schema = dict(fields=[dict(name="body", kind="Text")])
    queries = []
    checked = 0
    for generation, (rows, expected) in enumerate(zip(BATCHES, snapshots, strict=True), 1):
        docs = [dict(id=f"{generation}-{i}", fields=[dict(name="body", value=dict(Text=dict(value=row)))])
                for i, row in enumerate(rows)]
        cli("commit-typed", dict(schema=schema, documents=docs))
        if cli("stats", None)["segments"] != generation:
            raise ValueError(("segments", generation))
        if generation == 1:
            for text in SEGMENT_CASES:
                request = dict(text=text, options=dict(tantivy_boolean=True, default_fields=["body"]))
                queries.append(cli("parse-index", request))
                queries.append(cli("parse-index-lenient", request)["query"])
        for i, (q, scores) in enumerate(zip(queries, expected, strict=True)):
            query = dict(q, tantivy_stats=True, tantivy_norms=True)
            page = cli("search", query)
            hits = {hit["id"]: hit["score"] for hit in page["hits"]}
            if page["total"] != len(scores) or hits.keys() != scores.keys():
                raise ValueError((generation, SEGMENT_CASES[i // 2], scores, hits))
            for key, value in hits.items():
                detail = cli("explain", query, False, key)
                if (not math.isclose(value, scores[key], rel_tol=2e-6, abs_tol=2e-6) or
                        not detail["matched"] or detail["score"] != value):
                    raise ValueError((generation, SEGMENT_CASES[i // 2], key, scores[key], value, detail))
                checked += 1
    print(f"{len(queries)} Boolean queries reused across two generations, {checked} scores and explanations")


def reference(tv):
    builder = tv.SchemaBuilder()
    builder.add_text_field("id", stored=True, tokenizer_name="raw")
    builder.add_text_field("body", tokenizer_name="filtered")
    builder.add_text_field("title")
    index = tv.Index(builder.build())
    analyzer = (tv.TextAnalyzerBuilder(tv.Tokenizer.simple()).filter(tv.Filter.lowercase())
                .filter(tv.Filter.custom_stopword(["the"])).build())
    index.register_tokenizer("filtered", analyzer)
    writer = index.writer(num_threads=1)
    for i, row in enumerate(ROWS):
        writer.add_document(tv.Document(id=str(i), body=row, title=TITLES[i]))
    writer.commit()
    writer.wait_merging_threads()
    index.reload()
    searcher = index.searcher()

    def scores(q):
        hits = searcher.search(q, limit=len(ROWS)).hits
        return {searcher.doc(addr).get_first("id"): score for score, addr in hits}

    for text, fields, boosts, conjunction in cases():
        opts = dict(field_boosts=boosts, conjunction_by_default=conjunction)
        parsed, errors = index.parse_query_lenient(text, fields, **opts)
        expected = scores(parsed)
        try:
            strict = index.parse_query(text, fields, **opts)
        except ValueError:
            strict_scores = None
        else:
            strict_scores = scores(strict)
        # Strict parsing can flatten nested alternatives. With a required
        # sibling, the resulting match-all can score differently in each mode.
        yield strict_scores, [type(e).__name__ for e in errors], expected


def client(th, root):
    def cli(command, data, reject=False, *args):
        proc = subprocess.run([th, command, root, *args], input=json.dumps(data) if data is not None else "", text=True,
                              capture_output=True, timeout=10)
        if reject:
            if (proc.returncode, proc.stdout, proc.stderr) != (
                    1, "", "th: invalid arguments, document or query\n"):
                raise ValueError((command, data, proc))
            return None
        if proc.returncode:
            raise ValueError((command, data, proc.stderr))
        return json.loads(proc.stdout)
    return cli


def compare(cli, results):
    docs = [dict(id=str(i), fields=[dict(name=f, value=dict(Text=dict(value=rows[i])))
                                   for f, rows in (("body", ROWS), ("title", TITLES))])
            for i in range(len(ROWS))]
    cli("commit-typed", dict(schema=SCHEMA, documents=docs))
    checked = rejected = 0
    for (text, fields, boosts, conjunction), (strict_scores, errors, scores) in zip(cases(), results, strict=True):
        options = dict(tantivy_boolean=True, tantivy_phrase_prefix=True, default_fields=fields,
                       conjunction_by_default=conjunction,
                       field_boosts=[dict(field=f, boost=b) for f, b in boosts.items()])
        request = dict(text=text, options=options)
        invalid = strict_scores is None
        strict = cli("parse-index", request, invalid)
        recovered = cli("parse-index-lenient", request)
        warnings = recovered["warnings"]
        excluding = sum(w["message"] == "only excluding terms given" for w in warnings)
        if len(warnings) != len(errors) or excluding != errors.count("AllButQueryForbiddenError"):
            raise ValueError((request, errors, warnings))
        rejected += invalid
        for mode, query, expected in (("lenient", recovered["query"], scores),
                                      ("strict", strict, strict_scores)):
            if query is None:
                continue
            page = cli("search", {**query, "limit": len(ROWS),
                                  "tantivy_stats": True, "tantivy_norms": True})
            hits = {hit["id"]: hit["score"] for hit in page["hits"]}
            if page["total"] != len(expected) or len(page["hits"]) != len(expected) or hits.keys() != expected.keys():
                raise ValueError((mode, request, expected, hits, query))
            for key, value in expected.items():
                if not math.isclose(hits[key], value, rel_tol=2e-6, abs_tol=2e-6):
                    raise ValueError((mode, request, key, value, hits[key], query))
                checked += 1
    print(f"{len(results)} strict/lenient Boolean queries, {rejected} recovered, {checked} scores")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        sys.path.insert(0, sys.argv[2])
        import tantivy as tv

        if not tv.__version__.startswith("tantivy v0.26.2,"):
            raise ValueError(tv.__version__)
        print(json.dumps([list(reference(tv)), list(segment_reference(tv))], allow_nan=False))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("th")
        parser.add_argument("--binding", required=True)
        args = parser.parse_args()
        worker = [sys.executable, "-ISB", __file__, "--worker", args.binding]
        results, snapshots = json.loads(subprocess.check_output(worker))
        with tempfile.TemporaryDirectory() as root:
            compare(client(args.th, root), results)
        with tempfile.TemporaryDirectory() as root:
            compare_segments(client(args.th, root), snapshots)
