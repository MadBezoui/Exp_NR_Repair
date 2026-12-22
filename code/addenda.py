"""Addendum 2, P1 items, per scenario (part 'add' of run_scenario):
 SEQ pipeline, solver-core baselines (CPS-core, SAT-core), ranked alternatives, why-not queries,
 window stratification CG-W, warm start, ablations, MUS readability (reason groups) and question coverage."""
from __future__ import annotations
import os, random, time
import cg, cpm, explain
from oracle import Oracle


def elem_str(M):
    return " ".join(f"{e[1]}:{e[2]}" if e[0] == "c" else f"t{e[1]}/{e[2]}/{e[3]}/{e[4]}" for e in M)


# ---------------------------------------------------------------- readability
def reasons(pb, M):
    """heuristic reason of each commitment of an explanation, from its relation to the absence:
    'day off' (published day off), 'other shift same day' (working day inside the absence block),
    'forbidden succession' (working day adjacent to the block), 'working-time cap' (otherwise),
    'staffing target' (target units). Groups = distinct (reason, day)."""
    b0, b1 = pb.sc.block[0], pb.sc.block[-1]
    out = []
    for e in M:
        if e[0] == "t":
            out.append(("staffing target", e[1]))
            continue
        n, d = e[1], e[2]
        if (n, d) not in pb.s0:
            r = "day off"
        elif b0 <= d <= b1:
            r = "other shift same day"
        elif d in (b0 - 1, b1 + 1):
            r = "forbidden succession"
        else:
            r = "working-time cap"
        out.append((r, d))
    return out


def reason_groups(pb, M):
    """number of distinct (day, nature) pairs; nature = published day off, published shift type,
    or staffing target (shift, skill)."""
    G = set()
    for e in M:
        e = tuple(e)
        if e[0] == "t":
            G.add((e[1], "target", e[2], e[3]))
        else:
            a = pb.s0.get((e[1], e[2]))
            G.add((e[2], "off") if a is None else (e[2], "shift", a[0]))
    return len(G)


def render(pb, M):
    I = pb.inst
    lines = []
    for (r, d), e in sorted(zip(reasons(pb, M), M), key=lambda z: (z[0][1], z[0][0])):
        if e[0] == "c":
            a = pb.s0.get((e[1], e[2]))
            what = "off" if a is None else f"{I.shifts[a[0]]} ({I.skills[a[1]]})"
            lines.append(f"day {d}: {I.nurses[e[1]]} keeps {what} [{r}]")
        else:
            lines.append(f"day {d}: keep unit {e[4]} of {I.shifts[e[2]]}/{I.skills[e[3]]} [{r}]")
    return lines


# ---------------------------------------------------------------- SEQ pipeline
def seq(pb, tl, workers):
    """sequential pipeline: optimal repair (CP-SAT deviation model, RC2 times out on this CNF), then a
    separate MUSX explanation of the query P, then one re-optimisation per released element."""
    t0 = time.time()
    o, R = cpm.b3(pb, tl, workers, 0)
    calls = 1
    out = dict(method="SEQ", status=o["status"], time_repair=time.time() - t0)
    if R is None:
        out.update(time=time.time() - t0)
        return out, None
    c = pb.cost(R)["cost"]
    t1 = time.time()
    orc, _ = explain.build(pb, tl)
    if orc is None:                      # setup check over the limit: no explanation, the forced test still runs
        out.update(time_mus=time.time() - t1, mus1_size=None, mus_status="timeout")
    else:
        from pysat.examples.musx import MUSX
        from pysat.formula import WCNF
        W = WCNF()
        for cl in orc.hard:
            W.append(cl)
        P = list(orc.soft)
        for e in P:
            W.append([orc.sel[e]], weight=1)
        # same limits as the other methods: MUSX 60 s (child process), forced test 30 s per change and 120 s in all
        import tempfile, run_scenario as _rs
        f = tempfile.NamedTemporaryFile(suffix=".wcnf", delete=False)
        f.close()
        W.to_file(f.name)
        r = _rs.with_timeout(_rs._musx_child, (f.name, "m22"), tl)
        os.unlink(f.name)
        idx = r.get("idx") if r else None
        out.update(time_mus=time.time() - t1, mus1_size=len(idx) if idx else None, mus_status="MUS" if idx else "timeout")
        orc.close()
    t2 = time.time()
    viol = cg.violated_of(pb, R)
    forced, undecided = 0, 0
    for e in [v for v in viol if v[0] == "c"]:
        left = 120 - (time.time() - t2)
        if left <= 1:
            undecided += 1
            continue
        oo, _ = cpm.b3(pb, min(30, left), workers, 0, keep_extra=[(e[1], e[2])])
        calls += 1
        if oo["status"] == "infeasible" or (oo["status"] == "optimal" and oo["obj"] > c):
            forced += 1
        elif oo["status"] not in ("optimal",):
            undecided += 1
    out.update(time_forced=time.time() - t2, forced=forced, forced_undecided=undecided, cp_calls=calls,
               time=time.time() - t0, cost=c)
    return out, R


