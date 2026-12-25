"""Build every input set the battery uses, under inputs/:

  spec-cm/       one file per CommonMark 0.31.2 example, plus expected.json
  spec-gfm/      one file per GFM extension example (GFM spec + cmark-gfm's
                 extensions.txt), each tagged with the extension it tests
  gfm-cases/     the GFM examples that bundle many one-paragraph cases, split
                 so each case is scored on its own
  regress-cm/    the regression examples of the two reference implementations
                 (cmark and commonmark.js), without duplicates
  spec-cm-crlf/, spec-cm-cr/, spec-cm-noeol/
                 the CommonMark examples with CRLF and CR line endings and
                 without a final line ending
  real/          800 READMEs (fetch_real.py); real-timing.lst is a 120-document
                 subset spread evenly over sizes
  prose/en, zh, ja, ru
                 the chapters of The Rust Programming Language and of its
                 Chinese, Japanese, and Russian translations: long prose in
                 four scripts
  heldout/       READMEs and changelogs of crates.io packages (fetch_real.py):
                 documents no setting was chosen on, scored and never timed
  ladder/        self-contained READMEs, shuffled, joined to 4 KiB ... 4 MiB
  small/         tiny documents: comment-sized inputs for per-call latency
  patho/         worst-case inputs at four sizes each
  short/         every short document over the pieces the specification's own
                 examples use most (short.py has the rule)
  scale/         the patterns of the scale phase, made of the same pieces
                 (scale.py has the rule); the phase writes their documents
Every list file names absolute paths, one per line.

  python3 tools/prepare.py [--cmark PATH_TO_cmark-bench]
"""
import argparse
import json
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import scale  # noqa: E402
import short  # noqa: E402

IN = ROOT / "inputs"
FENCE = "`" * 32
SENTINEL = "zqxsentinelqxz"
LADDER_SEED = 20261216
PROSE = ("en", "zh", "ja", "ru")
HELDOUT = ("readme", "changelog")


def examples(path):
    out, section = [], ""
    lines = path.read_bytes().decode("utf-8").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^#{1,6} (.*)", line)
        if m:
            section = m.group(1).strip()
        if line.startswith(FENCE + " example"):
            tags = line[len(FENCE + " example"):].split()
            md, html, j, state = [], [], i + 1, 0
            while not lines[j].startswith(FENCE):
                if lines[j] == ".":
                    state = 1
                else:
                    (md if state == 0 else html).append(lines[j])
                j += 1
            fix = lambda s: s.replace("→", "\t")
            out.append({"section": section, "tags": tags, "line": i + 1, "source": path.name,
                        "markdown": fix("\n".join(md) + "\n") if md else "",
                        "html": fix("\n".join(html) + "\n") if html else ""})
            i = j
        i += 1
    return out


def write_set(name, items, transform=None):
    d = IN / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    paths = []
    for k, ex in enumerate(items):
        p = d / f"{k:04d}.md"
        text = ex["markdown"]
        p.write_bytes((transform(text) if transform else text).encode("utf-8"))
        paths.append(str(p))
    (d / "expected.json").write_text(json.dumps(items, indent=1))
    (IN / f"{name}.lst").write_text("\n".join(paths) + "\n")


def split_cases(items, least=5):
    """An example made of many independent one-paragraph cases is all or
    nothing as one example: an engine that gets 34 of its 35 cases right
    scores the same as one that gets none. Where the Markdown and the
    expected HTML split into the same number of paragraphs, each pair
    becomes a case of its own, scored next to (not in place of) the example."""
    out = []
    for ex in items:
        md = [m for m in ex["markdown"].strip("\n").split("\n\n") if m.strip()]
        html = [h for h in ex["html"].strip("\n").split("\n") if h]
        if len(md) >= least and len(md) == len(html) and all(h.startswith("<p>") and h.endswith("</p>") for h in html):
            out += [dict(ex, markdown=m + "\n", html=h + "\n", case=k + 1) for k, (m, h) in enumerate(zip(md, html, strict=True))]
    return out


