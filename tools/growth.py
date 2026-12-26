"""How fast an engine's cost grows with the length of its input: the slope of
time against size on a log-log scale. 1 is linear, and 2 is quadratic.
battery.py uses it to choose what to measure, and analyze.py to judge it.
"""
import math

# A render shorter than this says nothing about growth.
LEAST_NS = 0.5e6
# A slope above this is reported.
SUPERLINEAR = 1.5


def step(before, now):
    """The slope between two sizes of a pattern, each (bytes, ns), or None
    where the larger took too little time to tell."""
    if now[1] < LEAST_NS or now[0] == before[0]:
        return None
    return math.log(now[1] / before[1]) / math.log(now[0] / before[0])


def fit_slope(points):
    """Least-squares slope of log(time) against log(bytes)."""
    if len(points) < 2:
        return None
    xs = [math.log(b) for b, _ in points]
    ys = [math.log(t) for _, t in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / den if den else None


def slopes(points):
    """(slope, tail) of a pattern from [(bytes, ns)], smallest size first: the
    fit over every size that took long enough to tell, and the last step. A
    curve that bends upward shows in its last step before it shows in the fit
    over every size, so the first is pulled towards the second. A
    size without a time is left out."""
    points = [p for p in points if p[1]]
    fitted = [p for p in points if p[1] >= LEAST_NS]
    slope = fit_slope(fitted)
    tail = step(*points[-2:]) if len(points) >= 2 else None
    if slope is not None and tail is not None and len(fitted) >= 3 and tail > slope:
        slope = (slope + tail) / 2
    return slope, tail
