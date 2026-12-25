"""Turn results/ into results/summary.json, which holds everything the
report shows.

  python3 tools/analyze.py [--focus ENGINE]

--focus also writes results/disagreements.md: every document where that
engine departs from the consensus, with the first difference, and the
shortest of the short documents on which it stands alone. It quotes
rendered documents, so it is a working file and not for publication.
"""
import json
import math
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RES = ROOT / "results"
sys.path.insert(0, str(ROOT / "tools"))
import battery as B  # noqa: E402
from battery import ENGINES  # noqa: E402

MIB = 1024 * 1024
FLAVORS = ("commonmark", "gfm")
# Who votes in the consensus on real documents: engines that pass at least
# this share of the spec examples (CommonMark for both flavors, and the GFM
# extension examples for GFM), and the flavor's reference implementation,
# which defines it (cmark-gfm follows an older CommonMark, 0.29, and would
# otherwise miss the first threshold). Other builds of one engine never vote.
VOTE_CM, VOTE_GFM = 0.99, 0.90
REFERENCE = {"commonmark": "cmark", "gfm": "cmark-gfm"}
# Worst cases: time is fitted against input size on a log-log scale over the
# sizes that took at least this long; a slope above SUPERLINEAR is reported.
FIT_MIN_NS = 0.5e6
SUPERLINEAR = 1.5
# Short documents: with fewer independent families of voters than this, one
# standing alone cannot be told from an even split. Cost against length: a
# pattern that is slow in this many families is not one engine's own affair.
LEAST_FAMILIES = 3


def load(phase, engine, flavor):
    p = RES / phase / f"{engine}.{flavor}.json"
    return json.loads(p.read_text()) if p.exists() else None


def gmean(xs):
    xs = [x for x in xs if x and x > 0]
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else None


# ---------------------------------------------------------------- conformance

def majority(digests):
    """The rendering more than half of the voters share, or None. Each
    entry is one voter's digest of a document; a voter that failed to
    render it (None or "error") still counts as a voter, and agrees with no
    one."""
    votes = {}
    for h in digests:
        if h and h != "error":
            votes[h] = votes.get(h, 0) + 1
    if not votes:
        return None
    h, c = max(votes.items(), key=lambda kv: kv[1])
    return h if c * 2 > len(digests) else None


def conformance(summary):
    conf = {(e, f): load("conformance", e, f) for e in ENGINES for f in FLAVORS}
    conf = {k: v for k, v in conf.items() if v}

    def pct(e, f):
        d = conf.get((e, f))
        return d["spec"]["passed"] / d["spec"]["total"] if d else 0

    voters = {}
    for f in FLAVORS:
        voters[f] = [e for e in ENGINES if (e, f) in conf and ENGINES[e]["of"] is None
                     and (e == REFERENCE[f] or pct(e, "commonmark") >= VOTE_CM
                          and (f == "commonmark" or pct(e, f) >= VOTE_GFM))]
    summary["_meta"]["voters"] = voters

    def consensus(f, listname, i, without=None):
        return majority([conf[(v, f)]["docs"].get(listname, [None] * (i + 1))[i]
                         for v in voters[f] if v != without])

    for (e, f), d in conf.items():
        spec = d["spec"]
        failed = {}
        for row in spec["rows"]:
            if not row["pass"]:
                key = row["section"] if f == "commonmark" else (row["tags"][0] if row["tags"] else row["section"])
                failed[key] = failed.get(key, 0) + 1
        c = {"spec_passed": spec["passed"], "spec_strict": spec["strict"], "spec_total": spec["total"],
             "spec_pct": 100 * spec["passed"] / spec["total"],
             "failed_sections": dict(sorted(failed.items(), key=lambda kv: -kv[1])),
             "errors": sum("error" in r for r in spec["rows"])}
        if "extensions" in d:
            c["extensions"] = d["extensions"]
        if d.get("cases"):
            c["cases_passed"], c["cases_total"] = d["cases"]["passed"], d["cases"]["total"]
        if d.get("regress"):
            c["regress_passed"], c["regress_total"] = d["regress"]["passed"], d["regress"]["total"]
        if d.get("line_endings"):
            c["line_endings"] = {k: {"same": v["same"], "total": v["total"]} for k, v in d["line_endings"].items()}
        c["docs"] = {}
        ref = conf.get((REFERENCE[f], f))
        for listname, hashes in d["docs"].items():
            # A voter is compared with the consensus of the other voters.
            without = e if e in voters[f] else None
            cons = [consensus(f, listname, i, without) for i in range(len(hashes))]
            have = [i for i, h in enumerate(cons) if h]
            agree = [i for i in have if hashes[i] == cons[i]]
            entry = {"docs": len(hashes), "errors": sum(h == "error" for h in hashes),
                     "with_consensus": len(have),
                     "consensus_agree_pct": 100 * len(agree) / len(have) if have else None,
                     "consensus_differ": [i for i in have if hashes[i] != cons[i]][:60]}
            if ref and listname in ref["docs"]:
                r = ref["docs"][listname]
                entry["reference_agree_pct"] = 100 * sum(a == b and a != "error" for a, b in zip(hashes, r, strict=True)) / len(r)
            c["docs"][listname] = entry
        summary.setdefault(e, {}).setdefault(f, {})["conformance"] = c


