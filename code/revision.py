"""Additional computations for the revision (writes only to results/revision/).
  python code/revision.py plan                      -> results/revision/plan_<task>.csv (fixed seed 20261221)
  python code/revision.py run <task> <P> [slice]    -> runs the plan of a task, P processes, 25 min limit per job
  python code/revision.py job <task> <args...>      -> one job (used by run)
tasks: xval (SAT against CP-SAT feasibility on sampled activation sets), wt (weight schemes),
p2 (paired severities of the other disruptions), mem (peak memory, wall and CPU time)."""
from __future__ import annotations
import json, os, random, subprocess, sys, threading, time, traceback
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
SEED = 20261221
OUT = os.path.join(os.path.dirname(HERE), "results", "revision")
LIMIT = 1500


# ------------------------------------------------------------------------------------------ helpers
def es(e):
    return ":".join(str(x) for x in e)


def make_problem(base, k, L, seed):
    import run_scenario
    k = int(k) if str(k).isdigit() else k
    return run_scenario.problem(base, k, int(L), int(seed))


def cg_run(pb, tl=60, workers=8):
    """CG with the settings of the campaign (run_scenario, part sat). Returns (stats, roster, cores)."""
    import cg, cpm, explain
    from oracle import Oracle
    h = explain.hard_infeasible(pb, tl)
    if h:
        return dict(status="hard_infeasible"), None, []

    def opt(t):
        o, R = cpm.b3(pb, t, workers, 0)
        return (pb.cost(R)["cost"], R, o.get("lb")) if R else (None, None, None)
    orc = Oracle(pb)
    orc.warm()
    st, R = cg.run(orc, pb, tl, True, name="CG", opt=opt)
    cores = st.pop("_cores", [])
    st.pop("_violated", None); st.pop("_hs", None)
    orc.close()
    return st, R, cores


# ------------------------------------------------------------------------------------------ (1) oracles
def job_xval(base, k, L, seed, workers=4, tl=60):
    import cg, cpm
    from cporacle import CPOracle
    from oracle import Oracle
    from ortools.sat.python import cp_model
    pb = make_problem(base, k, L, seed)
    rng = random.Random(f"{SEED}-xval-{pb.sc.sid}")
    orc = Oracle(pb); orc.warm()
    cpo = CPOracle(pb, workers=workers)
    base_proto = cpo.M.m.Proto()
    E = list(pb.elements)
    idx = {e: i for i, e in enumerate(E)}
    out = dict(scenario=pb.sc.sid, family=pb.sc.family, n_elements=len(E), rows=[])

    def cp_check(Q):
        m = cp_model.CpModel()
        m.Proto().CopyFrom(base_proto)
        m.Proto().ClearField("assumptions")
        if Q:
            c = m.Proto().constraints.add()
            c.bool_and.literals.extend(cpo.sel[e].Index() for e in Q)
        s = cp_model.CpSolver()
        s.parameters.num_search_workers = workers
        s.parameters.max_time_in_seconds = tl
        s.parameters.random_seed = 0
        st = s.Solve(m)
        if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return "SAT", {key: (key2) for key, key2 in cpo.M.extract(s).items()}
        return ("UNSAT" if st == cp_model.INFEASIBLE else "UNKNOWN"), None

    def ok(R, Q):
        """roster accepted by the independent checker, and keeping every element of Q"""
        return (not pb.check(R)) and not (set(cg.violated_of(pb, R)) & set(Q))

    # a repair (CP-SAT deviation model) and a minimised core of the whole set
    o, R = cpm.b3(pb, tl, 8, 0)
    out["repair_status"] = o["status"]
    C = cg.violated_of(pb, R) if R is not None else None
    sat, core = orc.solve(E, 1000000)
    st = {}
    M = cg.minimise(orc, core, pb, st, "far", 20000) if sat is False else None
    out["core_size"], out["core_certified_minimal"] = (len(M) if M is not None else None), not st.get("nonminimal")
    Qs = []
    for _ in range(10):
        Qs.append(("random", "", rng.sample(E, rng.randint(0, len(E)))))
    if C is not None:
        cs = set(C)
        K = [e for e in E if e not in cs]
        Qs.append(("border", "complement", list(K)))
        plus = rng.sample(C, min(5, len(C)))
        for e in plus:
            Qs.append(("border", "plus_one_released", K + [e]))
        for e in rng.sample(K, min(9 - len(plus), len(K))):
            Qs.append(("border", "minus_one_kept", [x for x in K if x != e]))
    if M:
        ms = set(M)
        minus = rng.sample(M, min(5, len(M)))
        for e in minus:
            Qs.append(("mus", "minus_one", [x for x in M if x != e]))
        rest = [e for e in E if e not in ms]
        for e in rng.sample(rest, min(10 - len(minus), len(rest))):
            Qs.append(("mus", "plus_one", list(M) + [e]))
    for qt, sub, Q in Qs:
        t = time.time()
        s, r = orc.solve(Q, interrupt_after=tl)
        ts = time.time() - t
        ss = "UNKNOWN" if s is None else ("SAT" if s else "UNSAT")
        sok = ok(orc.roster(r), Q) if s else ""
        t = time.time()
        cst, CR = cp_check(Q)
        tc = time.time() - t
        out["rows"].append(dict(scenario=pb.sc.sid, family=pb.sc.family, q_type=qt, q_subtype=sub, size=len(Q),
                                n_elements=len(E), sat_status=ss, cp_status=cst,
                                agree=(ss == cst) if "UNKNOWN" not in (ss, cst) else "",
                                sat_roster_ok=sok, cp_roster_ok=ok(CR, Q) if CR is not None else "",
                                sat_time=round(ts, 4), cp_time=round(tc, 4)))
    return out


