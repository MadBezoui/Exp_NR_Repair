"""MIP-SEQ: the four answers of the decision support (Q1 explanation, Q2 certified repair + 3 ranked alternatives,
Q3 forced / discretionary split, Q4 why-not) obtained with integer programming only (HiGHS), as a scheduler
using today's MIP technology would have to build them:
  Q2  repair: MIP deviation model (mip.solve), optimality proved by the MIP solver;
  Q1  explanation of the query P (commitments, staffing targets as rules, dropped if R+T is infeasible): QuickXplain
      (Junker 2004) with a MIP feasibility oracle, elements ordered by distance to the absence (same order as CG);
  Q3  forced test: one MIP per changed commitment with the commitment imposed;
  alternatives: MIP with no-good cuts (keep at least one element of each correction set found);
  Q4  why-not: proposal imposed, QuickXplain-MIP explanation of P minus the proposal's cell, and its optimal cost.
Every answer is timed separately; time limits as for CG."""
from __future__ import annotations
import random, time
import mip


class MipOracle:
    """feasibility of R + absence + past + targets (as rules, optional) + a subset of commitments kept."""

    def __init__(self, pb, targets=True):
        from ortools.linear_solver import pywraplp
        self.pb = pb
        I, sc, s0 = pb.inst, pb.sc, pb.s0
        self.S, self.x = mip.build(pb, None, "w", "HIGHS")
        S = self.S
        # replace the objective by 0 (feasibility); targets as rules
        S.Objective().Clear()
        self.w = {}
        self.targets_dropped = False
        self.calls, self.time = 0, 0.0
        self.extra = []
        if targets:
            cons = []
            for (d, s, k), p in pb.level.items():
                if p > I.req_min[(d, s, k)]:
                    c = S.Constraint(p, S.infinity())
                    for n in range(I.N):
                        if (n, d, s, k) in self.x:
                            c.SetCoefficient(self.x[n, d, s, k], 1)
                    cons.append(c)
            self.tcons = cons
            if self.feasible([]) is False:
                for c in cons:
                    c.SetLb(-S.infinity())
                self.targets_dropped = True
        self.calls = 0
        self.time = 0.0

    def _var(self, e):
        n, d = e[1], e[2]
        a = self.pb.s0.get((n, d))
        if a:
            return self.x[n, d, a[0], a[1]], "lb"
        return [self.x[n, d, s, k] for (nn, dd, s, k) in self.x if nn == n and dd == d], "ub"

    def feasible(self, elems, tl=30, impose=()):
        """True / False / None (time limit)."""
        from ortools.linear_solver import pywraplp
        t = time.time()
        self.calls += 1
        changed = []
        for e in elems:
            v, kind = self._var(e)
            if kind == "lb":
                changed.append((v, v.lb(), v.ub()))
                v.SetLb(1)
            else:
                for u in v:
                    changed.append((u, u.lb(), u.ub()))
                    u.SetUb(0)
        for (n, d, a) in impose:
            u = self.x[n, d, a[0], a[1]]
            changed.append((u, u.lb(), u.ub()))
            u.SetLb(1)
        self.S.SetTimeLimit(int(max(0.2, tl) * 1000))
        self.S.SetNumThreads(1)
        st = self.S.Solve()
        for v, lo, hi in changed:
            v.SetBounds(lo, hi)
        self.time += time.time() - t
        if st in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            return True
        if st == pywraplp.Solver.INFEASIBLE:
            return False
        return None


def quickxplain(orc, P, deadline, impose=()):
    """Junker's QuickXplain over the ordered list P (preferred = kept first). Returns (mus, complete)."""
    state = {"timeout": False}

    def cons(B):
        if time.time() > deadline:
            state["timeout"] = True
            return True
        r = orc.feasible(B, max(0.2, deadline - time.time()), impose)
        if r is None:
            state["timeout"] = True
            return True
        return r

    def qx(B, D, C):
        if D and not cons(B):
            return []
        if len(C) == 1:
            return list(C)
        k = len(C) // 2
        C1, C2 = C[:k], C[k:]
        D2 = qx(B + C1, C1, C2)
        D1 = qx(B + D2, D2, C1)
        return D1 + D2

    if cons(list(P)):
        return None, not state["timeout"]
    res = qx([], [], list(P))
    return res, not state["timeout"]


