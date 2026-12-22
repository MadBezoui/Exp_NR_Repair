"""CNF oracle (PySAT). Hard = R + absence + fixed past; one selector literal per soft element.
Solver: CaDiCaL 1.9.5 ('cd195'), fallback Glucose 4 ('g4')."""
from __future__ import annotations
import time
from pysat.formula import IDPool, WCNF
from pysat.card import CardEnc, EncType
from pysat.solvers import Solver, SolverNames
import inrc2

import os
ENC = {"seq": EncType.seqcounter, "tot": EncType.totalizer, "net": EncType.sortnetwrk, "card": EncType.cardnetwrk, "kmt": EncType.kmtotalizer}[os.environ.get("CARD_ENC", "seq")]
SOLVER = os.environ.get("SAT_SOLVER", "cd195")
try:
    Solver(name=SOLVER).delete()
except Exception:                                  # pragma: no cover
    SOLVER = "g4"


class Oracle:
    def __init__(self, pb, targets_hard=False, commitments=True, targets=True, hard_groups=False):
        """pb: scen.Problem. targets_hard: enforce all target units (background of E3).
        hard_groups: the hard rules (except the one-shift-per-day structure) get a selector per group, which become the
        soft elements (commitments and targets are then left out): used to explain a scenario whose hard rules alone
        are infeasible. Groups: ('min', d, s, k) minimum cover, ('abs', n, d) absence, ('succ', n), ('cons', n),
        ('maxw', n) contract rules of nurse n, ('dis', n) extra disruption rules, ('past', n) frozen past days."""
        self.pb = pb
        self.hard_sel = {}

        def G(key):
            if not hard_groups:
                return []
            if key not in self.hard_sel:
                self.hard_sel[key] = pool.id(("hsel",) + key)
            return [-self.hard_sel[key]]
        I, sc, s0 = pb.inst, pb.sc, pb.s0
        self.pool = pool = IDPool()
        H = self.hard = []
        N, D, S = I.N, I.n_days, len(I.shifts)
        self.x = {}
        for n in range(N):
            for d in range(D):
                for s in range(S):
                    for k in sorted(I.nurse_skills[n]):
                        self.x[n, d, s, k] = pool.id(("x", n, d, s, k))
        y = lambda n, d, s: pool.id(("y", n, d, s))
        w = lambda n, d: pool.id(("w", n, d))
        self.w = w
        for n in range(N):
            for d in range(D):
                ys = []
                for s in range(S):
                    xs = [self.x[n, d, s, k] for k in sorted(I.nurse_skills[n])]
                    for v in xs:
                        H.append([-v, y(n, d, s)])
                    H.append([-y(n, d, s)] + xs)
                    ys.append(y(n, d, s))
                for v in ys:
                    H.append([-v, w(n, d)])
                H.append([-w(n, d)] + ys)
                allx = [self.x[n, d, s, k] for s in range(S) for k in sorted(I.nurse_skills[n])]
                H.extend(CardEnc.atmost(allx, 1, vpool=pool, encoding=ENC).clauses)
        self.cover_lits = {}
        for (d, s, k), mn in I.req_min.items():
            lits = [self.x[n, d, s, k] for n in range(N) if k in I.nurse_skills[n]]
            self.cover_lits[d, s, k] = lits
            if mn > 0:
                H.extend(G(("min", d, s, k)) + cl for cl in CardEnc.atleast(lits, mn, vpool=pool, encoding=ENC).clauses)
        for n in range(N):
            c, h = I.contract[n], I.hist[n]
            wp, sp = inrc2.hist_prefix(I, n)
            for (a, b) in I.forbidden:
                if wp[0] == 1 and sp[0] == a:
                    H.append(G(("succ", n)) + [-y(n, 0, b)])
                for d in range(D - 1):
                    H.append(G(("succ", n)) + [-y(n, d, a), -y(n, d + 1, b)])
            C = c["maximumNumberOfConsecutiveWorkingDays"]
            pre = wp[1] if wp[0] == 1 else 0
            seq = [None] * pre + [w(n, d) for d in range(D)]      # None = worked history day
            for e in range(C, len(seq)):
                win = seq[e - C:e + 1]
                if win[-1] is None:
                    continue
                H.append(G(("cons", n)) + [-v for v in win if v is not None])
            cap = c["maximumNumberOfAssignments"] - h["numberOfAssignments"]
            H.extend(G(("maxw", n)) + cl for cl in CardEnc.atmost([w(n, d) for d in range(D)], max(cap, 0), vpool=pool, encoding=ENC).clauses)
        for (n, d) in sc.absent:
            H.append(G(("abs", n, d)) + [-w(n, d)])
        import disrupt
        ex = getattr(sc, "extra", None)
        if ex:
            for (n, d, s_) in ex["forbid_shift"]:
                H.append(G(("dis", n)) + [-y(n, d, s_)])
            for n in range(N):
                for win in disrupt.windows(I, sc, n):
                    days = [d for d in win[1] if d is not None]
                    H.append(G(("dis", n)) + [-(w(n, d) if win[0] == "w" else y(n, d, win[2])) for d in days])
        for n in range(N):
            for d in range(sc.t0):
                a = s0.get((n, d))
                for (s, k) in [(s, k) for s in range(S) for k in sorted(I.nurse_skills[n])]:
                    H.append(G(("past", n)) + ([self.x[n, d, s, k]] if a == (s, k) else [-self.x[n, d, s, k]]))
        # soft elements
        self.sel, self.elem_of = {}, {}
        for e in pb.elements:
            if e[0] == "c" and commitments:
                _, n, d = e
                v = pool.id(("sel",) + e)
                a = s0.get((n, d))
                H.append([-v, self.x[n, d, a[0], a[1]]] if a else [-v, -w(n, d)])
            elif e[0] == "t" and (targets or targets_hard):
                _, d, s, k, u = e
                v = pool.id(("sel",) + e)
                for cl in CardEnc.atleast(self.cover_lits[d, s, k], u, vpool=pool, encoding=ENC).clauses:
                    H.append([-v] + cl)
                if targets_hard:
                    H.append([v])
                    continue
            else:
                continue
            self.sel[e] = v
            self.elem_of[v] = e
        self.soft = [e for e in pb.elements if e in self.sel]
        if hard_groups:
            for key, v in self.hard_sel.items():
                self.sel[key], self.elem_of[v] = v, key
            self.soft = list(self.hard_sel)
        self.solver = Solver(name=SOLVER, bootstrap_with=H)
        self.calls = 0
        self.deadline = None      # wall-clock time: unbudgeted calls after it raise TimeoutError (explanation benchmark)
        self.unknown = 0
        self.sat_time = 0.0
        self.phases_ok = None

    def warm(self):
        """set solver phases to the published roster (warm start)."""
        pos = {self.x[n, d, s, k] for (n, d), (s, k) in self.pb.s0.items()}
        try:
            self.solver.set_phases([v if v in pos else -v for v in self.x.values()] + list(self.sel.values()))
            self.phases_ok = True
        except Exception:
            self.phases_ok = False
        return self.phases_ok

    def solve(self, elems, budget=None, interrupt_after=None):
        """SAT check with assumptions = selectors of elems. Returns (sat, core_elems or model);
        with a conflict budget, (None, None) when the budget is exhausted."""
        t = time.time()
        self.calls += 1
        a = [self.sel[e] for e in elems]
        if interrupt_after is not None:
            # wall-clock limit on this single call (QuickXplain's time limit). CaDiCaL has no interrupt in PySAT, so the
            # call is cut into slices of 5000 conflicts (learnt clauses are kept); (None, None) once the limit is passed
            end = t + interrupt_after
            while True:
                self.solver.conf_budget(5000)
                r = self.solver.solve_limited(assumptions=a)
                if r is not None or time.time() > end:
                    break
        elif budget is None and self.deadline is not None:
            while True:
                self.solver.conf_budget(5000)
                r = self.solver.solve_limited(assumptions=a)
                if r is not None:
                    break
                if time.time() > self.deadline:
                    self.sat_time += time.time() - t
                    raise TimeoutError
        elif budget is None:
            r = self.solver.solve(assumptions=a)
        else:
            self.solver.conf_budget(budget)
            r = self.solver.solve_limited(assumptions=a)
        self.sat_time += time.time() - t
        if r is None:
            self.unknown += 1
            return None, None
        if r:
            return True, self.solver.get_model()
        core = self.solver.get_core() or []
        return False, [self.elem_of[v] for v in core if v in self.elem_of]

    def roster(self, model):
        ms = set(l for l in model if l > 0)
        return {(n, d): (s, k) for (n, d, s, k), v in self.x.items() if v in ms}

    def violated(self, model):
        ms = set(l for l in model if l > 0)
        return [e for e in self.soft if self.sel[e] not in ms and not self._holds(e, ms)]

    def _holds(self, e, ms):
        I, s0 = self.pb.inst, self.pb.s0
        if e[0] == "c":
            a = s0.get((e[1], e[2]))
            return (self.x[e[1], e[2], a[0], a[1]] in ms) if a else (self.w(e[1], e[2]) not in ms)
        _, d, s, k, u = e
        return sum(1 for v in self.cover_lits[d, s, k] if v in ms) >= u

    def wcnf(self):
        W = WCNF()
        for c in self.hard:
            W.append(c)
        for e in self.soft:
            W.append([self.sel[e]], weight=self.pb.weight[e])
        return W

    def close(self):
        self.solver.delete()