def lst(name, paths):
    (IN / f"{name}.lst").write_text("\n".join(str(p) for p in paths) + "\n")


# The section of cmark-gfm's extensions.txt an example sits in says which
# extension it tests.
EXT_SECTION = [("Table", "table"), ("table", "table"), ("pipes", "table"), ("markers", "table"),
               ("Escaping", "table"), ("Embedded HTML", "table"), ("Reference-style", "table"),
               ("Sequential", "table"), ("emphasis", "table"), ("Strikethrough", "strikethrough"),
               ("Autolink", "autolink"), ("tag filter", "tagfilter"), ("Task list", "tasklist"),
               ("Interop", "interop")]


def feature(section):
    for key, tag in EXT_SECTION:
        if key in section:
            return tag
    raise SystemExit(f"no extension known for section {section!r}")


def self_contained(paths, cmark):
    """The documents cmark closes by their end: a paragraph appended after
    each still comes out as a top-level paragraph. A README that ends inside
    an unclosed fence or HTML block would swallow whatever is joined after it
    (the first ladder had a 4 MiB document that was 59% one code block)."""
    keep = []
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / "out").mkdir()
        probes = []
        for k, p in enumerate(paths):
            q = d / f"{k}.md"
            q.write_bytes(p.read_bytes() + f"\n\n{SENTINEL}\n".encode())
            probes.append(str(q))
        (d / "list").write_text("\n".join(probes) + "\n")
        subprocess.run([cmark, "cmark", "commonmark", "convert", str(d / "list"), str(d / "out")], check=True)
        for k, p in enumerate(paths):
            html = (d / "out" / f"{k}.html").read_text(encoding="utf-8", errors="replace")
            if html.rstrip().endswith(f"\n<p>{SENTINEL}</p>") or html.strip() == f"<p>{SENTINEL}</p>":
                keep.append(p)
    return keep


