"""Compare the campaign with the costs of a previous run of the scenarios of Families A to D.

python verify.py <output folder> [scenario ids to run first]"""

import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
folder = sys.argv[1]
want = json.load(open(os.path.join(HERE, "expected.json")))
for s in sys.argv[2:]:
    subprocess.run([sys.executable, os.path.join(HERE, "run.py"), s, "answers", folder], check=True)
D = os.path.join(folder, "answers")
same, other, todo = 0, [], 0
for s, (status, cost) in want.items():
    f = os.path.join(D, s + ".json")
    if not os.path.exists(f):
        todo += 1
        continue
    o = json.load(open(f))
    ok = (
        o["status"] == status
        and (o["cost"] == cost or status == "infeasible")
        and o.get("verified", True)
        and all(x.get("ok") for x in o.get("reasons", ()))
    )
    if ok:
        same += 1
    else:
        other.append((s, status, cost, o["status"], o["cost"]))
print(f"{same} as expected, {len(other)} different, {todo} not run")
print("\n".join(map(str, other[:20])))
