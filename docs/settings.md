# Engine Settings

<!-- Written by tools/settings_page.py from tools/battery.py. Edit the table there. -->

Every engine runs with its documented defaults for CommonMark, and for GFM with the
documented options that bring it closest to the GFM spec. Raw HTML and every URL scheme
pass through wherever the engine has a switch for that, because the spec's examples
assume it. An option that departs from an engine's default is used only if it does not
lower that engine's agreement on the 800 READMEs.

If a setting here is not how your engine should be run, please open an issue
(see `CONTRIBUTING.md`).

## zmark

- Language: Rust
- Harness: `engines/rust/src/main.rs`
- CommonMark: Options::new(), zmark_core::to_html (the one call its documentation gives for HTML alone)
- GFM: + every extension of zmark_ext::by_name("gfm"). No switch for URL schemes: javascript:, vbscript:, file:, and non-image data: links are always emptied

## pulldown-cmark

- Language: Rust
- Harness: `engines/rust/src/main.rs`
- CommonMark: Parser::new_ext(Options::empty()) + html::push_html into a String pre-sized at 1.5x the input (as its documentation shows); default features, so no SIMD
- GFM: ENABLE_TABLES | STRIKETHROUGH | TASKLISTS | GFM. It has no bare-URL autolinks and no tag filter

## comrak

- Language: Rust
- Harness: `engines/rust/src/main.rs`
- CommonMark: markdown_to_html, render.unsafe
- GFM: + table, strikethrough, autolink, tasklist, gfm_quirks. It has no tag filter

## markdown-rs

- Language: Rust
- Harness: `engines/rust/src/main.rs`
- CommonMark: to_html_with_options with allow_dangerous_html and allow_dangerous_protocol
- GFM: Options::gfm() with the same two switches

## cmark

- Language: C
- Harness: `engines/c/harness.c`
- CommonMark: cmark_markdown_to_html(CMARK_OPT_UNSAFE)

## cmark-gfm

- Language: C
- Harness: `engines/c/harness.c`
- CommonMark: parser + cmark_render_html(CMARK_OPT_UNSAFE), no extensions
- GFM: + table, strikethrough, autolink, tagfilter, tasklist

## md4c

- Language: C
- Harness: `engines/c/harness.c`
- CommonMark: md_html with MD_DIALECT_COMMONMARK into a buffer pre-sized at 1.5x the input
- GFM: MD_DIALECT_GITHUB (tables, strikethrough, task lists, permissive autolinks). It has no tag filter

## goldmark

- Language: Go
- Harness: `engines/go/main.go`
- CommonMark: goldmark.New(html.WithUnsafe()), Convert into a fresh bytes.Buffer
- GFM: + extension.GFM. It has no tag filter

## marked

- Language: JavaScript
- Harness: `engines/js/harness.mjs`
- CommonMark: new Marked({gfm: false})
- GFM: new Marked({gfm: true}). It has no tag filter

## markdown-it

- Language: JavaScript
- Harness: `engines/js/harness.mjs`
- CommonMark: new MarkdownIt('commonmark'), validateLink always true
- GFM: new MarkdownIt('default', {html: true, linkify: true}), linkify on its defaults. It has no task lists and no tag filter

## micromark

- Language: JavaScript
- Harness: `engines/js/harness.mjs`
- CommonMark: micromark(text, {allowDangerousHtml, allowDangerousProtocol})
- GFM: + micromark-extension-gfm

## commonmark.js

- Language: JavaScript
- Harness: `engines/js/harness.mjs`
- CommonMark: new Parser() + new HtmlRenderer()

## markdig

- Language: C#
- Harness: `engines/dotnet/Program.cs`
- CommonMark: new MarkdownPipelineBuilder().Build()
- GFM: + UsePipeTables({UseGfmRules: true}), strikethrough, UseAutoLinks, UseTaskLists. It has no tag filter

## commonmark-java

