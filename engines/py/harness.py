"""Python engines for the battery. Same protocol as every harness:
  python harness.py ENGINE FLAVOR convert LIST OUTDIR
  python harness.py ENGINE FLAVOR time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS]
  python harness.py ENGINE FLAVOR once FILE N
"""
import sys
import time


def make(name, gfm):
    if name == "markdown-it-py":
        from markdown_it import MarkdownIt
        if gfm:
            from mdit_py_plugins.tasklists import tasklists_plugin
            md = MarkdownIt("gfm-like").use(tasklists_plugin)
        else:
            md = MarkdownIt("commonmark")
        # Every URL scheme passes, as in the other harnesses (the default
        # drops javascript:, vbscript:, file: and most data: links).
        md.validateLink = lambda url: True
        return md.render
    if name == "python-markdown":
        import markdown
        # Python-Markdown follows markdown.pl, not CommonMark; its bundled
        # extensions for fenced code and saner lists bring it closest.
        exts = ["fenced_code", "sane_lists"] + (["tables"] if gfm else [])
        md = markdown.Markdown(extensions=exts)

        def render(text):
            md.reset()
            return md.convert(text)
        return render
    if name == "mistune":
        import mistune
        plugins = ["table", "strikethrough", "url", "task_lists"] if gfm else []
        # Raw HTML and every URL scheme pass through, as in the other
        # harnesses (mistune's default rewrites some links to #harmful-link).
        renderer = mistune.HTMLRenderer(escape=False, allow_harmful_protocols=True)
        return mistune.create_markdown(renderer=renderer, plugins=plugins)
    raise SystemExit(f"unknown engine {name}")


def read(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8", "replace")


def lst(path):
    return [line for line in read(path).split("\n") if line]


def main():
    engine, flavor, mode, *rest = sys.argv[1:]
    assert flavor in ("commonmark", "gfm")
    render = make(engine, flavor == "gfm")
    sink = 0
    if mode == "convert":
        for i, p in enumerate(lst(rest[0])):
            with open(f"{rest[1]}/{i}.html", "w", encoding="utf-8") as f:
                f.write(render(read(p)))
    elif mode == "time":
        warm, sample = int(rest[1]) * 1_000_000, int(rest[2]) * 1_000_000
        samples = int(rest[3])
        prewarm = int(rest[4]) * 1_000_000 if len(rest) > 4 else 0
        now = time.perf_counter_ns
        paths = lst(rest[0])
        if prewarm > 0:
            texts = [read(p) for p in paths]
            t0 = now()
            while now() - t0 < prewarm:
                for text in texts:
                    sink += len(render(text))
                    if now() - t0 >= prewarm:
                        break
        for p in paths:
            text = read(p)
            t0 = now()
            n = 0
            while n < 2 or now() - t0 < warm:
                sink += len(render(text))
                n += 1
            per = max((now() - t0) // n, 1)
            iters = max(sample // per, 1)
            out = []
            for _ in range(samples):
                t = now()
                for _ in range(iters):
                    sink += len(render(text))
                out.append(f"{(now() - t) / iters:.1f}")
            size = len(render(text).encode('utf-8', 'replace'))
            print(f"{p}\t{len(text.encode('utf-8'))}\t{','.join(out)}\t{iters}\t{size}", flush=True)
    elif mode == "once":
        text = read(rest[0])
        for _ in range(int(rest[1])):
            sink += len(render(text))
    else:
        raise SystemExit(f"unknown mode {mode}")
    print(f"sink {sink}", file=sys.stderr)


if __name__ == "__main__":
    main()
