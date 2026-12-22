"""CP-SAT oracle with the same interface as oracle.Oracle: hard = R + absence + fixed past, one
assumption literal per soft element; cores from sufficient_assumptions_for_infeasibility."""
from __future__ import annotations
import time
from ortools.sat.python import cp_model
import cpm


class CPOracle:
    def __init__(self, pb, targets_hard=False, commitments=True, targets=True, workers=1):
        self.pb, self.workers = pb, workers
        M, keep, _ = cpm._scenario_model(pb)
        self.M, m = M, M.m
        self.sel, self.elem_of = {}, {}
        for e in pb.elements:
            if e[0] == "c" and commitments:
                v = keep[(e[1], e[2])]
            elif e[0] == "t" and (targets or targets_hard):
                _, d, s, k, u = e
                v = m.NewBoolVar("")
                m.Add(M.cnt[d, s, k] >= u).OnlyEnforceIf(v)
                if targets_hard:
                    m.Add(v == 1)
                    continue
            else:
                continue
            self.sel[e] = v
            self.elem_of[v.Index()] = e
        self.soft = [e for e in pb.elements if e in self.sel]
        self.calls, self.sat_time, self.unknown = 0, 0.0, 0
        self.M.hint(pb.s0)
        self.phases_ok = True

    def warm(self):
        return True

    def solve(self, elems, budget=None):
        t = time.time()
        self.calls += 1
        m = self.M.m
        m.ClearAssumptions()
        m.AddAssumptions([self.sel[e] for e in elems])
        s = cp_model.CpSolver()
        s.parameters.num_search_workers = self.workers
        s.parameters.max_time_in_seconds = 60 if budget is None else max(0.2, budget / 20000.0)
        st = s.Solve(m)
        self.sat_time += time.time() - t
        if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            self._s = s
            return True, s
        if st == cp_model.INFEASIBLE:
            return False, [self.elem_of[i] for i in s.SufficientAssumptionsForInfeasibility() if i in self.elem_of]
        self.unknown += 1
        return None, None

    def roster(self, s):
        return self.M.extract(s)

    def violated(self, s):
        return [e for e in self.soft if not s.BooleanValue(self.sel[e]) and not self._holds(e, s)]

    def _holds(self, e, s):
        if e[0] == "c":
            return s.BooleanValue(self.sel[e])
        _, d, sh, k, u = e
        return s.Value(self.M.cnt[d, sh, k]) >= u

    def close(self):
        pass
