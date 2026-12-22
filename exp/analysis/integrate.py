#!/usr/bin/env python3
"""Put the generated tables and figures of make_report.py into the manuscript sources.

    python -I integrate.py --paper PAPER_DIR --report REPORT_OUT_DIR

- copies REPORT_OUT_DIR to PAPER_DIR/results/ (tables, figures, supp, macros.tex);
- in PAPER_DIR/drafts/part6.tex, replaces every placeholder table whose label has a generated
  counterpart (tab:X -> results/tables/tab_X.tex) by an \\input line, and every \\placeholderfig of a
  figure with a generated PDF by \\includegraphics, with a full caption (no colon in any caption);
- when the report was made with --timing (macros.tex defines \\RTimingScenarios), adds to the caption of
  every figure drawn from times a sentence saying that they come from the timing run; figures already
  integrated are refreshed, so the script can be run again on the same sources;
- makes sure the preamble (drafts/part1.tex) loads results/macros.tex;
- rebuilds manuscript.tex from the parts and lists what is still marked \\tbd or \\todo.
"""
from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

FIGS = {
    "fig:profiles": ("profiles.pdf",
                     "Performance profiles \\citep{dolan2002}. A point $(\\tau,\\rho)$ means that the method is "
                     "within a factor $\\tau$ of the best method on a share $\\rho$ of the scenarios; panel (a) "
                     "uses the time to a proven optimum of the exact methods and panel (b) the cost of the "
                     "returned repair, over all families."),
    "fig:mus-size": ("mus_size.pdf",
                     "Size of the explanations of the query $P$ (Section~\\ref{sec:queries}), per family and absence "
                     "length, for the first MUS of CG on this query (CG-MUS1) and for a smallest MUS (OPTUX). Boxes span the interquartile range and the "
                     "white bar is the median."),
    "fig:scaling": ("scaling.pdf",
                    "Scaling of the core-guided search on Family A. The top row gives the median time to a proven "
                    "optimum of CG, RC2 and CPD, with interquartile bands, and the bottom row the median number of "
                    "CG iterations, against the instance size, the number of absent nurses $k$ and the absence "
                    "length $L$."),
    "fig:practice": ("practice.pdf",
                     "Time to answer the four questions of Table~\\ref{tab:artifacts}, with and without constraint "
                     "programming. Each panel gives, for one question, the share of the absence scenarios of all "
                     "families answered within $t$ seconds by CG and by the integer programming pipeline MIP-SEQ, "
                     "which re-solves the program for each answer; a curve that stays below one means that some "
                     "scenarios were not answered within the time limit."),
    "fig:anytime": ("anytime.pdf",
                    "Anytime behaviour on Family A. Panel (a) gives the share of scenarios in which a first repair "
                    "has been found by time $t$ and panel (b) the share in which the best known cost has been "
                    "reached; dotted lines mark the targets of Section~\\ref{sec:anytime} (2, 5 and 30 seconds)."),
}

# sentence added to the captions when the report was made with --timing (all times from the timing run)
TIMING_NOTE = {
    "fig:profiles": "Panel (a) comes from the timing run on its \\RTimingScenarios{} scenarios and panel (b) from "
                    "the full campaign (Section~\\ref{sec:exp-setup}).",
    "fig:scaling": "The figure comes from the timing run on its \\RTimingScenarios{} scenarios "
                   "(Section~\\ref{sec:exp-setup}).",
    "fig:practice": "The figure comes from the timing run on its \\RTimingScenarios{} scenarios "
                    "(Section~\\ref{sec:exp-setup}).",
    "fig:anytime": "The figure comes from the timing run on its \\RTimingScenarios{} scenarios "
                   "(Section~\\ref{sec:exp-setup}).",
}


def env_spans(text: str, env: str):
    for m in re.finditer(rf"\\begin\{{{env}\}}.*?\\end\{{{env}\}}", text, flags=re.S):
        lab = re.search(r"\\label\{([^}]*)\}", m.group(0))
        yield m.start(), m.end(), (lab.group(1) if lab else None), m.group(0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", required=True, type=Path)
    ap.add_argument("--report", required=True, type=Path)
    args = ap.parse_args()
    paper, rep = args.paper, args.report
    dst = paper / "results"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(rep, dst)

    p6 = paper / "drafts" / "part6.tex"
    s = p6.read_text(encoding="utf-8")
    done_t, done_f = [], []
    # tables, from the end so that offsets stay valid
    for start, end, lab, body in reversed(list(env_spans(s, "table"))):
        if not lab or not lab.startswith("tab:"):
            continue
        gen = dst / "tables" / f"tab_{lab[4:].replace('-', '_')}.tex"
        if gen.exists():
            s = s[:start] + f"\\input{{results/tables/{gen.name}}}" + s[end:]
            done_t.append(lab)
    macros = dst / "macros.tex"
    timing = macros.exists() and "\\RTimingScenarios" in macros.read_text(encoding="utf-8")
    for start, end, lab, body in reversed(list(env_spans(s, "figure"))):
        if lab not in FIGS:
            continue
        pdf, cap = FIGS[lab]
        if "\\placeholderfig" not in body and f"results/figures/{pdf}" not in body:
            continue
        if not (dst / "figures" / pdf).exists():
            continue
        if timing and lab in TIMING_NOTE:
            cap = cap + " " + TIMING_NOTE[lab]
        new = ("\\begin{figure}[tbp]\n\\centering\n"
               f"\\includegraphics[width=\\linewidth]{{results/figures/{pdf}}}\n"
               f"\\caption{{{cap}}}\n\\label{{{lab}}}\n\\end{{figure}}")
        s = s[:start] + new + s[end:]
        done_f.append(lab)
    p6.write_text(s, encoding="utf-8")

    p1 = paper / "drafts" / "part1.tex"
    s1 = p1.read_text(encoding="utf-8")
    hook = "\\InputIfFileExists{results/macros.tex}{}{}"
    if hook not in s1:
        s1 = s1.replace("\\begin{document}", hook + "\n\\begin{document}", 1)
        p1.write_text(s1, encoding="utf-8")

    parts = [paper / "drafts" / f"part{i}.tex" for i in range(1, 8)]
    (paper / "manuscript.tex").write_text("".join(p.read_text(encoding="utf-8") for p in parts), encoding="utf-8")
    print("tables replaced:", ", ".join(sorted(done_t)) or "none")
    print("figures replaced:", ", ".join(sorted(done_f)) or "none")
    for i, p in enumerate(parts, 1):
        t = p.read_text(encoding="utf-8")
        n_tbd, n_todo = t.count("\\tbd"), len(re.findall(r"\\todo\{", t))
        if n_tbd or n_todo:
            print(f"part{i}.tex still has {n_tbd} \\tbd and {n_todo} \\todo")


if __name__ == "__main__":
    main()
