"""Rerun of the parts still missing once the pipeline (timing + final export) is finished.
1) add parts of A/B/C, 3 at a time; 2) Curtois 23 and 24, strictly one at a time. Total limit 6 h.
python code/final_rerun.py gate   -> exit 0 if at least 90 % of the timing parts are done
python code/final_rerun.py list   -> prints the plan, runs nothing
python code/final_rerun.py run    -> runs it, appends the parts still missing and the cause to failed_parts.txt"""
import json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import campaign, scen
LOGS = os.path.join(scen.RES, "logs")
CAP, CAP_ADD, TL = 6 * 3600, 3 * 3600, 60


def gate():
    import csv
    n = ok = 0
    for r in csv.DictReader(open(os.path.join(scen.ROOT, "results", "timing_sample.csv"))):
        k = r["k"]
        sid = f"{r['base']}_k{k}_L{r['L']}_s{r['seed']}" if k.isdigit() else f"{r['base']}_{k}{r['L']}_s{r['seed']}"
        for p in r["parts"].split(","):
            n += 1
            try:
                ok += bool(json.load(open(os.path.join(scen.ROOT, "results", "timing", "raw", sid, p + ".json"))).get("done"))
            except Exception:
                pass
    print(f"timing parts done: {ok}/{n}")
    return ok >= 0.9 * n


def plan():
    adds = [(m, j, "add") for m, s in (("ext", 3), ("add", 3)) for j in campaign.jobs(m, s) if not campaign.done(j, "add")]
    D = [j for j in campaign.jobs("curtois", 1) if j[0] in ("cur-Instance23", "cur-Instance24")]
    miss = [("curtois", j, p) for p in ("exp", "cp", "add", "sat") for j in D if not campaign.done(j, p)]
    first = [x for x in miss if x[1][0].endswith("24") and x[1][1:3] == (1, 1)]        # one probe per part type on 24
    rest = [x for x in miss if x not in first]
    return adds, first + sorted(rest, key=lambda x: x[1][0])                           # then 23, then the rest of 24


def mem_kills(since):
    """largest working set at which the memory guard killed something since this offset of its log, or None"""
    with open(os.path.join(LOGS, "memguard.log"), errors="replace") as f:
        f.seek(since)
        ws = [float(x.replace(",", ".")) for x in re.findall(r"killed pid=\d+ ws=([\d.,]+)GB", f.read())]
    return max(ws) if ws else None


def run():
    t0 = time.time()
    adds, D = plan()
    cause = {}

    def one_add(x):
        if time.time() - t0 < CAP_ADD:
            campaign.run(x[1], x[2], TL, 8)
        else:
            cause[x] = "not retried: time limit of the rerun"
    with ThreadPoolExecutor(3) as ex:
        list(ex.map(one_add, adds))
    blocked = {}
    for x in D:
        _, j, p = x
        key = (j[0], p)
        if blocked.get(key):
            cause[x] = blocked[key]
            continue
        if CAP - (time.time() - t0) < (4800 if p == "exp" else 2400):
            cause[x] = "not retried: time limit of the rerun"
            continue
        off = os.path.getsize(os.path.join(LOGS, "memguard.log"))
        campaign.run(j, p, TL, 8)
        if not campaign.done(j, p):
            ws = mem_kills(off)
            if ws:
                cause[x] = f"memory: stopped at {ws:.1f} GB while running alone (32 GB machine)"
                blocked[key] = f"memory: not retried, {j[0]} {p} k={j[1]} L={j[2]} already exceeded the memory of the machine alone"
            else:
                cause[x] = "time limit (2400 s) or crash while running alone, see campaign.log"
                if j[0] == "cur-Instance24":     # its 12 cells behave alike (19 Dec: cp and add all reach 2400 s alone)
                    blocked[key] = f"not retried: {j[0]} {p} k={j[1]} L={j[2]} already failed alone (time limit or crash)"
    miss = [x for x in adds + D if not campaign.done(x[1], x[2])]
    with open(os.path.join(LOGS, "failed_parts.txt"), "a") as f:
        for m, j, p in miss:
            f.write(f"{time.strftime('%m-%d %H:%M')}\tfinal_rerun\t{m}\t{j}\t{p}\t{cause.get((m, j, p), 'time limit (2400 s) or crash, see campaign.log')}\n")
    print(f"final rerun: {len(adds) + len(D) - len(miss)} parts recovered, {len(miss)} still missing, {(time.time() - t0) / 3600:.1f} h")


if __name__ == "__main__":
    if sys.argv[1] == "gate":
        sys.exit(0 if gate() else 1)
    if sys.argv[1] == "list":
        a, d = plan()
        print(len(a), "add;", len(d), "D"); print(a[:3], d[:6], sep="\n")
    if sys.argv[1] == "run":
        run()
