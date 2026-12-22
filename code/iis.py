"""Explanations without constraint programming: irreducible infeasible subsystems (IIS) of the query
'keep every commitment of P', rules R and staffing targets T as rules (T dropped when R + T alone is infeasible,
as for our MUS queries). Only the commitment rows are reported (R and T rows cannot be forced in SCIP's finder).
  IIS-S : SCIP 10 IIS finder (greedy, deletion/additive batches) through PySCIPOpt, on the MIP model;
  IIS-H : Chinneck's elastic filter followed by the deletion filter (Guieu and Chinneck 1999), HiGHS as the
          MIP feasibility solver.
Irreducibility of the commitment set is checked with our SAT oracle (explain.verify)."""
from __future__ import annotations
import os, re, tempfile, time
import mip, mipseq


def _model_with_rows(pb):
    """pywraplp model (HiGHS) with named keep rows for P and named target rows."""
    S, x = mip.build(pb, None, "w", "HIGHS")
    S.Objective().Clear()
    I = pb.inst
    rows = {}
    for (n, d) in pb.commit:
        a = pb.s0.get((n, d))
        name = f"keep_{n}_{d}"
        if a:
            c = S.Constraint(1, S.infinity(), name)
            c.SetCoefficient(x[n, d, a[0], a[1]], 1)
        else:
            c = S.Constraint(-S.infinity(), 0, name)
            for (nn, dd, s, k), v in x.items():
                if nn == n and dd == d:
                    c.SetCoefficient(v, 1)
        rows[name] = ("c", n, d)
    trows = []
    for (d, s, k), p in pb.level.items():
        if p > I.req_min[(d, s, k)]:
            c = S.Constraint(p, S.infinity(), f"tgt_{d}_{s}_{k}")
            for n in range(I.N):
                if (n, d, s, k) in x:
                    c.SetCoefficient(x[n, d, s, k], 1)
            trows.append(c)
    return S, x, rows, trows


def iis_scip(pb, tl=60, additive=None):
    import pyscipopt
    t0 = time.time()
    S, x, rows, trows = _model_with_rows(pb)
    # targets dropped if R + T is infeasible (checked with HiGHS, keep rows relaxed)
    orc = mipseq.MipOracle(pb)
    dropped = orc.targets_dropped
    if dropped:
        for c in trows:
            c.SetLb(-S.infinity())
    mps = S.ExportModelAsMpsFormat(False, False)
    fd, path = tempfile.mkstemp(suffix=".mps")
    os.close(fd)
    open(path, "w").write(mps)
    m = pyscipopt.Model()
    m.hideOutput()
    m.readProblem(path)
    os.remove(path)
    m.setParam("iis/time", max(1.0, tl - (time.time() - t0)))
    if additive is not None:
        m.setParam("iis/greedy/additive", additive)
    m.setParam("limits/time", max(1.0, tl - (time.time() - t0)))
    m.setParam("lp/threads", 1)
    m.setParam("parallel/maxnthreads", 1)
    tb = time.time() - t0
    try:
        iis = m.generateIIS()
        names = [c.name for c in iis.getSubscip().getConss()]
        irr = iis.isSubscipIrreducible()
        infe = iis.isSubscipInfeasible()
    except Exception as e:
        return dict(algo="IIS-S", status="error", note=repr(e)[:200], time=time.time() - t0), None
    els = [rows[nm] for nm in names if nm in rows]
    st = "IIS" if (infe and irr) else ("infeasible-subsystem" if infe else "timeout")
    return dict(algo="IIS-S", status=st, size=len(els), n_rows=len(names), time=time.time() - t0, time_build=tb,
                targets_dropped=dropped, scip_irreducible=irr), els


def iis_highs(pb, tl=60):
    """elastic filter then deletion filter, HiGHS."""
    t0 = time.time()
    deadline = t0 + tl
    orc = mipseq.MipOracle(pb)
    calls_el = 0
    H = set()
    while time.time() < deadline:
        free = {c for c in pb.commit if c not in H}
        o, R = mip.solve(pb, max(1, deadline - time.time()), free, "w", "HIGHS")
        calls_el += 1
        if o["status"] == "infeasible":
            break
        if R is None or o["status"] != "optimal":
            return dict(algo="IIS-H", status="timeout", time=time.time() - t0, elastic_calls=calls_el), None
        viol = {c for c in pb.commit if R.get(c) != pb.s0.get(c)}
        if not viol:
            return dict(algo="IIS-H", status="consistent", time=time.time() - t0), None
        H |= viol
    if time.time() >= deadline:
        return dict(algo="IIS-H", status="timeout", time=time.time() - t0, elastic_calls=calls_el), None
    # NB: the elastic loop above uses the repair objective with targets lexicographic; H is infeasible with R + T
    # only if targets are rules; recheck with the oracle (targets as rules or dropped)
    cand = sorted((("c",) + c for c in H), key=lambda e: -pb.dist(e))
    if orc.feasible(cand) is not False:
        # targets dropped by the query: the elastic set kept targets soft; extend to all P
        cand = sorted((("c",) + c for c in pb.commit), key=lambda e: -pb.dist(e))
    n_el = len(cand)
    i, complete = 0, True
    while i < len(cand):
        if time.time() > deadline:
            complete = False
            break
        trial = cand[:i] + cand[i + 1:]
        r = orc.feasible(trial, max(0.2, deadline - time.time()))
        if r is False:
            cand = trial
        elif r is None:
            complete = False
            break
        else:
            i += 1
    return dict(algo="IIS-H", status="IIS" if complete else "timeout", size=len(cand), elastic_set=n_el,
                elastic_calls=calls_el, deletion_calls=orc.calls, time=time.time() - t0,
                targets_dropped=orc.targets_dropped), cand
