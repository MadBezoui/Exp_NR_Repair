#!/usr/bin/env python3
"""Build the tables, figures and LaTeX macros of Section 6 from the campaign outputs.

    python -I make_report.py --results RESULTS_DIR --out OUT_DIR [--label SYNTHETIC]

Inputs (see SCHEMA.md): runs.csv (required), expl.csv, published.csv, trace.csv.
Outputs:
    OUT/tables/tab_*.tex     one table environment per file, \\input in the manuscript
    OUT/figures/*.pdf        vector figures, fonts embedded
    OUT/macros.tex           numbers quoted in the text (\\newcommand)
    OUT/stats.csv            paired tests (Wilcoxon signed-rank, Holm) and effect sizes
    OUT/supp/*.tex           per-family and per-dataset tables for the supplementary material
"""
from __future__ import annotations

import argparse
import logging
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib import patheffects  # noqa: E402
from scipy import stats  # noqa: E402

# --------------------------------------------------------------------------------------
# Loading and normalisation
# --------------------------------------------------------------------------------------
ALIASES = {
    "family": ["family", "fam", "benchmark"],
    "dataset": ["dataset", "base", "data"],
    "instance": ["instance", "inst", "base_instance", "base"],
    "scenario": ["scenario", "scen", "scenario_id", "sid"],
    "disruption": ["disruption", "dtype", "disruption_type", "type"],
    "severity": ["severity", "sev", "level"],
    "k": ["k", "n_absent", "absent_nurses"],
    "L": ["l", "length", "absence_length", "block_length"],
    "nurses": ["nurses", "n_nurses", "num_nurses"],
    "days": ["days", "n_days", "horizon_days", "horizon"],
    "method": ["method", "algo", "algorithm", "solver", "approach"],
    "status": ["status", "result", "outcome"],
    "cost": ["cost", "obj", "objective", "weighted_cost", "cost_ours"],
    "changes": ["changes", "n_changes", "nchanges", "changed", "num_changes"],
    "targets_given_up": ["targets_given_up", "relaxed_targets", "relaxed", "staffing_given_up", "n_targets",
                         "targets"],
    "time_first": ["time_first", "t_first", "time_to_first"],
    "time_best": ["time_best", "t_best", "time_to_best"],
    "time_total": ["time_total", "time", "wall", "wall_time", "runtime", "time_s", "cpu_time"],
    "lb": ["lb", "lower_bound", "bound"],
    "valid": ["valid", "checked", "checker_ok", "is_valid", "check_ok", "verified_unsat"],
    "iterations": ["iterations", "iters", "n_iter"],
    "oracle_calls": ["oracle_calls", "sat_calls", "n_calls", "calls"],
    "n_mus": ["n_mus", "mus_count", "num_mus", "n_cores"],
    "cores_minimal_share": ["cores_minimal_share", "minimal_share", "raw_minimal_share"],
    "mus1_size": ["mus1_size", "first_mus_size", "mus_size"],
    "forced": ["forced", "n_forced"],
    "discretionary": ["discretionary", "n_discretionary"],
    "forced_by_cores": ["forced_by_cores", "forced_certified", "certified_by_cores"],
    "time_forced_exact": ["time_forced_exact", "t_forced_exact"],
    "time_forced_cores": ["time_forced_cores", "t_forced_cores"],
    "cost_wickert": ["cost_wickert", "obj_wickert"],
    "algo": ["algo", "algorithm", "method", "extractor"],
    "size": ["size", "mus_size", "explanation_size"],
    "locality_days": ["locality_days", "locality", "max_distance", "distance_days", "max_dist"],
    "time": ["time", "time_s", "runtime", "wall"],
    "minimal": ["minimal", "is_minimal", "verified_minimal"],
    "group": ["group", "instance_group"],
    "published": ["published", "published_value", "best_published", "value"],
    "source": ["source", "ref"],
    "objective": ["objective", "obj_kind"],
    "t": ["t", "time", "elapsed"],
    "ub": ["ub", "upper_bound", "best_cost", "cost"],
    "query": ["query", "query_type"],
    "cached": ["cached", "from_cache"],
    "cost_with_alpha": ["cost_with_alpha", "alpha_cost", "whynot_cost"],
    "reason_groups": ["reason_groups", "groups", "n_groups"],
    "alt_costs": ["alt_costs", "alternatives", "ranked_costs"],
    "q1_s": ["q1_s", "q1"], "q2_s": ["q2_s", "q2"], "q3_s": ["q3_s", "q3"], "q4_s": ["q4_s", "q4"],
    "lb_mus": ["lb_mus", "mus_lb", "lb_hs", "hs_lb", "lb_cores"],
    "cert_mus": ["cert_mus", "certified_by_mus", "mus_certified", "closed_by_mus"],
    "time_cert": ["time_cert", "t_cert", "time_proof", "cert_time"],
    "time_mus1": ["time_mus1", "first_mus_time", "mus1_time", "t_mus1"],
    "n_nonminimal": ["n_nonminimal", "nonminimal", "nonminimal_cores"],
    "lb_cp": ["lb_cp", "cp_lb"],
    "time_cp": ["time_cp", "t_cp"],
    "cert": ["cert", "certificate"],
}

STATUS_MAP = {
    "optimal": "optimal", "optimum": "optimal", "opt": "optimal", "optimum_found": "optimal",
    "feasible": "feasible", "sat": "feasible", "satisfiable": "feasible", "suboptimal": "feasible",
    "timeout": "timeout", "unknown": "timeout", "time_limit": "timeout", "limit": "timeout",
    "infeasible": "infeasible", "unsat": "infeasible", "unsatisfiable": "infeasible",
    "window-optimal": "feasible", "window_optimal": "feasible", "unresolved": "timeout", "no-repair": "timeout",
    "optimal-restricted": "feasible", "optimal_restricted": "feasible", "restricted-optimal": "feasible",
    "memout": "memout", "memory": "memout", "error": "error", "crash": "error", "invalid": "error",
}

EXACT_OURS = ["CG", "CG-raw", "CG-W", "CG-pure", "SEQ", "RC2", "FM", "LSU", "CPD",
              "MIP-H", "MIP-S", "MIP-G"]  # exact on the model of Section 3
IPW = ["IP-W-full", "IP-W-abs", "IP-W-f2l", "IP-W-f2e"]
IPW_NAMES = {"IP-W-full": "complete horizon", "IP-W-abs": "absent days only",
             "IP-W-f2l": "first to last absence", "IP-W-f2e": "first absence to end"}
RQ1_ORDER = ["CG", "CG-raw", "CG-W", "SEQ", "RC2", "FM", "LSU", "CPD", "IP-W", "IP-MP", "FAIR", "VND", "LNS", "GRD",
             "REOPT"]
ABLATIONS = [("CG", "CG"), ("CG-W", "CG-W (window stratification)"), ("CG-noloc", "without locality prior"),
             ("CG-nodisj", "without disjoint conflicts"), ("CG-nogreedy", "without greedy hitting sets"),
             ("CG-noinc", "without incremental oracle"), ("CG-nowarm", "without warm start"),
             ("CG-pure", "without optimisation oracle (CG-pure)")]
# rows of Table rq1 (CG-W, SEQ and the ablations have their own tables)
RQ1_TABLE = ["CG", "CG-raw", "RC2", "FM", "LSU", "CPD", "IP-W", "IP-MP", "FAIR", "VND", "LNS", "GRD", "REOPT"]
FAMILIES = ["A", "B", "C", "D"]
CURTOIS_DAYS = {**{i: 14 for i in range(1, 4)}, **{i: 28 for i in range(4, 14)}, 14: 42, 15: 42, 16: 56, 17: 56,
                18: 84, 19: 84, 20: 182, 21: 182, 22: 364, 23: 364, 24: 364}  # patch 21, horizon in days
EXCLUDED_NOTE = {"D": (24, 288)}  # patch 18: base instances and scenarios before instance 24 is left out
FAMILY_SOURCE = {"A": "INRC-II \\citep{ceschia2019}", "B": "\\citet{wickert2019}", "C": "\\citet{moz2004,moz2007}",
                 "D": "\\citet{burke2014}"}
HEURISTICS = {"VND", "VND-G", "LNS", "GRD", "REOPT"}
# comparison with current practice without constraint programming (RQ2)
MIP_NAMES = {"G": "Gurobi", "H": "HiGHS", "S": "SCIP"}
LIT_MODELS = ["IP-W-full", "IP-W-abs", "IP-W-f2l", "IP-W-f2e", "IP-MP", "FAIR"]
PRACTICE = [("GRD", "Greedy heuristic (GRD)"), ("VND-G", "VND without solver"),
            ("MIP-G", "Integer program, Gurobi"), ("MIP-H", "Integer program, HiGHS"),
            ("MIP-S", "Integer program, SCIP"), ("IP-W", "IP-W"), ("IP-MP", "IP-MP"), ("FAIR", "FAIR"),
            ("CG", "CG (proposed)")]
QCOLS = ["q1_s", "q2_s", "q3_s", "q4_s"]
BOOT = 5000  # bootstrap resamples, as stated in Section 6


RUNS_KEYS = ["family", "dataset", "instance", "scenario", "disruption", "severity", "k", "L", "nurses", "days",
             "method", "status", "cost", "changes", "targets_given_up", "time_first", "time_best", "time_total", "lb",
             "valid", "iterations", "oracle_calls", "n_mus", "cores_minimal_share", "mus1_size", "forced",
             "discretionary", "forced_by_cores", "time_forced_exact", "time_forced_cores", "cost_wickert",
             "alt_costs", "reason_groups", "q1_s", "q2_s", "q3_s", "q4_s", "lb_mus", "cert_mus", "time_cert",
             "time_mus1", "n_nonminimal", "lb_cp", "time_cp", "cert"]
EXPL_KEYS = ["family", "instance", "scenario", "disruption", "k", "L", "query", "algo", "status", "size",
             "locality_days", "time", "oracle_calls", "n_mus", "valid", "minimal", "cached", "cost_with_alpha",
             "reason_groups"]
PUB_KEYS = ["group", "instance", "published", "source", "objective"]
TRACE_KEYS = ["family", "instance", "scenario", "method", "t", "ub", "lb"]


def _canon(df: pd.DataFrame, wanted: list[str]) -> pd.DataFrame:
    """Rename columns to their canonical names using ALIASES (case-insensitive).
    A column whose name is already one of the wanted canonical names is never renamed."""
    df = df.rename(columns={c: c.strip() for c in df.columns})
    lower = {c.lower(): c for c in df.columns}
    protected = {c for c in df.columns if c in wanted}
    ren = {}
    for canon in wanted:
        if canon in df.columns or canon in ren.values():
            continue
        for alias in ALIASES.get(canon, [canon]):
            col = lower.get(alias.lower())
            if col is not None and col not in protected and col not in ren:
                ren[col] = canon
                break
    return df.rename(columns=ren)


def _tag(m: str) -> str:
    """Letters-only name for LaTeX macros; '+' becomes 'Plus' so that CG-pure+ differs from CG-pure."""
    return re.sub(r"[^A-Za-z]", "", str(m).replace("+", "Plus"))


def _norm_method(m: str) -> str:
    s = str(m).strip()
    key = re.sub(r"[\s_]+", "-", s).upper()
    table = {"CG": "CG", "CG-RAW": "CG-raw", "CG-NOMUS": "CG-raw", "CGRAW": "CG-raw", "RC2": "RC2",
             "FM": "FM", "FU-MALIK": "FM", "FUMALIK": "FM", "LSU": "LSU", "LINEAR": "LSU", "CPD": "CPD",
             "CP-SAT": "CPD", "CPSAT": "CPD", "IP-MP": "IP-MP", "MOZ": "IP-MP", "FAIR": "FAIR",
             "VND": "VND", "LNS": "LNS", "GRD": "GRD", "GREEDY": "GRD", "REOPT": "REOPT",
             "IP-W-FULL": "IP-W-full", "IP-W-ABS": "IP-W-abs", "IP-W-F2L": "IP-W-f2l", "IP-W-F2E": "IP-W-f2e",
             "CG-MUS1": "CG-MUS1", "MUSX": "MUSX", "QX": "QX", "QUICKXPLAIN": "QX", "OPTUX": "OPTUX",
             "MARCO": "MARCO", "LBX": "LBX", "CG-W": "CG-W", "CGW": "CG-W", "SEQ": "SEQ",
             "CPS-CORE": "CPS-core", "SAT-CORE": "SAT-core", "CG-NOLOC": "CG-noloc", "CG-NODISJ": "CG-nodisj",
             "CG-NOGREEDY": "CG-nogreedy", "CG-NOINC": "CG-noinc", "CG-NOWARM": "CG-nowarm", "CG-NOWIN": "CG-nowin",
             "CG-PURE": "CG-pure", "CG-IHS": "CG-pure", "IHS": "CG-pure", "CGPURE": "CG-pure",
             "CG-PURE+": "CG-pure+", "CG-PURE-PLUS": "CG-pure+", "CG-PUREPLUS": "CG-pure+", "CGPURE+": "CG-pure+",
             "B1": "GRD", "B2": "REOPT", "B3": "CPD", "B4": "LNS", "CG-MUS": "CG-MUS1", "DEL": "DEL",
             "IIS-GUROBI": "IIS-G"}
    table.update({
        "MIP-H": "MIP-H", "MIP-HIGHS": "MIP-H", "HIGHS": "MIP-H", "MIP": "MIP-H",
        "MIP-S": "MIP-S", "MIP-SCIP": "MIP-S", "SCIP": "MIP-S",
        "MIP-G": "MIP-G", "MIP-GUROBI": "MIP-G", "GUROBI": "MIP-G",
        "MIP-SEQ": "MIP-SEQ-H", "MIPSEQ": "MIP-SEQ-H", "MIP-SEQ-H": "MIP-SEQ-H", "MIP-SEQ-HIGHS": "MIP-SEQ-H",
        "MIP-SEQ-S": "MIP-SEQ-S", "MIP-SEQ-SCIP": "MIP-SEQ-S", "MIP-SEQ-G": "MIP-SEQ-G",
        "MIP-SEQ-GUROBI": "MIP-SEQ-G",
        "IIS-H": "IIS-H", "IIS-HIGHS": "IIS-H", "IIS-DEL": "IIS-H", "IIS-DELETION": "IIS-H", "IIS-MIP": "IIS-H",
        "IIS-S": "IIS-S", "IIS-SCIP": "IIS-S", "IIS-G": "IIS-G",
        "VND-G": "VND-G", "VND-GRD": "VND-G", "VND-GREEDY": "VND-G", "VND0": "VND-G", "VND-FREE": "VND-G",
        "VND-NOSOLVER": "VND-G", "VND-NS": "VND-G",
        "CG-U": "CG-U", "CG-UNIT": "CG-U", "MIP-H-U": "MIP-H-U", "MIP-U": "MIP-H-U", "MIP-UNIT": "MIP-H-U",
        # codes of the Station (2026-12-11): the literature models solved by HiGHS
        "MIP-ABS": "IP-W-abs-H", "MIP-F2L": "IP-W-f2l-H", "MIP-F2E": "IP-W-f2e-H", "MIP-FULL": "IP-W-full-H",
        "MIP-MP": "IP-MP-H", "MIP-FAIR": "FAIR-H"})
    m_ = re.fullmatch(r"(IP-W-(?:FULL|ABS|F2L|F2E)|IP-MP|FAIR|REOPT)-(H|HIGHS|S|SCIP|G|GUROBI|CP|CPSAT|CP-SAT)", key)
    if m_:
        base = table.get(m_.group(1), m_.group(1))
        solv = {"H": "H", "HIGHS": "H", "S": "S", "SCIP": "S", "G": "G", "GUROBI": "G"}.get(m_.group(2), "CP")
        return f"{base}-{solv}"
    return table.get(key, s)


BOOL_MAP = {"true": 1.0, "false": 0.0, "1": 1.0, "0": 0.0, "yes": 1.0, "no": 0.0}


def _boolish(col: pd.Series) -> pd.Series:
    if col.dtype == bool:
        return col.astype(float)
    return col.map(lambda v: BOOL_MAP.get(str(v).strip().lower(), np.nan) if pd.notna(v) else np.nan) \
        if col.dtype == object else pd.to_numeric(col, errors="coerce")


def _native_family(df: pd.DataFrame) -> pd.DataFrame:
    """Station codes such as A-inrc2-w4 or A-req-shift: family letter, horizon and disruption kind."""
    if "family" not in df:
        return df
    fam = df["family"].astype(str).str.strip()
    native = fam.str.match(r"^[A-Ea-e][-_]")
    if not native.any():
        return df
    rest = fam.str[2:].str.lower()
    if "disruption" not in df:
        df["disruption"] = "absence"
    kinds = rest.map(lambda r: r if any(t in r for t in ("req", "dem", "rule", "night", "cons", "tight")) else "")
    df.loc[native & (kinds != ""), "disruption"] = kinds[native & (kinds != "")]
    weeks = rest.str.extract(r"w(\d+)")[0]
    if "days" not in df:
        df["days"] = np.nan
    df.loc[native & weeks.notna(), "days"] = pd.to_numeric(weeks[native & weeks.notna()]) * 7
    df.loc[native, "family"] = fam[native].str[0].str.upper()
    return df


# patch 19: every method has 60 s per scenario; a repair or a proof that arrives after the limit (one second of
# tolerance for process overhead) counts as not found, as for the explanation algorithms. The limit is given to
# each solver call, but model construction and the first core of CG are not interrupted, so a few runs end
# later, mostly on the largest Family D instances. Pipelines (SEQ, MIP-SEQ) give each question its own budget
# and are left as they are.
LIMIT_S, LIMIT_TOL = 60.0, 1.0
PIPELINES = {"SEQ", "MIP-SEQ"}
LATE_COUNTS: dict = {}

# patch 22 (22 December 2026): the clocks of the timing run did not all start at the same point. The integer
# programs, the heuristics and the pipelines were timed with the construction of their model, whereas CG and the
# other SAT-based methods were timed once their encoding was loaded, and CP-SAT alone once its model was built.
# revision/build_times.csv (code/revision_build.py, same machine, nothing else running) holds the two missing
# construction times of every scenario of the timing run, and they are added here, so that every time of the
# report runs from the scenario to the answer. The answer to a why-not question is its reason: the time of the
# integer programming pipeline is read without the price of the proposal, as that of CG.
BUILD_FILE = "build_times.csv"
BUILD_COLS = ["time_first", "time_best", "time_total", "time_cert", "time_mus1", "time_cp", "q1_s", "q2_s", "q3_s"]
SAT_ALGOS = {"CG-MUS1", "DEL", "QX", "MUSX", "OPTUX", "MARCO", "LBX", "SAT-core"}
_BUILD: dict = {}


def build_times(folder: Path) -> pd.DataFrame | None:
    """Construction times of the timing run whose results are in folder, indexed by scenario, or None."""
    f = folder.parent / "revision" / BUILD_FILE
    if folder.name != "timing" or not f.exists():
        return None
    if f not in _BUILD:
        b = pd.read_csv(f)
        for c in ("t_sat", "t_cp", "ip_whynot_reason", "ip_whynot_total", "cg_whynot_price"):
            b[c] = pd.to_numeric(b[c], errors="coerce")
        b = b.drop_duplicates("scenario")       # one scenario of Family A was drawn twice for the timing run
        _BUILD[f] = b.set_index(b["scenario"].astype(str))
    return _BUILD[f]


def _built_with(m: str) -> str | None:
    """Construction time to add to the clock of a method: that of the SAT encoding, of the CP-SAT model, or none."""
    if m in ("RC2", "FM", "LSU") or m == "CG" or m.startswith("CG-"):
        return "t_sat"
    if m in ("CPD", "REOPT") or m.endswith("-CP"):
        return "t_cp"
    return None


def _add_build(df: pd.DataFrame, folder: Path) -> pd.DataFrame:
    b = build_times(folder)
    for c in ("time_opt", "time_best"):
        df[c + "_clock"] = df[c]            # as measured by the method, for the comparison with the full campaign
    if b is None:
        return df
    kind = df["method"].astype(str).map(_built_with)
    sc = df["scenario"].astype(str)
    add = pd.Series(0.0, index=df.index)
    for k in ("t_sat", "t_cp"):
        add = add.where(kind != k, sc.map(b[k]))
    missing = add.isna() & kind.notna()
    if missing.any():
        print(f"warning: {int(missing.sum())} rows of the timing run without a construction time")
    add = add.fillna(0.0)
    for c in BUILD_COLS + ["time_opt"]:
        if c in df:
            df[c] = df[c] + add
    seq = df["method"].astype(str).str.startswith("MIP-SEQ")
    if "q4_s" in df:
        df.loc[seq, "q4_s"] = sc[seq].map(b["ip_whynot_reason"]).where(df.loc[seq, "q4_s"].notna())
    return df


def _apply_limit(df: pd.DataFrame, path: Path) -> pd.DataFrame:
    lim = LIMIT_S + LIMIT_TOL
    pipe = df["method"].astype(str).str.replace(r"-(H|S|G)$", "", regex=True).isin(PIPELINES)
    rep = df["status"].isin(["optimal", "feasible"])
    # a repair counts when the first one arrives within the limit (a local search checks its clock between
    # moves and may end its last move a little later)
    t_rep = df["time_first"].fillna(df["time_best"]) if "time_first" in df else df["time_best"]
    late_rep = ~pipe & rep & (t_rep > lim)
    late_proof = ~pipe & df["status"].eq("optimal") & (df["time_opt"] > lim) & ~late_rep
    n_rep = (~pipe & rep).groupby(df["method"]).sum()
    cnt = (late_rep | late_proof).groupby(df["method"]).sum()
    LATE_COUNTS[str(path)] = dict(late=cnt[cnt > 0].astype(int).to_dict(), n=n_rep.astype(int).to_dict(),
                                  late_rep=int(late_rep.sum()), late_proof=int(late_proof.sum()))
    df.loc[late_proof, "status"] = "feasible"
    df.loc[late_rep, "status"] = "timeout"
    df.loc[late_rep, "has_repair"] = False
    return df


def _build_expl(expl: pd.DataFrame | None, folder: Path) -> pd.DataFrame | None:
    """Same correction for the explanation algorithms (query P): those that work on the SAT encoding or on the
    CP-SAT model were timed once it was built, the irreducible infeasible subsystems with their construction."""
    b = build_times(folder)
    if b is None or expl is None or not {"algo", "time", "scenario"} <= set(expl.columns):
        return expl
    expl = expl.copy()
    algo, sc = expl["algo"].map(_norm_method), expl["scenario"].astype(str)
    t = pd.to_numeric(expl["time"], errors="coerce")
    t = t + sc.map(b["t_sat"]).where(algo.isin(SAT_ALGOS), 0.0).fillna(0.0)
    expl["time"] = t + sc.map(b["t_cp"]).where(algo.eq("CPS-core"), 0.0).fillna(0.0)
    return expl


def _build_trace(trace: pd.DataFrame | None, folder: Path) -> pd.DataFrame | None:
    b = build_times(folder)
    if b is None or trace is None or not {"t", "method", "scenario"} <= set(trace.columns):
        return trace
    trace = trace.copy()
    kind, sc = trace["method"].map(_norm_method).map(_built_with), trace["scenario"].astype(str)
    t = pd.to_numeric(trace["t"], errors="coerce")
    for k in ("t_sat", "t_cp"):
        t = t + sc.map(b[k]).where(kind.eq(k), 0.0).fillna(0.0)
    trace["t"] = t
    return trace


