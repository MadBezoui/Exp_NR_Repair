"""All the scenarios, part after part. Can be stopped and started again: finished files are skipped.

    python campaign.py <file with one scenario id per line> <output folder> [processes] [share folder] [parts]

Parts that are timed run one process per performance core. The largest wards come last, three at a time (memory).
"prices" and "check" are run without times and may use every core.
progress.json and, at the end, one archive with all the files are written to the share folder."""

import concurrent.futures as cf, json, os, re, subprocess, sys, threading, time, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = os.path.join(HERE, "run.py")
ORDER = (
    tuple(sys.argv[5].split(","))
    if len(sys.argv) > 5
    else ("answers", "others", "prices", "check", "compare", "rules")
)
LARGE = re.compile("Instance2[234]_")
LIMITS = dict(answers=6000, others=600, prices=1800, check=1800, compare=900, rules=1200)


def cores():
    """first logical processor of every performance core, then the other processors"""
    n = os.cpu_count()
    if n == 28:
        return list(range(0, 16, 2)), list(
            range(28)
        )  # Core i7-14700: 8 performance cores with two threads, 12 efficient cores
    return list(range(n)), list(range(n))


def one(sid, part, folder, free, log):
    if os.path.exists(os.path.join(folder, part, sid + ".json")):
        return
    cpu = free.pop()
    env = dict(os.environ, OMP_NUM_THREADS="1", PYTHONHASHSEED="0")
    try:
        import psutil

        p = subprocess.Popen(
            [sys.executable, RUN, sid, part, folder],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=env,
            text=True,
        )
        psutil.Process(p.pid).cpu_affinity([cpu])
        try:
            e = p.communicate(timeout=LIMITS[part])[1]
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            e = "time"
        if p.returncode:
            log.append(f"{part} {sid} {e[-400:]}")
    except Exception as x:
        log.append(f"{part} {sid} {x!r}")
    finally:
        free.append(cpu)


def main():
    ids = open(sys.argv[1]).read().split()
    folder = sys.argv[2]
    P = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    share = sys.argv[4] if len(sys.argv) > 4 else folder
    os.makedirs(folder, exist_ok=True)
    fast, every = cores()
    log, T, stop = [], time.time(), threading.Event()
    state = {}

    def tell():
        done = {
            p: len(os.listdir(os.path.join(folder, p))) if os.path.isdir(os.path.join(folder, p)) else 0
            for p in ORDER
        }
        with open(os.path.join(share, "progress.json"), "w") as h:
            json.dump(
                dict(
                    state,
                    scenarios=len(ids),
                    done=done,
                    errors=len(log),
                    last_errors=[e[:120] + " ... " + e[-200:] for e in log[-12:]],
                    minutes=round((time.time() - T) / 60, 1),
                    clock=time.strftime("%Y-%m-%d %H:%M:%S"),
                ),
                h,
                indent=1,
            )

    def pulse():
        while not stop.wait(60):
            try:
                tell()
            except OSError:
                pass

    threading.Thread(target=pulse, daemon=True).start()
    for part in ORDER:
        state["part"] = part
        use = (every if part in ("prices", "check") else fast)[: P or None]
        free = list(use)
        os.makedirs(os.path.join(folder, part), exist_ok=True)
        tell()
        for group, n in (
            ([s for s in ids if not LARGE.search(s)], len(use)),
            ([s for s in ids if LARGE.search(s)], min(3, len(use))),
        ):
            with cf.ThreadPoolExecutor(n) as X:
                list(X.map(lambda s: one(s, part, folder, free, log), group))
        with zipfile.ZipFile(os.path.join(share, f"duality_{part}.zip"), "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(os.listdir(os.path.join(folder, part))):
                z.write(os.path.join(folder, part, f), f"{part}/{f}")
        for f in {folder, share}:
            with open(os.path.join(f, f"errors_{part}.txt"), "w") as h:
                h.write("\n".join(e for e in log if e.startswith(part)))
    state["part"] = "finished"
    stop.set()
    tell()


if __name__ == "__main__":
    main()
