"""Certification audit of the stored cores of CG (first core, all cores, why-not cores), full campaign and timing run.
  python code/revision_audit.py run <stage> <P>     stage 1: first cores and why-not; stage 2: the other cores
  python code/revision_audit.py job <stage> <sid>
Each deletion test is made with 20 000 conflicts, and the undecided ones again with 300 000 (explain.verify's budget).
One element whose removal keeps the set unsatisfiable is enough for 'not minimal'. unsat: explain.verify's first test."""
from __future__ import annotations
import glob, json, os, random, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
RES = os.path.join(os.path.dirname(HERE), "results")
OUT = os.path.join(RES, "revision")
ROOTS = {"full": os.path.join(RES, "raw"), "timing": os.path.join(RES, "timing", "raw")}
LIMIT, SOFT = 1500, 1080          # hard limit of a job; after SOFT seconds the remaining tests stay undecided


def load(run, sid, part):
    try:
        return json.load(open(os.path.join(ROOTS[run], sid, part + ".json")))
    except Exception:
        return {}


class Checker:
    def __init__(self, orc, t0):
        self.orc, self.t0, self.memo = orc, t0, {}

    def unsat(self, M, budget):
        r = self.orc.solve(M, budget)[0]
        return None if r is None else (not r)

    def first_pass(self, M):
        """(unsat, minimal, undecided elements) with 20 000 conflicts per test"""
        key = frozenset(M)
        if key not in self.memo:
            u = self.unsat(M, 300000)
            und, minimal = [], True
            if u is False:
                minimal = False
            else:
                for e in M:
                    r = self.unsat([x for x in M if x != e], 20000)
                    if r:
                        minimal, und = False, []
                        break
                    if r is None:
                        und.append(e)
            self.memo[key] = [u, None if und else minimal, und]
        return self.memo[key]

    def second_pass(self, M):
        c = self.memo[frozenset(M)]
        und = []
        for e in c[2]:
            if time.time() - self.t0 > SOFT:
                und.append(e)
                continue
            r = self.unsat([x for x in M if x != e], 300000)
            if r:
                c[1], c[2] = False, []
                return
            if r is None:
                und.append(e)
        c[1], c[2] = (None if und else True), und


