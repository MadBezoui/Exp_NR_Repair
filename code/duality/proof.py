"""Independent check of a proof by addition, with whole numbers only.

A proof is a list of lines (name, multiplier). Every line is rebuilt here from the data of the ward as an inequality
sum a x >= b, without any help from the programs that found the proof, and the lines are added.
  adds_up(pb, proof)      the sum reads  (nothing positive) >= (positive number), so the lines cannot all hold
  pays(pb, proof, q)      commitments may be broken at their price: the sum shows that every repair costs at least total / q
"""

import inrc2

BEFORE = {}


def _before(inst, n):
    """days worked just before day 0 and last shift"""
    wp, sp = inrc2.hist_prefix(inst, n)
    return (wp[1], sp[0]) if wp[0] == 1 else (0, None)


def further(pb, roster):
    """places where a roster breaks a further rule that the published roster respects: [(kind, n, first day, last day)]"""
    I, D = pb.inst, pb.inst.n_days
    kinds = getattr(pb, "further", ())
    absent = {tuple(c) for c in pb.sc.absent}
    out = []

    def single(R, n, d, work):
        """is day d alone, worked between two days off (work) or free between two working days?"""
        return ((n, d) in R) == work and ((n, d - 1) in R) != work and ((n, d + 1) in R) != work

    for n in range(I.N):
        for d in range(1, D - 1):
            if any((n, e) in absent for e in (d - 1, d, d + 1)):
                continue
            for kind, work in (("breaks", False), ("singles", True)):
                if kind in kinds and single(roster, n, d, work) and not single(pb.s0, n, d, work):
                    out.append((kind, n, d - 1, d + 1))
        if "weekends" in kinds and I.contract[n].get("completeWeekends"):
            for d in range(5, D - 1, 7):
                half = lambda R: ((n, d) in R) != ((n, d + 1) in R)
                if (n, d) not in absent and (n, d + 1) not in absent and half(roster) and not half(pb.s0):
                    out.append(("weekends", n, d, d + 1))
    return out


