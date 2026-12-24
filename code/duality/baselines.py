"""Other ways to answer "why does this change have to happen?", on the same rules and the same commitments.

  sat   a clashing subset from the SAT solver CaDiCaL, then one test per commitment, farthest from the change first
  iis   irreducible infeasible subset, QuickXplain with one feasibility problem of the integer program per test
  smus  smallest unsatisfiable subset with implicit hitting sets (OptUx of PySAT), in a process of its own
Every function returns dict(build, time, size, minimal, tests). time counts from the end of the construction of the model.
"""

import multiprocessing as mp, time
from program import Program
from sat import Sat


def order(pb, w):
    d, n = pb.day(w), w[1] if w[0] == "c" else -1
    return lambda e: (0 if e == w else 1, abs(pb.day(e) - d), 0 if e[0] == "c" and e[1] == n else 1, str(e))


def _limited(S, E, end):
    """SAT call cut into slices so that the time limit holds"""
    while True:
        r, core = S.solve(E, 5000)
        if r is not None or time.time() > end:
            return r, core


def sat(pb, H, kept, w, limit=60.0):
    T = time.time()
    S = Sat(pb, H)
    build = time.time() - T
    T = time.time()
    key = order(pb, w)
    E = sorted([e for e in S.sel if e in kept] + [w], key=key)
    r, core = _limited(S, E, T + limit)
    if r is not False:
        return dict(build=build, time=time.time() - T, size=None, minimal=False, tests=S.calls)
    cur, i, sure = sorted(set(core), key=key, reverse=True), 0, True
    while i < len(cur) and time.time() - T < limit:
        r, core = _limited(S, [e for j, e in enumerate(cur) if j != i], T + limit)
        if r is False:
            k = set(core)
            cur = [e for j, e in enumerate(cur) if j != i and e in k]
        else:
            sure &= r is True
            i += 1
    return dict(
        build=build,
        time=time.time() - T,
        size=len(cur),
        minimal=sure and i >= len(cur),
        tests=S.calls,
        reason=cur,
    )


def iis(pb, H, kept, w, limit=60.0):
    T = time.time()
    P = Program(pb, H, integer=True)
    build = time.time() - T
    T = time.time()
    calls = [0]
    for j in range(P.n):
        P.h.changeColCost(j, 0.0)
    E = sorted([e for e in kept if pb.day(e) < P.R.H], key=order(pb, w))

    class Late(Exception):
        pass

    def bad(X):
        left = limit - (time.time() - T)
        if left <= 0:
            raise Late
        calls[0] += 1
        P.bounds(P.kept(X + [w]))
        r = {"Optimal": False, "Infeasible": True}.get(P.solve(left)[0])
        if r is None:
            raise Late
        return r

    def qx(B, delta, C):
        if delta and bad(B):
            return []
        if len(C) == 1:
            return C
        k = len(C) // 2
        C1, C2 = C[:k], C[k:]
        D2 = qx(B + C1, bool(C1), C2)
        return qx(B + D2, bool(D2), C1) + D2

    try:
        M = qx([], False, E) + [w] if bad(E) else None
        return dict(
            build=build,
            time=time.time() - T,
            size=len(M) if M else None,
            minimal=bool(M),
            tests=calls[0],
            reason=M,
        )
    except Late:
        return dict(build=build, time=time.time() - T, size=None, minimal=False, tests=calls[0])


def _optux(args, q):
    from pysat.examples.optux import OptUx
    from pysat.formula import WCNF

    pb, H, kept, w = args
    S = Sat(pb, H)
    F = WCNF()
    names = {}
    for c in S.clauses:
        F.append(c)
    F.append([S.sel[w]])
    for e in S.sel:
        if e in kept:
            F.append([S.sel[e]], weight=1)
            names[len(names) + 1] = e
    q.put("built")
    T = time.time()
    with OptUx(F, solver="g4", adapt=True, exhaust=True, minz=True) as o:
        m = o.compute()
    q.put((None if m is None else [names[i] for i in m] + [w], time.time() - T))


def smus(pb, H, kept, w, limit=60.0):
    T = time.time()
    q = mp.Queue()
    p = mp.Process(target=_optux, args=((pb, H, kept, w), q), daemon=True)
    p.start()
    M, t = None, limit
    try:
        q.get(timeout=300)
        build = time.time() - T
        M, t = q.get(timeout=limit)
    except Exception:
        build = time.time() - T - (limit if t == limit else 0)
    p.terminate()
    p.join()
    return dict(build=build, time=t, size=len(M) if M else None, minimal=bool(M), tests=None, reason=M)
