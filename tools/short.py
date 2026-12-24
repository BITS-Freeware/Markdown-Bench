"""The short documents: every document of a few pieces, for each part of
the specification.

Nobody picks the pieces. For CommonMark, each section of the specification
with at least two examples gives one alphabet; for GFM, each extension in
the GFM example set (inputs/spec-gfm) does. An example's Markdown is cut
into pieces, each a run of one kind of character: letters, digits, spaces,
tabs, line endings, or anything else. The alphabet is the pieces that occur
in the most examples of that section (ties: the most occurrences, then the
first to appear), with one word and one number at most, because the examples
use many words where one does ("foo", "bar", and "baz").

The documents of an alphabet are every sequence of up to 4 of its 7
commonest pieces, and every sequence of 5 of its 5 commonest. SHAPE keeps
each flavor under LIMIT documents. A line ending is added to a document that
does not end in one, and a document that two sequences or two alphabets
spell is rendered once and counted in each alphabet it belongs to.

prepare.py calls build(); battery.py's `short` phase renders the documents.
"""
import collections
import hashlib
import itertools
import json
import re
import shutil

LEAST_EXAMPLES = 2
SHAPE = ((7, 4), (5, 5))  # (commonest pieces, longest sequence)
LIMIT = 100_000           # documents for each flavor
CHUNK = 1000              # documents for each run of a harness

PIECE = re.compile(r"(?P<word>[^\W\d_]+)|(?P<number>\d+)|(?P<space> +)|(?P<tab>\t+)|(?P<line>\n+)|(?P<other>(?:[^\w\s]|_)+)")
ONE_OF = ("word", "number")


def pieces(examples, most):
    """The commonest pieces of some examples' Markdown, commonest first."""
    kind, holds, occurs = {}, collections.Counter(), collections.Counter()
    for markdown in examples:
        # The line ending that closes every example says nothing about it.
        found = [(m.group(), m.lastgroup) for m in PIECE.finditer(markdown.rstrip("\n"))]
        for piece, group in found:
            kind.setdefault(piece, group)  # keeps the order of first appearance
        occurs.update(piece for piece, _ in found)
        holds.update({piece for piece, _ in found})
    order = {piece: i for i, piece in enumerate(kind)}
    chosen, taken = [], set()
    for piece in sorted(kind, key=lambda p: (-holds[p], -occurs[p], order[p])):
        if kind[piece] in taken:
            continue
        if kind[piece] in ONE_OF:
            taken.add(kind[piece])
        chosen.append(piece)
    return chosen[:most]


def documents(alphabet, shape=None):
    """Every document of an alphabet, each once, shortest sequences first."""
    shape, found = shape or SHAPE, {}
    for length in range(1, max(longest for _, longest in shape) + 1):
        wide = max(most for most, longest in shape if longest >= length)
        for sequence in itertools.product(alphabet[:wide], repeat=length):
            text = "".join(sequence)
            found.setdefault(text if text.endswith("\n") else text + "\n")
    return list(found)


def alphabets(examples, key):
    """[{name, examples, pieces}] for each group of examples, in the order
    the groups first appear. key gives the names of the groups an example
    belongs to."""
    groups = {}
    for example in examples:
        for name in key(example):
            groups.setdefault(name, []).append(example["markdown"])
    most = max(m for m, _ in SHAPE)
    return [{"name": name, "examples": len(group), "pieces": pieces(group, most)}
            for name, group in groups.items() if len(group) >= LEAST_EXAMPLES]


def number(sets):
    """The distinct documents of some alphabets, in order. Each alphabet gets
    `documents`, the numbers of its own."""
    index = {}
    for alphabet in sets:
        alphabet["documents"] = [index.setdefault(text, len(index)) for text in documents(alphabet["pieces"])]
    return list(index)


def build(target, spec_cm, spec_gfm):
    """Write target/<flavor>/, target/<flavor>-<chunk>.lst, and
    target/sets.json. Returns the number of documents of each flavor."""
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    sets = {}
    for flavor, examples, key in (("commonmark", spec_cm, lambda e: [e["section"]]),
                                  ("gfm", spec_gfm, lambda e: e["tags"])):
        found = alphabets(examples, key)
        texts = number(found)
        if len(texts) > LIMIT:
            raise SystemExit(f"short documents: {len(texts)} for {flavor}, over the limit of {LIMIT}")
        lists = []
        for start in range(0, len(texts), CHUNK):
            name = f"{flavor}-{start // CHUNK:03d}"
            folder = target / flavor / f"{start // CHUNK:03d}"
            folder.mkdir(parents=True)
            paths = []
            for i, text in enumerate(texts[start:start + CHUNK], start):
                path = folder / f"{i:06d}.md"
                path.write_bytes(text.encode("utf-8"))
                paths.append(str(path))
            (target / f"{name}.lst").write_text("\n".join(paths) + "\n")
            lists.append(f"{target.name}/{name}")
        digest = hashlib.sha256("\0".join(texts).encode("utf-8")).hexdigest()
        sets[flavor] = {"count": len(texts), "sha256": digest, "lists": lists, "alphabets": found}
    (target / "sets.json").write_text(json.dumps(sets))
    return {flavor: s["count"] for flavor, s in sets.items()}