def unanimous(digests):
    """The rendering every voter gives, or None. A voter that failed to
    render the document (None or "error") agrees with no one."""
    first = digests[0] if digests else None
    return first if first and first != "error" and all(d == first for d in digests) else None


def judge(outputs, voters, family):
    """Who stands alone on one document. outputs: {engine: digest}; family:
    {engine: family}. An engine is judged by the voters outside its family,
    so that two relatives with one fault cannot hide it for each other. It
    stands alone when all of those agree with each other and not with it.

    Returns (kind, {engine: stands alone?}). kind says how the voters
    divide: "agreed", "apart" (only members of one family depart, and all
    others agree), or "split". An engine whose judges do not agree is not in
    the second value: nothing is said about it."""
    verdicts = {}
    juries = {}
    for engine, digest in outputs.items():
        name = family[engine]
        if name not in juries:
            juries[name] = unanimous([outputs[v] for v in voters if family[v] != name])
        if juries[name]:
            verdicts[engine] = digest != juries[name]
    if unanimous([outputs[v] for v in voters]):
        return "agreed", verdicts
    return ("apart" if any(verdicts.get(v) for v in voters) else "split"), verdicts


def load_short(flavor):
    """The digests of every engine that ran the short documents, all from
    the same set of documents."""
    path = RES / "short" / "_sets.json"
    if not path.exists():
        return None, {}
    chosen = json.loads(path.read_text())[flavor]
    ran = {e: load("short", e, flavor) for e in ENGINES}
    ran = {e: d for e, d in ran.items() if d}
    stale = [e for e, d in ran.items() if d["set"] != chosen["sha256"]]
    if stale:
        raise SystemExit(f"short documents: {', '.join(stale)} ran an older set for {flavor}; run the phase again")
    return chosen, ran


