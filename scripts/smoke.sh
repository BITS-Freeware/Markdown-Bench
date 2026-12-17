#!/bin/sh
# An end-to-end check on a machine with the whole toolchain: fetch the
# pinned sources and documents, build every engine, prepare the inputs, run
# the conformance phase, and write the report. About ten minutes. It does
# not time anything, so it can share the machine.
set -eu
cd "$(dirname "$0")/.."
python3 -I tools/check_env.py
python3 -I tools/fetch_sources.py
python3 -I tools/fetch_real.py inputs/real
python3 -I tools/fetch_heldout.py inputs/heldout
sh engines/setup.sh
python3 -I tools/prepare.py
python3 -I tools/versions.py >/dev/null
python3 -I tools/battery.py conformance
python3 -I tools/analyze.py
python3 -I tools/export.py
python3 -I tools/report.py
echo "smoke run finished: see results/REPORT.md"
