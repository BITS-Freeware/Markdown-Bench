"""Fetch every third-party file that no package manager pins for the battery.

tools/sources.json names each file: the project's own repository at a full
commit (served by raw.githubusercontent.com) or the project's own release
asset, with a SHA-256. A file whose digest does not match stops the run.
Files land in DIR (default dl/); the entries that carry "to" are then staged
where the battery reads them (inputs/spec, inputs/prose, engines/pandoc).

  python3 tools/fetch_sources.py [--dir DIR] [--only NAME ...]
  python3 tools/fetch_sources.py --update   # after moving a pin: record the
                                            # new digests, then review the diff
"""
import argparse
import concurrent.futures
import hashlib
import json
import pathlib
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = pathlib.Path(__file__).with_name("sources.json")
AGENT = {"User-Agent": "markdown-benchmark-sources/1.0"}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def download(url):
    error = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=120) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            error = e
            if isinstance(e, urllib.error.HTTPError) and e.code in (403, 404):
                break
            time.sleep(2 ** attempt)
    raise SystemExit(f"cannot fetch {url}: {error}")


def cached(path, url, digest, update):
    """The bytes of URL, kept at PATH. Returns (bytes, digest found)."""
    if path.exists() and not update and sha256(path.read_bytes()) == digest:
        return path.read_bytes(), digest
    data = download(url)
    found = sha256(data)
    if not update and found != digest:
        raise SystemExit(f"checksum mismatch for {url}\n  expected {digest}\n  found    {found}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data, found


def stage(data, to, mode=None):
    target = ROOT / to
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    if mode:
        target.chmod(mode)


def fetch_repository(group, directory, update):
    base = group["repository"].replace("https://github.com/", "https://raw.githubusercontent.com/")

    def one(entry):
        url = f"{base}/{group['commit']}/{entry['path']}"
        data, found = cached(directory / group["name"] / entry["path"], url, entry["sha256"], update)
        entry["sha256"] = found
        if "to" in entry:
            stage(data, entry["to"])

    # Clear the staged directories first, so a file dropped from the manifest
    # does not stay behind as an input.
    for parent in {(ROOT / e["to"]).parent for e in group["files"] if "to" in e and "/prose/" in e["to"]}:
        shutil.rmtree(parent, ignore_errors=True)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        list(pool.map(one, group["files"]))
    print(f"{group['name']}: {len(group['files'])} files at {group.get('release') or group['commit'][:12]}")


def fetch_download(item, directory, update):
    archive = directory / item["url"].rsplit("/", 1)[1]
    _, found = cached(archive, item["url"], item["sha256"], update)
    item["sha256"] = found
    with tarfile.open(archive) as tar:
        data = tar.extractfile(item["member"]).read()
    if update:
        item["member_sha256"] = sha256(data)
    elif sha256(data) != item["member_sha256"]:
        raise SystemExit(f"checksum mismatch for {item['member']} in {archive.name}")
    stage(data, item["to"], 0o755)
    print(f"{item['name']}: release {item['release']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", default=str(ROOT / "dl"))
    ap.add_argument("--only", nargs="*", help="names from sources.json (default: all)")
    ap.add_argument("--update", action="store_true", help="record the digests found instead of checking them")
    args = ap.parse_args()
    manifest = json.loads(MANIFEST.read_text())
    directory = pathlib.Path(args.dir)
    names = {g["name"] for g in manifest["repositories"]} | {d["name"] for d in manifest["downloads"]}
    unknown = set(args.only or ()) - names
    if unknown:
        sys.exit(f"not in sources.json: {', '.join(sorted(unknown))}")
    for group in manifest["repositories"]:
        if not args.only or group["name"] in args.only:
            fetch_repository(group, directory, args.update)
    for item in manifest["downloads"]:
        if not args.only or item["name"] in args.only:
            fetch_download(item, directory, args.update)
    if args.update:
        MANIFEST.write_text(json.dumps(manifest, indent=1) + "\n")
        print("sources.json rewritten: review the diff before using it")


if __name__ == "__main__":
    main()
