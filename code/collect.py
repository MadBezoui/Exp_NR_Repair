"""Collect results/raw/*/{sat,exp,cp}.json into scenarios.csv, runs.csv, explanations.csv, forced.csv, trace.csv."""
import glob, json, os, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scen


def fam(info):
    f = info.get("family", "")
    return "A-inrc2-w4" if f in ("inrc2-w4", "") else f


def main(sel=None):
    S, R, E, F, T = [], [], [], [], []
    for d in sorted(glob.glob(os.path.join(scen.RES, "raw", "*"))):
        info = None
        for part in ("sat", "exp", "cp"):
            p = os.path.join(d, part + ".json")
            if not os.path.exists(p):
                continue
            try:
                j = json.load(open(p))
            except Exception:
                continue
            info = j["info"]
            info["family"] = fam(info)
            base = dict(family=info["family"], base=info["base"], scenario=info["scenario"], k=info["k"], L=info["L"],
                        nurses=info["n_nurses"], P=info["P"], T=info["T"])
            for m in j.get("methods", []):
                r = dict(base)
                tr = m.pop("trace", None)
                for x in ("first_mus",):
                    m.pop(x, None)
                r.update(m)
                R.append(r)
                for (t, ub, lb) in (tr or []):
                    T.append(dict(base, method=m["method"], t=t, ub=ub, lb=lb))
            for e in j.get("explanations", []):
                r = dict(base)
                r.update(e)
                E.append(r)
            for f in j.get("forced", []):
                r = dict(base)
                r.update(f)
                F.append(r)
            for err in j.get("errors", []):
                R.append(dict(base, method=f"ERROR-{part}", status="error", error=err[-300:]))
        if info:
            S.append(info)
    out = os.path.join(scen.RES, "tables")
    os.makedirs(out, exist_ok=True)
    for name, rows in (("scenarios", S), ("runs", R), ("explanations", E), ("forced", F), ("trace", T)):
        pd.DataFrame(rows).to_csv(os.path.join(scen.RES, name + ".csv"), index=False)
    print({k: len(v) for k, v in (("scenarios", S), ("runs", R), ("explanations", E), ("forced", F), ("trace", T))})


if __name__ == "__main__":
    main()
