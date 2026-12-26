"""Tests for the battery's own tools. They build no engine and fetch
nothing: where a tool needs an engine, tests/fake_engine.py stands in.

  python3 -I -m unittest discover -s tests -v
"""
import contextlib
import doctest
import io
import itertools
import json
import pathlib
import re
import sys
import tempfile
import tomllib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import analyze  # noqa: E402
import battery  # noqa: E402
import check_env  # noqa: E402
import export  # noqa: E402
import growth  # noqa: E402
import normalize  # noqa: E402
import prepare  # noqa: E402
import report  # noqa: E402
import scale  # noqa: E402
import short  # noqa: E402

FAKE = [sys.executable, "-I", str(ROOT / "tests" / "fake_engine.py")]


def load_tests(loader, tests, ignore):
    """Every rule of the normalizer carries its own example; run them."""
    tests.addTests(doctest.DocTestSuite(normalize))
    return tests


class Normalizer(unittest.TestCase):
    def test_equal_spellings_compare_equal(self):
        self.assertEqual(battery.norm("<p>a</p>\n"), battery.norm("<p>a</p>"))
        self.assertEqual(battery.norm('<a href="x" title="t">y</a>'), battery.norm('<a title="t" href="x">y</a>'))
        self.assertEqual(battery.norm("<hr />"), battery.norm("<hr>"))

    def test_different_content_stays_different(self):
        self.assertNotEqual(battery.norm("<p>a</p>"), battery.norm("<p>b</p>"))
        self.assertNotEqual(battery.norm("<p><em>a</em></p>"), battery.norm("<p><strong>a</strong></p>"))
        self.assertNotEqual(battery.norm("<pre><code>a  b</code></pre>"), battery.norm("<pre><code>a b</code></pre>"))

    def test_line_endings_are_normalized_first(self):
        self.assertEqual(battery.norm("<p>a\r\nb</p>"), battery.norm("<p>a\nb</p>"))

    def test_strict_is_at_least_as_strict(self):
        pairs = [("<p>a</p>", "<p>a</p>\n"), ('<img src="a" alt="x  y" />', '<img src="a" alt="x y" />')]
        for a, b in pairs:
            if battery.norm_strict(a) == battery.norm_strict(b):
                self.assertEqual(battery.norm(a), battery.norm(b))


class Consensus(unittest.TestCase):
    def test_more_than_half_is_needed(self):
        self.assertEqual(analyze.majority(["a", "a", "b"]), "a")
        self.assertIsNone(analyze.majority(["a", "a", "b", "b"]))
        self.assertIsNone(analyze.majority(["a", "b", "c"]))

    def test_a_failed_voter_counts_and_agrees_with_no_one(self):
        self.assertIsNone(analyze.majority(["a", "error", None, "a"]))
        self.assertEqual(analyze.majority(["a", "error", "a"]), "a")
        self.assertIsNone(analyze.majority(["error", "error"]))
        self.assertIsNone(analyze.majority([]))


class WorstCases(unittest.TestCase):
    def test_slope_of_linear_and_quadratic_growth(self):
        sizes = (1000, 4000, 16000, 64000)
        self.assertAlmostEqual(growth.fit_slope([(n, 50 * n) for n in sizes]), 1.0)
        self.assertAlmostEqual(growth.fit_slope([(n, 0.5 * n * n) for n in sizes]), 2.0)
        self.assertIsNone(growth.fit_slope([(1000, 5)]))

    def row(self, slope=1.0, failure=None, pace=None):
        return {"slope": slope, "failure": failure, "linear_pace_ms": pace}

    def failure(self, status, stderr="", kind=None):
        return {"status": status, "stderr": stderr, "kind": kind, "limit": battery.PATHO_TIMEOUT}

    def test_classes(self):
        limit_ms = 1000 * battery.PATHO_TIMEOUT
        self.assertEqual(analyze.classify(self.row(1.02)), "ok")
        self.assertEqual(analyze.classify(self.row(1.9)), "superlinear")
        self.assertEqual(analyze.classify(self.row(2.0, self.failure("timeout"), pace=100)), "blowup")
        # Timed out although the last finished size's pace left room: a blowup.
        self.assertEqual(analyze.classify(self.row(1.0, self.failure("timeout"), pace=limit_ms / 100)), "blowup")
        # Timed out at a linear pace that could not have finished: slow.
        self.assertEqual(analyze.classify(self.row(1.0, self.failure("timeout"), pace=limit_ms)), "unfinished")
        self.assertEqual(analyze.classify(self.row(1.0, self.failure("exit 1", "x", kind="refused"))), "refused")
        self.assertEqual(analyze.classify(self.row(1.0, self.failure("exit 139"))), "stack overflow")
        self.assertEqual(analyze.classify(self.row(1.0, self.failure("exit 1", "TypeError: x"))), "crash")

    def test_error_kind_reads_the_whole_text(self):
        self.assertEqual(battery.error_kind("exit 1", "Error: Document is too deeply nested"), "refused")
        self.assertEqual(battery.error_kind("exit 1", "Elements nested too deep at block level"), "refused")
        self.assertEqual(battery.error_kind("exit 1", "x\n" * 500 + "nesting limit exceeded\n" + "y\n" * 500), "refused")
        self.assertEqual(battery.error_kind("exit 1", "java.lang.StackOverflowError"), "stack overflow")
        self.assertEqual(battery.error_kind("exit 1", "RangeError: Maximum call stack size exceeded"), "stack overflow")
        self.assertEqual(battery.error_kind("exit -11", ""), "stack overflow")
        self.assertEqual(battery.error_kind("exit 1", "IndexError: list index out of range"), "crash")


