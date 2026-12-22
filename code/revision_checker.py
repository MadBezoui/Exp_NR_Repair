"""Agreement between the cost declared by each method and the cost recomputed from its roster by the checker, for all
rows of results/runs.csv with a repair -> results/revision/checker_agreement.csv (one line per row)."""
import glob, json, os
import pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
CODE = {"B1": "GRD", "B2": "REOPT", "B3": "CPD", "B4": "LNS"}
runs = pd.read_csv(os.path.join(RES, "runs.csv"), low_memory=False)
runs = runs[runs.cost.notna()][["family", "scenario", "method", "status", "cost", "changes", "targets_given_up", "valid"]]
WT = pd.read_csv(os.path.join(RES, "scenarios.csv")).set_index("scenario").WT.to_dict()
raw = {}
for sid in set(runs.scenario):
    for f in glob.glob(os.path.join(RES, "raw", sid, "*.json")):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        part = os.path.basename(f)[:-5]
        for m in d.get("methods", []):
            if m.get("cost") is not None:
                raw.setdefault((sid, CODE.get(m["method"], m["method"])), []).append((part, m))


def declared(m, name):
    """(source, value, what the checker value must be): the value the method itself reports"""
    if name in ("IP-MP", "MIP-MP"):
        return "objective (number of changes)", m.get("obj"), "changes"
    if name in ("FAIR", "MIP-FAIR"):
        return "none (own convex objective)", None, None
    if m.get("obj") is not None:
        return "objective", m["obj"], "cost"
    ub = [p[1] for p in (m.get("trace") or []) if len(p) > 1 and p[1] is not None]
    if ub:
        return "incumbent of the search", ub[-1], "cost"
    b = [x for x in (m.get("lb"), m.get("lb_cp")) if x is not None]
    if m.get("status") == "optimal" and b:
        return "proven bound at optimality", max(b), "cost"
    return "none", None, None


out = []
for r in runs.itertuples():
    c = raw.get((r.scenario, r.method), [])
    if not c:
        out.append(dict(r._asdict(), source="raw line not found")); continue
    part, m = c[-1]
    src, v, kind = declared(m, r.method)
    ref = r.cost
    if kind == "changes":                                    # unit objective: 1 per change + a large weight per missing unit
        ref = r.changes
        if v is not None:
            v = round(v) % 10 ** 7 if round(v) >= 10 ** 7 else v
    o = dict(r._asdict(), n_raw=len(c), source=src, declared=v, recomputed=ref, runs_equals_raw=abs(m["cost"] - r.cost) < 1e-6)
    if v is not None:
        o["difference"] = round(v - ref, 6)
        o["equal"] = abs(v - ref) < 1e-4
    out.append(o)
D = pd.DataFrame(out).drop(columns="Index")
os.makedirs(os.path.join(RES, "revision"), exist_ok=True)
D.to_csv(os.path.join(RES, "revision", "checker_agreement.csv"), index=False)
print(len(D), "rows; same cost in runs.csv and raw:", (D.runs_equals_raw == True).sum(), "duplicates:", (D.n_raw > 1).sum())
g = D.groupby("source").agg(rows=("cost", "size"), compared=("equal", "count"), equal=("equal", lambda s: (s == True).sum()))
print(g)
X = D[D.equal == False]
print(X.groupby(["method", "status", "source"]).difference.describe().to_string())
print(X.head(25).to_string())
print(D.groupby(["method"]).agg(n=("cost","size"), valid=("valid", lambda s: (s == True).sum()), cmp=("equal","count"), eq=("equal", lambda s:(s==True).sum())).to_string())