def run(pb, tl=60, n_alt=3, n_why=1, seed=0):
    import cg
    out = dict(method="MIP-SEQ")
    T0 = time.time()
    # Q2 repair
    o, R = mip.solve(pb, tl, None, "w", "HIGHS")
    out.update(status=o["status"], time_repair=time.time() - T0)
    if R is None:
        out.update(time=time.time() - T0)
        return out, None, {}
    cstar = pb.cost(R)["cost"]
    # Q1 explanation
    t = time.time()
    orc = MipOracle(pb)
    P = sorted(pb.commit, key=lambda c: (pb.dist(("c",) + c), c))
    P = [("c",) + c for c in P]
    mus, complete = quickxplain(orc, P, time.time() + tl)
    out.update(time_expl=time.time() - t, expl_size=(len(mus) if mus else None), expl_complete=complete,
               expl_calls=orc.calls, targets_dropped=orc.targets_dropped)
    # Q3 forced split
    t = time.time()
    viol = [e for e in cg.violated_of(pb, R) if e[0] == "c"]
    forced, undecided = 0, 0
    for e in viol:
        if time.time() - t > 120:
            undecided += 1
            continue
        o2, R2 = mip.solve(pb, 30, None, "w", "HIGHS") if False else (None, None)
        # commitment imposed: free = all, but keep (n,d) fixed -> use the restricted-free mechanism
        free = {c for c in pb.commit if c != (e[1], e[2])}
        o2, R2 = mip.solve(pb, 30, free, "w", "HIGHS")
        if o2["status"] == "infeasible" or (R2 is not None and o2["status"] == "optimal" and pb.cost(R2)["cost"] > cstar):
            forced += 1
        elif o2["status"] not in ("optimal", "infeasible"):
            undecided += 1
    out.update(time_forced=time.time() - t, forced=forced, discretionary=len(viol) - forced - undecided,
               forced_undecided=undecided)
    # alternatives by no-good cuts
    t = time.time()
    alts = []
    found = [set((e[1], e[2]) for e in viol)]
    for i in range(n_alt):
        S, x = mip.build(pb, None, "w", "HIGHS")
        for C in found:
            terms = []
            for (n, d) in C:
                a = pb.s0.get((n, d))
                terms.append(x[n, d, a[0], a[1]] if a else None)
            # keep at least one element of C
            expr = 0
            for (n, d), v in zip(C, terms):
                if v is not None:
                    expr += v
                else:
                    expr += 1 - sum(x[n, d, s, k] for (nn, dd, s, k) in x if nn == n and dd == d)
            S.Add(expr >= 1)
        S.SetTimeLimit(20000)
        S.SetNumThreads(1)
        st = S.Solve()
        from ortools.linear_solver import pywraplp
        if st not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            break
        R2 = {(n, d): (s, k) for (n, d, s, k), v in x.items() if v.solution_value() > 0.5}
        C2 = {c for c in pb.commit if R2.get(c) != pb.s0.get(c)}
        found.append(C2)
        alts.append(dict(rank=i + 2, cost=pb.cost(R2)["cost"], size=len(C2)))
    out.update(time_alt=time.time() - t, alternatives=alts)
    # Q4 why-not (same proposal generator as CG's why-not)
    t = time.time()
    rng = random.Random(seed)
    I = pb.inst
    gaps = [(d,) + pb.s0[(n, d)] for (n, d) in pb.sc.absent if (n, d) in pb.s0]
    cands = [(n, d, s, k) for (d, s, k) in gaps for n in range(I.N)
             if k in I.nurse_skills[n] and (n, d) not in set(pb.sc.absent) and pb.s0.get((n, d)) != (s, k)]
    rng.shuffle(cands)
    why = []
    for (n, d, s, k) in cands[:n_why]:
        tq = time.time()
        Q = [e for e in P if not (e[1] == n and e[2] == d)]
        m2, comp2 = quickxplain(orc, Q, time.time() + tl, impose=[(n, d, (s, k))])
        t_mus = time.time() - tq
        free = None
        S, x = mip.build(pb, None, "w", "HIGHS")
        S.Add(x[n, d, s, k] == 1)
        S.SetTimeLimit(30000)
        S.SetNumThreads(1)
        st = S.Solve()
        why.append(dict(alpha=f"{I.nurses[n]} d{d} {I.shifts[s]}/{I.skills[k]}", size=len(m2) if m2 else (0 if m2 is None else None),
                        complete=comp2, time_mus=t_mus, time=time.time() - tq,
                        cost_alpha=(S.Objective().Value() if st in (0, 1) else None)))
    out.update(time_whynot=time.time() - t, whynot=why)
    out.update(q1_s=out["time_expl"], q2_s=out["time_repair"] + out["time_alt"], q3_s=out["time_repair"] + out["time_forced"],
               q4_s=(why[0]["time"] if why else None), time=time.time() - T0)
    return out, R, {}
