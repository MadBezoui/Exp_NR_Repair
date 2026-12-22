# SYNTHETIC data, only to test make_report.py. Never use these numbers in the paper.
import numpy as np, pandas as pd
rng = np.random.default_rng(0)
rows, expl, trace = [], [], []
methods = ["CG", "CG-raw", "CG-W", "SEQ", "RC2", "FM", "LSU", "CPD", "IP-W-full", "IP-W-abs", "IP-W-f2l", "IP-W-f2e",
           "IP-MP", "FAIR", "VND", "LNS", "GRD", "REOPT", "CG-noloc", "CG-nodisj", "CG-nogreedy", "CG-noinc", "CG-nowarm"]
other = [("demand", "+5%"), ("demand", "+10%"), ("demand", "+20%"), ("request-dayoff", "1"), ("request-dayoff", "3"),
         ("request-shift", "2"), ("request-weekend", "1"), ("rule", "cmax-1"), ("rule", "nights<=3")]
for fam, ninst in [("A", 12), ("B", 4), ("C", 2), ("D", 3), ("E", 2)]:
    for i in range(ninst):
        nurses = int(rng.choice([30, 40, 50, 60, 80, 100, 120])); days = int(rng.choice([28, 56]))
        for sc in range(14):
            k = int(rng.integers(1, 4)); L = int(rng.choice([1, 3, 5, 7]))
            dis, sev = ("absence", "") if (fam != "A" or sc < 9) else other[int(rng.integers(len(other)))]
            opt = float(rng.integers(0, 40))
            hard_inf = dis != "absence" and rng.random() < 0.08
            for m in methods:
                if dis != "absence" and m not in ("CG",):
                    continue
                t = float(rng.lognormal(0, 1.2)) * (1 + nurses / 60)
                st = "optimal" if rng.random() < 0.9 else "timeout"
                if m in ("VND", "LNS", "GRD", "REOPT", "FAIR"): st = "feasible"
                if hard_inf: st = "infeasible"
                cost = opt * (1 + (0 if m.startswith("CG") or m in ("RC2", "CPD", "SEQ") else rng.random() * 0.5)) \
                    if st in ("optimal", "feasible") else np.nan
                rows.append(dict(family=fam, dataset=f"{fam}{i}", instance=f"{fam}{i}", scenario=sc, disruption=dis,
                                 severity=sev, k=k, L=L, nurses=nurses, days=days, method=m, status=st,
                                 cost=cost, changes=None if np.isnan(cost) else cost / 1.6,
                                 targets_given_up=int(rng.random() < 0.1), time_first=t / 3, time_best=t, time_total=t,
                                 valid=1, iterations=int(rng.integers(2, 40)), oracle_calls=int(rng.integers(10, 400)),
                                 cores_minimal_share=rng.random(), mus1_size=int(rng.integers(2, 30)),
                                 forced=int(rng.integers(0, 5)), discretionary=int(rng.integers(0, 5)),
                                 forced_by_cores=int(rng.integers(0, 3)), time_forced_exact=t, time_forced_cores=t / 10,
                                 alt_costs="5;5;6" if m == "CG" else "", reason_groups=int(rng.integers(1, 9)),
                                 q1_s=t / 4, q2_s=t * 1.3, q3_s=t * 1.6, q4_s=t * 1.8))
                if m in ("CG", "CG-W", "RC2", "CPD", "LNS", "VND") and dis == "absence" and st != "infeasible":
                    tt, c = t / 5, cost * 2 + 10 if not np.isnan(cost) else 50
                    for _ in range(4):
                        trace.append(dict(family=fam, instance=f"{fam}{i}", scenario=sc, method=m, t=tt, ub=c, lb=0))
                        tt *= 1.7; c = max(cost if not np.isnan(cost) else c, c * 0.7)
            if dis != "absence":
                continue
            for a in ["CG-MUS1", "MUSX", "QX", "OPTUX", "MARCO", "CPS-core", "SAT-core"]:
                expl.append(dict(family=fam, instance=f"{fam}{i}", scenario=sc, disruption=dis, k=k, L=L, query="omega",
                                 algo=a, status="ok", size=int(rng.integers(2, 20)) * (3 if "core" in a else 1),
                                 locality_days=int(rng.integers(0, 6)), time=float(rng.lognormal(-1, 1)),
                                 oracle_calls=int(rng.integers(5, 100)), valid=1, minimal=0 if "core" in a else 1,
                                 reason_groups=int(rng.integers(1, 9))))
            for a in ["CG", "LBX"]:
                expl.append(dict(family=fam, instance=f"{fam}{i}", scenario=sc, disruption=dis, query="alt3", algo=a,
                                 status="ok", size=int(rng.integers(3, 12)), time=float(rng.lognormal(0, 1)),
                                 oracle_calls=int(rng.integers(2, 30))))
            for w in range(3):
                feas = rng.random() < 0.6
                expl.append(dict(family=fam, instance=f"{fam}{i}", scenario=sc, disruption=dis, query="whynot", algo="CG",
                                 status="ok", size=int(rng.integers(1, 8)), time=float(rng.lognormal(-1.5, 1)),
                                 oracle_calls=int(rng.integers(0, 10)), cached=int(rng.random() < 0.4),
                                 cost_with_alpha=float(opt + rng.integers(1, 9)) if feas else np.nan))
pd.DataFrame(rows).to_csv("/tmp/analysis_test/results/runs.csv", index=False)
pd.DataFrame(expl).to_csv("/tmp/analysis_test/results/expl.csv", index=False)
pd.DataFrame(trace).to_csv("/tmp/analysis_test/results/trace.csv", index=False)
pd.DataFrame([dict(group="single", instance="B0", published=10, source="wickert2019", objective="wickert"),
              dict(group="lisbon", instance="C0", published=5, source="moz2007", objective="changes")]).to_csv(
    "/tmp/analysis_test/results/published.csv", index=False)
print("synthetic written")
