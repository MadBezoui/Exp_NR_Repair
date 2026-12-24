"""The running example of the article: five nurses, five days, Clara absent on Wednesday and Thursday.

python example/ward.py      prints the repair, its bill, the shortest reasons, the answers and the card"""

import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), os.path.dirname(os.path.dirname(HERE))]
import inrc2, scen

NURSES = ["Anna", "Ben", "Clara", "David", "Emma"]
ROSTER = [
    "- - - - e",
    "- e e e -",
    "n - e n n",
    "e e n - e",
    "e n - e -",
]  # Monday to Friday, e early, n night, - off


def ward(absent=((2, 2), (2, 3)), t0=2):
    n, days = len(NURSES), 5
    inst = inrc2.Instance(
        name="ward",
        skills=["nurse"],
        shifts=["Early", "Night"],
        shift_min=[1, 1],
        shift_max=[9, 9],
        forbidden={(1, 0)},
        nurses=NURSES,
        nurse_skills=[{0}] * n,
        contract=[
            dict(maximumNumberOfConsecutiveWorkingDays=3, maximumNumberOfAssignments=99) for _ in range(n)
        ],
        hist=[
            dict(
                numberOfConsecutiveWorkingDays=0,
                numberOfConsecutiveDaysOff=1,
                lastAssignedShiftType="None",
                numberOfAssignments=0,
                numberOfConsecutiveAssignments=0,
            )
            for _ in range(n)
        ],
        n_days=days,
        req_min={(d, s, 0): m for d in range(days) for s, m in ((0, 2), (1, 1))},
        req_opt={(d, s, 0): m for d in range(days) for s, m in ((0, 2), (1, 1))},
        off_req=[],
    )
    s0 = {
        (i, d): ("en".index(v), 0) for i, r in enumerate(ROSTER) for d, v in enumerate(r.split()) if v != "-"
    }
    return scen.Problem(
        scen.Scenario(
            "ward",
            len({a for a, _ in absent}),
            2,
            0,
            t0,
            sorted({d for _, d in absent}),
            sorted({a for a, _ in absent}),
            family="example",
            cells=list(absent),
        ),
        inst,
        s0,
    )


if __name__ == "__main__":
    from repair import Repair, changes
    from reasons import Reasons, integers
    from rules import cliques_of
    from card import card, Words
    import proof

    pb = ward()
    W = Words(pb)
    cl = cliques_of(pb.inst)
    r = Repair(pb)
    C = changes(pb, r.roster)
    show = lambda R: "\n".join(
        f"  {NURSES[n]:6s} " + " ".join("en"[R[n, d][0]] if (n, d) in R else "-" for d in range(5))
        for n in range(5)
    )
    print("published\n" + show(pb.s0))
    print(f"repair, cost {r.cost}, {r.how}, {r.pivots} pivots\n" + show(r.roster))
    print("changes", [W.change(w, r.roster) for w in C])
    b = integers(r.bill())
    print("bill")
    [print(f"  {m} x {W.rule(t)}") for t, m in b.items()]
    print("  pays", proof.pays(pb, b, 1, cl))
    print(
        "margins",
        {
            (NURSES[n], "Mon Tue Wed Thu Fri".split()[d]): (pb.commit[n, d], round(r.margin(("c", n, d)), 6))
            for n, d in pb.commit
        },
    )
    Z = Reasons(pb, r.roster, C, r.rules)
    Q = [Z.reason(w) for w in C]
    for o in Q:
        print(
            "reason of",
            W.rule(o["change"]),
            "| violation",
            round(o["violation"], 6),
            "| pivots",
            o["pivots"],
            "| checked",
            proof.adds_up(pb, o["proof"], cl),
        )
        [print(f"  {m} x {W.rule(t)}") for t, m in o["proof"].items()]
    A = [r.spare(w) for w in C]
    for w, o in zip(C, A):
        print(
            "without",
            W.rule(w),
            "->",
            o["status"],
            o["cost"],
            o["kind"],
            [W.change(e, o["roster"]) for e in changes(pb, o["roster"])] if o["roster"] else "",
        )
    print("David Thursday night", {k: v for k, v in r.propose(3, 3, 1, 0).items() if k != "roster"})
    print("Emma early Wednesday", {k: v for k, v in r.propose(4, 2, 0, 0).items() if k != "roster"})
    print("who else", {NURSES[n]: v for n, v in r.involve().items()})
    print("\n".join(card(pb, r, Q, A)))
