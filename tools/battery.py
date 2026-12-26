"""The battery driver. Every engine runs through its own harness (engines/*),
all speaking one protocol, so every phase treats engines alike.

  python3 tools/battery.py conformance [ENGINE...]   run the engines, keep raw HTML, score
  python3 tools/battery.py score [ENGINE...]         score the kept HTML again (after a normalizer change)
  python3 tools/battery.py timing [--rounds N] [--resume] [--set NAME] [--redo] [ENGINE...]
  python3 tools/battery.py patho [--jobs N] [ENGINE...]
  python3 tools/battery.py scale [--jobs N] [--resume] [ENGINE...]
  python3 tools/battery.py short [--jobs N] [--resume] [ENGINE...]
  python3 tools/battery.py memory [ENGINE...]
  python3 tools/battery.py startup [ENGINE...]
  python3 tools/battery.py instructions [ENGINE...]

Results go to results/<phase>/<engine>.<flavor>.json; the raw HTML of the
conformance and short phases goes to results/raw/.
"""
import functools
import gzip
import hashlib
import json
import math
import os
import pathlib
import queue
import random
import re
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENG = ROOT / "engines"
IN = ROOT / "inputs"
RES = ROOT / "results"
sys.path.insert(0, str(ROOT / "tools"))
import growth  # noqa: E402
import scale  # noqa: E402
from normalize import normalize_html  # noqa: E402

RS = [str(ENG / "rust/target/release/rsbench")]
RS_BASE = [str(ENG / "rust-baseline/target/release/rsbench")]
RS_SIMD = [str(ENG / "rust-simd/target/release/rsbench")]
NODE = ["node", str(ENG / "js/harness.mjs")]
PY = [str(ENG / "py/venv/bin/python"), "-I", str(ENG / "py/harness.py")]
RUBY = ["ruby", str(ENG / "ruby/harness.rb")]
PHP = ["php", "-d", "opcache.enable_cli=1", "-d", "opcache.jit=tracing",
       "-d", "opcache.jit_buffer_size=128M", "-d", "memory_limit=-1", str(ENG / "php/harness.php")]
JAVA = ["java", "-cp", f"{ENG}/java/classes:{ENG}/java/lib/*", "Harness"]
DOTNET = [str(ENG / "dotnet/out/mdbench")]
PANDOC = ["python3", "-I", str(ENG / "pandoc/harness.py")]
RUBY_ENV = {"GEM_HOME": str(ENG / "ruby/gems"), "GEM_PATH": str(ENG / "ruby/gems")}

BOTH, CM = ("commonmark", "gfm"), ("commonmark",)


def E(cmd, lang, flavors=BOTH, native=False, env=None, of=None):
    """of: the engine this entry is another build or calling mode of. Such an
    entry is measured like any other but never votes in the consensus and is
    left out of cross-engine rankings."""
    return {"cmd": cmd, "lang": lang, "flavors": flavors, "native": native, "env": env or {}, "of": of}


ENGINES = {
    "zmark": E(RS, "Rust", native=True),
    "pulldown-cmark": E(RS, "Rust", native=True),
    "comrak": E(RS, "Rust", native=True),
    "markdown-rs": E(RS, "Rust", native=True),
    "cmark": E([str(ENG / "c/cmark-bench")], "C", CM, native=True),
    "cmark-gfm": E([str(ENG / "c/cmark-gfm-bench")], "C", native=True),
    "md4c": E([str(ENG / "c/md4c-bench")], "C", native=True),
    "goldmark": E([str(ENG / "go/gobench")], "Go", native=True),
    "marked": E(NODE, "JavaScript"),
    "markdown-it": E(NODE, "JavaScript"),
    "micromark": E(NODE, "JavaScript"),
    "commonmark.js": E(NODE, "JavaScript", CM),
    "markdig": E(DOTNET, "C#"),
    "commonmark-java": E(JAVA, "Java"),
    "flexmark-java": E(JAVA, "Java"),
    "league-commonmark": E(PHP, "PHP"),
    "markdown-it-py": E(PY, "Python"),
    "mistune": E(PY, "Python"),
    "python-markdown": E(PY, "Python"),
    "kramdown": E(RUBY, "Ruby", env=RUBY_ENV),
    "redcarpet": E(RUBY, "Ruby", env=RUBY_ENV),
    "pandoc": E(PANDOC, "Haskell"),
    # Other builds and calling modes of one engine (see E's `of`).
    "pulldown-cmark-simd": E(RS_SIMD, "Rust", native=True, of="pulldown-cmark"),
    "zmark-session": E(RS, "Rust", native=True, of="zmark"),
    "zmark-baseline": E(RS_BASE, "Rust", native=True, of="zmark"),
    "zmark-wasm": E(NODE, "Rust→wasm (Node)", of="zmark"),
    "zmark-wasm-html": E(NODE, "Rust→wasm (Node)", of="zmark"),
    "zmark-wasm-baseline": E(NODE, "Rust→wasm (Node)", of="zmark"),
}
# An entry whose harness is not built is skipped (the baseline builds are optional).

# Relatives: an engine, the engine it comes from, and what its own project
# says about that. Two forks of one engine can share a fault, and each would
# then keep the other from standing alone, so the `short` phase judges an
# engine by the voters outside its family (see families). Only what a project
# says of itself counts: likeness in the results is what is being measured.
RELATIVES = [
    ("cmark-gfm", "cmark", "a fork"),
    ("comrak", "cmark-gfm", "modeled on its code as closely as possible at first"),
    ("zmark", "cmark", "written to render CommonMark byte for byte like it"),
    ("commonmark-java", "commonmark.js", "started as a port"),
    ("flexmark-java", "commonmark-java", "a fork"),
    ("league-commonmark", "commonmark.js", "based on it"),
    ("markdown-it-py", "markdown-it", "a port"),
    ("micromark", "cmark-gfm", "follows how cmark and cmark-gfm work, confirmed with tests"),
    ("markdown-rs", "micromark", "a sibling project, which follows the same two parsers"),
]
# cmark and commonmark.js are not linked. Each project calls the other a
# reference implementation of the specification, but neither says that it was
# forked from, ported from, based on, or written to match the other. (With
# the pinned versions, linking them would change the verdict on one short
# document, in GFM, for two engines without a vote.)


