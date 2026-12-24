"""Figure of the ward: extra cost of touching each nurse-day of the complete example.

python figure_ward.py <complete example>.json <output without extension>"""

import json, sys
import numpy as np, matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Rectangle, Patch

SANS = next(
    (f for f in ("Arial", "Liberation Sans") if f in {x.name for x in font_manager.fontManager.ttflist}),
    "DejaVu Sans",
)
plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": [SANS],
        "font.size": 7.5,
        "pdf.fonttype": 42,
        "savefig.bbox": "standard",
    }
)
o = json.load(open(sys.argv[1]))
out = sys.argv[2]
M = o["map"]
t0, D = o["t0"], o["days"]
N = o["nurses"]
pub, rep = o["published"], o["repair"]
SIZE = {1: 1.3, 2: 2.3, 3: 3.3, 4: 4.3, 5: 5.3}
ab = {tuple(c) for c in o["absent"]}
T = D - t0
order = sorted(range(len(N)), key=lambda n: (N[n].split("_")[0], int(N[n].split("_")[1])))
fig, ax = plt.subplots(figsize=(5.64, 3.75))
fig.subplots_adjust(left=0.085, right=0.995, top=0.945, bottom=0.078)
R, Y, K, Wh = "#ff0000", "#ffff00", "#000000", "#ffffff"
for i, n in enumerate(order):
    for d in range(t0, D):
        k = f"{n},{d}"
        x, y = d - t0, -i
        if (n, d) in ab:
            ax.add_patch(Rectangle((x, y), 1, 1, facecolor=K, edgecolor=K, linewidth=0.3))
            continue
        v = M.get(k)
        changed = pub.get(k) != rep.get(k)
        c = R if changed else Y if v and v[0] == 0 and v[1] else Wh
        ax.add_patch(Rectangle((x, y), 1, 1, facecolor=c, edgecolor=K, linewidth=0.3))
        if not changed and v and v[0] > 0:
            ax.plot(
                [x + 0.5], [y + 0.5], marker="o", color=K, markersize=SIZE[min(v[0], 5)], markeredgewidth=0
            )
        if v is None and not changed:
            ax.plot([x, x + 1], [y, y + 1], color=K, linewidth=0.5)
            ax.plot([x, x + 1], [y + 1, y], color=K, linewidth=0.5)
ax.set_xlim(-0.02, T + 0.02)
ax.set_ylim(-len(N) + 0.98, 1.02)
ax.set_yticks([0.5 - i for i in range(len(N))])
ax.set_yticklabels([N[n] for n in order], fontsize=6.5)
names = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
ax.set_xticks([d - t0 + 0.5 for d in range(t0, D)])
ax.set_xticklabels([names[d % 7][0] for d in range(t0, D)], fontsize=7)
ax.xaxis.tick_top()
ax.tick_params(length=0, pad=1.5)
for d in range(t0, D):
    if d % 7 == 0:
        ax.plot([d - t0] * 2, [-len(N) + 1, 1], color=K, linewidth=1.3)
for s in ax.spines.values():
    s.set_visible(False)
H = [
    Patch(facecolor=K, edgecolor=K, label="absent"),
    Patch(facecolor=R, edgecolor=K, linewidth=0.6, label="changed by the repair"),
    Patch(facecolor=Y, edgecolor=K, linewidth=0.6, label="same cost"),
]
leg = fig.legend(
    handles=H,
    loc="lower left",
    ncol=3,
    frameon=False,
    bbox_to_anchor=(0.075, -0.005),
    fontsize=7,
    handletextpad=0.5,
    columnspacing=1.4,
)
sub = fig.add_axes([0.575, 0.012, 0.42, 0.045])
sub.set_xlim(0, 24)
sub.set_ylim(0, 2.4)
sub.axis("off")
for j in range(1, 6):
    sub.plot([1.7 * j], [1.2], marker="o", color=K, markersize=SIZE[j], markeredgewidth=0)
sub.text(9.7, 1.15, "costs 1, 2, 3, 4 or at least 5 more", va="center", fontsize=7)
fig.savefig(out + ".pdf", metadata=dict(Creator=None, Producer=None, CreationDate=None))
fig.savefig(out + ".png", dpi=200)
import collections

print(collections.Counter(min(v[0], 9) if v else "never" for v in M.values()))
