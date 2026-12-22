"""E3 explanations. Query = all commitments P; background = R + absence + fixed past + all target
units (planned staffing). If the background alone is unsatisfiable, targets are dropped (flag).
Algorithms: CG-MUS (deletion, farthest-from-absence first, core refinement), DEL (deletion in
natural order, no refinement = MUSX-like, counted), pysat MUSX, QuickXplain with the locality
order (closest to the absence preferred), OptUx smallest MUS (time-limited by the caller).
Every MUS is verified: unsatisfiable, and each element removal satisfiable."""
from __future__ import annotations
import time
from oracle import Oracle
import cg


def build(pb, tl=None):
    """tl: wall-clock limit of the setup check (are the targets compatible with the hard rules?);
    returns (None, None) when it is exceeded."""
    orc = Oracle(pb, targets_hard=True, targets=False)
    orc.deadline = None if tl is None else time.time() + tl
    try:
        sat, _ = orc.solve([])
    except TimeoutError:
        orc.close()
        return None, None
    orc.deadline = None
    flag = False
    if not sat:
        orc.close()
        orc = Oracle(pb, targets=False)
        flag = True
    return orc, flag


def verify(orc, mus, budget=300000):
    """unsatisfiable? minimal (each removal satisfiable)? None when a test exceeds the conflict budget."""
    calls0 = orc.calls
    sat, _ = orc.solve(mus, budget)
    if sat:
        orc.calls = calls0
        return False, False
    unsat = None if sat is None else True
    minimal = True
    for e in mus:
        r, _ = orc.solve([x for x in mus if x != e], budget)
        if r is False:
            minimal = False
            break
        if r is None:
            minimal = None
    orc.calls = calls0
    return unsat, minimal


def hard_str(e):
    return e[0] + ":" + ",".join(str(x) for x in e[1:])


def hard_infeasible(pb, tl=60):
    """True when the hard rules alone (no commitments, no targets) are unsatisfiable; None if undecided within tl."""
    orc = Oracle(pb, commitments=False, targets=False)
    orc.deadline = time.time() + tl
    try:
        return orc.solve([])[0] is False
    except TimeoutError:
        return None
    finally:
        orc.close()


def hard_mus(pb, tl=60, algo="DEL"):
    """MUS of hard-rule groups (Oracle hard_groups) for a scenario whose hard rules are infeasible even without the
    staffing targets. algo: DEL (deletion), CG-MUS (deletion with core refinement), QX. Wall-clock limit tl."""
    orc = Oracle(pb, commitments=False, targets=False, hard_groups=True)
    t = time.time()
    orc.deadline = t + tl
    P = list(orc.soft)
    base = dict(scenario=pb.sc.sid, n_query=len(P), hard_infeasible=True)
    try:
        sat, core = orc.solve(P)
        if sat:
            return dict(base, algo=algo, status="consistent", time=time.time() - t)
        if algo == "QX":
            mus = quickxplain(orc, P, t + tl)
        elif algo == "CG-MUS":
            mus = cg.minimise(orc, core, None, {}, "given")
        else:
            mus = deletion_plain(orc, core)
        dt, calls = time.time() - t, orc.calls
        orc.deadline = None
        unsat, minimal = verify(orc, mus)
    except TimeoutError:
        orc.close()
        return dict(base, algo=algo, status="timeout", time=tl, oracle_calls=orc.calls)
    orc.close()
    kinds = sorted({e[0] for e in mus})
    return dict(base, algo=algo, status="MUS", size=len(mus), time=dt, oracle_calls=calls, verified_unsat=unsat,
                verified_minimal=minimal, n_nurses_in_mus=len({e[1] for e in mus if e[0] != "min"}),
                reason_groups=len(mus), rule_kinds=" ".join(kinds), mus=" ".join(hard_str(e) for e in mus))


def deletion_plain(orc, core):
    cur = list(core)
    i = 0
    while i < len(cur):
        trial = cur[:i] + cur[i + 1:]
        if orc.solve(trial)[0]:
            i += 1
        else:
            cur = trial
    return cur


def quickxplain(orc, elems, deadline=None):
    """Junker's QuickXplain; elems ordered by preference (earlier = more preferred to keep in the explanation).
    deadline: wall-clock time after which TimeoutError is raised."""
    def consistent(s):
        if deadline is None:
            return orc.solve(list(s))[0]
        if time.time() > deadline:
            raise TimeoutError
        r = orc.solve(list(s), interrupt_after=deadline - time.time())[0]
        if r is None:
            raise TimeoutError
        return r

    def qx(B, delta, C):
        if delta and not consistent(B):
            return []
        if len(C) == 1:
            return list(C)
        k = len(C) // 2
        C1, C2 = C[:k], C[k:]
        D2 = qx(B + C1, C1, C2)
        D1 = qx(B + D2, D2, C1)
        return D1 + D2

    if consistent(elems):
        return None
    return qx([], [], list(elems))


