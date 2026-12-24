"""The card that goes with a repair. Every sentence is filled in from the roster or from the lines of a checked proof."""

import collections, re
from repair import changes

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class Words:
    def __init__(self, pb):
        self.pb, self.I = pb, pb.inst
        self.weeks = pb.inst.n_days > 7

    def day(self, d):
        return DAYS[d % 7] + (f" {d // 7 + 1}" if self.weeks else "")

    def duty(self, a):
        return "off" if a is None else self.I.shifts[a[0]].lower()

    def skill(self, k, m=1):
        """nurse, or the name of the skill where the ward has several"""
        w = (
            "nurse"
            if len(self.I.skills) == 1
            else re.sub(r"(?<=[a-z])(?=[A-Z])", " ", self.I.skills[k]).lower()
        )
        return w if m == 1 else w + "s"

    def nurse(self, n):
        return self.I.nurses[n]

    def change(self, w, roster):
        """what the repair does"""
        if w[0] == "t":
            return f"The {self.I.shifts[w[2]].lower()} shift of {self.day(w[1])} runs with {w[4] - 1} instead of {w[4]} {self.skill(w[3], w[4])}"
        n, d = w[1:]
        a, b = self.pb.s0.get((n, d)), roster.get((n, d))
        if b is None:
            return f"{self.nurse(n)} is off on {self.day(d)} instead of working the {self.duty(a)} shift"
        if a is None:
            return f"{self.nurse(n)} works the {self.duty(b)} shift on {self.day(d)} instead of a day off"
        if a[0] == b[0]:
            return f"{self.nurse(n)} works the {self.duty(b)} shift of {self.day(d)} as {self.skill(b[1])} instead of {self.skill(a[1])}"
        return f"{self.nurse(n)} works the {self.duty(b)} shift on {self.day(d)} instead of the {self.duty(a)} shift"

    def rule(self, t, m=1):
        """one line of a proof in words"""
        I, k = self.I, t[0]
        if k == "one":
            return f"{self.nurse(t[1])} works at most one shift on {self.day(t[2])}"
        if k == "abs":
            return f"{self.nurse(t[1])} is absent on {self.day(t[2])}"
        if k == "req":
            return f"{self.nurse(t[1])} may not work the {I.shifts[t[3]].lower()} shift on {self.day(t[2])}"
        if k == "succ":
            return f"{self.nurse(t[1])} needs rest between {self.day(t[2] - 1)} and {self.day(t[2])}"
        if k == "cons":
            return f"{self.nurse(t[1])} works at most {I.contract[t[1]]['maximumNumberOfConsecutiveWorkingDays']} days in a row (up to {self.day(t[2])})"
        if k == "dis":
            return f"{self.nurse(t[1])} respects the tighter limit on {'days' if t[3] < 0 else I.shifts[t[3]].lower() + ' shifts'} in a row (up to {self.day(t[2])})"
        if k == "break":
            return f"{self.nurse(t[1])} has no single day off on {self.day(t[2])}"
        if k == "pause":
            c = I.contract[t[1]]["maximumNumberOfConsecutiveWorkingDays"]
            return f"{self.nurse(t[1])} works at most {c} of the {c + 2} days up to {self.day(t[2])}, with breaks of two days"
        if k == "single":
            return f"{self.nurse(t[1])} does not work on {self.day(t[2])} alone"
        if k == "whole":
            return f"{self.nurse(t[1])} works both days of the weekend or none ({self.day(min(t[2:]))}, {self.day(max(t[2:]))})"
        if k == "cap":
            return f"{self.nurse(t[1])} works at most {I.contract[t[1]]['maximumNumberOfAssignments']} shifts"
        if k == "min":
            return f"the {I.shifts[t[2]].lower()} shift of {self.day(t[1])} needs {I.req_min[t[1:]]} {self.skill(t[3], I.req_min[t[1:]])}"
        if k == "t":
            m = t[4] if len(t) > 4 else self.pb.level[t[1:4]]
            return f"the {I.shifts[t[2]].lower()} shift of {self.day(t[1])} keeps {m} {self.skill(t[3], m)}"
        a = self.pb.s0.get(t[1:])
        return f"{self.nurse(t[1])} keeps {'the day off' if a is None else 'the ' + self.duty(a) + ' shift'} on {self.day(t[2])}"


def role(pb, roster, w):
    """what goes wrong when this change alone is undone: list of (kind, details)"""
    n, d = w[1:]
    R = dict(roster)
    a, b = pb.s0.get((n, d)), R.pop((n, d), None)
    if a:
        R[n, d] = a
    out = [tuple(v.split()) for v in pb.check(R)]
    if b and pb.cost(R)["relaxed"] > pb.cost(roster)["relaxed"]:
        out.append(("planned", d) + b)
    return out


def role_words(pb, roster, w):
    W = Words(pb)
    n, d = w[1:]
    b = roster.get((n, d))
    out = []
    for v in role(pb, roster, w):
        if v[0] in ("mincover", "planned"):
            out.append(
                f"the {pb.inst.shifts[b[0]].lower()} shift of {W.day(d)} would lack one {W.skill(b[1])}"
            )
        elif v[0] == "succession":
            e = int(v[2][1:])
            out.append(
                f"{W.nurse(n)} would work the {W.duty(roster.get((n, e)) if e != d else pb.s0[n, d])} shift of {W.day(e)} without rest after the {W.duty(roster.get((n, e - 1)) if e - 1 != d else pb.s0[n, d])} shift"
            )
        elif v[0] in ("maxconsec", "cap-cons"):
            out.append(f"{W.nurse(n)} would work too many days in a row")
        elif v[0] == "cap-night":
            out.append(f"{W.nurse(n)} would work too many nights in a row")
        elif v[0] == "maxtotal":
            out.append(f"{W.nurse(n)} would exceed the contract")
        else:
            out.append(" ".join(v))
    return list(dict.fromkeys(out))