# ------------------------------------------------------------------------------------------ (2) weights
SCHEMES = ("W0", "W1", "W2", "W3", "W4")


def weights(pb, scheme):
    """commitment weights of a scheme. Off = published day off, we = Saturday or Sunday."""
    rng = random.Random(f"{SEED}-W4-{pb.sc.sid}")
    w = {}
    for c in sorted(pb.commit):
        n, d = c
        off, we = int(c not in pb.s0), int(d % 7 in (5, 6))
        u = rng.randint(1, 3)
        w[c] = {"W0": 1 + off + we, "W1": 1, "W2": 1 + 3 * off + we, "W3": 1 + off + 3 * we, "W4": u + off + we}[scheme]
    return w


def set_weights(pb, scheme):
    pb.commit = weights(pb, scheme)
    pb.WT = 1 + sum(pb.commit.values())
    pb.weight = {e: (pb.commit[(e[1], e[2])] if e[0] == "c" else pb.WT) for e in pb.elements}


def job_wt(base, k, L, seed, scheme):
    import addenda, cg, cpm
    pb = make_problem(base, k, L, seed)
    ref = weights(pb, "W0")
    assert ref == pb.commit, "W0 is not the weighting of the campaign"
    set_weights(pb, scheme)
    st, R, cores = cg_run(pb)
    o = dict(scenario=pb.sc.sid, family=pb.sc.family, scheme=scheme, status=st["status"], cert=st.get("cert"), WT=pb.WT)
    if R is None:
        return o
    c = pb.cost(R)
    o.update(cost=c["cost"], valid=not pb.check(R), targets_missing=c["relaxed"], n_changes=c["changed"],
             changes=[f"{n}:{d}" for n, d in c["changed_cells"]], time_cg=st["time"],
             missing_targets=[es(e) for e in cg.violated_of(pb, R) if e[0] == "t"],
             change_cost_W0=sum(ref[x] for x in c["changed_cells"]),
             cost_W0=sum(ref[x] for x in c["changed_cells"]) + (1 + sum(ref.values())) * c["relaxed"])
    if st["status"] == "optimal":
        f = cg.forced(pb, cores, cg.violated_of(pb, R), c["cost"], 120, 8)
        o["forced"] = [r["element"] for r in f if r.get("exact") is True]
        o["undecided"] = [r["element"] for r in f if r.get("exact") is None]
        o["alternatives"] = addenda.alternatives(pb, R, c["cost"], 3, 8)
    if scheme == "W0":
        # control: a second optimum of the same problem (another solver seed), to separate ties from weights
        oo, R2 = cpm.b3(pb, 60, 8, 1)
        if R2 is not None:
            c2 = pb.cost(R2)
            o["control"] = dict(status=oo["status"], cost=c2["cost"], changes=[f"{n}:{d}" for n, d in c2["changed_cells"]])
    return o


