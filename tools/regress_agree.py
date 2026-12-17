"""Find the regression examples both reference implementations agree on.

cmark's and commonmark.js's regression files record how each behaves at its
latest commit, which is later than either's last release, and the two do not
agree on every example. An example is kept for the battery's regress-cm set
only when both implementations, built at the commit their file came from,
give the expected HTML. The kept examples are listed in
tools/regress-agreed.json (source file and line), which prepare.py reads.

  python3 tools/regress_agree.py PATH/TO/cmark PATH/TO/commonmark.js-checkout
"""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from prepare import examples  # noqa: E402
from battery import norm  # noqa: E402

JS = """
import {Parser, HtmlRenderer} from '%s/lib/index.js';
import fs from 'node:fs';
const items = JSON.parse(fs.readFileSync(0, 'utf8'));
const reader = new Parser(), writer = new HtmlRenderer();
console.log(JSON.stringify(items.map((t) => writer.render(reader.parse(t)))));
"""


def main():
    cmark, cmjs = sys.argv[1], sys.argv[2]
    keep, dropped = [], []
    for name in ("cmark-regression.txt", "commonmarkjs-regression.txt"):
        items = [e for e in examples(ROOT / "inputs" / "spec" / name) if not e["tags"]]
        a = [subprocess.run([cmark, "--unsafe"], input=e["markdown"].encode(), capture_output=True).stdout.decode("utf-8", "replace")
             for e in items]
        b = json.loads(subprocess.run(["node", "--input-type=module", "-e", JS % pathlib.Path(cmjs).resolve()],
                                      input=json.dumps([e["markdown"] for e in items]).encode(),
                                      capture_output=True, check=True).stdout)
        for e, x, y in zip(items, a, b, strict=True):
            want = norm(e["html"])
            ok = norm(x) == want and norm(y) == want
            (keep if ok else dropped).append({"source": name, "line": e["line"],
                                              "cmark": norm(x) == want, "commonmark.js": norm(y) == want})
    out = ROOT / "tools" / "regress-agreed.json"
    out.write_text(json.dumps({"kept": [{"source": k["source"], "line": k["line"]} for k in keep],
                               "dropped": dropped}, indent=1))
    print(f"kept {len(keep)}, dropped {len(dropped)}: {dropped}")


if __name__ == "__main__":
    main()
