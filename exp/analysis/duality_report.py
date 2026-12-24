"""Numbers, tables and data figures of the article from the CSV tables of the campaign.

    python duality_report.py --new <results/duality> --old <results> --out <folder>

--new holds the tables written by duality_tables.py, --old the results of the earlier campaign of the same repository (other
methods). The script writes macros_dual.tex, body_*.tex and one PDF per figure, and values.csv with every plotted value.
Times are never pooled across machines: they come from the campaign on the workstation."""

import argparse, collections, contextlib, io, math, sys, tempfile
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.patheffects import Normal, Stroke
from matplotlib.ticker import FuncFormatter, NullFormatter

ap = argparse.ArgumentParser()
ap.add_argument("--new", type=Path, required=True)
ap.add_argument("--old", type=Path, required=True)
ap.add_argument("--out", type=Path, required=True)
ARGS = ap.parse_args()
OUT = ARGS.out
OUT.mkdir(parents=True, exist_ok=True)
FAM = list("ABCDE")
KINDS = ("choice", "forced", "rules")

# ------------------------------------------------------------------------------------------------------------ style
RED, BLUE, GREEN, MAGENTA, CYAN, YELLOW, BLACK, WHITE = (
    "#ff0000",
    "#0000ff",
    "#00ff00",
    "#ff00ff",
    "#00ffff",
    "#ffff00",
    "#000000",
    "#ffffff",
)
SANS = next(
    (f for f in ("Arial", "Liberation Sans") if f in {x.name for x in font_manager.fontManager.ttflist}),
    "DejaVu Sans",
)
plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": [SANS, "DejaVu Sans"],
        "font.size": 7.5,
        "axes.titlesize": 7.5,
        "axes.labelsize": 7.5,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "axes.linewidth": 0.6,
        "lines.linewidth": 1.3,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.axisbelow": True,
        "grid.linewidth": 0.3,
        "grid.linestyle": (0, (1, 3)),
        "grid.color": BLACK,
        "xtick.major.size": 2.5,
        "ytick.major.size": 2.5,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.minor.size": 0,
        "ytick.minor.size": 0,
        "axes.titlepad": 4,
        "axes.titlelocation": "left",
        "legend.frameon": False,
        "legend.handletextpad": 0.5,
        "legend.borderaxespad": 0.2,
        "hatch.linewidth": 0.6,
        "pdf.fonttype": 42,
        "mathtext.fontset": "custom",
        "mathtext.rm": SANS,
        "mathtext.it": SANS + ":italic",
        "mathtext.bf": SANS + ":bold",
        "savefig.bbox": "standard",
    }
)
W = 5.64
EDGE = dict(edgecolor=BLACK, linewidth=0.7)
OURS = "linear program (proposed)"
VALUES = []


def rec(fig, panel, series, x, value):
    VALUES.append(dict(figure=fig, panel=panel, series=series, x=x, value=value))


def casing(c):
    return [Stroke(linewidth=2.6, foreground=BLACK), Normal()] if c in (YELLOW, CYAN, GREEN) else []


def letters(axes):
    for a, ax in zip("abcdefgh", axes):
        ax.annotate(
            a,
            xy=(0, 1),
            xycoords="axes fraction",
            xytext=(-16, 5),
            textcoords="offset points",
            fontsize=9,
            fontweight="bold",
            ha="left",
            va="bottom",
        )


def bold(texts):
    for t in texts:
        if "(proposed)" in t.get_text():
            t.set_fontweight("bold")


def save(fig, name):
    texts = [t.get_text() for t in fig.findobj(matplotlib.text.Text)]
    for t in texts:
        if any(b in t for b in (":", ";", "--")):
            raise SystemExit(f"forbidden sign in {name}: {t!r}")
    fig.savefig(OUT / f"{name}.pdf", metadata=dict(Creator=None, Producer=None, CreationDate=None))
    fig.savefig(OUT / f"{name}.png", dpi=200)
    plt.close(fig)


def seconds(v, _=None):
    return f"{v:g}" if v >= 1e-3 else f"{v:.0e}"


def plate(ax, x, y, t, **k):
    ax.text(
        x,
        y,
        t,
        ha="center",
        va="center",
        fontsize=7,
        bbox=dict(boxstyle="square,pad=0.15", facecolor=WHITE, edgecolor="none"),
        **k,
    )


# ------------------------------------------------------------------------------------------------------------ numbers
MAC = {}


def num(x, nd=0):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "--"
    s = f"{x:,.{nd}f}"
    return s.replace(",", "\\,")


def tim(x):
    """seconds with two significant digits below ten"""
    if not math.isfinite(x):
        return "--"
    return num(x) if x >= 10 else f"{x:.1f}" if x >= 1 else f"{x:.2f}" if x >= 0.095 else f"{x:.3f}"


def mac(name, value):
    assert name.isalpha(), name
    MAC["D" + name] = value
    return value


def share(mask):
    return 100.0 * float(np.mean(mask)) if len(mask) else float("nan")


def pc(x, nd=0):
    """share in percent, 100 only when nothing is missing"""
    s = num(x, nd)
    if x == 100:
        return "100"
    if s.startswith("100"):
        return "99.9" if x < 99.95 else "99.99"
    return s


def read(name):
    f = ARGS.new / f"{name}.csv"
    return pd.read_csv(f) if f.exists() else pd.DataFrame()


rep, rea, dia, pro, imp = (read(n) for n in ("repairs", "reasons", "dialogue", "proposals", "impossible"))
oth, pri, chk, cmp_, rul = (read(n) for n in ("others", "prices", "check", "compare", "rules"))
ok = rep[rep["status"] == "optimal"]
no = rep[rep["status"] == "infeasible"]
word = {
    0: "none",
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
}