def short(summary):
    """Short documents, counted for each alphabet and each engine. There is
    no total on purpose: the alphabets overlap, and their sizes say how long
    a specification section's list of pieces is, not how much it matters."""
    family = B.families()
    for flavor in FLAVORS:
        chosen, ran = load_short(flavor)
        voters = [v for v in summary["_meta"]["voters"][flavor] if v in ran]
        if not chosen or len({family[v] for v in voters}) < LEAST_FAMILIES:
            continue
        sets = [{"name": a["name"], "examples": a["examples"], "pieces": a["pieces"], "documents": len(a["documents"])}
                for a in chosen["alphabets"]]
        for engine in ran:
            summary.setdefault(engine, {}).setdefault(flavor, {})["short"] = {
                "failed": ran[engine]["failed"], "seconds": ran[engine]["seconds"],
                "alphabets": {a["name"]: {} for a in sets}}
        for form in ("canonical", "strict"):
            judged = [judge({e: d[form][i] for e, d in ran.items()}, voters, family) for i in range(chosen["count"])]
            for row, alphabet in zip(sets, chosen["alphabets"], strict=True):
                mine = [judged[i] for i in alphabet["documents"]]
                row[form] = {kind: sum(k == kind for k, _ in mine) for kind in ("agreed", "apart", "split")}
                for engine in ran:
                    said = [v[engine] for _, v in mine if engine in v]
                    summary[engine][flavor]["short"]["alphabets"][row["name"]][form] = {"judged": len(said), "alone": sum(said)}
        summary["_meta"].setdefault("short", {})[flavor] = {"documents": chosen["count"], "voters": voters, "alphabets": sets}


def short_differences(focus, flavor, voters, most=15):
    """Lines for disagreements.md: the shortest documents of each alphabet on
    which the focus engine stands alone."""
    chosen, ran = load_short(flavor)
    voters = [v for v in voters if v in ran]
    if focus not in ran:
        return []
    family = B.families()
    jury = [v for v in voters if family[v] != family[focus]]
    texts = {i: path for i, path in enumerate(p for name in chosen["lists"] for p in B.lines(name))}
    mine, theirs = B.load_raw(focus, flavor, "short")["outputs"], B.load_raw(jury[0], flavor, "short")["outputs"]
    out, shown = [], set()
    for alphabet in chosen["alphabets"]:
        alone = [i for i in alphabet["documents"]
                 if judge({e: d["canonical"][i] for e, d in ran.items()}, voters, family)[1].get(focus)]
        out += [f"### Short documents, {alphabet['name']}: stands alone on {len(alone)}", ""]
        for i in [i for i in alone if i not in shown][:most]:
            shown.add(i)
            like = [e for e in ran if e != focus and ran[e]["canonical"][i] == ran[focus]["canonical"][i] != "error"]
            text = pathlib.Path(texts[i]).read_bytes().decode("utf-8")
            a = "error" if isinstance(mine[i], dict) else B.norm(mine[i])
            out += [f"- `{text!r}`" + (f" (with {focus}: {', '.join(like)})" if like else ""),
                    "  ```", f"  {focus}: {a!r}", f"  voters: {B.norm(theirs[i])!r}", "  ```"]
        out.append("")
    return out


def disagreements(summary, focus):
    """For the focus engine: each document where it differs from the
    consensus, with the first difference and who else differs."""
    out = [f"# Where {focus} departs from the consensus on real documents", ""]
    for f in FLAVORS:
        c = summary.get(focus, {}).get(f, {}).get("conformance")
        if not c:
            continue
        voters = summary["_meta"]["voters"][f]
        out += [f"## {f}", "", f"Voters ({len(voters)}): {', '.join(voters)}", ""]
        for listname, entry in c["docs"].items():
            files = B.lines(listname)
            mine = B.load_raw(focus, f, listname)
            out.append(f"### {listname}: {len(entry['consensus_differ'])} of {entry['with_consensus']} "
                       f"documents with a consensus differ")
            out.append("")
            for i in entry["consensus_differ"][:25]:
                groups = {}
                for v in voters:
                    raw = B.load_raw(v, f, listname)[i]
                    groups.setdefault(B.digest(raw), []).append((v, raw))
                top = max(groups.values(), key=len)
                a = "error" if isinstance(mine[i], dict) else B.norm(mine[i])
                b = B.norm(top[0][1])
                k = next((j for j in range(min(len(a), len(b))) if a[j] != b[j]), min(len(a), len(b)))
                with_me = [v for v, raw in sum(groups.values(), []) if B.digest(raw) == B.digest(mine[i])]
                rel = pathlib.Path(files[i]).relative_to(ROOT / "inputs")
                out += [f"- `{rel}` ({len(top)} of {len(voters)} voters agree with each other"
                        + (f"; with {focus}: {', '.join(v for v in with_me if v != focus)}" if len(with_me) > 1 else "") + ")",
                        "  ```", f"  {focus}: …{a[max(0, k - 30):k + 90]!r}", f"  consensus: …{b[max(0, k - 30):k + 90]!r}", "  ```"]
            out.append("")
        if f in summary["_meta"].get("short", {}):
            out += short_differences(focus, f, voters)
    (RES / "disagreements.md").write_text("\n".join(out))