- Language: Java
- Harness: `engines/java/src/Harness.java`
- CommonMark: Parser.builder() + HtmlRenderer.builder()
- GFM: + its tables, strikethrough, autolink, and task-list-items extensions. It has no tag filter

## flexmark-java

- Language: Java
- Harness: `engines/java/src/Harness.java`
- CommonMark: ParserEmulationProfile.COMMONMARK, SUPPRESSED_LINKS empty
- GFM: ParserEmulationProfile.GITHUB + tables (with flexmark's four documented GFM table options), strikethrough, autolink, task lists. It has no tag filter

## league-commonmark

- Language: PHP
- Harness: `engines/php/harness.php`
- CommonMark: CommonMarkConverter, html_input allow, allow_unsafe_links
- GFM: GithubFlavoredMarkdownConverter, same switches

## markdown-it-py

- Language: Python
- Harness: `engines/py/harness.py`
- CommonMark: MarkdownIt('commonmark'), validateLink always true
- GFM: MarkdownIt('gfm-like') + mdit-py-plugins task lists. It has no tag filter

## mistune

- Language: Python
- Harness: `engines/py/harness.py`
- CommonMark: create_markdown with HTMLRenderer(escape=False, allow_harmful_protocols=True)
- GFM: + plugins table, strikethrough, url, task_lists. It has no tag filter

## python-markdown

- Language: Python
- Harness: `engines/py/harness.py`
- CommonMark: Markdown(extensions=[fenced_code, sane_lists]); it follows markdown.pl, not CommonMark
- GFM: + tables. It has no strikethrough, autolinks, task lists, or tag filter

## kramdown

- Language: Ruby
- Harness: `engines/ruby/harness.rb`
- CommonMark: Kramdown::Document with heading ids and typographic replacement off; its own dialect, not CommonMark
- GFM: the same with kramdown-parser-gfm (input: GFM, hard_wrap off)

## redcarpet

- Language: Ruby
- Harness: `engines/ruby/harness.rb`
- CommonMark: fenced_code_blocks, no_intra_emphasis, lax_spacing, space_after_headers; it follows markdown.pl, not CommonMark
- GFM: + tables, autolink, strikethrough. It has no task lists and no tag filter

## pandoc

- Language: Haskell
- Harness: `engines/pandoc/harness.py`
- CommonMark: the pandoc program, once per document: -f commonmark -t html --preserve-tabs --wrap=preserve --syntax-highlighting=none; the time of an empty document is subtracted
- GFM: -f commonmark+pipe_tables+strikeout+autolink_bare_uris+task_lists, same flags. It has no tag filter

## pulldown-cmark-simd

- Language: Rust (a variant of `pulldown-cmark`)
- Harness: `engines/rust/src/main.rs`
- CommonMark: as pulldown-cmark, built with its opt-in `simd` feature
- GFM: same

## zmark-session

- Language: Rust (a variant of `zmark`)
- Harness: `engines/rust/src/main.rs`
- CommonMark: as zmark, through one reused zmark_core::Session; the result is copied out
- GFM: same

## zmark-baseline

- Language: Rust (a variant of `zmark`)
- Harness: `engines/rust/src/main.rs`
- CommonMark: as zmark, built from a second checkout (see the README, Measuring a Change); a checkout from before zmark_core::to_html uses try_parse_with + basic_html::render_with
- GFM: same

## zmark-wasm

- Language: Rust→wasm (Node) (a variant of `zmark`)
- Harness: `engines/js/harness.mjs`
- CommonMark: renderHtmlWith(text, new Options()) in Node
- GFM: + enableBuiltin('gfm')

## zmark-wasm-html

- Language: Rust→wasm (Node) (a variant of `zmark`)
- Harness: `engines/js/harness.mjs`
- CommonMark: as zmark-wasm, the HTML-only module
- GFM: same

## zmark-wasm-baseline

- Language: Rust→wasm (Node) (a variant of `zmark`)
- Harness: `engines/js/harness.mjs`
- CommonMark: as zmark-wasm, the module in the second checkout
- GFM: same