def families(engines=None, relatives=None):
    """{engine: the name of its family}. A family is every engine linked by
    RELATIVES, and the other builds of each."""
    engines = ENGINES if engines is None else engines
    parent = {a: b for a, b, _ in (RELATIVES if relatives is None else relatives)}
    out = {}
    for engine, e in engines.items():
        name = e["of"] or engine
        while name in parent:
            name = parent[name]
        out[engine] = name
    return out


# How each harness sets its engine up, in words, for the report. The rule:
# CommonMark flavor is the engine's strict CommonMark mode; GFM flavor adds
# the five GFM extensions (tables, strikethrough, autolinks, task lists, tag
# filter) as far as the engine or its own project's plugins provide them,
# with the documented options that bring it closest to the GFM spec. Raw HTML
# and every URL scheme pass through wherever the engine has a switch for it,
# because the spec's examples assume that. Nothing else is turned on.
SETTINGS = {
    "zmark": ("Options::new(), zmark_core::to_html (the one call its documentation gives for HTML alone)",
              "+ every extension of zmark_ext::by_name(\"gfm\"). No switch for URL schemes: "
              "javascript:, vbscript:, file:, and non-image data: links are always emptied"),
    "zmark-session": ("as zmark, through one reused zmark_core::Session; the result is copied out", "same"),
    "zmark-baseline": ("as zmark, built from a second checkout (see the README, Measuring a Change); a checkout "
                       "from before zmark_core::to_html uses try_parse_with + basic_html::render_with", "same"),
    "zmark-wasm": ("renderHtmlWith(text, new Options()) in Node", "+ enableBuiltin('gfm')"),
    "zmark-wasm-html": ("as zmark-wasm, the HTML-only module", "same"),
    "zmark-wasm-baseline": ("as zmark-wasm, the module in the second checkout", "same"),
    "pulldown-cmark": ("Parser::new_ext(Options::empty()) + html::push_html into a String pre-sized at 1.5x the input "
                       "(as its documentation shows); default features, so no SIMD",
                       "ENABLE_TABLES | STRIKETHROUGH | TASKLISTS | GFM. It has no bare-URL autolinks and no tag filter"),
    "pulldown-cmark-simd": ("as pulldown-cmark, built with its opt-in `simd` feature", "same"),
    "comrak": ("markdown_to_html, render.unsafe", "+ table, strikethrough, autolink, tasklist, gfm_quirks. It has no tag filter"),
    "markdown-rs": ("to_html_with_options with allow_dangerous_html and allow_dangerous_protocol",
                    "Options::gfm() with the same two switches"),
    "cmark": ("cmark_markdown_to_html(CMARK_OPT_UNSAFE)", "not available"),
    "cmark-gfm": ("parser + cmark_render_html(CMARK_OPT_UNSAFE), no extensions",
                  "+ table, strikethrough, autolink, tagfilter, tasklist"),
    "md4c": ("md_html with MD_DIALECT_COMMONMARK into a buffer pre-sized at 1.5x the input",
             "MD_DIALECT_GITHUB (tables, strikethrough, task lists, permissive autolinks). It has no tag filter"),
    "goldmark": ("goldmark.New(html.WithUnsafe()), Convert into a fresh bytes.Buffer", "+ extension.GFM. It has no tag filter"),
    "marked": ("new Marked({gfm: false})", "new Marked({gfm: true}). It has no tag filter"),
    "markdown-it": ("new MarkdownIt('commonmark'), validateLink always true",
                    "new MarkdownIt('default', {html: true, linkify: true}), linkify on its defaults. "
                    "It has no task lists and no tag filter"),
    "micromark": ("micromark(text, {allowDangerousHtml, allowDangerousProtocol})", "+ micromark-extension-gfm"),
    "commonmark.js": ("new Parser() + new HtmlRenderer()", "not available"),
    "markdig": ("new MarkdownPipelineBuilder().Build()",
                "+ UsePipeTables({UseGfmRules: true}), strikethrough, UseAutoLinks, UseTaskLists. It has no tag filter"),
    "commonmark-java": ("Parser.builder() + HtmlRenderer.builder()",
                        "+ its tables, strikethrough, autolink, and task-list-items extensions. It has no tag filter"),
    "flexmark-java": ("ParserEmulationProfile.COMMONMARK, SUPPRESSED_LINKS empty",
                      "ParserEmulationProfile.GITHUB + tables (with flexmark's four documented GFM table options), "
                      "strikethrough, autolink, task lists. It has no tag filter"),
    "league-commonmark": ("CommonMarkConverter, html_input allow, allow_unsafe_links", "GithubFlavoredMarkdownConverter, same switches"),
    "markdown-it-py": ("MarkdownIt('commonmark'), validateLink always true",
                       "MarkdownIt('gfm-like') + mdit-py-plugins task lists. It has no tag filter"),
    "mistune": ("create_markdown with HTMLRenderer(escape=False, allow_harmful_protocols=True)",
                "+ plugins table, strikethrough, url, task_lists. It has no tag filter"),
    "python-markdown": ("Markdown(extensions=[fenced_code, sane_lists]); it follows markdown.pl, not CommonMark",
                        "+ tables. It has no strikethrough, autolinks, task lists, or tag filter"),
    "kramdown": ("Kramdown::Document with heading ids and typographic replacement off; its own dialect, not CommonMark",
                 "the same with kramdown-parser-gfm (input: GFM, hard_wrap off)"),
    "redcarpet": ("fenced_code_blocks, no_intra_emphasis, lax_spacing, space_after_headers; it follows markdown.pl, not CommonMark",
                  "+ tables, autolink, strikethrough. It has no task lists and no tag filter"),
    "pandoc": ("the pandoc program, once per document: -f commonmark -t html --preserve-tabs --wrap=preserve "
               "--syntax-highlighting=none; the time of an empty document is subtracted",
               "-f commonmark+pipe_tables+strikeout+autolink_bare_uris+task_lists, same flags. It has no tag filter"),
}
SETTINGS = {k: {"commonmark": v[0], "gfm": v[1]} for k, v in SETTINGS.items()}


