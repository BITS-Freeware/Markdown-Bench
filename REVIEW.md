# Harness Review Status

Each engine's harness and settings, and whether someone from that engine's project has
reviewed them. "Authors" means the people who wrote the battery, who are also the developers
of zMark. Reviews are requested through the issue tracker (see `CONTRIBUTING.md`).

| Engine | Harness | Written by | Reviewed by the engine's maintainers |
| --- | --- | --- | --- |
| zmark | `engines/rust/src/main.rs` | Authors | Written by its own authors |
| pulldown-cmark | `engines/rust/src/main.rs` | Authors | Not yet |
| comrak | `engines/rust/src/main.rs` | Authors | Not yet |
| markdown-rs | `engines/rust/src/main.rs` | Authors | Not yet |
| cmark | `engines/c/harness.c` | Authors | Not yet |
| cmark-gfm | `engines/c/harness.c` | Authors | Not yet |
| md4c | `engines/c/harness.c` | Authors | Not yet |
| goldmark | `engines/go/main.go` | Authors | Not yet |
| marked | `engines/js/harness.mjs` | Authors | Not yet |
| markdown-it | `engines/js/harness.mjs` | Authors | Not yet |
| micromark | `engines/js/harness.mjs` | Authors | Not yet |
| commonmark.js | `engines/js/harness.mjs` | Authors | Not yet |
| markdig | `engines/dotnet/Program.cs` | Authors | Not yet |
| commonmark-java | `engines/java/src/Harness.java` | Authors | Not yet |
| flexmark-java | `engines/java/src/Harness.java` | Authors | Not yet |
| league-commonmark | `engines/php/harness.php` | Authors | Not yet |
| markdown-it-py | `engines/py/harness.py` | Authors | Not yet |
| mistune | `engines/py/harness.py` | Authors | Not yet |
| python-markdown | `engines/py/harness.py` | Authors | Not yet |
| kramdown | `engines/ruby/harness.rb` | Authors | Not yet |
| redcarpet | `engines/ruby/harness.rb` | Authors | Not yet |
| pandoc | `engines/pandoc/harness.py` | Authors | Not yet |

Variants (`pulldown-cmark-simd`, `zmark-session`, and the wasm builds) share the harness and the
review of the engine they are a variant of.
