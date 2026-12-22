"""Phase 3 analysis: summary.md, tables (CSV) and figures (PDF) in results/figures.
Performance profiles (Dolan-More) on cost and time, anytime profiles, scaling, Wilcoxon signed-rank tests
with Holm correction and effect sizes (matched-pairs rank-biserial r), MUS size distributions, cost of
explanation (CG vs CG-raw), forced rate and test agreement."""
import os, sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.stats import wilcoxon
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scen

RES = scen.RES
FIG = os.path.join(RES, "figures")
TAB = os.path.join(RES, "tables")
MAIN = ["CG", "CPD", "CG-raw", "CG-pure", "SEQ", "RC2", "LNS", "REOPT", "GRD", "IP-W-full", "IP-W-abs", "IP-W-f2l",
        "IP-W-f2e", "IP-MP", "FAIR", "VND", "FM", "LSU", "CG-W"]
plt.rcParams.update({"font.size": 9, "figure.dpi": 150})


def load():
    R = pd.read_csv(os.path.join(RES, "runs.csv"))
    R = R[~R.method.astype(str).str.startswith("ERROR")].copy()
    E = pd.read_csv(os.path.join(RES, "expl.csv")) if os.path.exists(os.path.join(RES, "expl.csv")) else pd.DataFrame()
    T = pd.read_csv(os.path.join(RES, "trace.csv")) if os.path.exists(os.path.join(RES, "trace.csv")) else pd.DataFrame()
    F = pd.read_csv(os.path.join(RES, "forced.csv")) if os.path.exists(os.path.join(RES, "forced.csv")) else pd.DataFrame()
    R.loc[R.valid != True, "cost"] = np.nan
    best = R.groupby("scenario").cost.min()
    R["best"] = R.scenario.map(best)
    R["gap"] = R.cost - R.best
    return R, E, T, F


def perf_profile(R, methods, col, fname, xlabel, logx=True):
    P = R[R.method.isin(methods)].pivot_table(index="scenario", columns="method", values=col, aggfunc="first")
    P = P.dropna(how="all")
    if P.empty:
        return
    if col == "cost":
        P = P + 1.0                      # costs may be 0
    m = P.min(axis=1)
    ratio = P.div(m, axis=0).fillna(np.inf)
    taus = np.logspace(0, 3, 200) if logx else np.linspace(1, 10, 200)
    fig, ax = plt.subplots(figsize=(5, 3.2))
    for meth in [x for x in methods if x in ratio]:
        ax.step(taus, [(ratio[meth] <= t).mean() for t in taus], where="post", label=meth)
    if logx:
        ax.set_xscale("log")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("share of scenarios")
    ax.set_ylim(0, 1.02)
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, fname))
    plt.close(fig)


def anytime(T, R, methods, fname):
    if T.empty:
        return
    best = R.groupby("scenario").cost.min()
    ts = np.logspace(-2, np.log10(60), 120)
    fig, ax = plt.subplots(figsize=(5, 3.2))
    for meth in methods:
        g = T[T.method == meth]
        if g.empty:
            continue
        sc = g.scenario.unique()
        vals = []
        for t in ts:
            ok = 0
            for s, gg in g.groupby("scenario"):
                h = gg[gg.t <= t]
                if len(h) and np.isfinite(best.get(s, np.nan)) and h.ub.min() <= best[s]:
                    ok += 1
            vals.append(ok / max(1, len(sc)))
        ax.step(ts, vals, where="post", label=meth)
    ax.set_xscale("log")
    ax.set_xlabel("time (s)")
    ax.set_ylabel("share at the best known cost")
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, fname))
    plt.close(fig)


def holm(p):
    p = np.asarray(p, float)
    o = np.argsort(p)
    adj = np.empty_like(p)
    run = 0
    for i, j in enumerate(o):
        run = max(run, (len(p) - i) * p[j])
        adj[j] = min(1, run)
    return adj


def tests(R, ref, others, col):
    rows = []
    for m in others:
        P = R[R.method.isin([ref, m])].pivot_table(index="scenario", columns="method", values=col, aggfunc="first").dropna()
        if len(P) < 5 or m not in P or ref not in P:
            continue
        d = P[ref] - P[m]
        nz = d[d != 0]
        if len(nz) < 5:
            rows.append(dict(ref=ref, other=m, measure=col, n=len(P), median_diff=d.median(), p=1.0, r=0.0))
            continue
        st = wilcoxon(P[ref], P[m], zero_method="wilcox")
        rk = nz.abs().rank()
        r = (rk[nz > 0].sum() - rk[nz < 0].sum()) / rk.sum()
        rows.append(dict(ref=ref, other=m, measure=col, n=len(P), median_diff=d.median(), p=st.pvalue, r=r))
    T = pd.DataFrame(rows)
    if not T.empty:
        T["p_holm"] = holm(T.p.values)
    return T