# --------------------------------------------------------------------- timing

def throughput(summary):
    for engine in ENGINES:
        for flavor in FLAVORS:
            d = load("timing", engine, flavor)
            if not d or not d["rounds"]:
                continue
            t = {}
            for name in d["rounds"][0]:
                blocks = [r[name] for r in d["rounds"] if name in r]
                good = [b for b in blocks if b["rows"]]
                if not good:
                    t[name] = {"status": blocks[0]["status"], "rounds": len(blocks)}
                    continue
                files = [r["file"] for r in good[0]["rows"]]
                size = {r["file"]: r["bytes"] for r in good[0]["rows"]}
                per_round = [{r["file"]: statistics.median(r["samples_ns"]) for r in b["rows"]} for b in good]
                doc_ns = {f: statistics.median([pr[f] for pr in per_round if f in pr]) for f in files}
                round_mibs = [sum(size[f] for f in pr) / MIB / (sum(pr.values()) / 1e9) for pr in per_round]
                cvs = [statistics.pstdev(r["samples_ns"]) / statistics.mean(r["samples_ns"])
                       for b in good for r in b["rows"] if len(r["samples_ns"]) > 1]
                t[name] = {
                    "status": blocks[-1]["status"], "rounds": len(good), "docs": len(files),
                    # Total bytes over total time: weighted towards large documents.
                    "mib_s": sum(size.values()) / MIB / (sum(doc_ns.values()) / 1e9),
                    # Geometric mean of each document's own MiB/s: every document counts the same.
                    "gmean_mib_s": gmean([size[f] / MIB / (doc_ns[f] / 1e9) for f in files]),
                    "round_mib_s": round_mibs,
                    "round_spread_pct": 100 * (max(round_mibs) - min(round_mibs)) / statistics.median(round_mibs),
                    "sample_cv_pct": 100 * statistics.median(cvs) if cvs else None,
                    "cpu_per_wall": statistics.median([b["cpu_s"] / b["wall_s"] for b in good]),
                    "per_doc": {pathlib.Path(f).name: doc_ns[f] for f in files},
                    "per_doc_bytes": {pathlib.Path(f).name: size[f] for f in files},
                    "out_bytes": sum(r["out_bytes"] for r in good[0]["rows"])}
            summary.setdefault(engine, {}).setdefault(flavor, {})["timing"] = t
    s = RES / "timing" / "_sentinel.json"
    if s.exists():
        v = [x["ns"] for x in json.loads(s.read_text()) if x["ns"]]
        summary["_meta"]["sentinel"] = {"n": len(v), "median_ns": statistics.median(v),
                                        "spread_pct": 100 * (max(v) - min(v)) / statistics.median(v),
                                        "p10_p90_pct": 100 * (sorted(v)[int(len(v) * 0.9)] - sorted(v)[int(len(v) * 0.1)])
                                        / statistics.median(v)} if v else None


# ---------------------------------------------------------------- pathological