# ------------------------------------------------------------------------------------------ (3) paired severities
def make_paired(base, kind, sev, inst, s0):
    """same draw for the three severities; the stronger severity extends the weaker one."""
    import disrupt, math, scen
    lv = disrupt.KINDS[kind].index(sev)                      # 0, 1, 2 = mild, medium, strong
    rng = random.Random(f"{SEED}-paired-{base}-{kind}")
    D, t0 = inst.n_days, rng.randint(7, 20)
    extra = dict(kind=kind, severity=sev, forbid_shift=[], req_add={}, cap_cons=None, cap_night=None)
    cells = []
    if kind in ("req-off", "req-shift"):
        pick = rng.sample(sorted((n, d) for (n, d) in s0 if d >= t0), 3)[:lv + 1]
        if kind == "req-off":
            cells = list(pick)
        else:
            extra["forbid_shift"] = [(n, d, s0[(n, d)][0]) for n, d in pick]
    elif kind == "req-weekend":
        sats = [d for d in range(t0, D - 1) if d % 7 == 5]
        sat = rng.choice(sats)
        workers = [n for n in range(inst.N) if (n, sat) in s0 or (n, sat + 1) in s0]
        for n in rng.sample(workers, min(3, len(workers)))[:lv + 1]:
            cells += [(n, sat), (n, sat + 1)]
    elif kind == "demand":
        for (d, s, k), mn in inst.req_min.items():
            if t0 <= d < t0 + 3 and mn > 0:
                extra["req_add"][(d, s, k)] = math.ceil(mn * sev / 100.0)
    elif kind == "cap-cons":
        extra["cap_cons"] = sev
    else:
        extra["cap_night"] = sev
    days = sorted({d for _, d in cells} | {d for _, d, _ in extra["forbid_shift"]} | {d for d, _, _ in extra["req_add"]}) or [t0]
    block = list(range(days[0], days[-1] + 1)) if not kind.startswith("cap") else list(range(t0, D))
    sc = scen.Scenario(base, 0, 0, 0, t0, block, sorted({n for n, _ in cells}), family="A-" + kind, cells=cells)
    sc.extra = extra
    return sc


def job_p2(base, kind, sev):
    import cg, scen
    sev = int(sev)
    inst, s0 = scen.load_base(base), scen.load_s0(base)
    pb = scen.Problem(make_paired(base, kind, sev, inst, s0), inst, s0)
    st, R, _ = cg_run(pb)
    o = dict(base=base, kind=kind, severity=sev, t0=pb.sc.t0, n_commitments=len(pb.commit), n_targets=len(pb.targets),
             voided=len(set(pb.sc.absent)) + len(pb.sc.extra["forbid_shift"]), WT=pb.WT, status=st["status"], cert=st.get("cert"),
             lb=max([x for x in (st.get("lb"), st.get("lb_cp")) if x is not None], default=None), time=st.get("time"))
    if R is not None:
        c = pb.cost(R)
        o.update(cost=c["cost"], valid=not pb.check(R), targets_missing=c["relaxed"], n_changes=c["changed"],
                 change_cost=c["cost"] - pb.WT * c["relaxed"], changes=" ".join(f"{n}:{d}" for n, d in c["changed_cells"]))
    return o


# ------------------------------------------------------------------------------------------ (4) memory
def job_mem(base, k, L, seed, method):
    import psutil
    me = psutil.Process()
    pb = make_problem(base, k, L, seed)
    if method == "SAT":
        import cg
        from oracle import Oracle
    elif method == "CP-SAT":
        import cpm
    else:
        import mip
        from ortools.linear_solver import pywraplp
    m0 = me.memory_info()
    t, c = time.perf_counter(), time.process_time()
    if method == "SAT":                                      # step 1 of CG: build, first core, minimisation
        orc = Oracle(pb); orc.warm()
        E = list(orc.soft)
        sat, core = orc.solve(E, 100000)
        status = "undecided" if sat is None else ("no core" if sat else "core")
        if sat is False:
            st = {}
            core = cg.minimise(orc, core, pb, st, "far", 20000)
            status = "core" if st.get("nonminimal") else "MUS"
    elif method == "CP-SAT":
        status = cpm.b3(pb, 60, 8, 0)[0]["status"]
    else:
        status = mip.solve(pb, 60, None, "w", "HIGHS")[0]["status"]
    wall, cpu, m1 = time.perf_counter() - t, time.process_time() - c, me.memory_info()
    mb = 1 / 2 ** 20
    return dict(scenario=pb.sc.sid, family=pb.sc.family, nurses=pb.inst.N, days=pb.inst.n_days, method=method, status=status,
                wall_s=round(wall, 3), cpu_s=round(cpu, 3), baseline_mb=round(m0.rss * mb, 1),
                peak_rss_mb=round(m1.peak_wset * mb, 1), peak_commit_mb=round(m1.peak_pagefile * mb, 1))