def job(stage, sid):
    import addenda, export, run_scenario, scen
    from oracle import Oracle
    t0 = time.time()
    info = (load("full", sid, "sat") or load("timing", sid, "sat"))["info"]
    k, L = (info["k"], info["L"]) if info.get("disruption", "absence") == "absence" else (info["disruption"], int(info["severity"]))
    pb = run_scenario.problem(info["base"], k, L, info["seed"])
    assert pb.sc.sid == sid and pb.info()["WT"] == info.get("WT", pb.WT) and len(pb.commit) == info.get("P", len(pb.commit)) and pb.sc.t0 == info["t0"], "scenario not reproduced"
    ds = {}
    for (_, d, s, kk, u) in [e for e in pb.elements if e[0] == "t"]:
        ds.setdefault((d, s), []).append(("t", d, s, kk, u))
    rows, todo = [], []                                       # todo: (row, checker, elements)
    orc = Oracle(pb); orc.warm()
    ck = Checker(orc, t0)
    for run in ("full", "timing"):
        res = load(run, sid, "sat")
        m = next((x for x in res.get("methods", []) if x["method"] == "CG"), None)
        if m is None:
            continue
        nm, nc = m.get("nonminimal") or 0, m.get("n_cores") or 0
        flag = False if nm == 0 else (True if nm >= nc else "unknown")
        base = dict(scenario=sid, family=pb.sc.family, run=run, was_flagged_nonminimal=flag, n_flagged_in_run=nm, n_cores_in_run=nc)
        if stage == "1":
            if m.get("hard_infeasible"):
                rows.append(dict(base, which="first", note="hard rules infeasible: core of rule groups, checked during the run",
                                 size=m.get("first_mus_size"), minimal=None if nm else True))
            elif m.get("first_mus"):
                M = [tuple(e) for e in m["first_mus"]]
                r = dict(base, which="first", size=len(M)); rows.append(r); todo.append((r, ck, M))
            else:
                rows.append(dict(base, which="first", note="no core found in the run"))
        else:
            for i, c in enumerate(res.get("cg_cores") or []):
                r = dict(base, which=f"core_{i}", size=len(c)); rows.append(r)
                M, bad = [], False
                for x in c:
                    t, a, b = x.split(":")
                    if t == "c":
                        M.append(("c", int(a), int(b)))
                    else:
                        z = ds.get((int(a), int(b)), [])
                        bad |= len(z) != 1
                        M += z[:1]
                if i == 0 and m.get("first_mus"):
                    f = [tuple(e) for e in m["first_mus"]]
                    if [":".join(map(str, e[:3])) for e in f] == c:
                        M, bad = f, False
                if bad:
                    r["note"] = "not_reconstructible"
                else:
                    todo.append((r, ck, M))
    if stage == "1":
        seen = {}
        I = pb.inst
        gaps = [(d,) + pb.s0[(n, d)] for (n, d) in pb.sc.absent if (n, d) in pb.s0]
        ab = set(pb.sc.absent)
        cands = [(n, d, s, kk) for (d, s, kk) in gaps for n in range(I.N)
                 if kk in I.nurse_skills[n] and (n, d) not in ab and pb.s0.get((n, d)) != (s, kk)]
        random.Random(info["seed"]).shuffle(cands)
        for run in ("full", "timing"):
            for q, w in enumerate(load(run, sid, "add").get("whynot") or []):
                r = dict(scenario=sid, family=pb.sc.family, run=run, which=f"whynot_{q + 1}", was_flagged_nonminimal="unknown", note=w["status"])
                rows.append(r)
                if w["status"] != "MUS":
                    continue
                n, d, s, kk = cands[q]
                if f"{I.nurses[n]} d{d} {I.shifts[s]}/{I.skills[kk]}" != w["alpha"]:
                    r["note"] = "not_reconstructible"
                    continue
                M = export.parse_mus(w.get("mus") or "")
                r.update(size=len(M), note="empty core: the rules alone reject the proposal" if not M else "")
                if (n, d, s, kk) not in seen:
                    o2 = Oracle(pb); o2.warm(); o2.solver.add_clause([o2.x[n, d, s, kk]])
                    seen[n, d, s, kk] = Checker(o2, t0)
                todo.append((r, seen[n, d, s, kk], M))

    def save(final):
        for r, c, M in todo:
            v = c.memo.get(frozenset(M))
            if v is None:
                r.update(unsat=None, minimal=None, note="not tested within the time limit of the job")
            else:
                r.update(unsat=v[0], minimal=v[1], n_undecided_tests=len(v[2]))
                if r.get("note", "").startswith("not tested"):
                    r["note"] = ""
        f = os.environ.get("REV_OUT")
        o = dict(scenario=sid, final=final, time=time.time() - t0, rows=rows)
        if f:
            json.dump(o, open(f + ".tmp", "w")); os.replace(f + ".tmp", f + ("" if final else ".partial"))
        else:
            print(json.dumps(o)[:3000])
    for i, (r, c, M) in enumerate(todo):
        if time.time() - t0 > SOFT:
            break
        c.first_pass(M)
    save(False)
    for r, c, M in todo:
        if frozenset(M) in c.memo and c.memo[frozenset(M)][2]:
            c.second_pass(M)
    save(True)


def run(stage, P):
    d = os.path.join(OUT, "raw", "audit" + stage)
    os.makedirs(d, exist_ok=True)
    sids = sorted(s for s in os.listdir(ROOTS["full"]) if not s.startswith("cur-Instance24_") and os.path.exists(os.path.join(ROOTS["full"], s, "sat.json")))
    T = {s for s in os.listdir(ROOTS["timing"])}
    random.Random(2).shuffle(sids)
    big = lambda s: s.startswith(("cur-Instance20_", "cur-Instance21_", "cur-Instance22_", "cur-Instance23_"))
    sel = os.environ.get("REV_SEL", "small")
    sids = [s for s in sids if big(s) == (sel == "big")]
    log = open(os.path.join(OUT, "logs", f"audit{stage}.log"), "a", buffering=1)

    def one(s):
        f = os.path.join(d, s + ".json")
        if os.path.exists(f):
            return
        t = time.time()
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "job", stage, s], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             text=True, env=dict(os.environ, REV_OUT=f))
        try:
            _, err = p.communicate(timeout=LIMIT); rc = p.returncode
        except subprocess.TimeoutExpired:
            p.kill(); _, err = p.communicate(); rc = "limit"
        log.write(f"{time.strftime('%H:%M:%S')} {s} rc={rc} {time.time() - t:.0f}s {'' if rc == 0 else (err or '')[-600:]}\n")
    with ThreadPoolExecutor(P) as ex:
        list(ex.map(one, sids))
    log.write(f"{time.strftime('%H:%M:%S')} END audit{stage}\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    run(a[1], int(a[2])) if a[0] == "run" else job(a[1], a[2])