def patho_cases():
    sq = lambda n, c: int(c * n ** 0.5)
    cases = {
        # --- from cmark's pathological tests
        "nested-strong-emph": lambda n: "*a **a " * n + "b" + " a** a*" * n,
        "emph-closers-no-openers": lambda n: "a_ " * n,
        "emph-openers-no-closers": lambda n: "_a " * n,
        "link-closers-no-openers": lambda n: "a]" * n,
        "link-openers-no-closers": lambda n: "[a" * n,
        "mismatched-openers-closers": lambda n: "*a_ " * n,
        "emph-then-mismatched (cmark #389)": lambda n: "*a " * n + "_a*_ " * n,
        "openers-closers-multiple-of-3": lambda n: "a**b" + "c* " * n,
        "link-openers-emph-closers": lambda n: "[ a_" * n,
        "pattern-bracket-paren": lambda n: "[ (](" * n,
        "pattern-image-bracket": lambda n: "![[]()" * n,
        "nested-brackets": lambda n: "[" * n + "a" + "]" * n,
        "nested-block-quotes": lambda n: "> " * n + "a\n",
        # These grow quadratically in bytes, so their depth is sqrt-scaled
        # to keep the input size roughly proportional to n.
        "deeply-nested-lists": lambda n: "".join("  " * x + "* a\n" for x in range(sq(n, 2))),
        "backticks": lambda n: "".join("e" + "`" * x for x in range(1, sq(n, 2.83))),
        "unclosed-links-a": lambda n: "[a](<b" * n,
        "unclosed-links-b": lambda n: "[a](b" * n,
        "unclosed-html-comment": lambda n: "</" + "<!--" * n,
        "empty-lines-nested-lists": lambda n: "- " * n + "x" + "\n" * n,
        "quote-lines-nested-lists": lambda n: "> " + "- " * n + "x\n" + ">\n" * n,
        "emph-in-deep-blockquote": lambda n: ">" * n + "a*" * n,
        "nested-inlines": lambda n: "*" * n + "a" + "*" * n,
        "many-references": lambda n: "".join(f"[r{x}]: /u{x}\n" for x in range(n)) + "".join(f"[r{x}] " for x in range(0, n, 7)) + "\n",
        # --- from md4c's pathological tests
        "triple-emph-openers": lambda n: "a***" * n,
        "many-links": lambda n: "[t](/u) " * n,
        "html-openers-closers": lambda n: "<>" * n,
        "html-proc-inst-openers": lambda n: "x" + "<?" * n,
        "html-cdata-openers": lambda n: "x" + "<![CDATA[" * n,
        "backticks-and-escapes": lambda n: "\\``" * n,
        "list-markers-one-line": lambda n: "* " * n + "a\n",
        "nested-invalid-link-refs": lambda n: "[" * n + "]" * n + "\n\n[a]: /b\n",
        "broken-links-lines": lambda n: "]([\n" * n,
        "broken-www-autolinks": lambda n: "www._" * n + "x\n",
        # --- from cmark-gfm's pathological tests
        "table-cr-vt": lambda n: "aaa\rbbb\n-\v\n" * n,
        # --- other ways blank lines reach a deep stack of lists
        "whitespace-lines-nested-lists": lambda n: "- " * n + "x\n" + " \n" * n,
        "empty-lines-nested-ordered-lists": lambda n: "1. " * n + "x\n" + "\n" * n,
        "empty-lines-fence-nested-lists": lambda n: "- " * n + "```\n" + "\n" * n,
        # --- tables and bare autolinks (GFM)
        "table-many-rows": lambda n: "| a | b | c |\n|---|---|---|\n" + "| x | *y* | `z` |\n" * n,
        "table-many-columns": lambda n: "|" + "a|" * n + "\n|" + "-|" * n + "\n" + ("|" + "x|" * n + "\n") * 20,
        "table-header-lookalikes": lambda n: "a|b\n" * n,
        "table-escaped-pipes": lambda n: "|a|\n|-|\n|" + "\\|" * n + "|\n",
        "autolink-flood": lambda n: "www.example.com/a_b_ " * n,
        "autolink-open-parens": lambda n: "http://a.example/" + "(" * n + "\n",
        "autolink-close-parens": lambda n: "www.a.example/" + ")" * n + "\n",
        "email-flood": lambda n: "a@b.example " * n,
        "email-lookalikes": lambda n: "a@" * n + "\n",
        "tilde-openers": lambda n: "~~a " * n,
        "tilde-run": lambda n: "~" * n + "a" + "~" * n,
        # --- output larger than input: the phase records output bytes too.
        # A wide header over one-cell rows: GFM pads every row to the header's
        # width. Width and rows are sqrt-scaled, so padded cells grow linearly
        # in n (4M at the top size).
        "table-padded-cells": lambda n: (lambda k: "|" + "a|" * k + "\n|" + "-|" * k + "\n" + "x\n" * k)(sq(n, 8)),
        # One long link destination used by many references: the output
        # repeats it once per use (cmark caps the total).
        "reference-expansion": lambda n: (lambda k: "[x]: /" + "u" * (4 * k) + "\n\n" + "[x] " * k + "\n")(sq(n, 8)),
        # --- constructs that never close, which a parser may retry per line
        "unclosed-link-def-title": lambda n: '[a]: /u "' + "x\n" * n,
        "unclosed-link-label-lines": lambda n: "[" + "a\n" * n,
        "unclosed-link-titles": lambda n: '[a](b "' * n,
        "unclosed-html-tags": lambda n: "<a " * n,
        "unclosed-html-attributes": lambda n: "<a b='" * n,
        "unclosed-angle-autolinks": lambda n: "<http://a" * n,
        "unclosed-code-span": lambda n: "`" + "a " * n,
        "unclosed-comment-dashes": lambda n: "<!-- a --" * n,
        "link-destination-parens": lambda n: "[a](" + "(" * n + ")" * n + ")\n",
        # --- nesting that is legal and deep
        "nested-links": lambda n: "[" * n + "a" + "](u)" * n,
        "nested-images": lambda n: "![" * n + "a" + "](u)" * n,
        "alternating-delimiters": lambda n: "*_" * n + "a" + "_*" * n,
        "quote-list-alternation": lambda n: "> - " * n + "a\n",
        # --- many of an ordinary thing (a long but honest document)
        "many-paragraphs": lambda n: "a\n\n" * n,
        "many-paragraph-lines": lambda n: "a\n" * n,
        "many-list-items": lambda n: "- a\n" * n,
        "many-loose-list-items": lambda n: "- a\n\n" * n,
        "many-headings": lambda n: "# a\n" * n,
        "many-block-quote-lines": lambda n: "> a\n" * n,
        "many-fenced-blocks": lambda n: "```\na\n```\n" * n,
        "many-html-blocks": lambda n: "<div>\n\n" * n,
        "many-hard-breaks": lambda n: "a  \n" * n,
        "many-entities": lambda n: "&amp;" * n,
        "many-ampersands": lambda n: "&" * n,
        "many-undefined-references": lambda n: "[a][b] " * n,
        "many-duplicate-definitions": lambda n: "[a]: /u\n" * n + "\n[a]\n",
        "indented-code-blank-lines": lambda n: "    a\n" + "\n" * n + "    b\n",
        "setext-after-long-paragraph": lambda n: "a\n" * n + "===\n",
        "long-line-of-text": lambda n: "lorem ipsum dolor sit amet " * n + "\n",
    }
    gfm_only = {"table-many-rows", "table-many-columns", "table-header-lookalikes", "table-escaped-pipes",
                "autolink-flood", "autolink-open-parens", "autolink-close-parens", "email-flood",
                "email-lookalikes", "tilde-openers", "tilde-run", "table-padded-cells", "table-cr-vt",
                "broken-www-autolinks"}
    return cases, gfm_only


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cmark", default=str(ROOT / "engines/c/cmark-bench"))
    args = ap.parse_args()

    cm = examples(IN / "spec" / "commonmark-0.31.2.txt")
    assert len(cm) == 652, len(cm)
    write_set("spec-cm", cm)
    write_set("spec-cm-crlf", cm, lambda s: s.replace("\n", "\r\n"))
    write_set("spec-cm-cr", cm, lambda s: s.replace("\n", "\r"))
    write_set("spec-cm-noeol", cm, lambda s: s[:-1] if s.endswith("\n") else s)

    gfm = [dict(e, tags=[t for t in e["tags"] if t != "disabled"])
           for e in examples(IN / "spec" / "gfm-0.29.0.gfm.txt")
           if set(e["tags"]) & {"table", "strikethrough", "autolink", "tagfilter"}]
    # cmark-gfm's extensions.txt also covers footnotes, which the GFM spec
    # does not define; those examples are left out.
    gfm += [dict(e, tags=[feature(e["section"])]) for e in examples(IN / "spec" / "gfm-extensions.txt")
            if "ootnote" not in e["section"] and "backref" not in e["section"]]
    write_set("spec-gfm", gfm)
    write_set("gfm-cases", split_cases(gfm))

    # Only the regression examples both reference implementations agree on
    # (tools/regress_agree.py), and not the ones the spec already has.
    agreed = {(k["source"], k["line"]) for k in
              json.loads((pathlib.Path(__file__).with_name("regress-agreed.json")).read_text())["kept"]}
    seen, regress = set(e["markdown"] for e in cm), []
    for name in ("cmark-regression.txt", "commonmarkjs-regression.txt"):
        for e in examples(IN / "spec" / name):
            if (name, e["line"]) in agreed and e["markdown"] not in seen:
                seen.add(e["markdown"])
                regress.append(e)
    write_set("regress-cm", regress)

    real = sorted((IN / "real").rglob("*.md"))
    lst("real-all", real)
    by_size = sorted(real, key=lambda p: (p.stat().st_size, p.name))
    step = len(by_size) / 120
    lst("real-timing", [by_size[int(k * step)] for k in range(120)])
    for lang in PROSE:
        lst(f"prose-{lang}", sorted((IN / "prose" / lang).glob("*.md")))
    for kind in HELDOUT:
        lst(f"heldout-{kind}", sorted((IN / "heldout" / kind).glob("*.md")))

    ladder = IN / "ladder"
    shutil.rmtree(ladder, ignore_errors=True)
    ladder.mkdir()
    # In a fixed shuffled order, so every rung is a mix of small and large
    # READMEs. Joined smallest first, the short rungs were all tiny READMEs
    # and the rungs differed in content as well as in size.
    closed = self_contained(by_size, args.cmark)
    random.Random(LADDER_SEED).shuffle(closed)
    blob = "\n\n".join(p.read_text(encoding="utf-8") for p in closed)
    sizes = [4 << 10, 16 << 10, 64 << 10, 256 << 10, 1 << 20, 4 << 20]
    paths = []
    for n in sizes:
        text = blob
        while len(text.encode()) < n:
            text += "\n\n" + blob
        cut = text.encode()[:n].decode("utf-8", "ignore")
        cut = cut[: cut.rfind("\n\n")] + "\n"
        p = ladder / f"{n >> 10:05d}k.md"
        p.write_text(cut, encoding="utf-8")
        paths.append(p)
    lst("ladder", paths)

    small = IN / "small"
    shutil.rmtree(small, ignore_errors=True)
    small.mkdir()
    snippets = {
        "word": "Hello\n",
        "comment": "Thanks! This fixes *most* of it, but `parse()` still fails on [the example](https://example.com).\n",
        "list": "Steps:\n\n1. Install the **package**\n2. Run `make`\n3. Open <https://example.com>\n",
        "readme-head": ("# example\n\nA small library that does one thing well.\n\n## Install\n\n```sh\nnpm install example\n```\n\n"
                        "## Usage\n\n```js\nimport x from 'example';\nx();\n```\n"),
    }
    paths = []
    for k, v in snippets.items():
        p = small / f"{k}.md"
        p.write_text(v, encoding="utf-8")
        paths.append(p)
    lst("small", paths)

    patho = IN / "patho"
    shutil.rmtree(patho, ignore_errors=True)
    patho.mkdir()
    cases, gfm_only = patho_cases()
    paths = []
    meta = {}
    for name, gen in cases.items():
        slug = re.sub(r"[^a-z0-9]+", "-", name.split(" (")[0])
        for n in (1000, 4000, 16000, 64000):
            text = gen(n)
            p = patho / f"{slug}--{n:06d}.md"
            p.write_bytes(text.encode("utf-8"))
            paths.append(p)
            meta[str(p)] = {"case": name, "n": n, "bytes": len(text.encode()),
                            "flavor": "gfm" if name in gfm_only else "commonmark"}
    (patho / "meta.json").write_text(json.dumps(meta, indent=1))
    lst("patho", paths)

    counts = short.build(IN / "short", cm, gfm)
    shapes = scale.build(IN / "scale", cm, gfm, cases.values())
    print("spec-cm", len(cm), "spec-gfm", len(gfm), "regress-cm", len(regress), "real", len(real),
          "self-contained", len(closed), "patho cases", len(cases),
          "short", *(f"{flavor} {count}" for flavor, count in counts.items()),
          "scale", *(f"{flavor} {count}" for flavor, count in shapes.items()))


if __name__ == "__main__":
    main()
