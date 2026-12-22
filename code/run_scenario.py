"""Run one part of one scenario and write results/raw/<sid>/<part>.json.
  python code/run_scenario.py <base> <k> <L> <seed> <part> [tl]
parts: sat (CG+E6, CG-noMUS, RC2, B1), exp (E3 explanations incl. OptUx), cp (B2, B3, B4)."""
import json, multiprocessing as mp, os, platform, sys, tempfile, time, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scen
from oracle import Oracle, SOLVER

WORKERS = int(os.environ.get("CP_WORKERS", "8"))


def problem(base, k, L, seed):
    if isinstance(k, str):
        import disrupt
        inst, s0 = scen.load_base(base), scen.load_s0(base)
        sc = disrupt.make(base, k, L, seed, inst, s0)
        return scen.Problem(sc, inst, s0)
    if scen.is_ext(base):
        import ext
        inst, s0, _ = ext.load(base)
    else:
        inst, s0 = scen.load_base(base), scen.load_s0(base)
    sc = scen.make_scenario(base, k, L, seed, inst, s0)
    return scen.Problem(sc, inst, s0)


def evaluate(pb, out, R):
    if R is None:
        out.update(cost=None)
        return out
    v = pb.check(R)
    c = pb.cost(R)
    out.update(check_ok=not v, check_violations=len(v), cost=c["cost"], changed=c["changed"], relaxed=c["relaxed"])
    try:
        b = pb.sc.base
        if scen.is_ext(b):
            import ext
            out.update(ext.wickert_cost(b, pb.s0, pb.sc.absent, R))
        elif not b.startswith("cur-"):
            import inrc2
            out["nrp_cost"] = inrc2.evaluate(scen.load_base(b), R)[1]
    except Exception as e:                       # never lose a run for a secondary measure
        out["nrp_error"] = repr(e)[:200]
    return out


# --------------------------------------------------------------------- children with hard time limits
def _rc2_child(args, q):
    from pysat.examples.rc2 import RC2, RC2Stratified
    pb = problem(*args)
    orc = Oracle(pb)
    W = orc.wcnf()
    t = time.time()
    try:
        r = RC2Stratified(W, solver=SOLVER, adapt=True, exhaust=True, minz=True)
    except Exception:
        r = RC2Stratified(W, solver="g4", adapt=True, exhaust=True, minz=True)
    m = r.compute()
    o = dict(method="RC2", time=time.time() - t)
    if m is None:
        o.update(status="infeasible")
        q.put((o, None))
        return
    R = orc.roster(m)
    o.update(status="optimal", obj=r.cost)
    q.put((o, sorted([n, d, s, k] for (n, d), (s, k) in R.items())))


def _optux_child(path, q):
    from pysat.examples.optux import OptUx
    from pysat.formula import WCNF
    W = WCNF(from_file=path)
    t = time.time()
    with OptUx(W, solver="g4", unsorted=False) as ox:
        mus = ox.compute()
    q.put(dict(mus=mus, time=time.time() - t))


def _musx_child(path, solver, q):
    from pysat.examples.musx import MUSX
    from pysat.formula import WCNF
    W = WCNF(from_file=path)
    t = time.time()
    with MUSX(W, solver=solver, verbosity=0) as mx:
        idx = mx.compute()
    q.put(dict(idx=idx, time=time.time() - t))


def _maxsat_child(args, algo, q):
    pb = problem(*args)
    orc = Oracle(pb)
    W = orc.wcnf()
    t = time.time()
    if algo == "FM":
        from pysat.examples.fm import FM
        s = FM(W, solver="g4")
    else:
        from pysat.examples.lsu import LSU
        from pysat.formula import WCNF as _W
        W1 = _W()                                  # PySAT's LSU handles unweighted soft clauses only
        for c in W.hard:
            W1.append(c)
        for c in W.soft:
            W1.append(c, weight=1)
        s = LSU(W1, solver="g4", expect_interrupt=False)
    ok = s.compute() if algo == "FM" else s.solve()
    if not ok:
        q.put((dict(method=algo, status="infeasible", time=time.time() - t), None))
        return
    m = s.model
    R = orc.roster(m)
    q.put((dict(method=algo, status="optimal", time=time.time() - t), sorted([n, d, s_, k] for (n, d), (s_, k) in R.items())))