def available(engine):
    cmd = ENGINES[engine]["cmd"]
    exe = cmd[0] if os.sep in cmd[0] else shutil.which(cmd[0])
    if not exe or not os.path.exists(exe):
        return False
    if "baseline" in engine and not (ENG / "zmark-src/baseline").exists():
        return False
    return True


def cmd(engine, flavor, *args):
    e = ENGINES[engine]
    return e["cmd"] + [engine, flavor, *map(str, args)], {**os.environ, **e["env"]}


def scrub(text):
    """Error text with the machine taken out: no runtime banner lines that echo
    the environment, and paths under the battery written relative to it."""
    lines = [line for line in text.splitlines(keepends=True) if not line.startswith("Picked up ")]
    return "".join(lines).replace(str(ROOT) + "/", "")


def run(engine, flavor, args, timeout, rss=False, env_extra=None):
    """Run a harness. Returns a dict: status, out, err, secs (wall), cpu
    (user + system seconds of the process and its children) and, with rss,
    rss_kib (peak resident set, through GNU time: a child forked straight
    from this process would report this process's size as its floor)."""
    argv, env = cmd(engine, flavor, *args)
    if env_extra:
        env.update(env_extra)
    rss_file = None
    if rss:
        rss_file = tempfile.NamedTemporaryFile("r", suffix=".rss", delete=False)
        argv = ["/usr/bin/time", "-f", "%M", "-o", rss_file.name] + argv
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    t0 = time.perf_counter()
    p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                         start_new_session=True, cwd=str(ROOT))
    try:
        out, err = p.communicate(timeout=timeout)
        status = {0: "ok", 3: "unsupported"}.get(p.returncode, f"exit {p.returncode}")
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, 9)
        out, err = p.communicate()
        status = "timeout"
    secs = time.perf_counter() - t0
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    r = {"status": status, "out": out.decode("utf-8", "replace"), "err": scrub(err.decode("utf-8", "replace")),
         "secs": secs, "cpu": (after.ru_utime + after.ru_stime) - (before.ru_utime + before.ru_stime)}
    if rss_file:
        m = re.findall(r"^(\d+)$", rss_file.read(), re.M)
        r["rss_kib"] = int(m[-1]) if m else None
        rss_file.close()
        os.unlink(rss_file.name)
    return r


def options(argv, **defaults):
    """Split --name VALUE and --flag options from engine names."""
    opts, names, i = dict(defaults), [], 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            key = a[2:].replace("-", "_")
            if isinstance(defaults.get(key), bool):
                opts[key] = True
            else:
                opts[key] = type(defaults.get(key, ""))(argv[i + 1])
                i += 1
        else:
            names.append(a)
        i += 1
    unknown = [n for n in names if n not in ENGINES]
    if unknown:
        raise SystemExit(f"unknown engine {unknown}")
    return opts, [e for e in (names or list(ENGINES)) if available(e)]


def save(phase, engine, flavor, data):
    d = RES / phase
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{engine}.{flavor}.json").write_text(json.dumps(data, indent=1))


def lines(name):
    return [x for x in (IN / f"{name}.lst").read_text().split("\n") if x]


# ---------------------------------------------------------------- conformance

SPEC_SET = {"commonmark": "spec-cm", "gfm": "spec-gfm"}
LINE_SETS = ("spec-cm-crlf", "spec-cm-cr", "spec-cm-noeol")
# Whole documents. Settings are judged on real-all only; the held-out sets
# and the Japanese and Russian prose are scored and never timed.
DOC_SETS = ("real-all", "prose-en", "prose-zh", "prose-ja", "prose-ru", "heldout-readme", "heldout-changelog")
CONVERT_SETS = {"commonmark": ("spec-cm", "regress-cm") + LINE_SETS + DOC_SETS,
                "gfm": ("spec-gfm", "gfm-cases") + DOC_SETS}


def norm(text):
    """The battery's comparison form: canonical normalization, after the
    line-ending normalization an HTML parser applies to its input."""
    return normalize_html(text.replace("\r\n", "\n").replace("\r", "\n"), canonical=True)


def norm_strict(text):
    return normalize_html(text.replace("\r\n", "\n").replace("\r", "\n"))


def digest(r, form=norm):
    if isinstance(r, dict):
        return "error"
    return hashlib.sha1(form(r).encode("utf-8", "replace")).hexdigest()[:20]


def digest_strict(r):
    return digest(r, norm_strict)


def convert(engine, flavor, listname, timeout=1800):
    out = pathlib.Path(tempfile.mkdtemp(prefix="conv-"))
    r = run(engine, flavor, ["convert", IN / f"{listname}.lst", out], timeout)
    status = r["status"]
    files = lines(listname)
    if status not in ("ok", "unsupported"):
        # One input took the whole process down: convert one at a time so a
        # single crash costs one example, not the set. A harness writes its
        # files in order, so the last one written belongs to the document it
        # died in and may be empty or cut short: it is not trusted.
        written = sorted(int(f.stem) for f in out.glob("*.html"))
        if written:
            (out / f"{written[-1]}.html").unlink()
        for i, path in enumerate(files):
            if (out / f"{i}.html").exists():
                continue
            one = out / f"one-{i}"
            one.mkdir()
            lf = one / "list"
            lf.write_text(path + "\n")
            r1 = run(engine, flavor, ["convert", lf, one], 60)
            if r1["status"] == "ok" and (one / "0.html").exists():
                shutil.move(one / "0.html", out / f"{i}.html")
            else:
                (out / f"{i}.err").write_text(f"{r1['status']}: {r1['err'][-400:]}")
    results = []
    for i, _ in enumerate(files):
        f = out / f"{i}.html"
        if f.exists():
            results.append(f.read_bytes().decode("utf-8", "replace"))
        else:
            e = out / f"{i}.err"
            results.append({"error": e.read_text() if e.exists() else status})
    shutil.rmtree(out)
    return status, results