def fmt(x, nd=2):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "-"
    return f"{x:.{nd}f}" if isinstance(x, (float, np.floating)) else str(x)


def main():
    os.makedirs(FIG, exist_ok=True)
    os.makedirs(TAB, exist_ok=True)
    R, E, T, F = load()
    md = ["# Summary of the experiments", ""]
    S = pd.read_csv(os.path.join(RES, "scenarios.csv"))
    md += [f"Scenarios: {len(S)}; by family: " + ", ".join(f"{k} {v}" for k, v in S.family.value_counts().items()), ""]
    # per family and method
    rows = []
    for (f, m), g in R.groupby(["family", "method"]):
        rows.append(dict(family=f, method=m, n=len(g), optimal=(g.status == "optimal").mean(), best_found=(g.gap == 0).mean(),
                         gap_mean=g.gap.mean(), cost_mean=g.cost.mean(), changes_mean=g.changes.mean(),
                         targets_lost=g.targets_given_up.mean(), unresolved=g.cost.isna().mean(),
                         t_first_med=g.time_first.median(), t_total_med=g.time_total.median(),
                         mus1_mean=g.mus1_size.mean() if "mus1_size" in g else np.nan,
                         mus1_time_med=g.mus1_time.median() if "mus1_time" in g else np.nan,
                         cert_mus=g.cert_mus.mean() if "cert_mus" in g else np.nan))
    A = pd.DataFrame(rows)
    A.to_csv(os.path.join(TAB, "by_family_method.csv"), index=False)
    for f, g in A.groupby("family"):
        md += [f"## Family {f}", "", "| method | n | optimal | best found | mean gap | mean cost | changes | unresolved | t first (med) | t total (med) | MUS1 | cert by MUS |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for _, r in g.sort_values("method").iterrows():
            md.append(f"| {r.method} | {r.n} | {fmt(r.optimal)} | {fmt(r.best_found)} | {fmt(r.gap_mean,1)} | {fmt(r.cost_mean,1)} | {fmt(r.changes_mean,1)} | {fmt(r.unresolved)} | {fmt(r.t_first_med)} | {fmt(r.t_total_med)} | {fmt(r.mus1_mean,1)} | {fmt(r.cert_mus)} |")
        md.append("")
    # figures
    A0 = R[R.family == "A-inrc2-w4"]
    perf_profile(A0, ["CG", "CPD", "SEQ", "LNS", "REOPT", "GRD", "RC2", "CG-pure"], "cost", "perf_cost_A.pdf", "cost ratio to best (+1)")
    perf_profile(A0, ["CG", "CPD", "CG-raw", "CG-pure", "RC2", "SEQ"], "time_first", "perf_time_first_A.pdf", "time ratio to fastest")
    anytime(T[T.family == "A-inrc2-w4"] if not T.empty else T, A0, ["CG", "CG-raw", "CG-pure", "CPD", "CG-W"], "anytime_A.pdf")
    ext = R[R.family.astype(str).str.startswith(("B-", "C-"))]
    if not ext.empty:
        perf_profile(ext, ["CG", "CPD", "IP-W-full", "IP-W-abs", "IP-W-f2l", "IP-W-f2e", "IP-MP", "FAIR", "VND", "LNS", "GRD"], "cost", "perf_cost_BC.pdf", "cost ratio to best (+1)")
    # scaling
    g = A0[A0.method == "CG"]
    if not g.empty:
        fig, axs = plt.subplots(1, 3, figsize=(9, 2.8))
        for ax, col in zip(axs, ["nurses", "k", "L"]):
            d = g.groupby(col).agg(t=("time_best", "median"), m=("mus1_time", "median"), c=("changes", "mean"))
            ax.plot(d.index, d.t, "o-", label="time to optimum (median)")
            ax.plot(d.index, d.m, "s--", label="time to first MUS (median)")
            ax.set_xlabel(col)
            ax.set_yscale("log")
        axs[0].set_ylabel("seconds")
        axs[0].legend(fontsize=6)
        fig.tight_layout()
        fig.savefig(os.path.join(FIG, "scaling.pdf"))
        plt.close(fig)
        sc = g.groupby(["nurses"]).agg(n=("scenario", "size"), t_best=("time_best", "median"), mus1=("mus1_size", "mean"),
                                       changes=("changes", "mean"), cost=("cost", "mean"))
        sc.to_csv(os.path.join(TAB, "scaling_nurses.csv"))
        md += ["## Scaling of CG (family A)", "", sc.round(2).to_markdown(), ""]
        for col in ("k", "L"):
            s2 = g.groupby(col).agg(n=("scenario", "size"), t_best=("time_best", "median"), mus1=("mus1_size", "mean"),
                                    changes=("changes", "mean"), cost=("cost", "mean"))
            s2.to_csv(os.path.join(TAB, f"scaling_{col}.csv"))
            md += [s2.round(2).to_markdown(), ""]
    # cost of explanation (E2)
    P = A0[A0.method.isin(["CG", "CG-raw"])].pivot_table(index="scenario", columns="method", values=["time_best", "mus1_time", "oracle_calls", "mus1_size"], aggfunc="first")
    if not P.empty and ("time_best", "CG-raw") in P:
        md += ["## Cost of explanation (CG vs CG-raw, family A)", "",
               f"median time to best: CG {P[('time_best','CG')].median():.2f} s, CG-raw {P[('time_best','CG-raw')].median():.2f} s; "
               f"median oracle calls: CG {P[('oracle_calls','CG')].median():.0f}, CG-raw {P[('oracle_calls','CG-raw')].median():.0f}; "
               f"mean first core size: CG {P[('mus1_size','CG')].mean():.1f} (minimal), CG-raw {P[('mus1_size','CG-raw')].mean():.1f} (raw)", ""]
    # tests
    TT = pd.concat([tests(A0, "CG", ["CPD", "SEQ", "LNS", "REOPT", "RC2", "CG-raw", "CG-pure"], "cost"),
                    tests(A0, "CG", ["CPD", "SEQ", "CG-raw", "CG-pure"], "time_first"),
                    tests(ext, "CG", ["CPD", "IP-W-full", "IP-W-abs", "IP-W-f2l", "IP-W-f2e", "IP-MP", "FAIR", "VND", "LNS"], "cost") if not ext.empty else pd.DataFrame()])
    if not TT.empty:
        TT.to_csv(os.path.join(TAB, "wilcoxon_holm.csv"), index=False)
        md += ["## Wilcoxon signed-rank tests (Holm-corrected; r = matched-pairs rank-biserial, negative = CG smaller)", "",
               TT.round(4).to_markdown(index=False), ""]
    # explanations
    if not E.empty:
        e = E[E["query"] == "omega"]
        X = e.groupby(["family", "algo"]).agg(n=("scenario", "size"), found=("status", lambda s: s.isin(["MUS", "core", "enum"]).mean()),
                                            size_mean=("size", "mean"), size_med=("size", "median"), time_med=("time", "median"),
                                            calls_med=("oracle_calls", "median"), locality=("locality_days", "mean"),
                                            valid=("valid", "mean"), minimal=("minimal", "mean"))
        X.to_csv(os.path.join(TAB, "explanations.csv"))
        md += ["## Explanations on the query P", "", X.round(3).to_markdown(), ""]
        fig, ax = plt.subplots(figsize=(5, 3))
        algos = [a for a in ["CG-MUS1", "MUSX", "QX", "OPTUX", "SAT-core", "CPS-core"] if a in set(e.algo)]
        ax.boxplot([e.loc[e.algo == a, "size"].dropna() for a in algos], labels=algos, showfliers=False)
        ax.set_ylabel("size (commitments)")
        ax.tick_params(axis="x", labelsize=7)
        fig.tight_layout()
        fig.savefig(os.path.join(FIG, "mus_sizes.pdf"))
        plt.close(fig)
    # forced
    if not F.empty:
        F2 = F[F.exact.notna()]
        ag = pd.crosstab(F2.exact.astype(bool), F2.core.astype(bool))
        md += ["## Forced and discretionary changes", "",
               f"changes tested: {len(F2)}; forced (exact): {F2.exact.astype(bool).mean():.3f}; recognised by the core test: "
               f"{F2.core.astype(bool).mean():.3f}; core-test false positives: {int(((F2.core.astype(bool)) & (~F2.exact.astype(bool))).sum())}; "
               f"recall of the core test on forced changes: {(F2[F2.exact.astype(bool)].core.astype(bool).mean() if F2.exact.astype(bool).any() else float('nan')):.3f}", "",
               ag.to_markdown(), ""]
    open(os.path.join(RES, "summary.md"), "w", encoding="utf-8").write("\n".join(md))
    print("\n".join(md)[:3000])


if __name__ == "__main__":
    main()
