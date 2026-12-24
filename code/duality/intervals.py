"""In how many wards are the rules of a nurse intervals? The shifts must admit an order in which every forbidden succession pairs
the last shifts of a day with the first shifts of the next day.

    python intervals.py <file with one scenario id per line>"""

import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import scen
from run import arguments


def ordered(I):
    """an order of the shifts, or None"""
    S = range(len(I.shifts))
    after = {s: {b for a, b in I.forbidden if a == s} for s in S}
    before = {s: {a for a, b in I.forbidden if b == s} for s in S}
    nested = lambda F: all(x <= y or y <= x for x in F.values() for y in F.values())
    if not (nested(after) and nested(before)):
        return None
    if any(len(after[s]) > len(after[t]) and len(before[s]) > len(before[t]) for s in S for t in S):
        return None
    return sorted(S, key=lambda s: (len(after[s]), -len(before[s])))


if __name__ == "__main__":
    wards = sorted({arguments(s)[0] for s in open(sys.argv[1]).read().split()})
    yes, no = 0, []
    for w in wards:
        if ordered(scen.load_base(w)) is None:
            no.append(w)
        else:
            yes += 1
    print(f"{yes} of {len(wards)} wards", "| without:", *no)