def raw_path(engine, flavor, listname):
    return RES / "raw" / f"{engine}.{flavor}.{listname}.json.gz"


def load_raw(engine, flavor, listname):
    p = raw_path(engine, flavor, listname)
    if not p.exists():
        return None
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def conformance(argv):
    _, engines = options(argv)
    (RES / "raw").mkdir(parents=True, exist_ok=True)
    for engine in engines:
        for flavor in ENGINES[engine]["flavors"]:
            t0 = time.time()
            for listname in CONVERT_SETS[flavor]:
                status, outs = convert(engine, flavor, listname)
                if status == "unsupported":
                    break
                with gzip.open(raw_path(engine, flavor, listname), "wt", encoding="utf-8", compresslevel=5) as f:
                    json.dump(outs, f)
            else:
                score_one(engine, flavor)
                print(f"{'':18} {'':10} ran in {time.time() - t0:.0f}s", flush=True)


def score_spec(engine, flavor, listname):
    expected = json.loads((IN / listname / "expected.json").read_text())
    outs = load_raw(engine, flavor, listname)
    if outs is None:
        return None
    rows = []
    for ex, got in zip(expected, outs, strict=True):
        row = {"section": ex["section"], "tags": ex["tags"]}
        if isinstance(got, dict):
            row.update({"pass": False, "strict": False, "error": got["error"][:300]})
        elif ex["html"] == "<IGNORE>\n":
            row.update({"pass": True, "strict": True})
        else:
            row.update({"pass": norm(got) == norm(ex["html"]),
                        "strict": norm_strict(got) == norm_strict(ex["html"])})
        rows.append(row)
    return {"rows": rows, "total": len(rows), "passed": sum(r["pass"] for r in rows),
            "strict": sum(r["strict"] for r in rows)}


def score_one(engine, flavor):
    data = {}
    spec = score_spec(engine, flavor, SPEC_SET[flavor])
    if spec is None:
        return
    data["spec"] = spec
    if flavor == "gfm":
        by = {}
        for r in spec["rows"]:
            for t in r["tags"]:
                b = by.setdefault(t, {"passed": 0, "total": 0})
                b["total"] += 1
                b["passed"] += r["pass"]
        data["extensions"] = by
        cases = score_spec(engine, flavor, "gfm-cases")
        if cases:
            data["cases"] = cases
    else:
        data["regress"] = score_spec(engine, flavor, "regress-cm")
        # Line endings: is the output the engine's own LF output?
        base = load_raw(engine, flavor, "spec-cm")
        base_n = [None if isinstance(b, dict) else norm(b) for b in base]
        data["line_endings"] = {}
        for listname in LINE_SETS:
            outs = load_raw(engine, flavor, listname)
            if outs is None:
                continue
            same = [b is not None and not isinstance(o, dict) and norm(o) == b for o, b in zip(outs, base_n, strict=True)]
            data["line_endings"][listname.rsplit("-", 1)[1]] = {
                "same": sum(same), "total": len(same), "differ": [i + 1 for i, s in enumerate(same) if not s][:40]}
    data["docs"] = {}
    with ProcessPoolExecutor(3) as pool:
        for listname in DOC_SETS:
            outs = load_raw(engine, flavor, listname)
            if outs is not None:
                data["docs"][listname] = list(pool.map(digest, outs, chunksize=16))
    save("conformance", engine, flavor, data)
    extra = ""
    if flavor == "commonmark" and data.get("regress"):
        le = data["line_endings"]
        extra = (f" regress {data['regress']['passed']}/{data['regress']['total']}"
                 + "".join(f" {k} {v['same']}" for k, v in le.items()))
    if data.get("cases"):
        extra = f" split cases {data['cases']['passed']}/{data['cases']['total']}"
    print(f"{engine:18} {flavor:10} spec {spec['passed']}/{spec['total']} (strict {spec['strict']}){extra}", flush=True)


def score(argv):
    _, engines = options(argv)
    for engine in engines:
        for flavor in ENGINES[engine]["flavors"]:
            score_one(engine, flavor)
            if (IN / "short" / "sets.json").exists():
                score_short(engine, flavor, short_sets()[flavor])


# ------------------------------------------------------------ short documents

def short_sets():
    return json.loads((IN / "short" / "sets.json").read_text())


def convert_short(engine, flavor, chosen):
    """Render every short document. The lists are short, so a document that
    stops an engine costs one restart for each document left in its list."""
    t0, outs = time.perf_counter(), []
    for listname in chosen["lists"]:
        status, part = convert(engine, flavor, listname)
        if status == "unsupported":
            return
        outs += part
    data = {"set": chosen["sha256"], "seconds": time.perf_counter() - t0, "outputs": outs}
    with gzip.open(raw_path(engine, flavor, "short"), "wt", encoding="utf-8", compresslevel=5) as f:
        json.dump(data, f)
    print(f"{engine:18} {flavor:10} {len(outs)} short documents in {data['seconds']:.0f}s", flush=True)


