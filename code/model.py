"""CP-SAT model of static (whole-horizon) INRC-II. Objective == inrc2.evaluate soft cost (checked in tests)."""
from __future__ import annotations
from ortools.sat.python import cp_model
from inrc2 import Instance, W, hist_prefix


class Model:
    def __init__(self, inst: Instance, soft=True, req_min=None, absent=(), enforce=None):
        """req_min: override of minimum coverage; absent: iterable of (n, d) forced off.
        enforce: optional dict name->BoolVar; if given, coverage and absence constraints are
        enforced only when the literal returned by enforce_lit(key) is true (for MUS extraction)."""
        self.inst, self.m = inst, cp_model.CpModel()
        m, I = self.m, inst
        self.req_min = dict(I.req_min if req_min is None else req_min)
        self.assump = {}                      # key -> literal (only when enforce=True)
        self.enforce = enforce
        N, D, S = I.N, I.n_days, len(I.shifts)
        self.x, self.y, self.w = {}, {}, {}
        for n in range(N):
            for d in range(D):
                for s in range(S):
                    lits = []
                    for k in sorted(I.nurse_skills[n]):
                        v = m.NewBoolVar(f"x{n}_{d}_{s}_{k}")
                        self.x[n, d, s, k] = v
                        lits.append(v)
                    ys = m.NewBoolVar(f"y{n}_{d}_{s}")
                    m.Add(sum(lits) == ys)
                    self.y[n, d, s] = ys
                wv = m.NewBoolVar(f"w{n}_{d}")
                m.Add(sum(self.y[n, d, s] for s in range(S)) == wv)   # H1 single assignment
                self.w[n, d] = wv
        # H2 minimum coverage (+ optional enforcement literal)
        self.cnt = {}
        for (d, s, k), mn in self.req_min.items():
            c = sum(self.x[n, d, s, k] for n in range(N) if (n, d, s, k) in self.x)
            self.cnt[d, s, k] = c
            if mn > 0:
                ct = m.Add(c >= mn)
                if enforce is not None:
                    ct.OnlyEnforceIf(self._lit(("cover", d, s, k)))
        # H3 forbidden successions (incl. history)
        for n in range(N):
            wp, sp = hist_prefix(I, n)
            for (a, b) in I.forbidden:
                if wp[0] == 1 and sp[0] == a:
                    m.Add(self.y[n, 0, b] == 0)
                for d in range(D - 1):
                    m.AddBoolOr([self.y[n, d, a].Not(), self.y[n, d + 1, b].Not()])
        # disruption: absences
        for (n, d) in absent:
            ct = m.Add(self.w[n, d] == 0)
            if enforce is not None:
                ct.OnlyEnforceIf(self._lit(("absent", n, d)))
        self.terms = []                        # (weight, linear expr / var)
        if soft:
            self._soft()

    def _lit(self, key):
        if key not in self.assump:
            self.assump[key] = self.m.NewBoolVar(str(key))
        return self.assump[key]

    # ------------------------------------------------------------------ soft constraints
    def _penal_runs(self, seq, prefix, lo, hi, weight):
        """seq: list of 0/1 constants or literals (prefix constants first). Mirrors inrc2._cons_cost."""
        m, L = self.m, len(seq)
        is_c = lambda v: isinstance(v, int)
        # max: every all-ones window of length hi+1 that ends on a decision day costs 1
        if hi < L:
            for e in range(max(hi, prefix), L):
                win = seq[e - hi:e + 1]
                if any(is_c(v) and v == 0 for v in win):
                    continue
                lits = [v for v in win if not is_c(v)]
                p = m.NewBoolVar("")
                m.AddBoolOr([l.Not() for l in lits] + [p])
                self.terms.append((weight, p))
        # min: closed run of length l < lo starting at st
        for st in range(L):
            for l in range(1, lo):
                if st + l >= L:
                    break
                pat = ([(seq[st - 1], 0)] if st > 0 else []) + [(seq[i], 1) for i in range(st, st + l)] + [(seq[st + l], 0)]
                if any(is_c(v) and v != want for v, want in pat):
                    continue
                lits = [(v if want else v.Not()) for v, want in pat if not is_c(v)]
                if not lits:
                    continue
                p = m.NewBoolVar("")
                m.AddBoolOr([l_.Not() for l_ in lits] + [p])
                self.terms.append((weight * (lo - l), p))

    def _soft(self):
        m, I = self.m, self.inst
        N, D, S = I.N, I.n_days, len(I.shifts)
        for (d, s, k), o in I.req_opt.items():
            if o > 0:
                sh = m.NewIntVar(0, o, "")
                m.Add(sh >= o - self.cnt[d, s, k])
                self.terms.append((W["cover"], sh))
        for (n, d, s) in I.off_req:
            self.terms.append((W["pref"], self.w[n, d] if s is None else self.y[n, d, s]))
        for n in range(N):
            c, h = I.contract[n], I.hist[n]
            wp, sp = hist_prefix(I, n)
            pre = [wp[0]] * wp[1]
            work = [self.w[n, d] for d in range(D)]
            self._penal_runs(pre + work, len(pre), c["minimumNumberOfConsecutiveWorkingDays"], c["maximumNumberOfConsecutiveWorkingDays"], W["cons_work"])
            self._penal_runs([1 - v for v in pre] + [v.Not() for v in work], len(pre), c["minimumNumberOfConsecutiveDaysOff"], c["maximumNumberOfConsecutiveDaysOff"], W["cons_off"])
            for s in range(S):
                pl = sp[1] if sp[0] == s else 0
                self._penal_runs([1] * pl + [self.y[n, d, s] for d in range(D)], pl, I.shift_min[s], I.shift_max[s], W["cons_shift"])
            tot = h["numberOfAssignments"] + sum(work)
            under, over = m.NewIntVar(0, D + 50, ""), m.NewIntVar(0, D + 50, "")
            m.Add(under >= c["minimumNumberOfAssignments"] - tot)
            m.Add(over >= tot - c["maximumNumberOfAssignments"])
            self.terms += [(W["total"], under), (W["total"], over)]
            wks = []
            for wk in range(D // 7):
                sa, su = self.w[n, 7 * wk + 5], self.w[n, 7 * wk + 6]
                b = m.NewBoolVar("")
                m.AddMaxEquality(b, [sa, su])
                wks.append(b)
                if c["completeWeekends"]:
                    inc = m.NewBoolVar("")
                    m.Add(inc >= sa - su)
                    m.Add(inc >= su - sa)
                    self.terms.append((W["weekend"], inc))
            ov = m.NewIntVar(0, D, "")
            m.Add(ov >= h["numberOfWorkingWeekends"] + sum(wks) - c["maximumNumberOfWorkingWeekends"])
            self.terms.append((W["wkd_max"], ov))

    # ------------------------------------------------------------------ helpers
    def cost_expr(self):
        return sum(w * v for w, v in self.terms)

    def same_lits(self, roster):
        """literal per (n, d): assignment on day d has the same shift as in roster (or both off)."""
        I, out = self.inst, {}
        for n in range(I.N):
            for d in range(I.n_days):
                a = roster.get((n, d))
                out[n, d] = self.w[n, d].Not() if a is None else self.y[n, d, a[0]]
        return out

    def hint(self, roster):
        I = self.inst
        for (n, d, s, k), v in self.x.items():
            self.m.AddHint(v, 1 if roster.get((n, d)) == (s, k) else 0)

    def extract(self, solver):
        return {(n, d): (s, k) for (n, d, s, k), v in self.x.items() if solver.Value(v)}


def solver(time_limit, workers=8, seed=0, log=False):
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = time_limit
    s.parameters.num_search_workers = workers
    s.parameters.random_seed = seed
    s.parameters.log_search_progress = log
    return s
