"""Record what was measured: each engine's version as its package manager
resolved it, and each toolchain's version. Writes results/versions.json."""
import json
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENG = ROOT / "engines"


def sh(*argv, cwd=None):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, cwd=cwd, timeout=60)
        return (p.stdout + p.stderr).strip()
    except Exception as e:  # a missing toolchain is recorded, not fatal
        return f"unavailable ({e.__class__.__name__})"


def first(pattern, text, default=None):
    m = re.search(pattern, text, re.M | re.S)
    return m.group(1) if m else default


def cargo(name):
    lock = (ENG / "rust/Cargo.lock").read_text()
    return first(r'name = "%s"\nversion = "([^"]+)"' % re.escape(name), lock)


def git_rev(path):
    if not path.exists():
        return None
    rev = sh("git", "rev-parse", "--short", "HEAD", cwd=str(path))
    ver = first(r'^version = "([^"]+)"', (path / "Cargo.toml").read_text()) if (path / "Cargo.toml").exists() else None
    return f"{ver or ''} @ {rev}".strip()


def system():
    """The distribution and the kernel's major and minor version: enough to
    place a result, without naming one machine's exact build."""
    release = pathlib.Path("/etc/os-release")
    name = first(r'^PRETTY_NAME="([^"]+)"', release.read_text()) if release.exists() else None
    kernel = first(r"^(\S+ \d+\.\d+)", sh("uname", "-sr"))
    return ", ".join(x for x in (name, kernel) if x)


def main():
    e = {}
    e["pulldown-cmark"], e["comrak"], e["markdown-rs"] = cargo("pulldown-cmark"), cargo("comrak"), cargo("markdown")
    e["pulldown-cmark-simd"] = e["pulldown-cmark"]
    cur, base = git_rev(ENG / "zmark-src/current"), git_rev(ENG / "zmark-src/baseline")
    for k in ("zmark", "zmark-session", "zmark-wasm", "zmark-wasm-html"):
        e[k] = cur
    for k in ("zmark-baseline", "zmark-wasm-baseline"):
        e[k] = base
    build = (ENG / "c/build.sh").read_text()
    sources = json.loads((ROOT / "tools" / "sources.json").read_text())
    for group in sources["repositories"]:
        if group["name"] in ("cmark", "cmark-gfm", "md4c"):
            e[group["name"]] = group["release"]
    e["goldmark"] = first(r"goldmark (v[\d.]+)", (ENG / "go/go.mod").read_text())
    lock = json.loads((ENG / "js/package-lock.json").read_text())["packages"]
    for k, pkg in (("marked", "marked"), ("markdown-it", "markdown-it"), ("micromark", "micromark"),
                   ("commonmark.js", "commonmark")):
        e[k] = lock[f"node_modules/{pkg}"]["version"]
    e["micromark"] += f" (+ micromark-extension-gfm {lock['node_modules/micromark-extension-gfm']['version']})"
    e["markdig"] = first(r'Include="Markdig" Version="([^"]+)"', (ENG / "dotnet/mdbench.csproj").read_text())
    pom = (ENG / "java/pom.xml").read_text()
    e["commonmark-java"] = first(r"<cm>([^<]+)</cm>", pom)
    e["flexmark-java"] = first(r"flexmark-all</artifactId><version>([^<]+)<", pom)
    comp = json.loads((ENG / "php/composer.lock").read_text())["packages"]
    e["league-commonmark"] = next(p["version"] for p in comp if p["name"] == "league/commonmark")
    freeze = sh(str(ENG / "py/venv/bin/pip"), "freeze")
    pip = dict(line.split("==") for line in freeze.splitlines() if "==" in line)
    e["markdown-it-py"] = (f"{pip.get('markdown-it-py')} (+ linkify-it-py {pip.get('linkify-it-py')}, "
                           f"mdit-py-plugins {pip.get('mdit-py-plugins')})")
    e["mistune"], e["python-markdown"] = pip.get("mistune"), pip.get("Markdown")
    gems = {p.name.rsplit("-", 1)[0]: p.name.rsplit("-", 1)[1] for p in (ENG / "ruby/gems/gems").glob("*-*")}
    e["kramdown"] = f"{gems.get('kramdown')} (+ kramdown-parser-gfm {gems.get('kramdown-parser-gfm')})"
    e["redcarpet"] = gems.get("redcarpet")
    e["pandoc"] = first(r"pandoc ([\d.]+)", sh(str(ENG / "pandoc/pandoc"), "--version"))

    node = sh("node", "--version")
    r = {
        "Rust": sh("rustc", "--version") + ", release profile with fat LTO and one codegen unit",
        "C": sh("gcc", "--version").splitlines()[0] + ", " + (first(r'^F="([^"]+)"', build) or ""),
        "Go": sh("go", "version"),
        "JavaScript": "Node " + node, "Rust→wasm (Node)": "Node " + node,
        "C#": ".NET " + sh("dotnet", "--version"),
        "Java": sh("java", "-version").splitlines()[-1] if sh("java", "-version") else None,
        "PHP": sh("php", "--version").splitlines()[0] + ", opcache tracing JIT",
        "Python": sh(str(ENG / "py/venv/bin/python"), "--version"),
        "Ruby": sh("ruby", "--version") + " (no YJIT)",
        "Haskell": "pandoc's released static binary",
    }
    machine = {"cpu": first(r"model name\s*:\s*(.+?)$", pathlib.Path("/proc/cpuinfo").read_text()),
               "cpus": len(re.findall(r"^processor", pathlib.Path("/proc/cpuinfo").read_text(), re.M)),
               "system": system(),
               "memory_gib": round(int(first(r"MemTotal:\s+(\d+)", pathlib.Path("/proc/meminfo").read_text())) / 1048576, 1)}
    out = ROOT / "results" / "versions.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"engines": e, "runtimes": r, "machine": machine}, indent=1))
    print(json.dumps({"engines": e, "runtimes": r, "machine": machine}, indent=1))


if __name__ == "__main__":
    main()
