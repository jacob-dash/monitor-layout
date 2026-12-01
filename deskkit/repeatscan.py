"""The arithmetic behind the Stream Wall's repeat check, run as a short-lived program of its own.

The check compares two minutes of small brightness patterns, one per tile per second. That needs numpy, and
numpy (with the maths library it brings) is far larger than the rest of the wall put together. So the wall
only gathers the patterns; every few minutes it starts this file, hands the patterns over, reads the answer
and the program ends, taking numpy with it.

In:  one line of JSON (samples, tiles, max_lag, still_change, repeat_score), then samples*tiles*13*23
     float32 values, on standard input.
Out: one line of JSON on standard output: {"frozen": [tile, ...], "links": [[a, b, lag], ...]}.
"""
import json
import sys

ROWS, COLUMNS = 13, 23


def analyse(patterns, max_lag, still_change, repeat_score):
    """patterns: float32 array (samples, tiles, ROWS, COLUMNS), changed in place.

    Returns the tiles whose picture never changed, and every pair of tiles (a < b, in order) that show the
    same pictures, with the offset in seconds at which they match best (positive: a runs behind b)."""
    import numpy as np
    samples, count = patterns.shape[:2]
    frozen = [k for k in range(count) if float(np.abs(np.diff(patterns[:, k], axis=0)).mean()) < still_change]
    patterns -= patterns.mean(axis=(2, 3), keepdims=True)
    patterns /= np.sqrt((patterns**2).sum(axis=(2, 3), keepdims=True))+1e-6
    links = []
    for a in range(count):
        for b in range(a+1, count):
            best, best_lag = -1.0, 0
            for lag in range(-max_lag, max_lag+1):
                x = patterns[max(0, lag):samples+min(0, lag), a]
                y = patterns[max(0, -lag):samples+min(0, -lag), b]
                score = float((x*y).sum(axis=(1, 2)).mean())
                if score > best:
                    best, best_lag = score, lag
            if best >= repeat_score:
                links.append([a, b, best_lag])
    return frozen, links


def main():
    import numpy as np
    ask = json.loads(sys.stdin.buffer.readline())
    shape = (ask['samples'], ask['tiles'], ROWS, COLUMNS)
    data = sys.stdin.buffer.read()
    patterns = np.frombuffer(data, np.float32).reshape(shape).copy()
    frozen, links = analyse(patterns, ask['max_lag'], ask['still_change'], ask['repeat_score'])
    sys.stdout.write(json.dumps(dict(frozen=frozen, links=links)))


if __name__ == '__main__':
    main()