# ---------------------------------------------------------------- solver-core baselines
def solver_cores(pb):
    """raw cores on the query P (background R + targets): CP-SAT sufficient assumptions (CPS-core) and
    the unminimised SAT core (SAT-core); size, time, minimality, locality."""
    rows = []
    orc, flag = explain.build(pb, 60)
    if orc is None:
        return [dict(algo=a, status="timeout", time=60) for a in ("SAT-core", "CPS-core")]
    P = list(orc.soft)
    t = time.time()
    orc.deadline = t + 60
    try:
        sat, core = orc.solve(P)
    except TimeoutError:
        sat, core = True, None
        rows.append(dict(algo="SAT-core", status="timeout", time=60))
    orc.deadline = None
    dt = time.time() - t
    if not sat:
        u, m = explain.verify(orc, core)
        rows.append(dict(algo="SAT-core", status="core", size=len(core), time=dt, valid=u, minimal=m,
                         locality_days=max(pb.dist(e) for e in core), targets_dropped=flag))
    orc.close()
    from cporacle import CPOracle
    co = CPOracle(pb, targets_hard=not flag, targets=False, workers=8)
    t = time.time()
    sat, core = co.solve(list(co.soft))
    dt = time.time() - t
    if sat is False:
        orc, _ = explain.build(pb)
        core2 = [e for e in core if e in orc.sel]
        u, m = explain.verify(orc, core2)
        orc.close()
        rows.append(dict(algo="CPS-core", status="core", size=len(core), time=dt, valid=u, minimal=m,
                         locality_days=max(pb.dist(e) for e in core) if core else None, targets_dropped=flag))
    return rows


# ---------------------------------------------------------------- ranked alternatives
def alternatives(pb, R, cstar, k=3, workers=8, tl=20):
    """next k cheapest minimal correction sets: deviation model + one blocking constraint per set found
    (keep at least one element of each), the CP-SAT form of the blocking constraint on the master."""
    from ortools.sat.python import cp_model
    found = [set(e for e in cg.violated_of(pb, R))]
    out = []
    for i in range(k):
        t = time.time()
        M, keep, relaxed = cpm._scenario_model(pb)
        tlit = {}
        for c in pb.level:
            pass
        for C in found:
            lits = []
            for e in C:
                if e[0] == "c":
                    lits.append(keep[(e[1], e[2])])
                else:
                    v = M.m.NewBoolVar("")
                    M.m.Add(M.cnt[e[1], e[2], e[3]] >= e[4]).OnlyEnforceIf(v)
                    lits.append(v)
            M.m.AddBoolOr(lits)
        M.m.Minimize(sum(pb.commit[c] * v.Not() for c, v in keep.items()) + pb.WT * sum(relaxed))
        M.hint(R)
        S = __import__("model").solver(tl, workers, 0)
        st = S.Solve(M.m)
        if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            out.append(dict(rank=i + 2, status="none", time=time.time() - t))
            break
        R2 = M.extract(S)
        C2 = set(cg.violated_of(pb, R2))
        found.append(C2)
        out.append(dict(rank=i + 2, status="optimal" if st == cp_model.OPTIMAL else "feasible",
                        cost=pb.cost(R2)["cost"], size=len(C2), time=time.time() - t))
    return out


# ---------------------------------------------------------------- why-not
def whynot(pb, cached, n_q=3, workers=8, seed=0):
    """scheduler alternatives alpha = (n, d, s, k): a qualified, present nurse takes a published shift of an
    absent nurse on a disrupted day (a gap the repair had to fill). Answer: an explanation of P\\{p_nd}
    with alpha added to the rules (SAT oracle), and the optimal repair cost under alpha."""
    rng = random.Random(seed)
    I = pb.inst
    gaps = [(d,) + pb.s0[(n, d)] for (n, d) in pb.sc.absent if (n, d) in pb.s0]
    cands = []
    for (d, s, k) in gaps:
        for n in range(I.N):
            if k in I.nurse_skills[n] and (n, d) not in set(pb.sc.absent) and pb.s0.get((n, d)) != (s, k):
                cands.append((n, d, s, k))
    rng.shuffle(cands)
    rows = []
    cached_set = {frozenset(M) for M in cached}
    for q, (n, d, s, k) in enumerate(cands[:n_q]):
        t = time.time()
        orc = Oracle(pb)
        orc.warm()
        orc.solver.add_clause([orc.x[n, d, s, k]])
        Q = [e for e in orc.soft if e[0] == "c" and not (e[1] == n and e[2] == d)]
        sat, core = orc.solve(Q, 100000)
        r = dict(query=f"whynot-{q + 1}", alpha=f"{I.nurses[n]} d{d} {I.shifts[s]}/{I.skills[k]}")
        if sat is None:
            r.update(status="undecided")
        elif sat:
            r.update(status="consistent", size=0)
        else:
            st = {}
            M = cg.minimise(orc, core, pb, st, "far", 20000)
            r.update(status="MUS", size=len(M), locality_days=max(pb.dist(e) for e in M) if M else 0,
                     oracle_calls=st.get("mus_calls", 0) + 1, cache_hit=frozenset(M) in cached_set, mus=elem_str(M))
        r["time_mus"] = time.time() - t
        orc.close()
        t = time.time()
        o, R = cpm.b3(pb, 30, workers, 0, impose=[(n, d, (s, k))])
        r.update(cost_alpha=(pb.cost(R)["cost"] if R else None), status_alpha=o["status"], time_cost=time.time() - t)
        rows.append(r)
    return rows
