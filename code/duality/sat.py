"""SAT model of the same rules, with one switch per commitment. Only the comparisons use it."""

import time
import numpy as np
from pysat.solvers import Solver
from rules import Rules


class Sat:
    def __init__(self, pb, H=None, solver="cd195"):
        """column j of the rules is variable j + 1, x first and then the days worked"""
        R = self.R = Rules(pb, H)
        self.pb = pb
        I, s0 = pb.inst, pb.s0
        S, T, t0 = R.S, R.T, R.t0
        self.nv, cl, new = R.ncols, [], self._new
        Y = {}
        W = lambda n, i: R.nx + n * T + i + 1
        for n in range(R.N):
            q = R.q[n]
            for i in range(T):
                b = int(R.base[n]) + i * S * q
                ys = []
                for s in range(S):
                    y = b + s + 1 if q == 1 else new()
                    Y[n, i, s] = y
                    ys.append(y)
                    if q > 1:
                        xs = [b + s * q + j + 1 for j in range(q)]
                        cl += [[-x, y] for x in xs]
                        self._amo(xs, cl)
                cl += [[-y, W(n, i)] for y in ys]
                self._amo(ys, cl)
                if R.free[n * T + i] == 0:
                    cl.append([-W(n, i)])
        self.sel = {}
        for (d, s, k), c in R.cover.items():
            m = I.req_min[d, s, k]
            p = max(m, pb.level.get((d, s, k), 0))
            if p == 0:
                continue
            cnt = self._atleast([int(j) + 1 for j in c], p, cl)
            if m > 0:
                cl.append([cnt[m]] if cnt[m] else [])
            for u in range(m + 1, p + 1):
                if cnt[u]:
                    self.sel["t", d, s, k, u] = cnt[u]
        st, ind, _, _, up = R.rows.arrays()
        for i, t in enumerate(R.rows.names):
            kind, n = t[0], t[1]
            c = ind[st[i] : st[i + 1]]
            if kind == "req":
                cl += [[-(int(j) + 1)] for j in c]
            elif kind == "succ":
                (A, B), e = R.cliques[t[3]], t[2] - t0
                if e == 0:
                    cl += [[-Y[n, 0, b]] for b in B]
                elif e == T:
                    cl += [[-Y[n, T - 1, a]] for a in A]
                elif len(A) * len(B) <= len(A) + len(B):
                    cl += [[-Y[n, e - 1, a], -Y[n, e, b]] for a in A for b in B]
                else:
                    v = new()
                    cl += [[-Y[n, e - 1, a], v] for a in A] + [[-v, -Y[n, e, b]] for b in B]
            elif kind == "cons" or kind == "dis" and t[3] < 0:
                cl.append([-(int(j) + 1) for j in c])
            elif kind == "dis":
                cl.append(
                    [-Y[n, i2, t[3]] for i2 in sorted({(int(j) - int(R.base[n])) // (S * R.q[n]) for j in c})]
                )
            elif kind == "cap":
                r = int(up[i])
                cl.append([self._atleast([-W(n, i2) for i2 in range(T)], T - r, cl)[T - r]])
        for n, d in pb.commit:
            if d < R.H:
                a, v = s0.get((n, d)), new()
                self.sel["c", n, d] = v
                cl.append([-v, R.x(n, d, *a) + 1] if a else [-v, -W(n, d - t0)])
        self.name = {v: e for e, v in self.sel.items()}
        self.clauses = cl
        self.s = Solver(name=solver, bootstrap_with=cl)
        self.calls = 0

    def _new(self):
        self.nv += 1
        return self.nv

    def _amo(self, v, cl):
        while len(v) > 5:
            x = self._new()
            a, v = v[:4], [x] + v[4:]
            cl += [[-p, -r] for i, p in enumerate(a) for r in a[:i]] + [[-p, x] for p in a]
        cl += [[-p, -r] for i, p in enumerate(v) for r in v[:i]]

    def _atleast(self, x, p, cl):
        """o[j] true implies that at least j of the literals x are true"""
        prev = [None] * (p + 1)
        for i, l in enumerate(x):
            cur = [None] * (p + 1)
            for j in range(1, min(p, i + 1) + 1):
                v = cur[j] = self._new()
                a = [prev[j]] if prev[j] else []
                cl.append([-v, l] + a)
                if j > 1:
                    cl.append([-v] + a + ([prev[j - 1]] if prev[j - 1] else []))
            prev = cur
        return prev

    def solve(self, E, budget=None):
        """(True, None) when the commitments E can be kept together, (False, clashing subset), (None, None) out of budget"""
        self.calls += 1
        a = [self.sel[e] for e in E]
        if budget:
            self.s.conf_budget(budget)
            r = self.s.solve_limited(assumptions=a)
        else:
            r = self.s.solve(assumptions=a)
        return (r, None) if r is None or r else (False, [self.name[v] for v in self.s.get_core() or []])

    def roster(self):
        return self.R.roster(np.array(self.s.get_model()[: self.R.ncols]) > 0)
