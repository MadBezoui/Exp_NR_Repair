"""Export the detailed result tables of the article to results/details/ as CSV and LaTeX.

The tables are those written by make_report.py (report/tables and report/supp).
Every LaTeX table becomes a CSV with one row per table row, the caption goes to
results/details/captions.csv, and the plotted values of the figures (values.csv of
short_figures.py) are copied as they are. Only the variants reported in the
article are kept.

    python exp/analysis/export_details.py --tables report/tables report/supp \
        --figures report/short/values.csv --out results/details
"""
import argparse
import csv
import pathlib
import re
import shutil

from style_tables import restyle      # same house style as the tables of the article

DROP_METHODS = {"CG-W"}


def dropped(cells) -> bool:
    return any(c.startswith(m) for c in cells for m in DROP_METHODS)


def scrub(text: str) -> str:
    """Removes the clauses that name a variant not reported in the article."""
    text = re.sub(r",? except CG-W, which adds the window stratification of Section~?\\?ref\{?sec:window\}?[^.]*", "", text)
    return text.replace(" and supplement", "")


def clean(cell: str) -> str:
    s = cell.strip()
    s = s.replace("\\,", "").replace("\\%", "%").replace("\\_", "_").replace("~", " ")
    s = re.sub(r"\\(?:textbf|emph|textit|mathrm|text)\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\multicolumn\{\d+\}\{[^{}]*\}\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\(?:cite|citet|citep)\{[^{}]*\}", "", s)
    s = s.replace("$^{*}$", "*")
    s = re.sub(r"\$([^$]*)\$", r"\1", s)
    s = s.replace("\\", "").replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


def caption_of(tex: str) -> str:
    i = tex.find("\\caption{")
    if i < 0:
        return ""
    depth, j = 0, i + len("\\caption")
    for k in range(j, len(tex)):
        if tex[k] == "{":
            depth += 1
        elif tex[k] == "}":
            depth -= 1
            if depth == 0:
                return clean(scrub(tex[j + 1:k]))
    return ""


def rows_of(tex: str):
    m = re.search(r"\\begin\{tabular\}.*?\n(.*?)\\end\{tabular\}", tex, re.S)
    if not m:
        return []
    rows = []
    for line in m.group(1).split("\\\\"):
        line = re.sub(r"\\(toprule|midrule|bottomrule|hline)", "", line)
        line = re.sub(r"\\cmidrule(\([^)]*\))?\{[^}]*\}", "", line).strip()
        if not line:
            continue
        cells = [clean(scrub(c)) for c in line.split("&")]
        if dropped(cells):
            continue
        rows.append(cells)
    return rows


def drop_tex_rows(tex: str) -> str:
    out = []
    for line in tex.splitlines():
        cells = [clean(c) for c in line.split("&")]
        if "&" in line and dropped(cells):
            continue
        out.append(line)
    return scrub("\n".join(out) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tables", nargs="+", required=True)
    ap.add_argument("--figures", required=True)
    ap.add_argument("--extra-csv", nargs="*", default=[])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    (out / "csv").mkdir(parents=True, exist_ok=True)
    (out / "latex").mkdir(parents=True, exist_ok=True)
    captions = []
    for d in a.tables:
        for f in sorted(pathlib.Path(d).glob("*.tex")):
            if f.name.startswith("body_"):
                continue
            tex = "\n".join(restyle(x) for x in f.read_text(encoding="utf-8").split("\n"))
            rows = rows_of(tex)
            if not rows:
                continue
            with open(out / "csv" / f"{f.stem}.csv", "w", newline="", encoding="utf-8") as h:
                csv.writer(h).writerows(rows)
            (out / "latex" / f.name).write_text(drop_tex_rows(tex), encoding="utf-8")
            captions.append((f.stem, len(rows) - 1, caption_of(tex)))
    for f in a.extra_csv:
        p = pathlib.Path(f)
        with open(p, encoding="utf-8") as h:
            rows = [r for r in csv.reader(h) if not dropped(r)]
        with open(out / "csv" / p.name, "w", newline="", encoding="utf-8") as h:
            csv.writer(h).writerows(rows)
    shutil.copy(a.figures, out / "csv" / "figure_values.csv")
    with open(out / "captions.csv", "w", newline="", encoding="utf-8") as h:
        w = csv.writer(h)
        w.writerow(["table", "rows", "caption"])
        w.writerows(captions)
    print(f"{len(captions)} tables written to {out}")


if __name__ == "__main__":
    main()
