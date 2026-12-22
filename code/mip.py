"""Repair methods without constraint programming (state of practice), same rules R, same checker and cost.
MIP (integer programming, as in Moz and Pato 2004/2007 and Wickert, Smet and Vanden Berghe 2019, who use CPLEX),
here solved with open-source MIP solvers through OR-Tools' linear solver wrapper (HiGHS, SCIP, CBC):
  MIP-full / MIP-abs / MIP-f2l / MIP-f2e : deviation objective (our weights) over the horizon strategies of
                                           Wickert et al. (all days >= t0 / absence days / first-to-last absence
                                           day / first absence day to the end), other nurse-days kept;
  MIP-MP   : Moz and Pato objective (number of changed nurse-days);
  MIP-FAIR : convex per-nurse penalty (Wolbeck et al. 2020), exact piecewise-linear form.
VNS-free local search (Wickert-style VND) from the greedy repair, penalising hard violations:
  VND-G    : N1 change one nurse-day (off / another shift-skill), N2 swap two nurses on one day,
             first improvement, restarts the neighbourhood list after each improvement.
Manual practice is the greedy rule GRD (code/greedy.py)."""
from __future__ import annotations
import time
import inrc2


def build(pb, free=None, objective="w", solver="HIGHS"):
    from ortools.linear_solver import pywraplp
    I, sc, s0 = pb.inst, pb.sc, pb.s0
    S = pywraplp.Solver.CreateSolver(solver)
    N, D, Sh = I.N, I.n_days, len(I.shifts)
    x, y, w = {}, {}, {}
    absent = set(sc.absent)
    for n in range(N):
        for d in range(D):
            ys = []
            for s in range(Sh):
                xs = []
                for k in sorted(I.nurse_skills[n]):
                    v = S.BoolVar("")
                    x[n, d, s, k] = v
                    xs.append(v)
                yv = S.BoolVar("")
                S.Add(yv == sum(xs))
                y[n, d, s] = yv
                ys.append(yv)
            wv = S.BoolVar("")
            S.Add(wv == sum(ys))
            w[n, d] = wv
            if (n, d) in absent:
                S.Add(wv == 0)
    cnt = {}
    for (d, s, k), mn in I.req_min.items():
        cnt[d, s, k] = sum(x[n, d, s, k] for n in range(N) if (n, d, s, k) in x)
        if mn > 0:
            S.Add(cnt[d, s, k] >= mn)
    for n in range(N):
        c, h = I.contract[n], I.hist[n]
        wp, sp = inrc2.hist_prefix(I, n)
        for (a, b) in I.forbidden:
            if wp[0] == 1 and sp[0] == a:
                S.Add(y[n, 0, b] == 0)
            for d in range(D - 1):
                S.Add(y[n, d, a] + y[n, d + 1, b] <= 1)
        C = c["maximumNumberOfConsecutiveWorkingDays"]
        pre = wp[1] if wp[0] == 1 else 0
        seq = [None] * pre + [w[n, d] for d in range(D)]
        for e in range(C, len(seq)):
            win = seq[e - C:e + 1]
            if win[-1] is None:
                continue
            S.Add(sum(v for v in win if v is not None) <= sum(1 for v in win if v is not None) - 1)
        S.Add(sum(w[n, d] for d in range(D)) <= c["maximumNumberOfAssignments"] - h["numberOfAssignments"])
    import disrupt
    ex = getattr(sc, "extra", None)
    if ex:
        for (n, d, s_) in ex["forbid_shift"]:
            S.Add(y[n, d, s_] == 0)
        for n in range(N):
            for win in disrupt.windows(I, sc, n):
                days = [d for d in win[1] if d is not None]
                lits = [w[n, d] if win[0] == "w" else y[n, d, win[2]] for d in days]
                S.Add(sum(lits) <= len(lits) - 1)
    for n in range(N):
        for d in range(sc.t0):
            a = s0.get((n, d))
            if a is None:
                S.Add(w[n, d] == 0)
            else:
                S.Add(x[n, d, a[0], a[1]] == 1)
    keep = {}
    for (n, d) in pb.commit:
        a = s0.get((n, d))
        keep[(n, d)] = x[n, d, a[0], a[1]] if a else (1 - w[n, d])
        if free is not None and (n, d) not in free:
            S.Add(keep[(n, d)] == 1)
    short = []
    for (d, s, k), p in pb.level.items():
        mn = I.req_min[(d, s, k)]
        if p > mn:
            sh = S.IntVar(0, p - mn, "")
            S.Add(sh >= p - cnt[d, s, k])
            short.append(sh)
    big = pb.WT if objective == "w" else 10 ** 7
    if objective == "w":
        obj = sum(pb.commit[c] * (1 - v) for c, v in keep.items())
    elif objective == "unit":
        obj = sum((1 - v) for v in keep.values())
    else:
        obj = 0
        by_n = {}
        for (n, d), v in keep.items():
            by_n.setdefault(n, []).append((pb.commit[(n, d)], v))
        for n, lst in by_n.items():
            ub = sum(a for a, _ in lst)
            cn = sum(a * (1 - v) for a, v in lst)
            z = S.NumVar(0, ub * (ub + 1) / 2, "")
            for j in range(1, ub + 1):
                S.Add(z >= j * cn - j * (j - 1) / 2)
            obj += z
    S.Minimize(obj + big * sum(short))
    return S, x