class Inputs(unittest.TestCase):
    SPEC = ("# Title\n\n## Tabs\n\n" + "`" * 32 + " example\n→foo\n.\n<pre><code>→foo\n</code></pre>\n" + "`" * 32
            + "\n\n## Tables\n\n" + "`" * 32 + " example table\n| a |\n.\n<p>| a |</p>\n" + "`" * 32 + "\n")

    def test_spec_examples_are_parsed(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "spec.txt"
            path.write_text(self.SPEC, encoding="utf-8")
            found = prepare.examples(path)
        self.assertEqual([e["section"] for e in found], ["Tabs", "Tables"])
        self.assertEqual(found[0]["markdown"], "\tfoo\n")
        self.assertEqual(found[0]["html"], "<pre><code>\tfoo\n</code></pre>\n")
        self.assertEqual(found[1]["tags"], ["table"])

    def test_worst_case_patterns_scale_with_n(self):
        cases, gfm_only = prepare.patho_cases()
        self.assertGreaterEqual(len(cases), 79)
        self.assertLessEqual(gfm_only, set(cases))
        for name, generate in cases.items():
            small, large = generate(1000), generate(4000)
            self.assertIsInstance(small, str, name)
            self.assertGreater(len(large), len(small), name)


class ShortDocuments(unittest.TestCase):
    """The rule that chooses the short documents (tools/short.py)."""

    def test_pieces_are_ranked_by_the_examples_that_hold_them(self):
        examples = ["*a* *a* *a*\n", "**a**\n", "**a** b\n"]
        # Two examples hold "**" and "a" three; "*" occurs most and is in one.
        self.assertEqual(short.pieces(examples, 4), ["a", "**", " ", "*"])
        self.assertEqual(short.pieces(examples, 2), ["a", "**"])

    def test_one_word_and_one_number_at_most(self):
        self.assertEqual(short.pieces(["foo 1\n", "foo bar 22\n", "bar 1\n"], 9), [" ", "foo", "1"])

    def test_runs_of_one_kind_are_one_piece(self):
        self.assertEqual(short.pieces(["](/a_b  c\t\t\n\n1.\n"], 9), ["](/", "a", "_", "  ", "\t\t", "\n\n", "1", "."])

    def test_the_final_line_ending_of_an_example_is_not_a_piece(self):
        self.assertEqual(short.pieces(["a\n", "a\n"], 9), ["a"])

    def test_documents_are_every_sequence_once_with_a_final_line_ending(self):
        self.assertEqual(short.documents(["a", "*"], ((2, 2),)), ["a\n", "*\n", "aa\n", "a*\n", "*a\n", "**\n"])
        # "a" and "a\n" are the same document once each ends in a line ending.
        self.assertEqual(short.documents(["a", "\n"], ((2, 1),)), ["a\n", "\n"])
        # The third piece takes part in the short sequences only.
        found = short.documents(["a", "b", "c"], ((3, 1), (2, 2)))
        self.assertIn("c\n", found)
        self.assertIn("ab\n", found)
        self.assertNotIn("ac\n", found)

    def test_a_section_with_one_example_has_no_alphabet(self):
        examples = [{"markdown": "a\n", "s": "One"}, {"markdown": "b\n", "s": "Two"}, {"markdown": "b *\n", "s": "Two"}]
        self.assertEqual(short.alphabets(examples, lambda e: [e["s"]]),
                         [{"name": "Two", "examples": 2, "pieces": ["b", " ", "*"]}])

    def test_a_document_of_two_alphabets_is_rendered_once_and_counted_in_both(self):
        sets = [{"pieces": ["a", "b"]}, {"pieces": ["b", "c"]}]
        texts = short.number(sets)
        self.assertEqual(len(texts), len(set(texts)))
        b = texts.index("b\n")
        self.assertTrue(all(b in s["documents"] for s in sets))

    def test_the_shape_stays_in_its_limit_for_the_specifications_sections(self):
        # 26 sections of CommonMark, had they nothing in common.
        self.assertLess(26 * (sum(7 ** n for n in range(1, 5)) + 5 ** 5), 2 * short.LIMIT)


class StandingAlone(unittest.TestCase):
    """Who stands alone on a short document (analyze.judge)."""

    FAMILY = {"a": "a", "a-fork": "a", "b": "b", "c": "c", "d": "d", "other": "other"}
    VOTERS = ["a", "a-fork", "b", "c", "d"]

    def judge(self, **outputs):
        outputs = {"a": "x", "a-fork": "x", "b": "x", "c": "x", "d": "x", "other": "x",
                   **{k.replace("_", "-"): v for k, v in outputs.items()}}
        kind, verdicts = analyze.judge(outputs, self.VOTERS, self.FAMILY)
        return kind, sorted(e for e, alone in verdicts.items() if alone), sorted(verdicts)

    def test_all_agree(self):
        self.assertEqual(self.judge(), ("agreed", [], sorted(self.FAMILY)))

    def test_one_voter_departs(self):
        # Only the engine that departs can be judged: for every other one, the
        # rest do not agree. An engine without a vote is not judged either.
        self.assertEqual(self.judge(b="y"), ("apart", ["b"], ["b"]))

    def test_relatives_with_one_fault_do_not_hide_it_for_each_other(self):
        self.assertEqual(self.judge(a="y", a_fork="y"), ("apart", ["a", "a-fork"], ["a", "a-fork"]))
        self.assertEqual(self.judge(a="y", a_fork="z"), ("apart", ["a", "a-fork"], ["a", "a-fork"]))
        self.assertEqual(self.judge(a_fork="y"), ("apart", ["a-fork"], ["a", "a-fork"]))

    def test_any_other_division_is_a_split_and_says_nothing(self):
        self.assertEqual(self.judge(b="y", c="y"), ("split", [], []))
        self.assertEqual(self.judge(b="y", c="z"), ("split", [], []))
        self.assertEqual(self.judge(a="y", b="y"), ("split", [], []))

    def test_an_engine_without_a_vote_never_changes_the_verdict_on_others(self):
        self.assertEqual(self.judge(other="y"), ("agreed", ["other"], sorted(self.FAMILY)))

    def test_a_voter_that_fails_agrees_with_no_one(self):
        self.assertEqual(self.judge(b="error"), ("apart", ["b"], ["b"]))
        self.assertEqual(self.judge(b="error", c="error"), ("split", [], []))
        self.assertIsNone(analyze.unanimous(["error", "error"]))
        self.assertIsNone(analyze.unanimous([]))

    def test_families_follow_the_links_and_the_other_builds(self):
        engines = {"a": {"of": None}, "b": {"of": None}, "c": {"of": None}, "c-simd": {"of": "c"}, "d": {"of": None}}
        self.assertEqual(battery.families(engines, [("c", "b", "a fork"), ("b", "a", "a port")]),
                         {"a": "a", "b": "a", "c": "a", "c-simd": "a", "d": "d"})

    def test_every_relative_is_an_engine_and_comes_from_one_other(self):
        children = [child for child, _, _ in battery.RELATIVES]
        self.assertEqual(len(children), len(set(children)))
        self.assertLessEqual({e for child, parent, _ in battery.RELATIVES for e in (child, parent)}, set(battery.ENGINES))


class CostAgainstLength(unittest.TestCase):
    """The patterns of the scale phase (tools/scale.py) and what they show."""

    def test_a_pattern_is_the_same_one_repeated_or_turned(self):
        self.assertEqual(scale.shortest_period("ababab"), "ab")
        self.assertEqual(scale.shortest_period("aba"), "aba")
        self.assertEqual(scale.turned("ba"), scale.turned("ab"))
        self.assertNotEqual(scale.turned("aab"), scale.turned("abb"))

    def test_patterns_are_every_sequence_and_every_nesting_once(self):
        self.assertEqual(scale.patterns(["[", "a"]),
                         [("[", ""), ("a", ""), ("[a", ""), ("[[a", ""), ("[aa", ""), ("[", "a"), ("a", "[")])

    def test_a_run_followed_by_a_run_of_the_same_character_is_one_pattern(self):
        self.assertEqual(scale.patterns(["*", "**"]), [("*", "")])

    def test_a_document_fits_its_size_and_ends_in_a_line_ending(self):
        for pattern in (("[a", ""), ("[", "]"), ("a\n", ""), ("é", "")):
            text = scale.document(pattern, 1000)
            self.assertTrue(980 < len(text.encode("utf-8")) <= 1000 and text.endswith("\n"), pattern)
        self.assertEqual(scale.document(("[", "]"), 7), "[[[]]]\n")
        self.assertEqual(scale.document(("[", "]"), 1), "[]\n")

    def test_a_pattern_of_two_alphabets_is_measured_once_and_counted_in_both(self):
        alphabets = [{"pieces": ["a", "b"]}, {"pieces": ["b", "a"]}]
        found = scale.number(alphabets)
        self.assertEqual(len(found), len(set(found)))
        self.assertEqual(sorted(alphabets[0]["patterns"]), sorted(alphabets[1]["patterns"]))

    def test_patterns_of_the_fixed_list_are_marked(self):
        examples = [{"markdown": "[a\n", "section": "Links"}, {"markdown": "[a]\n", "section": "Links"}]
        with tempfile.TemporaryDirectory() as d:
            counts = scale.build(pathlib.Path(d), examples, [], [lambda n: "[a" * n + "\n"])
            sets = json.loads((pathlib.Path(d) / "sets.json").read_text())
        chosen = sets["commonmark"]["patterns"]
        self.assertEqual(counts, {"commonmark": len(chosen), "gfm": 0})
        self.assertEqual([p["open"] + p["close"] for p in chosen if p["fixed"]], ["[a"])

    def test_a_pattern_of_the_fixed_list_is_marked_whichever_way_it_is_turned(self):
        """The list and an alphabet can start the same endless text at
        different places, and the list can add a final line ending."""
        for pieces, generate, marked in (
                (["a["], lambda n: "[a" * n, ["a["]),
                (["a["], lambda n: "[a" * n + "\n", ["a["]),
                (["\na"], lambda n: "a\n" * n, ["\na"]),
                (["\na  "], lambda n: "a  \n" * n, ["\na  "]),
                (["a["], lambda n: "a[a[" * n, ["a["]),
                (["[", "]"], lambda n: "[" * n + "]" * n, ["[]"]),
                (["&", "\n"], lambda n: "&" * n, ["&"]),    # and not "&" with as many line endings after it
                (["a["], lambda n: "x" + "[a" * n, []),
                (["a["], lambda n: "[a", []),
                (["[", "]"], lambda n: "]" * n + "[" * n, ["]["])):
            saved, scale.short.alphabets = scale.short.alphabets, \
                lambda examples, key, pieces=pieces: [{"name": "One", "pieces": pieces}] if examples else []
            try:
                with tempfile.TemporaryDirectory() as d:
                    scale.build(pathlib.Path(d), [{}], [], [generate])
                    chosen = json.loads((pathlib.Path(d) / "sets.json").read_text())["commonmark"]["patterns"]
            finally:
                scale.short.alphabets = saved
            self.assertEqual([p["open"] + p["close"] for p in chosen if p["fixed"]], marked, generate(2))

    def test_the_fixed_list_takes_the_first_pattern_that_is_slow_in_enough_families(self):
        def found(**families):
            return {int(k[1:]): {"families": n, "fixed": k in ("p5",)} for k, n in families.items()}
        alphabets = [{"patterns": [0, 1, 2]}, {"patterns": [5, 2]}]
        self.assertEqual(analyze.candidates(alphabets, {}), set())
        self.assertEqual(analyze.candidates(alphabets, found(p0=2, p1=2)), set())
        self.assertEqual(analyze.candidates(alphabets, found(p0=2, p1=3, p2=9)), {1, 2})
        # The first one is on the list already, so the alphabet adds nothing.
        self.assertEqual(analyze.candidates(alphabets[1:], found(p5=3, p2=9)), set())


class Harness(unittest.TestCase):
    """The driver against the stand-in engine, in a scratch directory."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.dir.name)
        self.saved = {k: getattr(battery, k) for k in ("ROOT", "IN", "RES", "ENGINES", "TIMING")}
        battery.ROOT, battery.IN, battery.RES = root, root / "inputs", root / "results"
        battery.ENGINES = {"fake": battery.E(FAKE, "Python"), "fake-upper": battery.E(FAKE, "Python")}
        battery.TIMING = {"tiny": (1, 1, 3, 0, 60, None)}
        (battery.IN / "tiny").mkdir(parents=True)
        (battery.RES / "timing").mkdir(parents=True)
        self.docs = {"a.md": "# One\n\ntext & more\n", "b.md": "plain\n", "c.md": "# Two\n"}
        self.write_list("tiny", self.docs)

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(battery, k, v)
        self.dir.cleanup()

    def write_list(self, name, docs):
        paths = []
        for file, text in docs.items():
            path = battery.IN / "tiny" / file
            path.write_text(text, encoding="utf-8")
            paths.append(str(path))
        (battery.IN / f"{name}.lst").write_text("\n".join(paths) + "\n")

    def test_convert_returns_one_output_per_document(self):
        status, outs = battery.convert("fake", "commonmark", "tiny")
        self.assertEqual(status, "ok")
        self.assertEqual(outs, ["<h1>One</h1>\n<p>text &amp; more</p>\n", "<p>plain</p>\n", "<h1>Two</h1>\n"])

    def test_one_failing_document_costs_one_document(self):
        self.write_list("tiny", {**self.docs, "b.md": "REFUSE\n"})
        status, outs = battery.convert("fake", "commonmark", "tiny")
        self.assertNotEqual(status, "ok")
        self.assertEqual(outs[0], "<h1>One</h1>\n<p>text &amp; more</p>\n")
        self.assertIn("nesting limit", outs[1]["error"])
        self.assertEqual(outs[2], "<h1>Two</h1>\n")
        self.assertEqual(battery.digest(outs[1]), "error")

    def test_the_short_phase_from_the_documents_to_the_counts(self):
        """Three engines that agree and one, "fake-upper", that writes
        headings in capitals: it stands alone on headings and nothing else."""
        for name in ("fake-b", "fake-c"):
            battery.ENGINES[name] = battery.E(FAKE, "Python")
        examples = [{"markdown": "# a\n", "section": "Headings"}, {"markdown": "# a b\n", "section": "Headings"}]
        saved = short.SHAPE, short.CHUNK
        short.SHAPE, short.CHUNK = ((3, 3),), 7  # several lists
        try:
            counts = short.build(battery.IN / "short", examples, [])
        finally:
            short.SHAPE, short.CHUNK = saved
        sets = battery.short_sets()["commonmark"]
        self.assertEqual(sets["alphabets"][0]["pieces"], [" ", "#", "a"])
        self.assertEqual(counts["commonmark"], 3 + 9 + 27)
        self.assertEqual(len(sets["lists"]), 6)
        with contextlib.redirect_stdout(io.StringIO()):
            battery.short(["--jobs", "2"])
            battery.short(["--resume"])
        result = json.loads((battery.RES / "short" / "fake.commonmark.json").read_text())
        self.assertEqual((len(result["canonical"]), result["failed"]), (39, 0))

        summary = {"_meta": {"voters": {"commonmark": list(battery.ENGINES), "gfm": []}},
                   **{e: {"commonmark": {}, "gfm": {}} for e in battery.ENGINES}}
        saved = analyze.RES, analyze.ENGINES
        analyze.RES, analyze.ENGINES = battery.RES, battery.ENGINES
        try:
            analyze.short(summary)
            lines = "\n".join(analyze.short_differences("fake-upper", "commonmark", list(battery.ENGINES)))
            (battery.RES / "short" / "_sets.json").write_text(json.dumps({"commonmark": {**sets, "sha256": "0"}}))
            with self.assertRaises(SystemExit):
                analyze.load_short("commonmark")
        finally:
            analyze.RES, analyze.ENGINES = saved
        row = summary["_meta"]["short"]["commonmark"]["alphabets"][0]
        # A heading is "#", " ", and "a": the only sequence of three with a letter.
        self.assertEqual(row["canonical"], {"agreed": 38, "apart": 1, "split": 0})
        alone = {e: summary[e]["commonmark"]["short"]["alphabets"]["Headings"]["canonical"]["alone"] for e in battery.ENGINES}
        self.assertEqual(alone, {"fake": 0, "fake-upper": 1, "fake-b": 0, "fake-c": 0})
        self.assertIn("'# a\\n'", lines)
        self.assertNotIn("gfm", summary["_meta"]["short"])

    def test_an_engine_with_short_results_and_no_conformance_is_still_counted(self):
        ran = {e: {"failed": 0, "seconds": 1, "canonical": ["x"], "strict": ["x"]} for e in "abcd"}
        chosen = {"count": 1, "alphabets": [{"name": "Tabs", "examples": 2, "pieces": ["\t"], "documents": [0]}]}
        summary = {"_meta": {"voters": {"commonmark": ["a", "b", "c"], "gfm": []}}, "a": {"commonmark": {}}, "b": {}}
        saved = analyze.load_short, battery.families
        analyze.load_short = lambda flavor: (chosen, ran) if flavor == "commonmark" else (None, {})
        battery.families = lambda: {e: e for e in ran}
        try:
            analyze.short(summary)
        finally:
            analyze.load_short, battery.families = saved
        for engine in ran:
            self.assertEqual(summary[engine]["commonmark"]["short"]["alphabets"]["Tabs"]["canonical"], {"judged": 1, "alone": 0})

    def test_the_search_goes_on_past_a_document_that_hangs_or_fails(self):
        self.write_list("tiny", {"a.md": "a\n", "b.md": "HANG\n", "c.md": "c\n", "d.md": "REFUSE\n", "e.md": "e\n"})
        paths = battery.lines("tiny")
        times = battery.time_each("fake", "commonmark", paths, limit=1)
        self.assertEqual([pathlib.Path(p).name for p in paths if times[p] is None], ["b.md", "d.md"])
        self.assertEqual(list(times), paths)

    def rows(self, *ms, sizes=None):
        """What measure_case returns for a pattern that takes ms at each size."""
        sizes = sizes or [4096 * 4 ** i for i in range(len(ms))]
        return [{"n": n, "bytes": n, "ns": t and t * 1e6, "status": "ok" if t else "timeout", "flavor": "gfm", "stderr": "",
                 "out_bytes": 1, "rss_kib": 1} for n, t in zip(sizes, ms, strict=True)]

    def test_a_pattern_is_not_run_at_larger_sizes_once_its_growth_is_clear(self):
        # 300 ms at this growth is over 2 s at the next size, five times.
        for ms in ((25, 300), (1, 20, 300), (1, 2, 20, 400)):
            self.assertTrue(battery.clear_growth(self.rows(*ms)), ms)
            # A pattern that stops here is never judged linear.
            self.assertEqual(analyze.outcome(self.rows(*ms))["result"], "superlinear")
        self.assertFalse(battery.clear_growth(self.rows(1, 16)))         # the next size can finish
        self.assertFalse(battery.clear_growth(self.rows(75, 300)))       # linear
        self.assertFalse(battery.clear_growth(self.rows(30, 300)))       # superlinear by too little
        self.assertFalse(battery.clear_growth(self.rows(300)))
        self.assertFalse(battery.clear_growth(self.rows(25, 300, None)))
        # A harness that ends well without a time settles nothing.
        silent = [{**row, "status": "ok"} for row in self.rows(1, 20, None, 6000)]
        self.assertFalse(battery.clear_growth(silent[:3]))
        self.assertTrue(battery.clear_growth(silent))

    def test_a_close_verdict_is_measured_again_and_at_a_larger_size(self):
        one_slow, linear = (1, 4, 16, 64, 1000), (1, 4, 17, 65, 256)
        for name, runs, result, sizes in (
                ("linear", [linear], "ok", 5),
                ("slow once", [one_slow, (*linear, 1024)], "ok", 6),
                ("one jump", [one_slow, (*one_slow, 4000)], "ok", 6),
                ("slow", [(0.05, 0.46, 4.2, 39, 357), (0.05, 0.46, 4.2, 39, 357, 3300)], "superlinear", 6),
                ("slow, and too slow for the last size", [(0.05, 0.46, 4.2, 39, 357), (0.05, 0.46, 4.2, 39, 357, None)],
                 "superlinear", 5),
                ("clear", [(25, 300)], "superlinear", 2),
                ("timed out", [(1, 20, 240, None)], "blowup", 4),
                ("out of time, and linear", [(15, 60, 240, None), (1000,)], "ok", 4),
                ("out of time twice, and slow", [(15, 60, 240, None), (None,)], "blowup", 4),
                ("out of time twice, and unclear", [(60, 240, 960, None), (None,)], "unfinished", 4)):
            left, asked = [self.rows(*ms, sizes=[scale.SIZES[3]] if len(ms) == 1 else None) for ms in runs], []

            def measure_case(engine, flavor, case, sizes, *_, left=left, asked=asked):
                asked.append([size for size, _, _ in sizes])
                return left.pop(0)
            saved, battery.measure_case = battery.measure_case, measure_case
            try:
                data = battery.measure_suspect("fake", "gfm", 0, lambda size: pathlib.Path(__file__))
            finally:
                battery.measure_case = saved
            self.assertEqual((analyze.outcome(data)["result"], len(data), len(left)), (result, sizes, 0), name)
            second = [scale.SIZES[3]] if name.startswith("out") else [*scale.SIZES, scale.FAR_SIZE]
            self.assertEqual(asked, [list(scale.SIZES), second][:len(runs)], name)

    def test_the_search_drops_what_does_not_look_slow_a_second_time(self):
        """Eight patterns: linear, slow, linear but slow once at the last size
        of the search, failing, a little slow at every size, slow with renders
        too long for a second look, slow with one render slower yet, at a size
        that would hide the growth after it, and slow with both looks at that
        size slowed down."""
        calls, samples = [], []

        def time_each(engine, flavor, paths, count, *_):
            samples.append(count)
            calls.append([int(pathlib.Path(p).stem.split("-")[1]) for p in paths])
            out = {}
            for path, i in zip(paths, calls[-1], strict=True):
                length = pathlib.Path(path).stat().st_size
                ns = {0: 200 * length, 1: length ** 2 / 100, 2: 200 * length * (3 if len(calls) == 3 else 1),
                      3: None, 4: 10 * length ** 1.45, 5: length ** 2,
                      6: 3 * length ** 1.5 * (3 if len(calls) == 2 else 1),
                      7: length ** 2 / 100 * (6 if len(calls) in (2, 4) else 1)}[i]
                out[path] = ns
            return out
        chosen = {"patterns": [{"open": p, "close": ""} for p in "abcdefgh"]}
        saved, battery.time_each = battery.time_each, time_each
        try:
            self.assertEqual(battery.suspects("fake", "commonmark", pathlib.Path(self.dir.name), chosen),
                             [1, 3, 4, 5, 6, 7])
        finally:
            battery.time_each = saved
        self.assertEqual(calls, [[*range(8)], *[[0, 1, 2, 4, 5, 6, 7]] * 2, *[[1, 2, 4, 6, 7]] * 2])
        # A small document is quick, so its time is easily too long, and that hides growth.
        self.assertEqual(samples, [3, 3, 1, 3, 3])

    def test_the_scale_phase_from_the_patterns_to_the_counts(self):
        """Four engines that are slow on one word and refuse another."""
        for name in ("fake-b", "fake-c"):
            battery.ENGINES[name] = battery.E(FAKE, "Python")
        pieces = ["ok", "SLOW", "REFUSE"]
        patterns = [{"open": p, "close": "", "fixed": False} for p in pieces]
        chosen = {"sha256": "1", "patterns": patterns, "alphabets": [
            {"name": "Words", "examples": 2, "pieces": pieces, "patterns": [0, 1, 2]}]}
        (battery.IN / "scale").mkdir()
        (battery.IN / "scale" / "sets.json").write_text(json.dumps(
            {"commonmark": chosen, "gfm": {"sha256": "2", "patterns": [], "alphabets": []}}))
        saved = scale.SIZES, scale.FAR_SIZE, analyze.RES, analyze.ENGINES
        scale.SIZES, scale.FAR_SIZE = (4 << 10, 16 << 10, 64 << 10), 256 << 10
        analyze.RES, analyze.ENGINES = battery.RES, battery.ENGINES
        summary = {"_meta": {}}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                battery.PHASES["scale"](["--jobs", "2"])
                battery.PHASES["scale"](["--resume"])
            analyze.scale(summary)
            (battery.RES / "scale" / "_sets.json").write_text(json.dumps({"commonmark": {**chosen, "sha256": "0"}}))
            with self.assertRaises(SystemExit):
                analyze.scale({"_meta": {}})
        finally:
            scale.SIZES, scale.FAR_SIZE, analyze.RES, analyze.ENGINES = saved
        mine = summary["fake"]["commonmark"]["scale"]
        self.assertEqual((mine["patterns"], mine["measured"]), (3, 2))
        self.assertEqual(mine["results"], {"ok": 1, "superlinear": 1, "refused": 1})
        self.assertAlmostEqual(mine["rows"][1]["slope"], 2, places=2)
        self.assertEqual([b // a for a, b in itertools.pairwise((*scale.SIZES, scale.FAR_SIZE))], [4] * len(scale.SIZES))
        found = summary["_meta"]["scale"]["commonmark"]["found"]
        self.assertEqual(list(found), [1])
        self.assertEqual((found[1]["families"], found[1]["alphabets"], found[1]["qualifies"]), (4, ["Words"], True))

    def test_an_engine_without_a_flavor_is_unsupported(self):
        status, _ = battery.convert("fake-upper", "gfm", "tiny")
        self.assertEqual(status, "unsupported")

    def test_timing_rows_carry_relative_paths(self):
        block = battery.time_set("fake", "commonmark", "tiny")
        self.assertEqual(block["status"], "ok")
        self.assertEqual([r["file"] for r in block["rows"]],
                         ["inputs/tiny/a.md", "inputs/tiny/b.md", "inputs/tiny/c.md"])
        self.assertTrue(all(len(r["samples_ns"]) == 3 and r["bytes"] > 0 for r in block["rows"]))

    def test_timing_goes_on_past_a_document_the_engine_fails(self):
        self.write_list("tiny", {**self.docs, "b.md": "REFUSE\n"})
        block = battery.time_set("fake", "commonmark", "tiny")
        self.assertEqual([r["file"] for r in block["rows"]], ["inputs/tiny/a.md", "inputs/tiny/c.md"])
        self.assertEqual(list(block["failed"]), ["b.md"])

    def test_error_text_carries_no_machine_detail(self):
        text = f"Picked up JAVA_TOOL_OPTIONS: -Dproxy=example\nfailed at {battery.ROOT}/inputs/tiny/a.md\n"
        self.assertEqual(battery.scrub(text), "failed at inputs/tiny/a.md\n")

    def test_options_split_flags_from_engines(self):
        opts, engines = battery.options(["--rounds", "2", "--resume", "fake"], rounds=3, resume=False)
        self.assertEqual((opts["rounds"], opts["resume"], engines), (2, True, ["fake"]))
        with self.assertRaises(SystemExit):
            battery.options(["no-such-engine"])


class Reports(unittest.TestCase):
    """Export and report from a small made-up summary."""

    def summary(self):
        def engine(passed, mib, of=None):
            docs = {"real-all": {"reference_agree_pct": 99.5, "consensus_agree_pct": 100.0}}
            return {"meta": {"language": "C", "version": "1.0", "runtime": "gcc", "flavors": ["commonmark"],
                             "of": of, "settings": {"commonmark": "defaults", "gfm": "n/a"}},
                    "commonmark": {"conformance": {"spec_passed": passed, "spec_strict": passed, "spec_total": 652,
                                                   "spec_pct": 100 * passed / 652, "docs": docs},
                                   "timing": {"real-timing": {"mib_s": mib, "rounds": 3}}},
                    "patho": {"case": {"flavor": "commonmark", "result": "ok", "largest_ok_bytes": 64000,
                                       "largest_ok_ms": 1.0, "slope": 1.0, "out_ratio": 1.2,
                                       "largest_ok_out_bytes": 76800, "largest_ok_rss_mib": 3.0, "failure": None}}}
        return {"_meta": {"voters": {"commonmark": ["cmark"], "gfm": []}},
                "cmark": engine(652, 100.0), "other": engine(600, 250.0), "other-old": engine(590, 200.0, of="other")}

    def run_export(self, argv, summary=None):
        with tempfile.TemporaryDirectory() as d:
            res = pathlib.Path(d)
            (res / "summary.json").write_text(json.dumps(summary or self.summary()))
            saved = export.RES, export.OUT, report.EXPORT, report.ROOT
            export.RES, export.OUT, report.EXPORT, report.ROOT = res, res / "export", res / "export", res.parent
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    export.main(argv)
                data = {p.stem: json.loads(p.read_text())["rows"] for p in (res / "export").glob("*.json")}
                return data, report.build()
            finally:
                export.RES, export.OUT, report.EXPORT, report.ROOT = saved

    def test_speed_is_relative_to_the_reference(self):
        data, _ = self.run_export([])
        speed = {r["engine"]: r["vs_reference"] for r in data["throughput"]}
        self.assertEqual(speed, {"cmark": 1.0, "other": 2.5, "other-old": 2.0})
        self.assertNotIn("comparison", data)

    def test_no_dataset_is_named_after_an_engine(self):
        data, _ = self.run_export(["--compare", "other-old", "other"])
        fields = {key for rows in data.values() for row in rows for key in row} | set(data)
        self.assertFalse([f for f in fields if "zmark" in f.lower()])

    def test_short_documents_are_listed_without_a_total_or_a_ranking(self):
        summary = self.summary()
        counts = {"agreed": 7, "apart": 2, "split": 1}
        summary["_meta"]["short"] = {"commonmark": {"documents": 10, "voters": ["other"], "alphabets": [
            {"name": "Tabs", "examples": 3, "pieces": ["\t", "|", "`", "\n\n"], "documents": 10, "canonical": counts, "strict": counts}]}}
        for engine, alone in (("cmark", 1), ("other", 2)):
            summary[engine]["commonmark"]["short"] = {"alphabets": {"Tabs": {
                form: {"judged": 9, "alone": alone} for form in ("canonical", "strict")}}}
        data, text = self.run_export([], summary)
        self.assertEqual([r["canonical_alone"] for r in data["short_engines"]], [1, 2])
        self.assertIn("| Tabs | tab, `\\|`, `` ` ``, 2 line endings | 10 | 7 | 2 | 1 | 7 | 2 | 1 |", text)
        section = text.split("## Every Short Document")[1].split("\n## ")[0]
        self.assertIn("| Alphabet | cmark | other \\* |", section)
        self.assertIn("| Tabs | 1 | 2 |", section)
        self.assertIn("not the same as being wrong", section)
        self.assertNotIn("total |", section.lower())
        self.assertNotIn("## Every Short Document", self.run_export([])[1])

    def test_cost_against_length_keeps_the_battery_order(self):
        summary = self.summary()
        summary["_meta"]["scale"] = {"commonmark": {"patterns": 10, "families": 2, "found": {
            "3": {"open": "[|", "close": "", "fixed": False, "engines": ["cmark", "other"], "families": 2, "alphabets": ["Links", "Tabs"]},
            "4": {"open": "<", "close": ">", "fixed": False, "engines": ["other"], "families": 1, "alphabets": ["Links"],
                  "qualifies": True}}}}
        for engine, slow in (("cmark", 1), ("other", 2)):
            summary[engine]["commonmark"]["scale"] = {
                "patterns": 10, "measured": 4, "results": {"ok": 10 - slow, "superlinear": slow}, "seconds": 3.2}
        data, text = self.run_export([], summary)
        self.assertEqual([(r["engine"], r["linear"], r["superlinear"], r["crash"]) for r in data["scale_engines"]],
                         [("cmark", 9, 1, 0), ("other", 8, 2, 0)])
        self.assertEqual([(r["families"], r["engines"], r["qualifies"]) for r in data["scale_patterns"]],
                         [(2, ["cmark", "other"], "no"), (1, ["other"], "yes")])
        section = text.split("## Cost Against Length")[1].split("\n## ")[0]
        self.assertLess(section.index("| cmark | 9 | 10 | 1 |"), section.index("| other | 8 | 10 | 2 |"))
        self.assertIn("| `'<'`, then `'>'` | Links | 1 |", section)
        self.assertNotIn("Tabs", section)  # does not qualify, so it is in the dataset only
        self.assertNotIn("## Cost Against Length", self.run_export([])[1])

    def test_comparison_gives_before_and_after(self):
        data, _ = self.run_export(["--compare", "other-old", "other"])
        row = next(r for r in data["comparison"] if r["measure"] == "Throughput on READMEs, CommonMark")
        self.assertEqual((row["before"], row["after"], row["change_pct"], row["reference"]), (200.0, 250.0, 25.0, 100.0))
        with self.assertRaises(SystemExit):
            self.run_export(["--compare", "missing", "other"])

    def test_report_lists_every_engine_sorted_by_the_measure(self):
        _, text = self.run_export([])
        table = text.split("## Throughput")[1].split("## ")[0]
        self.assertLess(table.index("| other |"), table.index("| other-old |"))
        self.assertLess(table.index("| other-old |"), table.index("| cmark |"))
        self.assertIn("| cmark | 652 of 652 |", text)


class Environment(unittest.TestCase):
    def test_compare_names_each_state(self):
        rows = check_env.compare({"a": "1.0", "b": "2.0", "c": "3.0"}, {"a": "1.0", "b": "2.1", "c": None})
        self.assertEqual([r[3] for r in rows], ["same", "differs", "missing"])

    def test_every_pinned_tool_has_a_probe(self):
        pinned = json.loads((ROOT / "toolchain.json").read_text())["tools"]
        self.assertEqual(set(pinned), set(check_env.PROBES))


class RustBuilds(unittest.TestCase):
    """The three Rust builds share one harness, engines/rust/src/main.rs."""

    def features(self, build):
        return tomllib.loads((ROOT / "engines" / build / "Cargo.toml").read_text())["features"]

    def test_the_builds_of_the_pinned_commit_turn_on_the_same_features(self):
        rust, simd, baseline = (self.features(b) for b in ("rust", "rust-simd", "rust-baseline"))
        self.assertEqual(set(rust), set(simd))
        self.assertEqual(set(rust), set(baseline))
        self.assertEqual(rust["default"], simd["default"])
        # engines/setup.sh chooses for the second checkout, by what it has.
        self.assertEqual(baseline["default"], [])

    def test_the_second_checkout_calls_to_html_only_when_it_has_it(self):
        setup = (ROOT / "engines" / "setup.sh").read_text()
        pattern = re.search(r"grep -Eq '([^']+)' zmark-src/baseline/crates/zmark-core/src/lib\.rs", setup)
        self.assertIsNotNone(pattern)
        has = re.compile(pattern.group(1))
        # zmark-core's lib.rs since 704e28c, and before it.
        self.assertTrue(has.search("pub use session::{Session, to_html};"))
        self.assertFalse(has.search("pub use session::Session;"))
        self.assertFalse(has.search("pub use parser::{Document, parse_document};"))
        self.assertFalse(has.search("/// Like Session::to_html, in one call."))


if __name__ == "__main__":
    unittest.main()
