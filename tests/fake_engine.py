"""A stand-in engine for the tests: it speaks the harness protocol and
renders a toy Markdown (headings and paragraphs), so the tools can be
tested without building any real engine.

  fake_engine.py ENGINE FLAVOR convert LIST OUTDIR
  fake_engine.py ENGINE FLAVOR time LIST WARM_MS SAMPLE_MS SAMPLES [PREWARM_MS]
  fake_engine.py ENGINE FLAVOR once FILE N

A document that contains the word REFUSE makes it stop the way an engine
with a nesting limit does. In time mode, one that contains HANG makes it
stop answering, and one that contains SLOW is reported to take a time that
grows with the square of its length. The engine name "fake-upper" renders headings in
capitals, which gives the tests a second engine that disagrees.
"""
import html
import sys
import time


def render(text, upper):
    if "REFUSE" in text:
        sys.exit("error: nesting limit exceeded")
    out = []
    for block in text.replace("\r\n", "\n").replace("\r", "\n").split("\n\n"):
        block = block.strip("\n")
        if not block:
            continue
        if block.startswith("# "):
            title = html.escape(block[2:], quote=False)
            out.append(f"<h1>{title.upper() if upper else title}</h1>\n")
        else:
            out.append(f"<p>{html.escape(block, quote=False)}</p>\n")
    return "".join(out)


def read(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8", "replace")


def main():
    engine, flavor, mode, *rest = sys.argv[1:]
    if flavor == "gfm" and engine == "fake-upper":
        sys.exit(3)  # the protocol's "this engine has no such flavor"
    upper = engine == "fake-upper"
    if mode == "convert":
        for i, path in enumerate(p for p in read(rest[0]).split("\n") if p):
            with open(f"{rest[1]}/{i}.html", "w", encoding="utf-8") as f:
                f.write(render(read(path), upper))
    elif mode == "time":
        samples = int(rest[3])
        for path in (p for p in read(rest[0]).split("\n") if p):
            text = read(path)
            if "HANG" in text:
                time.sleep(600)
            times = []
            for _ in range(samples):
                t0 = time.perf_counter_ns()
                size = len(render(text, upper).encode())
                times.append(f"{time.perf_counter_ns() - t0:.1f}")
            if "SLOW" in text:
                times = [f"{len(text) ** 2 / 100:.1f}"] * samples
            print(f"{path}\t{len(text.encode())}\t{','.join(times)}\t1\t{size}", flush=True)
    elif mode == "once":
        for _ in range(int(rest[1])):
            render(read(rest[0]), upper)
    else:
        sys.exit(f"unknown mode {mode}")


if __name__ == "__main__":
    main()