def score_short(engine, flavor, chosen):
    """Digest the kept HTML of the short documents. Who stands alone is
    worked out in analyze.py, once every engine has run."""
    raw = load_raw(engine, flavor, "short")
    if raw is None:
        return
    if raw["set"] != chosen["sha256"]:
        raise SystemExit(f"{engine} {flavor}: the short documents have changed since this engine ran; "
                         "run the short phase again")
    outs = raw["outputs"]
    with ProcessPoolExecutor(3) as pool:
        data = {"set": raw["set"], "seconds": raw["seconds"], "failed": sum(isinstance(o, dict) for o in outs),
                "canonical": list(pool.map(digest, outs, chunksize=1000)),
                "strict": list(pool.map(digest_strict, outs, chunksize=1000))}
    save("short", engine, flavor, data)


def short(argv):
    opts, engines = options(argv, jobs=3, resume=False)
    sets = short_sets()
    (RES / "raw").mkdir(parents=True, exist_ok=True)
    (RES / "short").mkdir(parents=True, exist_ok=True)
    (RES / "short" / "_sets.json").write_text(json.dumps(sets))
    pairs = [(e, f) for e in engines for f in ENGINES[e]["flavors"]]
    if opts["resume"]:
        pairs = [(e, f) for e, f in pairs if not (RES / "short" / f"{e}.{f}.json").exists()]
    # Nothing is timed for the report, so engines may share the machine.
    with ThreadPoolExecutor(opts["jobs"]) as pool:
        list(pool.map(lambda p: convert_short(*p, sets[p[1]]), pairs))
    for engine, flavor in pairs:
        score_short(engine, flavor, sets[flavor])


# --------------------------------------------------------------------- timing

def parse_time(out):
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 5:
            continue
        rows.append({"file": parts[0].replace(str(ROOT) + "/", ""), "bytes": int(parts[1]),
                     "samples_ns": [float(x) for x in parts[2].split(",")],
                     "iters": int(parts[3]), "out_bytes": int(parts[4])})
    return rows


# set: (per-document warm ms, sample ms, samples, whole-list prewarm ms,
#       timeout s, most documents timed). A set with more documents than
#       its limit is timed on an evenly spaced selection, the same one for
#       every engine; the conformance phase still renders all of them.
# The prewarm renders the whole list in turn before anything is timed, so a
# runtime that compiles as it runs (JVM, .NET, V8, PHP's JIT) is measured
# warm on the first document as on the last.
TIMING = {
    "small": (300, 50, 7, 1500, 600, None),
    "real-timing": (50, 25, 5, 3000, 2400, None),
    "prose-en": (50, 25, 5, 2000, 2400, 48),
    "prose-zh": (50, 25, 5, 2000, 2400, 48),
    "ladder": (50, 25, 5, 2000, 2400, None),
}
SENTINEL_EVERY = 8


def sentinel():
    """A fixed piece of work (cmark on the 256 KiB document), timed through
    the run: how much the machine itself drifted."""
    with tempfile.NamedTemporaryFile("w", suffix=".lst", delete=False) as f:
        f.write(str(IN / "ladder" / "00256k.md") + "\n")
    r = run("cmark", "commonmark", ["time", f.name, 200, 100, 5], 120)
    os.unlink(f.name)
    rows = parse_time(r["out"])
    return statistics.median(rows[0]["samples_ns"]) if rows else None