def groups(pb, com, w):
    """commitments of a reason other than w, by day and published duty: [((day, duty), [nurses])]"""
    G = collections.OrderedDict()
    for e in sorted(
        (e for e in com if e != w),
        key=lambda e: (pb.day(e), e[0], (pb.s0.get(e[1:]) or (99, 0)) if e[0] == "c" else e[2:]),
    ):
        key = (e[2], (pb.s0.get(e[1:]) or (None,))[0]) if e[0] == "c" else (e[1], ("staffing",) + e[2:])
        G.setdefault(key, []).append(e)
    return list(G.items())


def listed(v):
    return v[0] if len(v) == 1 else ", ".join(v[:-1]) + " and " + v[-1]


def names_of(W, E, names=4):
    who = [W.nurse(n) for n in dict.fromkeys(e[1] for e in E)]
    return f"{len(who)} nurses" if len(who) > names else listed(who)


def reason_words(pb, com, w, names=4):
    """the commitments, one of which would have to give way, one sentence per day"""
    W = Words(pb)
    I = pb.inst
    out = {}
    for (d, s), E in groups(pb, com, w):
        D = out.setdefault(d, ([], {}))
        many = "s" if len(E) > 1 else ""
        if isinstance(s, tuple):
            D[1].setdefault(s[2], []).append(
                (I.shifts[s[1]].lower(), E[0][4] if len(E[0]) > 4 else pb.level[E[0][1:4]])
            )
        else:
            D[0].append(
                (f"the day{many} off" if s is None else f"the {I.shifts[s].lower()} shift{many}")
                + " of "
                + names_of(W, E, names)
            )
    for d, (a, b) in out.items():
        for k, v in b.items():
            a.append(f"the {W.skill(k, 2)} planned on the " + listed([f"{s} shift ({m})" for s, m in v]))
    return [f"{W.day(d)}, " + ", ".join(a) for d, (a, _) in out.items()]


def rules_words(pb, p):
    """the rules of a proof that needs no other commitment, those of the same kind and day together"""
    W = Words(pb)
    I = pb.inst
    G, out = collections.OrderedDict(), []
    for t in sorted(
        (t for t in p if t[0] not in ("c", "t", "one")),
        key=lambda t: (("min", "abs").index(t[0]) if t[0] in ("min", "abs") else 2, str(t)),
    ):
        G.setdefault((t[0], t[2]) if t[0] in ("abs", "succ") else t, []).append(t)
    for k, E in G.items():
        who = names_of(W, E) if k[0] in ("abs", "succ") else None
        many = len({e[1] for e in E}) > 1
        out.append(
            f"{who} {'are' if many else 'is'} absent on {W.day(k[1])}"
            if k[0] == "abs"
            else (
                f"{who} {'need' if many else 'needs'} rest between {W.day(k[1] - 1)} and {W.day(k[1])}"
                if k[0] == "succ"
                else W.rule(E[0])
            )
        )
    return [t[0].upper() + t[1:] for t in out]


def card(pb, r, reasons, prices):
    """lines of text for the whole repair"""
    W = Words(pb)
    C = changes(pb, r.roster)
    absent = sorted(set(c for c in pb.sc.absent if c in pb.s0))
    out = []
    for n in sorted({n for n, _ in absent}):
        out.append(f"{W.nurse(n)} is absent on {', '.join(W.day(d) for m, d in absent if m == n)}.")
    out.append(
        f"The repair changes {len(C)} commitments of {len({w[1] for w in C if w[0] == 'c'})} nurses at a cost of {r.cost}, and no roster costs less."
    )
    for w, q, p in zip(C, reasons, prices):
        out.append("")
        out.append(W.change(w, r.roster) + ".")
        if w[0] == "c":
            out.append("  Otherwise " + " and ".join(role_words(pb, r.roster, w)) + ".")
        com = [e for e in q["proof"] if e[0] in "ct"]
        g = reason_words(pb, com, w)
        if g:
            out.append(
                f"  To spare it, one of these {len(com) - 1} commitments must give way."
                if len(com) > 2
                else "  To spare it, this commitment must give way."
            )
            out += [f"    {t}." for t in g]
        else:
            out.append("  Nothing that the others give up can avoid it.")
            out += [f"    {t}." for t in rules_words(pb, q["proof"])]
        if p["kind"] == "choice":
            D = [e for e in changes(pb, p["roster"]) if e not in C]
            out.append(
                "  Another repair avoids it at the same cost. "
                + ". ".join(W.change(e, p["roster"]) for e in D)
                + "."
            )
        elif p["kind"] == "forced":
            out.append(f"  Without it, the cheapest repair costs {p['cost']} instead of {r.cost}.")
        elif p["kind"] == "rules":
            out.append("  No roster exists without it.")
        out.append(f"  Proof of {len(q['proof'])} lines, checked by addition.")
    return out