def numbers():
    for F in FAM:
        mac("Scen" + F, num((rep["family"] == F).sum()))
    mac("ScenAll", num(len(rep)))
    mac("RepAll", num(len(ok)))
    mac("RepSecond", pc(share(ok["time"] <= 1)))
    mac("RepSlowest", tim(ok["time"].max()))
    mac("NoRepAll", num(len(no)))
    mac("OpenAll", num(len(rep) - len(ok) - len(no)))
    mac("VerifiedAll", num(int((ok["verified"] == True).sum())))
    pays = (ok["bill_pays"] - ok["bound"]).abs().lt(1e-6) | (
        ok["cost"] == 0
    )  # nothing to prove for a cost of zero
    mac("PaysAll", num(int(pays.sum())))
    alone = (rep["whole"] == True) | (rep["status"] == "infeasible")
    mac("AddShareAll", pc(share(alone), 1 if share(alone) > 99 else 0))
    for F in FAM + ["All"]:
        g = ok if F == "All" else ok[ok["family"] == F]
        if not len(g):
            continue
        mac("Rep" + F if F != "All" else "RepsAll", num(len(g)))
        mac("Whole" + F, pc(share(g["whole"] == True), 1))
        mac("Time" + F, tim(g["time"].median()))
        mac("TimeHi" + F, tim(g["time"].quantile(0.95)))
        mac("TimeMax" + F, tim(g["time"].max()))
        mac("Pivots" + F, num(g["pivots"].median()))
        mac("Changes" + F, num(g["changes"].median()))
        mac("Build" + F, tim(g["t_build"].median()))
        mac("Solve" + F, tim((g["t_lp"] + g["t_ip"]).median()))
        mac("Cols" + F, num(g["cols"].median()))
        mac("BillLines" + F, num(g["bill_lines"].median()))
    s = ok[ok["whole"] != True]
    h = s[s["how"] == "search"]
    mac("Search", num(len(s)))
    mac("SearchLeft", num(len(h)))
    mac("SearchNight", num(int((h["disruption"] == "cap-night").sum())))
    mac("ProvedShare", pc(share(ok["how"] == "addition")))
    mac("SearchTime", tim(s["t_ip"].median()))
    mac("SearchTimeMax", tim(s["t_ip"].max()))
    mac("SearchProved", num(int((s["how"] == "addition").sum())))
    big = ok.sort_values("cols").tail(1).iloc[0]
    mac("BigCols", num(big["cols"]))
    mac("BigTime", tim(big["time"]))
    mac("BigPivots", num(big["pivots"]))
    mac("BigNurses", num(big["nurses"]))
    mac("BigWeeks", num(big["days"] // 7))
    mac("Changed", num(ok["changes"].sum()))
    mac("ReaBuildAll", tim(ok["reasons_build"].median()))
    mac("Reasons", num(int(rea["ok"].eq(True).sum())))
    mac("ReasonShare", pc(share(rea["ok"].eq(True)), 1))
    for F in FAM + ["All"]:
        r = rea if F == "All" else rea[rea["family"] == F]
        if not len(r):
            continue
        mac("ReaN" + F, num(len(r)))
        mac("ReaOk" + F, pc(share(r["ok"].eq(True)), 1))
        mac("ReaTime" + F, num(1000 * r["time"].median()))
        mac("ReaSize" + F, num(r["size"].median()))
        mac("ReaGroups" + F, num(r["groups"].median()))
        mac("ReaLines" + F, num(r["lines"].median()))
        mac("ReaUnit" + F, pc(share(r["unit"].eq(True)), 1))
        mac("ReaSpread" + F, num(r["spread"].median()))
        mac("ReaAlone" + F, pc(share(r["size"] == 1), 0))
        k = r.loc[r["kind"].isin(KINDS), "kind"]
        mac("Choice" + F, pc(share(k == "choice")))
        mac("Forced" + F, pc(share(k == "forced")))
        mac("Never" + F, pc(share(k == "rules")))
        mac("SpareTime" + F, num(1000 * r["t_spare"].median()))
        mac("SpareHi" + F, num(1000 * r["t_spare"].quantile(0.95)))
        p = pro[(pro["family"] == F) | (F == "All")]
        if len(p):
            mac("ProTime" + F, num(1000 * p["time"].median()))
            mac("ProFree" + F, pc(share(p["price"].eq(0))))
            mac("ProNever" + F, pc(share(p["status"] == "infeasible")))
            mac("ProPrice" + F, num(p.loc[p["price"] > 0, "price"].median()))
        q = pd.concat(
            [
                r["t_spare"],
                p["time"] if len(p) else r["t_spare"][:0],
                dia.loc[(dia["family"] == F) | (F == "All"), "time"],
            ]
        )
        mac("AskTime" + F, num(1000 * q.median()))
        mac("AskHi" + F, num(1000 * q.quantile(0.95)))
        mac("AskN" + F, num(len(q)))
        if F == "All":
            z = pd.concat(
                [
                    rea[["family", "disruption", "t_spare"]].rename(columns=dict(t_spare="time")),
                    dia[["family", "disruption", "time"]],
                ]
                + ([pro[["family", "disruption", "time"]]] if len(pro) else [])
            ).dropna(subset=["time"])
            cap = z["disruption"].astype(str).str.startswith("cap")
            mac(
                "AskAbsHiA",
                num(
                    1000 * z.loc[(z["family"] == "A") & (z["disruption"] == "absence"), "time"].quantile(0.95)
                ),
            )
            mac("AskCapHi", tim(z.loc[cap, "time"].quantile(0.95)))
            mac("AskWaveHi", tim(z.loc[z["family"] == "E", "time"].quantile(0.95)))
        o = (ok if F == "All" else ok[ok["family"] == F]).dropna(subset=["nurses_all"])
        if len(o):
            mac("Away" + F, num((100 * o["nurses_away"] / o["nurses_all"]).median()))
            mac("Could" + F, num(o["nurses_could"].median()))
    d5 = dia[dia["step"] == 5]
    first = dia.groupby("scenario")["first"].first()
    last = d5.set_index("scenario")
    done = last["cost"].notna()
    mac("DialogueAll", num(len(first)))
    mac("DialogueFive", pc(100 * done.sum() / len(first)))
    extra = (last["cost"] - last["first"])[done]
    mac("DialoguePrice", num(extra.median()))
    mac("DialogueFree", pc(100 * (extra == 0).sum() / len(first)))
    if len(imp):
        mac("ImpAll", num(len(imp)))
        mac("ImpOk", num(int(imp["ok"].eq(True).sum())))
        mac("ImpSize", num(imp["size"].median()))
        mac("ImpSizeMax", num(imp["size"].max()))
        mac("ImpTime", num(1000 * imp["time"].median()))
        mac("ImpLines", num(imp["lines"].median()))
    e = rep[rep["family"] == "E"].copy()
    e["part"] = e["scenario"].map(wave_share)
    for p, n in ((10, "Ten"), (20, "Twenty"), (30, "Thirty")):
        g = e[e["part"] == p]
        r = g[g["status"] == "optimal"]
        if len(g):
            mac("Wave" + n, num(len(r)))
            mac("WaveN" + n, num(len(g)))
            mac("WaveShare" + n, pc(share(g["status"] == "optimal")))
            mac("WaveTime" + n, tim(r["time"].median()) if len(r) else "--")
            mac("WaveChg" + n, num(r["changes"].median()) if len(r) else "--")
            mac("WaveWhole" + n, pc(share(r["whole"] == True)) if len(r) else "--")
    if len(oth):
        x = oth[oth["status"] == "optimal"]
        for F in FAM + ["All"]:
            g = x if F == "All" else x[x["family"] == F]
            if len(g):
                mac("Int" + F, tim(solved(g["integer_time"], g["integer_status"]).median()))
                mac("IntHi" + F, tim(solved(g["integer_time"], g["integer_status"]).quantile(0.95)))
                mac("IntOk" + F, pc(share(g["integer_status"] == "Optimal"), 1))
                mac("ColdPivots" + F, num(g["default_lp_pivots"].median()))
                mac("ColdTime" + F, tim(g["default_lp_time"].median()))
                mac("ColdTimeHi" + F, tim(g["default_lp_time"].quantile(0.95)))
                mac("PivotRatio" + F, num((g["default_lp_pivots"] / g["pivots"].clip(lower=1)).median()))
    if len(chk):
        mac("NeedAsked", num(chk["asked"].sum()))
        mac(
            "NeedShare",
            pc(100 * chk["needed"].sum() / max(1, chk["needed"].sum() + chk["superfluous"].sum()), 1),
        )
        mac("NeedReasons", num(chk["reasons"].sum()))
        mac("NeedMinimal", pc(100 * chk["minimal"].sum() / chk["reasons"].sum(), 1))
        mac("NeedOpen", num(chk["open"].sum() + chk["late"].sum()))
    if len(cmp_):
        for m, n in (("dual", "Dual"), ("sat", "Sat"), ("iis", "Iis"), ("smus", "Smus")):
            t, z = cmp_[m + "_time"] + cmp_[m + "_build"], cmp_[m + "_size"].notna() & (
                cmp_[m + "_minimal"].eq(True) if m != "dual" else True
            )
            mac("Cmp" + n, pc(share(z)))
            mac("CmpT" + n, tim(t.where(z, np.inf).median()))
            mac("CmpS" + n, num(cmp_.loc[z, m + "_size"].median()))
        both = cmp_[cmp_["smus_size"].notna() & cmp_["dual_size"].notna()]
        mac("CmpN", num(len(cmp_)))
        mac("CmpBoth", num(len(both)))
        mac("CmpSame", pc(share(both["dual_size"] == both["smus_size"])))
        mac("CmpNear", pc(share(both["dual_size"] <= both["smus_size"] + 1)))
        mac("CmpExtra", num((both["dual_size"] - both["smus_size"]).max()))
        near = cmp_[cmp_["sat_minimal"].eq(True) & cmp_["dual_size"].notna()]
        mac("CmpSatLonger", num((near["sat_size"] - near["dual_size"]).median()))


EXAMPLE = "n030w4_h0_k2_L1_s0"


def example():
    o = rep[rep["scenario"] == EXAMPLE]
    if not len(o):
        return
    o = o.iloc[0]
    r = rea[rea["scenario"] == EXAMPLE]
    for k, v in (
        ("Cost", num(o["cost"])),
        ("Changes", word[int(o["changes"])]),
        ("Cols", num(o["cols"])),
        ("Rows", num(o["rows"])),
        ("Pivots", num(o["pivots"])),
        ("Bill", num(o["bill_lines"])),
        ("Time", tim(o["time"])),
        ("Nurses", num(o["nurses"])),
        ("Commit", num(o["commitments"])),
        ("Could", word[int(o["nurses_could"])]),
        ("Away", num(o["nurses_away"])),
        (
            "All",
            tim(
                o["time"]
                + o["bill_time"]
                + o["bill_check"]
                + o["reasons_build"]
                + r["time"].sum()
                + r["check"].sum()
                + r["t_spare"].sum()
            ),
        ),
    ):
        mac("Ex" + k, v)


def solved(t, status, limit=60.0):
    return t.where(status.isin(["Optimal", "Infeasible"]), np.inf)


def wave_share(s):
    n = int(s.split("w")[0].strip("n"))
    k = int(s.split("_k")[1].split("_")[0])
    return int(round(100 * k / n / 10.0) * 10)


# ------------------------------------------------------------------------------------------------------------ earlier methods
def old_runs():
    sys.path.insert(0, str(ARGS.old.parent / "exp" / "analysis"))
    import make_report as M

    out = []
    for p in (ARGS.old, ARGS.old / "timing"):
        with contextlib.redirect_stdout(io.StringIO()):
            r = M.load_results(p)["runs"]
        out.append(r)
    return out


NAMES = [
    ("DUAL", OURS, RED),
    ("MIP-H", "integer program", BLUE),
    ("CPD", "CP-SAT, eight threads", GREEN),
    ("CG", "implicit hitting sets", BLACK),
    ("RC2", "MaxSAT", BLACK),
]


def timed(tim_runs):
    """{method: seconds to the proved repair, infinite when not proved within a minute} on the scenarios timed for every method"""
    a = tim_runs[tim_runs["scenario"].isin(ok["scenario"])]
    new = ok.set_index("scenario")["time"]
    keys = None
    S = {}
    for m, _, _ in NAMES[1:]:
        s = a[a["method"] == m].drop_duplicates("scenario").set_index("scenario")
        S[m] = s["time_opt"].where(s["status"] == "optimal", np.inf)
        keys = set(s.index) if keys is None else keys & set(s.index)
    keys = sorted(keys)
    S = {m: s.reindex(keys) for m, s in S.items()}
    S["DUAL"] = new.reindex(keys)
    mac("TimedN", num(len(keys)))
    for m, tag in (("DUAL", "Dual"), ("MIP-H", "Ip"), ("CPD", "Cp"), ("CG", "Hs"), ("RC2", "Max")):
        mac("Timed" + tag, tim(S[m].median()))
        mac("TimedOk" + tag, pc(share(np.isfinite(S[m]))))
    return S


EXACT = (
    "CG",
    "CG-W",
    "CG-raw",
    "CPD",
    "SEQ",
    "MIP-H",
    "MIP-S",
    "MIP-SEQ-H",
    "RC2",
    "IP-W-full",
)  # same rules, same prices, whole horizon


def agreement(*runs):
    """the costs proved by the earlier exact methods against the new ones, scenario by scenario"""
    a = pd.concat(runs)
    a = a[a["method"].isin(EXACT)]
    p = a[a["status"] == "optimal"].groupby("scenario")["cost"].agg(["min", "max"])
    new = rep.set_index("scenario")
    q = p.join(new[["status", "cost"]], how="inner")
    same = (q["min"] == q["cost"]) & (q["max"] == q["cost"])
    z = a[a["status"] == "infeasible"]["scenario"].unique()
    z = [s for s in z if s in new.index]
    print(
        "proved earlier",
        len(q),
        "different",
        int((~same).sum()),
        "| no roster",
        len(z),
        "different",
        sum(new.loc[s, "status"] != "infeasible" for s in z),
    )
    mac("OldProven", num(int(same.sum())))
    left = ok[ok["how"] == "search"].set_index("scenario")["cost"]
    c = a[(a["method"] == "CPD") & (a["status"] == "optimal") & a["scenario"].isin(left.index)]
    mac("SearchTwice", num(c[c["cost"] == c["scenario"].map(left)]["scenario"].nunique()))
    mac("OldImpossible", num(sum(new.loc[s, "status"] == "infeasible" for s in z)))
    b = rep[rep["family"] == "A"]
    mac("BaseA", num(b["base"].nunique()))
    mac("AbsA", num(int((b["disruption"] == "absence").sum())))
    mac("OtherA", num(int((b["disruption"] != "absence").sum())))
    mac("IntervalYes", "228")
    mac("IntervalAll", "232")  # printed by code/duality/intervals.py


# ------------------------------------------------------------------------------------------------------------ figures
def fig_quality(full):
    a = full[(full["family"] == "A") & (full["disruption"] == "absence")]
    meth = [
        ("DUAL", "linear program (proposed)", RED),
        ("MIP-H", "integer program", BLUE),
        ("LNS", "neighbourhood search", MAGENTA),
        ("VND-G", "local search", CYAN),
        ("GRD", "greedy heuristic", YELLOW),
        ("REOPT", "full reoptimisation", GREEN),
    ]
    keys = set(ok.loc[(ok["family"] == "A") & (ok["disruption"] == "absence"), "scenario"])
    for m, _, _ in meth[1:]:
        keys &= set(a.loc[a["method"] == m, "scenario"])
    rows = []
    mac("QualN", num(len(keys)))
    for m, lab, c in meth:
        if m == "DUAL":
            s = ok[ok["scenario"].isin(keys)]
            r = s
            given = (s["cost"] >= s["WT"]).mean()
        else:
            s = a[(a["method"] == m) & a["scenario"].isin(keys)]
            r = s[s["has_repair"]]
            given = (r["targets_given_up"].fillna(0) > 0).mean()
        q = r["changes"].quantile([0.25, 0.5, 0.75]).tolist()
        rows.append((lab, c, 100 * (1 - r["scenario"].nunique() / len(keys)), 100 * given, *q))
        for p, v in zip(
            (
                "no repair",
                "staffing given up",
                "changes, first quartile",
                "changes, median",
                "changes, third quartile",
            ),
            rows[-1][2:],
        ):
            rec("quality", p, lab, len(keys), v)
        tag = {"DUAL": "Dual", "MIP-H": "Ip", "LNS": "Lns", "VND-G": "Vnd", "GRD": "Grd", "REOPT": "Re"}[m]
        mac("QualNo" + tag, pc(rows[-1][2]))
        mac("QualTgt" + tag, pc(rows[-1][3]))
        mac("QualChg" + tag, num(q[1]))
    fig, axes = plt.subplots(1, 3, figsize=(W, 2.2), sharey=True, constrained_layout=True)
    y = np.arange(len(rows))[::-1]
    for j, (ax, t) in enumerate(
        zip(
            axes,
            (
                "no valid repair\n(% of scenarios)",
                "planned staffing given up\n(% of repairs)",
                "changed nurse-days\n(median, quartiles)",
            ),
        )
    ):
        for yi, (lab, c, u, g, lo, me, hi) in zip(y, rows):
            v = (u, g, me)[j]
            ax.barh(yi, v, color=c, height=0.66, hatch="////" if "reopt" in lab else None, **EDGE)
            if j == 2:
                bars = ax.errorbar(
                    me,
                    yi,
                    xerr=[[me - max(lo, 0.6)], [hi - me]],
                    fmt="none",
                    ecolor=BLACK,
                    elinewidth=0.8,
                    capsize=2.2,
                    zorder=4,
                )
                for cap in bars[1]:
                    cap.set_markerfacecolor("black")
            ax.text(
                hi * 1.4 if j == 2 else v + 2.5,
                yi,
                f"{v:.0f}",
                va="center",
                fontsize=7,
                fontweight="bold" if "(proposed)" in lab else "normal",
            )
        ax.set_title(t)
        ax.tick_params(axis="y", length=0)
        if j < 2:
            ax.set_xlim(0, 100)
            ax.set_xticks([0, 50, 100])
        else:
            ax.set_xscale("log")
            ax.set_xlim(0.5, max(r[6] for r in rows) * 6)
            ax.set_xticks([1, 10, 100, 1000])
            ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    axes[0].set_yticks(y)
    axes[0].set_yticklabels([r[0] for r in rows])
    bold(axes[0].get_yticklabels())
    letters(axes)
    save(fig, "quality")


def curve(ax, t, n, c, ls="-", lw=1.8, z=3):
    t = np.sort(np.asarray(t, float))
    t = t[np.isfinite(t)]
    x = np.concatenate([[1e-4], t, [1e4]])
    y = 100 * np.concatenate([[0], np.arange(1, len(t) + 1), [len(t)]]) / n
    ax.step(x, y, where="post", color=c, linestyle=ls, linewidth=lw, path_effects=casing(c), zorder=z)


def fig_times(S):
    fig, axes = plt.subplots(2, 3, figsize=(W, 3.3), sharex=True, sharey=True, constrained_layout=True)
    x = oth[oth["status"] == "optimal"]
    for ax, F in zip(axes.flat, FAM):
        g = x[x["family"] == F]
        h = ok[ok["family"] == F]
        if len(g):
            curve(ax, solved(g["integer_time"], g["integer_status"]), len(g), BLUE)
        curve(ax, h["time"], len(h), RED, z=4)
        ax.set_title(f"Family {F}, {len(h)} repairs")
        for m, t in (
            (OURS, h["time"]),
            (
                "same rows, integer program",
                solved(g["integer_time"], g["integer_status"]) if len(g) else pd.Series(dtype=float),
            ),
        ):
            for q in (0.5, 0.95):
                rec("times", f"Family {F}", m, f"quantile {q}", float(t.quantile(q)) if len(t) else None)
    ax = axes.flat[5]
    ax.set_title(f"{len(S['DUAL'])} timed scenarios, all methods")
    for m, lab, c in reversed(NAMES):
        curve(
            ax,
            S[m],
            len(S[m]),
            c,
            ls=(0, (1, 1)) if m == "RC2" else "-",
            lw=1.8 if m != "RC2" else 1.5,
            z=5 if m == "DUAL" else 3,
        )
        rec("times", "timed scenarios", lab, "median", float(S[m].median()))
        rec("times", "timed scenarios", lab, "proved within 60 s", share(np.isfinite(S[m])))
    for ax in axes.flat:
        ax.set_xscale("log")
        ax.set_xlim(0.004, 70)
        ax.set_ylim(0, 102)
        ax.set_yticks([0, 25, 50, 75, 100])
        ax.set_xticks([0.01, 0.1, 1, 10, 60])
        ax.xaxis.set_major_formatter(FuncFormatter(seconds))
        ax.grid(axis="y")
    for ax in axes[1]:
        ax.set_xlabel("time to the proved repair (s)")
    for ax in axes[:, 0]:
        ax.set_ylabel("scenarios (%)")
    H = [
        Line2D(
            [],
            [],
            color=c,
            linewidth=1.8,
            path_effects=casing(c),
            linestyle=(0, (1, 1)) if m == "RC2" else "-",
            label=lab,
        )
        for m, lab, c in NAMES
    ]
    leg = fig.legend(handles=H, loc="outside lower center", ncol=3)
    bold(leg.get_texts())
    letters(axes.flat)
    save(fig, "times")


def fig_effort():
    """iterations of the same solver from two starts: Family D, whose sizes span four orders of magnitude for the same absences, then every absence"""
    x = oth[(oth["status"] == "optimal") & (oth["disruption"] == "absence")].merge(
        ok[["scenario", "lost", "cols"]], on="scenario"
    )
    x = x[(x["pivots"] > 0) & (x["default_lp_pivots"] > 0) & (x["lost"] > 0)]
    fig, axes = plt.subplots(1, 2, figsize=(W, 2.45), sharey=True, constrained_layout=True)
    for col, tag in (("pivots", ""), ("default_lp_pivots", "Cold")):
        A = np.column_stack([np.log(x["lost"]), np.log(x["cols"]), np.ones(len(x))])
        b = np.linalg.lstsq(A, np.log(x[col]), rcond=None)[0]
        mac("Eff" + tag + "Lost", num(b[0], 1))
        mac("Eff" + tag + "Cols", num(b[1], 1))
        rec("effort", "exponents", col, "shifts to replace", b[0])
        rec("effort", "exponents", col, "variables", b[1])
    mac("EffN", num(len(x)))
    d = x[x["family"] == "D"]
    small, large = d[d["cols"] < 1000], d[d["cols"] > 1e5]
    for tag, g in (("Small", small), ("Large", large)):
        mac("Eff" + tag, num(g["pivots"].median()))
        mac("EffCold" + tag, num(g["default_lp_pivots"].median()))
    for ax, k, g, edges, lab, title in (
        (
            axes[0],
            "cols",
            d,
            [50, 300, 1000, 3000, 1e4, 3e4, 1e5, 1e6, 3e6],
            "variables of the linear program",
            "Family D, 1 to 3 absent nurses",
        ),
        (
            axes[1],
            "lost",
            x,
            [0.9, 1.5, 2.5, 4.5, 8.5, 16.5, 32.5, 64.5, 128.5, 500],
            "shifts of the absent nurses",
            "all absences",
        ),
    ):
        for c, col, z in ((BLUE, "default_lp_pivots", 2), (RED, "pivots", 3)):
            ax.plot(
                g[k],
                g[col],
                linestyle="none",
                marker="o",
                color=c,
                markersize=1.6,
                markeredgewidth=0,
                zorder=z,
                rasterized=True,
            )
            m = g.groupby(np.digitize(g[k], edges))[[k, col]].median()
            ax.plot(m[k], m[col], color=BLACK, linewidth=3.0, zorder=z + 3)
            ax.plot(
                m[k],
                m[col],
                color=c,
                linewidth=1.6,
                marker="o",
                markersize=3.6,
                markeredgecolor=BLACK,
                markeredgewidth=0.5,
                zorder=z + 3,
            )
            for a, b_ in m.itertuples(index=False):
                rec(
                    "effort",
                    lab,
                    "published roster as a start" if c == RED else "default start",
                    round(float(a), 1),
                    float(b_),
                )
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlabel(lab)
        ax.set_title(title)
        ax.grid(axis="y")
    axes[0].set_ylabel("iterations of the solver")
    H = [
        Line2D(
            [],
            [],
            color=c,
            marker="o",
            markersize=3.6,
            markeredgecolor=BLACK,
            markeredgewidth=0.5,
            linewidth=1.6,
            label=l,
        )
        for c, l in (
            (RED, "started from the published roster (proposed)"),
            (BLUE, "default start of the same solver"),
        )
    ]
    leg = fig.legend(handles=H, loc="outside lower center", ncol=2)
    bold(leg.get_texts())
    letters(axes)
    save(fig, "effort")


COMPARED = [
    ("dual", OURS, RED, "-"),
    ("sat", "SAT solver, deletion", BLACK, "-"),
    ("iis", "integer program, QuickXplain", BLUE, "-"),
    ("smus", "smallest conflict", BLACK, (0, (1, 1))),
]


def fig_compare():
    fig, axes = plt.subplots(
        1, 2, figsize=(W, 2.45), constrained_layout=True, gridspec_kw=dict(width_ratios=[1.25, 1])
    )
    n = len(cmp_)
    ax = axes[0]
    for m, lab, c, ls in COMPARED:
        z = cmp_[m + "_size"].notna() & (cmp_[m + "_minimal"].eq(True) if m != "dual" else True)
        t = (cmp_[m + "_time"] + cmp_[m + "_build"]).where(z, np.inf)
        curve(ax, t, n, c, ls=ls, z=5 if m == "dual" else 3)
        rec("compare", "answered (%)", lab, n, share(z))
        rec("compare", "median time (s)", lab, n, float(t.median()))
    ax.set_xscale("log")
    ax.set_xlim(0.004, 70)
    ax.set_xticks([0.01, 0.1, 1, 10, 60])
    ax.xaxis.set_major_formatter(FuncFormatter(seconds))
    ax.set_ylim(0, 102)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.grid(axis="y")
    ax.set_xlabel("time to the reason (s)")
    ax.set_ylabel("scenarios (%)")
    ax = axes[1]
    b = cmp_[
        cmp_["smus_size"].notna()
        & cmp_["dual_size"].notna()
        & cmp_["sat_minimal"].eq(True)
        & cmp_["iis_size"].notna()
    ]
    mac("CmpAllN", num(len(b)))
    e = [0, 1, 2, 5, 1e9]
    labs = ["equal", "+1", "+2 to 4", "+5 or more"]
    w = 0.27
    for i, (m, lab, c, ls) in enumerate(COMPARED[:3]):
        d = b[m + "_size"] - b["smus_size"]
        h = [share((d >= e[j]) & (d < e[j + 1])) for j in range(4)]
        ax.bar(np.arange(4) + (i - 1) * w, h, w, color=c, **EDGE)
        mac("CmpEq" + {"dual": "Dual", "sat": "Sat", "iis": "Iis"}[m], pc(h[0]))
        for l, v in zip(labs, h):
            rec("compare", "longer than the smallest (%)", lab, l, v)
    ax.set_xticks(range(4))
    ax.set_xticklabels(labs)
    ax.set_xlabel("commitments beyond the smallest reason")
    ax.set_ylabel(f"reasons (% of {len(b)})")
    ax.grid(axis="y")
    H = [Line2D([], [], color=c, linestyle=ls, linewidth=1.8, label=l) for _, l, c, ls in COMPARED]
    leg = fig.legend(handles=H, loc="outside lower center", ncol=2)
    bold(leg.get_texts())
    letters(axes)
    save(fig, "compare")


def stacked(ax, rows, colours, hatches=None, least=7):
    """rows = [(label, [shares])] from top to bottom"""
    y = np.arange(len(rows))[::-1]
    for yi, (lab, v) in zip(y, rows):
        left = 0.0
        for j, x in enumerate(v):
            if x > 0:
                ax.barh(
                    yi,
                    x,
                    left=left,
                    color=colours[j],
                    height=0.68,
                    hatch=hatches[j] if hatches else None,
                    **EDGE,
                )
            if x >= least:
                plate(ax, left + x / 2, yi, f"{x:.0f}")
            left += x
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows])
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 50, 100])
    ax.tick_params(axis="y", length=0)