def timing_list(name, limit):
    files = lines(name)
    if not limit or len(files) <= limit:
        return IN / f"{name}.lst"
    picked = [files[i * len(files) // limit] for i in range(limit)]
    path = RES / "timing" / f"_{name}.lst"
    path.write_text("\n".join(picked) + "\n")
    return path


def timing(argv):
    opts, engines = options(argv, rounds=3, resume=False, seed=20261216, set="", redo=False)
    d = RES / "timing"
    d.mkdir(parents=True, exist_ok=True)
    # --redo ENGINE... measures the named engines again, after a change to
    # their build, and replaces their saved rounds. It needs the engines
    # named, and like --set it keeps its sentinel readings in their own file.
    if opts["redo"]:
        if not any(a in ENGINES for a in argv) or opts["set"]:
            raise SystemExit("--redo needs engine names, and cannot be combined with --set")
        if not opts["resume"]:
            for engine in engines:
                for flavor in ENGINES[engine]["flavors"]:
                    (d / f"{engine}.{flavor}.json").unlink(missing_ok=True)
    pairs = [(e, f) for e in engines for f in ENGINES[e]["flavors"]]
    sets = [s for s in TIMING if (IN / f"{s}.lst").exists()]
    # --set NAME measures one set again and replaces it in the saved rounds,
    # after a change to that set's documents. Its sentinel readings go to
    # their own file: the sentinel series of the full run stays one series.
    only = opts["set"]
    if only:
        if only not in sets:
            raise SystemExit(f"unknown set {only!r}")
        sets = [only]
    sent_file = d / (f"_sentinel-{only}.json" if only else "_sentinel-redo.json" if opts["redo"] else "_sentinel.json")
    sent = json.loads(sent_file.read_text()) if opts["resume"] and sent_file.exists() else []
    for rnd in range(opts["rounds"]):
        order = pairs[:]
        random.Random(opts["seed"] + rnd).shuffle(order)
        for pos, (engine, flavor) in enumerate(order):
            path = d / f"{engine}.{flavor}.json"
            keep = path.exists() and (opts["resume"] or rnd > 0 or only)
            data = json.loads(path.read_text()) if keep else {"rounds": []}
            if opts["redo"]:
                data["redone"] = True
            if only:
                if len(data["rounds"]) <= rnd:
                    raise SystemExit(f"{path.name} has no round {rnd} to replace {only} in")
                if opts["resume"] and data["rounds"][rnd][only].get("redone"):
                    continue
            elif len(data["rounds"]) > rnd:
                continue
            if pos % SENTINEL_EVERY == 0:
                sent.append({"round": rnd, "pos": pos, "ns": sentinel(), "time": time.time()})
                sent_file.write_text(json.dumps(sent, indent=1))
            block = {}
            for name in sets:
                block[name] = time_set(engine, flavor, name)
                print(f"r{rnd} {engine:18} {flavor:10} {name:12} {block[name]['status']:8} "
                      f"{block[name]['wall_s']:7.1f}s cpu/wall {block[name]['cpu_s'] / block[name]['wall_s']:.2f} "
                      f"{len(block[name]['rows'])} rows", flush=True)
            if only:
                block[only]["redone"] = True
                data["rounds"][rnd][only] = block[only]
            else:
                data["rounds"].append(block)
            path.write_text(json.dumps(data))
    sent.append({"round": opts["rounds"], "pos": 0, "ns": sentinel(), "time": time.time()})
    sent_file.write_text(json.dumps(sent, indent=1))


def time_set(engine, flavor, name):
    """One timed pass over a set. A harness stops at the first document its
    engine fails on, so when a pass fails, every document it did not reach is
    timed by itself: one document an engine cannot render costs that
    document's figure, not the whole set's."""
    warm, sample, n, prewarm, timeout, limit = TIMING[name]
    listing = timing_list(name, limit)
    r = run(engine, flavor, ["time", listing, warm, sample, n, prewarm], timeout)
    block = {"status": r["status"], "rows": parse_time(r["out"]), "wall_s": r["secs"], "cpu_s": r["cpu"],
             "stderr": r["err"][-600:] if r["status"] != "ok" else ""}
    if r["status"] == "ok":
        return block
    done = {row["file"] for row in block["rows"]}
    block["failed"] = {}
    for doc in pathlib.Path(listing).read_text().split("\n"):
        if not doc or doc.replace(str(ROOT) + "/", "") in done:
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".lst", delete=False) as f:
            f.write(doc + "\n")
        one = run(engine, flavor, ["time", f.name, warm, sample, n, prewarm], timeout)
        os.unlink(f.name)
        block["wall_s"] += one["secs"]
        block["cpu_s"] += one["cpu"]
        rows = parse_time(one["out"])
        if one["status"] == "ok" and rows:
            block["rows"] += rows
        else:
            block["failed"][pathlib.Path(doc).name] = one["status"]
    return block


# ---------------------------------------------------------------- pathological

PATHO_SAMPLES = 3
PATHO_TIMEOUT = 30          # seconds for 2 untimed + 3 timed renders of one input
PATHO_RSS_STOP_KIB = 4 << 20  # do not try a larger size after a 4 GiB peak


def error_kind(status, err):
    """What ended a failed render, judged on the whole error text (the
    results keep only its two ends): refused (a limit the engine sets itself,
    on nesting depth or table size, raised as an error), stack overflow, or
    crash."""
    low = err.lower()
    if "depth limit" in low or "too deeply nested" in low or "nested too deep" in low \
            or ("nesting" in low and "limit" in low) or ("aborting parsing because maximum" in low):
        return "refused"
    if "stack" in low or "recursion" in low or status in ("exit -11", "exit 139", "exit 134", "exit -6"):
        return "stack overflow"
    return "crash"


def measure_case(engine, flavor, case, runs, limit=PATHO_TIMEOUT, settled=lambda data: False):
    """One pattern at each of its sizes [(n, path, bytes)], each size in a
    process of its own that may take limit seconds. Stops at the first size
    that fails, or once settled(the rows so far) says so."""
    data = []
    for n, path, size in sorted(runs):
        with tempfile.NamedTemporaryFile("w", suffix=".lst", delete=False) as f:
            f.write(path + "\n")
        r = run(engine, flavor, ["time", f.name, 0, 0, PATHO_SAMPLES], limit, rss=True)
        os.unlink(f.name)
        rows = parse_time(r["out"])
        status = r["status"]
        row = {"case": case, "flavor": flavor, "n": n, "bytes": size, "status": status, "limit": limit,
               "ns": min(rows[0]["samples_ns"]) if rows else None,
               "samples_ns": rows[0]["samples_ns"] if rows else None,
               "out_bytes": rows[0]["out_bytes"] if rows else None,
               "rss_kib": r.get("rss_kib"),
               "stderr": "" if status == "ok" else r["err"][:400] + " … " + r["err"][-300:],
               "kind": "" if status in ("ok", "timeout") else error_kind(status, r["err"])}
        data.append(row)
        if status != "ok" or (row["rss_kib"] or 0) > PATHO_RSS_STOP_KIB or settled(data):
            break  # a larger input will not do better
    return data


def patho_engine(engine, cases):
    data = []
    for (case, flavor), runs in sorted(cases.items()):
        if flavor in ENGINES[engine]["flavors"]:
            data += measure_case(engine, flavor, case, runs)
    bad = [f"{r['case']}@{r['n']}:{r['status']}" for r in data if r["status"] != "ok"]
    print(f"{engine:18} patho {len(data)} runs; not ok: {bad}", flush=True)
    save("patho", engine, "all", data)


def patho(argv):
    opts, engines = options(argv, jobs=3)
    meta = json.loads((IN / "patho" / "meta.json").read_text())
    cases = {}
    for path, m in meta.items():
        cases.setdefault((m["case"], m["flavor"]), []).append((m["n"], path, m["bytes"]))
    # Growth is a ratio between sizes of one engine, so engines may share
    # the machine here (they may not in the timing phase).
    with ThreadPoolExecutor(opts["jobs"]) as pool:
        list(pool.map(lambda e: patho_engine(e, cases), engines))


# ------------------------------------------------------- cost against length

SCALE_TIMEOUT = 5       # seconds for one document of the search, all its renders
SCALE_START = 20        # and for a harness to start and read the list
SCALE_SAMPLES = 1       # timed renders at the last size of the search, after the harness's 2 untimed ones
SCALE_DOUBT = 1.2       # growth in the search that gets a second look
SCALE_SUSPECT = 1.4     # growth there, or at SCALE_LONG_NS, that is measured again
SCALE_LONG_NS = 500e6   # a suspect that takes this long gets no second look in the search
SCALE_LIMIT = 10        # seconds for one document of the second look and of the second measurement
SCALE_CLEAR = 1.7       # growth that can end the second measurement early


def time_each(engine, flavor, paths, samples=SCALE_SAMPLES, limit=SCALE_TIMEOUT):
    """{path: ns, or None where the engine failed}: the fastest render of
    each document, all in as few processes as possible. A harness prints a
    line for each document as it finishes it, so one that prints nothing for
    limit seconds is stuck on the next document. That one, or the one a
    harness dies in, is marked, and a new process goes on after it."""
    out, left = {}, list(paths)
    while left:
        with tempfile.NamedTemporaryFile("w", suffix=".lst", delete=False) as f:
            f.write("\n".join(left) + "\n")
        argv, env = cmd(engine, flavor, "time", f.name, 0, 0, samples)
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                             start_new_session=True, cwd=str(ROOT))
        lines_out = queue.Queue()

        def read(stream=p.stdout, to=lines_out):
            for line in stream:
                to.put(line)
            to.put(None)
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        done, wait = 0, SCALE_START + limit
        while True:
            try:
                line = lines_out.get(timeout=wait)
            except queue.Empty:
                os.killpg(p.pid, 9)
                break
            if line is None:
                break
            parts = line.decode("utf-8", "replace").rstrip("\n").split("\t")
            if len(parts) == 5 and done < len(left) and parts[0] == left[done]:
                out[parts[0]] = min(float(x) for x in parts[2].split(","))
                done, wait = done + 1, limit
        p.wait()
        reader.join()
        p.stdout.close()
        os.unlink(f.name)
        if done < len(left):
            out[left[done]] = None
        left = left[done + 1:]
    return out


