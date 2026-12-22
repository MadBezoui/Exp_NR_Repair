"""House style of the short article for the generated tables: no semicolon and no double dash.

Usage: python3 -I style_tables.py --report REPORT --paper PAPER
Copies tables/, supp/, figures/ and macros.tex of a make_report.py output into PAPER/results.
"""
from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path


def sentence_breaks(text: str) -> str:
    """'x; y' becomes 'x. Y' in captions and notes."""
    return re.sub(r"(?<!\\);(\s+)(\w?)", lambda m: "." + m.group(1) + m.group(2).upper(), text)


def restyle(line: str) -> str:
    line = line.replace("nurse--day", "nurse-day")
    line = line.replace("Table~\\ref{tab:artifacts}", "Section~\\ref{sec:questions}")  # the four questions
    line = re.sub(r"(?<=[\w}])--(?=[\w\\])", " to ", line)          # ranges
    line = re.sub(r"(?<=&)\s*--\s*(?=[&\\])", " n/a ", line)         # empty cells
    line = re.sub(r"\s--\s", ", ", line)
    if "\\caption" in line or "footnotesize" in line or "\\item" in line:
        return sentence_breaks(line)
    return re.sub(r"(?<!\\);", ",", line)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", required=True, type=Path)
    ap.add_argument("--paper", required=True, type=Path)
    args = ap.parse_args()
    out = args.paper / "results"
    for sub in ("tables", "supp"):
        (out / sub).mkdir(parents=True, exist_ok=True)
        for f in sorted((args.report / sub).iterdir()):
            if f.suffix == ".tex":
                text = "\n".join(restyle(x) for x in f.read_text(encoding="utf-8").split("\n"))
                (out / sub / f.name).write_text(text, encoding="utf-8")
                left = [x for x in text.split("\n") if not x.startswith("%")
                        and ("--" in x or re.search(r"(?<!\\);", x))]
                if left:
                    print(f"{f.name}: {len(left)} lines to check, first: {left[0][:110]}")
            else:
                shutil.copy2(f, out / sub / f.name)
    (out / "figures").mkdir(exist_ok=True)
    for f in (args.report / "figures").glob("*.pdf"):
        shutil.copy2(f, out / "figures" / f.name)
    shutil.copy2(args.report / "macros.tex", out / "macros.tex")


if __name__ == "__main__":
    main()
