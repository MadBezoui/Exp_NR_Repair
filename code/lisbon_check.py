"""Lisbon (family C): INRC-II breakdown of the published rosters and of Wickert's published MIP reroster
solutions (horizon COMPLETE), and their number of changes."""
import os, sys, glob
import pandas as pd
import ext, inrc2, scen
RES = os.path.join(scen.ROOT, "data", "downloads", "wickert_res", "rerostering_results", "lisbon", "mip")
HOR = {"COMPLETE": "complete", "ABSENT_DAYS": "absent_days", "FIRST_ABSENT_LAST_ABSENT": "first_to_last", "FIRST_ABSENT_END_PLANNING": "first_to_end"}


def their_solution(name, hor):
    g, i = name.split("-", 1)
    d = os.path.join(RES, hor, g[3:], i)
    I = ext.load_original(name)
    R = {}
    for w in range(I.n_days // 7):
        f = os.path.join(d, f"sol-week{w}.txt")
        if not os.path.exists(f):
            return None
        for n, dd, s, k in ext.read_assign(I, f, w):
            R[(n, dd)] = (s, k)
    return R


def main():
    P = pd.read_csv(os.path.join(scen.RES, "published_wickert2019.csv"))
    rows = []
    for b in [x for x in ext.list_bases() if x.startswith("lis")]:
        I = ext.load_original(b)
        _, s0, ab = ext.load(b)
        h0, c0, br0 = inrc2.evaluate(I, s0, detail=True)
        r = dict(base=b, s0_hard=h0, s0_soft=c0, **{"s0_" + k: v for k, v in br0.items()})
        for hor, h in HOR.items():
            R = their_solution(b, hor)
            if R is None:
                continue
            hh, cc, br = inrc2.evaluate(I, R, detail=True)
            abs_ = set(ab)
            st = sum(1 for n in range(I.N) for d in range(I.n_days) if (n, d) not in abs_ and ((n, d) in R) != ((n, d) in s0))
            anych = sum(1 for n in range(I.N) for d in range(I.n_days) if (n, d) not in abs_ and R.get((n, d)) != s0.get((n, d)))
            pub = P[(P.base == b) & (P.horizon == h) & (P.method == "MIP-CPLEX")].objective
            r.update({f"{h}_hard": hh, f"{h}_soft": cc, f"{h}_status_changes": st, f"{h}_any_changes": anych,
                      f"{h}_published": (pub.iloc[0] if len(pub) else None), f"{h}_absent_worked": sum(1 for c in abs_ if c in R)})
        rows.append(r)
    D = pd.DataFrame(rows)
    D.to_csv(os.path.join(scen.RES, "lisbon_check.csv"), index=False)
    print(D[[c for c in D.columns if c.startswith("s0_")]].describe().T[["mean", "max"]])
    for h in HOR.values():
        if f"{h}_published" in D:
            print(h, "hard>0:", (D[f"{h}_hard"] > 0).sum(), "soft>0:", (D[f"{h}_soft"] > 0).sum(),
                  "status==pub:", (D[f"{h}_status_changes"] == D[f"{h}_published"]).sum(),
                  "any==pub:", (D[f"{h}_any_changes"] == D[f"{h}_published"]).sum(), "/", len(D))


if __name__ == "__main__":
    main()
