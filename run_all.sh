#!/bin/sh
# Runs every phase but one, in order. Arguments name engines (default: all built).
#
# Only the timing phase needs the machine to itself: it runs last, one engine
# at a time, three rounds in a different shuffled order each. Leave the
# machine alone while it runs. The worst-case phase runs two engines side by
# side, which is safe because it reports growth, not speed. The
# short-document phase does too: it reports no times at all.
#
# The phase for cost against length is not run here, because it takes longer
# than all the others together. Run it before or after, with the same builds:
#   python3 -I tools/battery.py scale
#
# A stopped timing phase continues with:
#   python3 -I tools/battery.py timing --resume
set -e
cd "$(dirname "$0")"
python3 -I tools/versions.py
for phase in conformance "short --jobs 2" "patho --jobs 2" memory startup instructions "timing --rounds 3"; do
  echo "=== $phase $(date -u +%H:%M:%S)"
  # shellcheck disable=SC2086  # a phase may carry its own options
  python3 -I tools/battery.py $phase "$@"
done
python3 -I tools/analyze.py
python3 -I tools/export.py
python3 -I tools/report.py
echo "=== done $(date -u +%H:%M:%S)"