def run_all(pb, with_optux=None, tl=None, musx_runner=None):
    """tl: time limit of QX and MUSX (None = unbounded, as in the runs before 12 Dec 01:00);
    musx_runner(W, solver) -> dict(status, time[, idx]) runs MUSX in a child process with that limit."""
    out = []
    if hard_infeasible(pb, tl or 60):
        # the hard rules alone are infeasible: the explanation is a MUS of hard-rule groups (same algorithms)
        out = [hard_mus(pb, tl or 60, a) for a in ("CG-MUS", "DEL", "QX")]
        return out + [dict(scenario=pb.sc.sid, algo=a, status="n/a", hard_infeasible=True) for a in ("MUSX", "OptUx")]
    orc, flag = build(pb, tl)
    if orc is None:
        # the setup check alone exceeded the limit: every algorithm is reported as a timeout
        return [dict(scenario=pb.sc.sid, algo=a, status="timeout", time=tl, note="setup check exceeded the limit")
                for a in ("CG-MUS", "DEL", "QX", "MUSX", "OptUx")]
    P = list(orc.soft)
    sat, core = orc.solve(P)
    base = dict(scenario=pb.sc.sid, n_query=len(P), targets_dropped=flag)
    if sat:
        orc.close()
        return [dict(base, algo="none", status="consistent")]
    for algo in ("CG-MUS", "DEL", "QX"):
        orc.calls = 0
        t = time.time()
        if algo in ("CG-MUS", "DEL"):
            # same wall-clock limit tl as QX / MUSX / OptUx (TimeoutError from the oracle past the deadline)
            orc.deadline = None if tl is None else t + tl
            try:
                sat, core = orc.solve(P)
                mus = cg.minimise(orc, core, pb, {}, "far") if algo == "CG-MUS" else deletion_plain(orc, core)
            except TimeoutError:
                out.append(dict(base, algo=algo, status="timeout", time=tl, oracle_calls=orc.calls))
                continue
            finally:
                orc.deadline = None
        else:
            try:
                mus = quickxplain(orc, sorted(P, key=pb.dist), None if tl is None else t + tl)
            except TimeoutError:
                out.append(dict(base, algo=algo, status="timeout", time=tl, oracle_calls=orc.calls))
                continue
        dt, calls = time.time() - t, orc.calls
        unsat, minimal = verify(orc, mus)
        out.append(dict(base, algo=algo, status="MUS", size=len(mus), time=dt, oracle_calls=calls, verified_unsat=unsat,
                        verified_minimal=minimal, n_nurses_in_mus=len({e[1] for e in mus}),
                        max_dist=max(pb.dist(e) for e in mus), mus=" ".join(f"{e[1]}:{e[2]}" for e in mus)))
    # pysat MUSX (reference implementation)
    from pysat.examples.musx import MUSX
    from pysat.formula import WCNF
    W = WCNF()
    for c in orc.hard:
        W.append(c)
    if not flag:
        pass
    for e in P:
        W.append([orc.sel[e]], weight=1)
    t = time.time()
    import os
    msolver = os.environ.get("MUSX_SOLVER", "m22")       # PySAT default; g4 on retry after a native crash
    if musx_runner is not None:
        r = musx_runner(W, msolver)
        if r is None or r.get("idx") is None:
            out.append(dict(base, algo="MUSX", status="timeout", sat_solver=msolver, time=tl))
            idx = None
        else:
            idx = r["idx"]
    else:
        with MUSX(W, solver=msolver, verbosity=0) as mx:
            idx = mx.compute()
    if idx is not None:
        mus = [P[i - 1] for i in idx]
        unsat, minimal = verify(orc, mus)
        out.append(dict(base, algo="MUSX", status="MUS", sat_solver=msolver, size=len(mus), time=time.time() - t, oracle_calls=None,
                        verified_unsat=unsat, verified_minimal=minimal, n_nurses_in_mus=len({e[1] for e in mus}),
                        max_dist=max(pb.dist(e) for e in mus), mus=" ".join(f"{e[1]}:{e[2]}" for e in mus)))
    if with_optux is not None:
        r = with_optux(W, P)
        if r.get("mus") is not None:
            mus = r.pop("mus")
            unsat, minimal = verify(orc, mus)
            r.update(verified_unsat=unsat, verified_minimal=minimal, size=len(mus),
                     n_nurses_in_mus=len({e[1] for e in mus}), max_dist=max(pb.dist(e) for e in mus),
                     mus=" ".join(f"{e[1]}:{e[2]}" for e in mus))
        out.append(dict(base, algo="OptUx", **r))
    orc.close()
    return out
