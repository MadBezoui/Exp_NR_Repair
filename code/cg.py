"""CG: implicit hitting-set repair over MUSes (ours) and CG-noMUS (raw cores).

loop: H = min-weight hitting set of the cores found so far; SAT check with assumptions = soft \\ H;
SAT -> H optimal; UNSAT -> core, minimised to a MUS by deletion (farthest-from-absence first,
with core refinement). Speed-ups: disjoint-core phase, greedy hitting sets before exact ones.
The final certificate is always an exact hitting set whose complement is satisfiable.
"""
from __future__ import annotations
import time
from ortools.sat.python import cp_model


def minimise(orc, core, pb, stats, order="far", budget=None, rng=None):
    """Deletion-based MUS with core refinement. order: 'far' = farthest from absence first,
    'near' = closest first, 'random'. With a conflict budget, an undecided test keeps the element
    (the result is then an unsatisfiable core that may not be minimal: stats['nonminimal'] += 1)."""
    if order == "given":
        cur = list(dict.fromkeys(core))
    elif order == "far":
        cur = sorted(set(core), key=lambda e: -pb.dist(e))
    elif order == "near":
        cur = sorted(set(core), key=pb.dist)
    else:
        cur = list(set(core))
        (rng or __import__("random").Random(0)).shuffle(cur)
    i, undecided = 0, False
    while i < len(cur):
        trial = cur[:i] + cur[i + 1:]
        sat, res = orc.solve(trial, budget)
        stats["mus_calls"] = stats.get("mus_calls", 0) + 1
        if sat is None:
            undecided = True
            i += 1
        elif sat:
            i += 1
        else:
            keep = set(res)
            cur = [e for e in trial if e in keep] if keep else trial
    if undecided:
        stats["nonminimal"] = stats.get("nonminimal", 0) + 1
    return cur


class HS:
    """Exact minimum-weight hitting set; master solved by RC2 (MaxSAT) on the set-cover formulation.
    extra hard clauses (lists of (element, polarity)) allow blocking constraints for ranked repairs.
    restrict: optional predicate; elements failing it cannot be released (window stratification)."""

    def __init__(self, weight):
        self.weight, self.cores, self.extra = weight, [], []
        self.ids = {}
        self.restrict = None
        self.time = 0.0

    def _id(self, e):
        return self.ids.setdefault(e, len(self.ids) + 1)

    def add(self, core):
        self.cores.append([self._id(e) for e in core])

    def block(self, C):
        """forbid every superset of correction set C: at least one element of C must be kept."""
        self.extra.append([-self._id(e) for e in C])

    def solve(self, tl=None):
        from pysat.formula import WCNF
        from pysat.examples.rc2 import RC2
        t = time.time()
        W = WCNF()
        for c in self.cores + self.extra:
            W.append(c)
        inv = {i: e for e, i in self.ids.items()}
        for i, e in inv.items():
            if self.restrict is not None and not self.restrict(e):
                W.append([-i])
            else:
                W.append([-i], weight=self.weight[e])
        with RC2(W, solver="g4", adapt=True, exhaust=True, minz=True) as r:
            m = r.compute()
            cost = r.cost
        self.time += time.time() - t
        if m is None:
            return None, None
        self.last = {inv[l] for l in m if l > 0 and l in inv}
        return self.last, int(cost)


def greedy_hs(cores, weight, base=()):
    H = set(base)
    for c in cores:
        if not H.intersection(c):
            H.add(min(c, key=lambda e: weight[e]))
    return H


def violated_of(pb, R):
    """soft elements violated by a roster (changed commitments, unmet target units)."""
    cov = {}
    for (n, d), (s, k) in R.items():
        cov[(d, s, k)] = cov.get((d, s, k), 0) + 1
    out = []
    for e in pb.elements:
        if e[0] == "c":
            if R.get((e[1], e[2])) != pb.s0.get((e[1], e[2])):
                out.append(e)
        elif cov.get(e[1:4], 0) < e[4]:
            out.append(e)
    return out


