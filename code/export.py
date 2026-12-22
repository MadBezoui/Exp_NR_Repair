"""Export results/raw/* to the addendum-2 schema: results/runs.csv, expl.csv, trace.csv, published.csv,
plus scenarios.csv, forced.csv, whynot.csv, alternatives.csv and a compact per-family summary."""
import glob, json, os, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scen

CODE = {"B1": "GRD", "B2": "REOPT", "B3": "CPD", "B4": "LNS"}
ALGO = {"CG-MUS": "CG-MUS1", "MUSX": "MUSX", "QX": "QX", "OptUx": "OPTUX", "DEL": "DEL", "CPS-core": "CPS-core",
        "SAT-core": "SAT-core", "IIS-Gurobi": "IIS-Gurobi"}


_S0 = {}


def s0_of(base):
    if base not in _S0:
        try:
            _S0[base] = scen.load_s0(base)
        except Exception:
            _S0[base] = None
    return _S0[base]


def parse_mus(txt):
    out = []
    for tok in str(txt).split():
        if tok.startswith("t"):
            d, s, k, u = tok[1:].split("/")
            out.append(("t", int(d), int(s), int(k), int(u)))
        elif ":" in tok:
            n, d = tok.split(":")[:2]
            out.append(("c", int(n), int(d)))
    return out


def groups(base, M):
    s0 = s0_of(base)
    if s0 is None or not M:
        return None
    G = set()
    for e in M:
        if e[0] == "t":
            G.add((e[1], "target", e[2], e[3]))
        else:
            a = s0.get((e[1], e[2]))
            G.add((e[2], "off") if a is None else (e[2], "shift", a[0]))
    return len(G)


def time_cert(m):
    if m.get("time_cert") is not None:
        return m["time_cert"]
    if m.get("cert") == "cp":
        return m.get("time_cp")
    if m.get("cert") == "cores":
        return m.get("time")
    return None


def fam(f):
    return "A-inrc2-w4" if f in ("inrc2-w4", "") else f


def status(m):
    s = m.get("status", "")
    if s in ("optimal",):
        return "optimal"
    if s.startswith("window-") or s == "feasible":
        return "feasible"
    if s == "unresolved":
        return "infeasible"
    if s == "error":
        return "error"
    return s or "error"


