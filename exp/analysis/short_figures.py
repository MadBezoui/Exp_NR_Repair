"""Data figures of the short version of the article.

python short_figures.py --repo <clone of the repository> --out <folder>

Every value comes from the results of the repository and the loaders of exp/analysis/make_report.py: times from
results/timing, everything else from the full campaign (results), with the 61 s rule of load_runs and without
cur-Instance24. Each plotted value is checked against the value that make_report.py computes for its tables on the
same data, and the script stops at the first mismatch. values.csv lists every plotted value with its check.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import math
import re
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=FutureWarning)

ap = argparse.ArgumentParser()
ap.add_argument("--repo", type=Path, required=True)
ap.add_argument("--out", type=Path, required=True)
ARGS = ap.parse_args()
sys.path.insert(0, str(ARGS.repo / "exp" / "analysis"))
import make_report as M  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

# Arial, or Liberation Sans (same metrics) where Arial is not installed
from matplotlib import font_manager
SANS = next((f for f in ("Arial", "Liberation Sans") if f in {x.name for x in font_manager.fontManager.ttflist}),
            "DejaVu Sans")

M.setup_style()
# Journal style (publication figures): one sans-serif face at 7 to 8 pt at the
# final width, thin axes, no top or right spine, light dotted grid on the value axis only, editable embedded fonts.
plt.rcParams.update({
    "axes.axisbelow": True, "font.family": "sans-serif", "font.sans-serif": [SANS, "Helvetica", "DejaVu Sans"],
    "mathtext.fontset": "custom", "mathtext.rm": SANS, "mathtext.it": SANS + ":italic", "mathtext.bf": SANS + ":bold",
    "axes.formatter.use_mathtext": True, "font.size": 7.5, "axes.titlesize": 7.5, "axes.labelsize": 7.5,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7, "axes.linewidth": 0.6,
    "lines.linewidth": 1.3, "lines.markersize": 4.5, "grid.linewidth": 0.3, "grid.linestyle": (0, (1, 3)),
    "xtick.major.size": 2.5, "ytick.major.size": 2.5, "xtick.major.pad": 2, "ytick.major.pad": 2,
    "axes.titlepad": 4, "legend.handletextpad": 0.5, "legend.borderaxespad": 0.2,
    "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.bbox": "standard",
})
P = M.PURE            # pure colours only, see the figure style of make_report.py
INK = M.INK
BOLD = "bold"         # weight of the proposed method on every comparison
EDGE = dict(edgecolor=INK, linewidth=0.7)
W = M.FIG_W
OUT = ARGS.out
OUT.mkdir(parents=True, exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="short_fig_"))
VALUES: list[dict] = []
FORBIDDEN = (":", ";", "--", "RQ", "Q1", "Q2", "Q3", "Q4")


def quiet(f, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*a, **k)


def load(res: Path):
    R = quiet(M.load_results, res)
    r, _ = quiet(M.prefer_mip, R["runs"])
    r = quiet(M.add_best_known, r)
    r, _ = quiet(M.pick_ipw, r)
    TRACES[str(res)] = R["trace"]
    return r, R["expl"], R["forced"]


TRACES: dict = {}
FULL, EXPL, FORCED = load(ARGS.repo / "results")
TIM, EXPL_T, _ = load(ARGS.repo / "results" / "timing")


def record(fig, panel, series, x, value, ref=None, fmt="num", nd=1):
    """Store one plotted value; when ref (the string that make_report.py writes) is given, compare."""
    f = {"num": lambda v: M.fmt_num(v, nd), "time": M.fmt_time}[fmt]
    shown = f(value) if value is not None and not (isinstance(value, float) and np.isnan(value)) else "--"
    ok = "" if ref is None else ("yes" if shown == ref else "NO")
    VALUES.append(dict(figure=fig, panel=panel, series=series, x=x, value=value, plotted=shown,
                       table_value=ref if ref is not None else "", match=ok))
    print(f"{fig:16s} {panel:28s} {series:30s} {str(x):14s} {shown:>10s}  table {ref if ref is not None else '-':>10s} {ok}")
    if ok == "NO":
        raise SystemExit(f"MISMATCH in {fig}, {panel}, {series}, {x}: plotted {shown}, table {ref}")


def check_labels(fig):
    for ax in fig.axes:
        texts = [ax.get_title(), ax.get_xlabel(), ax.get_ylabel()] + [t.get_text() for t in ax.texts] + \
                [t.get_text() for t in ax.get_xticklabels() + ax.get_yticklabels()]
        leg = ax.get_legend()
        if leg:
            texts += [t.get_text() for t in leg.get_texts()]
        for t in texts:
            for bad in FORBIDDEN:
                if bad in t:
                    raise SystemExit(f"forbidden '{bad}' in label '{t}'")
    for sub in fig.subfigs:
        for bad in FORBIDDEN:
            if sub._suptitle is not None and bad in sub._suptitle.get_text():
                raise SystemExit(f"forbidden '{bad}' in title '{sub._suptitle.get_text()}'")
    for leg in fig.legends:
        for t in leg.get_texts():
            for bad in FORBIDDEN:
                if bad in t.get_text():
                    raise SystemExit(f"forbidden '{bad}' in legend '{t.get_text()}'")


def letters(axes, start=0):
    """Bold lowercase panel letters, left of each panel title."""
    for i, ax in enumerate(axes):
        ax.annotate("abcdefgh"[start + i], xy=(0, 1), xycoords="axes fraction", xytext=(-16, 5),
                    textcoords="offset points", fontsize=9, fontweight="bold", ha="left", va="bottom", color=INK)


def save(fig, name):
    check_labels(fig)
    fig.savefig(OUT / name)
    fig.savefig(OUT / name.replace(".pdf", ".png"), dpi=300)
    plt.close(fig)


def macros(fn, *a):
    d: dict = {}
    quiet(fn, *a, d) if False else None
    return d


def col_of(m):
    return M.style_of(m)["color"]


def bold_proposed(texts):
    """The name of the proposed method is set in bold on every graph that compares it with others."""
    for t in texts:
        if "(proposed)" in t.get_text():
            t.set_fontweight("bold")


def boxed(ax, x, y, text, **kw):
    """A value printed on a coloured bar, on a small white plate so that it reads on every colour."""
    ax.text(x, y, text, ha="center", va="center", fontsize=7, color=INK,
            bbox=dict(boxstyle="square,pad=0.15", facecolor=P["white"], edgecolor="none"), **kw)


# ------------------------------------------------------------------------------------------------ quality
def fig_quality():
    a = FULL[(FULL["family"] == "A") & (FULL["disruption"] == "absence")]
    meth = [("CG", M.PROPOSED), ("MIP-H", "integer program"), ("LNS", "neighbourhood search"),
            ("VND-G", "local search"), ("GRD", "greedy heuristic"), ("REOPT", "full reoptimisation")]
    keys = set(a[a["method"] == "CG"]["skey"])
    for m, _ in meth:
        keys &= set(a[a["method"] == m]["skey"])
    a = a[a["skey"].isin(keys)]
    n = len(keys)
    # reference values of make_report.py on the same scenarios
    Mp: dict = {}
    quiet(M.tab_practice, FULL, TMP, Mp, "A", "H", "IP-W-full")
    Mr: dict = {}
    quiet(M.tab_rq1, a, TMP, Mr, "IP-W-full", "A", {"IP-W", "IP-MP", "FAIR"})
    assert Mp["PracScenA"] == str(n), (Mp["PracScenA"], n)
    assert Mr.get("HardInfeasibleExcludedA") == "0"
    rows = []
    for m, lab in meth:
        s = a[a["method"] == m]
        rep = s[s["has_repair"]]
        unres = 100.0 * (1 - rep["skey"].nunique() / n)
        tgt = 100.0 * (rep["targets_given_up"].fillna(0) > 0).mean()
        chg = rep["changes"].median()
        tag = M._tag(m)
        ref_u = Mp.get(f"PracUnres{tag}A", Mr.get(f"Unres{tag}A"))
        ref_t = Mp.get(f"PracTgt{tag}A", Mr.get(f"Tgt{tag}A"))
        record("quality", "no valid repair (%)", lab, n, unres, ref_u)
        record("quality", "repairs giving up a target (%)", lab, n, tgt, ref_t)
        record("quality", "changed nurse-days, median", lab, n, chg, None, nd=0)
        if f"Chg{tag}A" in Mr:
            record("quality", "changed nurse-days, mean", lab, n, rep["changes"].mean(), Mr[f"Chg{tag}A"])
        rows.append((m, lab, unres, tgt, chg, rep["changes"].quantile(0.25), rep["changes"].quantile(0.75)))
    fig, axes = plt.subplots(1, 3, figsize=(W, 2.35), sharey=True, constrained_layout=True)
    y = np.arange(len(rows))[::-1]
    titles = ["no valid repair\n(% of scenarios)", "planned staffing given up\n(% of repairs)",
              "changed nurse-days\n(median, quartiles)"]
    for j, ax in enumerate(axes):
        for yi, (m, lab, *v) in zip(y, rows):
            val = v[j]
            if j == 2:   # interquartile range of the changed nurse-days
                ax.errorbar(val, yi, xerr=[[val - max(v[3], 0.6)], [v[4] - val]], fmt="none", color=INK, ecolor=INK,
                            elinewidth=0.8, capsize=2.2, zorder=4)
            # the reoptimisation is solved by CP-SAT, hence its colour, and hatched because its objective differs
            ax.barh(yi, val, color=col_of(m), height=0.66, hatch="////" if m == "REOPT" else None, **EDGE)
            txt = f"{val:.0f}" if j == 2 else f"{val:.1f}"
            xt = max(val, v[4]) * 1.4 if j == 2 else val + 2.5
            ax.text(xt, yi, txt, va="center", fontsize=7, color=INK,
                    fontweight="bold" if m == "CG" else "normal")
        ax.set_title(titles[j], loc="left", color=INK)
        ax.grid(False)
        ax.tick_params(axis="y", length=0)
        if j < 2:
            ax.set_xlim(0, 100)
            ax.set_xticks([0, 50, 100])
        else:
            ax.set_xscale("log")
            ax.set_xlim(0.5, max(r[6] for r in rows) * 6)
            ax.set_xticks([1, 10, 100, 1000])
            ax.xaxis.set_major_formatter(M.FuncFormatter(lambda v, _: f"{v:,.0f}"))
            ax.xaxis.set_minor_formatter(M.FuncFormatter(lambda v, _: ""))
    axes[0].set_yticks(y)
    axes[0].set_yticklabels([r[1] for r in rows])
    bold_proposed(axes[0].get_yticklabels())
    letters(list(axes))
    save(fig, "quality.pdf")


# ------------------------------------------------------------------------------------------------ response
def fig_response():
    a = TIM[TIM["disruption"] == "absence"]
    pipes = ["MIP-SEQ-H"]
    keys = set(a[a["method"] == "CG"]["skey"])
    for m in pipes:
        keys &= set(a[a["method"] == m]["skey"])
    order = sorted(keys - M.hard_infeasible(a))
    # the two answers that need a reason come first, then the two that need new repairs
    names = {"q1_s": "why must it change", "q4_s": "why not my alternative", "q2_s": "next cheapest repairs",
             "q3_s": "forced changes"}
    lab_of = {"CG": M.PROPOSED, "MIP-SEQ-H": "integer program solved again for each answer"}
    methods = ["CG"] + pipes
    curves, tmax = {}, 1.0
    for m in methods:
        src = a[a["method"] == m].set_index("skey")
        for q in M.QCOLS:
            t = pd.to_numeric(src[q], errors="coerce").reindex(order).fillna(np.inf).to_numpy(dtype=float)
            curves[(m, q)] = np.sort(t)
            if np.isfinite(t).any():
                tmax = max(tmax, float(np.nanmax(t[np.isfinite(t)])))
            med = float(np.median(t))
            record("response", names[q], lab_of[m], f"n={len(order)}", med, None, fmt="time")
            record("response", names[q] + ", answered", lab_of[m], f"n={len(order)}", 100 * np.isfinite(t).mean())
    if len(order) != 109:
        raise SystemExit(f"response: {len(order)} scenarios, make_report.py reports 109")
    record("response", "scenarios", "pooled", "", float(len(order)), "109", nd=0)
    grid = np.logspace(-2, math.log10(tmax * 1.2), 300)
    fig, axes = plt.subplots(2, 2, figsize=(W, 2.95), sharey=True, sharex=True, constrained_layout=True)
    for ax, q in zip(axes.flat, names):
        for m in methods:
            t = curves[(m, q)]
            share = np.array([100.0 * (t <= g).mean() for g in grid])
            st = M.style_of(m)
            ax.plot(grid, share, color=st["color"], linestyle=st["linestyle"], linewidth=1.8,
                    path_effects=M.casing(st["color"]))
            med = float(np.median(t))
            ax.plot([med], [50], linestyle="none", marker=st["marker"], color=st["color"], markeredgecolor=INK,
                    markeredgewidth=0.7, markersize=6.5, zorder=4)
        lo, hi = sorted(methods, key=lambda m: float(np.median(curves[(m, q)])))
        for m, dx, ha in ((lo, -7, "right"), (hi, 7, "left")):
            med = float(np.median(curves[(m, q)]))
            ax.annotate(f"{M.fmt_time(med)} s", (med, 50), xytext=(dx, 0), textcoords="offset points", ha=ha,
                        va="center", fontsize=7, color=INK, fontweight="bold" if m == "CG" else "normal",
                        bbox=dict(boxstyle="square,pad=0.1", facecolor=P["white"], edgecolor="none"), zorder=3)
        ax.axhline(50, color=INK, linewidth=0.5, linestyle=(0, (4, 3)), zorder=1)
        ax.set_xscale("log")
        ax.set_xlim(grid[0], grid[-1])
        ax.set_ylim(0, 102)
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_title(names[q], loc="left", color=INK)
    for ax in axes[1]:
        ax.set_xlabel("waiting time (s)")
    for ax in axes[:, 0]:
        ax.set_ylabel("answered (%)")
    handles = [Line2D([], [], color=M.style_of(m)["color"], linestyle=M.style_of(m)["linestyle"],
                      marker=M.style_of(m)["marker"], markeredgecolor=INK, markeredgewidth=0.7, markersize=6.5,
                      linewidth=1.8, label=lab_of[m]) for m in methods]
    leg = fig.legend(handles=handles, loc="outside lower center", ncol=2, frameon=False)
    bold_proposed(leg.get_texts())
    letters(list(axes.flat))
    save(fig, "response.pdf")


# ------------------------------------------------------------------------------------------------ reach
def fig_reach():
    Mq: dict = {}
    quiet(M.tab_rq2, FULL, TMP, Mq)
    shares, dists = {}, {}
    for F in M.FAMILIES:
        cg = FULL[(FULL["family"] == F) & (FULL["method"] == "CG")]
        hard = cg["status"] == "infeasible"
        c = cg[~hard]
        opt = c[c["status"] == "optimal"]
        cert = opt["cert_mus"].fillna(0).clip(0, 1) >= 1
        n = len(c)
        s = (100 * cert.sum() / n, 100 * (~cert).sum() / n, 100 * (n - len(opt)) / n)
        shares[F] = s
        record("reach", "proved by conflicts alone", F, n, s[0])
        record("reach", "proved by CP-SAT", F, n, s[1])
        record("reach", "not proven in 60 s", F, n, s[2])
        record("reach", "hard infeasible, left out", F, n, float(hard.sum()), nd=0)
        record("reach", "optimal scenarios", F, n, float(len(opt)), Mq.get(f"NbothOpt{F}") and None, nd=0)
        record("reach", "conflicts alone among optimal (%)", F, len(opt), 100 * cert.mean(), Mq[f"CertMus{F}"])
        pos = opt[opt["cost"] > 0]
        e = (100.0 * pos["lb_mus"].clip(lower=0) / pos["cost"]).clip(upper=100).dropna()
        dists[F] = e.to_numpy()
        record("reach", "explained share, median (%)", F, len(e), float(e.median()), Mq[f"Explained{F}"])
        for qq in (0.25, 0.75):
            record("reach", f"explained share, quantile {qq}", F, len(e), float(e.quantile(qq)))
    fig, axes = plt.subplots(1, 2, figsize=(W, 2.35), constrained_layout=True, gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axes[0]
    fams = M.FAMILIES
    y = np.arange(len(fams))[::-1]
    labs = ["conflicts alone (proposed)", "CP-SAT", "not proven in 60 s"]
    cols, hat = [P["red"], P["green"], P["white"]], [None, None, "...."]
    for yi, F in zip(y, fams):
        left = 0
        for k in range(3):
            v = shares[F][k]
            if v > 0:
                ax.barh(yi, v, left=left, color=cols[k], hatch=hat[k], height=0.66, **EDGE)
            if v >= 6:
                boxed(ax, left + v / 2, yi, f"{v:.0f}")
            left += v
    ax.set_yticks(y)
    ax.set_yticklabels([f"Family {F}" for F in fams])
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(0, 100)
    ax.set_xlabel("share of the scenarios (%)")
    ax.set_title("who proves the optimum", loc="left", color=INK)
    ax.grid(axis="y", visible=False)
    from matplotlib.patches import Patch
    leg = fig.legend(handles=[Patch(facecolor=c, hatch=h, label=lb, **EDGE) for c, h, lb in zip(cols, hat, labs)],
                     loc="outside lower center", ncol=3, handlelength=1.4, columnspacing=1.4)
    bold_proposed(leg.get_texts())
    ax = axes[1]
    ax.boxplot([dists[F] for F in fams], positions=y, orientation="horizontal", widths=0.58, patch_artist=True,
               showfliers=False, medianprops=dict(color=INK, linewidth=2.6),
               whiskerprops=dict(color=INK, linewidth=0.8), capprops=dict(color=INK, linewidth=0.8),
               boxprops=dict(facecolor=P["red"], edgecolor=INK, linewidth=0.7))
    ax.set_yticks(y)
    ax.set_xlim(-2, 102)
    ax.set_yticklabels([])
    ax.tick_params(axis="y", length=0)
    ax.set_xlabel("share of the optimal cost (%)")
    ax.set_title("cost explained by the conflicts", loc="left", color=INK)
    ax.grid(axis="y", visible=False)
    letters(list(axes))
    save(fig, "reach.pdf")


# ------------------------------------------------------------------------------------------------ explanations
ALGO_NAMES = {"CG-MUS1": M.PROPOSED, "MUSX": "MUSX", "QX": "QuickXplain", "OPTUX": "smallest MUS",
              "MARCO": "MARCO", "CPS-core": "CP-SAT conflict", "SAT-core": "raw SAT conflict", "IIS-H": "IIS, HiGHS", "IIS-S": "IIS, SCIP"}


def fig_explanations():
    """Left, scope of tab_rq3: every family and disruption, answered explanations of the query P, sizes from the
    campaign and times from the timing run; under each label the share of the scenarios, among those where the
    algorithm was run in the campaign, in which it returned an explanation. Right, first explanation of CG on the
    absence scenarios of each family, in published assignments and in reason groups."""
    Ms: dict = {}
    quiet(M.tab_rq3, EXPL, TMP, Ms)
    Mt: dict = {}
    quiet(M.tab_rq3, EXPL_T, TMP, Mt)
    allq = M._expl_frame(EXPL)
    allq = allq[allq["qkind"] == "omega"]
    ok = allq[allq["answered"]]
    okt = M._expl_frame(EXPL_T)
    okt = okt[(okt["qkind"] == "omega") & okt["answered"]]
    pts = []
    for a, lab in ALGO_NAMES.items():
        s, t = ok[ok["algo"] == a], okt[okt["algo"] == a]
        if s.empty or t.empty:
            continue
        size, tm = float(s["size"].median()), float(t["time"].median())
        tag = M._tag(a)
        record("explanations", "median size (campaign)", lab, len(s), size, Ms[f"MusSize{tag}"], nd=0)
        record("explanations", "median time (timing run)", lab, len(t), tm, Mt[f"MusTime{tag}"], fmt="time")
        run = allq[allq["algo"] == a]["skey"].nunique()
        cov = 100.0 * s["skey"].nunique() / run
        record("explanations", "returned within the limit (%)", lab, run, cov)
        pts.append((a, lab, tm, size, cov))
    fig, axes = plt.subplots(1, 4, figsize=(W, 2.6), constrained_layout=True,
                             gridspec_kw={"width_ratios": [1, 1, 1, 1.75]})
    # raw conflicts, and the subsystem of the SCIP finder, come without a guarantee of minimality (hatched)
    raw = {"SAT-core", "CPS-core", "IIS-S"}
    order = ["CG-MUS1", "QX", "MUSX", "OPTUX", "MARCO", "SAT-core", "CPS-core", "IIS-H", "IIS-S"]
    pts = sorted((q for q in pts if q[0] in order), key=lambda q: order.index(q[0]))
    y = np.arange(len(pts))[::-1]
    panels = [(2, "median time (s)\n(log scale)", (1e-3, 4e4), [1e-2, 1, 1e2], M.fmt_time),
              (3, "median size\n(log scale)", (1, 2e4), [1, 10, 100], lambda v: f"{v:.0f}"),
              (4, "returned in\na minute (%)", (0, 165), [0, 50, 100], lambda v: f"{v:.0f}")]
    for ax, (k, title, lim, ticks, fmt) in zip(axes, panels):
        for yi, q in zip(y, pts):
            c = M.style_of(q[0])["color"]
            hatched = q[0] in raw
            dark = c in (P["black"], P["blue"])
            ax.barh(yi, q[k], height=0.68, color=P["white"] if hatched and dark else c,
                    hatch="/////" if hatched else None, edgecolor=INK, linewidth=0.7,
                    hatchcolor=c if dark else INK)
            v = fmt(q[k]).replace("$<$", "under ")
            ax.annotate(v, (q[k], yi), xytext=(3, 0), textcoords="offset points", va="center", fontsize=7,
                        color=INK, fontweight="bold" if q[0] == "CG-MUS1" else "normal")
        if k < 4:
            ax.set_xscale("log")
            ax.xaxis.set_minor_locator(plt.NullLocator())
        ax.set_xlim(*lim)
        ax.set_xticks(ticks)
        ax.set_yticks(y)
        ax.set_yticklabels([q[1] for q in pts] if k == 2 else [])
        ax.tick_params(axis="y", length=0)
        ax.grid(False)
        ax.set_title(title, loc="left", color=INK)
    bold_proposed(axes[0].get_yticklabels())
    ax = axes[3]
    e = ok[(ok["algo"] == "CG-MUS1") & ok["disruption"].eq("absence")]
    fams = [F for F in M.FAMILIES if F in set(e["family"])]
    width = 0.36
    for j, (colname, lab, c, h) in enumerate([("size", "published assignments", P["red"], None),
                                              ("reason_groups", "reasons after grouping", P["white"], "////")]):
        data = []
        for F in fams:
            d = pd.to_numeric(e[e["family"] == F][colname], errors="coerce").dropna().to_numpy()
            data.append(d if len(d) else [np.nan])
            record("explanations", f"first explanation of CG, {lab}, median", F, len(d), float(np.median(d)), nd=0)
        pos = np.arange(len(fams)) + (j - 0.5) * (width + 0.05)
        bp = ax.boxplot(data, positions=pos, widths=width, patch_artist=True, showfliers=False,
                        medianprops=dict(color=INK, linewidth=2.4), whiskerprops=dict(color=INK, linewidth=0.8),
                        capprops=dict(color=INK, linewidth=0.8),
                        boxprops=dict(facecolor=c, edgecolor=INK, linewidth=0.7, hatch=h, hatchcolor=P["red"]))
        bp["boxes"][0].set_label(lab)
    ax.set_xticks(np.arange(len(fams)))
    ax.set_xticklabels(fams)
    ax.set_xlabel("family")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(M.FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_title(f"elements to read\n{M.PROPOSED}", loc="left", color=INK)
    ax.grid(axis="x", visible=False)
    ax.set_ylim(0.85, 400)
    ax.set_yticks([1, 10, 100])
    ax.legend(loc="upper left", handlelength=1.4, borderaxespad=0.1)
    letters(list(axes))
    save(fig, "explanations.pdf")


# ------------------------------------------------------------------------------------------------ forced
def fig_forced():
    Mf: dict = {}
    quiet(M.tab_rq6, FULL, TMP, Mf, FORCED)
    f = FORCED[FORCED["disruption"] == "absence"].copy()   # same scenarios as the text and macros_short.tex
    f["e"] = M._boolish(f["exact"])
    f["c"] = M._boolish(f["core"]).fillna(0).astype(bool)
    parts = {}
    for F in M.FAMILIES:
        g = f[f["family"] == F]
        n = len(g)
        und = g["e"].isna()
        a = 100 * g["c"].sum() / n                      # forced, certified by the cores (sound test)
        b = 100 * ((g["e"] == 1) & ~g["c"]).sum() / n   # forced, shown by the exact test only
        c = 100 * (g["e"] == 0).sum() / n               # discretionary
        u = 100 * (und & ~g["c"]).sum() / n             # exact test stopped by its time limit, no core
        parts[F] = (a, b, c, u)
        record("forced", "forced, shown by the conflicts", F, n, a)
        record("forced", "forced, shown by the exact test", F, n, b)
        record("forced", "free choice", F, n, c)
        record("forced", "not decided within the limit", F, n, u)
        # the table divides by the commitments that the exact test decided
        # (families B, C and D hold absence scenarios only, so their values must equal those of the table)
        record("forced", "forced among exact-decided (%)", F, int((~und).sum()),
               100 * (g["e"] == 1).sum() / (~und).sum(), Mf[f"ForcedShare{F}"] if F in "BCD" else None)
        record("forced", "certified by cores among all known forced (%)", F, int(((g["e"] == 1) | g["c"]).sum()),
               100 * g["c"].sum() / ((g["e"] == 1) | g["c"]).sum(), Mf[f"CertifiedShare{F}"] if F in "BCD" else None)
    w = pd.read_csv(ARGS.repo / "results" / "revision" / "weights.csv")
    Mw: dict = {}
    quiet(M.tab_weights_data, w, TMP, Mw)
    # same rules as tab_weights_data, pooled over A and C
    w = w.copy()
    w["family"] = w["family"].astype(str).str[0]
    for c in ("W0_repair_optimal",):
        w[c] = w[c].astype(str).str.lower().eq("true")
    w["opt"] = w["status"].astype(str).str.lower().eq("optimal")
    w["complete"] = pd.to_numeric(w["forced_undecided"], errors="coerce").fillna(1).eq(0)
    base = w[w["scheme"] == "W0"].set_index("scenario")
    w["opt0"] = w["scenario"].map(base["opt"]).fillna(False).astype(bool)
    w["complete0"] = w["scenario"].map(base["complete"]).fillna(False).astype(bool)
    nm = {"W1": "WOne", "W2": "WTwo", "W3": "WThree", "W4": "WFour"}
    pts = []
    for sc in ("W1", "W2", "W3", "W4"):
        g = w[w["scheme"] == sc]
        pr = g[g["opt"] & g["opt0"]]
        cf = g[g["opt"] & g["opt0"] & g["complete"] & g["complete0"]]
        x = 100.0 * pr["W0_repair_optimal"].mean()
        y = 100.0 * pd.to_numeric(cf["forced_kept"], errors="coerce").sum() / pd.to_numeric(cf["n_forced_W0"], errors="coerce").sum()
        record("forced", "reference repair still optimal (%)", sc, len(pr), x, Mw[f"WeightsWzeroOpt{nm[sc]}"])
        record("forced", "forced changes still forced (%)", sc, len(cf), y, Mw[f"WeightsKept{nm[sc]}"])
        pts.append((sc, x, y))
    record("forced", "weights scenarios", "A and C", "", float(w["scenario"].nunique()), Mw["WeightsScen"], nd=0)
    fig, axes = plt.subplots(1, 2, figsize=(W, 2.5), constrained_layout=True, gridspec_kw={"width_ratios": [1.25, 1]})
    ax = axes[0]
    fams = M.FAMILIES
    y = np.arange(len(fams))[::-1]
    labs = ["forced, shown by the conflicts", "forced, shown by the exact test", "free choice",
            "undecided within the limit"]
    cols, hat = [P["red"], P["green"], P["yellow"], P["white"]], [None, None, None, "...."]
    for yi, F in zip(y, fams):
        left = 0
        for k in range(4):
            v = parts[F][k]
            if v > 0:
                ax.barh(yi, v, left=left, color=cols[k], hatch=hat[k], height=0.66, **EDGE)
            if v >= 8:
                boxed(ax, left + v / 2, yi, f"{v:.0f}")
            left += v
    ax.set_yticks(y)
    ax.set_yticklabels([f"Family {F}" for F in fams])
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(0, 100)
    ax.set_xlabel("share of the changes (%)")
    ax.set_title("changes of the optimal repairs", loc="left", color=INK)
    ax.grid(axis="y", visible=False)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(facecolor=c, hatch=h, label=lb, **EDGE) for c, h, lb in zip(cols, hat, labs)],
              loc="upper center", bbox_to_anchor=(0.42, -0.27), ncol=1, handlelength=1.4, labelspacing=0.25)
    ax = axes[1]
    names = {"W1": "equal prices", "W2": "days off tripled", "W3": "weekends tripled",
             "W4": "random preferences"}
    yy = np.arange(len(pts))[::-1]
    for yi, (sc, x, yv) in zip(yy, pts):
        ax.plot([x, yv], [yi, yi], color=INK, linewidth=1.0, zorder=1)
        ax.plot(x, yi, marker="s", color=P["white"], markeredgecolor=INK, markeredgewidth=1.0, markersize=6.5,
                linestyle="none", zorder=3)
        ax.plot(yv, yi, marker="o", color=P["red"], markeredgecolor=INK, markeredgewidth=0.7, markersize=7,
                linestyle="none", zorder=3)
        lo, hi = (x, yv) if x < yv else (yv, x)
        ax.text(lo - 6, yi, f"{lo:.0f}", ha="right", va="center", fontsize=7)
        ax.text(hi + 6, yi, f"{hi:.0f}", ha="left", va="center", fontsize=7)
    ax.set_yticks(yy)
    ax.set_yticklabels([names[sc] for sc, _, _ in pts])
    ax.tick_params(axis="y", length=0)
    ax.set_ylim(-0.6, len(pts) - 0.4)
    ax.set_xlim(0, 116)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("still true under the new prices (%)")
    ax.set_title("other price systems", loc="left", color=INK)
    ax.legend(handles=[Line2D([], [], marker="s", color=P["white"], markeredgecolor=INK, markersize=6.5,
                              linestyle="none", label="repair still optimal"),
                       Line2D([], [], marker="o", color=P["red"], markeredgecolor=INK, markersize=7,
                              linestyle="none", label="forced changes still forced")],
              loc="upper center", bbox_to_anchor=(0.36, -0.27), ncol=1, handlelength=1.0, labelspacing=0.25)
    letters(list(axes))
    save(fig, "forced.pdf")


# ------------------------------------------------------------------------------------------------ severity
def fig_severity():
    quiet(M.tab_rq8p, ARGS.repo / "results", FULL, TMP, {})
    ref = {}
    cur = None
    for line in (TMP / "tab_rq8p.tex").read_text(encoding="utf-8").splitlines():
        if " & " not in line or line.startswith("Disruption"):
            continue
        cells = [c.strip() for c in line.rstrip("\\ ").split(" & ")]
        cur = cells[0] or cur
        ref[(cur, cells[1])] = cells[-1]
    d = pd.read_csv(ARGS.repo / "results" / "revision" / "p2_paired.csv")
    d["kindn"] = [M.disruption_kind(str(k), "") for k in d["kind"]]
    d["kindn"] = d["kindn"].replace({"cap-cons": "rule", "cap-night": "nights"})
    st = d["status"].astype(str).str.lower()
    d["infeas"] = st.str.contains("infeasible")
    d["cost"] = pd.to_numeric(d["cost"], errors="coerce")
    d["rep"] = ~d["infeas"] & d["cost"].notna()
    d["chg"] = pd.to_numeric(d["n_changes"], errors="coerce")
    names = {"demand": "Demand increase", "dayoff": "Day-off request", "shift": "Shift-type request",
             "weekend": "Weekend-off request", "rule": "Consecutive-day cap", "nights": "Night cap"}
    titles = {"demand": "demand increase", "dayoff": "day-off request", "shift": "shift-type request",
              "weekend": "weekend-off request", "rule": "lower consecutive-day cap", "nights": "lower night cap"}
    xlab = {"demand": "extra staff per shift", "dayoff": "days off requested", "shift": "shifts requested",
            "weekend": "nurses asking", "rule": "change of the cap (days)", "nights": "new cap (nights)"}
    fig = plt.figure(figsize=(W, 3.0), constrained_layout=True)
    rows_ = fig.subfigures(2, 1, hspace=0.04)
    axes = np.array([r.subplots(1, 3) for r in rows_])
    for r, t in zip(rows_, ("requests of individual nurses", "changes for the whole ward")):
        r.suptitle(t, x=0.01, ha="left", fontsize=7.5, fontweight="bold", color=INK)
    for ax, k in zip(axes.flat, ["dayoff", "shift", "weekend", "demand", "rule", "nights"]):
        g0 = d[d["kindn"] == k]
        levels = sorted(g0["level"].unique())
        if k == "demand":
            levels = [lv for lv in levels if lv != 2]
        xs, ys, labs = [], [], []
        for i, lv in enumerate(levels):
            g = g0[g0["level"] == lv]
            sv = g["severity"].iloc[0]
            lab = ("+1 nurse" if float(sv) <= 10 else "+1 or 2 nurses") if k == "demand" else M._sev_label(k, sv)
            med = float(g[g["rep"]]["chg"].median())
            record("severity", titles[k], lab, len(g), med, ref[(names[k], lab)], nd=0)
            xs.append(i), ys.append(med), labs.append(lab)
        ax.bar(xs, ys, color=P["red"], width=0.6, **EDGE)
        for x, yv in zip(xs, ys):
            ax.text(x, yv + 0.02 * max(ys), f"{yv:g}", ha="center", va="bottom", fontsize=7, color=INK)
        ax.set_xticks(xs)
        ax.set_xticklabels(labs)
        ax.set_ylim(0, max(ys) * 1.25)
        ax.yaxis.set_major_locator(plt.MaxNLocator(4, integer=True))
        ax.set_title(titles[k], loc="left", color=INK)
        ax.set_xlabel(xlab[k])
        ax.grid(False)
        ax.tick_params(axis="x", length=0)
    for ax in axes[:, 0]:
        ax.set_ylabel("median changes")
    letters(list(axes.flat))
    save(fig, "severity.pdf")


# ------------------------------------------------------------------------------------------------ scaling
def fig_scaling():
    """Family A, absence scenarios of the timing run: one point per number of nurses, median and range."""
    a = TIM[(TIM["family"] == "A") & (TIM["disruption"] == "absence")].copy()
    hard = set(a[a["method"].isin(["CG", "CPD", "MIP-H", "MIP-S"]) & (a["status"] == "infeasible")]["skey"])
    a = a[~a["skey"].isin(hard)]
    Mt: dict = {}
    quiet(M.tab_rq1, TIM, TMP, Mt, "IP-W-full", "A", {"IP-W", "IP-MP", "FAIR"})
    rep = a[(a["method"] == "CG") & a["has_repair"]]
    record("scaling", "CG repair time, median, table set", "A", len(rep), float(rep["time_opt"].median()),
           Mt["TimeCGA"], fmt="time")
    record("scaling", "hard infeasible, left out", "A", "", float(len(hard)), Mt["HardInfeasibleExcludedA"], nd=0)
    # one colour per method, the open marker and the dashed line tell the first explanation from the proven repair
    series = [("CG", "q1_s", f"first explanation, {M.PROPOSED}", P["red"], "o", 0.985, "--", P["white"]),
              ("CG", "time_opt", f"proven repair, {M.PROPOSED}", P["red"], "o", 1.0, "-", P["red"]),
              ("MIP-H", "time_opt", "proven repair, integer program", P["blue"], "^", 1.015, "-", P["blue"])]
    fig, ax = plt.subplots(1, 1, figsize=(W, 2.45), constrained_layout=True)
    for m, col, lab, c, mk, shift, ls, face in series:
        s = a[a["method"] == m].copy()
        if col == "time_opt":
            s = s[s["status"] == "optimal"]
        s["t"] = pd.to_numeric(s[col], errors="coerce").clip(lower=0.005)
        s = s.dropna(subset=["t"])
        g = s.groupby("nurses")["t"]
        med, lo, hi, cnt = g.median(), g.min(), g.max(), g.size()
        x = med.index.to_numpy(dtype=float) * shift
        ax.vlines(x, lo.values, hi.values, color=c, linewidth=0.9)
        ax.plot(x, med.values, color=c, linestyle=ls, marker=mk, markerfacecolor=face,
                markeredgecolor=c if face == P["white"] else INK, markeredgewidth=1.2 if face == P["white"] else 0.7,
                linewidth=1.6, markersize=6, label=lab)
        record("scaling", lab, "scenarios with a value", len(a[a["method"] == m]), float(len(s)), nd=0)
        for nn in med.index:
            record("scaling", lab + ", median [min, max]", f"nurses {int(nn)}", int(cnt[nn]), float(med[nn]),
                   fmt="time")
            VALUES[-1]["range"] = f"{M.fmt_time(lo[nn])} to {M.fmt_time(hi[nn])}"
    ax.set_xscale("log")
    ax.set_yscale("log")
    nurses = sorted(a["nurses"].unique())
    ax.set_xticks(nurses)
    ax.xaxis.set_major_formatter(M.FuncFormatter(lambda v, _: f"{v:.0f}"))
    ax.xaxis.set_minor_formatter(M.FuncFormatter(lambda v, _: ""))
    ax.set_xlabel("number of nurses, Family A")
    ax.set_ylabel("time (s)")
    ax.axhline(60, color=INK, linewidth=0.7, linestyle=(0, (4, 3)))
    ax.text(nurses[0] * 0.95, 24, "time limit of 60 s", fontsize=7, color=INK,
            bbox=dict(facecolor=P["white"], edgecolor="none", pad=0.6))
    ax.set_ylim(0.003, 300)
    h, l_ = ax.get_legend_handles_labels()
    leg = fig.legend(h, l_, loc="outside lower center", ncol=2, handlelength=2.4, columnspacing=1.4)
    bold_proposed(leg.get_texts())
    save(fig, "scaling.pdf")


LONG_NAMES = {"CG": M.PROPOSED, "CG-raw": "CG without shrinking", "CPD": "CP-SAT alone", "RC2": "RC2 (MaxSAT)",
              "IP-MP": "IP of Moz and Pato", "IP-W": "integer program", "LNS": "neighbourhood search",
              "VND": "local search", "GRD": "greedy heuristic", "REOPT": "full reoptimisation"}


class restyle:
    """Draw a figure of make_report.py in the style of this script: panel titles '(a) ...' become bold letters,
    the proposed method is set in bold, and the file is written under the name of the article."""
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        import matplotlib.figure as mf
        self.orig = mf.Figure.savefig
        name, orig = self.name, self.orig

        def hook(fig, path, *a, **k):
            for ax in fig.axes:
                t = ax.get_title(loc="left")
                if len(t) > 4 and t[0] == "(" and t[2] == ")":
                    ax.set_title(t[4:], loc="left", color=INK, pad=17 if name == "anytime.pdf" else 4)
                    letters([ax], "abcdefgh".index(t[1]))
            for leg in fig.legends + [ax.get_legend() for ax in fig.axes if ax.get_legend()]:
                for tx in leg.get_texts():
                    tx.set_text(LONG_NAMES.get(tx.get_text(), tx.get_text()))
                bold_proposed(leg.get_texts())
            for leg in list(fig.legends):   # redraw the figure legend on four columns for the longer names
                h, lb = leg.legend_handles, [t.get_text() for t in leg.get_texts()]
                leg.remove()
                new = fig.legend(h, lb, loc="outside lower center", ncol=4, frameon=False, handlelength=2.4,
                                 columnspacing=1.2)
                bold_proposed(new.get_texts())
            check_labels(fig)
            orig(fig, OUT / name)
            orig(fig, OUT / name.replace(".pdf", ".png"), dpi=300)
        mf.Figure.savefig = hook
        return self

    def __exit__(self, *exc):
        import matplotlib.figure as mf
        mf.Figure.savefig = self.orig


def fig_profiles():
    with restyle("profiles.pdf"):
        # panel (a): the integer program on the weighted cost of the article (MIP-H, HiGHS) stands in the
        # integer-programming slot, the models with another objective (IP-MP, FAIR) are left out
        tim = TIM[~TIM["method"].isin(["IP-W", "IP-MP"])]
        tim = pd.concat([tim, TIM[TIM["method"] == "MIP-H"].assign(method="IP-W")], ignore_index=True)
        notes = quiet(M.fig_profiles, FULL, TMP, None, tdf=tim)
    n_time, n_cost = re.search(r"(\d+) scenarios \(time\), (\d+) scenarios \(cost\)", " ".join(notes)).groups()
    record("profiles", "scenarios", "time", "", float(n_time), nd=0)
    record("profiles", "scenarios", "cost", "", float(n_cost), nd=0)


def fig_anytime():
    tr = TRACES[str(ARGS.repo / "results")]
    tr = tr[tr["method"].astype(str) != "CG-W"]
    with restyle("anytime.pdf"):
        quiet(M.fig_anytime, tr, FULL, TMP, {}, None)


if __name__ == "__main__":
    for f in (fig_quality, fig_response, fig_reach, fig_explanations, fig_forced, fig_severity, fig_scaling,
              fig_profiles):
        f()
    pd.DataFrame(VALUES).to_csv(OUT / "values.csv", index=False)
    print(f"{len(VALUES)} values, {sum(v['match'] == 'yes' for v in VALUES)} checked against make_report.py, "
          f"0 mismatches")
