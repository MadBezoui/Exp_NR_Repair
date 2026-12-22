"""One queue for all the revision jobs: at most P processes, memory guard, 25 min per job, resumable (finished files skipped).
Order: audit stage 1, oracle comparison and paired severities, audit stage 2, weights; then the four largest instances of
Family D; then peak memory alone on the machine, two jobs at a time pinned to the performance cores."""
import csv, os, random, subprocess, sys, time
import psutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import revision as RV, revision_audit as RA
OUT, P, LIMIT = RV.OUT, int(sys.argv[1]) if len(sys.argv) > 1 else 20, 1500
LOG = open(os.path.join(OUT, "logs", "queue.log"), "a", buffering=1)
isbig = lambda b: b.startswith(tuple(f"cur-Instance2{i}" for i in range(4)))


def say(*a):
    LOG.write(time.strftime("%H:%M:%S ") + " ".join(map(str, a)) + "\n")


def plan(task):
    rows = list(csv.reader(open(os.path.join(OUT, f"plan_{task}.csv"))))
    if task != "mem":
        random.Random(1).shuffle(rows)
    os.makedirs(os.path.join(OUT, "raw", task), exist_ok=True)
    return [(task, r[0], [os.path.join(HERE, "revision.py"), "job", task] + r, os.path.join(OUT, "raw", task, "__".join(r) + ".json")) for r in rows]


def audit(stage):
    root = RA.ROOTS["full"]
    s = sorted(x for x in os.listdir(root) if not x.startswith("cur-Instance24_") and os.path.exists(os.path.join(root, x, "sat.json")))
    random.Random(2).shuffle(s)
    os.makedirs(os.path.join(OUT, "raw", "audit" + stage), exist_ok=True)
    return [("audit" + stage, x, [os.path.join(HERE, "revision_audit.py"), "job", stage, x], os.path.join(OUT, "raw", "audit" + stage, x + ".json")) for x in s]


def mine():
    """revision jobs alive that this queue did not start (left by an earlier driver)"""
    n = []
    for p in psutil.process_iter(["pid", "cmdline"]):
        c = p.info["cmdline"] or []
        if len(c) > 2 and os.path.basename(c[1]) in ("revision.py", "revision_audit.py") and c[2] == "job":
            n.append((p.info["pid"], tuple(c[3:])))
    return n


def execute(jobs, slots, need_gb, pin=False):
    todo, live, free = [j for j in jobs if not os.path.exists(j[3])], {}, list(range(slots))
    say("phase", len(todo), "jobs", slots, "slots")
    while todo or live:
        for pid in list(live):
            p, j, t, sl, err = live[pid]
            rc = p.poll()
            if rc is None and time.time() - t > LIMIT:
                p.kill(); p.wait(); rc = "limit"
            if rc is not None:
                err.close()
                txt = open(err.name, errors="replace").read()[-500:] if rc != 0 else ""
                os.unlink(err.name)
                say(j[0], " ".join(j[2][2:]), f"rc={rc} {time.time() - t:.0f}s", txt.replace("\n", " | "))
                del live[pid]; free.append(sl)
        if todo and free:
            others = mine()
            known = {i for i, _ in others} - set(live)
            if len(known) + len(live) < slots and psutil.virtual_memory().available > need_gb * 2 ** 30:
                j = todo.pop(0)
                if not os.path.exists(j[3]) and tuple(j[2][2:]) not in {c for _, c in others}:
                    sl = free.pop(0)
                    err = open(os.path.join(OUT, "logs", f"err_{os.getpid()}_{time.time_ns()}.tmp"), "w")
                    p = subprocess.Popen([sys.executable] + j[2], stdout=subprocess.DEVNULL, stderr=err,
                                         env=dict(os.environ, REV_OUT=j[3], OMP_NUM_THREADS="1"), creationflags=0x08000000)
                    if pin:
                        psutil.Process(p.pid).cpu_affinity(list(range(8 * sl, 8 * sl + 8)))
                    live[p.pid] = (p, j, time.time(), sl, err)
                    time.sleep(0.3)
                    continue
        time.sleep(0.5)


if __name__ == "__main__":
    A = audit("1") + plan("xval") + plan("p2") + audit("2") + plan("wt")
    execute([j for j in A if not isbig(j[1])], P, 4)
    execute([j for j in A if not isbig(j[1])], P, 4)          # one retry of the jobs without a result
    execute([j for j in A if isbig(j[1])], 3, 12)
    execute(plan("mem"), 2, 6, pin=True)
    left = [j for j in A + plan("mem") if not os.path.exists(j[3])]
    say("END", len(left), "jobs without a result")
