"""Numbers of the short article that make_report.py does not write (results/macros_short.tex).

Usage: python3 -I short_macros.py --results RESULTS --macros REPORT/macros.tex --out PAPER/results/macros_short.tex
The loaders, the 61 s rule and the exclusions are those of make_report.py, in the same folder.
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent


def load_module():
    spec = importlib.util.spec_from_file_location("make_report", HERE / "make_report.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["make_report"] = mod
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", required=True, type=Path)
    ap.add_argument("--macros", required=True, type=Path, help="macros.tex written by make_report.py")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    mr = load_module()
    data = mr.load_results(args.results)
    runs, _ = mr.prefer_mip(data["runs"])
    runs = mr.add_best_known(runs)
    absences = runs[runs["disruption"] == "absence"]
    infeasible = set(absences[absences["method"].isin(["CG", "CPD", "MIP-H", "MIP-S"])
                              & absences["status"].astype(str).eq("infeasible")]["skey"])
    M: dict[str, str] = {}

    # integer program on the feasible absence scenarios of Family D, same denominator as CG
    fam_d = absences[(absences["family"] == "D") & ~absences["skey"].isin(infeasible)]
    n_d = fam_d["skey"].nunique()
    solved = fam_d[(fam_d["method"] == "MIP-H") & (fam_d["status"] == "optimal")]["skey"].nunique()
    M["SOptIPD"] = mr.fmt_num(100.0 * solved / n_d)
    M["SFeasD"] = str(n_d)
    repaired = fam_d[(fam_d["method"] == "MIP-H") & fam_d["has_repair"]]["skey"].nunique()
    M["SUnresIPD"] = mr.fmt_num(100.0 * (1 - repaired / n_d))

    # RC2 over the feasible absence scenarios of the four families, the claim of the abstract
    feasible = absences[~absences["skey"].isin(infeasible)]
    solved = feasible[(feasible["method"] == "RC2") & feasible["has_repair"]]["skey"].nunique()
    M["SUnresRC"] = mr.fmt_num(100.0 * (1 - solved / feasible["skey"].nunique()), 0)
    M["SFeasAll"] = f"{feasible['skey'].nunique():,}".replace(",", "\\,")
    M["SFeasA"] = str(absences[(absences["family"] == "A") & (absences["method"] == "CG")
                               & ~absences["skey"].isin(infeasible)]["skey"].nunique())

    # Family A, absence scenarios on which every approach of the quality figure was run
    fam_a = absences[(absences["family"] == "A") & ~absences["skey"].isin(infeasible)]
    common = set(fam_a[fam_a["method"] == "MIP-H"]["skey"])
    lns = fam_a[(fam_a["method"] == "LNS") & fam_a["skey"].isin(common) & fam_a["has_repair"]]
    M["STgtLNS"] = mr.fmt_num(100.0 * (lns["targets_given_up"] > 0).mean())
    cg = fam_a[(fam_a["method"] == "CG") & fam_a["skey"].isin(common)]
    M["SChgCGMed"] = mr.fmt_num(cg["changes"].median(), 0)
    M["SQualityN"] = str(len(common))

    # share of the scenarios in which each explanation algorithm answers within its limit
    expl = mr._expl_frame(data["expl"])
    omega = expl[expl["qkind"] == "omega"]
    for algo, tag in (("CG-MUS1", "CG"), ("OPTUX", "Smallest"), ("IIS-H", "IIS")):
        g = omega[omega["algo"] == algo]
        M[f"SAns{tag}"] = mr.fmt_num(100.0 * g["answered"].mean())

    # forced changes of the absence scenarios, among the changes that the exact test decided
    forced = data["forced"]
    forced = forced[forced["disruption"] == "absence"]
    for fam in "ABCD":
        g = forced[forced["family"] == fam]
        exact, core = mr._boolish(g["exact"]), mr._boolish(g["core"]).fillna(False).astype(bool)
        known = exact.fillna(False).astype(bool) | core
        M[f"SForced{fam}"] = mr.fmt_num(100.0 * exact.mean())
        M[f"SUndecided{fam}"] = mr.fmt_num(100.0 * exact.isna().mean())
        M[f"SForcedByCores{fam}"] = mr.fmt_num(100.0 * core.sum() / max(1, known.sum()))

    # number of commitments open to change
    scen = pd.read_csv(args.results / "scenarios.csv", low_memory=False)
    is_a = scen["family"].astype(str).str.startswith("A") & (pd.to_numeric(scen["k"], errors="coerce") > 0)
    M["SCommitA"] = mr.fmt_num(float(scen[is_a]["P"].median()), 0)

    # how many times faster the integer program is for the answers that need new repairs, as a reader can compute
    # it from the medians printed in the main table
    text = args.macros.read_text(encoding="utf-8")

    def printed(name: str) -> float:
        value = re.search(rf"\\newcommand{{\\R{name}}}{{([^}}]*)}}", text).group(1)
        return float(value.replace("\\,", "").replace("$<$", ""))

    ratios = [printed(f"Prac{q}CG{f}") / printed(f"Prac{q}MIPH{f}") for q in ("Cheapest", "Forced") for f in "ABCD"]
    M["SFollowLo"], M["SFollowHi"] = mr.fmt_num(min(ratios)), mr.fmt_num(max(ratios))

    # timed feasible absence scenarios of the four families: how often the first reason of CG arrives before the repair of the
    # integer program, a reason or a repair that never came counting as infinitely late
    timed, _ = mr.prefer_mip(mr.load_results(args.results / "timing")["runs"])
    timed = timed[timed["disruption"] == "absence"]
    both = set(timed[timed["method"] == "CG"]["skey"]) & set(timed[timed["method"] == "MIP-SEQ-H"]["skey"])
    both -= mr.hard_infeasible(timed)
    cg = timed[timed["method"] == "CG"].set_index("skey").reindex(sorted(both))
    ip = timed[(timed["method"] == "MIP-H") & timed["has_repair"]].set_index("skey").reindex(sorted(both))
    why = pd.to_numeric(cg["q1_s"], errors="coerce").fillna(float("inf"))
    first = pd.to_numeric(ip["time_opt"], errors="coerce").fillna(float("inf"))
    M["SWhyFirst"] = mr.fmt_num(100.0 * (why < first).mean(), 0)
    M["SWhySecond"] = mr.fmt_num(100.0 * (why <= 1.0).mean(), 0)
    M["SWhyScen"] = str(len(both))
    for fam in "ABCD":
        sel = cg.index.astype(str).str.startswith(fam)
        print(fam, sel.sum(), "first", round(100 * (why < first)[sel].mean(), 1), "within 1 s", round(100 * (why <= 1.0)[sel].mean(), 1))

    body = "".join(f"\\newcommand{{\\R{k}}}{{{v}}}\n" for k, v in sorted(M.items()))
    args.out.write_text("% generated by short_macros.py\n" + body, encoding="utf-8")
    print(body)


if __name__ == "__main__":
    main()