def _fm_child(args, q):
    _maxsat_child(args, "FM", q)


def _lsu_child(args, q):
    _maxsat_child(args, "LSU", q)


def _lbx_child(args, tl, q):
    from pysat.examples.lbx import LBX
    pb = problem(*args)
    import explain
    orc, flag = explain.build(pb)
    P = list(orc.soft)
    from pysat.formula import WCNF
    W = WCNF()
    for c in orc.hard:
        W.append(c)
    for e in P:
        W.append([orc.sel[e]], weight=pb.weight[e])
    t = time.time()
    n, best = 0, None
    with LBX(W, use_cld=True, solver_name="g4") as lbx:
        for mcs in lbx.enumerate():
            lbx.block(mcs)
            n += 1
            c = sum(pb.weight[P[i - 1]] for i in mcs)
            best = c if best is None else min(best, c)
            q.put(dict(algo="LBX", status="enum", n_mcs=n, best_mcs_cost=best, time=time.time() - t))
            if time.time() - t > tl:
                break


def with_timeout(target, args, tl):
    q = mp.Queue()
    p = mp.Process(target=target, args=args + (q,))
    p.start()
    t = time.time()
    res = None
    while time.time() - t < tl and p.is_alive():
        try:
            res = q.get(timeout=0.5)
            break
        except Exception:
            pass
    if res is None and not q.empty():
        res = q.get()
    if p.is_alive():
        p.terminate()
    p.join(5)
    return res