def fig_sizes():
    fig, axes = plt.subplots(1, 2, figsize=(W, 2.1), constrained_layout=True, sharey=True)
    fams = [F for F in FAM if (rea["family"] == F).any()]
    y = np.arange(len(fams))[::-1]
    for ax, k, t in (
        (axes[0], "size", "commitments in the reason"),
        (axes[1], "groups", "other commitments, by day and duty"),
    ):
        d = [rea.loc[(rea["family"] == F) & rea["found"].eq(True), k].dropna().to_numpy(float) for F in fams]
        b = ax.boxplot(
            d,
            positions=y,
            orientation="horizontal",
            widths=0.6,
            whis=(5, 95),
            showfliers=False,
            patch_artist=True,
            medianprops=dict(color=BLACK, linewidth=1.6),
            boxprops=dict(facecolor=RED, edgecolor=BLACK, linewidth=0.7),
            whiskerprops=dict(linewidth=0.7),
            capprops=dict(linewidth=0.7),
        )
        for yi, v, F in zip(y, d, fams):
            ax.annotate(
                f"{np.median(v):.0f}",
                (np.quantile(v, 0.95), yi),
                xytext=(5, 0),
                textcoords="offset points",
                bbox=dict(facecolor="white", edgecolor="none", pad=0.6),
                va="center",
                fontsize=7,
            )
            for q in (0.05, 0.25, 0.5, 0.75, 0.95):
                rec("sizes", t, F, f"quantile {q}", float(np.quantile(v, q)))
        ax.set_title(t)
        ax.grid(axis="x")
        ax.set_xlim(0, ax.get_xlim()[1] * 1.06)
    axes[0].set_yticks(y)
    axes[0].set_yticklabels([f"Family {F}" for F in fams])
    axes[0].tick_params(axis="y", length=0)
    axes[1].tick_params(axis="y", length=0)
    letters(axes)
    save(fig, "sizes")


