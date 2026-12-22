"""Published roster s0 for one base instance: CP-SAT, R hard, objective = INRC-II soft penalties
(S1-S7, the full INRC-II cost), 8 workers, 300 s, seed 0.  python code/publish.py <base> [tl] [workers]"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import inrc2, scen, cpm

if __name__ == "__main__":
    base = sys.argv[1]
    tl = float(sys.argv[2]) if len(sys.argv) > 2 else 300
    wk = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    inst = scen.load_base(base)
    t = time.time()
    S, st, M = cpm.publish(inst, tl, wk, 0)
    R = M.extract(S)
    hard, cost, b = inrc2.evaluate(inst, R, detail=True)
    viol = scen.check_R(inst, R)
    os.makedirs(os.path.dirname(scen.s0_path(base)), exist_ok=True)
    json.dump(dict(base=base, status=S.StatusName(st), objective=S.ObjectiveValue(), bound=S.BestObjectiveBound(),
                   inrc2_cost=cost, breakdown=b, inrc2_hard=hard, R_violations=len(viol), time=time.time() - t,
                   n_nurses=inst.N, n_days=inst.n_days, workers=wk, seed=0, time_limit=tl,
                   roster=[[n, d, s, k] for (n, d), (s, k) in sorted(R.items())]), open(scen.s0_path(base), "w"))
    inrc2.write_solution_files(inst, R, os.path.join(scen.RES, "s0", base + "_sol"), "Sol")
    print(base, S.StatusName(st), cost, S.BestObjectiveBound(), "R violations", len(viol))
