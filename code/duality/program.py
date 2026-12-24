"""The cheapest repair as a linear program, started from the published roster.

Changing a published duty costs its price, and so does work on a published day off, so the commitments sit in the objective.
Staffing above the minimum is a row  sum x + short >= level  with the price WT per missing nurse.
The published roster is a basis of this program whose multipliers are zero, apart from the prices of the duties. Only the rows
that the disruption touches are violated, and the dual simplex method repairs them one after the other."""

import time
import numpy as np
from rules import Rules, Rows, model, dual_simplex, HINF

EPS = 1e-6


class Program:
    def __init__(self, pb, H=None, integer=False, start=True, rules=None):
        """integer: branch and bound with the default options; start=False: the linear program with the default options"""
        t = time.time()
        self.pb, self.integer = pb, integer
        s0 = pb.s0
        R = self.R = rules or Rules(pb, H)
        more = Rows()
        nc = R.ncols
        self.short = {}
        for c, p in pb.level.items():
            if c in R.cover and p > pb.inst.req_min[c]:
                self.short[c] = nc + len(self.short)
                more.add(("t",) + c, np.append(R.cover[c], self.short[c]), float(p), np.inf)
        n = self.n = nc + len(self.short)
        cost = np.zeros(n)
        up = self.up = np.full(n, HINF)
        up[R.nx : nc] = R.free
        cost[nc:] = pb.WT
        self.duty, self.off, const = {}, {}, 0.0
        for (i, d), w in pb.commit.items():
            if d >= R.H:
                continue
            a = s0.get((i, d))
            if a:
                j = self.duty["c", i, d] = R.x(i, d, *a)
                cost[j] = -w
                const += w
            else:
                j = self.off["c", i, d] = R.work(i, d)
                cost[j] = w
        self.names = R.rows.names + more.names
        self.csr = R.rows.arrays(more)
        self.moved = {}
        h = self.h = model(n, cost, np.zeros(n), up, self.csr, const, nc if integer else 0)
        if integer:
            h.setOptionValue("mip_rel_gap", 0.0)
            h.setOptionValue("mip_abs_gap", 0.999)
        elif start:
            dual_simplex(h)
            h.setBasis(R.basis(s0, n, len(self.names)))
        self.t_build = time.time() - t

    def bounds(self, new):
        """{column: (low, up)} replaces the bounds changed before"""
        for j in self.moved.keys() - new.keys():
            self.h.changeColBounds(j, 0.0, float(self.up[j]))
        for j, (l, u) in new.items():
            if self.moved.get(j) != (l, u):
                self.h.changeColBounds(j, l, u)
        self.moved = dict(new)

    def kept(self, E):
        """bounds that impose the commitments E, staffing written ("t", d, s, k, u): at least u nurses"""
        b = {}
        for e in E:
            if e in self.duty:
                b[self.duty[e]] = (1.0, HINF)
            elif e in self.off:
                b[self.off[e]] = (0.0, 0.0)
            elif e[0] == "t" and e[1:4] in self.short:
                j = self.short[e[1:4]]
                b[j] = (0.0, min(float(self.pb.level[e[1:4]] - e[4]), b.get(j, (0, HINF))[1]))
        return b

    def solve(self, limit=None, target=None):
        """(status, value, seconds), status in Optimal, Infeasible, TimeLimit; target: a cost known to be a lower bound"""
        t = time.time()
        h = self.h
        if limit:
            h.setOptionValue("time_limit", h.getRunTime() + float(limit))
        if self.integer:
            h.setOptionValue("objective_target", -HINF if target is None else float(target) + EPS)
        h.run()
        st = str(h.getModelStatus()).split(".")[-1][1:]
        s, f = h.getSolution(), h.getInfo()
        self.v, self.y, self.d, self.pivots = (
            np.array(s.col_value),
            np.array(s.row_dual),
            np.array(s.col_dual),
            f.simplex_iteration_count,
        )
        self.value = f.objective_function_value
        self.lower = f.mip_dual_bound if self.integer else self.value
        return {"ObjectiveTarget": "Optimal"}.get(st, st), self.value, time.time() - t

    def whole(self):
        """is the solution a roster?"""
        x = self.v[: self.R.ncols]
        return len(x) > 0 and float(np.abs(x - np.round(x)).max()) < EPS

    def roster(self):
        return self.R.roster(self.v)