def fit_slope(points):
    """Least-squares slope of log(time) against log(bytes)."""
    if len(points) < 2:
        return None
    xs = [math.log(b) for b, _ in points]
    ys = [math.log(t) for _, t in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / den if den else None


def classify(row, limit=B.PATHO_TIMEOUT):
    """ok; superlinear (fitted growth above n^1.5); blowup (timed out, and
    either was already growing faster than n^1.5 or would have finished well
    inside the limit, in seconds, at the last size's pace); unfinished (timed out at a
    linear pace: a slow engine, not a blowup); refused (the engine's own
    limit); stack overflow; crash."""
    if row["failure"]:
        status, err = row["failure"]["status"], row["failure"]["stderr"].lower()
        if status == "timeout":
            pace = row["linear_pace_ms"]
            if (row["slope"] or 0) > SUPERLINEAR or (pace is not None and 5 * pace < 1000 * limit / 2):
                return "blowup"
            return "unfinished"
        # battery.py judges the whole error text when the run fails.
        return row["failure"].get("kind") or B.error_kind(status, err)
    if row["slope"] is not None and row["slope"] > SUPERLINEAR:
        return "superlinear"
    return "ok"


def growth(runs, limit=B.PATHO_TIMEOUT):
    """What the runs of one pattern on one engine say (battery.measure_case):
    how its cost grew, the largest size it finished, and its classify()."""
    runs = sorted(runs, key=lambda r: r["n"])
    ok = [r for r in runs if r["status"] == "ok" and r["ns"]]
    bad = [r for r in runs if r["status"] != "ok"]
    pts = [(r["bytes"], r["ns"]) for r in ok if r["ns"] >= FIT_MIN_NS]
    slope = fit_slope(pts)
    tail = (math.log(ok[-1]["ns"] / ok[-2]["ns"]) / math.log(ok[-1]["bytes"] / ok[-2]["bytes"])
            if len(ok) >= 2 and ok[-1]["ns"] >= FIT_MIN_NS and ok[-1]["bytes"] != ok[-2]["bytes"] else None)
    # A curve that bends upward shows in its last step before it shows in
    # the fit over every size.
    if slope is not None and tail is not None and len(pts) >= 3 and tail > slope:
        slope = (slope + tail) / 2
    last = ok[-1] if ok else None
    rss0 = ok[0]["rss_kib"] if ok and ok[0].get("rss_kib") else None
    row = {"flavor": runs[0]["flavor"],
           "sizes": [(r["bytes"], r["ns"], r["status"], r.get("out_bytes"), r.get("rss_kib")) for r in runs],
           "largest_ok_bytes": last["bytes"] if last else 0,
           "largest_ok_ms": last["ns"] / 1e6 if last else None,
           "slope": slope, "tail_slope": tail,
           "out_ratio": last["out_bytes"] / last["bytes"] if last and last.get("out_bytes") else None,
           "largest_ok_out_bytes": last.get("out_bytes") if last else None,
           "extra_rss_per_byte": ((last["rss_kib"] - rss0) * 1024 / last["bytes"]
                                  if last and rss0 and last.get("rss_kib") and last is not ok[0] else None),
           "largest_ok_rss_mib": last["rss_kib"] / 1024 if last and last.get("rss_kib") else None,
           "failure": {"status": bad[0]["status"], "n": bad[0]["n"], "bytes": bad[0]["bytes"],
                       "stderr": bad[0]["stderr"], "kind": bad[0].get("kind")} if bad else None,
           "linear_pace_ms": (last["ns"] / 1e6 * bad[0]["bytes"] / last["bytes"]) if bad and last else None}
    row["result"] = classify(row, limit)
    return row


def patho(summary):
    for engine in ENGINES:
        d = load("patho", engine, "all")
        if not d:
            continue
        cases = {}
        for r in d:
            cases.setdefault((r["case"], r["flavor"]), []).append(r)
        summary.setdefault(engine, {})["patho"] = {case: growth(runs) for (case, _), runs in cases.items()}


# ------------------------------------------------------- cost against length

def candidates(alphabets, patterns):
    """The patterns that qualify for the fixed list of worst cases: for each
    alphabet, the first of its patterns, which come shortest first, on which
    the cost of engines of at least LEAST_FAMILIES families grew faster than
    the input. Whose families they are plays no part. When that one is on the
    list already, the alphabet adds nothing. patterns: {number: {families,
    fixed}}."""
    out = set()
    for alphabet in alphabets:
        first = next((i for i in alphabet["patterns"] if patterns.get(i, {}).get("families", 0) >= LEAST_FAMILIES), None)
        if first is not None and not patterns[first]["fixed"]:
            out.add(first)
    return out


def scale(summary):
    """Cost against length: what became of every pattern on every engine. A
    pattern the search passed over is ok. One it picked is judged as the worst
    cases are, on its second measurement alone."""
    path = RES / "scale" / "_sets.json"
    if not path.exists():
        return
    family = B.families()
    for flavor, chosen in json.loads(path.read_text()).items():
        ran = {e: d for e in ENGINES if (d := load("scale", e, flavor))}
        stale = [e for e, d in ran.items() if d["set"] != chosen["sha256"]]
        if stale:
            raise SystemExit(f"cost against length: {', '.join(stale)} ran an older set for {flavor}; run the phase again")
        slow = {}
        for engine, d in ran.items():
            judged = {int(i): growth(runs, B.SCALE_LIMIT) for i, runs in d["runs"].items()}
            results = {"ok": len(chosen["patterns"]) - len(judged)}
            for i, row in judged.items():
                results[row["result"]] = results.get(row["result"], 0) + 1
                if row["result"] in ("superlinear", "blowup"):
                    slow.setdefault(i, []).append(engine)
            summary.setdefault(engine, {}).setdefault(flavor, {})["scale"] = {
                "patterns": len(chosen["patterns"]), "measured": len(judged), "results": results,
                "search_seconds": d["search_seconds"], "seconds": d["seconds"],
                "rows": {i: row for i, row in judged.items() if row["result"] != "ok"}}
        if not ran:
            continue
        found = {i: {**chosen["patterns"][i], "engines": engines, "families": len({family[e] for e in engines}),
                     "alphabets": [a["name"] for a in chosen["alphabets"] if i in a["patterns"]]}
                 for i, engines in sorted(slow.items())}
        for i in candidates(chosen["alphabets"], found):
            found[i]["qualifies"] = True
        summary["_meta"].setdefault("scale", {})[flavor] = {
            "patterns": len(chosen["patterns"]), "families": len({family[e] for e in ran}), "found": found}


def simple(summary, phase):
    for engine in ENGINES:
        for flavor in FLAVORS:
            d = load(phase, engine, flavor)
            if d:
                summary.setdefault(engine, {}).setdefault(flavor, {})[phase] = d


def main():
    focus = sys.argv[sys.argv.index("--focus") + 1] if "--focus" in sys.argv else None
    summary = {"_meta": {}}
    conformance(summary)
    short(summary)
    throughput(summary)
    patho(summary)
    scale(summary)
    for phase in ("memory", "startup", "instructions"):
        simple(summary, phase)
    versions = json.loads((RES / "versions.json").read_text()) if (RES / "versions.json").exists() else {}
    for engine, e in ENGINES.items():
        if engine not in summary:
            continue
        summary[engine]["meta"] = {
            "language": e["lang"], "flavors": list(e["flavors"]), "native": e["native"], "of": e["of"],
            "version": versions.get("engines", {}).get(engine), "runtime": versions.get("runtimes", {}).get(e["lang"]),
            "settings": B.SETTINGS.get(engine)}
    summary["_meta"]["versions"] = versions
    (RES / "summary.json").write_text(json.dumps(summary, indent=1))
    print("wrote summary.json")
    if focus:
        if focus not in summary:
            raise SystemExit(f"--focus: no results for {focus}")
        disagreements(summary, focus)
        print(f"wrote disagreements.md for {focus}")


if __name__ == "__main__":
    main()
