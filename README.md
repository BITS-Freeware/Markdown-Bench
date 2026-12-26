# Markdown-Bench

A free, open, and neutral battery for testing Markdown engines. It runs 22
engines through the same inputs, each in its own language and at its own
best documented settings, and compares conformance, agreement on real
documents, speed, worst-case behavior, memory, startup, and instruction
counts.

Nothing in the scoring knows which engine it is looking at. Every engine is
pinned, every input is pinned, every number can be traced to the script that
computed it, and the limits of each number are stated beside it.

## Who Wrote This

The battery was written by the developers of [zMark](https://github.com/BITS-Freeware/zMark),
one of the engines it measures. It began as a way to find out where zMark
was slow or wrong, and it is published because a comparison is only worth
something when others can check it.

It is now maintained as a project of its own under BITS Freeware, apart
from zMark's development, so that the battery answers to its rules and not
to one engine. Both projects are published by Bristlecone IT Services, LLC,
which makes us an interested party all the same, and you should read the
results with that in mind. What we did about it:

- zMark is one entry in the engine table and goes through the same harness
  protocol, the same inputs, and the same scoring as every other engine.
- Agreement on real documents is judged against a consensus of the
  conforming engines, with the engine being judged left out, and not against
  any one engine's output.
- Every other engine's harness was written from its public documentation.
  `REVIEW.md` lists which harnesses their own maintainers have reviewed, and
  `CONTRIBUTING.md` says how to correct one. A harness no maintainer has
  reviewed is our best reading and nothing more.
- The "every short document" phase came from zMark, which used a larger form
  of it on itself, and was fixed with it, before anyone else had seen it.
  zMark has a head start there that no other engine had. The phase does not
  use the sets of pieces zMark was run on: its own come from the
  specification's examples by a fixed rule (see Every Short Document). They
  overlap all the same, because Markdown has only so many marks. zMark also
  counts as a relative of cmark there, whose output it was written to match.
- The "cost against length" phase came from zMark in the same way, and gives
  it the same head start: zMark was searched for slow patterns with an
  earlier form of it, and every other engine meets it here first. Its
  patterns are made of the same pieces, by a fixed rule.
- zMark has no 1.0 release yet, so it is measured at a pinned commit of its
  public repository, where every other engine is measured at a release. A
  commit can be newer than a release, which favors zMark; the engine table
  in the results shows the version of each.

## Rules

1. **One protocol.** Every engine is driven by a small harness in its own
   language (`engines/<language>/`), and every harness speaks the same three
   commands, so every phase treats engines alike:
   - `ENGINE FLAVOR convert LIST OUTDIR` renders each file in LIST to OUTDIR.
   - `ENGINE FLAVOR time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS]` times
     each file in-process and prints, for each file, its path, input bytes,
     the samples (nanoseconds per render), iterations per sample, and output
     bytes.
   - `ENGINE FLAVOR once FILE N` renders one file N times (for memory,
     startup, and instruction counts).

   FLAVOR is `commonmark` or `gfm`. Reading the file and decoding it are
   outside the timed region; producing the complete HTML string is inside.
2. **Best documented settings.** The `commonmark` flavor is the engine's
   strict CommonMark mode. The `gfm` flavor adds the five GFM extensions
   (tables, strikethrough, autolinks, task lists, and the tag filter) as far
   as the engine or its own project's plugins provide them. An option that
   departs from the engine's default is used only when the engine documents
   it for this purpose and it does not lower agreement on the 800 READMEs.
   Raw HTML and every URL scheme pass through wherever the engine has a
   switch, because the spec's examples assume that. `docs/settings.md`
   states each engine's configuration in words.
3. **Equivalent HTML is equal HTML.** Output is compared after
   normalization (`tools/normalize.py`). The strict form removes only the
   differences that no HTML parser can see. The canonical form also removes
   a fixed, documented list of spellings that render the same (for example
   `<del>` and `<s>`, or `align="left"` and `style="text-align:left"`).
   Both scores are reported, and each rule carries a test.
4. **Like builds.** Native engines are built with their projects' release
   settings plus link-time optimization (Rust: fat LTO and one codegen unit;
   C: `-O3 -flto`). A build option an engine offers but does not enable by
   default (pulldown-cmark's `simd`) is measured as a separate entry.
5. **Warm means warm.** Before anything is timed, a harness renders the
   whole list in turn for a fixed time, so a runtime that compiles as it
   runs (the JVM, .NET, V8, and PHP) is measured warm on the first document
   as on the last.
6. **Noise is measured, not guessed.** The timing phase runs three rounds
   with the engines in a different shuffled order each time, times a fixed
   piece of work throughout to see how much the machine itself drifted, and
   reports the spread between rounds next to every figure.
7. **Held-out documents.** Settings are chosen on the 800 READMEs and on
   nothing else. The held-out documents and two of the four prose languages
   are scored and never timed, so no setting and no timing set was fitted to
   them.

## What Is Measured

| Phase | What it answers | Inputs |
| --- | --- | --- |
| `conformance` | Spec examples passed (strict and canonical); GFM examples for each extension; examples from the reference implementations' regression files; whether CRLF, CR, and a missing final newline change the output; agreement with the reference and with the consensus on whole documents | CommonMark 0.31.2 (652), GFM extensions (49), 800 READMEs, 383 book chapters in four languages, 600 held-out documents |
| `short` | On which short documents does an engine stand alone against the conforming engines? | Every document of a few pieces: 78,858 for CommonMark and 29,338 for GFM |
| `patho` | Does time or output blow up on hostile input? | 79 patterns at 4 sizes |
| `scale` | Does cost grow faster than length on patterns nobody picked? | Every short sequence of a few pieces, repeated: 2,179 patterns for CommonMark and 937 for GFM |
| `timing` | Throughput and latency for each document | 4 small documents, 120 READMEs, 48 English and 48 Chinese chapters, a size ladder |
| `memory` | Peak memory for a 1 MiB and a 4 MiB document | The size ladder |
| `startup` | Process start plus one small render | One comment |
| `instructions` | CPU instructions per input byte (native engines) | The spec text, a 256 KiB document of READMEs, a Chinese chapter |

The whole documents are:

- **READMEs:** 400 from PyPI and 400 from npm, the most used projects of
  each.
- **Prose:** the chapters of The Rust Programming Language in English,
  Chinese, Japanese, and Russian.
- **Held-out documents:** 400 READMEs and 200 changelogs from crates.io, a
  third registry and a second kind of document.

Agreement on whole documents is reported two ways: against the reference
implementation (cmark, cmark-gfm), and against the consensus, which is the
output that more than half of the spec-conforming engines produce for that
document, with the engine being judged left out. The second does not treat
one engine's quirks as the truth. Other builds of one engine never vote.

### Every Short Document

The other conformance inputs are ones somebody wrote. This phase writes
every document of a few pieces instead, so it reaches combinations nobody
thought of, and it needs no expected output.

- **The pieces come from a rule** (`tools/short.py`), so that nobody chooses
  what an engine is tested on. Each section of the CommonMark specification
  with at least two examples gives one alphabet, and so does each extension
  in the GFM examples. The examples' Markdown is cut into runs of one kind
  of character (letters, digits, spaces, tabs, line endings, or anything
  else), and the alphabet is the runs that the most examples contain, with
  one word and one number at most.
- **The documents** are every sequence of up to 4 of an alphabet's 7
  commonest pieces, and every sequence of 5 of its 5 commonest. That shape
  keeps each flavor under 100,000 documents. Every engine renders the same
  ones; the slowest (pandoc, one process for each document) needs about 15
  minutes for both flavors on a 4-CPU cloud machine.
- **The voters judge.** They are the voters of the whole-document consensus.
  An engine stands alone on a document when all the voters it is judged by
  agree with each other and not with it. A document on which the voters
  divide in any other way is left out, and the report counts those. No
  engine's output is the truth.
- **Relatives do not judge each other.** Two forks of one engine can share a
  fault, and each would keep the other from ever standing alone. So an
  engine is judged only by the voters outside its family: the engines its
  own project, or theirs, says it was forked from, ported from, based on, or
  written to match (`RELATIVES` in `tools/battery.py`), and every engine
  linked to those. When two relatives depart from the rest together, both
  are counted.
- **Standing alone is not the same as being wrong.** The others can share a
  mistake, and the specification leaves some inputs open. The counts are
  given for each alphabet, with no total, because the alphabets overlap and
  their sizes are not weights.

### Worst Cases

Worst cases are judged on growth, not speed: each pattern runs at four
sizes, the fastest of three renders counts, and the slope of time against
size on a log-log scale says whether the engine is linear. Output size and
peak memory are recorded too, so an input that turns a small amount of
Markdown into a large amount of HTML shows up even when it is fast.

### Cost Against Length

The worst cases are a list that people wrote, so they hold the slow paths
that people thought of, and a list can be chosen to flatter an engine. This
phase searches beside it, with patterns that nobody chose.

- **The patterns come from the same rule as the short documents**
  (`tools/scale.py`). For each alphabet they are every sequence of up to
  three of its pieces, repeated, and every piece repeated and then followed
  by as many of another, as in `[[[…]]]`. A sequence that is another one
  repeated or turned is the same pattern.
- **Every engine is searched on every pattern,** through the harness's
  `time` command, at 4, 16, and 64 KiB. The search is quick, so it decides
  nothing: a busy machine, a compiler that warms up, or a garbage collector
  can mislead it. A pattern whose cost grew faster than length to the power
  1.2 up to 64 KiB gets a second look, the fastest of three renders at 16
  and at 256 KiB. It is a suspect if the power from 16 or from 64 to 256 KiB
  is above 1.4, or if a render failed or took too long at any size.
- **The suspects are measured again and judged as the worst cases are,** at
  4, 16, 64, 256, and 1,024 KiB, each size in a process of its own, with the
  same slope, the same limit on it, and the same classes. There can be
  hundreds of them, so a size may take 10 seconds here and gets the usual 30
  only when it ran out of time without any growth before it, and a pattern
  stops once its growth is clear and the next size could not finish in time.
  A blowup can count as superlinear for that reason, and the report
  adds the two together. An engine that would refuse a larger size, or crash
  on it, can count as superlinear for the same reason.
- **One jump is not a growth.** Time jumps once when an engine's data
  outgrows the processor's cache, or when something else slows the machine,
  and among thousands of patterns some jumps land above the limit. So a
  pattern that finished every size and still seems superlinear is measured
  once more, with 4 MiB added, and the fastest run of each size counts.
- **A pattern joins the worst cases by one rule,** `candidates` in
  `tools/analyze.py`: the cost of engines of at least three families (see
  Every Short Document) grew faster than its length. Whose families they are
  plays no part, and each alphabet can add only one pattern, its first, which
  is among its shortest. When that one is on the list already, the alphabet
  adds none. The report names the patterns that qualify after a full run of
  every engine; adding them is a change of its own, so that the list is the
  same for all the results that are compared.
- **A count is not a weight.** Many patterns differ only a little and
  trigger the same slow path, so one fault can count dozens of times. The
  report keeps the battery's order and ranks nothing.

## Layout

- `engines/`: one harness for each language, and `setup.sh` to build them
  all.
- `tools/fetch_sources.py`: fetches the pinned third-party sources named in
  `tools/sources.json` (the C engines, pandoc, the spec files, the
  regression files, and the prose), each from its own project.
- `tools/fetch_real.py` and `tools/fetch_heldout.py`: fetch the READMEs and
  the held-out documents at the versions pinned in
  `tools/real-manifest.json` and `tools/heldout-manifest.json`.
- `tools/prepare.py`: builds `inputs/` from those, with `tools/short.py`,
  which chooses the short documents, and `tools/scale.py`, which chooses the
  patterns for cost against length.
- `tools/battery.py PHASE [ENGINE...]`: runs a phase; `run_all.sh` runs
  them all but `scale`.
- `tools/normalize.py`: the HTML normalizer; `tools/growth.py`: the slope
  that worst cases and cost against length are judged on.
- `tools/analyze.py`, `tools/export.py`, and `tools/report.py`: turn the raw
  results into `results/summary.json`, the datasets in `results/export/`,
  and the tables in `results/REPORT.md`.
- `tools/bundle.py`: measures browser download sizes; `tools/versions.py`
  records the engine, toolchain, and machine versions of a run.
- `tools/check_env.py`: compares the installed toolchain with
  `toolchain.json`.
- `tests/` and `scripts/check.sh`: the tools' own tests, which need no
  engine.

## Running It

The battery runs on Linux on x86-64. `toolchain.json` names the toolchain
the published results used, and the `Dockerfile` builds it:

```sh
docker build -t markdown-bench .
docker run --rm -it -v "$PWD":/bench -w /bench markdown-bench
```

The tools themselves need Python 3.11 or later, and continuous integration
runs their tests on the hosted runner's Python as well as in the container.

Then, inside the container or on a machine with the same tools:

```sh
python3 tools/check_env.py              # what is installed, against toolchain.json
python3 tools/fetch_sources.py
python3 tools/fetch_real.py inputs/real
python3 tools/fetch_heldout.py inputs/heldout
sh engines/setup.sh
python3 tools/prepare.py
./run_all.sh                            # every engine, about six and a half hours
./run_all.sh cmark comrak               # or only some
```

Leave the machine alone during the timing phase, which runs last.
`sh scripts/smoke.sh` does everything above except the slow phases, in about
ten minutes, as a check that the setup works.

Other commands:

- `python3 tools/battery.py score` scores saved output again after a change
  to the normalizer, without running the engines.
- `python3 tools/battery.py timing --set NAME` times one set again in every
  saved round, after a change to that set's documents.
- `python3 tools/battery.py timing --redo ENGINE...` times the named engines
  again, after a change to their build, and replaces their saved rounds.
  The new figures are comparable with the others only if the machine is in
  the state it was in during the full run; compare the sentinel readings in
  `results/timing/_sentinel-redo.json` and `_sentinel.json` first.
- `python3 tools/battery.py short --resume` goes on with a stopped `short`
  phase, skipping the engines that have results.
- `python3 tools/analyze.py --focus ENGINE` also lists every document on
  which that engine departs from the consensus, with the first difference,
  and the first short documents of each alphabet on which it stands alone.

One phase is not part of `run_all.sh`, because it takes longer than all the
others together:

```sh
python3 tools/battery.py scale          # cost against length, about half a day
python3 tools/analyze.py && python3 tools/export.py && python3 tools/report.py
```

Run it before or after the rest, on the same builds. It reports growth and
not speed, so it runs three engines side by side, and `scale --resume` goes
on where it stopped. Without its results, the report has no section for it.

## Measuring a Change

To see what a change to an engine does, measure two checkouts side by side
in one run. The battery has this for zMark, the engine it was first built
to study:

```sh
ZMARK_SRC=/path/to/changed ZMARK_BASELINE=/path/to/before sh engines/setup.sh
./run_all.sh
python3 tools/export.py --compare zmark-baseline zmark
```

The second checkout is measured as the entries `zmark-baseline` and
`zmark-wasm-baseline`, which never vote in the consensus. Results measured
this way describe a working tree and are not the published results. The
`zmark` entry calls `zmark_core::to_html`; a second checkout from before
zMark had that call is rendered with `try_parse_with` and `render_with`
instead, as the entry did then, and `engines/setup.sh` says which.

## Publishing Results

The documents the battery reads belong to their projects, and the battery's
license does not cover them. Publish scores, timings, and the digests in
`results/conformance/` and `results/short/`, which is what `results/export/` and
`results/REPORT.md` contain. Do not publish `inputs/`, `results/raw/` (the
rendered HTML), or `results/disagreements.md` (which quotes it). The
`.gitignore` keeps all of these out of the repository.

## Known Limits

- **One machine.** The published numbers come from one shared 4-vCPU cloud
  machine. The spread between rounds is reported, and differences smaller
  than it mean nothing. Nothing here measures ARM, macOS, Windows, or a
  browser.
- **Runtimes.** Ruby runs without YJIT. The JVM and .NET run at default
  settings. Python is the python-build-standalone build, which is faster
  than some distributions' own. pandoc is a program, not a library: it is
  started once for each document, and the time of an empty document is
  subtracted, which is rough for small inputs.
- **Releases against a commit.** Every engine but zMark is measured at its
  latest release when the battery was pinned; a release can be much older
  than the project's current source.
- **The documents lean one way.** They are technical writing from three
  package registries and one book in four languages. There is no
  right-to-left text and no document with heavy raw HTML. The timing sets
  are English and Chinese only.
- **Two READMEs are not fully pinned.** `tools/real-manifest.json` records
  the package, version, and hash of each README, and 798 of the 800 are
  pinned to a version. Two matched no released version of their package;
  one of them can no longer be fetched with its recorded content, so a
  fresh setup has 799 READMEs.
- **GFM is a moving target.** The GFM examples are the 49 extension examples
  in cmark-gfm's test suite. The tag filter and task lists have few
  examples, and github.com itself has moved on from the published spec.
- **Regression examples.** A regression example is kept only if cmark and
  commonmark.js agree on it at their current commits, which are later than
  their last releases, so a released engine, cmark included, can fail one
  for a reason the spec text does not yet state.
- **Short documents are short.** Five pieces cannot hold a link with a
  title, or a table with a body. A rule that counts pieces also leaves out
  what the examples use seldom: tag names such as `div` lose to `foo`, so
  hardly any HTML block of the kinds that depend on the name is reached.
  About two thirds of the documents are one plain paragraph.
- **Standing alone needs the others to agree.** A fault that two unrelated
  engines share is a split, and is left out. A family is what the projects
  say of themselves; engines can share code or ideas without saying so.
- **The family list can decide a whole column.** The more relatives an
  engine has, the fewer voters judge it, and the easier it is to stand
  alone. This weighs most in GFM, which has eight voters: five are in cmark's
  family, so three judge each of its members. One link in the list,
  micromark's to cmark-gfm, moves 160 GFM documents from the splits to the
  ones on which a family stands apart, all in the autolink alphabet.
- **The search for slow patterns is shallow.** A slow path that needs four
  different pieces, or a document that is not one pattern repeated, is not
  found. Neither is one that costs too little to show at 64 KiB: the search
  sees growth only where a render takes at least half a millisecond, so a
  fast engine can hide a slow path there that a slower one shows.
- **Output only.** Only HTML rendering is compared. Source positions,
  syntax trees, streaming, and extension APIs are out of scope.
- **The toolchain is not fully fixed.** Rust, Go, Node, Python, Ruby, Maven,
  and Composer are pinned to exact versions. GCC, the JDK, PHP, the .NET
  SDK, and Valgrind come from Ubuntu 24.04's packages and move with its
  updates. `results/versions.json` records what a run really used.

## Web Pages

Markdown-Bench has no page beyond this repository yet. When one is published,
it is listed here, and it is brought up to date with every change it
describes.

## License

The battery's own work (the harnesses, the tools, the tests, and the
documents in this repository) is licensed under either of

- the Apache License, Version 2.0 (`LICENSE-APACHE`), or
- the MIT license (`LICENSE-MIT`)

at your option. `THIRD-PARTY.md` gives the origin and license of everything
that is not the battery's own work: the code derived from other projects,
the test inputs, and the engines.
