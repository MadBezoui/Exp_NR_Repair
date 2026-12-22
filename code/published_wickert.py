"""published_wickert2019.csv from Wickert, Smet and Vanden Berghe (2019), file tables_rerostering.xlsx of their
repository (sheet Table16_17: Lisbon instances, objective = number of changes, unit weights, all constraints hard;
MIP = CPLEX 12.7.1, 8 threads, AMD FX-8150; VND = their variable neighbourhood descent)."""
import os, re
import pandas as pd
import scen
X = os.path.join(scen.ROOT, "data", "downloads", "wickert", "tables_rerostering.xlsx")
HOR = ["complete", "absent_days", "first_to_last", "first_to_end"]


def main():
    d = pd.read_excel(X, "Table16_17", header=None)
    rows = []
    sect = None
    for i, r in d.iterrows():
        v = r[0]
        if r[1] == "MIP":
            sect = "MIP"
        if r[1] == "VND":
            sect = "VND"
        if not (isinstance(v, str) and re.match(r"^[IV]+\d", v)):
            continue
        inst = v.replace("\\", "")
        nm, grp = inst.split("_")
        base = f"lis{grp}-{nm}_{grp}"
        for h, hor in enumerate(HOR):
            c = 1 + 3 * h
            if sect == "MIP":
                rows.append(dict(instance=inst, base=base, horizon=hor, method="MIP-CPLEX", objective=r[c], time_opt=r[c + 1],
                                 time_prove=r[c + 2], gap_pct=None))
            else:
                rows.append(dict(instance=inst, base=base, horizon=hor, method="VND", objective=r[c], gap_pct=r[c + 1],
                                 time_opt=r[c + 2], time_prove=None))
    P = pd.DataFrame(rows)
    P["source"] = "Wickert et al. 2019, tables_rerostering.xlsx (Table16_17), github.com/toniwickert/thesis"
    P.to_csv(os.path.join(scen.RES, "published_wickert2019.csv"), index=False)
    print(P.groupby(["method", "horizon"]).size(), P.head())


if __name__ == "__main__":
    main()
