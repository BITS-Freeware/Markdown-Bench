"""pandoc (commonmark-hs reader) for the battery. pandoc has no library API
outside Haskell, and the static 3.9 binary's `pandoc server` mode aborts
(non-threaded runtime), so the harness runs the CLI once per render and
subtracts the median run time of an empty document. Small documents are
dominated by that subtraction; read pandoc's small-document numbers as
rough. Same protocol as every harness."""
import subprocess
import sys
import time

HERE = __file__.rsplit("/", 1)[0]


def main():
    engine, flavor, mode, *rest = sys.argv[1:]
    assert engine == "pandoc"
    # GFM as the GFM spec defines it: pandoc's own `gfm` format adds emoji,
    # footnotes, math, alerts, and heading ids, which no other harness enables.
    # Tabs are kept, soft breaks are kept, and code is not syntax-highlighted
    # (pandoc's defaults expand tabs, rewrap, and highlight).
    reader = {"commonmark": "commonmark",
              "gfm": "commonmark+pipe_tables+strikeout+autolink_bare_uris+task_lists"}[flavor]
    cmd = [f"{HERE}/pandoc", "-f", reader, "-t", "html", "--preserve-tabs", "--wrap=preserve",
           "--syntax-highlighting=none"]

    def render(text):
        return subprocess.run(cmd, input=text.encode("utf-8"), capture_output=True, check=True).stdout.decode("utf-8")

    def read(p):
        with open(p, "rb") as f:
            return f.read().decode("utf-8", "replace")

    def lst(p):
        return [x for x in read(p).split("\n") if x]

    now = time.perf_counter_ns
    sink = 0
    if mode == "convert":
        for i, p in enumerate(lst(rest[0])):
            with open(f"{rest[1]}/{i}.html", "w", encoding="utf-8") as f:
                f.write(render(read(p)))
    elif mode == "time":
        warm, sample, samples = int(rest[1]) * 10**6, int(rest[2]) * 10**6, int(rest[3])

        def measure(text):
            nonlocal sink
            t0, n = now(), 0
            while n < 2 or now() - t0 < warm:
                sink += len(render(text))
                n += 1
            iters = max(sample // max((now() - t0) // n, 1), 1)
            out = []
            for _ in range(samples):
                t = now()
                for _ in range(iters):
                    sink += len(render(text))
                out.append((now() - t) / iters)
            return out, iters

        base, _ = measure("")
        floor = sorted(base)[len(base) // 2]
        for p in lst(rest[0]):
            text = read(p)
            out, iters = measure(text)
            vals = ",".join(f"{max(v - floor, 1.0):.1f}" for v in out)
            size = len(render(text).encode("utf-8"))
            print(f"{p}\t{len(text.encode('utf-8'))}\t{vals}\t{iters}\t{size}", flush=True)
    elif mode == "once":
        text = read(rest[0])
        for _ in range(int(rest[1])):
            sink += len(render(text))
    print(f"sink {sink}", file=sys.stderr)


if __name__ == "__main__":
    main()
