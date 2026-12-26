#!/bin/sh
# The checks every change must pass. Continuous integration runs exactly
# this script, so a change that passes here passes there.
#
# Needs python3, ruff, shellcheck, GNU time at /usr/bin/time, and a git
# checkout (the writing check reads the list of tracked files). It builds no
# engine and fetches nothing: the tests run the tools against a small engine
# written for them.
set -eu
cd "$(dirname "$0")/.."
echo "=== ruff"
ruff check tools tests engines
echo "=== shellcheck"
shellcheck run_all.sh engines/setup.sh engines/c/build.sh scripts/*.sh
echo "=== manifests"
python3 -I tests/check_manifests.py
echo "=== tests"
python3 -I -m unittest discover -s tests -v
echo "=== generated pages"
python3 -I tools/settings_page.py --check
echo "=== writing"
python3 -I .github/scripts/check_serial_comma.py
echo "all checks passed"
