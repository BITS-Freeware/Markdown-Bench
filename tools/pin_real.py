"""Find the package version each README in inputs/real came from, so the
corpus can be fetched again exactly. Writes tools/real-manifest.json: one
row per README with its registry, package, version, path, and SHA-256.

A README is matched by hash against the package's latest version and then
against earlier ones, newest first. One that matches no version tried is
listed with version null.

  python3 tools/pin_real.py [--back N] [--unpinned]

--back N tries N earlier versions (default 15); --unpinned only retries the
rows of an existing manifest that have no version.
"""
import concurrent.futures as cf
import hashlib
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
REAL = ROOT / "inputs" / "real"
UA = {"User-Agent": "markdown-benchmark-corpus/1.0"}
NAMES = ("README.md", "readme.md", "Readme.md", "README.markdown")
BACK = int(sys.argv[sys.argv.index("--back") + 1]) if "--back" in sys.argv else 15


def get(url, accept=None, timeout=40):
    req = urllib.request.Request(url, headers={**UA, **({"Accept": accept} if accept else {})})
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


def pypi(stem, want):
    try:
        d = json.loads(get(f"https://pypi.org/pypi/{stem}/json"))
    except Exception:
        return None
    if sha(d["info"].get("description") or "") == want:
        return {"package": d["info"]["name"], "version": d["info"]["version"]}
    when = lambda files: max((f["upload_time_iso_8601"] for f in files), default="")
    older = sorted(d["releases"], key=lambda v: when(d["releases"][v]), reverse=True)
    for v in older[:BACK]:
        try:
            info = json.loads(get(f"https://pypi.org/pypi/{stem}/{v}/json"))["info"]
        except Exception:
            continue
        if sha(info.get("description") or "") == want:
            return {"package": info["name"], "version": v}
    return {"package": d["info"]["name"], "version": None}


def npm_names(stem):
    """The file name replaced '@' and '/' with '_': try each reading."""
    if not stem.startswith("_"):
        return [stem]
    rest = stem[1:]
    return [f"@{rest[:i]}/{rest[i + 1:]}" for i, ch in enumerate(rest) if ch == "_"]


def npm(stem, want):
    for pkg in npm_names(stem):
        try:
            d = json.loads(get("https://registry.npmjs.org/" + urllib.parse.quote(pkg, safe="@"),
                               accept="application/vnd.npm.install-v1+json"))
        except Exception:
            continue
        latest = d.get("dist-tags", {}).get("latest")
        versions = list(d.get("versions", {}))
        order = ([latest] if latest else []) + [v for v in reversed(versions) if v != latest][:BACK]
        for v in order:
            for name in NAMES:
                try:
                    body = get(f"https://cdn.jsdelivr.net/npm/{pkg}@{v}/{name}").decode("utf-8", "replace")
                except Exception:
                    continue
                if sha(body) == want:
                    return {"package": pkg, "version": v, "path": name}
                break  # this version has a README, and it is a different one
        return {"package": pkg, "version": None}
    return None


def one(line):
    want, rel = line.split("  ", 1)
    registry, fname = rel.split("/", 1)
    stem = fname[:-3]
    found = (pypi if registry == "pypi" else npm)(stem, want) or {"package": None, "version": None}
    return {"file": rel, "registry": registry, **found, "sha256": want}


def main():
    lines = [x for x in (REAL / "MANIFEST.sha256").read_text().split("\n") if x]
    out = ROOT / "tools" / "real-manifest.json"
    known = {}
    if "--unpinned" in sys.argv and out.exists():
        known = {r["file"]: r for r in json.loads(out.read_text()) if r["version"]}
    with cf.ThreadPoolExecutor(10) as ex:
        rows = list(ex.map(lambda line: known.get(line.split("  ", 1)[1]) or one(line), lines))
    out.write_text(json.dumps(rows, indent=0) + "\n")
    pinned = sum(1 for r in rows if r["version"])
    print(f"{pinned} of {len(rows)} READMEs pinned to a version; not pinned:",
          [r["file"] for r in rows if not r["version"]][:40])


main()
