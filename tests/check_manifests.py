"""Check the pin files without fetching anything: every entry is complete,
every commit is a full hash, every digest is a SHA-256, and no path leaves
the directory it belongs in.

  python3 -I tests/check_manifests.py
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
problems = []


def check(ok, message):
    if not ok:
        problems.append(message)


def inside(path):
    return not path.startswith("/") and ".." not in pathlib.PurePosixPath(path).parts


sources = json.loads((ROOT / "tools" / "sources.json").read_text())
for group in sources["repositories"]:
    name = group["name"]
    check(group["repository"].startswith("https://github.com/"), f"{name}: repository")
    check(COMMIT.match(group["commit"]), f"{name}: commit is not a full hash")
    check(group.get("license"), f"{name}: no license")
    for entry in group["files"]:
        check(SHA256.match(entry["sha256"]), f"{name}: {entry['path']}: digest")
        check(inside(entry["path"]) and inside(entry.get("to", "x")), f"{name}: {entry['path']}: path")
for item in sources["downloads"]:
    check(item["url"].startswith("https://") and "/releases/download/" in item["url"], f"{item['name']}: url")
    check(SHA256.match(item["sha256"]) and SHA256.match(item["member_sha256"]), f"{item['name']}: digest")
    check(inside(item["to"]) and inside(item["member"]), f"{item['name']}: path")

for file, keys in (("real-manifest.json", ("file", "registry", "package", "version", "sha256")),
                   ("heldout-manifest.json", ("file", "crate", "version", "path", "sha256"))):
    rows = json.loads((ROOT / "tools" / file).read_text())
    check(len({r["file"] for r in rows}) == len(rows), f"{file}: a file is listed twice")
    for row in rows:
        # Two READMEs of the first corpus have no version on record (see the
        # README, Known Limits); no new row may join them.
        unpinned = file == "real-manifest.json" and row.get("file") in ("npm/browserify.md", "pypi/holidays.md")
        check(all(row.get(k) for k in keys if not (unpinned and k == "version")), f"{file}: {row.get('file')}: incomplete")
        check(SHA256.match(row.get("sha256", "")), f"{file}: {row.get('file')}: digest")
        check(inside(row.get("file", "/")), f"{file}: {row.get('file')}: path")

setup = (ROOT / "engines" / "setup.sh").read_text()
check(re.search(r"^ZMARK_REV=[0-9a-f]{40}$", setup, re.M), "engines/setup.sh: ZMARK_REV is not a full hash")

# Nothing published here carries an email address. Lockfiles are the usual
# way one gets in: composer.lock lists package authors with theirs, so after
# `composer update` remove the "email" keys again.
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[a-z]{2,}")
SKIP = {".git", "dl", "inputs", "results", "logs", "node_modules", "vendor", "venv", "gems", "target", "zmark-src",
        "bin", "obj", "out", "classes", "lib", "__pycache__", ".ruff_cache"}
for path in sorted(ROOT.rglob("*")):
    if not path.is_file() or SKIP & set(path.relative_to(ROOT).parts):
        continue
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        continue
    for address in EMAIL.findall(text):
        check(address.endswith(".example"), f"{path.relative_to(ROOT)}: email address {address}")

if problems:
    sys.exit("\n".join(problems))
print(f"{len(sources['repositories'])} repositories, {len(sources['downloads'])} downloads, "
      "and both document manifests are well formed")