def run(base, k, L, seed, part, tl=60):
    pb = problem(base, k, L, seed)
    sid = pb.sc.sid
    out_dir = os.path.join(scen.RES, "raw", sid)
    os.makedirs(out_dir, exist_ok=True)
    res = dict(info=pb.info(), methods=[], explanations=[], forced=[], env=dict(
        python=platform.python_version(), solver=SOLVER, cp_workers=WORKERS, tl=tl))
    path = os.path.join(out_dir, part + ".json")

    def save():
        json.dump(res, open(path, "w"))

    T0 = time.time()
    PART_BUDGET = float(os.environ.get("PART_BUDGET", "1500"))

    def safe(f):
        # the 'add' part runs ~15 blocks; past PART_BUDGET seconds the remaining blocks are skipped and listed in
        # res["skipped"], so the part ends with its results instead of being killed by the campaign (2400 s)
        if part == "add" and time.time() - T0 > PART_BUDGET:
            res.setdefault("skipped", []).append(getattr(f, "__qualname__", "?"))
            save()
            return
        try:
            f()
        except Exception:
            res.setdefault("errors", []).append(traceback.format_exc()[-1500:])
        save()

    if part == "sat":
        import cg, greedy

        import cpm

        def opt(t):
            o, R = cpm.b3(pb, t, WORKERS, 0)
            return (pb.cost(R)["cost"], R, o.get("lb")) if R else (None, None, None)

        import explain
        hard = {}

        def do_cg(use_mus, name, with_opt=True, **kw):
            if "infeasible" not in hard:
                hard["infeasible"] = explain.hard_infeasible(pb, tl)
                if hard["infeasible"]:
                    hard["mus"] = explain.hard_mus(pb, tl, "CG-MUS" if use_mus else "DEL")
            if hard["infeasible"]:
                # hard rules infeasible even without the staffing targets: no repair exists; the explanation is a MUS
                # of hard-rule groups (minimum cover, absences, contract rules of named nurses, ...)
                h = hard["mus"]
                done = h["status"] == "MUS"
                res["methods"].append(dict(method=name, status="infeasible" if done else "timeout", hard_infeasible=True,
                                           cost=None, time=h["time"], time_first=None, time_best=None, cert="hard-mus",
                                           first_mus_size=h.get("size"), first_mus_time=h["time"] if done else None,
                                           n_cores=1 if done else 0, nonminimal=0 if h.get("verified_minimal") else 1,
                                           reason_groups=h.get("reason_groups"), rule_kinds=h.get("rule_kinds"),
                                           hard_mus=h.get("mus"), sat_calls=h.get("oracle_calls")))
                return
            orc = Oracle(pb)
            orc.warm()
            trace = []
            st, R = cg.run(orc, pb, tl, use_mus, name=name, trace=trace, opt=opt if with_opt else None, **kw)
            cores, viol = st.pop("_cores"), st.pop("_violated")
            st.pop("_hs", None)
            st["trace"] = trace
            res["methods"].append(evaluate(pb, st, R))
            if name == "CG" and st["status"] == "optimal":
                t = time.time()
                f = cg.forced(pb, cores, viol, st["cost"], 120, WORKERS)
                for r in f:
                    r["scenario"] = sid
                res["forced"] = f
                res["forced_time"] = time.time() - t
                res["cg_cores"] = [[f"{e[0]}:{e[1]}:{e[2]}" for e in M] for M in cores[:50]]
            orc.close()
        safe(lambda: do_cg(True, "CG"))
        safe(lambda: do_cg(False, "CG-raw"))
        if seed == 0:
            safe(lambda: do_cg(True, "CG-pure", with_opt=False))

        def do_rc2():
            r = with_timeout(_rc2_child, ((base, k, L, seed),), tl)
            if r is None:
                res["methods"].append(dict(method="RC2", status="timeout", time=tl, cost=None))
                return
            o, ros = r
            R = None if ros is None else {(n, d): (s, kk) for n, d, s, kk in ros}
            res["methods"].append(evaluate(pb, o, R))
        safe(do_rc2)

        def do_b1():
            o, R = greedy.run(pb)
            res["methods"].append(evaluate(pb, o, R))
            if o["status"] == "unresolved":
                res["methods"][-1]["cost"] = None
        safe(do_b1)
    elif part == "add":
        import cg, cpm, addenda
        from pysat.solvers import Solver as _S

        def opt(t):
            o, R = cpm.b3(pb, t, WORKERS, 0)
            return (pb.cost(R)["cost"], R, o.get("lb")) if R else (None, None, None)

        class NoInc(Oracle):
            def solve(self, elems, budget=None):
                self.solver.delete()
                self.solver = _S(name=SOLVER, bootstrap_with=self.hard)
                return Oracle.solve(self, elems, budget)

        ctx = {}

        def main_cg():
            orc = Oracle(pb)
            ctx["phases"] = orc.warm()
            st, R = cg.run(orc, pb, tl, True, name="CG", opt=opt)
            ctx.update(cores=st.pop("_cores"), R=R, st=st)
            st.pop("_hs", None); st.pop("_violated", None)
            orc.close()
            M1 = [tuple(e) for e in st.get("first_mus") or []]
            rs = addenda.reasons(pb, M1)
            groups = addenda.reason_groups(pb, M1)
            res["readability"] = dict(mus1_size=len(M1), reason_groups=groups, heuristic_groups=len(set(rs)), reasons=len(set(r for r, d in rs)),
                                      le6=groups <= 6, render=addenda.render(pb, M1), phases_set=ctx["phases"])
        safe(main_cg)

        def do_seq():
            o, R = addenda.seq(pb, tl, WORKERS)
            res["methods"].append(evaluate(pb, o, R))
        safe(do_seq)
        safe(lambda: res["explanations"].extend(addenda.solver_cores(pb)))

        def do_alt():
            if ctx.get("R") is None:
                return
            t = time.time()
            res["alternatives"] = addenda.alternatives(pb, ctx["R"], ctx["st"]["cost"], 3, WORKERS)
            res["alt_time"] = time.time() - t
        safe(do_alt)

        def do_why():
            t = time.time()
            res["whynot"] = addenda.whynot(pb, ctx.get("cores", []), 3, WORKERS, seed)
            res["whynot_time"] = time.time() - t
        safe(do_why)

        def do_q():
            st = ctx.get("st") or {}
            q1 = st.get("first_mus_time")
            tc = st.get("time_cert") if st.get("time_cert") is not None else st.get("time")
            q2 = (tc or 0) + res.get("alt_time", 0) if res.get("alternatives") and st.get("status") == "optimal" else None
            fr = None
            sj = os.path.join(out_dir, "sat.json")
            if os.path.exists(sj):
                fr = json.load(open(sj)).get("forced_time")
            q3 = (tc or 0) + fr if fr is not None and st.get("status") == "optimal" else None
            wn = res.get("whynot") or []
            q4 = wn[0]["time_mus"] if wn else None
            res["questions"] = dict(q1_s=q1, q2_s=q2, q3_s=q3, q4_s=q4, time_first=st.get("time_first"))
        safe(do_q)

        def ablation(name, **kw):
            orc = (NoInc if name == "CG-noinc" else Oracle)(pb)
            if name != "CG-nowarm":
                orc.warm()
            st, R = cg.run(orc, pb, tl, True, name=name, opt=opt, **kw)
            for x in ("_cores", "_hs", "_violated"):
                st.pop(x, None)
            res["methods"].append(evaluate(pb, st, R))
            orc.close()

        def cgw():
            orc = Oracle(pb); orc.warm()
            tr = []
            st, R = cg.run(orc, pb, tl, True, name="CG-W", windows=(1, 3, 7, None), trace=tr, opt=opt)
            for x in ("_cores", "_hs", "_violated"):
                st.pop(x, None)
            st["trace"] = tr
            res["methods"].append(evaluate(pb, st, R))
            orc.close()
        safe(cgw)
        if seed == 0:
            import random as _r
            safe(lambda: ablation("CG-noloc", order="random"))
            safe(lambda: ablation("CG-nodisj", disjoint=False))
            safe(lambda: ablation("CG-nogreedy", greedy=False))
            safe(lambda: ablation("CG-noinc"))
            safe(lambda: ablation("CG-nowarm"))
    elif part == "mip":
        import mip, mipseq, iis, explain

        def go(f, *a):
            o, R = f(pb, *a)
            o.setdefault("time_first", o.get("time"))
            o.setdefault("time_best", o.get("time"))
            if o.get("status") == "optimal":
                o["time_cert"], o["cert"] = o["time"], "mip"
            o["threads"] = 1
            res["methods"].append(evaluate(pb, o, R))
        safe(lambda: go(lambda p, t: (lambda o: (dict(o[0], method="MIP-H"), o[1]))(mip.solve(p, t, None, "w", "HIGHS")), tl))
        safe(lambda: go(lambda p, t: (lambda o: (dict(o[0], method="MIP-S"), o[1]))(mip.solve(p, t, None, "w", "SCIP")), tl))
        for strat in ("abs", "f2l", "f2e"):
            safe(lambda strat=strat: go(mip.mip_w, strat, tl))
        safe(lambda: go(mip.mip_mp, tl))
        safe(lambda: go(mip.mip_fair, tl))
        safe(lambda: go(mip.vnd, tl))

        def seqm():
            o, R, _ = mipseq.run(pb, tl, 3, 1, seed)
            o["time_first"] = o["time_best"] = o["time_repair"]
            if o.get("status") == "optimal":
                o["time_cert"], o["cert"] = o["time_repair"], "mip"
            res["methods"].append(evaluate(pb, o, R))
        safe(seqm)

        def expl():
            orc, flag = explain.build(pb)
            for f in (iis.iis_scip, iis.iis_highs):
                o, M = f(pb, tl)
                if M:
                    M = [tuple(e) for e in M]
                    u, mn = explain.verify(orc, M)
                    o.update(verified_unsat=u, verified_minimal=mn, n_nurses_in_mus=len({e[1] for e in M}),
                             max_dist=max(pb.dist(e) for e in M), mus=" ".join(f"{e[1]}:{e[2]}" for e in M))
                o.update(n_query=len(pb.commit), scenario=sid)
                res["explanations"].append(o)
            orc.close()
        safe(expl)
    elif part == "lit":
        import lit, explain

        def go(f, *a):
            o, R = f(pb, *a)
            res["methods"].append(evaluate(pb, o, R))
        for strat in ("full", "abs", "f2l", "f2e"):
            safe(lambda strat=strat: go(lit.ip_w, strat, tl, WORKERS))
        safe(lambda: go(lit.ip_mp, tl, WORKERS))
        safe(lambda: go(lit.fair, tl, WORKERS))
        safe(lambda: go(lit.vnd, tl / 2, WORKERS))
        for algo in ("FM", "LSU"):
            def ms(algo=algo):
                r = with_timeout(_fm_child if algo == "FM" else _lsu_child, ((base, k, L, seed),), tl / 2)
                if r is None:
                    res["methods"].append(dict(method=algo, status="timeout", time=tl / 2, cost=None))
                    return
                o, ros = r
                R = None if ros is None else {(n, d): (s_, kk) for n, d, s_, kk in ros}
                res["methods"].append(evaluate(pb, o, R))
            safe(ms)

        def mar():
            orc, flag = explain.build(pb)
            P = list(orc.soft)
            r = lit.marco(orc, P, pb.weight, tl / 2)
            r["targets_dropped"] = flag
            res["explanations"].append(r)
            orc.close()
        safe(mar)

        def lbx():
            q = mp.Queue()
            p = mp.Process(target=_lbx_child, args=((base, k, L, seed), tl / 2, q))
            p.start()
            last, t = None, time.time()
            while time.time() - t < tl / 2 + 5 and (p.is_alive() or not q.empty()):
                try:
                    last = q.get(timeout=0.5)
                except Exception:
                    pass
            if p.is_alive():
                p.terminate()
            p.join(5)
            res["explanations"].append(last or dict(algo="LBX", status="timeout", n_mcs=0, time=tl / 2))
        safe(lbx)
    elif part == "exp":
        import explain

        def optux(W, P):
            f = tempfile.NamedTemporaryFile(suffix=".wcnf", delete=False)
            f.close()
            W.to_file(f.name)
            r = with_timeout(_optux_child, (f.name,), tl)
            os.unlink(f.name)
            if r is None:
                return dict(status="timeout", time=tl)
            return dict(status="MUS", time=r["time"], mus=[P[i - 1] for i in r["mus"]])
        def musx(W, solver):
            f = tempfile.NamedTemporaryFile(suffix=".wcnf", delete=False)
            f.close()
            W.to_file(f.name)
            r = with_timeout(_musx_child, (f.name, solver), tl)
            os.unlink(f.name)
            return r
        safe(lambda: res["explanations"].extend(explain.run_all(pb, optux, tl, musx)))
    elif part == "cp":
        import cpm
        for f in (cpm.b3, cpm.b2, cpm.b4):
            def go(f=f):
                o, R = f(pb, tl, WORKERS, 0)
                res["methods"].append(evaluate(pb, o, R))
            safe(go)
    res["done"] = True
    save()


if __name__ == "__main__":
    a = sys.argv[1:]
    kk = int(a[1]) if a[1].lstrip("-").isdigit() else a[1]
    run(a[0], kk, int(a[2]), int(a[3]), a[4], float(a[5]) if len(a) > 5 else 60)
