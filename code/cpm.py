"""CP-SAT methods: published roster s0, B2 full re-optimisation, B3 deviation model, B4 LNS windows."""
from __future__ import annotations
import time
from ortools.sat.python import cp_model
import inrc2
import model as MD


def add_R(M):
    """extra hard rules of R not in model.Model: max consecutive working days, max total assignments."""
    I, m = M.inst, M.m
    for n in range(I.N):
        c, h = I.contract[n], I.hist[n]
        wp, _ = inrc2.hist_prefix(I, n)
        C = c["maximumNumberOfConsecutiveWorkingDays"]
        pre = wp[1] if wp[0] == 1 else 0
        seq = [None] * pre + [M.w[n, d] for d in range(I.n_days)]
        for e in range(C, len(seq)):
            win = seq[e - C:e + 1]
            if win[-1] is None:
                continue
            m.AddBoolOr([v.Not() for v in win if v is not None])
        m.Add(sum(M.w[n, d] for d in range(I.n_days)) <= c["maximumNumberOfAssignments"] - h["numberOfAssignments"])


def publish(inst, tl=300, workers=8, seed=0):
    M = MD.Model(inst, soft=True)
    add_R(M)
    M.m.Minimize(M.cost_expr())
    S = MD.solver(tl, workers, seed)
    st = S.Solve(M.m)
    return S, st, M


def _scenario_model(pb, soft_quality=False, free=None):
    """hard R + absence + fixed past; free: set of (n,d) allowed to deviate (others kept as commitments)."""
    I, sc, s0 = pb.inst, pb.sc, pb.s0
    M = MD.Model(I, soft=soft_quality, absent=sc.absent)
    add_R(M)
    import disrupt
    ex = getattr(sc, "extra", None)
    if ex:
        for (n, d, s_) in ex["forbid_shift"]:
            M.m.Add(M.y[n, d, s_] == 0)
        for n in range(I.N):
            for win in disrupt.windows(I, sc, n):
                days = [d for d in win[1] if d is not None]
                M.m.AddBoolOr([(M.w[n, d] if win[0] == "w" else M.y[n, d, win[2]]).Not() for d in days])
    for n in range(I.N):
        for d in range(sc.t0):
            a = s0.get((n, d))
            if a is None:
                M.m.Add(M.w[n, d] == 0)
            else:
                M.m.Add(M.x[n, d, a[0], a[1]] == 1)
    keep = {}
    for (n, d) in pb.commit:
        a = s0.get((n, d))
        lit = M.x[n, d, a[0], a[1]] if a else M.w[n, d].Not()
        keep[(n, d)] = lit
        if free is not None and (n, d) not in free:
            M.m.Add(lit == 1)
    relaxed = []
    for c, p in pb.level.items():
        mn = I.req_min[c]
        if p > mn:
            r = M.m.NewIntVar(0, p - mn, "")
            M.m.Add(r >= p - M.cnt[c])
            relaxed.append(r)
    return M, keep, relaxed


TRACE = bool(__import__("os").environ.get("TRACE_ANYTIME"))   # timing campaign only: anytime trace of CP-SAT


class _Trace(cp_model.CpSolverSolutionCallback):
    def __init__(self, t0):
        super().__init__()
        self.t0, self.pts = t0, []

    def on_solution_callback(self):
        self.pts.append((time.time() - self.t0, self.ObjectiveValue(), self.BestObjectiveBound()))


def _solve(M, tl, workers, seed, hint):
    if hint is not None:
        M.hint(hint)
    S = MD.solver(tl, workers, seed)
    t = time.time()
    if TRACE:
        cb = _Trace(t)
        st = S.Solve(M.m, cb)
        S.trace_pts = cb.pts
    else:
        st = S.Solve(M.m)
    return S, st, time.time() - t


def _status(st):
    return {cp_model.OPTIMAL: "optimal", cp_model.FEASIBLE: "feasible", cp_model.INFEASIBLE: "infeasible"}.get(st, "timeout")


def b3(pb, tl=60, workers=8, seed=0, keep_extra=(), impose=(), hint=None):
    """CP-SAT deviation model. keep_extra: commitments forced kept; impose: (n, d, (s,k)|None) imposed."""
    M, keep, relaxed = _scenario_model(pb)
    for c in keep_extra:
        M.m.Add(keep[c] == 1)
    for (n, d, a) in impose:
        if a is None:
            M.m.Add(M.w[n, d] == 0)
        else:
            M.m.Add(M.x[n, d, a[0], a[1]] == 1)
    M.m.Minimize(sum(pb.commit[c] * v.Not() for c, v in keep.items()) + pb.WT * sum(relaxed))
    S, st, t = _solve(M, tl, workers, seed, pb.s0 if hint is None else hint)
    o = dict(method="B3", status=_status(st), time=t)
    if TRACE:
        o["trace"] = [(a, int(b), int(c)) for a, b, c in getattr(S, "trace_pts", [])]
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        o.update(obj=int(S.ObjectiveValue()), lb=int(S.BestObjectiveBound()))
        return o, M.extract(S)
    return o, None


def b2(pb, tl=60, workers=8, seed=0):
    """full re-optimisation: s0 quality objective + WT per relaxed target unit, no change term."""
    M, keep, relaxed = _scenario_model(pb, soft_quality=True)
    M.m.Minimize(M.cost_expr() + pb.WT * sum(relaxed))
    S, st, t = _solve(M, tl, workers, seed, None)
    o = dict(method="B2", status=_status(st), time=t)
    if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        R = M.extract(S)
        o.update(quality_cost=inrc2.evaluate(pb.inst, R)[1])
        return o, R
    return o, None


def b4(pb, tl=60, workers=8, seed=0, Ds=(1, 2, 4, 8, None)):
    """LNS: free only nurse-days within +-D days of the absence block (d >= t0); stop at first feasible window."""
    t0 = time.time()
    b0, b1 = pb.sc.block[0], pb.sc.block[-1]
    for D in Ds:
        left = tl - (time.time() - t0)
        if left <= 0:
            break
        free = None if D is None else {(n, d) for (n, d) in pb.commit if b0 - D <= d <= b1 + D}
        M, keep, relaxed = _scenario_model(pb, free=free)
        M.m.Minimize(sum(pb.commit[c] * v.Not() for c, v in keep.items()) + pb.WT * sum(relaxed))
        ts = time.time() - t0
        S, st, t = _solve(M, left, workers, seed, pb.s0)
        if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            o = dict(method="B4", status=_status(st) if D is None else ("window-" + _status(st)),
                     window=("all" if D is None else D), time=time.time() - t0, obj=int(S.ObjectiveValue()))
            if TRACE:       # bound of a window model is not a bound of the problem: ub only
                o["trace"] = [(ts + a, int(b), None) for a, b, c in getattr(S, "trace_pts", [])]
            return o, M.extract(S)
        if st != cp_model.INFEASIBLE:
            return dict(method="B4", status="timeout", window=D, time=time.time() - t0), None
    return dict(method="B4", status="unresolved", time=time.time() - t0), None
