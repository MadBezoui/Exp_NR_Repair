"""Methods from the rerostering and explanation literature, re-implemented on our model (same rules R,
same checker; every repair cost is recomputed under our weights).
  IP-W-full / IP-W-abs / IP-W-f2l / IP-W-f2e : horizon strategies of Wickert, Smet & Vanden Berghe (2019):
      re-optimise all days >= t0 / only the absence days / first to last absence day / first absence day
      to the end; other nurse-days keep their published assignment. Solved with CP-SAT (CPLEX in the paper).
  IP-MP : Moz & Pato (2004) objective, number of changed assignments (unit weights), CP-SAT.
  FAIR  : Wolbeck, Kliewer & Marques (2020) fair change penalisation: convex per-nurse penalty
          sum_n c_n (c_n + 1) / 2 on the weighted changes c_n of nurse n, CP-SAT.
  VND   : variable neighbourhood descent from the first feasible LNS window repair: N1 revert one changed
          nurse-day to its published value, N2 swap the assignments of two nurses on one day, first improvement.
  MARCO : MUS/MCS enumeration on the query P with a map solver (Liffiton et al. 2016), time limited.
  LBX   : MCS enumeration (PySAT LBX), time limited; reports the number and cheapest weighted MCS.
"""
from __future__ import annotations
import time
from ortools.sat.python import cp_model
import cpm, model as MD


def _cp(pb, tl, workers, free=None, objective="w"):
    M, keep, relaxed = cpm._scenario_model(pb, free=free)
    if objective == "w":
        obj = sum(pb.commit[c] * v.Not() for c, v in keep.items())
    elif objective == "unit":
        obj = sum(v.Not() for v in keep.values())
    else:                                       # fair: convex per nurse
        obj = 0
        by_n = {}
        for (n, d), v in keep.items():
            by_n.setdefault(n, []).append((pb.commit[(n, d)], v))
        for n, lst in by_n.items():
            ub = sum(w for w, _ in lst)
            c = M.m.NewIntVar(0, ub, "")
            M.m.Add(c == sum(w * v.Not() for w, v in lst))
            sq = M.m.NewIntVar(0, ub * ub, "")
            M.m.AddMultiplicationEquality(sq, [c, c])
            obj += sq + c                             # 2 x c(c+1)/2
    big = pb.WT if objective == "w" else 10 ** 7          # lost staffing targets stay lexicographically first
    M.m.Minimize(obj + big * sum(relaxed))
    M.hint(pb.s0)
    S = MD.solver(tl, workers, 0)
    t = time.time()
    st = S.Solve(M.m)
    dt = time.time() - t
    status = {cp_model.OPTIMAL: "optimal", cp_model.FEASIBLE: "feasible", cp_model.INFEASIBLE: "infeasible"}.get(st, "timeout")
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return dict(status=status, time=dt, obj=S.ObjectiveValue(), lb_own=S.BestObjectiveBound()), M.extract(S)
    return dict(status=status, time=dt), None


def ip_w(pb, strategy, tl=60, workers=8):
    days = sorted({d for (_, d) in pb.sc.absent}) or pb.sc.block
    f, l = days[0], days[-1]
    if strategy == "full":
        free = None
    elif strategy == "abs":
        free = {(n, d) for (n, d) in pb.commit if d in set(days)}
    elif strategy == "f2l":
        free = {(n, d) for (n, d) in pb.commit if f <= d <= l}
    else:
        free = {(n, d) for (n, d) in pb.commit if d >= f}
    o, R = _cp(pb, tl, workers, free)
    o["method"] = "IP-W-" + strategy
    if o["status"] == "optimal" and free is not None:
        o["status"] = "optimal-restricted"            # optimal for the restricted horizon only
    return o, R


def ip_mp(pb, tl=60, workers=8):
    o, R = _cp(pb, tl, workers, None, "unit")
    o["method"] = "IP-MP"
    return o, R


def fair(pb, tl=60, workers=8):
    o, R = _cp(pb, tl, workers, None, "fair")
    o["method"] = "FAIR"
    if R is not None:
        ch = {}
        for (n, d) in pb.commit:
            if R.get((n, d)) != pb.s0.get((n, d)):
                ch[n] = ch.get(n, 0) + 1
        o["max_changes_per_nurse"] = max(ch.values(), default=0)
        o["nurses_changed"] = len(ch)
    return o, R