def line(pb, name, cliques=()):
    """({(n, d, s, k): a}, b) of the inequality  sum a x >= b  called 'name', past days replaced by what was worked"""
    I, sc, s0, t0 = pb.inst, pb.sc, pb.s0, pb.sc.t0
    kind = name[0]
    a, b = {}, 0
    shifts = range(len(I.shifts))

    def minus(n, d, which=shifts):
        """subtract the duties of nurse n on day d within the shifts 'which'; returns 1 when a past duty counts"""
        if d >= t0:
            for s in which:
                for k in I.nurse_skills[n]:
                    a[n, d, s, k] = a.get((n, d, s, k), 0) - 1
            return 0
        if d >= 0:
            return 1 if (n, d) in s0 and s0[n, d][0] in which else 0
        run, last = _before(I, n)
        return 1 if -d <= run and (len(which) == len(I.shifts) or (d == -1 and last in which)) else 0

    if kind == "one":
        _, n, d = name
        b = -1 + minus(n, d)
    elif kind == "abs":
        _, n, d = name
        if (n, d) not in {tuple(c) for c in sc.absent}:
            raise ValueError(name)
        minus(n, d)
    elif kind == "req":
        _, n, d, s = name
        if (n, d, s) not in {tuple(c) for c in (sc.extra or {})["forbid_shift"]}:
            raise ValueError(name)
        minus(n, d, (s,))
    elif kind == "succ":
        _, n, d, j = name
        A, B = cliques[j]
        if any((p, q) not in I.forbidden for p in A for q in B):
            raise ValueError(name)
        b = -1 + minus(n, d - 1, A) + minus(n, d, B)
    elif kind == "cons":
        _, n, d = name
        C = I.contract[n]["maximumNumberOfConsecutiveWorkingDays"]
        b = -C + sum(minus(n, e) for e in range(d - C, d + 1))
    elif kind == "dis":
        _, n, d, s = name
        ex = sc.extra
        if s < 0:
            C = max(1, I.contract[n]["maximumNumberOfConsecutiveWorkingDays"] - ex["cap_cons"])
            b = -C + sum(minus(n, e) for e in range(d - C, d + 1))
        else:
            C = ex["cap_night"]
            wp, sp = inrc2.hist_prefix(I, n)
            run = sp[1] if wp[0] == 1 and sp[0] == s else 0
            b = -C + sum(minus(n, e, (s,)) if e >= 0 else int(-e <= run) for e in range(d - C, d + 1))
    elif kind in ("break", "pause", "single", "whole"):
        n, d = name[1:3]
        on = lambda e: (n, e) in s0
        C = I.contract[n]["maximumNumberOfConsecutiveWorkingDays"]
        kinds = pb.further
        days = {
            "break": range(d - 1, d + 2),
            "single": range(d - 1, d + 2),
            "pause": range(d - C - 1, d + 1),
            "whole": range(min(name[2:]), max(name[2:]) + 1),
        }[kind]
        if any((n, e) in {tuple(c) for c in sc.absent} for e in days) or days[0] < 0 or days[-1] >= I.n_days:
            raise ValueError(name)

        def plus(e):
            """add the duties of day e; returns 1 when a past duty counts"""
            if e < t0:
                return int(on(e))
            for s in shifts:
                for k in I.nurse_skills[n]:
                    a[n, e, s, k] = a.get((n, e, s, k), 0) + 1
            return 0

        if kind in ("break", "pause"):
            if "breaks" not in kinds or any(on(e - 1) and not on(e) and on(e + 1) for e in days[1:-1]):
                raise ValueError(name)
            b = (
                -1 + minus(n, d - 1) + minus(n, d + 1) - plus(d)
                if kind == "break"
                else -C + sum(minus(n, e) for e in days)
            )
        elif kind == "single":
            if "singles" not in kinds or (on(d) and not on(d - 1) and not on(d + 1)):
                raise ValueError(name)
            b = minus(n, d) - plus(d - 1) - plus(d + 1)
        else:
            e = name[3]
            if (
                "weekends" not in kinds
                or not I.contract[n].get("completeWeekends")
                or sorted((d % 7, e % 7)) != [5, 6]
                or abs(d - e) != 1
                or on(d) != on(e)
            ):
                raise ValueError(name)
            b = minus(n, d) - plus(e)
    elif kind == "cap":
        n = name[1]
        b = (
            -I.contract[n]["maximumNumberOfAssignments"]
            + I.hist[n]["numberOfAssignments"]
            + sum(minus(n, d) for d in range(I.n_days))
        )
    elif kind in ("min", "t"):
        d, s, k = name[1:4]
        b = I.req_min[d, s, k]
        if kind == "t":
            b = pb.level[d, s, k] if len(name) == 4 else name[4]
            if not I.req_min[d, s, k] < b <= pb.level[d, s, k]:
                raise ValueError(name)
        for n in range(I.N):
            if k in I.nurse_skills[n]:
                a[n, d, s, k] = 1
    elif kind == "c":
        _, n, d = name
        if (n, d) not in pb.commit:
            raise ValueError(name)
        if (n, d) in s0:
            a[(n, d) + tuple(s0[n, d])] = 1
            b = 1
        else:
            minus(n, d)
    else:
        raise ValueError(name)
    return a, b


def total(pb, proof, cliques=()):
    A, b = {}, 0
    for name, m in proof.items():
        if not isinstance(m, int) or m <= 0:
            raise ValueError((name, m))
        a, r = line(pb, name, cliques)
        b += m * r
        for x, v in a.items():
            A[x] = A.get(x, 0) + m * v
    return A, b


def adds_up(pb, proof, cliques=()):
    A, b = total(pb, proof, cliques)
    return b > 0 and all(v <= 0 for v in A.values())


def pays(pb, proof, q, cliques=()):
    """cost that every repair must pay, None when the proof is wrong"""
    A, b = total(pb, proof, cliques)
    if any(v > 0 for v in A.values()):
        return None
    for e, m in proof.items():
        if e[0] == "c" and m > q * pb.commit[e[1], e[2]]:
            return None
        if e[0] == "t" and (len(e) != 4 or m > q * pb.WT):
            return None
    return b / q