# ------------------------------------------------------------------------------------------ plans
def plan():
    import csv
    import pandas as pd
    import disrupt, scen
    os.makedirs(os.path.join(OUT, "raw"), exist_ok=True)
    S = pd.read_csv(os.path.join(os.path.dirname(OUT), "scenarios.csv"))
    rng = random.Random(SEED)

    def write(task, rows):
        with open(os.path.join(OUT, f"plan_{task}.csv"), "w", newline="") as f:
            csv.writer(f).writerows(rows)
        print(task, len(rows))

    def spread(df, keys, n):
        """n scenarios spread evenly over the strata"""
        g = [list(x.itertuples()) for _, x in df.sort_values("scenario").groupby(keys)]
        for x in g:
            rng.shuffle(x)
        rng.shuffle(g)
        out = []
        while len(out) < n:
            for x in g:
                if x and len(out) < n:
                    out.append(x.pop())
        return out

    S["size"] = S.n_nurses
    A = S[(S.disruption == "absence") & S.family.eq("A-inrc2-w4")]
    O = S[S.family.str.startswith("A-") & (S.disruption != "absence")]
    B, C = S[S.family.str.startswith("B")].copy(), S[S.family.str.startswith("C")].copy()
    D = S[S.family.str.startswith("D") & (S.base != "cur-Instance24")]
    x = [(r.base, r.k, r.L, r.seed) for r in spread(A, ["size", "k"], 40)]
    x += [(r.base, r.disruption, int(r.severity), r.seed) for r in spread(O, ["disruption", "severity"], 20)]
    x += [(r.base, r.k, r.L, r.seed) for r in spread(B, ["family", "size"], 20)]
    x += [(r.base, r.k, r.L, r.seed) for r in spread(C, ["family"], 20)]
    x += [(r.base, r.k, r.L, r.seed) for r in spread(D, ["base"], 20)]
    write("xval", x)
    a0 = [(r.base, r.k, r.L, r.seed) for r in A[A.seed == 0].itertuples()] + [(r.base, r.k, r.L, r.seed) for r in C.itertuples()]
    write("wt", [r + (s,) for r in a0 for s in SCHEMES])
    write("p2", [(f"{d}_{c}", kd, sv) for d in scen.BASES_W4 for c in ("h0", "h1") for kd, svs in disrupt.KINDS.items() for sv in svs])
    T = pd.read_csv(os.path.join(os.path.dirname(OUT), "timing_sample.csv"))
    pick = []
    for fam, n in (("A-abs", 8), ("A-other", 4), ("B", 6), ("C", 4)):
        t = T[T.family == fam]
        pick += [(r.base, r.k, r.L, r.seed) for r in spread(t.assign(scenario=t.base), ["size"], n)]
    big = ["cur-Instance%d" % i for i in (1, 5, 10, 14, 19, 21, 22, 23)]
    pick += [(r.base, r.k, r.L, r.seed) for r in T[T.base.isin(big)].itertuples()]
    write("mem", [r + (m,) for r in pick for m in ("SAT", "CP-SAT", "HiGHS")])


def run(task, P, env=None):
    import csv
    rows = list(csv.reader(open(os.path.join(OUT, f"plan_{task}.csv"))))
    big = lambda r: r[0] in ("cur-Instance20", "cur-Instance21", "cur-Instance22", "cur-Instance23")
    sel = os.environ.get("REV_SEL", "all")                    # small / big: the four largest instances of D apart (memory)
    rows = [r for r in rows if sel == "all" or big(r) == (sel == "big")]
    random.Random(1).shuffle(rows)
    d = os.path.join(OUT, "raw", task)
    os.makedirs(d, exist_ok=True)
    flog = open(os.path.join(OUT, "logs", f"{task}.log"), "a", buffering=1)

    def one(r):
        f = os.path.join(d, "__".join(r) + ".json")
        if os.path.exists(f):
            return
        t = time.time()
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "job", task] + r, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             text=True, env=dict(os.environ, REV_OUT=f, OMP_NUM_THREADS="1"))
        try:
            _, err = p.communicate(timeout=LIMIT)
            rc = p.returncode
        except subprocess.TimeoutExpired:
            p.kill()
            _, err = p.communicate()
            rc = "limit"
        flog.write(f"{time.strftime('%H:%M:%S')} {' '.join(r)} rc={rc} {time.time() - t:.0f}s {'' if rc == 0 else (err or '')[-600:]}\n")
    with ThreadPoolExecutor(P) as ex:
        list(ex.map(one, rows))
    flog.write(f"{time.strftime('%H:%M:%S')} END {task}\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "plan":
        plan()
    elif a[0] == "run":
        run(a[1], int(a[2]))
    else:
        r = globals()["job_" + a[1]](*a[2:])
        f = os.environ.get("REV_OUT")
        if f:
            json.dump(r, open(f + ".tmp", "w"), default=str)
            os.replace(f + ".tmp", f)
        else:
            print(json.dumps(r, default=str)[:3000])