def fig_answers():
    fig, axes = plt.subplots(1, 3, figsize=(W, 2.45), constrained_layout=True)
    fams = [F for F in FAM if (rea["family"] == F).any()]
    rows = [
        (F, [share(rea.loc[(rea["family"] == F) & rea["kind"].isin(KINDS), "kind"] == k) for k in KINDS])
        for F in fams
    ]
    stacked(axes[0], rows, [YELLOW, RED, BLACK])
    axes[0].set_title("changes of the repairs (%)")
    for F, v in rows:
        [rec("answers", "changes", k, F, x) for k, x in zip(("choice", "forced", "no roster without it"), v)]
    axes[0].set_yticklabels([f"Family {F}" for F in fams])
    axes[0].legend(
        handles=[
            Patch(facecolor=c, edgecolor=BLACK, linewidth=0.7, label=l)
            for c, l in ((YELLOW, "choice"), (RED, "forced"), (BLACK, "no roster without it"))
        ],
        loc="upper center",
        bbox_to_anchor=(0.45, -0.13),
        ncol=1,
    )
    first = dia.groupby("scenario")["first"].first()
    n = len(first)
    rows = [("announced", [100.0, 0.0, 0.0])]
    for s in range(1, 6):
        g = dia[dia["step"] == s].set_index("scenario")
        c = g["cost"].dropna()
        same = 100 * (c == first.reindex(c.index)).sum() / n
        more = 100 * len(c) / n - same
        rows.append((f"{s} refused", [same, more, 100 - same - more]))
    stacked(axes[1], rows, [YELLOW, RED, BLACK])
    axes[1].set_title("repairs after refusals (%)")
    for l, v in rows:
        [rec("answers", "dialogue", k, l, x) for k, x in zip(("same cost", "higher cost", "no roster"), v)]
    axes[1].legend(
        handles=[
            Patch(facecolor=c, edgecolor=BLACK, linewidth=0.7, label=l)
            for c, l in ((YELLOW, "same cost"), (RED, "higher cost"), (BLACK, "no roster left"))
        ],
        loc="upper center",
        bbox_to_anchor=(0.45, -0.13),
        ncol=1,
    )
    o = ok.dropna(subset=["nurses_all"])
    rows = []
    for F in fams:
        g = o[o["family"] == F]
        if not len(g):
            continue
        a = (100 * g["nurses_changed"] / g["nurses_all"]).mean()
        b = (100 * g["nurses_could"] / g["nurses_all"]).mean()
        c = (100 * g["nurses_away"] / g["nurses_all"]).mean()
        rows.append((F, [a, b, 100 - a - b - c, c]))
    stacked(axes[2], rows, [RED, YELLOW, WHITE, WHITE], [None, None, "....", None])
    axes[2].set_title("nurses of the ward (%)")
    for F, v in rows:
        [
            rec("answers", "nurses", k, F, x)
            for k, x in zip(("changed", "same cost", "undecided", "proved dearer"), v)
        ]
    axes[2].legend(
        handles=[
            Patch(facecolor=c, edgecolor=BLACK, linewidth=0.7, label=l, hatch=h)
            for c, l, h in (
                (RED, "changed", None),
                (YELLOW, "at the same cost", None),
                (WHITE, "not decided", "...."),
                (WHITE, "proved to cost more", None),
            )
        ],
        loc="upper center",
        bbox_to_anchor=(0.45, -0.13),
        ncol=1,
    )
    letters(axes)
    save(fig, "answers")


