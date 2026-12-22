"""B1 greedy local repair: fill each staffing gap chronologically with the cheapest single feasible move:
cancel a qualified nurse's day off, or move a nurse from a shift above its target. First feasible
(by nurse index) among the cheapest; if no move exists the gap stays (unresolved if below minimum)."""
from __future__ import annotations
import time
import inrc2


def nurse_ok(inst, R, n):
    c, h = inst.contract[n], inst.hist[n]
    wp, sp = inrc2.hist_prefix(inst, n)
    prev = sp[0] if wp[0] == 1 else None
    run = wp[1] if wp[0] == 1 else 0
    tot = h["numberOfAssignments"]
    for d in range(inst.n_days):
        a = R.get((n, d))
        cur = a[0] if a else None
        if prev is not None and cur is not None and (prev, cur) in inst.forbidden:
            return False
        prev = cur
        if a:
            run += 1
            tot += 1
            if run > c["maximumNumberOfConsecutiveWorkingDays"]:
                return False
        else:
            run = 0
    return tot <= c["maximumNumberOfAssignments"]


def run(pb):
    t = time.time()
    I, sc = pb.inst, pb.sc
    import disrupt
    forb = {(n, d): s for (n, d, s) in ((sc.extra or {}).get("forbid_shift") or [])}
    R = {c: a for c, a in pb.s0.items() if c not in set(sc.absent) and not (c in forb and a[0] == forb[c])}
    absent_n = {n for n, d in sc.absent}
    cov = {}
    for (n, d), (s, k) in R.items():
        cov[(d, s, k)] = cov.get((d, s, k), 0) + 1
    target = {c: max(p, I.req_min[c]) for c, p in pb.level.items()}
    moves, unresolved = 0, 0
    for d in range(sc.t0, I.n_days):
        for (dd, s, k) in sorted(c for c in target if c[0] == d):
            while cov.get((d, s, k), 0) < target[(d, s, k)]:
                best = None
                for n in range(I.N):
                    if k not in I.nurse_skills[n] or ((n, d) in set(sc.absent)):
                        continue
                    a = R.get((n, d))
                    if a is None:
                        cost = pb.commit.get((n, d), 0)
                    elif a != (s, k) and cov.get((d,) + a, 0) > target.get((d,) + a, 0):
                        cost = pb.commit.get((n, d), 0)
                    else:
                        continue
                    if best is not None and cost >= best[0]:
                        continue
                    R2 = dict(R)
                    R2[(n, d)] = (s, k)
                    if nurse_ok(I, R2, n) and forb.get((n, d)) != s and not [v for v in disrupt.check(I, sc, {c: a for c, a in R2.items() if c[0] == n}) if f"n{n} " in v + " "]:
                        best = (cost, n, a)
                if best is None:
                    if cov.get((d, s, k), 0) < I.req_min[(d, s, k)]:
                        unresolved += 1
                    break
                _, n, a = best
                if a is not None:
                    cov[(d,) + a] -= 1
                R[(n, d)] = (s, k)
                cov[(d, s, k)] = cov.get((d, s, k), 0) + 1
                moves += 1
    st = "unresolved" if unresolved else "feasible"
    return dict(method="B1", status=st, time=time.time() - t, moves=moves, unresolved_gaps=unresolved), R
