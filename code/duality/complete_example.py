"""The complete example of the article: its card, and the extra cost of touching every nurse-day.

python complete_example.py n030w4_h0_k2_L1_s0 <output file>.json"""

import json, math, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import run_scenario
from run import arguments
from rules import cliques_of, HINF
from repair import Repair, changes
from reasons import Reasons, whole_bill
from card import card
import proof

sid = sys.argv[1]
pb = run_scenario.problem(*arguments(sid))
I = pb.inst
cl = cliques_of(I)
T = time.time()
r = Repair(pb)
t1 = time.time() - T
C = changes(pb, r.roster)
b = r.bill()
Z = Reasons(pb, r.roster, C, r.rules)
R = [Z.reason(w) for w in C]
t2 = time.time() - T
S = [r.spare(w) for w in C]
t3 = time.time() - T
text = card(pb, r, R, S)
t4 = time.time() - T
V = r.involve()
t5 = time.time() - T
q, u = whole_bill(b)
print(
    "bill",
    len(b),
    proof.pays(pb, q, u, cl),
    "reasons",
    [proof.adds_up(pb, x["proof"], cl) for x in R],
    [x["size"] for x in R],
    [len(x["proof"]) for x in R],
)
print(
    "cost",
    r.cost,
    r.how,
    "cols",
    r.lp.n,
    "rows",
    len(r.lp.names),
    "pivots",
    r.pivots,
    "times",
    [round(x, 3) for x in (t1, t2, t3, t4, t5)],
    "commitments",
    len(pb.commit),
)
print("\n".join(text))
print(
    "nurses at the same cost",
    [I.nurses[n] for n, x in V.items() if x[1] and n not in {w[1] for w in C}],
    "away",
    sum(x[0] > 0 for x in V.values()),
    "of",
    I.N,
)
P = r.lp
P.bounds({})
P.solve()
h = P.h
home = h.getBasis()
M = {}
t = time.time()
for n, d in pb.commit:
    a = pb.s0.get((n, d))
    h.setBasis(home)
    if a:
        j = P.duty["c", n, d]
        P.bounds({j: (0.0, 0.0)})
    else:
        j = P.off["c", n, d]
        P.bounds({j: (1.0, 1.0)})
    st, v, _ = P.solve(60)
    M[f"{n},{d}"] = (
        None
        if st == "Infeasible"
        else [max(0, math.ceil(v - 1e-6) - r.cost), bool(P.whole()), r.margin(("c", n, d))]
    )
print(
    "map",
    len(M),
    "seconds",
    round(time.time() - t, 2),
    "not whole",
    sum(1 for v in M.values() if v and not v[1]),
    "impossible",
    sum(v is None for v in M.values()),
)
json.dump(
    dict(
        scenario=sid,
        nurses=I.nurses,
        days=I.n_days,
        t0=pb.sc.t0,
        shifts=I.shifts,
        skills=I.skills,
        absent=[list(map(int, c)) for c in pb.sc.absent],
        published={f"{n},{d}": list(map(int, a)) for (n, d), a in pb.s0.items()},
        repair={f"{n},{d}": list(map(int, a)) for (n, d), a in r.roster.items()},
        map=M,
        card=text,
        changes=[str(w) for w in C],
    ),
    open(sys.argv[2], "w"),
)
