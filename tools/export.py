"""Write the report's datasets, one JSON file each ({rows, meta}), from
results/summary.json. Each file carries this script's text in its meta, so
a reader can see exactly how every number was worked out.

  python3 tools/export.py [--compare BEFORE AFTER]

Relative speeds are given against the CommonMark reference implementation
(cmark). --compare names two engine entries, for example a second checkout
of an engine and its pinned build, and writes a before-and-after dataset
of them as well (see the README, Measuring a Change).
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from battery import DOC_SETS  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RES = ROOT / "results"
OUT = RES / "export"
CODE = pathlib.Path(__file__).read_text()

NAMES = {"zmark": "zMark", "zmark-session": "zMark (session)", "zmark-baseline": "zMark (second checkout)",
         "zmark-wasm": "zMark (wasm)", "zmark-wasm-html": "zMark (wasm, HTML module)",
         "zmark-wasm-baseline": "zMark (wasm, second checkout)", "league-commonmark": "league/commonmark",
         "python-markdown": "Python-Markdown", "pulldown-cmark-simd": "pulldown-cmark (simd feature)"}
EXTENSIONS = ("table", "strikethrough", "autolink", "tagfilter", "tasklist", "interop")
REFERENCE = "cmark"


def r(x, d=1):
    return None if x is None else round(x, d)


def get(v, *path):
    for k in path:
        v = v.get(k) if isinstance(v, dict) else None
    return v


def write(name, rows, inputs):
    OUT.mkdir(parents=True, exist_ok=True)
    meta = [{"label": "Input", "value": inputs},
            {"label": "export.py", "value": CODE, "type": "code", "lang": "python"}]
    (OUT / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": meta}))


def main(argv):
    before, after = argv[argv.index("--compare") + 1:][:2] if "--compare" in argv else (None, None)
    s = json.loads((RES / "summary.json").read_text())
    meta = s.pop("_meta")
    engines = list(s)
    name = lambda e: NAMES.get(e, e)
    voters = meta.get("voters", {})
    counts = {}

    # ------------------------------------------------------------- engines
    write("engines", [{
        "engine": name(e), "id": e, "language": s[e]["meta"]["language"],
        "version": s[e]["meta"]["version"], "runtime": s[e]["meta"]["runtime"],
        "gfm": "yes" if "gfm" in s[e]["meta"]["flavors"] else "no",
        "variant_of": s[e]["meta"]["of"] and name(s[e]["meta"]["of"]),
        "settings_commonmark": (s[e]["meta"]["settings"] or {}).get("commonmark"),
        "settings_gfm": (s[e]["meta"]["settings"] or {}).get("gfm"),
        "votes_commonmark": "yes" if e in voters.get("commonmark", []) else "no",
        "votes_gfm": "yes" if e in voters.get("gfm", []) else "no"}
        for e in engines], "tools/battery.py (ENGINES, SETTINGS) and results/versions.json")

    # --------------------------------------------------------- conformance
    rows = []
    for e in engines:
        c = get(s[e], "commonmark", "conformance")
        g = get(s[e], "gfm", "conformance")
        row = {
            "engine": name(e), "language": s[e]["meta"]["language"],
            # Passes at least 99% of the CommonMark spec examples.
            "commonmark_engine": "yes" if c and c["spec_pct"] >= 99 else "no",
            "cm_passed": c and c["spec_passed"], "cm_strict": c and c["spec_strict"],
            "cm_total": c and c["spec_total"], "cm_pct": r(c and c["spec_pct"]),
            "gfm_passed": g and g["spec_passed"], "gfm_strict": g and g["spec_strict"],
            "gfm_total": g and g["spec_total"], "gfm_pct": r(g and g["spec_pct"]),
            "regress_passed": c and c.get("regress_passed"), "regress_total": c and c.get("regress_total"),
            "gfm_cases_passed": g and g.get("cases_passed"), "gfm_cases_total": g and g.get("cases_total"),
        }
        for x in EXTENSIONS:
            ext = get(g, "extensions", x)
            row[f"gfm_{x}"] = f"{ext['passed']}/{ext['total']}" if ext else None
        for k in ("crlf", "cr", "noeol"):
            same, total = get(c, "line_endings", k, "same"), get(c, "line_endings", k, "total")
            row[f"{k}_same"] = same
            row[f"{k}_changed"] = None if same is None else total - same
        for f, d in (("cm", c), ("gfm", g)):
            for listname in DOC_SETS:
                short = listname.replace("-all", "").replace("-", "_")
                row[f"{short}_{f}_agree_pct"] = r(get(d, "docs", listname, "reference_agree_pct"), 2)
                row[f"{short}_{f}_consensus_pct"] = r(get(d, "docs", listname, "consensus_agree_pct"), 2)
        rows.append(row)
    write("conformance", rows,
          "results/conformance/*.json. Spec: CommonMark 0.31.2 (652 examples) and the GFM extension examples "
          "(49), compared after canonical HTML normalization (tools/normalize.py); *_strict uses no canonical "
          "rule. regress: examples from cmark's and commonmark.js's regression files that both projects' "
          "current sources agree on. gfm_cases: the paragraphs of the two GFM examples that bundle many "
          "independent cases (32 autolink, 6 strikethrough), each scored on its own. crlf/cr/noeol _same and "
          "_changed: spec examples whose output is, or is not, the engine's own LF output after the line "
          "endings were changed. *_agree_pct: documents rendered like the reference (cmark, "
          "cmark-gfm). *_consensus_pct: documents rendered like the majority of the voting engines (see "
          "engines.votes_*), the engine itself left out; documents with no majority are not counted. Document "
          "sets: real = 800 READMEs from PyPI and npm; prose_* = book chapters in English, Chinese, Japanese, "
          "and Russian; heldout_* = READMEs and changelogs from crates.io that no setting was chosen on.")

    # ----------------------------------------------------- short documents
    if meta.get("short"):
        write("short_documents", [{
            "flavor": f, "alphabet": a["name"], "examples": a["examples"], "pieces": a["pieces"], "documents": a["documents"],
            **{f"{form}_{kind}": a[form][kind] for form in ("canonical", "strict") for kind in ("agreed", "apart", "split")}}
            for f, sets in meta["short"].items() for a in sets["alphabets"]],
            "results/short/*.json: every document of up to 4 of the 7 commonest pieces of a specification section's "
            "examples, and of 5 of the 5 commonest (tools/short.py), rendered by every engine and compared after "
            "normalization. agreed: every voting engine gives the same HTML. apart: one voter, or voters of one "
            "family (tools/battery.py, RELATIVES), depart and all the others agree. split: any other division; "
            "these are left out of short_engines. The alphabets overlap, so the rows do not add up.")
        write("short_engines", [{
            "engine": name(e), "votes": "yes" if e in sets["voters"] else "no", "flavor": f, "alphabet": a["name"],
            "documents": a["documents"],
            **{f"{form}_{k}": get(s[e], f, "short", "alphabets", a["name"], form, k)
               for form in ("canonical", "strict") for k in ("judged", "alone")}}
            for f, sets in meta["short"].items() for e in engines if get(s[e], f, "short") for a in sets["alphabets"]],
            "results/short/*.json. judged: documents on which all voters outside the engine's family agree. alone: "
            "those of them the engine renders in another way. Standing alone is not the same as being wrong: the "
            "voters can share a mistake, and the specification leaves some inputs open. There is no total, because "
            "the alphabets overlap and their sizes are not weights.")

    # ---------------------------------------------------------- throughput
    def t(e, f, setname, key="mib_s"):
        return get(s[e], f, "timing", setname, key)

    def doc_us(e, f, doc):
        v = get(s[e], f, "timing", "small", "per_doc", doc)
        return None if v is None else v / 1000

    reference = t(REFERENCE, "commonmark", "real-timing") if REFERENCE in s else None
    rows = []
    for e in engines:
        cm = t(e, "commonmark", "real-timing")
        rows.append({
            "engine": name(e), "language": s[e]["meta"]["language"],
            "commonmark_engine": "yes" if (get(s[e], "commonmark", "conformance", "spec_pct") or 0) >= 99 else "no",
            "real_cm_mib_s": r(cm, 2), "real_gfm_mib_s": r(t(e, "gfm", "real-timing"), 2),
            "real_cm_gmean_mib_s": r(t(e, "commonmark", "real-timing", "gmean_mib_s"), 2),
            "real_gfm_gmean_mib_s": r(t(e, "gfm", "real-timing", "gmean_mib_s"), 2),
            "prose_en_cm_mib_s": r(t(e, "commonmark", "prose-en"), 2),
            "prose_zh_cm_mib_s": r(t(e, "commonmark", "prose-zh"), 2),
            "prose_en_gfm_mib_s": r(t(e, "gfm", "prose-en"), 2),
            "prose_zh_gfm_mib_s": r(t(e, "gfm", "prose-zh"), 2),
            "vs_reference": r(cm / reference, 2) if cm and reference else None,
            "comment_us": r(doc_us(e, "commonmark", "comment.md"), 2),
            "readme_head_us": r(doc_us(e, "commonmark", "readme-head.md"), 2),
            "cv_pct": r(t(e, "commonmark", "real-timing", "sample_cv_pct")),
            "round_spread_pct": r(t(e, "commonmark", "real-timing", "round_spread_pct")),
            "rounds": t(e, "commonmark", "real-timing", "rounds"),
            "cpu_per_wall": r(t(e, "commonmark", "real-timing", "cpu_per_wall"), 2)})
    sent = meta.get("sentinel") or {}
    write("throughput", rows,
          "results/timing/*.json. Each document: the whole list is rendered in turn first (warm-up for "
          "runtimes that compile as they run), then 5 samples; the median sample per round, then the median "
          "over 3 rounds run in different shuffled engine orders. *_mib_s = total bytes / total time (large "
          "documents weigh more); *_gmean_mib_s = geometric mean of each document's own MiB/s. real: 120 "
          "READMEs spread over sizes; prose_en and prose_zh: 48 book chapters each, English and Chinese; "
          f"vs_reference = real_cm_mib_s relative to {REFERENCE}. "
          "round_spread_pct = (fastest round − slowest round) / median round. cpu_per_wall above 1 means the "
          "runtime used other cores (JIT and garbage collector threads). A fixed piece of work timed "
          f"{sent.get('n', 0)} times through the run moved by {r(sent.get('p10_p90_pct'))}% between its 10th and "
          f"90th percentile ({r(sent.get('spread_pct'))}% between extremes).")

    rows = []
    for e in engines:
        for f in ("commonmark", "gfm"):
            lad = get(s[e], f, "timing", "ladder") or {}
            for doc, ns in (lad.get("per_doc") or {}).items():
                b = lad["per_doc_bytes"][doc]
                # The rung's nominal size, from its file name (00256k.md): each
                # document is cut at the last whole block under that size.
                rows.append({"engine": name(e), "flavor": f, "kib": int(doc.split("k")[0]),
                             "mib_s": r(b / 1048576 / (ns / 1e9), 2)})
    write("ladder", rows, "results/timing/*.json, set 'ladder': whole READMEs joined in a fixed shuffled order up to "
          "4 KiB … 4 MiB (only READMEs that end with every block closed, so no joined document sits "
          "inside one open fence)")

    # ---------------------------------------------------------- worst cases
    cases = sorted({c for e in engines for c in s[e].get("patho", {})})
    rows, per_engine = [], []
    for e in engines:
        p = s[e].get("patho")
        if not p:
            continue
        counts[e] = {}
        amplified = 0
        for c in cases:
            row = p.get(c)
            if row is None:
                continue
            k = row["result"]
            counts[e][k] = counts[e].get(k, 0) + 1
            amplified += (row["out_ratio"] or 0) > 100
            rows.append({"engine": name(e), "case": c, "flavor": row["flavor"], "result": k,
                         "largest_ok_kib": r(row["largest_ok_bytes"] / 1024),
                         "largest_ok_ms": r(row["largest_ok_ms"], 2),
                         "growth": r(row["slope"], 2),
                         "out_ratio": r(row["out_ratio"], 1),
                         "largest_ok_out_kib": r(row["largest_ok_out_bytes"] / 1024) if row["largest_ok_out_bytes"] else None,
                         "peak_mib": r(row["largest_ok_rss_mib"]),
                         "failure": row["failure"] and f"{row['failure']['status']} at {r(row['failure']['bytes'] / 1024)} KiB"})
        n = counts[e]
        per_engine.append({"engine": name(e), "ok": n.get("ok", 0),
                           "superlinear": n.get("superlinear", 0), "slow": n.get("superlinear", 0),
                           "blowup": n.get("blowup", 0), "unfinished": n.get("unfinished", 0),
                           "stack_overflow": n.get("stack overflow", 0), "refused": n.get("refused", 0),
                           "crash": n.get("crash", 0), "ran": sum(n.values()),
                           "output_over_100x": amplified})
    write("worstcase", rows,
          f"results/patho/*.json: {len(cases)} patterns at 4 sizes; each run is 2 untimed and 3 timed renders "
          "inside 30 s, and the fastest of the 3 counts. growth = least-squares slope of log(time) against "
          "log(bytes) over the sizes that took at least 0.5 ms, pulled towards the last step when the curve "
          "bends upward (1 = linear, 2 = quadratic). result: ok; superlinear (growth above 1.5); blowup "
          "(timed out after growing faster than 1.5, or where the last finished size's pace would have "
          "finished well inside the limit); unfinished (timed out at a linear pace: slow, not a blowup); "
          "refused (the engine's own nesting limit); stack overflow; crash. out_ratio = HTML bytes per input "
          "byte at the largest size that finished. peak_mib = peak memory of that run, runtime included.")
    write("worstcase_summary", per_engine, "worstcase rows, counted per engine; output_over_100x = patterns "
          "whose HTML was more than 100 times the input")

    # ------------------------------------------------- cost against length
    if meta.get("scale"):
        rows = []
        for f in meta["scale"]:
            for e in engines:
                d = get(s[e], f, "scale")
                if d:
                    n = d["results"]
                    rows.append({"engine": name(e), "flavor": f, "patterns": d["patterns"], "linear": n.get("ok", 0),
                                 **{k.replace(" ", "_"): n.get(k, 0) for k in
                                    ("superlinear", "blowup", "unfinished", "refused", "stack overflow", "crash")},
                                 "measured_again": d["measured"], "seconds": r(d["seconds"])})
        write("scale_engines", rows,
              "results/scale/*.json. Every sequence of up to 3 pieces of an alphabet (tools/short.py), repeated, and "
              "every piece nested in every other (tools/scale.py). Each pattern is searched at 4, 16, and 64 KiB, and at 16 and 256 "
              "KiB if its cost seems to grow faster than length to the power 1.2. A suspect, one that still does (1.4) or that "
              "failed, is measured again at 4, 16, 64, 256, and 1,024 KiB, each size in a process of its own with 10 s (30 s if it "
              "ran out of time without growth) for 2 untimed and 3 timed renders. One that finished them all and seems superlinear is "
              "measured once more, with 4 MiB added. A pattern stops once it is superlinear beyond doubt (battery.py, clear_growth), "
              "so it can be superlinear here where larger sizes would have made it a blowup. Only that second measurement is judged, "
              "as the worst cases are (see worstcase). linear: every other pattern. The patterns overlap, so a count is not a weight.")
        write("scale_patterns", [{
            "flavor": f, "open": p["open"], "close": p["close"], "alphabets": p["alphabets"], "families": p["families"],
            "engines": [name(e) for e in p["engines"]], "in_worst_cases": "yes" if p["fixed"] else "no",
            "qualifies": "yes" if p.get("qualifies") else "no"}
            for f, d in meta["scale"].items() for p in sorted(d["found"].values(), key=lambda p: -p["families"])],
            "The patterns that are superlinear or a blowup in at least one engine. families: how many families of "
            "forks and ports (tools/battery.py, RELATIVES) those engines come from. qualifies: the pattern may join the "
            "fixed list of worst cases (tools/analyze.py, candidates): the first of its alphabet that is slow in "
            "engines of at least 3 families, whichever they are, unless that one is on the list already.")

    # ------------------------------------------------------------ resources
    rows = []
    for e in engines:
        m = get(s[e], "commonmark", "memory")
        ok4 = m and get(m, "4m", "status") == "ok"
        st = get(s[e], "commonmark", "startup")
        ins = get(s[e], "commonmark", "instructions")
        insg = get(s[e], "gfm", "instructions")
        rows.append({
            "engine": name(e), "language": s[e]["meta"]["language"],
            "peak_mib": r(get(m, "4m", "peak_kib") / 1024) if ok4 else None,
            "base_mib": r(get(m, "baseline", "peak_kib") / 1024) if m and get(m, "baseline", "peak_kib") else None,
            "extra_mib": r(m["extra_4m_kib"] / 1024) if ok4 and m.get("extra_4m_kib") else None,
            "bytes_per_input_byte": r(m.get("bytes_per_byte")) if ok4 else None,
            "cold_ms": r(st and st["median_ms"]),
            "instr_per_byte_real": r(get(ins, "real-256k", "per_byte")),
            "instr_per_byte_spec": r(get(ins, "spec", "per_byte")),
            "instr_per_byte_zh": r(get(ins, "prose-zh", "per_byte")),
            "instr_per_byte_real_gfm": r(get(insg, "real-256k", "per_byte"))})
    write("resources", rows,
          "results/memory, startup, and instructions. Peak memory (GNU time) of a process that renders one "
          "document once: a one-word document (base), a 1 MiB and a 4 MiB document made of whole READMEs; "
          "median of 3 runs. extra_mib = 4 MiB peak − base. bytes_per_input_byte = (4 MiB peak − 1 MiB peak) "
          "/ (input size difference), which leaves the runtime's own fixed memory out. cold_ms = process "
          "start plus one 100-byte comment, median of 11. Instructions by Valgrind cachegrind, native "
          "engines only: (5 renders − 0 renders) / 5 / bytes.")

    # ------------------------------------------------- before and after
    if before and after:
        missing = [e for e in (before, after) if e not in s]
        if missing:
            raise SystemExit(f"--compare: no results for {', '.join(missing)}")

        def worst_ok(e):
            return counts.get(e, {}).get("ok")

        changes = [
            ("CommonMark spec examples passed", "of 652", 0, lambda e: get(s[e], "commonmark", "conformance", "spec_passed"), True),
            ("GFM extension examples passed", "of 49", 0, lambda e: get(s[e], "gfm", "conformance", "spec_passed"), True),
            ("Agreed regression examples passed", "", 0, lambda e: get(s[e], "commonmark", "conformance", "regress_passed"), True),
            ("READMEs rendered like cmark", "% of 800", 2,
             lambda e: get(s[e], "commonmark", "conformance", "docs", "real-all", "reference_agree_pct"), True),
            ("READMEs rendered like the consensus", "%", 2,
             lambda e: get(s[e], "commonmark", "conformance", "docs", "real-all", "consensus_agree_pct"), True),
            ("Worst-case patterns at linear pace", f"of {len(cases)}", 0, worst_ok, True),
            ("Throughput on READMEs, CommonMark", "MiB/s", 1, lambda e: t(e, "commonmark", "real-timing"), True),
            ("Throughput on READMEs, GFM", "MiB/s", 1, lambda e: t(e, "gfm", "real-timing"), True),
            ("Throughput on English prose", "MiB/s", 1, lambda e: t(e, "commonmark", "prose-en"), True),
            ("Throughput on Chinese prose", "MiB/s", 1, lambda e: t(e, "commonmark", "prose-zh"), True),
            ("One 100-byte comment", "µs", 2, lambda e: doc_us(e, "commonmark", "comment.md"), False),
            ("Instructions per byte, CommonMark", "", 1,
             lambda e: get(s[e], "commonmark", "instructions", "real-256k", "per_byte"), False),
            ("Instructions per byte, GFM", "", 1,
             lambda e: get(s[e], "gfm", "instructions", "real-256k", "per_byte"), False),
            ("Memory above baseline, 4 MiB document", "MiB", 1,
             lambda e: (get(s[e], "commonmark", "memory", "extra_4m_kib") or 0) / 1024 or None, False),
        ]
        rows = []
        for measure, unit, d, f, higher_better in changes:
            a, b = f(before), f(after)
            rows.append({"measure": measure, "unit": unit, "before": r(a, d), "after": r(b, d),
                         "reference": r(f(REFERENCE), d) if REFERENCE in s else None,
                         "change_pct": r(100 * (b - a) / a, 1) if a and b else None,
                         "better": "higher" if higher_better else "lower"})
        write("comparison", rows, f"results/summary.json: {before} (before) against {after} (after), with "
              f"{REFERENCE} for reference, all from the same run")

    if (RES / "bundle.json").exists():
        b = json.loads((RES / "bundle.json").read_text())
        write("bundle", [{"engine": k, "raw_kib": r(v["raw"] / 1024), "gzip_kib": r(v["gzip"] / 1024)}
                         for k, v in b.items()],
              "tools/bundle.py: esbuild --bundle --minify of each JavaScript library's render entry; a wasm "
              "module = its .wasm file + JS glue; gzip -9")
    print("exported", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main(sys.argv[1:])