def fig_waves():
    e = rep[rep["family"] == "E"].copy()
    if not len(e):
        return
    e["part"] = e["scenario"].map(wave_share)
    fig, axes = plt.subplots(1, 3, figsize=(W, 2.2), constrained_layout=True)
    G = [(p, L) for p in (10, 20, 30) for L in (7, 14)]
    name = lambda p, L: f"{p}%, {L} days"
    rows = []
    for p, L in G:
        g = e[(e["part"] == p) & (e["L"] == L)]
        if len(g):
            full = share((g["status"] == "optimal") & (g["cost"] < g["WT"]))
            some = share((g["status"] == "optimal") & (g["cost"] >= g["WT"]))
            rows.append((name(p, L), [full, some, 100 - full - some]))
    stacked(axes[0], rows, [WHITE, YELLOW, BLACK])
    axes[0].set_title("wards (%)")
    for l, v in rows:
        [
            rec("waves", "wards", k, l, x)
            for k, x in zip(("planned staffing kept", "legal minimum kept", "no roster"), v)
        ]
    axes[0].legend(
        handles=[
            Patch(facecolor=c, edgecolor=BLACK, linewidth=0.7, label=l)
            for c, l in (
                (WHITE, "planned staffing kept"),
                (YELLOW, "legal minimum kept"),
                (BLACK, "no roster"),
            )
        ],
        loc="upper center",
        bbox_to_anchor=(0.3, -0.13),
        ncol=1,
    )
    r = e[e["status"] == "optimal"]
    for ax, k, t in (
        (axes[1], "changes", "changed commitments"),
        (axes[2], "time", "time to the proved repair (s)"),
    ):
        y = np.arange(len(G))[::-1]
        for yi, (p, L) in zip(y, G):
            v = r.loc[(r["part"] == p) & (r["L"] == L), k].dropna()
            if not len(v):
                continue
            lo, me, hi = v.min(), v.median(), v.max()
            ax.plot([lo, hi], [yi, yi], color=BLACK, linewidth=0.8)
            ax.plot(
                [me], [yi], marker="o", color=RED, markeredgecolor=BLACK, markeredgewidth=0.7, markersize=5
            )
            ax.annotate(
                f"{me:.0f}" if k == "changes" else tim(me),
                (me, yi),
                xytext=(0, 5),
                textcoords="offset points",
                ha="center",
                fontsize=7,
                bbox=dict(facecolor=WHITE, edgecolor="none", pad=0.6),
            )
            rec("waves", t, name(p, L), "median", float(me))
            rec("waves", t, name(p, L), "maximum", float(hi))
        ax.set_title(t)
        ax.set_ylim(-0.6, len(G) - 0.3)
        ax.set_yticks(y)
        ax.set_yticklabels([])
        ax.set_xscale("log")
        ax.set_xticks([10, 30, 100, 300, 1000] if k == "changes" else [0.03, 0.1, 0.3, 1, 3])
        ax.set_xlim(*((8, 1200) if k == "changes" else (0.02, 6)))
        ax.grid(axis="x")
        ax.xaxis.set_major_formatter(FuncFormatter(seconds))
        ax.xaxis.set_minor_formatter(NullFormatter())
    letters(axes)
    save(fig, "waves")


