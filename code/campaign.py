"""Campaign driver: runs run_scenario.py parts in parallel pools (resumable: skips finished parts).
  python code/campaign.py pilot|full [tl] [seeds]"""
import itertools, json, os, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scen

HERE = os.path.dirname(os.path.abspath(__file__))


def jobs(mode, seeds):
    if mode == "pilot":
        bases = ["n030w4_h0", "n030w4_h1"]
        cells = [(1, 1), (1, 7), (2, 3), (2, 5), (3, 3), (3, 7)]
        return [(b, k, L, 0) for b in bases for (k, L) in cells]
    if mode == "disrupt":
        import disrupt
        bases = [f"{d}_{c}" for d in scen.BASES_W4 for c in ("h0", "h1")]
        return [(b, kind, sev, 0) for b in bases for kind, sevs in disrupt.KINDS.items() for sev in sevs]
    if mode == "mipall":
        import curtois, ext
        A = [(f"{d}_{c}", k, L, 0) for d in scen.BASES_W4 for c in ("h0", "h1") for k in (1, 2, 3) for L in (1, 3, 5, 7)]
        BC = [(b, 0, 0, 0) for b in ext.list_bases()]
        Dc = [(b, k, L, 0) for b in curtois.bases() for k in (1, 2, 3) for L in (1, 3, 5, 7)]
        return A + BC + Dc
    if mode == "curtois":
        import curtois
        return [(b, k, L, s) for b in curtois.bases() for k in (1, 2, 3) for L in (1, 3, 5, 7) for s in range(seeds)]
    if mode == "add":
        bases = [f"{d}_{c}" for d in scen.BASES_W4 for c in ("h0", "h1")]
        return [(b, k, L, 0) for b in bases for k in (1, 2, 3) for L in (1, 3, 5, 7)]
    if mode == "ext":
        import ext
        return [(b, 0, 0, 0) for b in ext.list_bases()]
    bases = [f"{d}_{c}" for d in scen.BASES_W4 for c in ("h0", "h1")]
    return [(b, k, L, s) for b in bases for k in (1, 2, 3) for L in (1, 3, 5, 7) for s in range(seeds)]


def done(job, part):
    b, k, L, s = job
    sid = f"{b}_{k}{L}_s{s}" if isinstance(k, str) else f"{b}_k{k}_L{L}_s{s}"
    p = os.path.join(scen.RES, "raw", sid, part + ".json")
    if not os.path.exists(p):
        return False
    try:
        return json.load(open(p)).get("done", False)
    except Exception:
        return False


lock = threading.Lock()


def _running(job, part):
    """marker of a part in progress in another campaign process (skipped while its process is alive)."""
    b, k, L, s = job
    sid = f"{b}_{k}{L}_s{s}" if isinstance(k, str) else f"{b}_k{k}_L{L}_s{s}"
    return os.path.join(scen.RES, "raw", sid, part + ".running")


def _alive(pid):
    try:
        import psutil
        return psutil.pid_exists(pid)
    except ImportError:
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True)
        return str(pid) in r.stdout


def run(job, part, tl, workers):
    if done(job, part):
        return
    mk = _running(job, part)
    if os.path.exists(mk):
        try:
            if _alive(int(open(mk).read().strip())):
                return
        except Exception:
            pass
    os.makedirs(os.path.dirname(mk), exist_ok=True)
    open(mk, "w").write(str(os.getpid()))
    try:
        _run(job, part, tl, workers)
    finally:
        try:
            os.remove(mk)
        except OSError:
            pass


def _run(job, part, tl, workers):
    env = dict(os.environ, CP_WORKERS=str(workers))
    t = time.time()
    cmd = [sys.executable, os.path.join(HERE, "run_scenario.py")] + [str(x) for x in job] + [part, str(tl)]
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=tl * 30 + 600)
    except subprocess.TimeoutExpired:
        r = subprocess.CompletedProcess(cmd, "timeout", "", "killed after %ds" % (tl * 30 + 600))
    if r.returncode != 0 and part == "exp":         # native crash of PySAT's MUSX solver (minisat22): retry with g4
        env["MUSX_SOLVER"] = "g4"
        try:
            r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=tl * 30 + 600)
        except subprocess.TimeoutExpired:
            r = subprocess.CompletedProcess(cmd, "timeout", "", "killed after %ds" % (tl * 30 + 600))
    with lock:
        with open(os.path.join(scen.RES, "logs", "campaign.log"), "a") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {job} {part} rc={r.returncode} {time.time() - t:.0f}s {r.stderr[-300:]!r}\n")


if __name__ == "__main__":
    mode = sys.argv[1]
    tl = float(sys.argv[2]) if len(sys.argv) > 2 else 60
    seeds = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    J = jobs(mode, seeds)
    os.makedirs(os.path.join(scen.RES, "logs"), exist_ok=True)
    n_sat = int(os.environ.get("POOL_SAT", "12"))
    n_cp = int(os.environ.get("POOL_CP", "2"))
    parts_sat = os.environ.get("PARTS_SAT", "sat,exp").split(",")
    parts_cp = [p for p in os.environ.get("PARTS_CP", "cp").split(",") if p]
    with ThreadPoolExecutor(n_sat) as ps, ThreadPoolExecutor(n_cp) as pc:
        fs = [ps.submit(run, j, p, tl, 8) for j in J for p in parts_sat if p]
        fs += [pc.submit(run, j, p, tl, 8) for j in J for p in parts_cp]
        for f in fs:
            f.result()
    print("campaign done", mode, len(J))
