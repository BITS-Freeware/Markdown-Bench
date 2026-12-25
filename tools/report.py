"""Write results/REPORT.md: every engine's results as plain tables, from the
datasets tools/export.py writes. No engine is singled out; each table is
sorted by its first measure.

  python3 tools/report.py
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXPORT = ROOT / "results" / "export"


def rows(name):
    path = EXPORT / f"{name}.json"
    return json.loads(path.read_text())["rows"] if path.exists() else []


def cell(value):
    if value is None:
        return "–"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return str(value).replace("|", "\\|")


def table(columns, data, key=None, reverse=True):
    """A Markdown table. columns: (heading, field or function of a row).
    Rows where the sort key is missing go last."""
    def value(row, field):
        return field(row) if callable(field) else row.get(field)

    if key:
        have = [r for r in data if value(r, key) is not None]
        data = sorted(have, key=lambda r: value(r, key), reverse=reverse) + \
            [r for r in data if value(r, key) is None]
    def numeric(field):
        values = [value(r, field) for r in data if value(r, field) is not None]
        return bool(values) and all(isinstance(v, (int, float)) for v in values)

    out = ["| " + " | ".join(h for h, _ in columns) + " |",
           "| " + " | ".join("---:" if numeric(f) else "---" for _, f in columns) + " |"]
    for row in data:
        out.append("| " + " | ".join(cell(value(row, f)) for _, f in columns) + " |")
    return out


def of(passed, total):
    return lambda r: None if r.get(passed) is None else f"{r[passed]} of {r[total]}"


def spell(piece):
    """A piece in a table cell: spaces, tabs, and line endings by name."""
    names = {" ": "space", "\t": "tab", "\n": "line ending"}
    if piece and set(piece) <= set(names) and len(set(piece)) == 1:
        return names[piece[0]] if len(piece) == 1 else f"{len(piece)} {names[piece[0]]}s"
    fence = "`" * (1 + max((len(run) for run in re.findall("`+", piece)), default=0))
    pad = " " if "`" in piece else ""
    return f"{fence}{pad}{piece}{pad}{fence}"


def short_section():
    documents, engines = rows("short_documents"), rows("short_engines")
    if not documents:
        return []
    out = ["", "## Every Short Document", "",
           "Every document of a few pieces, where the pieces are the commonest ones in the examples of one section "
           "of the specification. An engine stands alone when every voting engine outside its own family of forks "
           "and ports gives the same HTML and it gives another. **Standing alone is not the same as being wrong:** "
           "the others can share a mistake, and the specification leaves some inputs open. Documents on which the "
           "voters divide in any other way are left out and counted under Split. An alphabet's size says nothing "
           "about how much its section matters, and the alphabets overlap, so there is no total and no ranking."]
    for flavor, title in (("commonmark", "CommonMark"), ("gfm", "GFM")):
        sets = [r for r in documents if r["flavor"] == flavor]
        mine = [r for r in engines if r["flavor"] == flavor]
        if not sets:
            continue
        out += ["", f"### {title}: The Alphabets", "",
                "How the voters divide after canonical normalization, and after strict normalization in the last "
                "three columns.", ""]
        out += table([("Alphabet", "alphabet"), ("Pieces", lambda r: ", ".join(map(spell, r["pieces"]))),
                      ("Documents", "documents"), ("All agree", "canonical_agreed"), ("One stands apart", "canonical_apart"),
                      ("Split", "canonical_split"), ("All agree, strict", "strict_agreed"),
                      ("One stands apart, strict", "strict_apart"), ("Split, strict", "strict_split")], sets)
        names = list(dict.fromkeys(r["engine"] for r in mine))
        votes = {r["engine"]: r["votes"] == "yes" for r in mine}
        for form, note in (("canonical", "after canonical normalization"), ("strict", "after strict normalization")):
            cells = {(r["engine"], r["alphabet"]): r[f"{form}_alone"] for r in mine}
            out += ["", f"### {title}: Documents on Which an Engine Stands Alone, {form.capitalize()}", "",
                    f"Counted {note}. An asterisk marks a voting engine.", ""]
            out += table([("Alphabet", "alphabet")] +
                         [(n + (" \\*" if votes[n] else ""), lambda r, n=n, cells=cells: cells.get((n, r["alphabet"])))
                          for n in names], sets)
    return out


def scale_section():
    engines, patterns = rows("scale_engines"), rows("scale_patterns")
    if not engines:
        return []
    out = ["", "## Cost Against Length", "",
           "Worst cases that nobody picked: every sequence of up to three pieces of an alphabet, repeated, and every "
           "piece nested in every other. The results are judged as the worst cases are. Many patterns differ only a "
           "little and trigger the same slow path, so one fault can count dozens of times, and a small number is not "
           "a small fault. The engines are in the battery's order, which is no ranking."]
    for flavor, title in (("commonmark", "CommonMark"), ("gfm", "GFM")):
        mine = [r for r in engines if r["flavor"] == flavor]
        if not mine:
            continue
        out += ["", f"### {title}: Patterns by Result", ""]
        out += table([("Engine", "engine"), ("Linear", "linear"), ("Of", "patterns"),
                      ("Faster than linear", lambda r: r["superlinear"] + r["blowup"]),
                      ("Unfinished", "unfinished"), ("Refused", "refused"),
                      ("Stack overflow", "stack_overflow"), ("Crash", "crash")], mine)
        chosen = [r for r in patterns if r["flavor"] == flavor and r["qualifies"] == "yes"]
        if chosen:
            out += ["", f"### {title}: Patterns That Qualify for the Worst Cases", "",
                    "The first pattern of each alphabet that is slow in engines of at least three families, whichever "
                    "they are.", ""]
            out += table([("Pattern", lambda r: ", then ".join(spell(repr(p)) for p in (r["open"], r["close"]) if p)),
                          ("Alphabets", lambda r: ", ".join(r["alphabets"])), ("Families", "families")], chosen)
    return out


def build():
    engines, conformance, throughput = rows("engines"), rows("conformance"), rows("throughput")
    worst, resources, bundle = rows("worstcase_summary"), rows("resources"), rows("bundle")
    machine = json.loads((ROOT / "results" / "versions.json").read_text()).get("machine", {}) \
        if (ROOT / "results" / "versions.json").exists() else {}
    out = ["# Markdown-Bench: Results", "",
           "Written by `tools/report.py` from `results/export/`. The README says how each number is "
           "measured and what its limits are; `docs/settings.md` says how each engine is configured.", ""]
    if machine:
        out += [f"Machine: {machine.get('cpu')}, {machine.get('cpus')} logical CPUs, "
                f"{machine.get('memory_gib')} GiB, {machine.get('system')}.", ""]
    out += ["## Engines", ""]
    out += table([("Engine", "engine"), ("Language", "language"), ("Version", "version"),
                  ("GFM", "gfm"), ("Variant of", "variant_of"), ("Votes (CommonMark)", "votes_commonmark"),
                  ("Votes (GFM)", "votes_gfm")], engines)
    out += ["", "## Conformance", "",
            "Examples passed after canonical HTML normalization. The regression examples are the ones "
            "both reference implementations agree on.", ""]
    out += table([("Engine", "engine"), ("CommonMark 0.31.2", of("cm_passed", "cm_total")),
                  ("Byte-strict", "cm_strict"), ("GFM extensions", of("gfm_passed", "gfm_total")),
                  ("GFM split cases", of("gfm_cases_passed", "gfm_cases_total")),
                  ("Regression", of("regress_passed", "regress_total"))], conformance, key="cm_passed")
    out += ["", "## Whole Documents", "",
            "Share of documents rendered like the majority of the voting engines, the engine itself "
            "left out (CommonMark mode). The held-out sets are documents no setting was chosen on.", ""]
    out += table([("Engine", "engine"), ("READMEs (800)", "real_cm_consensus_pct"),
                  ("Like cmark", "real_cm_agree_pct"), ("English", "prose_en_cm_consensus_pct"),
                  ("Chinese", "prose_zh_cm_consensus_pct"), ("Japanese", "prose_ja_cm_consensus_pct"),
                  ("Russian", "prose_ru_cm_consensus_pct"), ("Held-out READMEs", "heldout_readme_cm_consensus_pct"),
                  ("Held-out changelogs", "heldout_changelog_cm_consensus_pct")],
                 conformance, key="real_cm_consensus_pct")
    out += short_section()
    if any(r.get("real_cm_mib_s") for r in throughput):
        out += ["", "## Throughput", "",
                "MiB of Markdown per second, one thread, median of three rounds. Differences under 5% "
                "are inside the noise of the machine.", ""]
        out += table([("Engine", "engine"), ("READMEs", "real_cm_mib_s"), ("READMEs, GFM", "real_gfm_mib_s"),
                      ("English prose", "prose_en_cm_mib_s"), ("Chinese prose", "prose_zh_cm_mib_s"),
                      ("Relative to cmark", "vs_reference"), ("One comment, µs", "comment_us"),
                      ("Round spread, %", "round_spread_pct")], throughput, key="real_cm_mib_s")
    if worst:
        out += ["", "## Worst Cases", "",
                "Patterns built to trigger slow paths, at four sizes each. Linear means time grew in "
                "step with the input.", ""]
        out += table([("Engine", "engine"), ("Linear", "ok"), ("Of", "ran"), ("Superlinear", "superlinear"),
                      ("Blowup", "blowup"), ("Unfinished", "unfinished"), ("Refused", "refused"),
                      ("Stack overflow", "stack_overflow"), ("Crash", "crash"),
                      ("Output over 100 times the input", "output_over_100x")], worst, key="ok")
    out += scale_section()
    if any(r.get("peak_mib") or r.get("cold_ms") for r in resources):
        out += ["", "## Memory, Startup, and Instructions", ""]
        out += table([("Engine", "engine"), ("Bytes per input byte", "bytes_per_input_byte"),
                      ("Above the runtime on 4 MiB, MiB", "extra_mib"), ("Runtime alone, MiB", "base_mib"),
                      ("Cold start, ms", "cold_ms"), ("Instructions per byte", "instr_per_byte_real"),
                      ("Instructions per byte, GFM", "instr_per_byte_real_gfm")],
                     resources, key="bytes_per_input_byte", reverse=False)
    if bundle:
        out += ["", "## Browser Download Size", ""]
        out += table([("Engine", "engine"), ("Minified, KiB", "raw_kib"), ("Gzipped, KiB", "gzip_kib")],
                     bundle, key="gzip_kib", reverse=False)
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    target = ROOT / "results" / "REPORT.md"
    target.write_text(build(), encoding="utf-8")
    print("wrote", target.relative_to(ROOT))
