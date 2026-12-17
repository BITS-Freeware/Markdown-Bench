"""Fetch the real-document corpus: READMEs of widely used PyPI projects
(descriptions marked text/markdown) and npm packages.

  python3 tools/fetch_real.py OUT            fetch the pinned corpus
  python3 tools/fetch_real.py OUT --refresh  choose a new corpus and pin it

The pinned corpus is tools/real-manifest.json: for every README its
registry, package, version, and SHA-256. Fetching it again gives the same
bytes, and a README that no longer matches its hash is reported and left
out. The READMEs themselves are not part of the battery's source: each is
its own project's work under that project's license, and is test input only.

--refresh takes the 400 most downloaded PyPI projects with a Markdown
description of at least 800 bytes and 400 npm packages from the registry's
most popular results for eight keywords, at their latest versions, and
writes a new manifest. Results from a refreshed corpus are not comparable
with earlier ones.
"""
import concurrent.futures as cf
import hashlib
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "tools" / "real-manifest.json"
UA = {"User-Agent": "markdown-benchmark-corpus/1.0"}
TOP_PYPI = "https://hugovk.github.io/top-pypi-packages/top-pypi-packages.min.json"
NAMES = ("README.md", "readme.md", "Readme.md", "README.markdown")
KEYWORDS = ("javascript", "typescript", "react", "node", "cli", "css", "test", "http")
MIN_BYTES = 800


def get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404 or attempt == 2:
                raise
        except OSError:
            if attempt == 2:
                raise
        time.sleep(1 + attempt)


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def safe(name):
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def npm_url(pkg, version, path):
    at = f"@{version}" if version else ""
    return f"https://cdn.jsdelivr.net/npm/{pkg}{at}/{path}"


def pinned(row):
    """The text of one manifest row, or None."""
    try:
        if row["registry"] == "pypi":
            at = f"/{row['version']}" if row["version"] else ""
            text = json.loads(get(f"https://pypi.org/pypi/{row['package']}{at}/json"))["info"]["description"] or ""
        else:
            text = get(npm_url(row["package"], row["version"], row.get("path", "README.md"))).decode("utf-8", "replace")
    except Exception:
        return None
    return text if sha(text) == row["sha256"] else None


def fetch_pinned(out):
    rows = json.loads(MANIFEST.read_text())
    with cf.ThreadPoolExecutor(12) as ex:
        texts = list(ex.map(pinned, rows))
    lines, missing = [], []
    for row, text in zip(rows, texts, strict=True):
        if text is None:
            missing.append(row["file"])
            continue
        p = out / row["file"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        lines.append(f"{row['sha256']}  {row['file']}")
    (out / "MANIFEST.sha256").write_text("\n".join(lines) + "\n")
    print(f"{len(lines)} of {len(rows)} READMEs fetched and verified")
    if missing:
        print("no longer available with the recorded content:", missing)


def latest_pypi(project):
    try:
        info = json.loads(get(f"https://pypi.org/pypi/{project}/json"))["info"]
    except Exception:
        return None
    text = info.get("description") or ""
    if "markdown" not in (info.get("description_content_type") or "").lower() or len(text.encode()) < MIN_BYTES:
        return None
    return {"file": f"pypi/{safe(project)}.md", "registry": "pypi", "package": info["name"],
            "version": info["version"], "sha256": sha(text)}, text


def latest_npm(pkg):
    try:
        version = json.loads(get("https://registry.npmjs.org/" + urllib.parse.quote(pkg, safe="@") + "/latest"))["version"]
    except Exception:
        return None
    for name in NAMES:
        try:
            text = get(npm_url(pkg, version, name)).decode("utf-8", "replace")
        except Exception:
            continue
        if len(text.encode()) >= MIN_BYTES:
            return {"file": f"npm/{safe(pkg)}.md", "registry": "npm", "package": pkg, "version": version,
                    "path": name, "sha256": sha(text)}, text
    return None


def refresh(out, each=400):
    projects = [r["project"] for r in json.loads(get(TOP_PYPI))["rows"][:1500]]
    pkgs = []
    for word in KEYWORDS:
        for start in (0, 250):
            d = json.loads(get(f"https://registry.npmjs.org/-/v1/search?text=keywords:{word}&popularity=1.0"
                               f"&quality=0.0&maintenance=0.0&size=250&from={start}"))
            pkgs += [o["package"]["name"] for o in d["objects"]]
    pkgs = list(dict.fromkeys(pkgs))
    kept = []
    with cf.ThreadPoolExecutor(12) as ex:
        kept += [r for r in ex.map(latest_pypi, projects) if r][:each]
        seen, n = set(), 0
        for r in ex.map(latest_npm, pkgs):
            # Packages of one monorepo often ship one shared README.
            if r and r[0]["sha256"] not in seen and n < each:
                seen.add(r[0]["sha256"])
                kept.append(r)
                n += 1
    kept.sort(key=lambda r: r[0]["file"])
    for row, text in kept:
        p = out / row["file"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    MANIFEST.write_text(json.dumps([row for row, _ in kept], indent=0) + "\n")
    (out / "MANIFEST.sha256").write_text("".join(f"{row['sha256']}  {row['file']}\n" for row, _ in kept))
    print(len(kept), "READMEs; new manifest written to", MANIFEST)


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1])
    (refresh if "--refresh" in sys.argv else fetch_pinned)(out)