def run(orc, pb, time_limit=60, use_mus=True, order="far", disjoint=True, greedy=True, budget=20000,
        name=None, trace=None, opt=None, cert_extra=15.0, windows=None):
    """returns (stats, roster). trace: list receiving (t, ub, lb) events."""
    t0 = time.time()
    W = pb.weight
    soft = list(orc.soft)
    st = dict(method=name or ("CG" if use_mus else "CG-raw"), iterations=0, n_cores=0, core_sizes=[], first_mus_size=None,
              first_mus_time=None, first_mus=None, time_first=None, time_best=None, nonminimal=0, mus_calls=0)
    cores = []
    best = [None, None, None]          # cost, roster, violated
    lb = 0
    tr = trace if trace is not None else []

    def add_core(core):
        if use_mus:
            core = minimise(orc, core, pb, st, order, budget)
        cores.append(core)
        st["core_sizes"].append(len(core))
        if core:
            locs.append(max(pb.dist(e) for e in core))
        if st["first_mus_time"] is None:
            st["first_mus_time"] = time.time() - t0
            st["first_mus_size"] = len(core)
            st["first_mus"] = [list(e) for e in core]
        return core

    st["time_first_loop"], st["cost_first_loop"] = None, None
    locs = []

    def upd(model):
        viol = orc.violated(model)
        if st["time_first_loop"] is None:
            st["time_first_loop"] = time.time() - t0
            st["cost_first_loop"] = sum(W[e] for e in viol)
        c = sum(W[e] for e in viol)
        if best[0] is None or c < best[0]:
            best[:] = [c, orc.roster(model), viol]
            now = time.time() - t0
            st["time_best"] = now
            if st["time_first"] is None:
                st["time_first"] = now
            tr.append((now, c, lb))

    timeout = lambda: time.time() - t0 > time_limit
    status = "timeout"
    st["lb_cp"] = None
    if opt is not None:
        # explanation first: one MUS of the whole commitment set, then the optimisation-mode oracle
        sat, res = orc.solve(soft, budget * 5)
        if sat:
            upd(res)
        elif sat is False and res:
            add_core(res)
        if best[0] != 0:
            c, R, lbcp = opt(max(1.0, min(time_limit / 2, time_limit - (time.time() - t0))))
            if R is not None:
                viol = violated_of(pb, R)
                if best[0] is None or c < best[0]:
                    best[:] = [c, R, viol]
                    now = time.time() - t0
                    st["time_best"] = now
                    if st["time_first"] is None:
                        st["time_first"] = now
                    tr.append((now, c, lb))
                st["lb_cp"] = lbcp
                st["time_cp"] = time.time() - t0
                if lbcp is not None and best[0] is not None and best[0] <= lbcp:
                    st["time_cert_cp"] = st["time_cp"]
    if disjoint:
        A = list(soft)
        while not timeout():
            sat, res = orc.solve(A, budget * 5)
            if sat is None:
                break
            if sat:
                upd(res)
                break
            if not res:
                st.update(status="infeasible", time=time.time() - t0, sat_calls=orc.calls)
                return st, None
            cs = set(add_core(res))
            A = [e for e in A if e not in cs]
    hs = HS(W)
    for c in cores:
        hs.add(c)
    def proved_cp():
        return (st.get("lb_cp") is not None and best[0] is not None and best[0] <= st["lb_cp"]
                and time.time() - t0 > st.get("time_cp", 0) + cert_extra)

    wins = list(windows) if windows else [None]
    wi = [0]

    def set_window():
        w = wins[wi[0]]
        hs.restrict = None if w is None else (lambda e, w=w: pb.dist(e) <= w)
        st["window"] = "all" if w is None else w

    def widen():
        if wi[0] < len(wins) - 1:
            wi[0] += 1
            set_window()
            return True
        return False
    set_window()

    while not timeout() and not proved_cp():
        st["iterations"] += 1
        H, lb_new = hs.solve(time_limit - (time.time() - t0))
        if H is None:
            if hs.restrict is not None and widen():
                continue
            break
        if hs.restrict is not None:
            lb_new = lb                    # a restricted master gives no valid bound
        if lb_new > lb:
            lb = lb_new
            tr.append((time.time() - t0, best[0], lb))
        if best[0] is not None and best[0] <= lb:
            status = "optimal"
            st.setdefault("time_cert_cores", time.time() - t0)
            break
        # several disjoint cores per iteration (relative to H), then a greedy hitting set
        A = [e for e in soft if e not in H]
        first = True
        while not timeout():
            sat, res = orc.solve(A, None if first else budget * 5)
            if sat is None:
                break
            if sat:
                upd(res)
                if hs.restrict is not None:
                    widen()
                break
            if not res and first and not H:
                st.update(status="infeasible", time=time.time() - t0, sat_calls=orc.calls)
                return st, None
            first = False
            core = add_core(res)
            hs.add(core)
            if not disjoint:
                break
            cs = set(core)
            A = [e for e in A if e not in cs]
        if best[0] is not None and best[0] <= lb:
            status = "optimal"
            st.setdefault("time_cert_cores", time.time() - t0)
            break
        if greedy:
            G = greedy_hs(cores, W, H)
            for _ in range(3):
                if timeout():
                    break
                sat, res = orc.solve([e for e in soft if e not in G], budget)
                if sat is None:
                    break
                if sat:
                    upd(res)
                    break
                hs.add(add_core(res))
                G = greedy_hs(cores, W, G)
    st["mus_locality_mean"] = (sum(locs) / len(locs)) if locs else None
    st["mus_locality_max"] = max(locs) if locs else None
    st["cert"] = "cores" if status == "optimal" else None
    tc = [x for x in (st.get("time_cert_cp"), st.get("time_cert_cores")) if x is not None]
    st["time_cert"] = min(tc) if tc else None
    st["lb_cores"] = lb
    if status != "optimal" and best[0] is not None and st.get("lb_cp") is not None and st["lb_cp"] >= best[0]:
        status, st["cert"] = "optimal", "cp"
    st.update(status=status if status == "optimal" else ("feasible" if best[0] is not None else "timeout"),
              cost=best[0], lb=lb, time=time.time() - t0, sat_calls=orc.calls, n_cores=len(cores),
              core_min=min(st["core_sizes"], default=None), core_mean=(sum(st["core_sizes"]) / len(cores)) if cores else None,
              core_max=max(st["core_sizes"], default=None), unknown_calls=orc.unknown)
    st.pop("core_sizes")
    st["_cores"] = cores
    st["_violated"] = best[2]
    st["_hs"] = hs
    return st, best[1]