def clear_growth(data):
    """Whether the sizes of a pattern so far settle that its cost grows faster
    than its length: its slope and its last step are clearly superlinear, and
    at that growth the next size, four times as long, could not finish in
    time. Without this, an engine that is slow on hundreds of patterns would
    run into the time limit on each of them."""
    if data[-1]["status"] != "ok" or not data[-1]["ns"]:
        return False
    slope, tail = growth.slopes([(row["bytes"], row["ns"]) for row in data])
    return min(slope or 0, tail or 0) > SCALE_CLEAR \
        and data[-1]["ns"] * 4 ** growth.SUPERLINEAR * (2 + PATHO_SAMPLES) > SCALE_LIMIT * 1e9


def suspects(engine, flavor, folder, chosen):
    """The search: the numbers of the patterns that failed, or whose cost
    seems to grow too fast. Every pattern is rendered at SEARCH_SIZES, and
    its growth is taken over the last step and over the last two, whichever
    is more, so that one slow render at the size between them does not hide
    it. A small document is rendered more often, because it is quick, and a
    time that is too long there hides the growth after it. A pattern that
    seems to grow at the last size gets a second look, with more samples, at
    two sizes far apart: a garbage collector or another process makes single
    renders look slow, and seldom several of them. Its growth there is taken
    from the last size of the search too, for the same reason."""
    found, seen = [], {}

    def look(size, numbers, *how):
        paths = {i: scale_document(folder, chosen, size, i) for i in numbers}
        times = time_each(engine, flavor, [str(p) for p in paths.values()], *how)
        return {i: (path.stat().st_size, times[str(path)]) for i, path in paths.items()}

    left = list(range(len(chosen["patterns"])))
    for size in scale.SEARCH_SIZES:
        grew = {}
        samples = SCALE_SAMPLES if size == scale.SEARCH_SIZES[-1] else PATHO_SAMPLES
        for i, now in look(size, left, samples).items():
            if now[1] is None:
                found.append(i)
                continue
            grew[i] = max((growth.step(before, now) or 0 for before in seen.get(i, [])[-2:]), default=0)
            seen.setdefault(i, []).append(now)
            if grew[i] > SCALE_SUSPECT and now[1] >= SCALE_LONG_NS:
                found.append(i)
        left = [i for i in left if i not in set(found)]
    left = [i for i in left if grew[i] > SCALE_DOUBT]
    near, far = (look(size, left, PATHO_SAMPLES, SCALE_LIMIT) for size in (scale.SEARCH_SIZES[1], scale.CHECK_SIZE))
    found += [i for i in left if None in (near[i][1], far[i][1])
              or max(growth.step(before, far[i]) or 0 for before in (near[i], seen[i][-1])) > SCALE_SUSPECT]
    return sorted(found)


def scale_document(folder, chosen, size, i):
    """Write one document of the phase and return its path."""
    path = folder / f"{size:07d}-{i:05d}.md"
    pattern = chosen["patterns"][i]
    path.write_bytes(scale.document((pattern["open"], pattern["close"]), size).encode("utf-8"))
    return path


def measure_suspect(engine, flavor, i, document):
    """The second measurement of one pattern; document(size) writes one of
    its documents and returns the path. An engine can look superlinear
    because something else slowed it down, or because its data outgrew the
    processor's cache between two sizes, which is one jump and not a growth.
    So when it does, and every size finished and nothing is settled, it is
    measured again and at FAR_SIZE too, which counts if it finishes. The
    fastest run of each size counts. And a slow engine can run out of time
    without any growth, so a size that timed out with no growth before it is
    given the time the worst cases have."""
    def measure(sizes, limit=SCALE_LIMIT):
        paths = {size: document(size) for size in sizes}
        return measure_case(engine, flavor, i, [(size, str(p), p.stat().st_size) for size, p in paths.items()],
                            limit, clear_growth)

    data = measure(scale.SIZES)
    slope = growth.slopes([(row["bytes"], row["ns"]) for row in data if row["status"] == "ok"])[0] or 0
    if slope <= growth.SUPERLINEAR and data[-1]["status"] == "timeout":
        data[-1:] = measure([data[-1]["n"]], PATHO_TIMEOUT)
    elif slope > growth.SUPERLINEAR and data[-1]["status"] == "ok" and not clear_growth(data):
        first = {row["n"]: row for row in data}
        data = [min(row, first.get(row["n"], row), key=lambda r: r["ns"] or math.inf)
                for row in measure((*scale.SIZES, scale.FAR_SIZE)) if row["n"] != scale.FAR_SIZE or row["status"] == "ok"]
    return data


