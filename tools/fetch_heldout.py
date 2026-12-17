"""Fetch the held-out documents: READMEs and changelogs of widely used
crates.io packages.

  python3 tools/fetch_heldout.py OUT            fetch the pinned documents
  python3 tools/fetch_heldout.py OUT --refresh  choose new documents and pin them

They are held out in this sense: no engine's settings were chosen on them
(the settings rule in the README reads only the READMEs of fetch_real.py),
and they are never timed, so nothing in the battery was fitted to them. They
come from a third ecosystem, and the changelogs are a second kind of
document: long, flat lists with many reference links.

The pinned set is tools/heldout-manifest.json: for every document its crate,
version, path inside the published crate file, and SHA-256. A published
crate file never changes, so fetching again gives the same bytes. The
documents are not part of the battery's source: each is its own project's
work under that project's license, and is test input only.

--refresh walks the most downloaded crates at their newest stable version
and keeps the first 400 distinct READMEs and the first 200 distinct
changelogs of at least 800 bytes and at most 1 MiB.
"""
import concurrent.futures as cf
import hashlib
import io
import json
import pathlib
import sys
import tarfile
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "tools" / "heldout-manifest.json"
AGENT = {"User-Agent": "markdown-benchmark-corpus/1.0"}
API = "https://crates.io/api/v1/crates?sort=downloads&per_page=100&page={page}"
CRATE = "https://static.crates.io/crates/{name}/{name}-{version}.crate"
KINDS = {"readme": ("README.md", "readme.md", "Readme.md"), "changelog": ("CHANGELOG.md", "CHANGES.md", "RELEASES.md")}
LIMITS = {"readme": 400, "changelog": 200}
MIN_BYTES, MAX_BYTES = 800, 1 << 20
PAGES = 12


def get(url, timeout=60):
    req = urllib.request.Request(url, headers=AGENT)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404) or attempt == 2:
                raise
        except OSError:
            if attempt == 2:
                raise
        time.sleep(1 + attempt)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def members(name, version):
    """The top-level files of one published crate, by name."""
    data = get(CRATE.format(name=name, version=version))
    found = {}
    prefix = f"{name}-{version}/"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar:
            rest = m.name[len(prefix):] if m.name.startswith(prefix) else ""
            if m.isfile() and rest and "/" not in rest and m.size <= MAX_BYTES:
                found[rest] = tar.extractfile(m).read().decode("utf-8", "replace")
    return found


def pinned(group):
    """The texts of the manifest rows of one crate, None where one no
    longer matches."""
    try:
        files = members(group[0]["crate"], group[0]["version"])
    except Exception:
        return [None] * len(group)
    return [files.get(row["path"]) if sha(files.get(row["path"], "")) == row["sha256"] else None for row in group]


def write(out, rows, texts):
    for kind in KINDS:
        (out / kind).mkdir(parents=True, exist_ok=True)
        for old in (out / kind).glob("*.md"):
            old.unlink()
    for row, text in zip(rows, texts, strict=True):
        (out / row["file"]).write_text(text, encoding="utf-8")


def fetch_pinned(out):
    rows = json.loads(MANIFEST.read_text())
    groups = {}
    for row in rows:
        groups.setdefault((row["crate"], row["version"]), []).append(row)
    with cf.ThreadPoolExecutor(8) as pool:
        texts = dict(zip(groups, pool.map(pinned, groups.values()), strict=True))
    kept, missing = [], []
    for key, group in groups.items():
        for row, text in zip(group, texts[key], strict=True):
            (missing.append(row["file"]) if text is None else kept.append((row, text)))
    write(out, [r for r, _ in kept], [t for _, t in kept])
    print(f"{len(kept)} of {len(rows)} held-out documents fetched and verified")
    if missing:
        print("no longer available with the recorded content:", missing)


def candidates(crate):
    """The manifest rows one crate offers, with their texts."""
    name, version = crate
    try:
        files = members(name, version)
    except Exception:
        return []
    rows = []
    for kind, names in KINDS.items():
        for path in names:
            text = files.get(path, "")
            if MIN_BYTES <= len(text.encode("utf-8")) <= MAX_BYTES:
                rows.append(({"file": f"{kind}/{name}.md", "crate": name, "version": version, "path": path,
                              "sha256": sha(text)}, text))
                break
    return rows


def refresh(out):
    crates = []
    for page in range(1, PAGES + 1):
        for c in json.loads(get(API.format(page=page)))["crates"]:
            version = c.get("max_stable_version")
            if version:
                crates.append((c["name"], version))
        time.sleep(1)  # the registry asks crawlers for at most one request a second
    counts, seen, kept = dict.fromkeys(KINDS, 0), set(), []
    with cf.ThreadPoolExecutor(8) as pool:
        for rows in pool.map(candidates, crates):
            for row, text in rows:
                kind = row["file"].split("/")[0]
                # The crates of one workspace often ship one shared file.
                if row["sha256"] in seen or counts[kind] >= LIMITS[kind]:
                    continue
                seen.add(row["sha256"])
                counts[kind] += 1
                kept.append((row, text))
    kept.sort(key=lambda r: r[0]["file"])
    write(out, [r for r, _ in kept], [t for _, t in kept])
    MANIFEST.write_text(json.dumps([row for row, _ in kept], indent=0) + "\n")
    print(counts, "from", len(crates), "crates; new manifest written to", MANIFEST.name)


if __name__ == "__main__":
    target = pathlib.Path(sys.argv[1])
    (refresh if "--refresh" in sys.argv else fetch_pinned)(target)
