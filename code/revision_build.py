"""Construction times of the models, and the parts of the why-not answer (revision of 22 December 2026).

The clock of the timing run starts at different points for different methods: the integer programs include the
construction of their model, CG starts once its SAT encoding is loaded, and CP-SAT alone starts once its model is built.
This script measures the missing construction times on the scenarios of the timing run, one process, nothing else on the
machine, so that every method can be reported with its model construction included. It also reads, in the raw results of
the timing run, the time of the reason alone in the why-not answer of MIP-SEQ (its q4_s adds the price of the proposal).

  python code/revision_build.py        -> results/revision/build_times.csv (one row per scenario, resumable)

Columns, in seconds, median of three repetitions (one above 20 s):
  t_sat     Oracle(pb) and warm()          SAT encoding of CG, loaded in the solver (also used by RC2, FM and LSU)
  t_first   the same, then the first check and the shrinking of its conflict with the budgets of CG
            (only when the timing run did it within 61 s): control of q1_s + t_sat
  t_cp      cpm._scenario_model(pb)        model of CP-SAT
  t_ip      mip.build(pb)                  integer program of the repair
  t_ipo     mipseq.MipOracle(pb)           model of the explanations of MIP-SEQ, with its check of the targets
  ip_why, ip_why_calls                     MIP-SEQ, first question (timing run)
  ip_whynot_reason, ip_whynot_total        MIP-SEQ, first why-not question (timing run), without and with the price
  cg_q1, cg_whynot_reason, cg_whynot_price CG, same questions (timing run)"""
import csv, json, os, statistics, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("OMP_NUM_THREADS", "1")
import pandas as pd
import scen, cg, cpm, mip, mipseq
from oracle import Oracle
from run_scenario import problem

RAW = os.path.join(scen.ROOT, "results", "timing", "raw")
OUT = os.path.join(scen.ROOT, "results", "revision", "build_times.csv")
COLS = ["family", "scenario", "nurses", "days", "t_sat", "t_first", "t_cp", "t_ip", "t_ipo", "ip_why", "ip_why_calls",
        "ip_whynot_reason", "ip_whynot_total", "cg_q1", "cg_whynot_reason", "cg_whynot_price", "reps", "error"]


def rep(f, n=3):
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        r = f()
        ts.append(time.perf_counter() - t)
        if hasattr(r, "close"):
            r.close()
        del r
        if ts[-1] > 20:
            break
    return statistics.median(ts), len(ts)


def method(part, name):
    for m in part.get("methods", []):
        if m.get("method") == name:
            return m
    return {}


def load(sid, part):
    try:
        return json.load(open(os.path.join(RAW, sid, part + ".json")))
    except Exception:
        return {}


def main():
    S = pd.read_csv(os.path.join(scen.ROOT, "results", "timing_sample.csv"))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    done = set(pd.read_csv(OUT).scenario) if os.path.exists(OUT) else set()
    new = not done
    with open(OUT, "a", newline="") as f:
        w = csv.DictWriter(f, COLS)
        if new:
            w.writeheader()
        for row in S.itertuples():
            if "Instance24" in row.base:
                continue
            k = int(row.k) if str(row.k).isdigit() else row.k
            pb = problem(row.base, k, int(row.L), int(row.seed))
            sid = pb.sc.sid
            if sid in done:
                continue
            r = dict(family=row.family, scenario=sid, nurses=pb.inst.N, days=pb.inst.n_days)
            sat, add, mp_ = load(sid, "sat"), load(sid, "add"), load(sid, "mip")
            c, s = method(sat, "CG"), method(mp_, "MIP-SEQ")
            r["cg_q1"] = c.get("first_mus_time")
            wn, wi = (add.get("whynot") or [{}])[0], (s.get("whynot") or [{}])[0]
            r["cg_whynot_reason"], r["cg_whynot_price"] = wn.get("time_mus"), wn.get("time_cost")
            r["ip_why"], r["ip_why_calls"] = s.get("time_expl"), s.get("expl_calls")
            r["ip_whynot_reason"], r["ip_whynot_total"] = wi.get("time_mus"), wi.get("time")

            def enc():
                o = Oracle(pb)
                o.warm()
                return o

            def first():
                o = enc()
                sat_, res = o.solve(list(o.soft), 100000)
                if sat_ is False and res:
                    cg.minimise(o, res, pb, {}, "far", 20000)
                return o
            try:
                r["t_sat"], r["reps"] = rep(enc)
                if r["cg_q1"] is not None and r["cg_q1"] <= 61 and not c.get("hard_infeasible"):
                    r["t_first"] = rep(first)[0]
                r["t_cp"] = rep(lambda: cpm._scenario_model(pb))[0]
                if mp_:
                    r["t_ip"] = rep(lambda: mip.build(pb, None, "w", "HIGHS"))[0]
                    r["t_ipo"] = rep(lambda: mipseq.MipOracle(pb))[0]
            except Exception as e:
                r["error"] = repr(e)[:200]
            w.writerow(r)
            f.flush()
            print(sid, {a: (round(b, 3) if isinstance(b, float) else b) for a, b in r.items() if a.startswith("t_")},
                  flush=True)


if __name__ == "__main__":
    main()
