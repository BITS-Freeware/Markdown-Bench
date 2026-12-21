"""Tests for the battery's own tools. They build no engine and fetch
nothing: where a tool needs an engine, tests/fake_engine.py stands in.

  python3 -I -m unittest discover -s tests -v
"""
import contextlib
import doctest
import io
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
import normalize  # noqa: E402
import prepare  # noqa: E402
import report  # noqa: E402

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
        self.assertAlmostEqual(analyze.fit_slope([(n, 50 * n) for n in sizes]), 1.0)
        self.assertAlmostEqual(analyze.fit_slope([(n, 0.5 * n * n) for n in sizes]), 2.0)
        self.assertIsNone(analyze.fit_slope([(1000, 5)]))

    def row(self, slope=1.0, failure=None, pace=None):
        return {"slope": slope, "failure": failure, "linear_pace_ms": pace}

    def failure(self, status, stderr="", kind=None):
        return {"status": status, "stderr": stderr, "kind": kind}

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

    def run_export(self, argv):
        with tempfile.TemporaryDirectory() as d:
            res = pathlib.Path(d)
            (res / "summary.json").write_text(json.dumps(self.summary()))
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