def solve(pb, tl=60, free=None, objective="w", solver="HIGHS", threads=1):
    from ortools.linear_solver import pywraplp
    t0 = time.time()
    S, x = build(pb, free, objective, solver)
    tb = time.time() - t0
    S.SetTimeLimit(int(max(1, tl - tb) * 1000))
    try:
        S.SetNumThreads(threads)
    except Exception:
        pass
    st = S.Solve()
    dt = time.time() - t0
    status = {pywraplp.Solver.OPTIMAL: "optimal", pywraplp.Solver.FEASIBLE: "feasible",
              pywraplp.Solver.INFEASIBLE: "infeasible"}.get(st, "timeout")
    o = dict(status=status, time=dt, time_build=tb, solver=solver)
    if st in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        R = {(n, d): (s, k) for (n, d, s, k), v in x.items() if v.solution_value() > 0.5}
        o.update(obj=S.Objective().Value())
        try:
            o["lb"] = S.Objective().BestBound()
        except Exception:
            pass
        return o, R
    return o, None


def strategy_free(pb, strategy):
    days = sorted({d for (_, d) in pb.sc.absent if d >= pb.sc.t0}) or pb.sc.block
    f, l = days[0], days[-1]
    if strategy == "full":
        return None
    if strategy == "abs":
        return {(n, d) for (n, d) in pb.commit if d in set(days)}
    if strategy == "f2l":
        return {(n, d) for (n, d) in pb.commit if f <= d <= l}
    return {(n, d) for (n, d) in pb.commit if d >= f}


def mip_w(pb, strategy, tl=60, solver="HIGHS"):
    o, R = solve(pb, tl, strategy_free(pb, strategy), "w", solver)
    o["method"] = f"MIP-{strategy}" + ("" if solver == "HIGHS" else "-" + solver)
    if o["status"] == "optimal" and strategy != "full":
        o["status"] = "optimal-restricted"
    return o, R


def mip_mp(pb, tl=60, solver="HIGHS"):
    o, R = solve(pb, tl, None, "unit", solver)
    o["method"] = "MIP-MP"
    return o, R


def mip_fair(pb, tl=60, solver="HIGHS"):
    o, R = solve(pb, tl, None, "fair", solver)
    o["method"] = "MIP-FAIR"
    return o, R