def forced(pb, cores, violated, cstar, time_limit=120, workers=8, exact=True):
    """E6. For each changed commitment e of the optimum:
    exact test: optimal cost with e kept (CP-SAT, proved) > c*;
    core-based sufficient test: min-weight hitting set of the found cores with e removed from each
    (e cannot be released) > c*, or some core becomes empty."""
    import cpm
    t0 = time.time()
    out = []
    for e in [v for v in violated if v[0] == "c"]:
        r = dict(element=f"{e[1]}:{e[2]}", weight=pb.weight[e])
        t = time.time()
        red = [[x for x in M if x != e] for M in cores]
        if any(len(M) == 0 for M in red):
            r["core"] = True
        else:
            hs = HS(pb.weight)
            for M in red:
                hs.add(M)
            _, v = hs.solve()
            r["core"] = v is not None and v > cstar
            r["core_lb"] = v
        r["time_core"] = time.time() - t
        if exact and time.time() - t0 < time_limit:
            t = time.time()
            o, R = cpm.b3(pb, max(1.0, min(30, time_limit - (time.time() - t0))), workers, 0, keep_extra=[(e[1], e[2])])
            if o["status"] == "optimal":
                r["exact"] = o["obj"] > cstar
            elif o["status"] == "infeasible":
                r["exact"] = True
            else:
                r["exact"] = None
            r["exact_cost"] = o.get("obj")
            r["time_exact"] = time.time() - t
        out.append(r)
    return out
