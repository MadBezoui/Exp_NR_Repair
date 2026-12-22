"""Timing campaign (machine reserved): stratified sample of ~150 scenarios, every timed method, at most
28 requested threads at any time. Results in results/timing/raw (same JSON as the throughput campaigns);
export with RESULTS_DIR=results/timing python code/export.py.

  python code/timing.py sample                 -> results/timing_sample.csv (fixed seed 20261211)
  python code/timing.py run [P] [affinity]     -> P parallel processes (default 2) of 8 threads each;
                                                  affinity 'pcores': process i pinned to logical CPUs 8i..8i+7
                                                  (P-core hyperthreads 0-15 on the i7-14700)
Parts per scenario, run sequentially in one worker (sat -> exp -> cp -> add -> lit -> mip), as in the
throughput campaigns of each family."""
import json, os, random, subprocess, sys, time, threading
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import scen

OUT = os.path.join(scen.ROOT, "results", "timing")
SAMPLE = os.path.join(scen.ROOT, "results", "timing_sample.csv")
PARTS = {"A-abs": "sat,exp,cp,add,lit,mip", "A-other": "sat,exp,cp,add", "B": "sat,exp,cp,add,lit,mip",
         "C": "sat,exp,cp,add,lit,mip", "D": "sat,exp,cp,add,mip"}


def sample(seed=20261211):
    import disrupt, ext, curtois
    rng = random.Random(seed)
    rows = []
    # A absences: 10 sizes x 4 scenarios; the 12 (k, L) cells spread evenly (each cell 3 or 4 times)
    cells = [(k, L) for k in (1, 2, 3) for L in (1, 3, 5, 7)]
    pool = cells * 3 + rng.sample(cells, 4)
    rng.shuffle(pool)
    for i, d in enumerate(scen.BASES_W4):
        for (k, L) in pool[4 * i:4 * i + 4]:
            rows.append(dict(family="A-abs", base=f"{d}_{rng.choice(['h0', 'h1'])}", k=k, L=L, seed=0, size=d))
    # A other disruptions: 18 (kind, severity) cells x 1 + 12 more, sizes spread over the 10 datasets
    ks = [(kind, s) for kind, sevs in disrupt.KINDS.items() for s in sevs]
    extra = rng.sample(ks, 12)
    sizes = scen.BASES_W4 * 3
    rng.shuffle(sizes)
    for (kind, s), d in zip(ks + extra, sizes):
        rows.append(dict(family="A-other", base=f"{d}_{rng.choice(['h0', 'h1'])}", k=kind, L=s, seed=0, size=d))
    # B: 12 strata (type x nurses x weeks), 2-3 per stratum -> 30
    B = [b for b in ext.list_bases() if b.startswith("wk-")]
    strata = {}
    for b in B:
        n = b.split("-", 2)[2].split("_")[0]
        strata.setdefault((b[:4], n), []).append(b)
    keys = sorted(strata)
    take = [3] * 6 + [2] * 6
    rng.shuffle(take)
    for key, t in zip(keys, take):
        for b in rng.sample(strata[key], t):
            rows.append(dict(family="B", base=b, k=0, L=0, seed=0, size=key[1]))
    # C: 19 / 32 nurses x groups I..V -> 20
    C = [b for b in ext.list_bases() if b.startswith("lis")]
    cs = {}
    for b in C:
        g = b.split("-")[0]
        grp = b.split("-")[1].split("_")[0].rstrip("0123456789")
        cs.setdefault((g, grp), []).append(b)
    keys = sorted(cs)
    picks = [rng.choice(cs[k]) for k in keys]
    rest = [b for b in C if b not in picks]
    picks += rng.sample(rest, 20 - len(picks))
    for b in picks:
        rows.append(dict(family="C", base=b, k=0, L=0, seed=0, size=b.split("-")[0]))
    # D: 24 Curtois bases x 1, (k, L) cells rotated
    for i, b in enumerate(sorted(curtois.bases(), key=lambda x: int(x.split("Instance")[1]))):
        k, L = cells[i % 12]
        rows.append(dict(family="D", base=b, k=k, L=L, seed=0, size=b))
    S = pd.DataFrame(rows)
    S["parts"] = S.family.map(PARTS)
    S.to_csv(SAMPLE, index=False)
    print(S.groupby("family").size(), len(S))
    return S


def others_running():
    import psutil
    me = os.getpid()
    out = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        c = " ".join(p.info.get("cmdline") or [])
        if p.info["pid"] != me and ("campaign.py" in c or "run_scenario.py" in c or "chain" in c and ".sh" in c):
            out.append(c[-80:])
    return out


def run(P=2, affinity=None, tl=60):
    import psutil
    busy = others_running()
    if busy:
        sys.exit("throughput campaigns still running, the machine is not reserved:\n" + "\n".join(busy[:10]))
    S = pd.read_csv(SAMPLE)
    os.makedirs(os.path.join(OUT, "logs"), exist_ok=True)
    global ROOT_LOGS
    ROOT_LOGS = os.path.join(os.path.dirname(HERE), "results", "logs")
    env0 = dict(os.environ, RESULTS_DIR=OUT, CP_WORKERS="8", OMP_NUM_THREADS="1", TRACE_ANYTIME="1")
    slots = list(range(P))
    lock = threading.Lock()

    def one(row):
        with lock:
            slot = slots.pop()
        try:
            k = row.k if not str(row.k).isdigit() else int(row.k)
            L = int(row.L)
            for part in row.parts.split(","):
                sid = f"{row.base}_{k}{L}_s{row.seed}" if isinstance(k, str) else f"{row.base}_k{k}_L{L}_s{row.seed}"
                fj = os.path.join(OUT, "raw", sid, part + ".json")
                try:
                    if json.load(open(fj)).get("done"):
                        continue                  # finished part (a partial file from a crash is redone)
                except Exception:
                    pass
                for attempt in (1, 2):            # one automatic retry of a part that crashed
                  t = time.time()
                  p = subprocess.Popen([sys.executable, os.path.join(HERE, "run_scenario.py"), row.base, str(k), str(L),
                                        str(row.seed), part, str(tl)], env=env0, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                  if affinity == "pcores":
                      try:
                          psutil.Process(p.pid).cpu_affinity(list(range(8 * slot, 8 * slot + 8)))
                      except Exception:
                          pass
                  try:                            # same hard limit as the throughput campaigns
                      _, err = p.communicate(timeout=tl * 30 + 600)
                  except subprocess.TimeoutExpired:
                      p.kill()
                      _, err = p.communicate()
                      err += "killed after the hard limit"
                  with lock:
                      with open(os.path.join(OUT, "logs", "timing.log"), "a") as f:
                          f.write(f"{time.strftime('%d %H:%M:%S')} slot{slot} {sid} {part} rc={p.returncode} {time.time() - t:.0f}s {err[-200:]!r}\n")
                  if p.returncode == 0:
                      break
                  if attempt == 2:
                      with lock:
                          with open(os.path.join(ROOT_LOGS, "failed_parts.txt"), "a") as f:
                              f.write(f"{time.strftime('%m-%d %H:%M')}\ttiming\t-\t{sid}\t{part}\n")
        finally:
            with lock:
                slots.append(slot)

    with ThreadPoolExecutor(P) as ex:
        list(ex.map(one, [r for r in S.itertuples()]))
    print("timing done")


if __name__ == "__main__":
    if sys.argv[1] == "sample":
        sample()
    else:
        run(int(sys.argv[2]) if len(sys.argv) > 2 else 2, sys.argv[3] if len(sys.argv) > 3 else None)