# ------------------------------------------------------------------ VND without solver
class _State:
    """roster with incremental hard-violation accounting (coverage deficit + per-nurse rule violations)."""

    def __init__(self, pb, R):
        self.pb, self.I, self.R = pb, pb.inst, dict(R)
        I = self.I
        self.absent = set(pb.sc.absent)
        self.cov = {}
        for (n, d), (s, k) in self.R.items():
            self.cov[(d, s, k)] = self.cov.get((d, s, k), 0) + 1
        self.nv = {n: self._nurse_viol(n) for n in range(I.N)}

    def _nurse_viol(self, n):
        I, R = self.I, self.R
        c, h = I.contract[n], I.hist[n]
        wp, sp = inrc2.hist_prefix(I, n)
        v = 0
        days = [R.get((n, d)) for d in range(I.n_days)]
        prev = sp[0] if wp[0] == 1 else None
        for d, a in enumerate(days):
            cur = a[0] if a else None
            if prev is not None and cur is not None and (prev, cur) in I.forbidden:
                v += 1
            if a is not None and ((n, d) in self.absent or a[1] not in I.nurse_skills[n]):
                v += 1
            prev = cur
        run = wp[1] if wp[0] == 1 else 0
        C = c["maximumNumberOfConsecutiveWorkingDays"]
        for a in days:
            run = run + 1 if a else 0
            if run > C:
                v += 1
        tot = h["numberOfAssignments"] + sum(1 for a in days if a)
        v += max(0, tot - c["maximumNumberOfAssignments"])
        return v

    def deficit_cells(self, cells):
        return sum(max(0, self.I.req_min[c] - self.cov.get(c, 0)) for c in cells)

    def total_viol(self):
        return sum(self.nv.values()) + sum(max(0, m - self.cov.get(c, 0)) for c, m in self.I.req_min.items())

    def set(self, n, d, a):
        old = self.R.get((n, d))
        if old is not None:
            self.cov[(d,) + old] -= 1
            del self.R[(n, d)]
        if a is not None:
            self.R[(n, d)] = a
            self.cov[(d,) + a] = self.cov.get((d,) + a, 0) + 1
        self.nv[n] = self._nurse_viol(n)
        return old


def vnd(pb, tl=60, big=10 ** 6):
    import greedy
    t0 = time.time()
    _, R0 = greedy.run(pb)
    st = _State(pb, R0)
    I = pb.inst
    opts = lambda n: [None] + [(s, k) for s in range(len(I.shifts)) for k in sorted(I.nurse_skills[n])]
    days = list(range(pb.sc.t0, I.n_days))

    def score():
        c = pb.cost(st.R)
        return big * st.total_viol() + c["cost"]
    cur = score()
    t_first, moves = (time.time() - t0) if st.total_viol() == 0 else None, 0
    improved = True
    while improved and time.time() - t0 < tl:
        improved = False
        # N1: change one nurse-day (deficit days first)
        order = sorted(days, key=lambda d: -st.deficit_cells([(d, s, k) for s in range(len(I.shifts)) for k in range(len(I.skills))]))
        for d in order:
            if time.time() - t0 > tl:
                break
            for n in range(I.N):
                if (n, d) in st.absent:
                    continue
                old = st.R.get((n, d))
                for a in opts(n):
                    if a == old:
                        continue
                    st.set(n, d, a)
                    sc_ = score()
                    if sc_ < cur:
                        cur, improved, moves = sc_, True, moves + 1
                        if t_first is None and st.total_viol() == 0:
                            t_first = time.time() - t0
                        break
                    st.set(n, d, old)
                if improved:
                    break
            if improved:
                break
        if improved:
            continue
        # N2: swap two nurses on one day
        for d in order:
            if time.time() - t0 > tl:
                break
            for n in range(I.N):
                for m in range(n + 1, I.N):
                    a, b = st.R.get((n, d)), st.R.get((m, d))
                    if a == b or (n, d) in st.absent or (m, d) in st.absent:
                        continue
                    st.set(n, d, b)
                    st.set(m, d, a)
                    sc_ = score()
                    if sc_ < cur:
                        cur, improved, moves = sc_, True, moves + 1
                        if t_first is None and st.total_viol() == 0:
                            t_first = time.time() - t0
                        break
                    st.set(n, d, a)
                    st.set(m, d, b)
                if improved:
                    break
            if improved:
                break
    feas = st.total_viol() == 0
    o = dict(method="VND-G", status="feasible" if feas else "unresolved", time=time.time() - t0, time_first=t_first,
             moves=moves, residual_violations=st.total_viol())
    return o, (st.R if feas else None)
