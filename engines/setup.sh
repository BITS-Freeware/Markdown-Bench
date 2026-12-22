#!/bin/sh
# Builds every harness. Run tools/fetch_sources.py first.
#
# Needs on PATH: git, cargo, gcc, go, node and npm, python3 with venv, ruby
# with its headers and gem, php (with opcache) and composer, a JDK and mvn,
# the .NET SDK, GNU time at /usr/bin/time, and valgrind for the instruction
# counts. toolchain.json names the versions the published results used, and
# tools/check_env.py compares what is installed against it.
#
# Every engine is pinned. Most are pinned to a released version by a
# lockfile here (Cargo.lock, go.sum, package-lock.json, composer.lock), by
# an exact version in this script, or in requirements.txt, pom.xml, and
# mdbench.csproj; the C engines and pandoc by tools/sources.json.
#
# zMark has no 1.0 release yet, so it is pinned to a commit on the main
# branch of its public repository instead, fetched here. Its wasm modules
# are the ones checked in at that commit (crates/zmark-wasm/pkg).
#
# To measure a change to zMark instead (see the README, Measuring a Change):
#   ZMARK_SRC       a zMark checkout to measure in place of the pinned commit
#   ZMARK_BASELINE  a second checkout, measured beside it as zmark-baseline
set -eu
cd "$(dirname "$0")"
HERE=$(pwd)
DL=${DL:-$HERE/../dl}
ZMARK_REPO=${ZMARK_REPO:-https://github.com/BITS-Freeware/zMark}
ZMARK_REV=46a90626d6507985f64aa31e289662abf98dc3e3

step() { echo "=== $*"; }

mkdir -p zmark-src
if [ -n "${ZMARK_SRC:-}" ]; then
  rm -rf zmark-src/current
  ln -sfn "$ZMARK_SRC" zmark-src/current
else
  step "zMark at $ZMARK_REV"
  [ -L zmark-src/current ] && rm zmark-src/current
  [ -d zmark-src/current/.git ] || git init --quiet zmark-src/current
  if [ "$(git -C zmark-src/current rev-parse --verify --quiet HEAD || true)" != "$ZMARK_REV" ]; then
    git -C zmark-src/current fetch --quiet --depth 1 "$ZMARK_REPO" "$ZMARK_REV"
    git -C zmark-src/current checkout --quiet --detach FETCH_HEAD
  fi
  [ "$(git -C zmark-src/current rev-parse HEAD)" = "$ZMARK_REV" ]
fi
rm -rf zmark-src/baseline
[ -z "${ZMARK_BASELINE:-}" ] || ln -sfn "$ZMARK_BASELINE" zmark-src/baseline

step "Rust: zmark, pulldown-cmark, comrak, markdown-rs (release, fat LTO, one codegen unit)"
(cd rust && cargo build --release --locked)
step "Rust: pulldown-cmark with its simd feature"
(cd rust-simd && cargo build --release --locked)
if [ -e zmark-src/baseline ]; then
  # The zmark entry calls zmark_core::to_html. A second checkout from before
  # that call renders with parse and render instead, as the entry did then.
  if grep -Eq '^pub use .*\bto_html\b' zmark-src/baseline/crates/zmark-core/src/lib.rs; then
    step "Rust: zmark from the second checkout, through zmark_core::to_html"
    (cd rust-baseline && cargo build --release --locked --features to-html)
  else
    step "Rust: zmark from the second checkout, which has no zmark_core::to_html: parse and render"
    (cd rust-baseline && cargo build --release --locked)
  fi
fi

step "C: cmark, cmark-gfm, md4c (-O3 -flto)"
sh c/build.sh "$DL"

step "Go: goldmark"
# No version-control stamp: the binary must not vary with this repository's
# state, and a checkout owned by another user must still build.
(cd go && go build -buildvcs=false -o gobench .)

step "JavaScript: marked, markdown-it, micromark, commonmark.js"
(cd js && npm ci)

step "Python: markdown-it-py, mistune, Python-Markdown"
[ -d py/venv ] || python3 -m venv py/venv
py/venv/bin/pip install --quiet --require-virtualenv -r py/requirements.txt

step "Ruby: kramdown, redcarpet"
gem install --quiet --no-document --install-dir ruby/gems \
  kramdown:2.6.1 kramdown-parser-gfm:1.1.0 redcarpet:3.6.1

step "PHP: league/commonmark"
(cd php && composer install --no-interaction --quiet)

step "Java: commonmark-java, flexmark-java"
(cd java && mvn -q dependency:copy-dependencies -DoutputDirectory=lib \
  && mkdir -p classes && javac -cp 'lib/*' -d classes src/Harness.java)

step ".NET: Markdig"
(cd dotnet && dotnet publish -c Release -o out --nologo -v quiet)

step "pandoc"
[ -x pandoc/pandoc ] || { echo "engines/pandoc/pandoc is missing: run tools/fetch_sources.py" >&2; exit 1; }
pandoc/pandoc --version | head -1

echo "built. Next: python3 tools/prepare.py && ./run_all.sh"
