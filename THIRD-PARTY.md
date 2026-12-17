# Third-Party Material

The battery's own work is the harnesses in `engines/`, the tools in `tools/`
other than the parts named below, the tests, and the documents in this
repository. It is licensed under MIT or Apache-2.0 (see the README).
Everything else comes from the projects below, under their licenses.
`tools/sources.json` names the exact release or commit of each source the
battery fetches.

## Code Derived From Other Projects

| File | Derived from | License |
| --- | --- | --- |
| `tools/normalize.py` | cmark's `test/normalize.py` (John MacFarlane), itself derived from markdowntest (Karl Dubost) | BSD 2-Clause and MIT: `LICENSES/cmark-COPYING.txt` |
| `tools/prepare.py`, the worst-case patterns marked "from cmark" and "from cmark-gfm" | `test/pathological_tests.py` in cmark and cmark-gfm | BSD 2-Clause: `LICENSES/cmark-COPYING.txt`, `LICENSES/cmark-gfm-COPYING.txt` |
| `tools/prepare.py`, the patterns marked "from md4c" | md4c's `test/pathological-tests.py` (Martin Mitáš) | MIT: `LICENSES/md4c-LICENSE.md` |
| `engines/c/generated/cmark/` | The headers cmark 0.31.2's CMake configure step writes on x86-64 Linux | BSD 2-Clause: `LICENSES/cmark-COPYING.txt` |
| `engines/c/generated/cmark-gfm/` | The headers cmark-gfm 0.29.0.gfm.13's CMake configure step writes on x86-64 Linux | BSD 2-Clause: `LICENSES/cmark-gfm-COPYING.txt` |

## Test Inputs

None of these is redistributed in this repository. Each is fetched from its
own project and is test input only.

| Input | Source | License |
| --- | --- | --- |
| `inputs/spec/commonmark-0.31.2.txt` | The CommonMark spec, release 0.31.2 (commonmark/commonmark-spec) | CC BY-SA 4.0 (John MacFarlane) |
| `inputs/spec/gfm-0.29.0.gfm.txt`, `gfm-extensions.txt` | The GitHub Flavored Markdown spec and extension examples, from cmark-gfm's `test/` | CC BY-SA 4.0 (spec text); BSD 2-Clause (test files) |
| `inputs/spec/cmark-regression.txt`, `cmark-gfm-regression.txt` | cmark and cmark-gfm, `test/regression.txt` | BSD 2-Clause |
| `inputs/spec/commonmarkjs-regression.txt` | commonmark.js, `test/regression.txt` | BSD 2-Clause: `LICENSES/commonmark.js-LICENSE.txt` |
| `inputs/prose/en` | The Rust Programming Language (rust-lang/book), `src/ch*.md` | MIT or Apache-2.0: `LICENSES/rust-book-LICENSE-*.txt` |
| `inputs/prose/zh`, `ja`, `ru` | Its Chinese, Japanese, and Russian translations (rust-lang-cn/book-cn, rust-lang-ja/book-ja, rust-lang-ru/book) | MIT or Apache-2.0 |
| `inputs/real/` | READMEs of 400 PyPI projects and 400 npm packages, fetched by `tools/fetch_real.py` | Each README is under its own project's license |
| `inputs/heldout/` | READMEs and changelogs of crates.io packages, fetched by `tools/fetch_heldout.py` | Each document is under its own project's license |

Rendered output of these documents (`results/raw/`) and files that quote it
(`results/disagreements.md`) carry the documents' licenses too, and are not
for publication under the battery's license.

## Engines

Each engine is fetched from its package registry or built from its released
source by `engines/setup.sh`, and none is redistributed here. Their licenses
are their own; `results/versions.json` records the versions measured.
