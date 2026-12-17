"""Download size of the engines a browser can load: results/bundle.json.

A JavaScript library is bundled and minified with esbuild from a one-line
entry (engines/js/bundle/*.mjs) that imports only what rendering needs. A
wasm module is its .wasm file plus its JS glue. Each is reported raw and
after gzip -9.

  python3 tools/bundle.py
"""
import gzip
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = ROOT / "engines" / "js"
ZMARK = ROOT / "engines" / "zmark-src"
# What each bundle can render differs, and the name says so: marked and
# markdown-it ship their GFM features in the main package, micromark's are a
# separate package, commonmark.js has none.
LIBRARIES = {"marked": "marked", "markdown-it": "markdown-it", "micromark (CommonMark only)": "micromark-cm",
             "micromark (with GFM)": "micromark", "commonmark.js": "commonmark.js"}
MODULES = {
    "zmark-wasm (wasm + JS glue)": ZMARK / "current/crates/zmark-wasm/pkg",
    "zmark-wasm, second checkout (wasm + JS glue)": ZMARK / "baseline/crates/zmark-wasm/pkg",
    "zmark-wasm HTML module (wasm + JS glue)": ZMARK / "current/crates/zmark-wasm/pkg/html",
}


def sizes(blobs):
    return {"raw": sum(len(b) for b in blobs), "gzip": sum(len(gzip.compress(b, 9)) for b in blobs)}


out = {}
for name, entry in LIBRARIES.items():
    js = subprocess.run([JS / "node_modules/.bin/esbuild", f"bundle/{entry}.mjs", "--bundle", "--minify",
                         "--format=esm", "--platform=browser", "--log-level=error"],
                        cwd=JS, capture_output=True, check=True).stdout
    out[name] = sizes([js])
for name, d in MODULES.items():
    parts = [d / "zmark_bg.wasm", d / "zmark.js"]
    if all(p.exists() for p in parts):
        out[name] = sizes([p.read_bytes() for p in parts])
(ROOT / "results" / "bundle.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
