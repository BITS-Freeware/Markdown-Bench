"""Compare the installed toolchain with toolchain.json.

  python3 tools/check_env.py            report; fails only when a tool is missing
  python3 tools/check_env.py --strict   fail on any difference

A different version still runs the battery. The check is here because a
result is only comparable with the published ones when the toolchain is the
same, and because a missing tool is better found before a six-hour run.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
# tool: (command, pattern whose first group is the version)
PROBES = {
    "rustc": (["rustc", "--version"], r"rustc (\S+)"),
    "gcc": (["gcc", "-dumpfullversion"], r"(\S+)"),
    "go": (["go", "version"], r"go(\d\S+)"),
    "node": (["node", "--version"], r"v(\S+)"),
    "dotnet": (["dotnet", "--version"], r"(\S+)"),
    "java": (["java", "-version"], r'version "([^"]+)"'),
    "maven": (["mvn", "--version"], r"Apache Maven (\S+)"),
    "php": (["php", "--version"], r"PHP (\d[\d.]*)"),
    "composer": (["composer", "--version", "--no-interaction"], r"version (\d\S*)"),
    "python": (["python3", "--version"], r"Python (\S+)"),
    "ruby": (["ruby", "--version"], r"ruby (\d[\d.]*)"),
    "valgrind": (["valgrind", "--version"], r"valgrind-(\S+)"),
}
# Needed, with no version that matters to the results.
PRESENT = ("git", "npm", "gem", "javac", "/usr/bin/time")


def found(tool):
    command, pattern = PROBES[tool]
    if not shutil.which(command[0]):
        return None
    try:
        p = subprocess.run(command, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(pattern, p.stdout + p.stderr)
    return m.group(1) if m else None


def compare(expected, installed):
    """Rows of (tool, expected, found, state): same, differs, or missing."""
    rows = []
    for tool, want in expected.items():
        have = installed.get(tool)
        rows.append((tool, want, have, "missing" if have is None else "same" if have == want else "differs"))
    return rows


def main(argv):
    expected = json.loads((ROOT / "toolchain.json").read_text())["tools"]
    rows = compare(expected, {tool: found(tool) for tool in expected})
    for tool in PRESENT:
        rows.append((tool, "any", "present" if shutil.which(tool) else None,
                     "same" if shutil.which(tool) else "missing"))
    width = max(len(r[0]) for r in rows)
    for tool, want, have, state in rows:
        print(f"{tool:{width}}  expected {want:10}  found {have or '-':12}  {'' if state == 'same' else state}")
    missing = [r[0] for r in rows if r[3] == "missing"]
    differs = [r[0] for r in rows if r[3] == "differs"]
    if missing:
        print(f"missing: {', '.join(missing)}")
    if differs:
        print(f"not the versions of the published results: {', '.join(differs)}")
    return 1 if missing or (differs and "--strict" in argv) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