def scale_engine(engine, flavor, chosen):
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="scale-") as d:
        found = suspects(engine, flavor, pathlib.Path(d), chosen)
    searched = time.perf_counter() - t0
    print(f"{engine:18} {flavor:10} {len(chosen['patterns'])} patterns searched in {searched:.0f}s, "
          f"measuring {len(found)} again", flush=True)
    runs = {}
    for i in found:
        with tempfile.TemporaryDirectory(prefix="scale-") as d:
            runs[i] = measure_suspect(engine, flavor, i, functools.partial(scale_document, pathlib.Path(d), chosen, i=i))
    seconds = time.perf_counter() - t0
    print(f"{engine:18} {flavor:10} {len(found)} measured again, {seconds:.0f}s in all", flush=True)
    save("scale", engine, flavor, {"set": chosen["sha256"], "search_seconds": searched, "seconds": seconds, "runs": runs})


def scale_phase(argv):
    opts, engines = options(argv, jobs=3, resume=False)
    sets = json.loads((IN / "scale" / "sets.json").read_text())
    (RES / "scale").mkdir(parents=True, exist_ok=True)
    (RES / "scale" / "_sets.json").write_text(json.dumps(sets))
    pairs = [(e, f) for e in engines for f in ENGINES[e]["flavors"]]
    if opts["resume"]:
        pairs = [(e, f) for e, f in pairs if not (RES / "scale" / f"{e}.{f}.json").exists()]
    # As for the worst cases, growth is a ratio within one engine.
    with ThreadPoolExecutor(opts["jobs"]) as pool:
        list(pool.map(lambda p: scale_engine(*p, sets[p[1]]), pairs))


# --------------------------------------------------------------------- memory

def memory(argv):
    _, engines = options(argv)
    docs = {"baseline": IN / "small" / "word.md", "1m": IN / "ladder" / "01024k.md",
            "4m": IN / "ladder" / "04096k.md"}
    for engine in engines:
        for flavor in ENGINES[engine]["flavors"]:
            data = {"input_bytes": {k: p.stat().st_size for k, p in docs.items()}}
            for key, path in docs.items():
                peaks, status = [], "ok"
                for _ in range(3):
                    r = run(engine, flavor, ["once", path, 1], 900, rss=True)
                    if r["status"] != "ok":
                        status = r["status"]
                        break
                    peaks.append(r["rss_kib"])
                data[key] = {"status": status, "peak_kib": statistics.median(peaks) if peaks else None}
            b, m1, m4 = (data[k]["peak_kib"] for k in ("baseline", "1m", "4m"))
            data["extra_4m_kib"] = m4 - b if m4 and b else None
            # Memory per input byte between 1 MiB and 4 MiB: free of the
            # runtime's fixed size.
            data["bytes_per_byte"] = ((m4 - m1) * 1024 / (data["input_bytes"]["4m"] - data["input_bytes"]["1m"])
                                      if m4 and m1 else None)
            show = lambda v: "   n/a" if v is None else f"{v / 1024:6.1f}"
            print(f"{engine:18} {flavor:10} base {show(b)} MiB  1M {show(m1)}  4M {show(m4)}", flush=True)
            save("memory", engine, flavor, data)


# -------------------------------------------------------------------- startup

def startup(argv):
    _, engines = options(argv)
    tiny = IN / "small" / "comment.md"
    for engine in engines:
        flavor = "commonmark"
        times = [run(engine, flavor, ["once", tiny, 1], 60)["secs"] for _ in range(11)]
        data = {"median_ms": statistics.median(times) * 1000, "min_ms": min(times) * 1000,
                "all_ms": [t * 1000 for t in times]}
        print(f"{engine:18} cold start + one comment: {data['median_ms']:.1f} ms", flush=True)
        save("startup", engine, flavor, data)


# --------------------------------------------------------------- instructions

def irefs(engine, flavor, path, n):
    argv, env = cmd(engine, flavor, "once", path, n)
    if ENGINES[engine]["lang"] == "Go":
        env["GOMAXPROCS"] = "1"  # idle Go workers spin under Valgrind otherwise
    p = subprocess.run(["valgrind", "--tool=cachegrind", "--cache-sim=no",
                        "--cachegrind-out-file=/dev/null", *argv],
                       capture_output=True, env=env, timeout=3600)
    m = re.search(r"I\s+refs:\s+([\d,]+)", p.stderr.decode())
    return int(m.group(1).replace(",", "")) if m else None


def instructions(argv):
    _, engines = options(argv)
    zh = max((IN / "prose" / "zh").glob("*.md"), key=lambda p: p.stat().st_size)
    files = {"spec": IN / "spec" / "commonmark-0.31.2.txt", "real-256k": IN / "ladder" / "00256k.md",
             "prose-zh": zh}
    for engine in engines:
        if not ENGINES[engine]["native"]:
            continue
        for flavor in ENGINES[engine]["flavors"]:
            data = {}
            for name, path in files.items():
                base = irefs(engine, flavor, path, 0)
                five = irefs(engine, flavor, path, 5)
                per = (five - base) / 5 if base and five else None
                data[name] = {"instructions": per, "bytes": path.stat().st_size, "file": path.name,
                              "per_byte": per / path.stat().st_size if per else None}
                print(f"{engine:18} {flavor:10} {name:10} {per and per/1e6:.1f}M instr", flush=True)
            save("instructions", engine, flavor, data)


PHASES = {"conformance": conformance, "score": score, "timing": timing, "patho": patho, "scale": scale_phase, "short": short,
          "memory": memory, "startup": startup, "instructions": instructions}

if __name__ == "__main__":
    phase, *rest = sys.argv[1:]
    PHASES[phase](rest)