def main(out=scen.RES):
    runs, expl, trace, forced, scenarios, why, alts = [], [], [], [], [], [], []
    for d in sorted(glob.glob(os.path.join(scen.RES, "raw", "*"))):
        J = {}
        for part in ("sat", "exp", "cp", "add", "lit", "mip"):
            p = os.path.join(d, part + ".json")
            if os.path.exists(p):
                try:
                    J[part] = json.load(open(p))
                except Exception:
                    pass
        if not J:
            continue
        info = next(iter(J.values()))["info"]
        info["family"] = fam(info["family"])
        dataset = info["base"].split("_")[0] if not scen.is_ext(info["base"]) else info["base"]
        key = dict(family=info["family"], dataset=dataset, instance=info["base"], scenario=info["scenario"],
                   disruption=info.get("disruption", "absence"), severity=info.get("severity", ""), k=info["k"],
                   L=info["L"], nurses=info["n_nurses"], days=28 if "w8" not in info["base"] else 56)
        scenarios.append(info)
        fr = (J.get("sat") or {}).get("forced", [])
        add = J.get("add") or {}
        for part, j in J.items():
            for m in j.get("methods", []):
                meth = CODE.get(m["method"], m["method"])
                r = dict(key, method=meth, status=status(m), cost=m.get("cost"), changes=m.get("changed"),
                         targets_given_up=m.get("relaxed"), time_first=m.get("time_first", m.get("time")),
                         time_best=m.get("time_best", m.get("time")), time_total=m.get("time"),
                         lb=m.get("lb_cp") if m.get("lb_cp") is not None else m.get("lb"),
                         valid=m.get("check_ok"), iterations=m.get("iterations"), oracle_calls=m.get("sat_calls"),
                         n_mus=m.get("n_cores"), cores_minimal_share=(1 - m["nonminimal"] / m["n_cores"]) if m.get("n_cores") else None,
                         mus1_size=m.get("first_mus_size", m.get("mus1_size")), mus1_time=m.get("first_mus_time"),
                         mus_min=m.get("core_min"), mus_mean=m.get("core_mean"), mus_max=m.get("core_max"),
                         window=m.get("window"), cert=m.get("cert"), time_first_loop=m.get("time_first_loop"),
                         cost_first_loop=m.get("cost_first_loop"), mus_locality_mean=m.get("mus_locality_mean"),
                         mus_locality_max=m.get("mus_locality_max"), extra=m.get("max_changes_per_nurse"),
                         nonminimal=m.get("nonminimal"), first_mus_time=m.get("first_mus_time"), relaxed=m.get("relaxed"),
                         lb_cores=m.get("lb_cores"), nrp_cost=m.get("nrp_cost"), cost_wickert=m.get("cost_wickert"),
                         wk_changes=m.get("wk_changes"), wk_orig=m.get("wk_orig"), wk_short=m.get("wk_short"))
                if m.get("cost") is None and r["status"] in ("optimal", "feasible"):
                    r["status"] = "infeasible" if meth == "GRD" else r["status"]
                if meth in ("CG", "CG-pure", "CG-raw", "CG-W") or meth.startswith("CG-"):
                    r["time_cert"] = time_cert(m)
                    r["reason_groups"] = m["reason_groups"] if m.get("hard_infeasible") else \
                        groups(info["base"], [tuple(e) for e in m.get("first_mus") or []])
                    r["hard_infeasible"] = bool(m.get("hard_infeasible"))
                    r["lb_mus"] = m.get("lb_cores")
                    r["cert_mus"] = int(m.get("lb_cores") is not None and m.get("cost") is not None and m["lb_cores"] >= m["cost"])
                if meth == "CG":
                    r.update(forced=sum(1 for f in fr if f.get("exact")), discretionary=sum(1 for f in fr if f.get("exact") is False),
                             forced_by_cores=sum(1 for f in fr if f.get("core")),
                             time_forced_exact=sum(f.get("time_exact", 0) for f in fr),
                             time_forced_cores=sum(f.get("time_core", 0) for f in fr))
                    if add.get("alternatives"):
                        r["alt_costs"] = ";".join(str(a.get("cost")) for a in add["alternatives"])
                    for q, v in (add.get("questions") or {}).items():
                        if q.startswith("q"):
                            r[q] = v
                if meth == "MIP-SEQ":
                    r.update(q1_s=m.get("q1_s"), q2_s=m.get("q2_s"), q3_s=m.get("q3_s"), q4_s=m.get("q4_s"),
                             forced=m.get("forced"), discretionary=m.get("discretionary"), time_cert=m.get("time_cert"),
                             alt_costs=";".join(str(a.get("cost")) for a in m.get("alternatives") or []),
                             mus1_size=m.get("expl_size"), mus1_time=m.get("time_expl"))
                elif meth.startswith("MIP-"):
                    r.update(time_cert=m.get("time_cert"), cert=m.get("cert"))
                if meth == "SEQ":
                    r.update(forced=m.get("forced"), discretionary=(m.get("changed") or 0) - (m.get("forced") or 0),
                             oracle_calls=m.get("cp_calls"))
                runs.append(r)
                for (t, ub, lb) in m.get("trace") or []:
                    trace.append(dict(key, method=meth, t=t, ub=ub, lb=lb))
                if not m.get("trace") and m.get("cost") is not None:
                    trace.append(dict(key, method=meth, t=m.get("time_best", m.get("time")), ub=m.get("cost"),
                                      lb=m.get("lb_cp", m.get("lb"))))
            for e in j.get("explanations", []):
                if e.get("algo") == "IIS-Gurobi":
                    continue
                expl.append(dict(key, query="omega", algo=ALGO.get(e.get("algo"), e.get("algo")), status=e.get("status"),
                                 size=e.get("size"), locality_days=e.get("max_dist", e.get("locality_days")), time=e.get("time"),
                                 oracle_calls=e.get("oracle_calls"), n_mus=1 if e.get("status") in ("MUS", "core") else 0,
                                 valid=e.get("verified_unsat", e.get("valid")),
                                 minimal=e.get("verified_minimal", e.get("minimal")), nurses_in_mus=e.get("n_nurses_in_mus"),
                                 n_query=e.get("n_query"), targets_dropped=e.get("targets_dropped"),
                                 reason_groups=e.get("reason_groups") if e.get("hard_infeasible") else
                                 (groups(info["base"], parse_mus(e["mus"])) if e.get("mus") else None),
                                 hard_infeasible=bool(e.get("hard_infeasible"))))
                tl = float(info.get("tl") or j.get("env", {}).get("tl") or 60)
                if expl[-1]["status"] == "MUS" and (expl[-1]["time"] or 0) > tl:
                    # runs of the exp part before the QX/MUSX time limit (12 Dec 01:00) ran these to completion:
                    # an explanation found after the method's limit counts as a timeout at the limit
                    expl[-1].update(status="timeout", time_unbounded=expl[-1]["time"], time=tl)
            for err in j.get("errors", []):
                runs.append(dict(key, method=f"ERROR-{part}", status="error", note=err[-200:].replace("\n", " ")))
        for f in fr:
            forced.append(dict(key, **f))
        for w in add.get("whynot") or []:
            why.append(dict(key, **w))
            expl.append(dict(key, query="whynot", algo="CG-MUS1", status=w.get("status"), size=w.get("size"),
                             reason_groups=groups(info["base"], parse_mus(w["mus"])) if w.get("mus") else None,
                             locality_days=w.get("locality_days"), time=w.get("time_mus"), oracle_calls=w.get("oracle_calls"),
                             n_mus=1, valid=None, minimal=None))
        for a in add.get("alternatives") or []:
            alts.append(dict(key, **a))
    for name, rows in (("runs", runs), ("expl", expl), ("trace", trace), ("forced", forced), ("scenarios", scenarios),
                       ("whynot", why), ("alternatives", alts)):
        pd.DataFrame(rows).to_csv(os.path.join(out, name + ".csv"), index=False)
    # published.csv (families B/C): published roster, source
    pub = []
    for s in scenarios:
        if scen.is_ext(s["base"]):
            pub.append(dict(group={"B-wickert-cont": "consecutive", "B-wickert-rand": "single", "C-lisbon32": "lisbon",
                                   "C-lisbon19": "lisbon"}.get(s["family"], ""), instance=s["base"], published="sol-week*.txt",
                            source="github.com/toniwickert/thesis download/2017/reroster/instances.zip", objective=None))
    PUB = pd.DataFrame(pub)
    fl = os.path.join(scen.RES, "published_lisbon.csv")
    if os.path.exists(fl):          # published objective values of Wickert et al. (2019), Lisbon, per horizon
        PUB = pd.concat([pd.read_csv(fl), PUB], ignore_index=True)
    PUB.to_csv(os.path.join(out, "published.csv"), index=False)
    summary(pd.DataFrame(runs), pd.DataFrame(expl), out)
    print({n: len(r) for n, r in (("runs", runs), ("expl", expl), ("trace", trace), ("forced", forced), ("scenarios", scenarios))})


def summary(R, E, out):
    if R.empty:
        return
    R = R[~R.method.astype(str).str.startswith("ERROR")].copy()
    best = R[(R.valid == True)].groupby("scenario").cost.min()
    R["gap"] = R.cost - R.scenario.map(best)
    rows = []
    for (f, m), g in R.groupby(["family", "method"]):
        rows.append(dict(family=f, method=m, n=len(g), optimal=(g.status == "optimal").mean(),
                         best_found=(g.gap == 0).mean(), cost_mean=g.cost.mean(), changes_mean=g.changes.mean(),
                         time_median=g.time_total.median(), time_first_median=g.time_first.median(),
                         unresolved=(g.cost.isna()).mean(), mus1_mean=g.mus1_size.mean() if "mus1_size" in g else None,
                         forced_share=(g.forced.sum() / (g.forced.sum() + g.discretionary.sum())) if "forced" in g and (g.forced.sum() + g.discretionary.sum()) > 0 else None,
                         cert_mus=g.cert_mus.mean() if "cert_mus" in g else None))
    pd.DataFrame(rows).to_csv(os.path.join(out, "summary_by_method.csv"), index=False)


if __name__ == "__main__":
    main()