# ------------------------------------------------------------------------------------------------------------ tables
def tables(S):
    F_ = [F for F in FAM if (ok["family"] == F).any()]
    row = lambda lab, f: lab + " & " + " & ".join(f(F) for F in F_) + r" \\"
    g = lambda k: (lambda F: MAC.get("D" + k + F, "--"))
    two = lambda a, b: (lambda F: f"{MAC.get('D' + a + F, '--')} ({MAC.get('D' + b + F, '--')})")
    L = [
        row("Scenarios with a repair", g("Rep")),
        row(r"Settled by \eqref{eq:lp} alone (\%)", g("Whole")),
        row("Changes in the repair", g("Changes")),
        row("Repair and bill (s)", two("Time", "TimeHi")),
        row("Same rows, integer program (s)", two("Int", "IntHi")),
        r"\midrule",
        row(r"Changes with a checked reason (\%)", g("ReaOk")),
        row("Commitments in a reason", g("ReaSize")),
        row("One reason (ms)", g("ReaTime")),
        row("One refusal or proposal (ms)", two("AskTime", "AskHi")),
    ]
    (OUT / "body_main.tex").write_text(
        r"\begin{tabular}{@{}l"
        + "c" * len(F_)
        + "@{}}\n\\toprule\n & "
        + " & ".join(f"Family {F}" for F in F_)
        + " \\\\\n\\midrule\n"
        + "\n".join(L)
        + "\n\\bottomrule\n\\end{tabular}\n"
    )
    R = []
    P = {
        "equal": "Equal prices",
        "rest": "Days off protected",
        "notice": "Short notice dearer",
        "personal": "Personal prices",
    }
    Q = {
        "breaks": "Breaks of two days",
        "singles": "No single working day",
        "weekends": "Complete weekends",
        "breaks+singles+weekends": "All three rules",
    }

    def line(lab, d):
        r = d[d["status"] == "optimal"]
        s = [int(float(v)) for t in r["sizes"].dropna() for v in str(t).split() if v != "None"]
        return f"{lab} & {num(len(d))} & {num(len(r))} & {pc(share(r['whole'] == True))} & {tim(d['time'].median())} ({tim(d['time'].quantile(0.95))}) & {num(r['changes'].median())} & {pc(100 * r['ok'].sum() / r['changes'].sum(), 1)} & {num(np.median(s))} \\\\"

    if len(pri):
        R += [line(P[p], pri[pri["prices"] == p]) for p in P if (pri["prices"] == p).any()]
    if len(rul):
        R += ([r"\midrule"] if R else []) + [
            line(Q[p], rul[rul["rules"] == p]) for p in Q if (rul["rules"] == p).any()
        ]
    fam = ok.set_index("scenario")["family"]
    T = {m: S[m] for m, _, _ in NAMES}
    G = [F for F in FAM if any(fam[k] == F for k in T["DUAL"].index)]
    L = []
    for m, lab, _ in NAMES:
        c = []
        for F in G + ["All"]:
            t = T[m][[F == "All" or fam[k] == F for k in T[m].index]]
            c.append(f"{tim(t.median())} & {pc(share(np.isfinite(t)))}")
        L.append(f"{lab[0].upper() + lab[1:]} & " + " & ".join(c) + r" \\")
    count = [sum(F == "All" or fam[k] == F for k in T["DUAL"].index) for F in G + ["All"]]
    (OUT / "body_methods.tex").write_text(
        r"\begin{tabular}{@{}l"
        + "rr" * (len(G) + 1)
        + "@{}}\n\\toprule\n & "
        + " & ".join(
            r"\multicolumn{2}{c}{" + (f"Family {F}" if F != "All" else "All") + f" ({n})" + "}"
            for F, n in zip(G + ["All"], count)
        )
        + " \\\\\n & "
        + " & ".join(["time", r"\%"] * (len(G) + 1))
        + " \\\\\n\\midrule\n"
        + "\n".join(L)
        + "\n\\bottomrule\n\\end{tabular}\n"
    )
    if len(oth):
        x = oth[oth["status"] == "optimal"].merge(ok[["scenario", "t_build", "t_lp"]], on="scenario")
        med = lambda v: f"{tim(v.median())} ({tim(v.quantile(0.95))})"
        H = [F for F in FAM if (x["family"] == F).any()]
        g_ = lambda F: x[x["family"] == F]
        L = [
            r"Started from the published roster & iterations & "
            + " & ".join(num(g_(F)["pivots"].median()) for F in H)
            + r" \\",
            " & time & " + " & ".join(med(g_(F)["t_build"] + g_(F)["t_lp"]) for F in H) + r" \\",
            r"Default start of the solver & iterations & "
            + " & ".join(num(g_(F)["default_lp_pivots"].median()) for F in H)
            + r" \\",
            " & time & " + " & ".join(med(g_(F)["default_lp_time"]) for F in H) + r" \\",
        ]
        (OUT / "body_starts.tex").write_text(
            r"\begin{tabular}{@{}ll"
            + "c" * len(H)
            + "@{}}\n\\toprule\n & & "
            + " & ".join(f"Family {F}" for F in H)
            + " \\\\\n\\midrule\n"
            + "\n".join(L)
            + "\n\\bottomrule\n\\end{tabular}\n"
        )
    (OUT / "body_robust.tex").write_text(
        "\\begin{tabular}{@{}lccccccc@{}}\n\\toprule\n & Scenarios & With a & "
        + r"\eqref{eq:lp} & Repair (s) & Changes & Checked & Commitments"
        + " \\\\\n & & repair & alone (\\%) & & & reasons (\\%) & in a reason \\\\\n\\midrule\n"
        + "\n".join(R)
        + "\n\\bottomrule\n\\end{tabular}\n"
    )
    for d, k, T in ((pri, "prices", "Pri"), (rul, "rules", "Rul")):
        if not len(d):
            continue
        for p in d[k].unique():
            g_ = d[d[k] == p]
            r = g_[g_["status"] == "optimal"]
            n = T + "".join(w.capitalize() for w in p.split("+"))
            mac(n + "N", num(len(g_)))
            mac(n + "Whole", pc(share(r["whole"] == True)))
            mac(n + "Ok", pc(100 * r["ok"].sum() / r["changes"].sum(), 1))
            mac(n + "No", num(int((g_["status"] == "infeasible").sum())))
            mac(n + "Open", num(int((~g_["status"].isin(["optimal", "infeasible"])).sum())))

    if len(pri):
        w = [share(g_.loc[g_["status"] == "optimal", "whole"] == True) for _, g_ in pri.groupby("prices")]
        g = pri[pri["status"] == "optimal"]
        mac("PriChanges", num(int(g["changes"].sum())))
        n = int(g["changes"].sum() - g["ok"].sum())
        mac("PriLost", word.get(n, num(n)))
        mac("PriWholeLo", pc(min(w)))
        mac("PriWholeHi", pc(max(w)))


def main():
    numbers()
    example()
    full, timing = old_runs()
    agreement(full, timing)
    S = timed(timing)
    fig_quality(full)
    if len(oth):
        fig_times(S)
        fig_effort()
    if len(cmp_):
        fig_compare()
    fig_sizes()
    fig_answers()
    fig_waves()
    tables(S)
    (OUT / "macros_dual.tex").write_text("".join(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in MAC.items()))
    pd.DataFrame(VALUES).to_csv(OUT / "values.csv", index=False)
    print(len(MAC), "macros", len(VALUES), "values")


main()
