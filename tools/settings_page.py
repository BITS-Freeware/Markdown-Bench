"""Write docs/settings.md: how each engine is configured, from the SETTINGS
table in tools/battery.py, so the page a maintainer reviews is the table
the harnesses are described by.

  python3 tools/settings_page.py           write the page
  python3 tools/settings_page.py --check   fail if the page is out of date
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from battery import ENGINES, SETTINGS  # noqa: E402

PAGE = ROOT / "docs" / "settings.md"
HARNESS = {"Rust": "engines/rust/src/main.rs", "C": "engines/c/harness.c", "Go": "engines/go/main.go",
           "JavaScript": "engines/js/harness.mjs", "Rust→wasm (Node)": "engines/js/harness.mjs",
           "Python": "engines/py/harness.py", "Ruby": "engines/ruby/harness.rb", "PHP": "engines/php/harness.php",
           "Java": "engines/java/src/Harness.java", "C#": "engines/dotnet/Program.cs",
           "Haskell": "engines/pandoc/harness.py"}


def build():
    out = ["# Engine Settings", "",
           "<!-- Written by tools/settings_page.py from tools/battery.py. Edit the table there. -->", "",
           "Every engine runs with its documented defaults for CommonMark, and for GFM with the",
           "documented options that bring it closest to the GFM spec. Raw HTML and every URL scheme",
           "pass through wherever the engine has a switch for that, because the spec's examples",
           "assume it. An option that departs from an engine's default is used only if it does not",
           "lower that engine's agreement on the 800 READMEs.", "",
           "If a setting here is not how your engine should be run, please open an issue",
           "(see `CONTRIBUTING.md`).", ""]
    for engine, e in ENGINES.items():
        setting = SETTINGS.get(engine) or {}
        out += [f"## {engine}", "",
                f"- Language: {e['lang']}" + (f" (a variant of `{e['of']}`)" if e["of"] else ""),
                f"- Harness: `{HARNESS[e['lang']]}`",
                f"- CommonMark: {setting.get('commonmark', 'not recorded')}"]
        if "gfm" in e["flavors"]:
            out.append(f"- GFM: {setting.get('gfm', 'not recorded')}")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    text = build()
    if "--check" in sys.argv:
        if not PAGE.exists() or PAGE.read_text(encoding="utf-8") != text:
            sys.exit("docs/settings.md is out of date: run python3 tools/settings_page.py")
    else:
        PAGE.parent.mkdir(exist_ok=True)
        PAGE.write_text(text, encoding="utf-8")
        print("wrote", PAGE.relative_to(ROOT))
