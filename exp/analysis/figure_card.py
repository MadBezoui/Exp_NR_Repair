"""LaTeX source of the figure with the roster excerpt and the card of the complete example.

python figure_card.py <complete example>.json <output>.tex"""

import json, re, sys

o = json.load(open(sys.argv[1]))
N = o["nurses"]
pub, rep, S = o["published"], o["repair"], o["shifts"]
ab = {tuple(c) for c in o["absent"]}
who = ["NU_7", "NU_15", "NU_16", "CT_21", "TR_27", "TR_28"]
days = range(7, 14)
names = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
kind = {
    ("NU_7", 8): "chosen",
    ("NU_15", 8): "forced",
    ("TR_27", 11): "chosen",
    ("TR_28", 8): "forced",
    ("TR_28", 11): "chosen",
}
let = lambda a: "off" if a is None else S[a[0]][0]
cells, absent = [], []
found = set()
for i, w in enumerate(who):
    n = N.index(w)
    for j, d in enumerate(days):
        a, b = pub.get(f"{n},{d}"), rep.get(f"{n},{d}")
        if (n, d) in ab:
            absent.append((i, j, let(a)))
            continue
        if a != b:
            found.add((w, d))
            cells.append(f"{i}/{j}/{{{let(a)}\\,$\\to$\\,{let(b)}}}/{kind[w, d]}")
        else:
            cells.append(f"{i}/{j}/{let(a)}/{'dayoff' if a is None else 'plain'}")
assert found == set(kind), found
card = o["card"]
ch = []
cur = None
for l in card:
    if l and not l.startswith(" ") and (" instead of " in l):
        cur = [l]
        ch.append(cur)
    elif cur is not None and l.strip():
        cur.append(l)
    elif not l.strip():
        cur = None
tex = lambda t: re.sub(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun) 2\b", r"\1", t).replace(
    "_", "\\_"
)  # every day of the figure is in the second week


def entry(start, col):
    e = next(c for c in ch if c[0].startswith(start))
    assert e
    b = []
    for l in e[1:]:
        t = tex(l.strip())
        b.append((r"\hangindent=2em\hspace*{1em}" if l.startswith("    ") else "") + t)
    return f"\\cardmark{{{col}}}\\textbf{{{tex(e[0])}}}\\par\n" + "\\par\n".join(b)


body = "\\par\\smallskip\n".join(
    (entry("TR_28 works", "pRed"), entry("NU_15", "pRed"), entry("NU_7", "pYellow"))
)
W, Hh = 1.12, 0.5
k = len(who)
out = r"""%% Written by figure_card.py from the output of the program (scenario %s), roster excerpt and three of the five entries of the card
\newcommand{\cardmark}[1]{{\setlength{\fboxsep}{0pt}\setlength{\fboxrule}{0.4pt}\fcolorbox{black}{#1}{\rule{0pt}{4.4pt}\rule{4.4pt}{0pt}}}~}
\begin{figure}[tbp]
\centering
\begin{tikzpicture}[x=1cm,y=1cm]
  \node[font=\footnotesize\bfseries, anchor=south west, inner xsep=0pt] at (-1.55,0.62) {(a) Six of the 30 nurses};
""" % o[
    "scenario"
].replace(
    "_", "\\_"
)
out += (
    "  \\foreach \\d [count=\\j from 0] in {%s} {\\node[font=\\scriptsize] at (\\j*%.2f,0.42) {\\d};}\n"
    % (",".join(names), W)
)
out += (
    "  \\foreach \\n [count=\\i from 0] in {%s} {\\node[font=\\scriptsize, anchor=east] at (-0.62,-\\i*%.2f) {\\n};}\n"
    % (",".join(w.replace("_", "\\_") for w in who), Hh)
)
out += (
    "  \\foreach \\r/\\c/\\t/\\s in {%s} {\\node[rcell, minimum width=%.2fcm, minimum height=%.2fcm, \\s] at (\\c*%.2f,-\\r*%.2f) {\\t};}\n"
    % (", ".join(cells), W, Hh, W, Hh)
)
for i, j, a in absent:
    out += (
        "  \\node[absent, minimum width=%.2fcm, minimum height=%.2fcm, inner sep=0pt] at (%.2f,%.2f) {absent};\n"
        % (W, Hh, j * W, -i * Hh)
    )
out += (
    "  \\foreach \\k in {0,...,7} {\\draw[line width=0.3pt] (\\k*%.2f-%.2f,%.2f) -- (\\k*%.2f-%.2f,%.2f);}\n"
    % (W, W / 2, Hh / 2, W, W / 2, -k * Hh + Hh / 2)
)
out += (
    "  \\foreach \\k in {0,...,%d} {\\draw[line width=0.3pt] (%.2f,-\\k*%.2f+%.2f) -- (%.2f,-\\k*%.2f+%.2f);}\n"
    % (k, -W / 2, Hh, Hh / 2, 6.5 * W, Hh, Hh / 2)
)
out += "  \\draw[line width=1.8pt] (%.2f,%.2f) -- (%.2f,%.2f);\n" % (W / 2, 0.62, W / 2, -k * Hh + Hh / 2)
x = 6.5 * W + 0.35
out += (
    "  \\node[font=\\scriptsize, align=left, anchor=north west] at (%.2f,0.32) {\\textbf{uncovered on Tuesday}\\\\night shift, caretaker\\\\early shift, trainee};\n"
    % x
)
for q, (c, t) in enumerate((("pRed", "forced change"), ("pYellow", "a choice"))):
    out += (
        "  \\node[key, fill=%s, anchor=west] at (%.2f,%.2f) {}; \\node[font=\\scriptsize, anchor=west] at (%.2f,%.2f) {%s};\n"
        % (c, x + 0.12, -1.45 - 0.45 * q, x + 0.68, -1.45 - 0.45 * q, t)
    )
out += (
    "  \\node[font=\\footnotesize\\bfseries, anchor=south west, inner xsep=0pt] at (-1.55,%.2f) {(b) Three of the five entries of the card};\n"
    % (-k * Hh - 0.42)
)
out += (
    "  \\node[draw=black, line width=0.8pt, anchor=north west, inner sep=6pt, text width=\\dimexpr\\linewidth-20pt\\relax, align=left, font=\\scriptsize] at (-1.55,%.2f) {%%\n%s};\n"
    % (-k * Hh - 0.42, body)
)
out += r"""\end{tikzpicture}
\caption{A repair in a ward of 30 nurses. (a) Published duties, absences and changes, with $\to$ from the old duty to the new one. (b) The card as the program writes it.}
\label{fig:worked}
\end{figure}
"""
open(sys.argv[2], "w").write(out)