def load_runs(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df = _canon(df, RUNS_KEYS)
    df = _native_family(df)
    if "cert_mus" not in df and "cert" in df:
        df["cert_mus"] = np.where(df["cert"].isna(), np.nan, (df["cert"].astype(str).str.lower() == "cores") * 1.0)
    if "valid" in df:
        df["valid"] = _boolish(df["valid"])
    if "method" not in df or "status" not in df:
        raise SystemExit(f"{path}: needs at least the columns method and status")
    df["method"] = df["method"].map(_norm_method)
    df = df[df["method"] != "CG-pure+"].copy()  # internal trial, not reported in the paper
    df = df[~df["method"].astype(str).str.startswith("ERROR")].copy()  # trace of a failed task, not a method
    df["status"] = df["status"].astype(str).str.strip().str.lower().map(lambda s: STATUS_MAP.get(s, "error"))
    for col, default in [("family", "A"), ("disruption", "absence"), ("valid", 1)]:
        if col not in df:
            df[col] = default
    df["family"] = df["family"].astype(str).str.strip().str.upper()
    df["disruption"] = df["disruption"].astype(str).str.strip().str.lower()
    if "instance" not in df:
        df["instance"] = df.get("dataset", "inst")
    if "scenario" not in df:
        df["scenario"] = np.arange(len(df))
    df["skey"] = df["family"].astype(str) + "|" + df["instance"].astype(str) + "|" + df["scenario"].astype(str) \
        + "|" + df["disruption"].astype(str)
    num = ["cost", "changes", "targets_given_up", "time_first", "time_best", "time_total", "lb", "valid",
           "reason_groups", "q1_s", "q2_s", "q3_s", "q4_s", "lb_mus", "cert_mus", "time_cert", "time_mus1",
           "n_nonminimal", "lb_cp", "time_cp",
           "iterations", "oracle_calls", "n_mus", "cores_minimal_share", "mus1_size", "forced", "discretionary",
           "forced_by_cores", "time_forced_exact", "time_forced_cores", "cost_wickert", "k", "L", "nurses", "days"]
    for c in num:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "time_best" not in df:
        df["time_best"] = df.get("time_total", np.nan)
    if "time_total" not in df:
        df["time_total"] = df["time_best"]
    # methods that only report a total time: use it as the time to their best repair
    df["time_best"] = df["time_best"].fillna(df["time_total"])
    df["time_total"] = df["time_total"].fillna(df["time_best"])
    # time to the proven optimum: CG and its variants keep working after the proof (grace period of the
    # conflict search, forced-change tests), so their total time is not their time to optimality
    cg_like = df["method"].astype(str).str.startswith("CG")
    if "time_cert" in df and df["time_cert"].notna().any():
        df["time_opt"] = df["time_cert"].where(df["time_cert"].notna(), df["time_total"])
    else:
        df["time_opt"] = np.where(cg_like, df["time_best"], df["time_total"])
        if cg_like.any():
            print("warning: no time_cert column; for CG and its variants the time to the best repair stands in "
                  "for the time to the proven optimum")
    # patch 21: the exports give days = 28 (a default) on every row of Family D; the horizons of the instances of
    # Burke and Curtois are restored here (checked on the instance files and in revision/peak_memory.csv)
    if "days" in df and (df["family"] == "D").any():
        number = pd.to_numeric(df["scenario"].astype(str).str.extract(r"Instance(\d+)_")[0], errors="coerce")
        horizon = number.map(CURTOIS_DAYS)
        df["days"] = df["days"].where((df["family"] != "D") | horizon.isna(), horizon)
    # patch 23: PySAT's LSU accepts unweighted soft clauses only, so its runs minimise the number of elements given
    # up instead of the weighted cost. They stay in runs.csv and are left out of every table, figure and macro.
    df = df[df["method"].astype(str) != "LSU"].copy()
    # a repair exists when the method returned one that the checker accepts
    df["has_repair"] = df["status"].isin(["optimal", "feasible"]) & df["cost"].notna() & (df["valid"].fillna(1) > 0)
    df["invalid_repair"] = df["status"].isin(["optimal", "feasible"]) & (df["valid"].fillna(1) <= 0)
    df = _apply_limit(df, path)             # on the clock of the method, as in the full campaign
    df = _add_build(df, path.parent)        # then every time of the timing run includes the construction of the model
    dup = df.duplicated(["skey", "method"], keep=False)
    if dup.any():
        print(f"warning: {int(dup.sum())} duplicated (scenario, method) rows; keeping the last one")
        df = df.drop_duplicates(["skey", "method"], keep="last")
    return df


def disruption_kind(dis: str, sev: str = "") -> str:
    """Map the free-text disruption code of the campaign to the rows of Table rq8."""
    d, v = str(dis).strip().lower(), str(sev).strip().lower()
    if d.startswith("abs"):
        return "absence"
    if d.startswith("dem"):
        return "demand"
    if "req" in d or "pref" in d:
        txt = d + " " + v
        if "weekend" in txt or "we-off" in txt or "weoff" in txt:
            return "weekend"
        if "shift" in txt:
            return "shift"
        return "dayoff"
    if "weekend" in d:
        return "weekend"
    if "shift" in d:
        return "shift"
    if "day" in d and "off" in d:
        return "dayoff"
    if "night" in d or "night" in v:
        return "nights"
    if "rule" in d or "tight" in d or "cmax" in d or "cons" in d:
        return "rule"
    return d


def load_optional(path: Path, wanted: list[str]) -> pd.DataFrame | None:
    if not path.exists():
        return None
    df = _canon(pd.read_csv(path), wanted)
    df = _native_family(df)
    for c in ("valid", "minimal", "cached"):
        if c in df:
            df[c] = _boolish(df[c])
    if "family" in df:
        df["family"] = df["family"].astype(str).str.strip().str.upper()
    if "disruption" in df:
        df["disruption"] = df["disruption"].astype(str).str.strip().str.lower()
    else:
        df["disruption"] = "absence"
    return df


# --------------------------------------------------------------------------------------
# Derived quantities
# --------------------------------------------------------------------------------------
def add_best_known(df: pd.DataFrame) -> pd.DataFrame:
    """Best known cost per scenario (all valid repairs) and whether it is proven optimal."""
    best = df[df["has_repair"]].groupby("skey")["cost"].min().rename("best")
    proved = df[(df["method"].isin(EXACT_OURS)) & (df["status"] == "optimal")].groupby("skey").size() > 0
    df = df.join(best, on="skey")
    df["best_proved"] = df["skey"].map(proved).fillna(False).astype(bool)
    df["gap"] = np.where(df["has_repair"], 100.0 * (df["cost"] - df["best"]) / np.maximum(df["best"], 1.0), np.nan)
    return df


def prefer_mip(df: pd.DataFrame) -> tuple[pd.DataFrame, str | None]:
    """IP-W, IP-MP and FAIR are integer programs. When the campaign also solved them with a MIP solver
    (method names with the suffix -G, -H or -S), that version takes the plain name, as in the original papers,
    and the CP-SAT version is kept as <name>-CP. Returns the solver letter used, or None."""
    present = set(df["method"])
    solv = next((x for x in ["G", "H", "S"] if any(f"{b}-{x}" in present for b in LIT_MODELS)), None)
    if solv is None:
        return df, None
    # the complete-horizon strategy of IP-W with our weights is the model of Section 3 itself (MIP-<solver>)
    if f"IP-W-full-{solv}" not in present and f"MIP-{solv}" in present:
        extra = df[df["method"] == f"MIP-{solv}"].copy()
        extra["method"] = f"IP-W-full-{solv}"
        df = pd.concat([df, extra], ignore_index=True)
        present.add(f"IP-W-full-{solv}")
    ren = {}
    for b in LIT_MODELS:
        if f"{b}-{solv}" in present:
            if b in present:
                ren[b] = f"{b}-CP"
            ren[f"{b}-{solv}"] = b
    df = df.copy()
    df["method"] = df["method"].map(lambda m: ren.get(m, m))
    return df, solv


IPW_CHOICE: dict = {"best": None}      # strategy chosen on the full campaign, imposed on the timing run


def pick_ipw(df: pd.DataFrame) -> tuple[pd.DataFrame, str | None]:
    """Collapse the four IP-W strategies into one row per scenario: the best strategy on mean gap."""
    sub = df[df["method"].isin(IPW)]
    if sub.empty:
        return df, None
    score = sub.groupby("method").apply(lambda g: (g["gap"].fillna(1e6)).mean(), include_groups=False)
    best = IPW_CHOICE["best"] if IPW_CHOICE["best"] in score.index else score.idxmin()
    rows = sub[sub["method"] == best].copy()
    rows["method"] = "IP-W"
    return pd.concat([df[~df["method"].isin(IPW)], rows], ignore_index=True), best


# --------------------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------------------
def fmt_num(x: float, nd: int = 1) -> str:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return "--"
    return f"{x:,.{nd}f}".replace(",", "\\,")


class TimeStr(str):
    """A table cell or macro value that is a time. With --timing, such values come from the timing run."""


def fmt_time(x: float) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return TimeStr("--")
    if x < 0.01:
        return TimeStr("$<$0.01")
    if x < 10:
        return TimeStr(f"{x:.2f}")
    if x < 100:
        return TimeStr(f"{x:.1f}")
    return TimeStr(f"{x:,.0f}".replace(",", "\\,"))


def fmt_med_iqr(s: pd.Series, nd: int = 0) -> str:
    s = s.dropna()
    if s.empty:
        return "--"
    q1, med, q3 = np.percentile(s, [25, 50, 75])
    return f"{med:.{nd}f} [{q1:.{nd}f}, {q3:.{nd}f}]"


def bold_best(cells: list[str], values: list[float], better: str) -> list[str]:
    vals = [v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    if len(vals) < 2:
        return cells
    target = min(vals) if better == "min" else max(vals)
    return [f"\\textbf{{{c}}}" if (v is not None and not (isinstance(v, float) and math.isnan(v))
                                   and abs(v - target) <= 1e-9) else c for c, v in zip(cells, values)]


_CAPTURE: dict | None = None  # when a dict, write_table records the table instead of writing it


LONG_TABLES = {"supp_stats.tex": "\\scriptsize"}


def write_table(path: Path, caption: str, label: str, colspec: str, header: list[str], rows: list[list[str]],
                notes: str | None = None, midrules: set[int] | None = None, size: str = "\\small") -> None:
    if _CAPTURE is not None:
        _CAPTURE[path.name] = dict(path=path, caption=caption, label=label, colspec=colspec, header=list(header),
                                   rows=[list(r) for r in rows], notes=notes,
                                   midrules=set(midrules) if midrules else None)
        return
    if path.name in LONG_TABLES:       # taller than a page: breaks across pages
        lines = ["{" + LONG_TABLES[path.name], f"\\begin{{longtable}}{{{colspec}}}",
                 f"\\caption{{{caption}}}\\label{{{label}}}\\\\", "\\toprule", " & ".join(header) + " \\\\",
                 "\\midrule", "\\endhead"]
        for i, r in enumerate(rows):
            if i and r[0] != rows[i - 1][0]:
                lines.append("\\midrule")
            lines.append(" & ".join(r) + " \\\\")
        lines += ["\\bottomrule", "\\end{longtable}", "}"]
        path.write_text("\n".join(_lt_heads(lines)) + "\n", encoding="utf-8")
        return
    lines = ["\\begin{table}[t]", "\\centering", f"\\caption{{{caption}}}", f"\\label{{{label}}}", size,
             "\\begin{adjustbox}{max width=\\linewidth}", f"\\begin{{tabular}}{{{colspec}}}", "\\toprule",
             " & ".join(header) + " \\\\", "\\midrule"]
    for i, r in enumerate(rows):
        if midrules and i in midrules:
            lines.append("\\midrule")
        lines.append(" & ".join(r) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}", "\\end{adjustbox}"]
    if notes:
        lines.append(f"\\par\\smallskip\\parbox{{\\linewidth}}{{\\footnotesize {notes}}}")
    lines.append("\\end{table}")
    path.write_text("\n".join(_lt_heads(lines)) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------------------
# Figure style. Pure colours only (every RGB channel is 0 or 255) and one colour per technology in the whole
# paper and its supplement: red for the proposed method CG and its variants, blue for integer programming,
# green for CP-SAT, magenta for the neighbourhood search, cyan for the local search, yellow for the greedy
# heuristic, black for the maximum satisfiability solvers and the published conflict algorithms. Markers, line
# styles and hatches tell the members of a technology apart, so that no figure relies on colour alone.
# --------------------------------------------------------------------------------------
PURE = {"red": "#ff0000", "blue": "#0000ff", "green": "#00ff00", "magenta": "#ff00ff", "cyan": "#00ffff",
        "yellow": "#ffff00", "black": "#000000", "white": "#ffffff"}
INK = INK2 = GRID = AXIS = PURE["black"]
PROPOSED = "CG (proposed)"
# method -> (colour, marker, linestyle)
STYLE = {
    "CG": ("red", "o", "-"), "CG-raw": ("red", "P", "--"), "CG-W": ("red", "X", "-."), "CG-pure": ("red", "d", ":"),
    "CG-MUS1": ("red", "o", "-"),
    "IP-W": ("blue", "^", "-"), "IP-MP": ("blue", "v", "--"), "FAIR": ("blue", "h", "-."),
    "MIP-H": ("blue", "^", "-"), "MIP-S": ("blue", "v", "--"), "MIP-G": ("blue", "<", ":"),
    "MIP-SEQ-H": ("blue", "^", "-"), "MIP-SEQ-S": ("blue", "v", "--"), "MIP-SEQ-G": ("blue", "<", ":"),
    "IIS-H": ("blue", "^", "-"), "IIS-S": ("blue", "v", "--"), "IIS-G": ("blue", "<", ":"),
    "CPD": ("green", "D", "-"), "REOPT": ("green", "*", "--"), "SEQ": ("green", "d", "-."),
    "CPS-core": ("green", "D", "-"),
    "LNS": ("magenta", "P", "-"), "VND": ("cyan", "v", "-"), "VND-G": ("cyan", "v", "-"), "GRD": ("yellow", "X", "-"),
    "RC2": ("black", "s", "-"), "FM": ("black", "X", "--"), "LSU": ("black", "*", ":"),
    "OPTUX": ("black", "s", "-"), "MUSX": ("black", "D", "--"), "QX": ("black", "^", "-."),
    "MARCO": ("black", "v", ":"), "LBX": ("black", "*", "-"), "SAT-core": ("black", "P", ":"),
}
LIGHT = {PURE["green"], PURE["cyan"], PURE["yellow"]}   # drawn with a thin black casing on a white page
FIG_W = 5.4  # inches, the text width of elsarticle preprint (390 pt)


def setup_style() -> None:
    logging.getLogger("matplotlib").setLevel(logging.ERROR)   # harmless messages about the date of cmr10.ttf
    plt.rcParams.update({
        "font.family": "cmr10", "mathtext.fontset": "cm", "axes.formatter.use_mathtext": True,
        "axes.unicode_minus": False, "font.size": 8.5, "axes.titlesize": 8.5, "axes.labelsize": 8.5,
        "xtick.labelsize": 8, "ytick.labelsize": 8, "legend.fontsize": 8, "axes.edgecolor": AXIS,
        "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.25, "grid.linestyle": (0, (1, 5)),
        "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.6,
        "xtick.major.width": 0.6, "ytick.major.width": 0.6, "xtick.minor.width": 0.4, "ytick.minor.width": 0.4,
        "xtick.major.size": 3, "ytick.major.size": 3, "xtick.minor.size": 1.5, "ytick.minor.size": 1.5,
        "lines.linewidth": 1.6, "lines.solid_capstyle": "round", "lines.solid_joinstyle": "round",
        "lines.markersize": 5, "hatch.linewidth": 0.6, "hatch.color": INK, "legend.frameon": False,
        "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
    })


def style_of(method: str) -> dict:
    colour, marker, ls = STYLE.get(method, ("black", "o", ":"))
    return dict(color=PURE[colour], marker=marker, linestyle=ls, markeredgecolor=INK, markeredgewidth=0.6)


def casing(colour: str, width: float = 1.6) -> list:
    """Path effects of a line: a light pure colour gets a black casing so that it stays visible on white."""
    if colour not in LIGHT:
        return [patheffects.Normal()]
    return [patheffects.Stroke(linewidth=width + 1.0, foreground=INK), patheffects.Normal()]


def shown_name(method: str) -> str:
    """Name on the figures. The proposed method is always marked as such."""
    return PROPOSED if method == "CG" else method


def legend_handles(methods: list[str]) -> list:
    """Legend entries that show both identity channels of a method: colour and line style, and marker."""
    out = []
    for m in methods:
        st = style_of(m)
        out.append(Line2D([], [], color=st["color"], linestyle=st["linestyle"], marker=st["marker"],
                          markeredgecolor=INK, markeredgewidth=0.6, markersize=5, linewidth=1.6,
                          path_effects=casing(st["color"]), label=shown_name(m)))
    return out


def stamp(fig, label: str | None) -> None:
    if label:
        fig.text(0.5, 0.5, label, ha="center", va="center", fontsize=28, color=PURE["red"],
                 rotation=25, transform=fig.transFigure)


# --------------------------------------------------------------------------------------
# Performance profiles (Dolan and More, 2002)
# --------------------------------------------------------------------------------------
def perf_profile(ax, table: pd.DataFrame, methods: list[str], xlabel: str, tau_max: float) -> None:
    """table: index = scenario, columns = methods, values = performance measure (inf = failure)."""
    best = table[methods].min(axis=1)
    keep = np.isfinite(best) & (best > 0)
    ratios = table.loc[keep, methods].div(best[keep], axis=0)
    taus = np.logspace(0, math.log10(tau_max), 400)
    n = len(ratios)
    for m in methods:
        r = ratios[m].to_numpy()
        rho = [(r <= t).sum() / n for t in taus] if n else [0] * len(taus)
        st = style_of(m)
        ax.plot(taus, rho, color=st["color"], linestyle=st["linestyle"], label=m, linewidth=1.6,
                path_effects=casing(st["color"]))
        # sparse markers as a second identity channel (print, colour vision deficiency)
        idx = np.linspace(0, len(taus) - 1, 7).astype(int)
        ax.plot(taus[idx], np.array(rho)[idx], linestyle="none", marker=st["marker"], color=st["color"],
                markeredgecolor=INK, markeredgewidth=0.6, markersize=4.5)
    ax.set_xscale("log")
    ax.set_xlim(1, tau_max)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("share of scenarios")


def _full_coverage(d: pd.DataFrame, methods: list[str], share: float = 0.95) -> list[str]:
    """Keep the methods run on at least `share` of the scenarios of CG (the profiles compare complete rows)."""
    ref = d[d["method"] == "CG"]["skey"].nunique() or d["skey"].nunique()
    return [m for m in methods if d[d["method"] == m]["skey"].nunique() >= share * ref]


def fig_profiles(df: pd.DataFrame, out: Path, label: str | None, tdf: pd.DataFrame | None = None) -> list[str]:
    df = df[df["disruption"] == "absence"]  # the other disruptions are run by CG only (RQ8)
    notes = []
    # the scenarios that no roster can satisfy leave every comparison of repairs
    infeasible = set(df[df["method"].isin(["CG", "CPD", "MIP-H", "MIP-S"]) & (df["status"] == "infeasible")]["skey"])
    df = df[~df["skey"].isin(infeasible)]
    src_t = df if tdf is None else tdf[(tdf["disruption"] == "absence") & ~tdf["skey"].isin(infeasible)]
    piv_t = src_t[src_t["method"].isin(EXACT_OURS + ["IP-W", "IP-MP"])].copy()
    piv_t["perf"] = np.where(piv_t["status"] == "optimal", piv_t["time_opt"].clip(lower=0.01), np.inf)
    t_methods = [m for m in ["CG", "RC2", "CPD", "IP-W", "IP-MP", "CG-raw", "FM", "LSU"] if m in set(piv_t["method"])]
    t_methods = _full_coverage(piv_t, t_methods)
    tab_t = piv_t.pivot_table(index="skey", columns="method", values="perf", aggfunc="first").reindex(
        columns=t_methods).dropna(how="any")
    piv_c = df.copy()
    piv_c["perf"] = np.where(piv_c["has_repair"], piv_c["cost"] + 1.0, np.inf)
    c_methods = [m for m in ["CG", "RC2", "CPD", "IP-W", "VND", "LNS", "GRD", "REOPT"] if m in set(piv_c["method"])]
    c_methods = _full_coverage(piv_c, c_methods)
    tab_c = piv_c.pivot_table(index="skey", columns="method", values="perf", aggfunc="first").reindex(
        columns=c_methods).dropna(how="any")
    fig, axes = plt.subplots(1, 2, figsize=(FIG_W, 2.9), constrained_layout=True)
    if t_methods:
        perf_profile(axes[0], tab_t, t_methods, r"time ratio $\tau$ (proved optimal)", 1e3)
        axes[0].set_title("(a) time to proven optimum", loc="left", color=INK)
    if c_methods:
        perf_profile(axes[1], tab_c, c_methods, r"cost ratio $\tau$ (cost + 1)", 1e2)
        axes[1].set_title("(b) cost of the returned repair", loc="left", color=INK)
    both = t_methods + [m for m in c_methods if m not in t_methods]
    if both:
        fig.legend(handles=legend_handles(both), loc="outside lower center", ncol=5, handlelength=2.6,
                   columnspacing=1.2, frameon=False)
    stamp(fig, label)
    fig.savefig(out / "profiles.pdf")
    plt.close(fig)
    notes.append(f"profiles: {len(tab_t)} scenarios (time), {len(tab_c)} scenarios (cost)")
    return notes


def fig_mus_size(expl: pd.DataFrame | None, df: pd.DataFrame, out: Path, label: str | None) -> None:
    if expl is not None and {"algo", "size"} <= set(expl.columns):
        e = _expl_frame(expl)
        e = e[e["algo"].isin(["CG-MUS1", "OPTUX"]) & (e["qkind"] == "omega")]
    else:
        e = df[(df["method"] == "CG") & df.get("mus1_size", pd.Series(dtype=float)).notna()][
            ["family", "L", "mus1_size"]].rename(columns={"mus1_size": "size"})
        e["algo"] = "CG-MUS1"
    if e.empty or "L" not in e:
        return
    e = e[e["disruption"].eq("absence")] if "disruption" in e else e
    fams = [f for f in FAMILIES if f in set(e["family"])]
    fig, axes = plt.subplots(1, len(fams), figsize=(FIG_W, 2.5), sharey=True, constrained_layout=True,
                             squeeze=False)
    algos = [a for a in ["CG-MUS1", "OPTUX"] if a in set(e["algo"])]
    names = {"CG-MUS1": "CG (proposed), first MUS", "OPTUX": "smallest MUS"}
    for ax, fam in zip(axes[0], fams):
        sub = e[e["family"] == fam]
        Ls = sorted(sub["L"].dropna().unique())
        width = 0.34
        for j, a in enumerate(algos):
            data = [sub[(sub["L"] == L) & (sub["algo"] == a)]["size"].dropna().to_numpy() for L in Ls]
            pos = np.arange(len(Ls)) + (j - (len(algos) - 1) / 2) * (width + 0.04)
            col = style_of(a)["color"]
            bp = ax.boxplot([d if len(d) else [np.nan] for d in data], positions=pos, widths=width,
                            patch_artist=True, showfliers=False,
                            medianprops=dict(color=PURE["white"] if col == PURE["black"] else INK, linewidth=1.4),
                            whiskerprops=dict(color=INK, linewidth=0.7), capprops=dict(color=INK, linewidth=0.7),
                            boxprops=dict(facecolor=col, edgecolor=INK, linewidth=0.7))
            bp["boxes"][0].set_label(names[a])
        ax.set_xticks(np.arange(len(Ls)))
        ax.set_xticklabels([f"{int(L)}" if L > 0 else "all lengths" for L in Ls])   # 0 = length not in the source
        ax.set_title(f"Family {fam}", loc="left", color=INK)
        ax.grid(axis="x", visible=False)
    axes[0][0].set_ylabel("MUS size (elements)")
    fig.supxlabel("absence length L (days)", fontsize=8.5, color=INK2)
    handles, labels_ = axes[0][0].get_legend_handles_labels()
    if handles:
        fig.legend(handles, labels_, loc="outside upper right", ncol=len(handles), frameon=False)
    stamp(fig, label)
    fig.savefig(out / "mus_size.pdf")
    plt.close(fig)


def fig_scaling(df: pd.DataFrame, out: Path, label: str | None) -> None:
    a = df[(df["family"] == "A") & (df["disruption"] == "absence") & df["method"].isin(["CG", "RC2", "CPD"])].copy()
    if a.empty:
        return
    a["t_opt"] = np.where(a["status"] == "optimal", a["time_opt"], np.nan)
    if {"nurses", "days"} <= set(a.columns):
        a["size"] = a["nurses"] * a["days"]
    panels = [(c, lab) for c, lab in [("size", "nurse-days (nurses x days)"), ("k", "absent nurses k"),
                                      ("L", "absence length L (days)")] if c in a and a[c].notna().any()]
    if not panels:
        return
    fig, axes = plt.subplots(2, len(panels), figsize=(FIG_W, 3.6), constrained_layout=True, squeeze=False,
                             sharex="col")
    for j, (col, lab) in enumerate(panels):
        ax = axes[0][j]
        for m in ["CG", "RC2", "CPD"]:
            g = a[a["method"] == m].groupby(col)["t_opt"]
            med = g.median()
            if med.dropna().empty:
                continue
            q1, q3 = g.quantile(0.25), g.quantile(0.75)
            st = style_of(m)
            ax.plot(med.index, med.values, label=m, color=st["color"], linestyle=st["linestyle"],
                    marker=st["marker"], markeredgecolor=INK, markeredgewidth=0.6, path_effects=casing(st["color"]))
            for q in (q1, q3):
                ax.plot(med.index, q.values, color=st["color"], linewidth=0.8, linestyle=(0, (2, 2)), zorder=1)
        ax.set_yscale("log")

        if j == 0:
            ax.set_ylabel("time to proven optimum (s)")
        ax2 = axes[1][j]
        cg = a[a["method"] == "CG"]
        if "iterations" in cg and cg["iterations"].notna().any():
            g = cg.groupby(col)["iterations"]
            med, q1, q3 = g.median(), g.quantile(0.25), g.quantile(0.75)
            st = style_of("CG")
            ax2.plot(med.index, med.values, color=st["color"], marker=st["marker"], markeredgecolor=INK,
                     markeredgewidth=0.6)
            for q in (q1, q3):
                ax2.plot(med.index, q.values, color=st["color"], linewidth=0.8, linestyle=(0, (2, 2)), zorder=1)
        if col == "size":
            ax2.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
        ax2.set_xlabel(lab)
        if j == 0:
            ax2.set_ylabel("CG iterations")
    present = [m for m in ["CG", "RC2", "CPD"] if m in set(a["method"])]
    fig.legend(handles=legend_handles(present), loc="outside upper right", ncol=len(present), frameon=False)
    stamp(fig, label)
    fig.savefig(out / "scaling.pdf")
    plt.close(fig)


# --------------------------------------------------------------------------------------
# Tables of Section 6
# --------------------------------------------------------------------------------------
def tab_families(df: pd.DataFrame, out: Path, M: dict) -> None:
    rows = []
    for fam in FAMILIES:
        sub = df[df["family"] == fam]
        if sub.empty:
            rows.append([fam, FAMILY_SOURCE[fam], "--", "--", "--", "--", "--"])
            continue
        scen = sub["skey"].nunique()
        base = sub["instance"].nunique()
        nur = "--"
        if "nurses" in sub and sub["nurses"].notna().any():
            lo, hi = int(sub["nurses"].min()), int(sub["nurses"].max())
            nur = f"{lo}" if lo == hi else f"{lo}--{hi}"
        wk = "--"
        if "days" in sub and sub["days"].notna().any():
            wks = sorted({int(round(d / 7)) for d in sub["days"].dropna().unique()})
            wk = ", ".join(str(w) for w in wks) if len(wks) <= 3 else f"{wks[0]}--{wks[-1]}"
        kinds = sorted({disruption_kind(d) for d in sub["disruption"].unique()})
        dis = f"{len(kinds)} types" if len(kinds) > 1 else ("absences" if kinds[0] == "absence" else kinds[0])
        b_txt, s_txt = f"{base}", f"{scen:,}".replace(",", "\\,")
        if fam in EXCLUDED_NOTE:
            b_all, s_all = EXCLUDED_NOTE[fam]
            b_txt, s_txt = f"{base} of {b_all}", f"{s_txt} of {s_all}"
        rows.append([fam, FAMILY_SOURCE[fam], b_txt, nur, wk, dis, s_txt])
        M[f"Nscen{fam}"] = f"{scen:,}".replace(",", "\\,")
        M[f"Nbase{fam}"] = str(base)
    M["NscenAll"] = f"{df['skey'].nunique():,}".replace(",", "\\,")
    M["NrunsAll"] = f"{len(df):,}".replace(",", "\\,")
    write_table(out / "tab_families.tex",
                "Benchmark families, all solved under the commitment model of Section~\\ref{sec:model}. "
                "Families B and C keep the instances, absences and rosters of their sources, and Family D the "
                "instances and best known rosters of its source. Family D has 24 instances and 288 scenarios; instance "
                "24, with 150 nurses, exceeds the memory of the machine (Section~\\ref{sec:exp-setup}), so 23 "
                "instances and 276 scenarios are analysed.", "tab:families", "@{}llccccc@{}",
                ["Family", "Source", "Base inst.", "Nurses", "Weeks", "Disruptions", "Scenarios"], rows)


def tab_rq1(df: pd.DataFrame, out: Path, M: dict, ipw_best: str | None, family: str = "A",
            exclude: set | None = None) -> None:
    a = df[(df["family"] == family) & (df["disruption"] == "absence")]
    if a.empty:
        return
    # patch 17: scenarios that no method can repair, because the hard rules alone are infeasible (proved by
    # CG, CPD or an integer program), are left out; they are reported in the table of unrestorable staffing
    hi = set(a[a["method"].isin(["CG", "CPD", "MIP-H", "MIP-S"]) & (a["status"] == "infeasible")]["skey"])
    if hi:
        a = a[~a["skey"].isin(hi)]
    n_hi = len(hi)
    M[f"HardInfeasibleExcluded{family}"] = str(n_hi)
    n_scen = a["skey"].nunique()
    rows, vals = [], {k: [] for k in ["opt", "cost", "tgt", "chg", "gap", "time", "unres"]}
    n_subset: set[int] = set()
    methods = [m for m in RQ1_TABLE if m in set(a["method"]) and m not in (exclude or set())]
    for m in methods:
        s = a[a["method"] == m]
        rep = s[s["has_repair"]]
        # A method planned on a subset only (seed 0 of Family A for FM, VND and the integer programs) is
        # judged on that subset and marked. A few missing runs of a method planned everywhere stay failures.
        n_run = s["skey"].nunique()
        subset = n_run < 0.5 * n_scen
        n_m = n_run if subset else n_scen
        opt = 100.0 * (s["status"] == "optimal").sum() / n_m if m not in HEURISTICS else float("nan")
        unres = 100.0 * (1 - rep["skey"].nunique() / n_m)
        v = dict(opt=opt, cost=rep["cost"].median(), chg=rep["changes"].mean() if "changes" in rep else np.nan,
                 tgt=100.0 * (rep["targets_given_up"].fillna(0) > 0).mean() if len(rep) else np.nan,
                 gap=rep["gap"].median(),
                 time=(rep["time_best"] if m in HEURISTICS else rep["time_opt"]).median(), unres=unres)
        for k in vals:
            vals[k].append(v[k])
        name = m if m != "IP-W" else f"IP-W ({IPW_NAMES.get(ipw_best, 'best strategy')})"
        if subset:
            name += "$^{*}$"
            n_subset.add(n_run)
        iqr = (f" [{fmt_num(rep['cost'].quantile(0.25), 0)}, {fmt_num(rep['cost'].quantile(0.75), 0)}]"
               if len(rep) else "")
        rows.append([name, "--" if m in HEURISTICS else fmt_num(opt), fmt_num(v["cost"], 0) + iqr,
                     fmt_num(v["tgt"]), fmt_num(v["chg"]), fmt_num(v["gap"], 2), fmt_time(v["time"]),
                     fmt_num(unres)])
        tag = _tag(m)
        M[f"Opt{tag}{family}"] = fmt_num(opt)
        M[f"Gap{tag}{family}"] = fmt_num(v["gap"], 2)
        M[f"Time{tag}{family}"] = fmt_time(v["time"])
        M[f"Chg{tag}{family}"] = fmt_num(v["chg"])
        M[f"Tgt{tag}{family}"] = fmt_num(v["tgt"])
        M[f"MedCost{tag}{family}"] = fmt_num(v["cost"], 0)
        M[f"Unres{tag}{family}"] = fmt_num(unres)
    cols = list(zip(*rows))
    # Cost, Chg. and Gap are averaged over the scenarios a method solved, so they are only compared
    # (and put in bold) among the methods that solved about as many scenarios as the best one
    min_unres = min(vals["unres"]) if vals["unres"] else 0.0
    elig = [u <= min_unres + 5.0 for u in vals["unres"]]
    masked = {k: [v if e else float("nan") for v, e in zip(vals[k], elig)] for k in ("gap", "time")}
    cols[1] = bold_best(list(cols[1]), vals["opt"], "max")
    cols[5] = bold_best(list(cols[5]), masked["gap"], "min")
    cols[6] = bold_best(list(cols[6]), masked["time"], "min")
    cols[7] = bold_best(list(cols[7]), vals["unres"], "min")
    rows = [list(r) for r in zip(*cols)]
    first_heur = next((i for i, m in enumerate(methods) if m in HEURISTICS), None)
    write_table(out / f"tab_rq1{'' if family == 'A' else '_' + family}.tex",
                f"Repair quality on Family {family} ({n_scen:,} absence scenarios" +
                (f", without the {n_hi} in which the hard rules alone cannot be satisfied" if n_hi else "") +
                "). Opt.\\ is the share of scenarios "
                "solved to proven optimality" + (" (for IP-W and IP-MP, on their own objective)"
                                                 if {"IP-W", "IP-MP"} & set(methods) else "") + ", Median cost the median "
                "weighted cost of the returned repairs under the model of Section~\\ref{sec:model}, with its "
                "interquartile range, Tgt the share of the returned repairs that give up at least one staffing "
                "target (each such target costs $W$), Mean chg.\\ the mean number "
                "of changed nurse--days, Median gap the median gap to the best known cost, "
                "$100\\,(c-c^{\\mathrm{best}})/\\max(1,c^{\\mathrm{best}})$, Median time the median time to the proven "
                "optimum for the exact methods (the time limit when no proof is found) and to the final repair "
                "for the heuristics, and Unres.\\ the share of scenarios without a repair within the limit. The means and "
                "medians are computed on the scenarios where the method returned a repair, so gaps and times are put in "
                "bold only among the methods within five points of the lowest Unres.\\ value." +
                (f" An asterisk marks the methods run on a subset of {max(n_subset):,} scenarios only, on which their "
                 "shares are computed." if n_subset else ""),
                f"tab:rq1{'' if family == 'A' else '-' + family.lower()}", "@{}lccccccc@{}",
                ["Method", "Opt.\\ (\\%)", "Median cost", "Tgt (\\%)", "Mean chg.", "Median gap (\\%)",
                 "Median time (s)", "Unres.\\ (\\%)"], rows,
                midrules={first_heur} if first_heur else None)


def tab_rq2(df: pd.DataFrame, out: Path, M: dict) -> None:
    """Cost and reach of explanation: one column per family, one measure per row."""
    def med(x) -> float:
        x = pd.to_numeric(x, errors="coerce").dropna() if x is not None else pd.Series(dtype=float)
        return float(x.median()) if len(x) else np.nan

    def col(x: pd.DataFrame, name: str):
        return x[name] if name in x and x[name].notna().any() else None

    approx_cert = False
    measures = [("n", "Scenarios solved to optimality by CG", "int"),
                ("t_q1", "First explanation, CG (s)", "time"),
                ("t_cert_cg", "Proven optimum, CG (s)", "time"),
                ("t_cert_raw", "Proven optimum, CG-raw (s)", "time"),
                ("t_all_cg", "Repair, first explanation and forced changes, CG (s)", "time"),
                ("t_all_seq", "Same outputs, SEQ (s)", "time"),
                ("iters", "Iterations of the conflict search, CG", "int"),
                ("nonmin", "Cores not certified minimal within the conflict budget, CG (\\% of cores)", "pct"),
                ("allcert", "Scenarios whose cores are all certified MUSes, CG (\\%)", "pct"),
                ("cert_cg", "Optimum certified by the cores alone, CG (\\%)", "pct"),
                ("cert_raw", "Optimum certified by the raw cores alone, CG-raw (\\%)", "pct"),
                ("expl_cg", "Share of the optimal cost explained by the cores, CG (\\%)", "pct"),
                ("expl_raw", "Share of the optimal cost bounded by the raw cores, CG-raw (\\%)", "pct")]
    cols: list[str] = []
    data: dict[str, dict[str, float]] = {}
    for fam in FAMILIES:
        f = df[df["family"] == fam]
        cg = f[(f["method"] == "CG") & (f["status"] == "optimal")].set_index("skey")
        if cg.empty:
            continue
        raw = f[(f["method"] == "CG-raw") & (f["status"] == "optimal")].set_index("skey")
        seq = f[(f["method"] == "SEQ") & (f["status"] == "optimal")].set_index("skey")
        d: dict[str, float] = {"n": float(len(cg))}
        q1 = col(cg, "q1_s")
        d["t_q1"] = med(q1 if q1 is not None else col(cg, "time_mus1"))

        def tcert(x: pd.DataFrame) -> pd.Series:
            nonlocal approx_cert
            t = col(x, "time_cert")
            if t is None:
                approx_cert = True
                return x["time_best"]
            return t

        both = cg.index.intersection(raw.index)
        if len(both):
            d["t_cert_cg"] = med(tcert(cg).loc[both])
            d["t_cert_raw"] = med(tcert(raw).loc[both])
            M[f"NbothOpt{fam}"] = str(len(both))
            ratio = (tcert(raw).loc[both] / tcert(cg).loc[both].clip(lower=1e-3)).dropna()
            if len(ratio):
                M[f"CertRatioRaw{fam}"] = fmt_num(ratio.median(), 2)
        q3 = col(cg, "q3_s")
        bs = cg.index.intersection(seq.index)
        if q3 is not None and len(bs):
            d["t_all_cg"] = med(q3.loc[bs])
            d["t_all_seq"] = med(seq.loc[bs, "time_total"])
            r = (seq.loc[bs, "time_total"] / q3.loc[bs].clip(lower=1e-3)).dropna()
            if len(r):
                M[f"SeqRatio{fam}"] = fmt_num(r.median(), 2)
        elif len(bs):
            d["t_all_seq"] = med(seq.loc[bs, "time_total"])
        d["iters"] = med(col(cg, "iterations"))
        if col(cg, "n_nonminimal") is not None and col(cg, "n_mus") is not None:
            tot = cg["n_mus"].fillna(0).sum()
            d["nonmin"] = 100.0 * cg["n_nonminimal"].fillna(0).sum() / tot if tot else np.nan
        nm = col(cg, "n_nonminimal")
        d["allcert"] = 100.0 * (cg["n_nonminimal"].fillna(0) == 0).mean() if nm is not None else np.nan
        if not np.isnan(d["allcert"]):
            M[f"AllCertified{fam}"] = fmt_num(d["allcert"])
        for key, x in (("cert", cg), ("cert_raw", raw)):
            tag = "cert_cg" if key == "cert" else key
            if x.empty:
                d[tag] = np.nan
            elif col(x, "cert_mus") is not None:
                d[tag] = 100.0 * x["cert_mus"].fillna(0).clip(0, 1).mean()
            elif col(x, "lb_mus") is not None:
                d[tag] = 100.0 * (x["lb_mus"] >= x["cost"] - 1e-9).mean()
            else:
                d[tag] = np.nan
        for key, x in (("expl_cg", cg), ("expl_raw", raw)):
            d[key] = np.nan
            if col(x, "lb_mus") is not None:
                pos = x[x["cost"] > 0]
                if len(pos):
                    d[key] = float((100.0 * pos["lb_mus"].clip(lower=0) / pos["cost"]).clip(upper=100).median())
        if not np.isnan(d["cert_cg"]):
            M[f"CertMus{fam}"] = fmt_num(d["cert_cg"])
        if not np.isnan(d.get("cert_raw", np.nan)):
            M[f"CertRaw{fam}"] = fmt_num(d["cert_raw"])
        if not np.isnan(d["expl_cg"]):
            M[f"Explained{fam}"] = fmt_num(d["expl_cg"])
        if not np.isnan(d.get("t_q1", np.nan)):
            M[f"TimeFirstMus{fam}"] = fmt_time(d["t_q1"])
        if not np.isnan(d.get("t_cert_cg", np.nan)):
            M[f"TimeCert{fam}"] = fmt_time(d["t_cert_cg"])
        if not np.isnan(d.get("t_cert_raw", np.nan)):
            M[f"TimeCertRaw{fam}"] = fmt_time(d["t_cert_raw"])
        if not np.isnan(d.get("nonmin", np.nan)):
            M[f"NonMinimal{fam}"] = fmt_num(d["nonmin"])
        cols.append(fam)
        data[fam] = d
    if not cols:
        return
    if approx_cert:
        print("warning: runs.csv has no time_cert column; RQ2 uses the time to the best repair instead")
    rows = []
    for key, label, kind in measures:
        vals = [data[fam].get(key, np.nan) for fam in cols]
        if all(v is None or (isinstance(v, float) and np.isnan(v)) for v in vals):
            continue
        fmt = {"int": lambda v: fmt_num(v, 0), "time": fmt_time, "pct": fmt_num}[kind]
        rows.append([label] + [fmt(v) for v in vals])
    write_table(out / "tab_rq2.tex",
                "Cost and reach of explanation, medians per family. CG is compared with the same search on raw "
                "cores (CG-raw) on the scenarios that both solve to optimality, and with the sequential pipeline "
                "SEQ (CPD, then MUSX, then the forced test) on the scenarios that both solve. Proven optimum is "
                "the time of the first proof of optimality, by either certificate of Section~\\ref{sec:loop}. "
                "Cores are counted over all the cores of these scenarios; a core is certified minimal when every "
                "deletion test of Algorithm~\\ref{alg:mus} ended within its conflict budget. "
                "Certified alone is the share of scenarios in which the cheapest hitting set of the cores found "
                "already reaches the optimal cost (Proposition~\\ref{prop:partial}); the explained share is the "
                "median of $100\\,\\mathit{lb}_{\\mathrm{mus}}/c^*$.",
                "tab:rq2", "@{}l" + "c" * len(cols) + "@{}", ["Measure"] + [f"Family {c}" for c in cols], rows)


def _expl_frame(expl: pd.DataFrame) -> pd.DataFrame:
    e = expl.copy()
    if "instance" not in e:
        e["instance"] = e["dataset"] if "dataset" in e else ""
    e["algo"] = e["algo"].map(_norm_method)
    e["skey"] = e["family"].astype(str) + "|" + e["instance"].astype(str) + "|" + e["scenario"].astype(str) \
        + "|" + e["disruption"].astype(str)
    q = e["query"].astype(str).str.strip().str.lower() if "query" in e else pd.Series("omega", index=e.index)
    q = q.replace({"nan": "omega", "": "omega", "none": "omega"})
    e["qkind"] = np.where(q.str.contains("not"), "whynot", np.where(q.str.startswith("alt"), "alt", "omega"))
    st = e["status"].astype(str).str.strip().str.lower() if "status" in e else pd.Series("ok", index=e.index)
    e["answered"] = st.isin(["ok", "optimal", "done", "mus", "found", "feasible", "complete", "infeasible",
                             "unsat", "rejected", "cached"]) | (e["size"].notna() if "size" in e else False)
    for c in ["size", "locality_days", "time", "oracle_calls", "n_mus", "valid", "minimal", "cached",
              "cost_with_alpha", "reason_groups"]:
        if c in e:
            e[c] = pd.to_numeric(e[c], errors="coerce")
    return e


def tab_rq3(expl: pd.DataFrame | None, out: Path, M: dict) -> None:
    if expl is None or "algo" not in expl:
        return
    e = _expl_frame(expl)
    ok = e[(e["qkind"] == "omega") & e["answered"]]
    smallest = ok[ok["algo"] == "OPTUX"].groupby("skey")["size"].min()
    labels = {"CG-MUS1": "CG, first MUS (locality prior)", "MUSX": "MUSX (deletion, no prior)",
              "QX": "QX (QUICKXPLAIN, locality order)", "OPTUX": "OPTUX (smallest MUS)",
              "MARCO": "MARCO (MUSes found in the limit)", "CPS-core": "CPS-core (CP-SAT, not minimised)",
              "SAT-core": "SAT-core (SAT solver, not minimised)",
              "IIS-H": "IIS, deletion filter on HiGHS", "IIS-S": "IIS, SCIP finder",
              "IIS-G": "IIS, Gurobi"}
    rows = []
    first_iis = None
    for a in ["CG-MUS1", "MUSX", "QX", "OPTUX", "MARCO", "CPS-core", "SAT-core", "IIS-H", "IIS-S", "IIS-G"]:
        s_ = ok[ok["algo"] == a]
        if s_.empty:
            continue
        common = s_.set_index("skey").join(smallest.rename("smin"), how="inner")
        sm = 100.0 * (common["size"] <= common["smin"]).mean() if len(common) else np.nan
        groups = s_["reason_groups"].median() if "reason_groups" in s_ else np.nan
        if a.startswith("IIS") and first_iis is None:
            first_iis = len(rows)
        rows.append([labels[a], fmt_med_iqr(s_["size"]),
                     fmt_num(s_["locality_days"].median() if "locality_days" in s_ else np.nan),
                     fmt_num(groups, 0), fmt_time(s_["time"].median() if "time" in s_ else np.nan),
                     fmt_num(s_["oracle_calls"].median() if "oracle_calls" in s_ else np.nan, 0), fmt_num(sm)])
        tag = _tag(a)
        M[f"MusSize{tag}"] = f"{s_['size'].median():.0f}"
        M[f"MusSmallest{tag}"] = fmt_num(sm)
        M[f"MusTime{tag}"] = fmt_time(s_["time"].median() if "time" in s_ else np.nan)
    cg1 = ok[ok["algo"] == "CG-MUS1"]
    if len(cg1) and "reason_groups" in cg1 and cg1["reason_groups"].notna().any():
        M["GroupsWithinCap"] = fmt_num(100.0 * (cg1["reason_groups"] <= 6).mean())
    for raw in ["CPS-core", "SAT-core"]:
        r = ok[ok["algo"] == raw].set_index("skey")["size"]
        j = pd.concat([r.rename("raw"), cg1.set_index("skey")["size"].rename("mus")], axis=1).dropna()
        if len(j):
            M[f"RawRatio{_tag(raw)}"] = fmt_num((j["raw"] / j["mus"].clip(lower=1)).median(), 1)
    if "valid" in ok and ok["valid"].notna().any():
        M["MusValidShare"] = fmt_num(100.0 * ok[ok["algo"] != "CPS-core"]["valid"].mean())
    if "minimal" in ok and ok["minimal"].notna().any():
        mins = ok[ok["algo"].isin(["CG-MUS1", "MUSX", "QX", "OPTUX", "MARCO"])]["minimal"]
        M["MusMinimalShare"] = fmt_num(100.0 * mins.mean())
    write_table(out / "tab_rq3.tex",
                "Explanations of why the published roster cannot be kept, on the query $P$ with the staffing "
                "targets as rules. Size is the median [interquartile range] of the number of elements, Local.\\ the median largest distance "
                "to the disruption in days, Groups the median number of reason groups of the rendering, and "
                "Smallest the share of scenarios in which the explanation has the size of a smallest MUS (computed "
                "on the scenarios where OPTUX finished). The IIS rows, below the line, compute the same object with "
                "an integer programming solver as the oracle, as done without constraint programming; their oracle "
                "calls are solver runs.", "tab:rq3", "@{}lcccccc@{}",
                ["Algorithm", "Size", "Local.\\ (days)", "Groups", "Time (s)", "Oracle calls", "Smallest (\\%)"],
                rows, midrules={first_iis} if first_iis else None)


def tab_rq3b(expl: pd.DataFrame | None, df: pd.DataFrame, out: Path, M: dict) -> None:
    """Follow-up questions: ranked alternatives and why-not queries (Family A)."""
    rows = []
    e = _expl_frame(expl) if expl is not None and "algo" in expl else None
    if e is not None:
        e = e[e["family"] == "A"]
    n_a = df[(df["family"] == "A") & (df["method"] == "CG") & (df["disruption"] == "absence")]["skey"].nunique()
    # ranked alternatives
    alt = e[e["qkind"] == "alt"] if e is not None else pd.DataFrame()
    alt_ours = alt[~alt["algo"].isin(["LBX"])] if len(alt) else alt
    if len(alt_ours):
        denom = max(n_a, alt_ours["skey"].nunique())
        ans = 100.0 * alt_ours[alt_ours["answered"]]["skey"].nunique() / denom
        rows.append(["Three ranked alternatives", fmt_num(ans), fmt_time(alt_ours["time"].median()),
                     fmt_num(alt_ours["oracle_calls"].median(), 0) if "oracle_calls" in alt_ours else "--",
                     fmt_num(alt_ours["size"].median(), 0) if "size" in alt_ours else "--", "--"])
        M["AltAnswered"] = fmt_num(ans)
        M["AltTime"] = fmt_time(alt_ours["time"].median())
    elif "alt_costs" in df:
        cg = df[(df["family"] == "A") & (df["method"] == "CG") & (df["disruption"] == "absence")]
        got = cg["alt_costs"].astype(str).str.strip().replace({"nan": ""}).str.len() > 0
        rows.append(["Three ranked alternatives", fmt_num(100.0 * got.mean()), "--", "--", "--", "--"])
    lbx = alt[alt["algo"] == "LBX"] if len(alt) else alt
    if len(lbx):
        rows.append(["Three alternatives by LBX (unranked)",
                     fmt_num(100.0 * lbx[lbx["answered"]]["skey"].nunique() / max(n_a, lbx["skey"].nunique())),
                     fmt_time(lbx["time"].median()),
                     fmt_num(lbx["oracle_calls"].median(), 0) if "oracle_calls" in lbx else "--",
                     fmt_num(lbx["size"].median(), 0) if "size" in lbx else "--", "--"])
    # why-not queries, split by outcome
    wn = e[e["qkind"] == "whynot"] if e is not None else pd.DataFrame()
    if len(wn):
        finite = wn["cost_with_alpha"].notna() & np.isfinite(wn["cost_with_alpha"]) if "cost_with_alpha" in wn \
            else pd.Series(False, index=wn.index)
        for name, part, tag in [("Why not, rejected by the rules", wn[~finite], "Rules"),
                                ("Why not, feasible at a higher cost", wn[finite], "Cost")]:
            if part.empty:
                rows.append([name, "--", "--", "--", "--", "--"])
                continue
            cached = 100.0 * part["cached"].fillna(0).mean() if "cached" in part else np.nan
            rows.append([name, fmt_num(100.0 * part["answered"].mean()), fmt_time(part["time"].median()),
                         fmt_num(part["oracle_calls"].median(), 0) if "oracle_calls" in part else "--",
                         fmt_num(part["size"].median(), 0) if "size" in part else "--", fmt_num(cached)])
            M[f"WhyNot{tag}Share"] = fmt_num(100.0 * len(part) / len(wn))
            M[f"WhyNot{tag}Time"] = fmt_time(part["time"].median())
        M["WhyNotQueries"] = f"{len(wn):,}".replace(",", "\\,")
    if not rows:
        return
    write_table(out / "tab_rq3b.tex",
                "Follow-up questions on Family A. Alternatives are the next three cheapest repairs of "
                "Section~\\ref{sec:alternatives}; why-not queries are three alternatives proposed per scenario, "
                "answered with a MUS and the cost of the cheapest repair that contains them. Size of answer is the "
                "median number of elements of the alternative or of the MUS, and Cached the share of why-not "
                "queries answered by a MUS already found during the repair.", "tab:rq3b", "@{}lccccc@{}",
                ["Question", "Answered (\\%)", "Time (s)", "Extra oracle calls", "Size of answer",
                 "Cached (\\%)"], rows)


def tab_rq5(df: pd.DataFrame, out: Path, M: dict) -> None:
    a = df[(df["family"] == "A") & (df["disruption"] == "absence") & (df["method"] == "CG")]
    if a.empty or "k" not in a or "L" not in a:
        return
    rows = []
    for (k, L), g in a.groupby(["k", "L"]):
        given = g["targets_given_up"].fillna(0) if "targets_given_up" in g else pd.Series(0, index=g.index)
        share = 100.0 * (given > 0).mean()
        mean_given = given[given > 0].mean() if (given > 0).any() else 0.0
        hard = int((g["status"] == "infeasible").sum())
        rows.append([f"{int(k)}", f"{int(L)}", f"{len(g)}", fmt_num(share), fmt_num(mean_given), f"{hard}"])
    given_all = a["targets_given_up"].fillna(0) if "targets_given_up" in a else pd.Series(0, index=a.index)
    # over the scenarios whose hard rules can be satisfied, as in Table tab:rq1
    M["UnrestorableShareA"] = fmt_num(100.0 * (given_all[a["status"] != "infeasible"] > 0).mean())
    M["HardInfeasibleA"] = str(int((a["status"] == "infeasible").sum()))
    write_table(out / "tab_rq5.tex",
                "Scenarios in which the planned staffing cannot be fully restored (Family A), by number of absent "
                "nurses $k$ and absence length $L$. Targets given up is the mean over the scenarios with at least "
                "one, and Hard infeasible counts the scenarios with no roster satisfying the hard rules even with "
                "every target given up.", "tab:rq5", "@{}cccccc@{}",
                ["$k$", "$L$", "Scenarios", "With targets given up (\\%)", "Targets given up (mean)",
                 "Hard infeasible"], rows)


def tab_rq6(df: pd.DataFrame, out: Path, M: dict, forced_tab: pd.DataFrame | None = None) -> None:
    if forced_tab is not None and {"exact", "core"} <= set(forced_tab.columns):
        f = forced_tab.copy()
        f["exact"] = _boolish(f["exact"])
        f["core"] = _boolish(f["core"])
        for c in ("time_core", "time_exact"):
            if c in f:
                f[c] = pd.to_numeric(f[c], errors="coerce")
        rows = []
        for fam in FAMILIES:
            g = f[f["family"] == fam]
            cg = df[(df["family"] == fam) & (df["method"] == "CG") & (df["status"] == "optimal")]
            if g.empty:
                continue
            # patch 22: the exact test may reach its time limit (exact is then empty). Forced is a share of the
            # commitments that it decided, and the changes certified by the cores are counted among all the
            # changes known to be forced, by either test
            decided = g["exact"].notna()
            by_core = g["core"].fillna(False).astype(bool)
            by_exact = g["exact"].fillna(False).astype(bool)
            forced_n = int((by_exact | by_core).sum())
            cert = int(by_core.sum())
            false_pos = int((decided & ~by_exact & by_core).sum())
            per = g.groupby("scenario")
            rows.append([fam, fmt_num(cg["changes"].mean() if "changes" in cg and len(cg) else np.nan),
                         fmt_num(100.0 * (~decided).mean()), fmt_num(100.0 * g["exact"].mean()),
                         fmt_num(100.0 * cert / forced_n if forced_n else np.nan),
                         fmt_time(per["time_exact"].sum().median() if "time_exact" in g else np.nan),
                         fmt_time(per["time_core"].sum().median() if "time_core" in g else np.nan)])
            M[f"ForcedShare{fam}"] = fmt_num(100.0 * g["exact"].mean())
            M[f"CertifiedShare{fam}"] = fmt_num(100.0 * cert / forced_n if forced_n else np.nan)
            M[f"CoreFalsePos{fam}"] = str(false_pos)
            M[f"ForcedUndecided{fam}"] = fmt_num(100.0 * (~decided).mean())
            M[f"ChangesTested{fam}"] = f"{len(g):,}".replace(",", "\\,")
        if not rows:
            return
        write_table(out / "tab_rq6.tex",
                    "Forced changes in optimal repairs, over all the disruptions. Undecided is the share of the "
                    "released commitments that the exact test did not decide within its limit of 120 seconds per "
                    "scenario, Forced the share of the decided ones that are forced "
                    "(Proposition~\\ref{prop:forced}), and Certified by cores the share of the changes known to be "
                    "forced that the test of Proposition~\\ref{prop:forced-cores} certifies without further "
                    "optimisation; times are medians per scenario of the total time of each test.", "tab:rq6",
                    "@{}lcccccc@{}",
                    ["Family", "Changes per repair", "Undecided (\\%)", "Forced (\\%)", "Certified by cores (\\%)",
                     "Time exact test (s)", "Time core test (s)"], rows)
        return
    rows = []
    for fam in FAMILIES:
        c = df[(df["family"] == fam) & (df["method"] == "CG") & (df["status"] == "optimal")]
        if c.empty or "forced" not in c:
            continue
        released = (c["forced"].fillna(0) + c["discretionary"].fillna(0)).sum()
        forced = c["forced"].fillna(0).sum()
        cert = c["forced_by_cores"].fillna(0).sum() if "forced_by_cores" in c else np.nan
        rows.append([fam, fmt_num(c["changes"].mean() if "changes" in c else np.nan),
                     fmt_num(100.0 * forced / released if released else np.nan),
                     fmt_num(100.0 * cert / forced if forced else np.nan),
                     fmt_time(c["time_forced_exact"].median() if "time_forced_exact" in c else np.nan),
                     fmt_time(c["time_forced_cores"].median() if "time_forced_cores" in c else np.nan)])
        M[f"ForcedShare{fam}"] = fmt_num(100.0 * forced / released if released else np.nan)
        M[f"CertifiedShare{fam}"] = fmt_num(100.0 * cert / forced if forced else np.nan)
    if not rows:
        return
    write_table(out / "tab_rq6.tex",
                "Forced changes in optimal repairs. Forced is the share of released commitments that are forced "
                "(Proposition~\\ref{prop:forced}), and Certified by cores the share of the forced ones that the "
                "test of Proposition~\\ref{prop:forced-cores} certifies without further optimisation; times are "
                "medians per scenario.", "tab:rq6", "@{}lccccc@{}",
                ["Family", "Changes per repair", "Forced (\\%)", "Certified by cores (\\%)", "Time exact test (s)",
                 "Time core test (s)"], rows)


RQ7_ROWS = [("CG", "CG (proposed)"), ("IP-W-full", "IP-W, complete horizon"),
            ("IP-W-abs", "IP-W, absent days only"), ("IP-W-f2l", "IP-W, first to last absence"),
            ("IP-W-f2e", "IP-W, first absence to the end"), ("IP-MP", "IP-MP"), ("FAIR", "FAIR"),
            ("VND", "VND"), ("LNS", "LNS")]
IPW_RESTRICTED = {"IP-W-abs", "IP-W-f2l", "IP-W-f2e"}


def tab_rq7(df: pd.DataFrame, pub: pd.DataFrame | None, out: Path, M: dict, lit_solver: str | None = None) -> None:
    """RQ8: Families B (Wickert et al. 2019) and C (Lisbon) with the rerostering methods of that literature, all
    run on the model of Section 3 on the same machine. The published values of Wickert et al. come from a model
    with rules that the instance files do not state, so they are context only: counted here, never compared.
    `df` must still hold the four IP-W horizons (call before pick_ipw)."""
    fams = [f for f in ["B", "C"] if ((df["family"] == f) & (df["method"] == "CG")).any()]
    if not fams:
        return
    present = set(df[df["family"].isin(fams)]["method"])
    spec = [(m, lab) for m, lab in RQ7_ROWS if m in present]
    if len(spec) < 2:
        return
    rows, nfam = [], {}
    vals = {f: {"opt": [], "best": []} for f in fams}
    for m, lab in spec:
        name = lab
        if lit_solver and m.startswith(("IP-W", "IP-MP", "FAIR")):
            name += f" ({MIP_NAMES[lit_solver]})"
        cells = [name]
        heur = m in HEURISTICS
        for f in fams:
            a = df[df["family"] == f]
            keys = set(a[a["method"] == "CG"]["skey"])
            n = len(keys)
            nfam[f] = n
            s_ = a[(a["method"] == m) & a["skey"].isin(keys)].drop_duplicates("skey")
            if s_.empty or n == 0:
                cells += ["--"] * 3
                vals[f]["opt"].append(float("nan"))
                vals[f]["best"].append(float("nan"))
                continue
            rep_ = s_[s_["has_repair"]]
            no_opt = heur or m in IPW_RESTRICTED
            opt = float("nan") if no_opt else 100.0 * (s_["status"] == "optimal").sum() / n
            best = 100.0 * (rep_["gap"] <= 1e-6).sum() / n
            t = (rep_["time_best"] if heur else rep_["time_opt"]).median() if len(rep_) else float("nan")
            cells += ["--" if no_opt else fmt_num(opt), fmt_num(best), fmt_time(t)]
            vals[f]["opt"].append(opt)
            vals[f]["best"].append(best)
            tag = _tag(m) + f
            M[f"PubOpt{tag}"] = "--" if no_opt else fmt_num(opt)
            M[f"PubBest{tag}"] = fmt_num(best)
            M[f"PubTime{tag}"] = fmt_time(t)
        rows.append(cells)
    cols = [list(c) for c in zip(*rows)]
    for j, f in enumerate(fams):
        cols[1 + 3 * j] = bold_best(cols[1 + 3 * j], vals[f]["opt"], "max")
        cols[2 + 3 * j] = bold_best(cols[2 + 3 * j], vals[f]["best"], "max")
    rows = [list(r) for r in zip(*cols)]
    for f in fams:
        M[f"PubScen{f}"] = f"{nfam[f]:,}".replace(",", "\\,")
    if pub is not None and "published" in pub and "group" in pub:
        lis = pub[pub["group"].astype(str).str.lower() == "lisbon"]
        if len(lis):
            M["PubLisbonInstances"] = str(lis["instance"].nunique())
    mid = set()
    names = [m for m, _ in spec]
    if len(names) > 1:
        mid.add(1)
    first_h = next((i for i, m in enumerate(names) if m in HEURISTICS), None)
    if first_h:
        mid.add(first_h)
    fam_names = {"B": "Family B", "C": "Family C (Lisbon)"}
    top = " & " + " & ".join(f"\\multicolumn{{3}}{{c}}{{{fam_names[f]}, {nfam[f]} instances}}" for f in fams) \
        + " \\\\ " + "".join(f"\\cmidrule(lr){{{2 + 3 * j}-{4 + 3 * j}}}" for j in range(len(fams))) + "\nMethod"
    header = [top] + [h for _ in fams for h in ("Opt.\\ (\\%)", "Best (\\%)", "Time (s)")]
    write_table(out / "tab_rq7.tex",
                "Families B and C, the rerostering benchmark of \\citet{wickert2019} and the Lisbon instances of "
                "\\citet{moz2004,moz2007}, with the methods of that literature run on the model of "
                "Section~\\ref{sec:model} on the same machine. Opt.\\ is the share of instances solved to proven "
                "optimality, on their own objective for IP-MP and FAIR; a restricted horizon of IP-W proves "
                "optimality only on the days it frees, so Opt.\\ is not given for it. Best is the share of "
                "instances where the repair reaches the best known cost under the weights of "
                "Section~\\ref{sec:model}, and Time the median time to the proven optimum for the exact methods "
                "and to the final repair for the heuristics.",
                "tab:rq7", "@{}l" + "c" * (3 * len(fams)) + "@{}", header, rows, midrules=mid - {0})


def _sev_label(kind: str, sev) -> str:
    """Patch 18: severity as the parameter of the disruption (Section 6.2)."""
    num = re.findall(r"\d+(?:\.\d+)?", str(sev))
    if not num:
        return str(sev).replace("%", "\\%")
    if kind == "demand" and "nurse" in str(sev):
        return "+" + str(sev)
    v = int(round(float(num[-1])))
    if kind == "demand":
        return f"+{v}\\%"
    if kind == "rule":
        return f"$-${v}"
    return f"{v}"


def tab_rq8(df: pd.DataFrame, out: Path, M: dict) -> None:
    a = df[(df["family"] == "A") & (df["method"] == "CG") & (df["disruption"] != "absence")].copy()
    if a.empty:
        return
    a["kind"] = [disruption_kind(d, s_) for d, s_ in zip(a["disruption"], a.get("severity", pd.Series("", index=a.index)))]
    names = {"demand": "Demand increase", "dayoff": "Day-off request", "shift": "Shift-type request",
             "weekend": "Weekend-off request", "rule": "Consecutive-day cap", "nights": "Night cap"}
    rows, mids = [], set()
    for d in ["demand", "dayoff", "shift", "weekend", "rule", "nights"]:
        g0 = a[a["kind"] == d]
        if g0.empty:
            continue
        if d == "demand" and "severity" in g0:
            # patch 19: minima are at most 10 and the increase is rounded up, so +5% and +10% are the same
            # disruption (one more nurse on every shift with a positive minimum); +20% adds two where the minimum
            # exceeds five. The levels are reported as what they are.
            def _dem(s_):
                num = re.findall(r"\d+(?:\.\d+)?", str(s_))
                return "1 nurse" if (num and float(num[-1]) <= 10) else "1 or 2 nurses"
            g0 = g0.assign(severity=g0["severity"].map(_dem))
        if rows:
            mids.add(len(rows))
        first = True
        if "severity" in g0 and g0["severity"].notna().any():
            def _sev_key(kv, desc=(d == "nights")):
                num = re.findall(r"\d+(?:\.\d+)?", str(kv[0]))
                v = float(num[-1]) if num else 0.0
                return -v if desc else v  # mild to severe: a night cap of 4 is milder than 2
            groups = sorted(g0.groupby("severity", sort=False), key=_sev_key)
        else:
            groups = [("--", g0)]
        for sev, g in groups:
            absorbed = 100.0 * (g["cost"].fillna(np.inf) <= 1e-9).mean()
            infeas = 100.0 * (g["status"] == "infeasible").mean()
            rep_ = g[g["has_repair"]]
            tgt = 100.0 * (rep_["targets_given_up"].fillna(0) > 0).mean() if len(rep_) else float("nan")
            rows.append([names[d] if first else "", _sev_label(d, sev), f"{len(g)}", fmt_num(absorbed),
                         fmt_num(infeas), fmt_num(tgt), fmt_num(rep_["cost"].median(), 0),
                         fmt_time(g["time_opt"].median()),
                         fmt_num(g["mus1_size"].median(), 0) if "mus1_size" in g else "--"])
            first = False
        M[f"Absorbed{d.capitalize()}"] = fmt_num(100.0 * (g0["cost"].fillna(np.inf) <= 1e-9).mean())
        M[f"Infeas{d.capitalize()}"] = fmt_num(100.0 * (g0["status"] == "infeasible").mean())
    write_table(out / "tab_rq8.tex",
                "Other disruption types on Family A. Absorbed is the share of scenarios that need no change at "
                "all, and Infeas.\\ the share that are hard infeasible; Tgt is the share of the repairs that give up "
                "at least one staffing target, Cost the median weighted cost of the repairs, CG time the median time to the proven optimum or to the proof of infeasibility, and "
                "MUS size the median size of the first MUS. The scenarios of the three severities of a type are drawn "
                "independently, so a row is not a stronger version of the row above; Table~\\ref{tab:rq8p} gives "
                "paired scenarios. For the demand increase, minima are at most ten and the increase is rounded up, "
                "so the levels of 5 and 10 per cent are the same disruption, one more nurse on every shift with a "
                "positive minimum over three days, and are merged; the level of 20 per cent adds two nurses where "
                "the minimum exceeds five.", "tab:rq8", "@{}llccccccc@{}",
                ["Disruption", "Severity", "Scenarios", "Absorbed (\\%)", "Infeas.\\ (\\%)", "Tgt (\\%)",
                 "Cost", "CG time (s)", "MUS size"], rows, midrules=mids or None)


def tab_rq9(df: pd.DataFrame, out: Path, M: dict) -> None:
    """Ablations and the window variant, each compared with CG on the same scenarios."""
    a = df[(df["family"] == "A") & (df["disruption"] == "absence")]
    present = [(m, lab) for m, lab in ABLATIONS if m in set(a["method"])]
    if len(present) < 2 or "CG" not in {m for m, _ in present}:
        return
    # patch 17: every variant is compared on the scenarios where all of them were run
    common = None
    for m, _ in present:
        keys = set(a[a["method"] == m]["skey"])
        common = keys if common is None else common & keys
    if common:
        a = a[a["skey"].isin(common)]
    n_scen = a["skey"].nunique()
    cg = a[(a["method"] == "CG") & (a["status"] == "optimal")].set_index("skey")
    rows = []
    for m, lab in present:
        s_ = a[a["method"] == m].set_index("skey")
        o = s_[s_["status"] == "optimal"]
        opt = 100.0 * len(o) / n_scen
        ratio = "--"
        if m != "CG":
            both = o.index.intersection(cg.index)
            if len(both):
                r = (o.loc[both, "time_opt"] / cg.loc[both, "time_opt"].clip(lower=1e-3)).dropna()
                if len(r):
                    ratio = fmt_num(r.median(), 2)
                    tag = _tag(m)
                    M[f"AblRatio{tag}"] = ratio
                    M[f"Slower{tag}"] = fmt_num(100.0 * (r > 1.05).mean())
        q1 = s_["q1_s"] if "q1_s" in s_ and s_["q1_s"].notna().any() else (
            s_["time_mus1"] if "time_mus1" in s_ else pd.Series(dtype=float))
        cert = 100.0 * o["cert_mus"].fillna(0).clip(0, 1).mean() \
            if "cert_mus" in o and len(o) and o["cert_mus"].notna().any() else np.nan
        expl = np.nan
        if "lb_mus" in o and o["lb_mus"].notna().any():
            pos = o[o["cost"] > 0]
            if len(pos):
                expl = float((100.0 * pos["lb_mus"].clip(lower=0) / pos["cost"]).clip(upper=100).median())
        rows.append([lab, fmt_num(opt), fmt_time(o["time_opt"].median() if len(o) else np.nan), ratio,
                     fmt_time(s_["time_first"].median() if "time_first" in s_ else np.nan),
                     fmt_time(q1.median() if len(q1) else np.nan), fmt_num(cert), fmt_num(expl)])
        tag = _tag(m)
        M[f"AblOpt{tag}"] = fmt_num(opt)
        M[f"AblTime{tag}"] = fmt_time(o["time_opt"].median() if len(o) else np.nan)
        M[f"AblCert{tag}"] = fmt_num(cert)
        if "iterations" in o and len(o):
            M[f"AblIter{tag}"] = fmt_num(o["iterations"].median(), 0)
    write_table(out / "tab_rq9.tex",
                f"Ablation of CG on the {n_scen:,} absence scenarios of Family A. Each row removes one ingredient, "
                "except CG-W, which adds the window stratification of Section~\\ref{sec:windows}. Opt.\\ is the "
                "share of scenarios solved to proven optimality, Time the median time to the proven optimum over "
                "those scenarios, Ratio the median ratio of that time to the time of CG on the scenarios both "
                "solve, First repair and First MUS the median times to the first repair and to the first "
                "explanation, and the last two columns are those of Table~\\ref{tab:rq2}.",
                "tab:rq9", "@{}lccccccc@{}",
                ["Variant", "Opt.\\ (\\%)", "Time (s)", "Ratio", "First repair (s)", "First MUS (s)",
                 "Certified by MUSes (\\%)", "Explained (\\%)"], rows, midrules={1})


QNAME = {"q1_s": "Why", "q2_s": "Cheapest", "q3_s": "Forced", "q4_s": "WhyNot"}


def hard_infeasible(df: pd.DataFrame) -> set:
    """Absence scenarios whose rules alone cannot be satisfied, as proved by one of the exact methods."""
    a = df[df["disruption"] == "absence"]
    return set(a[a["method"].isin(["CG", "CPD", "MIP-H", "MIP-S"]) & (a["status"] == "infeasible")]["skey"])


def _answers_of(a: pd.DataFrame, m: str) -> pd.DataFrame | None:
    """Rows that hold the answer times of approach m: CG answers itself; an integer program answers through
    the pipeline MIP-SEQ run with the same solver; the other approaches answer no question."""
    if m == "CG":
        src = a[a["method"] == "CG"]
    elif m in ("MIP-G", "MIP-H", "MIP-S"):
        src = a[a["method"] == "MIP-SEQ-" + m[-1]]
    else:
        return None
    if src.empty or not any(q in src and src[q].notna().any() for q in QCOLS):
        return None
    return src.set_index("skey")


def tab_practice(df: pd.DataFrame, out: Path, M: dict, family: str, lit_solver: str | None,
                 ipw_best: str | None) -> list[str]:
    """RQ2: CG against what is done without constraint programming, on the scenarios where every approach of
    the table was run. Returns the approaches shown."""
    a = df[(df["family"] == family) & (df["disruption"] == "absence")]
    present = set(a["method"])
    spec = [(m, lab) for m, lab in PRACTICE if m in present]
    if lit_solver is None:
        spec = [(m, lab) for m, lab in spec if m not in ("IP-W", "IP-MP", "FAIR")]
    if "CG" not in present or not any(m in ("MIP-G", "MIP-H", "MIP-S", "VND-G") for m, _ in spec):
        return []
    keys = set(a[a["method"] == "CG"]["skey"])
    for m, _ in spec:
        keys &= set(a[a["method"] == m]["skey"])
    n_run, keys = len(keys), keys - hard_infeasible(a)      # no repair exists for the latter
    if len(keys) < 5:
        return []
    a = a[a["skey"].isin(keys)]
    n = len(keys)
    order = sorted(keys)
    rows, vals = [], {k: [] for k in ["unres", "opt", "gap", "time"] + QCOLS}
    mid = set()
    for m, lab in spec:
        if m in ("MIP-G", "MIP-H", "MIP-S", "IP-W") and not any(r[0].startswith("Integer") or r[0].startswith("IP")
                                                                  for r in rows):
            mid.add(len(rows))
        if m == "CG":
            mid.add(len(rows))
        s_ = a[a["method"] == m].set_index("skey")
        rep_ = s_[s_["has_repair"]]
        unres = 100.0 * (1 - len(rep_) / n)
        heur = m in HEURISTICS
        opt = float("nan") if heur else 100.0 * (s_["status"] == "optimal").sum() / n
        gap = rep_["gap"].median() if len(rep_) else float("nan")
        tgt = 100.0 * (rep_["targets_given_up"].fillna(0) > 0).mean() if len(rep_) else float("nan")
        t = (rep_["time_best"] if heur else rep_["time_opt"]).median() if len(rep_) else float("nan")
        src = _answers_of(a, m)
        qv, qcells = {}, []
        for q in QCOLS:
            if src is None or q not in src:
                qv[q] = float("nan")
                qcells.append("--")
                continue
            tq = pd.to_numeric(src[q], errors="coerce").reindex(order).fillna(np.inf).to_numpy(dtype=float)
            med = float(np.median(tq))
            qv[q] = med
            qcells.append(fmt_time(med) if np.isfinite(med) else "t.l.")
        if src is not None:
            allq = np.isfinite(pd.concat([pd.to_numeric(src[q], errors="coerce").reindex(order) for q in QCOLS
                                          if q in src], axis=1).fillna(np.inf)).all(axis=1)
            all4 = fmt_num(100.0 * allq.mean())
        else:
            all4 = "--"
        name = lab
        if m == "IP-W":
            name = f"IP-W, {IPW_NAMES.get(ipw_best, 'best horizon')}"
        if m in ("IP-W", "IP-MP", "FAIR") and lit_solver:
            name += f" ({MIP_NAMES[lit_solver]})"
        rows.append([name, fmt_num(unres), "--" if heur else fmt_num(opt), fmt_num(gap, 2), fmt_time(t)]
                    + qcells + [all4])
        for k, v in [("unres", unres), ("opt", opt), ("gap", gap), ("time", t)] + list(qv.items()):
            vals[k].append(v)
        tag = _tag(m) + family
        M[f"PracUnres{tag}"] = fmt_num(unres)
        M[f"PracOpt{tag}"] = "--" if heur else fmt_num(opt)
        M[f"PracGap{tag}"] = fmt_num(gap, 2)
        M[f"PracTgt{tag}"] = fmt_num(tgt)
        M[f"PracTime{tag}"] = fmt_time(t)
        for q in QCOLS:
            M[f"Prac{QNAME[q]}{tag}"] = fmt_time(qv[q]) if np.isfinite(qv[q]) else "--"
        M[f"PracAll{tag}"] = all4
    M[f"PracScen{family}"] = f"{n:,}".replace(",", "\\,")
    cols = list(zip(*rows))
    cols = [list(c) for c in cols]
    cols[1] = bold_best(cols[1], vals["unres"], "min")
    cols[2] = bold_best(cols[2], vals["opt"], "max")
    for j, q in enumerate(QCOLS):
        finite = [v if np.isfinite(v) else float("nan") for v in vals[q]]
        cols[5 + j] = bold_best(cols[5 + j], finite, "min")
    rows = [list(r) for r in zip(*cols)]
    fam_txt = f"Family {family}" + (" (Lisbon)" if family == "C" else "")
    write_table(out / f"tab_practice{'' if family == 'A' else '_' + family.lower()}.tex",
                f"Approaches without constraint programming and CG on {fam_txt}, on the {n:,} "
                f"{'feasible ' if n < n_run else ''}absence "
                "scenarios where every approach was run. Unres.\\ is the share of scenarios without a repair "
                "that meets the rules, Opt.\\ the share solved to proven optimality (for IP-W and IP-MP, on their "
                "own objective), Gap the median gap to the best known cost over the repairs returned, Repair the median time to the proven "
                "optimum for the exact approaches and to the final repair for the heuristics, and Q1 to Q4 the median "
                "times to answer the four questions of Table~\\ref{tab:artifacts} (why the roster must change, the "
                "cheapest repair and the next ones, the forced changes, why not an alternative), t.l.\\ when more "
                "than half of the scenarios reach the time limit. An integer program answers through the pipeline of "
                "Section~\\ref{sec:exp-methods}, which re-solves the program once per question it asks. All is the share "
                "of scenarios in which the four questions are answered.",
                f"tab:practice{'' if family == 'A' else '-' + family.lower()}", "@{}l" + "c" * 9 + "@{}",
                ["Approach", "Unres.\\ (\\%)", "Opt.\\ (\\%)", "Gap (\\%)", "Repair (s)", "Q1 (s)", "Q2 (s)",
                 "Q3 (s)", "Q4 (s)", "All (\\%)"], rows, midrules=mid - {0})
    return [m for m, _ in spec]


def fig_practice(df: pd.DataFrame, out: Path, label: str | None) -> list[str]:
    """RQ2 figure: for each question, the share of scenarios answered within t seconds (all families pooled),
    CG against the pipelines of integer programming."""
    a = df[df["disruption"] == "absence"]
    pipes = [m for m in ["MIP-SEQ-G", "MIP-SEQ-H", "MIP-SEQ-S"] if m in set(a["method"])]
    if not pipes or "CG" not in set(a["method"]):
        return []
    keys = set(a[a["method"] == "CG"]["skey"])
    for m in pipes:
        keys &= set(a[a["method"] == m]["skey"])
    keys -= hard_infeasible(a)
    if len(keys) < 5:
        return []
    order = sorted(keys)
    names = {"q1_s": "Q1 why", "q2_s": "Q2 repairs", "q3_s": "Q3 forced", "q4_s": "Q4 why not"}
    lab_of = {"CG": PROPOSED, "MIP-SEQ-G": "integer program, Gurobi", "MIP-SEQ-H": "integer program, HiGHS",
              "MIP-SEQ-S": "integer program, SCIP"}
    methods = ["CG"] + pipes
    fig, axes = plt.subplots(1, 4, figsize=(FIG_W, 2.2), sharey=True, constrained_layout=True)
    tmax = 1.0
    curves = {}
    for m in methods:
        src = a[a["method"] == m].set_index("skey")
        for q in QCOLS:
            t = pd.to_numeric(src[q], errors="coerce").reindex(order).fillna(np.inf).to_numpy(dtype=float) \
                if q in src else np.full(len(order), np.inf)
            curves[(m, q)] = np.sort(t)
            if np.isfinite(t).any():
                tmax = max(tmax, float(np.nanmax(t[np.isfinite(t)])))
    grid = np.logspace(-2, math.log10(tmax * 1.2), 300)
    for ax, q in zip(axes, QCOLS):
        for m in methods:
            t = curves[(m, q)]
            share = [(t <= g).mean() for g in grid]
            st = style_of(m)
            ax.plot(grid, share, color=st["color"], linestyle=st["linestyle"], linewidth=1.6,
                    path_effects=casing(st["color"]))
            idx = np.linspace(0, len(grid) - 1, 6).astype(int)
            ax.plot(grid[idx], np.array(share)[idx], linestyle="none", marker=st["marker"], color=st["color"],
                    markeredgecolor=INK, markeredgewidth=0.6, markersize=4.5)
        ax.set_xscale("log")
        ax.set_ylim(0, 1.02)
        ax.set_title(names[q], loc="left", color=INK)
        ax.set_xlabel("time (s)")
    axes[0].set_ylabel("share of scenarios answered")
    handles = []
    for m in methods:
        st = style_of(m)
        handles.append(Line2D([], [], color=st["color"], linestyle=st["linestyle"], marker=st["marker"],
                              markeredgecolor=INK, markeredgewidth=0.6, markersize=5, linewidth=1.6,
                              path_effects=casing(st["color"]), label=lab_of[m]))
    fig.legend(handles=handles, loc="outside lower center", ncol=len(handles), frameon=False)
    stamp(fig, label)
    fig.savefig(out / "practice.pdf")
    plt.close(fig)
    return [f"practice: {len(order)} scenarios, pipelines {', '.join(pipes)}"]


def tab_coverage(df: pd.DataFrame, out: Path, M: dict) -> None:
    a = df[(df["family"] == "A") & (df["disruption"] == "absence") & (df["method"] == "CG")]
    qs = [("q1_s", "Why must the roster change?"), ("q2_s", "What is the cheapest repair, what else?"),
          ("q3_s", "Which changes are forced?"), ("q4_s", "Why not my alternative?")]
    if a.empty or not any(q in a and a[q].notna().any() for q, _ in qs):
        return
    rows = []
    for q, lab in qs:
        t = a[q] if q in a else pd.Series(np.nan, index=a.index)
        cells = []
        for lim in (2, 5, 30):
            share = 100.0 * (t.fillna(np.inf) <= lim).mean()
            cells.append(fmt_num(share))
            M["Cov" + QNAME[q] + {2: "Two", 5: "Five", 30: "Thirty"}[lim]] = fmt_num(share)
        rows.append([lab] + cells)
    write_table(out / "tab_coverage.tex",
                "Question coverage on Family A, as the share of the absence scenarios in which each question of "
                "Table~\\ref{tab:artifacts} is answered within two, five and thirty seconds by CG.",
                "tab:coverage", "@{}lccc@{}", ["Question", "2 s (\\%)", "5 s (\\%)", "30 s (\\%)"], rows)


def fig_anytime(trace: pd.DataFrame | None, df: pd.DataFrame, out: Path, M: dict, label: str | None) -> None:
    """Two step curves over time (log scale) for Family A absence scenarios: share of scenarios with a first
    repair, and share of scenarios where the best known cost has been reached; targets of Section 4 marked."""
    if trace is None or not {"t", "ub", "method"} <= set(trace.columns):
        return
    tr = trace.copy()
    tr["method"] = tr["method"].map(_norm_method)
    tr = tr[tr["family"] == "A"]
    if "disruption" in tr:
        tr = tr[tr["disruption"].isin(["absence", "nan"])]
    tr["skey"] = tr["family"].astype(str) + "|" + tr["instance"].astype(str) + "|" + tr["scenario"].astype(str) \
        + "|absence"
    tr["t"] = pd.to_numeric(tr["t"], errors="coerce")
    tr["ub"] = pd.to_numeric(tr["ub"], errors="coerce")
    tr = tr.dropna(subset=["t", "ub"])
    best = df[df["has_repair"]].groupby("skey")["cost"].min()
    methods = [m for m in ["CG", "CG-W", "RC2", "CPD", "LNS", "VND"] if m in set(tr["method"])]
    if not methods:
        return
    scen = sorted(set(tr["skey"]) & set(best.index))
    if not scen:
        return
    grid = np.logspace(-2, math.log10(max(60.0, tr["t"].max())), 300)
    fig, axes = plt.subplots(1, 2, figsize=(FIG_W, 2.8), constrained_layout=True, sharey=True)
    for m in methods:
        g = tr[(tr["method"] == m) & tr["skey"].isin(scen)]
        first = g.groupby("skey")["t"].min().reindex(scen)
        hit = g[g["ub"] <= g["skey"].map(best) + 1e-9].groupby("skey")["t"].min().reindex(scen)
        st = style_of(m)
        for ax, ser in ((axes[0], first), (axes[1], hit)):
            v = ser.fillna(np.inf).to_numpy()
            y = [(v <= t).mean() for t in grid]
            ax.plot(grid, y, color=st["color"], linestyle=st["linestyle"], label=m, linewidth=1.6,
                    path_effects=casing(st["color"]))
            idx = np.linspace(0, len(grid) - 1, 7).astype(int)
            ax.plot(grid[idx], np.array(y)[idx], linestyle="none", marker=st["marker"], color=st["color"],
                    markeredgecolor=INK, markeredgewidth=0.6, markersize=4.5)
        tag = _tag(m)
        M[f"AnyFirst{tag}"] = fmt_num(100.0 * (first.fillna(np.inf) <= 2).mean())
        M[f"AnyBest{tag}"] = fmt_num(100.0 * (hit.fillna(np.inf) <= 30).mean())
    for ax, title, target in ((axes[0], "(a) first repair found", 2), (axes[1], "(b) best known cost reached", 30)):
        ax.set_xscale("log")
        ax.set_ylim(0, 1.02)
        ax.set_xlabel("time (s)")
        ax.set_title(title, loc="left", color=INK, pad=17)
        for x in (2, 5, 30):
            ax.axvline(x, color=INK2, linewidth=0.7, linestyle=":", zorder=0)
            ax.text(x, 1.015, f"{x} s", color=INK2, fontsize=7.5, va="bottom", ha="center",
                    transform=ax.get_xaxis_transform(), clip_on=False)
    axes[0].set_ylabel("share of scenarios")
    fig.legend(handles=legend_handles(methods), loc="outside lower center", ncol=len(methods), handlelength=2.2,
               columnspacing=1.0, frameon=False)
    stamp(fig, label)
    fig.savefig(out / "anytime.pdf")
    plt.close(fig)


# --------------------------------------------------------------------------------------
# Paired statistics
# --------------------------------------------------------------------------------------
def holm(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = np.argsort(pvals)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * pvals[i])
        adj[i] = min(1.0, running)
    return list(adj)


def paired_stats(df: pd.DataFrame, out: Path, M: dict, rng: np.random.Generator) -> pd.DataFrame:
    recs = []
    for fam in sorted(df["family"].unique()):
        sub = df[df["family"] == fam]
        cg = sub[(sub["method"] == "CG") & sub["has_repair"]].set_index("skey")
        for m in [x for x in RQ1_ORDER if x != "CG" and x in set(sub["method"])]:
            o = sub[(sub["method"] == m) & sub["has_repair"]].set_index("skey")
            both = cg.index.intersection(o.index)
            for metric in ["cost", "time_best"]:
                if len(both) < 6:
                    continue
                d = (o.loc[both, metric] - cg.loc[both, metric]).to_numpy(dtype=float)
                nz = d[np.abs(d) > 1e-12]
                if len(nz) < 6:
                    p, rbc = 1.0, 0.0
                else:
                    res = stats.wilcoxon(nz, alternative="two-sided", method="auto")
                    p = float(res.pvalue)
                    ranks = stats.rankdata(np.abs(nz))
                    rbc = (ranks[nz > 0].sum() - ranks[nz < 0].sum()) / ranks.sum()
                boot = np.median(rng.choice(d, size=(BOOT, len(d)), replace=True), axis=1)
                lo, hi = np.percentile(boot, [2.5, 97.5])
                recs.append(dict(family=fam, method=m, metric=metric, n=len(both), median_diff=float(np.median(d)),
                                 ci_lo=float(lo), ci_hi=float(hi), wins_cg=int((d > 1e-12).sum()),
                                 ties=int((np.abs(d) <= 1e-12).sum()), losses_cg=int((d < -1e-12).sum()),
                                 p=p, rank_biserial=float(rbc)))
    st = pd.DataFrame(recs)
    if st.empty:
        return st
    st["p_holm"] = np.nan
    for fam, idx in st.groupby("family").groups.items():
        st.loc[idx, "p_holm"] = holm(st.loc[idx, "p"].tolist())
    st.to_csv(out / "stats.csv", index=False)
    def diff(x: float, cost: bool) -> str:
        txt = f"{abs(x):,.0f}" if abs(x) >= 1000 else (f"{abs(x):.3g}" if cost else f"{abs(x):.2f}")
        sign = "$-$" if x < 0 and float(txt.replace(",", "")) > 0 else ""
        return sign + txt.replace(",", "\\,")

    rows = []
    for _, r in st.iterrows():
        c = r["metric"] == "cost"
        rbc = f"{abs(r['rank_biserial']):.2f}"
        rows.append([r["family"], r["method"], "cost" if c else "time (s)", f"{r['n']}",
                     f"{diff(r['median_diff'], c)} [{diff(r['ci_lo'], c)}, {diff(r['ci_hi'], c)}]",
                     f"{r['wins_cg']}/{r['ties']}/{r['losses_cg']}",
                     "$<$0.001" if r["p_holm"] < 1e-3 else f"{r['p_holm']:.3f}",
                     ("$-$" if r["rank_biserial"] < 0 and float(rbc) > 0 else "") + rbc])
    write_table(out / "supp_stats.tex",
                "Paired comparisons with CG, per family, on the scenarios where both methods return a repair, for the "
                "weighted cost of the repair and for the time until the method holds it. "
                "Diff.\\ is the median of (method $-$ CG) with a 95\\% bootstrap interval "
                f"({BOOT:,} resamples), W/T/L counts the scenarios where CG is better, equal or worse, $p$ is the "
                "Wilcoxon signed-rank test, Holm-corrected within the family, and $r$ the matched-pairs "
                "rank-biserial correlation (positive when CG is better).", "tab:supp-stats",
                "@{}lllccccc@{}", ["Family", "Method", "Metric", "$n$", "Diff.", "W/T/L", "$p$", "$r$"],
                rows)
    return st


# --------------------------------------------------------------------------------------
# Supplementary per-dataset table
# --------------------------------------------------------------------------------------
def _lt_heads(lines: list[str]) -> list[str]:
    """Longtable with the caption and label on the first page only, and a continued head on later pages,
    so that the label is defined once."""
    if "\\endhead" not in lines or "\\endfirsthead" in lines:
        return lines
    i0 = next(i for i, l in enumerate(lines) if l.startswith("\\begin{longtable}"))
    ih = lines.index("\\endhead")
    head = lines[i0 + 1:ih]
    rest = [l for l in head if not l.startswith("\\caption")]
    return lines[:i0 + 1] + head + ["\\endfirsthead", "\\caption[]{(continued)}\\\\"] + rest + lines[ih:]


def supp_per_dataset(df: pd.DataFrame, out: Path, with_time: bool = True) -> None:
    """with_time False (report made with --timing): no time column, since every time of the paper comes from the
    timing run, which is too small to give a median per dataset."""
    if "dataset" not in df:
        return
    if with_time:
        spec, what, head_t = "@{}lllrrrrr@{}", "the mean gap (\\%) and the median time (s)", " & Time"
    else:
        spec, what, head_t = "@{}lllrrrr@{}", "and the mean gap (\\%)", ""
    lines = [f"\\begin{{longtable}}{{{spec}}}",
             "\\caption{Results per dataset and method, with the number of scenarios, the number solved to proven "
             f"optimality, the mean cost{',' if with_time else ''} {what}.}}\\label{{tab:supp-dataset}}\\\\",
             "\\toprule", f"Family & Dataset & Method & Scen. & Opt. & Cost & Gap{head_t} \\\\", "\\midrule",
             "\\endhead"]
    for (fam, ds), g in df.groupby(["family", "dataset"]):
        for m in [x for x in RQ1_ORDER if x in set(g["method"])]:
            s = g[g["method"] == m]
            rep = s[s["has_repair"]]
            t_cell = f" & {fmt_time(rep['time_best'].median())}" if with_time else ""
            lines.append(f"{fam} & {str(ds).replace('_', chr(92) + '_')} & {m} & {s['skey'].nunique()} & {(s['status'] == 'optimal').sum()} & "
                         f"{fmt_num(rep['cost'].mean())} & {fmt_num(rep['gap'].mean(), 2)}{t_cell} \\\\")
        lines.append("\\midrule")
    lines += ["\\bottomrule", "\\end{longtable}"]
    (out / "supp_per_dataset.tex").write_text("\n".join(_lt_heads(lines)) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------------------
def supp_lisbon(results: Path, out: Path, M: dict) -> None:
    """Supplementary material: per Lisbon instance, the value published by Wickert et al. (their model) and the
    smallest number of changes under our rules R (IP-MP), from the Station's lisbon_mp_vs_pub.csv and
    lisbon_check.csv. Context only: the two models differ, so the list is never used as a comparison of methods."""
    src = next((d / "lisbon_mp_vs_pub.csv" for d in (results, results / "lisbon")
                if (d / "lisbon_mp_vs_pub.csv").exists()), None)
    if src is None:
        return
    t = pd.read_csv(src)
    t["ours"] = pd.to_numeric(t["ours"], errors="coerce")
    t["pub"] = pd.to_numeric(t["pub"], errors="coerce")
    valued = t[t["pub"].notna() & t["ours"].notna()]
    same = int((abs(valued["ours"] - valued["pub"]) <= 1e-9).sum())
    lower = int((valued["ours"] < valued["pub"] - 1e-9).sum())
    M["LisbonValued"] = str(len(valued))
    M["LisbonSame"] = str(same)
    M["LisbonLower"] = str(lower)
    chk = next((d / "lisbon_check.csv" for d in (results, results / "lisbon") if (d / "lisbon_check.csv").exists()),
               None)
    feas = {}
    if chk is not None:
        c = pd.read_csv(chk)
        if "complete_hard" in c:
            feas = dict(zip(c["base"], pd.to_numeric(c["complete_hard"], errors="coerce").fillna(1) == 0))
            ok = sum(1 for b in valued["base"] if feas.get(b, False))
            M["LisbonPubFeasible"] = str(ok)
    t = t.sort_values("base")
    t.to_csv(out / "lisbon_context.csv", index=False)
    lines = ["\\begin{longtable}{@{}lccc@{}}",
             "\\caption{Lisbon instances, context only. Published is the value of \\citet{wickert2019} under their "
             "own model (integer program, complete horizon), Rules $R$ the smallest number of changes under the rules "
             "of Section~\\ref{sec:model} (IP-MP), and Valid whether their published repair satisfies the rules "
             "$R$.}\\label{tab:supp-lisbon}\\\\",
             "\\toprule", "Instance & Published & Rules $R$ & Valid \\\\", "\\midrule", "\\endhead"]
    for _, r in t.iterrows():
        pubv = "--" if pd.isna(r["pub"]) else f"{r['pub']:.0f}"
        ours = "--" if pd.isna(r["ours"]) else f"{r['ours']:.0f}"
        val = "--" if not feas else ("yes" if feas.get(r["base"], False) else "no")
        lines.append(f"{str(r['base']).replace('_', chr(92) + '_')} & {pubv} & {ours} & {val} \\\\")
    lines += ["\\bottomrule", "\\end{longtable}"]
    (out / "lisbon_context.tex").write_text("\n".join(_lt_heads(lines)) + "\n", encoding="utf-8")


def supp_bases(results: Path, out: Path, M: dict) -> None:
    """Supplementary material: the published rosters of Family A (objective of the competition, bound, gap,
    hard violations reported by the official validator), from bases.csv written by the Station."""
    src = next((d / "bases.csv" for d in (results, results / "A") if (d / "bases.csv").exists()), None)
    if src is None:
        return
    b = pd.read_csv(src)
    b.columns = [str(c).strip().lower() for c in b.columns]
    if not {"base", "s0_objective", "s0_bound"} <= set(b.columns):
        print("warning: bases.csv lacks base, s0_objective or s0_bound; supplementary table skipped")
        return
    b["s0_objective"] = pd.to_numeric(b["s0_objective"], errors="coerce")
    b["s0_bound"] = pd.to_numeric(b["s0_bound"], errors="coerce")
    b["gap"] = 100.0 * (b["s0_objective"] - b["s0_bound"]) / np.maximum(b["s0_objective"].abs(), 1.0)
    b = b.sort_values("base")
    has_val = "validator_hard" in b
    if has_val:
        b["validator_hard"] = pd.to_numeric(b["validator_hard"], errors="coerce")
        M["BasesValidatorClean"] = str(int((b["validator_hard"] == 0).sum()))
    M["BasesN"] = str(len(b))
    if "s0_status" in b:
        M["BasesProvedOptimal"] = str(int((b["s0_status"].astype(str).str.lower() == "optimal").sum()))
    lines = ["\\begin{longtable}{@{}lrrr" + ("r" if has_val else "") + "@{}}",
             "\\caption{Published rosters of Family A, computed by CP-SAT in 300 seconds with eight threads under "
             "the rules of Section~\\ref{sec:model}. Objective is the weighted soft-constraint penalty of the "
             "competition, Bound the best bound proved by CP-SAT"
             + (", and Hard the number of hard-constraint violations reported by the official validator" if has_val
                else "") + ". A published roster stands for the roster that the ward has announced, so it needs "
             "to be valid, not optimal.}\\label{tab:supp-bases}\\\\",
             "\\toprule",
             "Base & Nurses & Objective & Bound" + (" & Hard" if has_val else "") + " \\\\",
             "\\midrule", "\\endhead"]
    for _, r in b.iterrows():
        nur = "--" if "nurses" not in b or pd.isna(r.get("nurses")) else f"{int(r['nurses'])}"
        cells = [str(r["base"]).replace("_", "\\_"), nur,
                 "--" if pd.isna(r["s0_objective"]) else f"{r['s0_objective']:,.0f}".replace(",", "\\,"),
                 "--" if pd.isna(r["s0_bound"]) else f"{r['s0_bound']:,.0f}".replace(",", "\\,")]
        if has_val:
            cells.append("--" if pd.isna(r["validator_hard"]) else f"{int(r['validator_hard'])}")
        lines.append(" & ".join(cells) + " \\\\")
    lines += ["\\bottomrule", "\\end{longtable}"]
    (out / "bases.tex").write_text("\n".join(_lt_heads(lines)) + "\n", encoding="utf-8")


def supp_timing_check(full: pd.DataFrame, tim: pd.DataFrame, out: Path, M: dict, n_timing: int) -> None:
    """Supplementary material: the timing run set against the full campaign on the scenarios of the timing run.
    Per method: paired scenarios, median time in each run (to the proven optimum for the exact methods and to the
    final repair for the heuristics, as in Table rq1), median ratio of the two times on the same scenario, and share
    of scenarios that end with the same status in both runs. Kendall's tau between the orderings of the methods by
    median time, over the methods with at least five paired scenarios."""
    from scipy.stats import kendalltau

    def prep(d: pd.DataFrame) -> pd.DataFrame:
        d = d.copy()
        d["t_rep"] = np.where(d["method"].isin(list(HEURISTICS)), d["time_best_clock"], d["time_opt_clock"])
        d["st"] = np.select([d["status"] == "optimal", d["has_repair"], d["status"] == "infeasible"],
                            ["optimal", "repair", "infeasible"], "none")
        return d[["skey", "method", "t_rep", "st"]]

    p = prep(full).merge(prep(tim), on=["skey", "method"], suffixes=("_f", "_t"))
    # only the methods whose times the paper reports (not the CP-SAT copies of the literature models replaced by
    # their integer programs, nor the unused Lisbon variants)
    p = p[~p["method"].astype(str).str.endswith("-CP") & ~p["method"].isin(["CG-U", "MIP-H-U"])]
    if p.empty:
        return
    known = list(RQ1_ORDER) + [a for a, _ in ABLATIONS] + ["MIP-H", "MIP-S", "MIP-G", "MIP-SEQ", "VND-G"]
    have = set(p["method"])
    order = list(dict.fromkeys([m for m in known if m in have] + sorted(have - set(known))))
    rows, med_f, med_t = [], [], []
    for m in order:
        g = p[p["method"] == m]
        tf, tt = g["t_rep_f"].median(), g["t_rep_t"].median()
        both = g["t_rep_f"].notna() & g["t_rep_t"].notna()
        ratio = (g.loc[both, "t_rep_t"] / g.loc[both, "t_rep_f"].clip(lower=1e-3)).median() if both.any() \
            else float("nan")
        same = 100.0 * (g["st_f"] == g["st_t"]).mean()
        name = {"MIP-SEQ-H": "MIP-SEQ"}.get(m, m)
        rows.append(f"{name} & {g['skey'].nunique()} & {fmt_time(tf)} & {fmt_time(tt)} & {fmt_num(ratio, 2)} & "
                    f"{fmt_num(same)} \\\\")
        if both.sum() >= 5 and pd.notna(tf) and pd.notna(tt):
            med_f.append(tf)
            med_t.append(tt)
    tau = float(kendalltau(med_f, med_t)[0]) if len(med_f) >= 3 else float("nan")
    both = p["t_rep_f"].notna() & p["t_rep_t"].notna()
    M["TimingCheckMethods"] = str(len(med_f))
    M["TimingCheckPairs"] = f"{len(p):,}".replace(",", "\\,")
    M["TimingCheckTau"] = "--" if math.isnan(tau) else f"{tau:.2f}"
    M["TimingCheckSameStatus"] = fmt_num(100.0 * (p["st_f"] == p["st_t"]).mean())
    M["TimingCheckRatio"] = fmt_num((p.loc[both, "t_rep_t"] / p.loc[both, "t_rep_f"].clip(lower=1e-3)).median(), 2)
    tau_txt = "--" if math.isnan(tau) else f"{tau:.2f}"
    lines = ["\\begin{longtable}{@{}lrrrrr@{}}",
             f"\\caption{{Timing run and full campaign on the {n_timing} scenarios of the timing run. For each "
             "method, Scen. is the number of these scenarios on which both runs ran the method, Full and Timing "
             "the median time in each run (to the proven optimum for the exact methods and to the final repair for "
             "the heuristics), both read on the clock of the method, that is without the construction times of "
             "Table~\\ref{tab:build}, Ratio the median over these scenarios of the time in "
             "the timing run divided by the time in the full campaign, and Same status the share of these "
             "scenarios that end with the same status in both runs (proven optimum, repair, proven infeasible or "
             f"no repair). Over the {len(med_f)} methods with at least five such scenarios, Kendall's $\\tau$ "
             f"between the orderings of the methods by median time is {tau_txt}.}}\\label{{tab:supp-timing}}\\\\",
             "\\toprule", "Method & Scen. & Full (s) & Timing (s) & Ratio & Same status (\\%) \\\\", "\\midrule",
             "\\endhead"] + rows + ["\\bottomrule", "\\end{longtable}"]
    (out / "timing_check.tex").write_text("\n".join(_lt_heads(lines)) + "\n", encoding="utf-8")
    p.to_csv(out / "timing_check.csv", index=False)


TIME_MACRO_PREFIXES = ("Cov", "CertRatioRaw", "SeqRatio", "AblRatio", "Slower", "AnyFirst", "AnyBest")
KEY_COLS = {"tab_rq8.tex": 2, "supp_stats.tex": 3}


def _is_time_header(h: str) -> bool:
    h = h.strip()
    return h.endswith("(s)") or h == "Ratio" or bool(re.fullmatch(r"\d+ s \(\\%\)", h))


def _plain(c: str) -> str:
    c = str(c).strip().removesuffix("$^{*}$")       # mark of the methods run on a subset
    m = re.fullmatch(r"\\textbf\{(.*)\}", c)
    return m.group(1) if m else c


def _time_row(name: str, row: list[str]) -> bool:
    if name == "tab_rq2.tex":
        return str(row[0]).strip().endswith("(s)")
    if name == "supp_stats.tex" and len(row) > 2:
        return "time" in str(row[2]).lower()
    return False


def _fill_keys(rows: list, kc: int) -> list:
    """Patch 18: leading label cells of each row, an empty cell taking the label of the row above, so that the
    continuation rows of a group (empty first cell) are matched to the right group."""
    prev, keys = [""] * kc, []
    for r in rows:
        key = [(_plain(r[j]) if j < len(r) else "") or prev[j] for j in range(kc)]
        prev = key
        keys.append(tuple(key))
    return keys


def merge_tables(full: dict, timing: dict, n_timing: int) -> dict:
    """Times from the timing run, everything else from the full campaign. Columns are matched by header (k-th
    occurrence of a repeated header to the k-th), rows by their leading label cells."""
    out = {}
    note = (f" Every time, and every share or ratio computed from times, comes from the timing run on its "
            f"{n_timing} scenarios (Section~\\ref{{sec:exp-setup}}).")
    for name, tf in full.items():
        tt = timing.get(name)
        kc = KEY_COLS.get(name, 1)
        hf = tf["header"]
        tcols = [j for j, h in enumerate(hf) if j >= kc and _is_time_header(h)]
        has_rows = any(_time_row(name, r) for r in tf["rows"])
        if not tcols and not has_rows:
            out[name] = tf
            continue
        pos_t = {}
        if tt is not None:
            seen = {}
            for j, h in enumerate(tt["header"]):
                k = seen.get(h, 0)
                pos_t[(h, k)] = j
                seen[h] = k + 1
        colmap, seen = {}, {}
        for j, h in enumerate(hf):
            k = seen.get(h, 0)
            seen[h] = k + 1
            if (h, k) in pos_t:
                colmap[j] = pos_t[(h, k)]
        trow = {}
        if tt is not None:
            for key, r in zip(_fill_keys(tt["rows"], kc), tt["rows"]):
                trow[key] = r
        rows = []
        for key, r in zip(_fill_keys(tf["rows"], kc), tf["rows"]):
            r = list(r)
            rt = trow.get(key)
            targets = range(kc, len(r)) if _time_row(name, r) else tcols
            for j in targets:
                jt = colmap.get(j)
                r[j] = rt[jt] if (rt is not None and jt is not None and jt < len(rt)) else "--"
            rows.append(r)
        t2 = dict(tf)
        t2["rows"] = rows
        t2["caption"] = tf["caption"].rstrip() + note
        out[name] = t2
    return out


def merge_macros(mf: dict, mt: dict, n_timing: int) -> dict:
    def is_time(k, v):
        return isinstance(v, TimeStr) or k.startswith(TIME_MACRO_PREFIXES)
    m = dict(mf)
    for k, v in mf.items():
        if is_time(k, v):
            m[k] = mt.get(k, "--")
    for k, v in mt.items():
        if is_time(k, v):
            m[k] = v
    m["TimingScenarios"] = str(n_timing)
    return m


def _add_followups(results: Path, expl: pd.DataFrame | None) -> pd.DataFrame | None:
    """Patch 17. The campaign writes the ranked alternatives and the why-not queries in alternatives.csv and
    whynot.csv (one row per alternative, one row per query). They are turned into rows of expl.csv (query alt3
    and whynot, algorithm CG) unless expl.csv already holds such rows."""
    import tempfile
    have = set()
    if expl is not None and "query" in expl:
        q = expl["query"].astype(str).str.lower()
        if q.str.startswith("alt").any():
            have.add("alt")
        if q.str.contains("not").any():
            have.add("whynot")
    keys = ["family", "dataset", "instance", "scenario", "disruption", "severity", "k", "L", "nurses", "days"]
    parts = []
    f = results / "alternatives.csv"
    if "alt" not in have and f.exists():
        a = pd.read_csv(f)
        if len(a) and "rank" in a:
            r = a[[c for c in keys if c in a]].copy()
            r["query"] = "alt3"
            r["algo"] = "CG"
            r["status"] = a["status"].astype(str).replace({"none": "none"}) if "status" in a else "optimal"
            r["size"] = pd.to_numeric(a["size"], errors="coerce") if "size" in a else np.nan
            r["time"] = pd.to_numeric(a["time"], errors="coerce") if "time" in a else np.nan
            r.loc[r["status"].isin(["none"]), "size"] = np.nan
            parts.append(r)
    f = results / "whynot.csv"
    if f.exists():
        w = pd.read_csv(f)
        if len(w) and "status_alpha" in w:
            if expl is not None and "query" in expl:
                # whynot.csv carries the cost of the proposal, which the rows of expl.csv do not
                expl = expl[~expl["query"].astype(str).str.lower().str.contains("not")]
            r = w[[c for c in keys if c in w]].copy()
            r["query"] = "whynot"
            r["algo"] = "CG"
            r["status"] = w["status"].astype(str).replace({"consistent": "none"})
            r["size"] = pd.to_numeric(w["size"], errors="coerce")
            r["locality_days"] = pd.to_numeric(w.get("locality_days"), errors="coerce")
            r["oracle_calls"] = pd.to_numeric(w.get("oracle_calls"), errors="coerce")
            r["cached"] = w["cache_hit"].map({True: 1, False: 0, "True": 1, "False": 0}) if "cache_hit" in w else np.nan
            ok = w["status_alpha"].isin(["optimal", "feasible"])
            r["cost_with_alpha"] = np.where(ok, pd.to_numeric(w["cost_alpha"], errors="coerce"), np.nan)
            # time of the answer: the MUS when the rules reject the proposal, the cost proof otherwise
            tm = pd.to_numeric(w["time_mus"], errors="coerce")
            tc = pd.to_numeric(w["time_cost"], errors="coerce")
            r["time"] = np.where(ok, tc.fillna(0) + tm.fillna(0), tm)
            # a proposal with no MUS but a finite cost is answered by its cost
            r.loc[(w["status"] == "consistent") & ok, "status"] = "ok"
            parts.append(r)
    if not parts:
        return expl
    with tempfile.TemporaryDirectory() as td:
        pth = Path(td) / "followups.csv"
        pd.concat(parts, ignore_index=True).to_csv(pth, index=False)
        extra = load_optional(pth, EXPL_KEYS)
    if extra is None:
        return expl
    if expl is None:
        return extra
    return pd.concat([expl, extra], ignore_index=True, sort=False)


EXCLUDED_INSTANCES = ("cur-Instance24",)


def load_results(results: Path) -> dict:
    runs = load_runs(results / "runs.csv")
    expl = load_optional(results / "expl.csv", EXPL_KEYS)
    if expl is None:
        expl = load_optional(results / "explanations.csv", EXPL_KEYS)
    expl = _build_expl(expl, results)
    expl = _add_followups(results, expl)
    forced_tab = load_optional(results / "forced.csv", ["family", "instance", "scenario", "element", "weight",
                                                         "core", "exact", "time_core", "time_exact"])
    pub = None
    for cand in ["published.csv", "published_lisbon.csv", "published_wickert2019.csv"]:
        for d in (results, results / "lisbon"):
            t = load_optional(d / cand, PUB_KEYS)
            if t is None or "published" not in t or "instance" not in t:
                continue
            t["published"] = pd.to_numeric(t["published"], errors="coerce")
            t = t[t["published"].notna()]
            if t.empty:
                continue
            if "group" not in t:
                t["group"] = np.where(t["family"].astype(str).str.upper().eq("C") if "family" in t else
                                      t["instance"].astype(str).str.lower().str.contains("lis|moz|lisbon"),
                                      "lisbon", "single")
            pub = t
            break
        if pub is not None:
            break
    trace = _build_trace(load_optional(results / "trace.csv", TRACE_KEYS), results)
    # patch 17: Curtois Instance24 needs more memory than the machine has (more than 22 GB for one integer
    # program or one SAT call), so none of the methods could be run on it; the few rows that exist are dropped
    # and the family is analysed on instances 1 to 23
    drop = tuple(f"{p}_" for p in EXCLUDED_INSTANCES)
    def keep(t):
        if t is None or "scenario" not in t:
            return t
        sc = t["scenario"].astype(str)
        gone = sc.str.startswith(drop)
        if gone.any():
            print(f"note: {int(gone.sum())} rows of {', '.join(EXCLUDED_INSTANCES)} left out (memory)")
        return t[~gone].reset_index(drop=True)
    runs, expl, forced_tab, trace = keep(runs), keep(expl), keep(forced_tab), keep(trace)
    return dict(runs=runs, expl=expl, forced=forced_tab, pub=pub, trace=trace)


def run_pass(results: Path, tab_dir: Path, fig_dir: Path, supp_dir: Path, label: str | None, seed: int,
             figs: str = "all", capture: bool = False, supp: bool = True, tdf: pd.DataFrame | None = None):
    """One analysis of one result folder. figs: all, time (figures made of times only) or nontime.
    Returns the processed runs, the macros, the captured tables (when capture) and the notes."""
    global _CAPTURE
    R = load_results(results)
    runs, expl, forced_tab, pub, trace = R["runs"], R["expl"], R["forced"], R["pub"], R["trace"]
    for d in (tab_dir, fig_dir, supp_dir):
        d.mkdir(parents=True, exist_ok=True)
    runs, lit_solver = prefer_mip(runs)
    runs = add_best_known(runs)
    runs_h = runs
    runs, ipw_best = pick_ipw(runs)
    if lit_solver:
        print(f"note: IP-W, IP-MP and FAIR reported as integer programs solved by {MIP_NAMES[lit_solver]}")
    M: dict[str, str] = {}
    n_invalid = int(runs["invalid_repair"].sum())
    M["InvalidRepairs"] = str(n_invalid)
    if n_invalid:
        print(f"warning: {n_invalid} repairs rejected by the checker (reported as failures)")
    _CAPTURE = {} if capture else None
    try:
        tab_families(runs, tab_dir, M)
        for fam in FAMILIES:
            tab_rq1(runs, tab_dir, M, ipw_best, family=fam,
                    exclude={"IP-W", "IP-MP", "FAIR"} if lit_solver else None)
            shown = tab_practice(runs, tab_dir, M, fam, lit_solver, ipw_best)
            if shown:
                print(f"practice table, family {fam}: {', '.join(shown)}")
        tab_rq2(runs, tab_dir, M)
        tab_rq3(expl, tab_dir, M)
        tab_rq3b(expl, runs, tab_dir, M)
        tab_rq5(runs, tab_dir, M)
        tab_rq6(runs, tab_dir, M, forced_tab)
        tab_rq7(runs_h, pub, tab_dir, M, lit_solver)
        tab_rq8(runs, tab_dir, M)
        tab_rq9(runs, tab_dir, M)
        tab_coverage(runs, tab_dir, M)
        paired_stats(runs, supp_dir, M, np.random.default_rng(seed))
        captured = dict(_CAPTURE) if capture else {}
    finally:
        _CAPTURE = None
    if supp:
        supp_per_dataset(runs, supp_dir, with_time=tdf is None)
        supp_lisbon(results, supp_dir, M)
        supp_bases(results, supp_dir, M)
    setup_style()
    notes = []
    if figs in ("all", "nontime"):
        notes += fig_profiles(runs, fig_dir, label, tdf=tdf)
        fig_mus_size(expl, runs, fig_dir, label)
    if figs in ("all", "time"):
        notes += fig_practice(runs, fig_dir, label)
        fig_scaling(runs, fig_dir, label)
        fig_anytime(trace, runs, fig_dir, M, label)
    if ipw_best:
        M["IPWBest"] = IPW_NAMES[ipw_best]
    if lit_solver:
        M["LitSolver"] = MIP_NAMES[lit_solver]
    return runs, M, captured, notes


# --------------------------------------------------------------------------------------
# Patch 18 (revision of 2026-12-21): statistics that account for the clustering of scenarios by base
# instance, the denominators of every table, and the paired severities of the other disruptions
# --------------------------------------------------------------------------------------
STAT_TIME = [  # (quantity, other method, its column, column of CG, pairs kept)
    ("Proven optimum", "CPD", "time_opt", "time_opt", "opt"),
    ("Proven optimum", "MIP-H", "time_opt", "time_opt", "opt"),
    ("Proven optimum", "CG-raw", "time_opt", "time_opt", "opt"),
    ("Q1, why the roster must change", "MIP-SEQ-H", "q1_s", "q1_s", "ans"),
    ("Q2, cheapest repair and next ones", "MIP-SEQ-H", "q2_s", "q2_s", "ans"),
    ("Q3, forced changes", "MIP-SEQ-H", "q3_s", "q3_s", "ans"),
    ("Q4, why not an alternative", "MIP-SEQ-H", "q4_s", "q4_s", "ans"),
    ("Repair, first explanation, forced set", "SEQ", "time_total", "q3_s", "seq"),
]
STAT_COST = [("Weighted cost", "LNS", "cost"), ("Changed nurse--days", "REOPT", "changes")]
STAT_LABEL = {"MIP-H": "integer program (HiGHS)", "MIP-SEQ-H": "integer programming pipeline",
              "CPD": "CPD", "CG-raw": "CG-raw", "SEQ": "SEQ", "LNS": "LNS", "REOPT": "REOPT"}
STAT_TAG = {"Q1, why the roster must change": "QOne", "Q2, cheapest repair and next ones": "QTwo",
            "Q3, forced changes": "QThree", "Q4, why not an alternative": "QFour"}


def _cluster_boot(x: np.ndarray, g: np.ndarray, rng: np.random.Generator, n: int = BOOT) -> np.ndarray:
    """Medians of x over n resamples of the clusters g (base instances), with replacement."""
    labels = pd.unique(g)
    arrs = [x[g == lab] for lab in labels]
    G = len(arrs)
    out = np.empty(n)
    for b in range(n):
        out[b] = np.median(np.concatenate([arrs[i] for i in rng.integers(0, G, size=G)]))
    return out


def _paired_row(x: np.ndarray, g: np.ndarray, rng: np.random.Generator) -> dict:
    """x: paired effect per scenario (log10 ratio or difference), g: base instance of each scenario."""
    boot = np.median(rng.choice(x, size=(BOOT, len(x)), replace=True), axis=1)
    cboot = _cluster_boot(x, g, rng)
    nz = x[np.abs(x) > 1e-12]
    if len(nz) >= 6:
        p_s = float(stats.wilcoxon(nz).pvalue)
        ranks = stats.rankdata(np.abs(nz))
        r = float((ranks[nz > 0].sum() - ranks[nz < 0].sum()) / ranks.sum())
    else:
        p_s, r = 1.0, 0.0
    cm = pd.Series(x).groupby(g).median().to_numpy()
    cnz = cm[np.abs(cm) > 1e-12]
    p_c = float(stats.wilcoxon(cnz).pvalue) if len(cnz) >= 6 else 1.0
    return dict(n=len(x), clusters=len(pd.unique(g)), med=float(np.median(x)),
                lo=float(np.percentile(boot, 2.5)), hi=float(np.percentile(boot, 97.5)),
                clo=float(np.percentile(cboot, 2.5)), chi=float(np.percentile(cboot, 97.5)),
                p_s=p_s, p_c=p_c, r=r, better=float((x > 1e-12).mean()))


def tab_stats(full: pd.DataFrame, tim: pd.DataFrame, out: Path, M: dict, rng: np.random.Generator) -> None:
    """Headline paired comparisons with CG, with scenario-level and base-instance-level uncertainty."""
    recs = []
    scopes = [("A", "Family A"), ("all", "All families")]
    for qty, m, c_o, c_cg, keep in STAT_TIME:
        for sc, sc_lab in scopes:
            d = tim[tim["disruption"] == "absence"]
            if sc != "all":
                d = d[d["family"] == sc]
            cg = d[d["method"] == "CG"].set_index("skey")
            o = d[d["method"] == m].set_index("skey")
            if cg.empty or o.empty or c_o not in o or c_cg not in cg:
                continue
            both = cg.index.intersection(o.index)
            a_ = pd.to_numeric(cg.loc[both, c_cg], errors="coerce")
            b_ = pd.to_numeric(o.loc[both, c_o], errors="coerce")
            ok = a_.notna() & b_.notna() & np.isfinite(a_) & np.isfinite(b_)
            if keep == "opt":
                ok &= (cg.loc[both, "status"] == "optimal") & (o.loc[both, "status"] == "optimal")
            if keep == "seq":
                ok &= o.loc[both, "status"] == "optimal"
            idx = both[ok.to_numpy()]
            if len(idx) < 6:
                continue
            x = np.log10(b_.loc[idx].clip(lower=0.01).to_numpy(dtype=float) /
                         a_.loc[idx].clip(lower=0.01).to_numpy(dtype=float))
            g = cg.loc[idx, "instance"].astype(str).to_numpy()
            rec = _paired_row(x, g, rng)
            rec.update(qty=qty, method=m, scope=sc_lab, kind="ratio",
                       agg=float(b_.loc[idx].median() / max(a_.loc[idx].median(), 0.01)))
            recs.append(rec)
            if m == "CPD" and sc == "A":
                M["StatRatioCpdA"] = fmt_num(10 ** rec["med"], 2)
            if qty in STAT_TAG:
                tag = STAT_TAG[qty] + ("A" if sc == "A" else "All")
                M[f"StatRatio{tag}"] = fmt_num(10 ** rec["med"], 0 if 10 ** rec["med"] >= 10 else 1)
                M[f"StatCIlo{tag}"] = fmt_num(10 ** rec["clo"], 0 if 10 ** rec["clo"] >= 10 else 1)
                M[f"StatCIhi{tag}"] = fmt_num(10 ** rec["chi"], 0 if 10 ** rec["chi"] >= 10 else 1)
                M[f"StatN{tag}"] = str(rec["n"])
                M[f"StatBases{tag}"] = str(rec["clusters"])
    a = full[(full["family"] == "A") & (full["disruption"] == "absence")]
    hi = set(a[a["method"].isin(["CG", "CPD", "MIP-H", "MIP-S"]) & (a["status"] == "infeasible")]["skey"])
    a = a[~a["skey"].isin(hi)]
    cg = a[(a["method"] == "CG") & a["has_repair"]].set_index("skey")
    for qty, m, c in STAT_COST:
        o = a[(a["method"] == m) & a["has_repair"]].set_index("skey")
        both = cg.index.intersection(o.index)
        if len(both) < 6:
            continue
        x = (pd.to_numeric(o.loc[both, c], errors="coerce") - pd.to_numeric(cg.loc[both, c], errors="coerce"))
        x = x.dropna()
        g = cg.loc[x.index, "instance"].astype(str).to_numpy()
        rec = _paired_row(x.to_numpy(dtype=float), g, rng)
        rec.update(qty=qty, method=m, scope="Family A", kind="diff", agg=np.nan)
        recs.append(rec)
        M[f"StatDiff{_tag(m)}A"] = fmt_num(rec["med"])
    if not recs:
        return
    st = pd.DataFrame(recs)
    st["p_s_holm"] = holm(st["p_s"].tolist())
    st["p_c_holm"] = holm(st["p_c"].tolist())
    st.to_csv(out / "stats_clustered.csv", index=False)

    def pfmt(v):
        return "$<$0.001" if v < 1e-3 else f"{v:.3f}"

    rows, mids, prev = [], set(), None
    for _, r in st.iterrows():
        if prev is not None and r["kind"] != prev:
            mids.add(len(rows))
        prev = r["kind"]
        if r["kind"] == "ratio":
            f = lambda v: fmt_num(10 ** v, 2 if 10 ** v < 10 else 0)
            eff = f(r["med"])
        else:
            f = lambda v: fmt_num(v, 1)
            eff = f(r["med"])
        rows.append([r["qty"], STAT_LABEL.get(r["method"], r["method"]), r["scope"],
                     f"{int(r['n'])} ({int(r['clusters'])})", eff, f"[{f(r['lo'])}, {f(r['hi'])}]",
                     f"[{f(r['clo'])}, {f(r['chi'])}]", pfmt(r["p_s_holm"]), pfmt(r["p_c_holm"]),
                     f"{r['r']:.2f}"])
    write_table(out / "tab_stats.tex",
                "Paired comparisons with CG that account for the clustering of scenarios by base instance. The "
                "upper block gives times, from the timing run, as the median over scenarios of the ratio (other "
                "method)/CG, so a value above one means that CG is faster; a pair is kept when both methods proved "
                "the optimum, or both answered the question within the limit. The lower block gives differences "
                "(other method $-$ CG) on the absence scenarios of Family A in the full campaign. $n$ is the number "
                "of pairs and, in brackets, of base instances. The intervals are 95\\% percentile intervals from "
                f"{BOOT:,} bootstrap resamples, of scenarios and of base instances (all scenarios of a resampled "
                "base instance kept together). $p$ is the Wilcoxon signed-rank test on the scenarios and on the "
                "medians per base instance, Holm-corrected over the table, and $r$ the matched-pairs "
                "rank-biserial correlation, positive when CG is better.",
                "tab:stats", "@{}lllccccccc@{}",
                ["Quantity", "Compared with", "Scope", "$n$ (bases)", "Median", "CI, scenarios", "CI, bases",
                 "$p$, scen.", "$p$, bases", "$r$"], rows, midrules=mids or None)


def tab_rq8p(results: Path, full: pd.DataFrame, out: Path, M: dict) -> None:
    """Patch 20: paired severities of the other disruptions (results/revision/p2_paired.csv), if present.

    Columns: base, kind (cap-cons, cap-night, demand, req-off, req-shift, req-weekend), severity, level (1 mild to
    3 severe, the stronger level extends the weaker one on the same base, day, nurses and days), status (optimal,
    feasible, timeout, hard_infeasible), cost, targets_missing, n_changes. The runs were made outside the timing
    run, so the table compares costs and never times.
    """
    f = results / "revision" / "p2_paired.csv"
    if not f.exists():
        return
    d = pd.read_csv(f)
    d.columns = [c.strip() for c in d.columns]
    need = {"base", "kind", "severity", "level", "status", "cost"}
    if not need <= set(d.columns):
        print("warning: p2_paired.csv lacks", ", ".join(sorted(need - set(d.columns))), "- table skipped")
        return
    d["kindn"] = [disruption_kind(str(k), "") for k in d["kind"]]
    d["kindn"] = d["kindn"].replace({"cap-cons": "rule", "cap-night": "nights"})
    st = d["status"].astype(str).str.lower()
    d["infeas"] = st.str.contains("infeasible")
    d["opt"] = st.eq("optimal")
    d["cost"] = pd.to_numeric(d["cost"], errors="coerce")
    d["rep"] = ~d["infeas"] & d["cost"].notna()
    d["tgt"] = pd.to_numeric(d.get("targets_missing", pd.Series(0, index=d.index)), errors="coerce").fillna(0) > 0
    d["chg"] = pd.to_numeric(d.get("n_changes", pd.Series(np.nan, index=d.index)), errors="coerce")
    names = {"demand": "Demand increase", "dayoff": "Day-off request", "shift": "Shift-type request",
             "weekend": "Weekend-off request", "rule": "Consecutive-day cap", "nights": "Night cap"}
    rows, mids = [], set()
    n_pairs = n_mono = 0
    excepts = []
    for k in ["demand", "dayoff", "shift", "weekend", "rule", "nights"]:
        g0 = d[d["kindn"] == k]
        if g0.empty:
            continue
        levels = sorted(g0["level"].unique())
        if k == "demand":
            # +5% and +10% are the same disruption (minima at most ten, increase rounded up): keep the first
            levels = [lv for lv in levels if lv != 2] if len(levels) == 3 else levels
        if rows:
            mids.add(len(rows))
        first = True
        for lv in levels:
            g = g0[g0["level"] == lv]
            sv = g["severity"].iloc[0]
            if k == "demand":
                lab = "+1 nurse" if float(sv) <= 10 else "+1 or 2 nurses"
            else:
                lab = _sev_label(k, sv)
            rp = g[g["rep"]]
            op = g[g["opt"]]
            rows.append([names[k] if first else "", lab, f"{len(g)}", fmt_num(100.0 * g["infeas"].mean()),
                         fmt_num(100.0 * (g["opt"] | g["infeas"]).mean()),
                         fmt_num(op["cost"].median(), 0) if len(op) else "--",
                         fmt_num(100.0 * rp["tgt"].mean()) if len(rp) else "--",
                         fmt_num(rp["chg"].median(), 0) if len(rp) else "--"])
            first = False
        # monotonicity on the bases whose every level is solved exactly (optimum proved or hard infeasible)
        for base, gb in g0.groupby("base"):
            gb = gb[gb["level"].isin(levels)].sort_values("level")
            if len(gb) != len(levels) or not (gb["opt"] | gb["infeas"]).all():
                continue
            vals = [np.inf if inf else c for inf, c in zip(gb["infeas"], gb["cost"])]
            n_pairs += 1
            if all(y >= x - 1e-9 for x, y in zip(vals, vals[1:])):
                n_mono += 1
            else:
                excepts.append(f"{k} {base} {vals}")
    M["PairedPairs"] = str(n_pairs)
    M["PairedMonotone"] = str(n_mono)
    M["PairedScen"] = str(len(d))
    M["PairedBases"] = str(d["base"].nunique())
    if excepts:
        print("paired severities, cost decreasing on:", "; ".join(excepts))
    write_table(out / "tab_rq8p.tex",
                "Other disruptions with paired severities on the 20 base instances of Family A. For every base "
                "instance and type, the three severities share the notification day and the nurses and days "
                "concerned, and a higher severity extends the lower one. Infeas.\\ is the share of scenarios that are "
                "hard infeasible, Exact the share solved exactly (optimum proved or infeasibility proved), Cost the "
                "median optimal cost, Tgt the share of repairs that give up a staffing target and Changes the median "
                "number of changes. These runs were made outside the timing run and are compared by cost only. As "
                "in Table~\\ref{tab:rq8}, the demand increases of 5 and 10 per cent are the same disruption and "
                "appear once.", "tab:rq8p", "@{}llcccccc@{}",
                ["Disruption", "Severity", "Scenarios", "Infeas.\\ (\\%)", "Exact (\\%)", "Cost", "Tgt (\\%)",
                 "Changes"], rows, midrules=mids or None)


def tab_weights(results: Path, out: Path, M: dict) -> None:
    """Patch 20: sensitivity of the repair and of the forced changes to the weights (results/revision/weights.csv).

    Written as a placeholder table until the file exists, so that the manuscript always compiles.
    """
    f = results / "revision" / "weights.csv"
    if not f.exists():
        (out / "tab_weights.tex").write_text(
            "\\begin{table}[t]\n\\centering\n\\caption{Sensitivity to the weights (pending).}\n"
            "\\label{tab:weights}\n\\tbd\n\\end{table}\n", encoding="utf-8")
        return
    tab_weights_data(pd.read_csv(f), out, M)


def tab_weights_data(w: pd.DataFrame, out: Path, M: dict) -> None:
    """One row per family and weighting W0..W4. Comparisons with W0 use the scenarios solved to optimality under
    both weightings; the forced changes use the scenarios whose exact test decided every change under both."""
    w = w.copy()
    w.columns = [c.strip() for c in w.columns]
    w["family"] = w["family"].astype(str).str[0]
    for c in ("W0_repair_optimal", "repair_optimal_under_W0", "same_targets"):
        w[c] = w[c].astype(str).str.lower().eq("true")
    w["opt"] = w["status"].astype(str).str.lower().eq("optimal")
    w["complete"] = pd.to_numeric(w["forced_undecided"], errors="coerce").fillna(1).eq(0)
    base = w[w["scheme"] == "W0"].set_index("scenario")
    w["opt0"] = w["scenario"].map(base["opt"]).fillna(False).astype(bool)
    w["complete0"] = w["scenario"].map(base["complete"]).fillna(False).astype(bool)
    rows, mids = [], set()
    nm = {"W0": "WZero", "W1": "WOne", "W2": "WTwo", "W3": "WThree", "W4": "WFour"}
    for F in ("A", "C"):
        gF = w[w["family"] == F]
        if gF.empty:
            continue
        if rows:
            mids.add(len(rows))
        first = True
        for sc in ("W0", "W1", "W2", "W3", "W4"):
            g = gF[gF["scheme"] == sc]
            if g.empty:
                continue
            pr = g[g["opt"] & g["opt0"]]
            cf = g[g["opt"] & g["opt0"] & g["complete"] & g["complete0"]]
            nch = pd.to_numeric(cf["n_changes"], errors="coerce").sum()
            forced = 100.0 * pd.to_numeric(cf["n_forced"], errors="coerce").sum() / nch if nch else np.nan
            if sc == "W0":
                ctrl = pd.to_numeric(g["jaccard_control"], errors="coerce").mean()
                rows.append([f"Family {F}" if first else "", sc, f"{len(g)}", fmt_num(100.0 * g["opt"].mean()),
                             "--", "--", fmt_num(forced), "--", "--", f"({fmt_num(ctrl, 2)})"])
                M[f"WeightsCtrl{F}"] = fmt_num(ctrl, 2)
            else:
                n0 = pd.to_numeric(cf["n_forced_W0"], errors="coerce").sum()
                kept = 100.0 * pd.to_numeric(cf["forced_kept"], errors="coerce").sum() / n0 if n0 else np.nan
                jf = pd.to_numeric(cf["jaccard_forced"], errors="coerce").mean()
                jc = pd.to_numeric(pr["jaccard_changes"], errors="coerce").mean()
                w0o = 100.0 * pr["W0_repair_optimal"].mean() if len(pr) else np.nan
                rows.append([f"Family {F}" if first else "", sc, f"{len(g)}", fmt_num(100.0 * g["opt"].mean()),
                             fmt_num(w0o), fmt_num(100.0 * pr["same_targets"].mean() if len(pr) else np.nan),
                             fmt_num(forced), fmt_num(kept), fmt_num(jf, 2), fmt_num(jc, 2)])
                M[f"WeightsWzeroOpt{nm[sc]}{F}"] = fmt_num(w0o)
                M[f"WeightsKept{nm[sc]}{F}"] = fmt_num(kept)
                M[f"WeightsJForced{nm[sc]}{F}"] = fmt_num(jf, 2)
                M[f"WeightsJChanges{nm[sc]}{F}"] = fmt_num(jc, 2)
            M[f"WeightsForced{nm[sc]}{F}"] = fmt_num(forced)
            first = False
        M[f"WeightsScen{F}"] = str(gF["scenario"].nunique())
    # pooled over A and C
    for sc in ("W1", "W2", "W3", "W4"):
        g = w[w["scheme"] == sc]
        pr = g[g["opt"] & g["opt0"]]
        cf = g[g["opt"] & g["opt0"] & g["complete"] & g["complete0"]]
        n0 = pd.to_numeric(cf["n_forced_W0"], errors="coerce").sum()
        M[f"WeightsWzeroOpt{nm[sc]}"] = fmt_num(100.0 * pr["W0_repair_optimal"].mean())
        M[f"WeightsKept{nm[sc]}"] = fmt_num(100.0 * pd.to_numeric(cf["forced_kept"], errors="coerce").sum() / n0)
        M[f"WeightsJForced{nm[sc]}"] = fmt_num(pd.to_numeric(cf["jaccard_forced"], errors="coerce").mean(), 2)
        M[f"WeightsJChanges{nm[sc]}"] = fmt_num(pd.to_numeric(pr["jaccard_changes"], errors="coerce").mean(), 2)
        M[f"WeightsSameTargets{nm[sc]}"] = fmt_num(100.0 * pr["same_targets"].mean())
    M["WeightsCtrl"] = fmt_num(pd.to_numeric(w["jaccard_control"], errors="coerce").mean(), 2)
    M["WeightsScen"] = str(w["scenario"].nunique())
    M["WeightsRuns"] = _cnt(len(w))
    M["WeightsIncomplete"] = _cnt((~w["complete"]).sum())
    M["WeightsExact"] = fmt_num(100.0 * w["opt"].mean())
    write_table(out / "tab_weights.tex",
                "Sensitivity of the repair and of the forced changes to the weights, on the absence scenarios of "
                "Family A used for the ablations and on Family C. W0 is the weighting of the study, W1 unit weights, "
                "W2 a stronger protection of days off, W3 a stronger protection of weekends and W4 random per-nurse "
                "preferences. Exact is the share of scenarios solved to optimality. The next columns compare each "
                "weighting with W0 on the scenarios solved to optimality under both. W0 opt.\\ is the share where the "
                "repair of W0 is still optimal, Same tgt the share with the same staffing targets given up, and "
                "Jac.\\ chg the mean Jaccard similarity of the sets of changes; for W0 this column gives, in "
                "parentheses, the similarity between two optimal repairs of W0 found with two seeds. Forced is the "
                "share of the changes that are forced, Kept the share of the changes forced under W0 that remain "
                "forced, and Jac.\\ forced the mean Jaccard similarity of the forced sets, on the scenarios whose exact "
                "test decided every change under both weightings.", "tab:weights", "@{}llcccccccc@{}",
                ["", "Weights", "Scenarios", "Exact (\\%)", "W0 opt.\\ (\\%)", "Same tgt (\\%)", "Forced (\\%)",
                 "Kept (\\%)", "Jac.\\ forced", "Jac.\\ chg"], rows, midrules=mids or None)


def peak_memory(results: Path, out: Path, M: dict) -> None:
    """Patch 20: peak memory of the three solver calls (results/revision/peak_memory.csv), measured alone on the
    machine on 30 scenarios of the timing run: first call of the feasibility oracle of CG (SAT), the optimisation
    oracle (CP-SAT, as in CPD) and HiGHS (as in MIP-H). Peak of the whole process, Python and instance included."""
    f = results / "revision" / "peak_memory.csv"
    if not f.exists():
        return
    m = pd.read_csv(f)
    m["F"] = m["family"].astype(str).str[0]
    for c in ("peak_rss_mb", "wall_s", "cpu_s"):
        m[c] = pd.to_numeric(m[c], errors="coerce")
    key = {"SAT": "SAT", "CP-SAT": "CP", "HiGHS": "HiGHS"}
    lab = {"SAT": "Feasibility oracle of CG (SAT, first call)", "CP-SAT": "Optimisation oracle (CP-SAT, as in CPD)",
           "HiGHS": "Integer program (HiGHS, as in MIP-H)"}
    rows, mids = [], set()
    for meth in ("SAT", "CP-SAT", "HiGHS"):
        g0 = m[m["method"] == meth]
        if g0.empty:
            continue
        k = key[meth]
        M[f"Mem{k}"] = fmt_num(g0["peak_rss_mb"].median(), 0)
        abc = g0[g0["F"].isin(list("ABC"))]
        M[f"MemMaxABC{k}"] = fmt_num(abc["peak_rss_mb"].max(), 0)
        M[f"MemMax{k}"] = fmt_num(g0["peak_rss_mb"].max(), 0)
        if rows:
            mids.add(len(rows))
        first = True
        for F in "ABCD":
            g = g0[g0["F"] == F]
            if g.empty:
                continue
            rows.append([lab[meth] if first else "", F, f"{len(g)}", fmt_num(g["peak_rss_mb"].median(), 0),
                         fmt_num(g["peak_rss_mb"].max(), 0), fmt_num(g["wall_s"].median(), 2),
                         fmt_num(g["cpu_s"].median(), 2), fmt_num((g["cpu_s"] / g["wall_s"]).max(), 1)])
            first = False
    M["MemScen"] = str(m["scenario"].nunique())
    for F in "ABCD":
        M[f"MemScen{F}"] = str(m.loc[m["F"] == F, "scenario"].nunique())
    h = m[(m["method"] == "HiGHS") & (m["F"] == "D")]
    r = (h["cpu_s"] / h["wall_s"])
    big = r[h["wall_s"] > 10]
    M["MemHighsRatioLo"] = fmt_num(big.min(), 0) if len(big) else "--"
    M["MemHighsRatioHi"] = fmt_num(big.max(), 0) if len(big) else "--"
    write_table(out / "memory.tex",
                "Peak memory of the three solver calls that dominate it, measured alone on the machine on "
                f"{m['scenario'].nunique()} scenarios of the timing run. Peak is the peak resident memory of the whole "
                "process in MB, Python and instance included; Wall and CPU are the median wall-clock and process "
                "times in seconds, and CPU/wall the largest ratio of the two. CP-SAT runs with eight workers. The "
                "integer programs are set to one thread, and the ratios of about six to seven on the calls of HiGHS "
                "that last more than ten seconds, all on the largest instances of Family D, show that it used several "
                "cores there despite this setting; on calls shorter than a second the ratio mostly reflects the "
                "resolution of the process clock.", "tab:supp-memory", "@{}llcccccc@{}",
                ["Solver call", "Family", "Scenarios", "Peak, median", "Peak, max", "Wall (s)", "CPU (s)", "CPU/wall"],
                rows, midrules=mids or None)


def _cnt(x) -> str:
    return f"{int(x):,}".replace(",", "\\,")


def revision_macros(results: Path, M: dict) -> None:
    """Patch 20: macros of the consistency checks of the revision (results/revision/*.csv), when present."""
    rv = results / "revision"
    f = rv / "oracle_xval.csv"
    if f.exists():
        x = pd.read_csv(f)
        ok = {"SAT", "UNSAT"}
        both = x["sat_status"].isin(ok) & x["cp_status"].isin(ok)
        M["XvalScen"] = _cnt(x["scenario"].nunique())
        M["XvalQueries"] = _cnt(len(x))
        M["XvalDecided"] = _cnt(both.sum())
        M["XvalAgree"] = _cnt((both & (x["sat_status"] == x["cp_status"])).sum())
        M["XvalDisagree"] = _cnt((both & (x["sat_status"] != x["cp_status"])).sum())
        M["XvalUndecided"] = _cnt((~both).sum())
        r_all = x["sat_roster_ok"].notna().sum() + x["cp_roster_ok"].notna().sum()
        r_ok = (x["sat_roster_ok"].astype(str) == "True").sum() + (x["cp_roster_ok"].astype(str) == "True").sum()
        M["XvalRosters"], M["XvalRostersOK"] = _cnt(r_all), _cnt(r_ok)
        fam = x["family"].astype(str).str[0]
        for F in "ABCD":
            M[f"XvalScen{F}"] = _cnt(x.loc[fam == F, "scenario"].nunique())
    f = rv / "checker_agreement.csv"
    if f.exists():
        c = pd.read_csv(f)
        eq = c["equal"].astype(str)
        M["CheckerRuns"] = _cnt(len(c))
        M["CheckerDeclared"] = _cnt(c["equal"].notna().sum())
        M["CheckerEqual"] = _cnt((eq == "True").sum())
        M["CheckerUnequal"] = _cnt((eq == "False").sum())
        M["CheckerNoDeclared"] = _cnt(c["equal"].isna().sum())
        M["CheckerInvalid"] = _cnt((c["valid"].astype(str) == "False").sum())
        inv = c.loc[c["valid"].astype(str) == "False", "method"].value_counts()
        M["CheckerInvalidMethods"] = ", ".join(inv.index.astype(str)) if len(inv) else "none"
    f = rv / "core_audit.csv"
    if f.exists():
        a = pd.read_csv(f)
        if "run" in a:
            a = a[a["run"].astype(str) == "full"]
        a["F"] = a["family"].astype(str).str[0]
        a["kind"] = a["which"].astype(str).str.replace(r"_\d+$", "", regex=True)
        empty = a["note"].astype(str).str.startswith("empty core")
        M["CoreEmpty"] = _cnt(empty.sum())
        # an empty core (the rules alone reject a why-not proposal) is trivially minimal: left out of the shares
        t = a[(a["unsat"].astype(str) == "True") & ~empty].copy()
        t["res"] = t["minimal"].astype(str).map({"True": "min", "False": "nonmin"}).fillna("undec")
        M["CoreTested"] = _cnt(len(t))
        M["CoreSatisfiable"] = _cnt((a["unsat"].astype(str) == "False").sum())
        M["CoreNotRebuilt"] = _cnt((a["note"].astype(str) == "not_reconstructible").sum())
        M["CoreUndecTests"] = _cnt(pd.to_numeric(t["n_undecided_tests"], errors="coerce").fillna(0).gt(0).sum())
        tagm = t[t["was_flagged_nonminimal"].astype(str) == "False"]
        tagc = t[t["was_flagged_nonminimal"].astype(str) == "True"]
        M["CoreTagMUS"], M["CoreTagMUSMin"] = _cnt(len(tagm)), _cnt((tagm["res"] == "min").sum())
        M["CoreTagCORE"], M["CoreTagCORENonmin"] = _cnt(len(tagc)), _cnt((tagc["res"] == "nonmin").sum())
        M["CoreTagCOREMin"] = _cnt((tagc["res"] == "min").sum())
        M["CoreTagCOREUndec"] = _cnt((tagc["res"] == "undec").sum())
        for kind, key in (("first", "First"), ("core", "All"), ("whynot", "WhyNot")):
            g = t[t["kind"] == kind]
            for F in "ABCD":
                gf = g[g["F"] == F]
                M[f"Core{key}Min{F}"] = fmt_num(100.0 * (gf["res"] == "min").mean()) if len(gf) else "--"
                M[f"Core{key}N{F}"] = _cnt(len(gf))
        M["CoreScenD"] = _cnt(a.loc[a["F"] == "D", "scenario"].nunique())
        inst = a.loc[a["F"] == "D", "scenario"].astype(str).str.extract(r"Instance(\d+)")[0].dropna().astype(int)
        M["CoreMaxInstD"] = str(int(inst.max())) if len(inst) else "--"


def tab_denominators(full: pd.DataFrame, tim: pd.DataFrame | None, out: Path, M: dict) -> None:
    """For every result table: scenarios considered, what is left out and why, and what the numbers are
    conditional on."""
    def n(x):
        return f"{x:,}".replace(",", "\\,")
    F = {f: full[full["family"] == f] for f in FAMILIES}
    nsc = {f: F[f]["skey"].nunique() for f in FAMILIES}
    allsc = full["skey"].nunique()
    ab = {f: F[f][F[f]["disruption"] == "absence"] for f in FAMILIES}
    hi = {f: set(ab[f][ab[f]["method"].isin(["CG", "CPD", "MIP-H", "MIP-S"]) &
                        (ab[f]["status"] == "infeasible")]["skey"]) for f in FAMILIES}
    cg = full[full["method"] == "CG"]
    opt = {f: cg[(cg["family"] == f) & (cg["status"] == "optimal")]["skey"].nunique() for f in FAMILIES}
    cgst = {f: cg[cg["family"] == f]["status"].value_counts().to_dict() for f in FAMILIES}
    t = tim if tim is not None else full
    tn = {f: t[t["family"] == f]["skey"].nunique() for f in FAMILIES}
    tab = {f: t[(t["family"] == f) & (t["disruption"] == "absence")]["skey"].nunique() for f in FAMILIES}
    a = ab["A"]
    abl = None
    for m, _ in ABLATIONS:
        k = set(a[a["method"] == m]["skey"])
        if k:
            abl = k if abl is None else abl & k
    def every(f):
        ks = set(ab[f][ab[f]["method"] == "CG"]["skey"])
        for m in ("GRD", "VND-G", "MIP-H", "MIP-S", "IP-W", "IP-MP", "FAIR"):
            ks &= set(ab[f][ab[f]["method"] == m]["skey"])
        return ks
    prac = every("A")
    prac_d = every("D")
    other = F["A"][F["A"]["disruption"] != "absence"]["skey"].nunique()

    def miss() -> str:
        inf = {f: cgst[f].get("infeasible", 0) for f in FAMILIES}
        late = {f: cgst[f].get("feasible", 0) + cgst[f].get("timeout", 0) for f in FAMILIES}
        lost = {f: nsc[f] - sum(cgst[f].values()) for f in FAMILIES}
        say = [("proved hard infeasible", inf), ("not proved within 60 s", late), ("no result", lost)]
        return "; ".join(f"{txt}: " + ", ".join(f"{f} {v}" for f, v in d.items() if v) for txt, d in say
                         if any(d.values()))

    rows = [
        ["Table~\\ref{tab:families}", "all scenarios of the four families",
         f"{n(allsc + 12)} released", "12 of instance 24 of Family D (memory)", f"{n(allsc)}", "--"],
        ["Table~\\ref{tab:rq1} and supplement", "absence scenarios, per family",
         f"A {n(len(set(a['skey'])))}, B {nsc['B']}, C {nsc['C']}, D {nsc['D']}",
         f"hard infeasible: A {len(hi['A'])}, D {len(hi['D'])}",
         f"A {n(len(set(a['skey'])) - len(hi['A']))}, B {nsc['B']}, C {nsc['C']}, D {nsc['D'] - len(hi['D'])}",
         "Opt.\\ and Unres.\\ over all, the other columns over the repairs returned. FM and VND ran on the "
         f"{len(prac)} scenarios of seed 0 of Family A, their shares are over those"],
        ["Table~\\ref{tab:horizon}", "absence scenarios of Family D", f"{nsc['D']}",
         f"hard infeasible: {len(hi['D'])}", f"{nsc['D'] - len(hi['D'])}",
         "times of the full campaign, on the clock of the search"],
        ["Table~\\ref{tab:practice}", "absence scenarios of Family A, seed 0, every approach run",
         f"{len(prac)}", "none", f"{len(prac)}; times on the {tab['A']} of the timing run",
         "Q1--Q4 medians over all, an unanswered question counted at the limit"],
        ["Tables~\\ref{tab:practice-c}, \\ref{tab:practice-b} and~\\ref{tab:practice-d}",
         "absence scenarios of Families C, B and D, every approach run",
         f"C {nsc['C']}, B {nsc['B']}, D {nsc['D']}",
         f"D: {nsc['D'] - len(prac_d)} without a run of every approach, {len(prac_d & hi['D'])} hard infeasible",
         f"C {len(every('C'))}, B {len(every('B'))}, D {len(prac_d - hi['D'])}; times on those of the timing run",
         "as Table~\\ref{tab:practice}"],
        ["Table~\\ref{tab:rq2}", "all scenarios, per family, CG proves the optimum",
         f"A {n(nsc['A'])}, B {nsc['B']}, C {nsc['C']}, D {nsc['D']}",
         miss(),
         f"A {n(opt['A'])}, B {opt['B']}, C {opt['C']}, D {opt['D']}",
         "times on the timing-run scenarios among them; cores counted over all cores"],
        ["Table~\\ref{tab:rq5}", "absence scenarios of Family A", n(len(set(a["skey"]))), "none",
         n(len(set(a["skey"]))), "over all scenarios"],
        ["Table~\\ref{tab:rq6}", "scenarios where CG proves the optimum and the exact test ends",
         "as Table~\\ref{tab:rq2}", "changes whose exact test reaches its limit",
         "released commitments tested: A \\RChangesTestedA{}, B \\RChangesTestedB{}, C \\RChangesTestedC{}, D \\RChangesTestedD{}",
         "percentages over released commitments, not over all assignments"],
        ["Table~\\ref{tab:rq8}", "other disruptions of Family A", n(other), "none", n(other),
         "Cost and Tgt over the repairs; times on the 30 of the timing run"],
        ["Table~\\ref{tab:rq9}", "absence scenarios of Family A where every variant ran",
         f"{len(abl) if abl else 0}", "none", f"{len(abl) if abl else 0}; times on the {tab['A']} of the timing run",
         "ratios over the scenarios that both variants prove"],
        ["Timing run (Tables~\\ref{tab:coverage} and~\\ref{tab:stats}, Figures~\\ref{fig:profiles}(a), "
         "\\ref{fig:practice}, \\ref{fig:scaling}, \\ref{fig:anytime})", "stratified sample drawn with a fixed seed",
         "144 draws", "1 scenario drawn twice; 1 of instance 24 of Family D",
         f"{tn['A'] + tn['B'] + tn['C'] + tn['D']} (A {tn['A']}, of which {tab['A']} absences; B {tn['B']}; "
         f"C {tn['C']}; D {tn['D']})", "a missing answer counted at the limit"],
    ]
    M["DenTimingAll"] = str(tn["A"] + tn["B"] + tn["C"] + tn["D"])
    M["DenTimingAbsA"] = str(tab["A"])
    M["DenOptA"] = n(opt["A"])
    M["DenOtherA"] = n(other)
    M["DenAblA"] = str(len(abl) if abl else 0)
    M["DenPracA"] = str(len(prac))
    write_table(out / "tab_denominators.tex",
                "Denominators of the result tables. For each table, the scenarios considered, those left out and "
                "why, the final number, and what the reported numbers are conditional on. Hard infeasible means "
                "that the rules alone, without any commitment or staffing target, cannot be satisfied.",
                "tab:denominators", "@{}>{\\raggedright\\arraybackslash}p{0.15\\linewidth}"
                ">{\\raggedright\\arraybackslash}p{0.17\\linewidth}>{\\raggedright\\arraybackslash}p{0.12\\linewidth}"
                ">{\\raggedright\\arraybackslash}p{0.19\\linewidth}>{\\raggedright\\arraybackslash}p{0.15\\linewidth}"
                ">{\\raggedright\\arraybackslash}p{0.16\\linewidth}@{}",
                ["Table", "Scenarios considered", "Initial", "Left out (reason)", "Final", "Conditional on"], rows,
                size="\\scriptsize")


HORIZONS = [("2", 0, 14), ("4", 15, 28), ("6 to 12", 29, 84), ("26", 85, 182), ("52", 183, 400)]


def tab_horizon(df: pd.DataFrame, results: Path, out: Path, M: dict) -> None:
    """Patch 22. Feasible absence scenarios of Family D by length of the horizon: share without a repair for five
    methods, and time of the first conflict of CG before (CG-raw) and after its shrinking."""
    a = df[(df["family"] == "D") & (df["disruption"] == "absence")]
    if a.empty or "days" not in a:
        return
    hi = set(a[a["method"].isin(["CG", "CPD", "MIP-H", "MIP-S"]) & (a["status"] == "infeasible")]["skey"])
    a = a[~a["skey"].isin(hi)]
    methods = ["CG", "CG-raw", "CPD", "MIP-H", "LNS"]
    first = "time_mus1" if "time_mus1" in a else "q1_s"
    # scenarios in which the published roster stays valid (repair of cost 0): there is no conflict to explain
    zero = set(a[(a["method"] == "CG") & (a["status"] == "optimal") & (a["cost"] == 0)]["skey"])

    def row(name, g):
        n = g["skey"].nunique()
        cells = [name, str(g["instance"].nunique()), str(n)]
        for m in methods:
            rep_ = g[(g["method"] == m) & g["has_repair"]]["skey"].nunique()
            cells.append(fmt_num(100.0 * (1 - rep_ / n)))
        raw = g[g["method"] == "CG-raw"][first].dropna()
        keys = [k for k in g["skey"].unique() if k not in zero]
        cg = g[g["method"] == "CG"].set_index("skey")[first].reindex(keys).fillna(np.inf)
        med = float(np.median(cg))
        cells += [fmt_time(raw.median()), fmt_time(raw.max()), fmt_time(med) if np.isfinite(med) else "t.l.",
                  fmt_num(100.0 * (cg <= LIMIT_S + LIMIT_TOL).mean())]
        return cells

    rows = [row(lab, a[(a["days"] >= lo) & (a["days"] <= hi_)]) for lab, lo, hi_ in HORIZONS
            if ((a["days"] >= lo) & (a["days"] <= hi_)).any()]
    rows.append(row("All", a))
    long_ = a[a["days"] > 84]
    cgl = a[(a["method"] == "CG") & a["has_repair"]]["skey"]
    n_all, n_long = a["skey"].nunique(), long_["skey"].nunique()
    fail = set(a["skey"]) - set(cgl)
    fail_long = fail & set(long_["skey"])
    M["HorizonFail"], M["HorizonFailLong"] = str(len(fail)), str(len(fail_long))
    M["HorizonLong"] = str(n_long)
    M["HorizonShort"] = str(n_all - n_long)
    M["HorizonFailShareLong"] = fmt_num(100.0 * len(fail_long) / max(1, n_long), 0)
    M["HorizonFailShareShort"] = fmt_num(100.0 * (len(fail) - len(fail_long)) / max(1, n_all - n_long), 0)
    # where the time goes in the failures, and the opposite order (SEQ: CP-SAT first, then one certified MUS)
    rec = a[(a["method"] == "CG") & a["skey"].isin(fail)]
    M["HorizonRecorded"] = str(rec["skey"].nunique())
    M["HorizonLate"] = str(int((pd.to_numeric(rec[first], errors="coerce") > LIMIT_S).sum()))
    cg = a[(a["method"] == "CG") & a["has_repair"]]
    both = (pd.to_numeric(cg[first], errors="coerce") <= LIMIT_S + LIMIT_TOL) | cg["skey"].isin(zero)
    M["HorizonZero"] = str(len(zero))
    M["HorizonCgBoth"] = fmt_num(100.0 * both.sum() / n_all)
    split = results / "revision" / "seq_split.csv"
    if split.exists():
        q = pd.read_csv(split)
        q = q[q["scenario"].isin(set(a["scenario"]))].copy()
        done = q["status"].isin(["optimal", "feasible"]) & (q["time_repair"] <= LIMIT_S + LIMIT_TOL)
        M["HorizonSeqRep"] = fmt_num(100.0 * done.sum() / n_all)
        nothing = q["scenario"].isin(set(a[a["skey"].isin(zero)]["scenario"]))
        mus = (q["mus_status"] == "MUS") & (q["time_repair"] + q["time_mus"] <= LIMIT_S + LIMIT_TOL)
        two = done & (mus | nothing)
        M["HorizonSeqBoth"] = fmt_num(100.0 * two.sum() / n_all)
    write_table(out / "tab_horizon.tex",
                f"Family D by length of the horizon, on its {n_all} absence scenarios that have a repair. Without a "
                "repair gives the share of these scenarios in which a method returns none within the limit. First "
                "conflict gives the time after which the search holds its first conflict, counted from the loaded "
                "encoding in the full campaign, with the median and the maximum for the raw conflict that the solver "
                "returns (CG-raw), the median after its shrinking (CG, t.l.\\ when it is not over in more than half of "
                "the scenarios) and the share of the scenarios in which the shrinking is over within the limit. The "
                f"{len(zero)} scenarios in which the published roster stays valid have no conflict and are left out of "
                "these four columns.",
                "tab:horizon", "@{}lccccccccccc@{}",
                [" & & & \\multicolumn{5}{c}{Without a repair (\\%)} & \\multicolumn{4}{c}{First conflict} \\\\ "
                 "\\cmidrule(lr){4-8}\\cmidrule(l){9-12}\nWeeks", "Inst.", "Scen.", "CG", "CG-raw", "CPD",
                 "Int.\\ prog.", "LNS", "raw", "raw, max", "shrunk", "in time (\\%)"], rows,
                midrules={len(rows) - 1})


def supp_build_times(results: Path, tim: Path | None, out: Path, M: dict) -> None:
    """Patch 22. Construction times of the models on the scenarios of the timing run, and the price of the proposal in
    the why-not answers of both approaches."""
    if tim is None or build_times(tim) is None:
        return
    b = build_times(tim).reset_index(drop=True)
    b["F"] = b["family"].astype(str).str[0]
    rows = []
    for F in FAMILIES:
        g = b[b["F"] == F]
        if g.empty:
            continue
        cells = [F, str(len(g))]
        for c, tag in (("t_sat", "Sat"), ("t_cp", "Cp"), ("t_ip", "Ip")):
            t = pd.to_numeric(g[c], errors="coerce").dropna()
            cells += [fmt_time(t.median()), fmt_time(t.max())]
            M[f"Build{tag}{F}"] = fmt_time(t.median())
            M[f"BuildMax{tag}{F}"] = fmt_time(t.max())
        rows.append(cells)
    extra = pd.to_numeric(b["ip_whynot_total"], errors="coerce") - pd.to_numeric(b["ip_whynot_reason"], errors="coerce")
    price = pd.to_numeric(b["cg_whynot_price"], errors="coerce")
    for F in FAMILIES:
        ok = b["F"].eq(F)
        M[f"PriceIp{F}"] = fmt_time(extra[ok].median())
        M[f"PriceCg{F}"] = fmt_time(price[ok].median())
    write_table(out / "tab_build.tex",
                f"Construction times of the models in seconds, median and maximum over the {len(b)} scenarios of the "
                "timing run (median of three constructions, one process on the idle machine). The SAT encoding serves "
                "CG and the solvers for maximum satisfiability, the CP-SAT model serves CP-SAT alone and REOPT, and the "
                "integer program is that of the repair.", "tab:build", "@{}lccccccc@{}",
                [" & & \\multicolumn{2}{c}{SAT encoding} & \\multicolumn{2}{c}{CP-SAT model} & "
                 "\\multicolumn{2}{c}{Integer program} \\\\ \\cmidrule(lr){3-4}\\cmidrule(lr){5-6}\\cmidrule(l){7-8}\n"
                 "Family", "Scen.", "median", "max", "median", "max", "median", "max"], rows)


def main() -> None:
    import tempfile
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--timing", default=None, type=Path,
                    help="results folder of the timing run: every time in the tables, macros and figures then "
                         "comes from it, everything else from --results")
    ap.add_argument("--label", default=None, help="watermark printed on every figure (e.g. SYNTHETIC)")
    ap.add_argument("--seed", type=int, default=20261211)
    args = ap.parse_args()
    tab_dir, fig_dir, supp_dir = args.out / "tables", args.out / "figures", args.out / "supp"

    if args.timing is None:
        runs_f, M, _, notes = run_pass(args.results, tab_dir, fig_dir, supp_dir, args.label, args.seed)
        tab_stats(runs_f, runs_f, tab_dir, M, np.random.default_rng(args.seed))
        tab_denominators(runs_f, None, tab_dir, M)
        tab_rq8p(args.results, runs_f, tab_dir, M)
        revision_macros(args.results, M)
        tab_weights(args.results, tab_dir, M)
        peak_memory(args.results, supp_dir, M)
        tab_horizon(runs_f, args.results, tab_dir, M)
        supp_build_times(args.results, args.timing, tab_dir, M)
    else:
        tmp = Path(tempfile.mkdtemp(prefix="timing_pass_"))
        IPW_CHOICE["best"] = pick_ipw(add_best_known(prefer_mip(load_results(args.results)["runs"])[0]))[1]
        runs_t, M_t, cap_t, notes_t = run_pass(args.timing, tmp / "tables", fig_dir, tmp / "supp", args.label,
                                               args.seed, figs="time", capture=True, supp=False)
        n_t = int(runs_t["skey"].nunique())
        runs_f, M_f, cap_f, notes_f = run_pass(args.results, tab_dir, fig_dir, supp_dir, args.label, args.seed,
                                               figs="nontime", capture=True, tdf=runs_t)
        merged = merge_tables(cap_f, cap_t, n_t)
        for name, t in merged.items():
            write_table(t["path"], t["caption"], t["label"], t["colspec"], t["header"], t["rows"],
                        notes=t["notes"], midrules=t["midrules"])
        M = merge_macros(M_f, M_t, n_t)
        supp_timing_check(runs_f, runs_t, supp_dir, M, n_t)
        tab_stats(runs_f, runs_t, tab_dir, M, np.random.default_rng(args.seed))
        tab_denominators(runs_f, runs_t, tab_dir, M)
        tab_rq8p(args.results, runs_f, tab_dir, M)
        revision_macros(args.results, M)
        tab_weights(args.results, tab_dir, M)
        peak_memory(args.results, supp_dir, M)
        tab_horizon(runs_f, args.results, tab_dir, M)
        supp_build_times(args.results, args.timing, tab_dir, M)
        notes = notes_f + notes_t + [f"timing: times from {n_t} scenarios of {args.timing}"]

    # patch 19: runs counted as not found because they ended after the limit
    def _late(p, key):
        d = LATE_COUNTS.get(str(p), {})
        lt, n = d.get("late", {}), d.get("n", {})
        M[f"Late{key}All"] = str(sum(lt.values()))
        M[f"Late{key}Share"] = fmt_num(100 * sum(lt.values()) / max(1, sum(n.values())), 1)
        for m, tag in (("CG", "CG"), ("CPD", "CPD"), ("MIP-H", "MIPH"), ("MIP-FAIR", "MIPFAIR"),
                       ("REOPT", "REOPT"), ("LNS", "LNS")):
            M[f"Late{key}{tag}"] = str(int(lt.get(m, 0)))
        M[f"Late{key}Max"] = fmt_num(100 * max([lt[m] / max(1, n.get(m, 1)) for m in lt] or [0]), 1)
    _late(args.results / "runs.csv", "Campaign")
    if args.timing is not None:
        _late(args.timing / "runs.csv", "Timing")
    header = "% generated by make_report.py" + (f" -- {args.label}" if args.label else "") + "\n"
    dropped = [k for k in M if not re.fullmatch(r"[A-Za-z]+", k)]
    if dropped:
        print("warning: macro names with non-letters skipped:", ", ".join(sorted(dropped)))
    body = "".join(f"\\newcommand{{\\R{k}}}{{{v}}}\n" for k, v in sorted(M.items()) if re.fullmatch(r"[A-Za-z]+", k))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "macros.tex").write_text(header + body, encoding="utf-8")
    print("\n".join(notes))
    print(f"wrote {len(list(tab_dir.glob('*.tex')))} tables, {len(list(fig_dir.glob('*.pdf')))} figures, "
          f"{len(M)} macros to {args.out}")


if __name__ == "__main__":
    main()
