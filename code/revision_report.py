"""Assemble results/revision/*.csv and the key figures (report.md) from results/revision/raw."""
import glob, json, os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import revision as RV
OUT = RV.OUT
L = []
P = lambda *a: L.append(" ".join(str(x) for x in a))
fam = lambda s: str(s)[0]


def table(d, idx=True):
    d = d.reset_index() if idx else d
    P("| " + " | ".join(map(str, d.columns)) + " |"); P("|" + "---|" * len(d.columns))
    for r in d.itertuples(index=False):
        P("| " + " | ".join("" if x is None or (isinstance(x, float) and np.isnan(x)) else (f"{x:.2f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)) for x in r) + " |")
    P()


def files(t):
    return [json.load(open(f)) for f in sorted(glob.glob(os.path.join(OUT, "raw", t, "*.json")))]


def planned(t):
    return sum(1 for _ in open(os.path.join(OUT, f"plan_{t}.csv")))


def xval():
    F = files("xval")
    D = pd.DataFrame([r for o in F for r in o["rows"]])
    D.to_csv(os.path.join(OUT, "oracle_xval.csv"), index=False)
    D["F"] = D.family.map(fam)
    P("## 1. SAT against CP-SAT feasibility"); P(f"{len(F)} scenarios of {planned('xval')} planned, {len(D)} activation sets.")
    unk = D[["sat_status", "cp_status"]].eq("UNKNOWN")
    dec = D[~unk.any(axis=1)]
    P(f"Decided by both: {len(dec)}; agreement: {(dec.sat_status == dec.cp_status).sum()}; disagreements: {(dec.sat_status != dec.cp_status).sum()}; UNKNOWN: SAT {unk.sat_status.sum()}, CP-SAT {unk.cp_status.sum()}.")
    for c in ("sat_roster_ok", "cp_roster_ok"):
        v = D[c][D[c].isin([True, False])]
        P(f"{c}: {(v == True).sum()} of {len(v)} rosters accepted by the checker and keeping every element of Q.")
    P()
    g = D.assign(sat=D.sat_status.eq("SAT"), unsat=D.sat_status.eq("UNSAT"), unk=unk.any(axis=1), eq=~unk.any(axis=1) & D.sat_status.eq(D.cp_status))
    table(g.groupby(["F", "q_type", "q_subtype"]).agg(n=("sat", "size"), SAT=("sat", "sum"), UNSAT=("unsat", "sum"), unknown=("unk", "sum"), agree=("eq", "sum")))
    short = [o["scenario"] + f" ({len(o['rows'])}, repair {o['repair_status']})" for o in F if len(o["rows"]) < 30]
    P("Scenarios with fewer than 30 sets:", ", ".join(short) or "none"); P()
    P(dec[dec.sat_status != dec.cp_status].to_csv(index=False) if (dec.sat_status != dec.cp_status).any() else "No disagreement.")


def checker():
    D = pd.read_csv(os.path.join(OUT, "checker_agreement.csv"), low_memory=False)
    P("## 1b. Declared cost against the checker")
    D["compared"], D["eq"] = D.equal.notna(), D.equal.eq(True) | D.equal.eq("True")
    table(D.groupby("source").agg(rows=("cost", "size"), compared=("compared", "sum"), equal=("eq", "sum")))
    P("The comparison uses the values stored at run time: the rosters were not kept, so the checker was not run again. For the three sources it is "
      "the solver objective, the last incumbent of the conflict search, or the proven bound of a run closed as optimal. GRD, REOPT, SEQ, MIP-SEQ, FM, LSU, VND-G and FAIR declare no comparable cost."); P()


def jac(a, b):
    a, b = set(a), set(b)
    return 1.0 if not a | b else len(a & b) / len(a | b)


def wt():
    F = files("wt")
    import run_scenario
    by = {(o["scenario"], o["scheme"]): o for o in F}
    pbs, rows = {}, []
    S = pd.read_csv(os.path.join(os.path.dirname(OUT), "scenarios.csv")).set_index("scenario")
    for sid in {o["scenario"] for o in F}:
        r = S.loc[sid]
        pb = run_scenario.problem(r.base, int(r.k), int(r.L), int(r.seed))
        pbs[sid] = {s: {f"{n}:{d}": v for (n, d), v in RV.weights(pb, s).items()} for s in RV.SCHEMES}
    for o in F:
        w, r0 = pbs[o["scenario"]], by.get((o["scenario"], "W0"))
        cost = lambda x, s: sum(w[s][c] for c in x["changes"]) + (1 + sum(w[s].values())) * x["targets_missing"]
        s = o["scheme"]
        a = o.get("alternatives") or []
        q = dict(scenario=o["scenario"], family=fam(o["family"]), scheme=s, status=o["status"], cost=o.get("cost"), targets_missing=o.get("targets_missing"),
                 n_changes=o.get("n_changes"), changes=" ".join(o.get("changes", [])), forced=" ".join(o["forced"]) if "forced" in o else None,
                 forced_undecided=len(o.get("undecided", [])), alt_costs=" ".join(str(x.get("cost")) for x in a), alt_status=" ".join(x["status"] for x in a),
                 cost_W0=o.get("cost_W0"))
        if r0 and r0["status"] == o["status"] == "optimal":
            q.update(cost_of_W0_repair=cost(r0, s), W0_repair_optimal=cost(r0, s) == o["cost"], repair_optimal_under_W0=o["cost_W0"] == r0["cost"],
                     same_targets=o["targets_missing"] == r0["targets_missing"], jaccard_changes=jac(o["changes"], r0["changes"]),
                     excess_W0=o["cost_W0"] - r0["cost"])
            if not o.get("undecided") and not r0.get("undecided"):
                f, f0 = set(o["forced"]), set(r0["forced"])
                q.update(jaccard_forced=jac(f, f0), n_forced=len(f), n_forced_W0=len(f0), forced_kept=len(f & f0))
            c = r0.get("control")
            if s == "W0" and c and c["status"] == "optimal":
                q["jaccard_control"] = jac(c["changes"], o["changes"])
            z, z0 = [x.get("cost") for x in a if x["status"] == "optimal"], [x.get("cost") for x in r0.get("alternatives", []) if x["status"] == "optimal"]
            if len(z) == len(z0) == 3:
                q.update(alt_gap=(z[0] - o["cost"]), alt_tied=sum(x == o["cost"] for x in z), alt_tied_W0=sum(x == r0["cost"] for x in z0),
                         alt_agree=sum((x == o["cost"]) == (y == r0["cost"]) for x, y in zip(z, z0)) == 3)
        rows.append(q)
    D = pd.DataFrame(rows).sort_values(["scenario", "scheme"])
    D.to_csv(os.path.join(OUT, "weights.csv"), index=False)
    P("## 2. Weight sensitivity"); P(f"{len(D)} runs of {planned('wt')} planned.")
    pct = lambda s: 100 * s.dropna().astype(float).mean() if s.notna().any() else np.nan
    for name, X in (("A and C", D), ("A", D[D.family == "A"]), ("C", D[D.family == "C"])):
        g = []
        for s, x in X.groupby("scheme"):
            y = x[x.cost_of_W0_repair.notna()]
            g.append(dict(scheme=s, runs=len(x), proven=pct(x.status.eq("optimal")), hard_infeasible=int(x.status.eq("hard_infeasible").sum()), pairs=len(y),
                          W0_repair_still_optimal=pct(y.W0_repair_optimal), optimal_under_W0=pct(y.repair_optimal_under_W0),
                          excess_W0_mean=y.excess_W0.mean(), J_changes_mean=y.jaccard_changes.mean(), J_changes_median=y.jaccard_changes.median(),
                          J_control_mean=y.jaccard_control.mean() if "jaccard_control" in y else np.nan,
                          J_forced_mean=y.jaccard_forced.mean(), J_forced_median=y.jaccard_forced.median(), n_forced_pairs=int(y.jaccard_forced.notna().sum()),
                          forced_W0_still_forced=100 * y.forced_kept.sum() / max(1, y.n_forced_W0.sum()), forced_share=100 * y.n_forced.sum() / max(1, y[y.n_forced.notna()].n_changes.sum()),
                          alt_tie_pattern_same=pct(y.alt_agree), alts_tied_mean=y.alt_tied.mean(), same_targets=pct(y.same_targets)))
        P(f"### {name}"); table(pd.DataFrame(g), False)
    P("J_control compares two optima of the same problem W0 found with two solver seeds: a Jaccard below 1 there is due to ties only. Two empty sets have Jaccard 1. "
      "alt_tie_pattern_same: the three next repairs tie with the optimum at the same ranks as under W0."); P()


def p2():
    F = files("p2")
    D = pd.DataFrame(F).sort_values(["kind", "base", "severity"])
    D["level"] = [__import__("disrupt").KINDS[k].index(s) + 1 for k, s in zip(D.kind, D.severity)]
    D.to_csv(os.path.join(OUT, "p2_paired.csv"), index=False)
    P("## 3. Paired severities"); P(f"{len(D)} scenarios of {planned('p2')} planned.")
    table(D.groupby(["kind", "level"]).agg(severity=("severity", "first"), n=("status", "size"), optimal=("status", lambda s: s.eq("optimal").sum()),
          hard_infeasible=("status", lambda s: s.eq("hard_infeasible").sum()), cost_mean=("cost", "mean"), cost_median=("cost", "median"),
          targets_missing_mean=("targets_missing", "mean"), change_cost_mean=("change_cost", "mean"), changes_median=("n_changes", "median")))
    g = []
    for k, x in D.groupby("kind"):
        w = x.pivot(index="base", columns="level", values="cost")[lambda z: z.index.isin(x[x.status == "optimal"].groupby("base").size().loc[lambda s: s == 3].index)]
        g.append(dict(kind=k, bases_with_3_optima=len(w), mean_1=w[1].mean(), mean_2=w[2].mean(), mean_3=w[3].mean(), median_1=w[1].median(), median_2=w[2].median(),
                      median_3=w[3].median(), nondecreasing=int(((w[1] <= w[2]) & (w[2] <= w[3])).sum())))
    P("On the bases where the three severities are solved to optimality:"); table(pd.DataFrame(g), False)


def mem():
    D = pd.DataFrame(files("mem"))
    D.to_csv(os.path.join(OUT, "peak_memory.csv"), index=False)
    D["F"] = D.family.map(fam)
    P("## 4. Peak memory"); P(f"{len(D)} runs of {planned('mem')} planned. Peak working set of the whole process (MB), Python and instance included.")
    table(D.groupby(["F", "method"]).agg(n=("wall_s", "size"), peak_median=("peak_rss_mb", "median"), peak_max=("peak_rss_mb", "max"), wall_median=("wall_s", "median"),
          wall_max=("wall_s", "max"), cpu_median=("cpu_s", "median"), cpu_max=("cpu_s", "max")))


def audit():
    A = [r for s in "12" for o in files("audit" + s) for r in o["rows"]]
    for s in "12":                                      # jobs cut by the hard limit: first pass only
        for f in glob.glob(os.path.join(OUT, "raw", "audit" + s, "*.partial")):
            if not os.path.exists(f[:-8]):
                A += json.load(open(f))["rows"]
    D = pd.DataFrame(A)
    D.to_csv(os.path.join(OUT, "core_audit.csv"), index=False)
    D["F"] = D.family.map(fam)
    P("## 5. Certification of the cores"); P(f"Jobs: stage 1 {len(files('audit1'))}, stage 2 {len(files('audit2'))}, of 1 532 or so scenarios each.")
    D["kind"] = np.where(D.which.eq("first"), "first core", np.where(D.which.str.startswith("core"), "all cores", "why-not"))
    D["note"] = D.note.fillna("")
    for kind in ("first core", "all cores", "why-not"):
        X = D[D.kind == kind]
        T = X[X.unsat.notna() | X.minimal.notna() | X.note.str.startswith("not tested")]
        T = T[~T.note.str.startswith(("hard rules", "empty core"))]
        g = []
        for (r, f), x in T.groupby(["run", "F"]):
            allx = X[(X.run == r) & (X.F == f)]
            g.append(dict(run=r, family=f, stored=len(allx), tested=len(x), minimal=100 * x.minimal.eq(True).mean(), undecided=100 * x.minimal.isna().mean(),
                          not_minimal=100 * x.minimal.eq(False).mean(), not_unsat=int(x.unsat.eq(False).sum()), unsat_undecided=int(x.unsat.isna().sum()),
                          not_reconstructible=int(allx.note.eq("not_reconstructible").sum()), empty=int(allx.note.str.startswith("empty core").sum()), hard_infeasible=int(allx.note.str.startswith("hard rules").sum())))
        P(f"### {kind}"); table(pd.DataFrame(g), False)


for f in (xval, checker, wt, p2, mem, audit):
    try:
        f()
    except Exception as e:
        P(f"[{f.__name__}: not available yet: {e!r}]"); P()
open(os.path.join(OUT, "report.md"), "w", encoding="utf8").write("\n".join(L))
print("\n".join(L))
