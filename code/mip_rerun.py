"""Rerun the mip part of the scenarios started before the one-thread HiGHS fix (12:47:17 on 11 Dec),
listed in results/logs/mip_rerun_list.txt. Old files are moved (not deleted) to results/raw_mip_oldthreads/<sid>/.
Prints the MIP-SEQ answer statuses before / after.  python code/mip_rerun.py [P]"""
import json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scen

RAW = os.path.join(scen.RES, "raw")
OLD = os.path.join(scen.RES, "raw_mip_oldthreads")


def parse(sid):
    base, rest = sid.rsplit("_k", 1)
    k, rest = rest.split("_L", 1)
    L, s = rest.split("_s")
    return base, k, L, s


def seq_status(j):
    m = next((m for m in j.get("methods", []) if m.get("method") == "MIP-SEQ"), None)
    if not m:
        return None
    return dict(status=m.get("status"), expl_complete=m.get("expl_complete"), expl_size=m.get("expl_size"),
                forced=m.get("forced"), forced_undecided=m.get("forced_undecided"),
                n_alt=len(m.get("alternatives") or []), why=[(w.get("complete"), w.get("size")) for w in m.get("whynot") or []])


def one(sid):
    src = os.path.join(RAW, sid, "mip.json")
    dst = os.path.join(OLD, sid, "mip.json")
    if not os.path.exists(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
    if not os.path.exists(src):
        b, k, L, s = parse(sid)
        subprocess.run([sys.executable, os.path.join(HERE, "run_scenario.py"), b, k, L, s, "mip", "60"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    a = seq_status(json.load(open(dst)))
    n = seq_status(json.load(open(src))) if os.path.exists(src) else None
    return sid, a, n


if __name__ == "__main__":
    P = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    sids = open(os.path.join(scen.RES, "logs", "mip_rerun_list.txt")).read().split()
    with ThreadPoolExecutor(P) as ex:
        res = list(ex.map(one, sids))
    ch = [(s, a, n) for s, a, n in res if a != n]
    with open(os.path.join(scen.RES, "logs", "mip_rerun_report.json"), "w") as f:
        json.dump(dict(n=len(res), changed=ch), f, indent=1)
    keys = ["status", "expl_complete", "forced_undecided", "n_alt"]
    print("rerun", len(res), "MIP-SEQ records differing:", len(ch))
    for k in keys:
        print(k, "changed in", sum(1 for _, a, n in res if (a or {}).get(k) != (n or {}).get(k)))
