"""The patterns of the `scale` phase: what an engine's cost is measured
against length on.

The worst cases in prepare.py are a list that people wrote. These patterns
are a search beside it, and nobody picks them: they are made of the same
pieces as the short documents (tools/short.py), which come from the
specification's own examples. For each alphabet they are

  repeated   every sequence of up to LONGEST pieces, repeated: "[a" gives
             [a[a[a…
  nested     every piece repeated, then every other piece repeated as often:
             "[" and "]" give [[[…]]]

A sequence that is another one repeated (aa) is the same pattern, and so is
one that is another one turned (ab and ba): their documents differ at the
two ends only. A pattern that two alphabets make is measured once and counted
in both.

prepare.py calls build(); battery.py's `scale` phase writes the documents,
because they are large and simple to make again.
"""
import hashlib
import itertools
import json

import short

LONGEST = 3
# Every pattern is searched at these sizes, and again up to CHECK_SIZE when its
# cost seems to grow faster than its length. If it still does, it is measured
# at SIZES, the way the worst cases are, and only that measurement counts.
# Each size is four times the one before, which battery.clear_growth relies on.
SEARCH_SIZES = (4 << 10, 16 << 10, 64 << 10)
CHECK_SIZE = 256 << 10
SIZES = (4 << 10, 16 << 10, 64 << 10, 256 << 10, 1 << 20)
# A pattern that finishes them all and seems superlinear is measured again
# with this size added.
FAR_SIZE = 4 << 20


def shortest_period(text):
    """The shortest text that gives this one when repeated."""
    return text[:(text + text).index(text, 1)]


def turned(text):
    """One name for a text and all its rotations."""
    return min(text[i:] + text[:i] for i in range(len(text)))


def repetition(text):
    """The name of the repeated pattern that a whole text is, or None. A
    final line ending may be part of it or come after it."""
    for candidate in (text, text.removesuffix("\n")):
        period = shortest_period(candidate)
        if len(period) < len(candidate):
            return turned(period)
    return None


def patterns(pieces):
    """[(open, close)] of one alphabet, shortest first; close is empty for a
    repeated pattern."""
    found, seen = [], set()
    for length in range(1, LONGEST + 1):
        for sequence in itertools.product(pieces, repeat=length):
            text = shortest_period("".join(sequence))
            if turned(text) not in seen:
                seen.add(turned(text))
                found.append((text, ""))
    for opener, closer in itertools.permutations(pieces, 2):
        # Two pieces of one character ("*" and "**") only make a longer run.
        if set(opener) != set(closer) or len(set(opener)) > 1:
            found.append((opener, closer))
    return found


def document(pattern, size):
    """The longest document of a pattern that fits in size bytes, with a
    final line ending."""
    opener, closer = pattern
    n = max(1, (size - 1) // len((opener + closer).encode("utf-8")))
    text = opener * n + closer * n
    return text if text.endswith("\n") else text + "\n"


def number(alphabets):
    """The distinct patterns of some alphabets, in order. Each alphabet gets
    `patterns`, the numbers of its own."""
    index, found = {}, []
    for alphabet in alphabets:
        mine = []
        for opener, closer in patterns(alphabet["pieces"]):
            key = (turned(opener), "") if not closer else (opener, closer)
            if key not in index:
                index[key] = len(found)
                found.append((opener, closer))
            mine.append(index[key])
        alphabet["patterns"] = mine
    return found


def build(target, spec_cm, spec_gfm, fixed=()):
    """Write target/sets.json: the patterns of each flavor. fixed: the fixed
    worst cases as functions of n, to say which patterns are among them.
    Returns the number of patterns of each flavor."""
    target.mkdir(parents=True, exist_ok=True)
    texts = [generate(1000) for generate in fixed]
    repeated = {repetition(text) for text in texts}
    nested = {text.removesuffix("\n") for text in texts}

    def listed(opener, closer):
        if closer:
            return (opener * 1000 + closer * 1000).removesuffix("\n") in nested
        return turned(opener) in repeated
    sets = {}
    for flavor, examples, key in (("commonmark", spec_cm, lambda e: [e["section"]]),
                                  ("gfm", spec_gfm, lambda e: e["tags"])):
        alphabets = short.alphabets(examples, key)
        found = number(alphabets)
        digest = hashlib.sha256(json.dumps([found, SEARCH_SIZES, CHECK_SIZE, SIZES, FAR_SIZE]).encode()).hexdigest()
        sets[flavor] = {"sha256": digest, "alphabets": alphabets, "patterns": [
            {"open": o, "close": c, "fixed": listed(o, c)} for o, c in found]}
    (target / "sets.json").write_text(json.dumps(sets))
    return {flavor: len(s["patterns"]) for flavor, s in sets.items()}