def vnd(pb, tl=60, workers=8):
    t0 = time.time()
    o, R = cpm.b4(pb, min(tl, 30), workers, 0)
    if R is None:
        return dict(method="VND", status="unresolved", time=time.time() - t0), None
    best = pb.cost(R)["cost"]
    t_first = time.time() - t0
    trace = [(t_first, best, None)]
    improved, moves = True, 0
    I = pb.inst
    while improved and time.time() - t0 < tl:
        improved = False
        changed = [c for c in pb.commit if R.get(c) != pb.s0.get(c)]
        for c in changed:                                      # N1: revert
            R2 = dict(R)
            if pb.s0.get(c) is None:
                R2.pop(c, None)
            else:
                R2[c] = pb.s0[c]
            if not pb.check(R2):
                cc = pb.cost(R2)["cost"]
                if cc < best:
                    R, best, improved, moves = R2, cc, True, moves + 1
                    trace.append((time.time() - t0, best, None))
                    break
            if time.time() - t0 > tl:
                break
        if improved:
            continue
        for (n, d) in changed:                                 # N2: swap with another nurse on that day
            for m in range(I.N):
                if m == n or time.time() - t0 > tl:
                    continue
                a, b = R.get((n, d)), R.get((m, d))
                if a == b:
                    continue
                R2 = dict(R)
                for who, val in ((n, b), (m, a)):
                    if val is None:
                        R2.pop((who, d), None)
                    else:
                        R2[(who, d)] = val
                if not pb.check(R2):
                    cc = pb.cost(R2)["cost"]
                    if cc < best:
                        R, best, improved, moves = R2, cc, True, moves + 1
                        trace.append((time.time() - t0, best, None))
                        break
            if improved:
                break
    return dict(method="VND", status="feasible", time=time.time() - t0, time_first=t_first, moves=moves, trace=trace), R


# ------------------------------------------------------------------ explanation enumeration
def marco(orc, P, weight, tl=30):
    """MARCO-style enumeration: map solver over selection literals; maximal satisfiable seeds give MCSes,
    unsatisfiable seeds are shrunk to MUSes (deletion). Returns counts, sizes and the cheapest MCS found."""
    from pysat.solvers import Solver
    t0 = time.time()
    idx = {e: i + 1 for i, e in enumerate(P)}
    mp = Solver(name="g4")
    mp.add_clause([len(P) + 1])                    # declare the variables
    mp.set_phases(list(idx.values()))
    muses, mcses = [], []
    while time.time() - t0 < tl:
        if not mp.solve():
            break
        neg = {-l for l in mp.get_model() if l < 0}
        seed = [e for e in P if idx[e] not in neg]
        sat, res = orc.solve(seed, 50000)
        if sat is None:
            break
        if sat:                                   # grow to a maximal satisfiable subset
            cur = set(seed)
            for e in P:
                if e in cur or time.time() - t0 > tl:
                    continue
                s2, _ = orc.solve(list(cur | {e}), 20000)
                if s2:
                    cur.add(e)
            C = [e for e in P if e not in cur]
            mcses.append(C)
            mp.add_clause([idx[e] for e in C])
        else:
            cur = list(res)
            i = 0
            while i < len(cur) and time.time() - t0 < tl:
                s2, r2 = orc.solve(cur[:i] + cur[i + 1:], 20000)
                if s2 is False:
                    keep = set(r2)
                    cur = [x for x in cur[:i] + cur[i + 1:] if x in keep] or cur[:i] + cur[i + 1:]
                else:
                    i += 1
            muses.append(cur)
            mp.add_clause([-idx[e] for e in cur])
    mp.delete()
    best = min((sum(weight[e] for e in C) for C in mcses), default=None)
    return dict(algo="MARCO", status="enum", n_mus=len(muses), n_mcs=len(mcses), time=time.time() - t0,
                size=min((len(M) for M in muses), default=None), mus_mean=(sum(map(len, muses)) / len(muses)) if muses else None,
                best_mcs_cost=best)
