"""The shortest reason of each change, as one linear program.

The repair R gives up the commitments C. To spare the change w, every commitment that R keeps and w itself are imposed, each up to
the same violation v, and v is minimised under the rules. A positive optimum means that they cannot all be kept. The multipliers
of the solution name the commitments and the rules that clash, and the sum of these rows reads 0 >= 1. The multipliers of the
commitments add up to 1 / v, and no proof by addition uses fewer commitments, counted with multiplicity.

The repair itself is a basis of this program. The dual simplex method starts there for every change."""

import time
from fractions import Fraction
import numpy as np
from rules import Rules, Rows, model, dual_simplex, HINF, INF


def _lines(names, y, d, R):
    """{name: multiplier} from the multipliers y of the rows and d of the columns, without the definitions of the days worked"""
    out = {names[j]: abs(float(y[j])) for j in np.nonzero(np.abs(y) > 1e-9)[0] if names[j][0] != "day"}
    for j in np.nonzero(d[R.nx : R.ncols] < -1e-9)[0]:
        n, t = divmod(int(j), R.T)
        out["abs" if R.free[j] == 0 else "one", n, R.t0 + t] = -float(d[R.nx + j])
    return out


class Reasons:
    """one program for all the changes of a repair"""

    def __init__(self, pb, roster, changed, rules=None):
        T = time.time()
        R = self.R = rules or Rules(pb)
        I, s0 = pb.inst, pb.s0
        V = self.V = R.ncols
        changed = set(changed)
        more = Rows()
        m0 = len(R.rows.names)
        self.ask = {}
        for n, d in pb.commit:
            e, a = ("c", n, d), s0.get((n, d))
            asked = e in changed
            if asked:
                self.ask[e] = (m0 + len(more.names),) + ((1.0, HINF) if a else (-HINF, 0.0))
            if a:
                more.add(e, [R.x(n, d, *a), V], -INF if asked else 1.0, INF, [1.0, 1.0])
            else:
                more.add(e, [R.work(n, d), V], -INF, INF if asked else 0.0, [1.0, -1.0])
        cov = {}
        for (n, d), (s, k) in roster.items():
            cov[d, s, k] = cov.get((d, s, k), 0) + 1
        for c, cols in R.cover.items():
            m = I.req_min[c]
            p = max(pb.level.get(c, 0), m)
            u = min(p, max(cov.get(c, 0), m))
            one = np.ones(len(cols) + 1)
            if u > m:
                more.add(("t",) + c + (u,), np.append(cols, V), float(u), INF, one)
            for v in range(u + 1, p + 1):
                self.ask[("t",) + c + (v,)] = (m0 + len(more.names), float(v), HINF)
                more.add(("t",) + c + (v,), np.append(cols, V), -INF, INF, one)
        self.names = R.rows.names + more.names
        cost, up = np.zeros(V + 1), np.full(V + 1, HINF)
        cost[V] = 1.0
        up[R.nx : V] = R.free
        self.h = model(V + 1, cost, np.zeros(V + 1), up, R.rows.arrays(more))
        dual_simplex(self.h)
        self.home = R.basis(roster, V + 1, len(self.names))
        self.t_build = time.time() - T

    def reason(self, w):
        """dict with the reason of the change w; proof is None when no proof by addition exists"""
        T = time.time()
        h = self.h
        i, l, u = self.ask[w]
        h.changeRowBounds(i, l, u)
        h.setBasis(self.home)
        h.run()
        f = h.getInfo()
        s = h.getSolution()
        v, p = f.objective_function_value, _lines(
            self.names, np.array(s.row_dual), np.array(s.col_dual), self.R
        )
        h.changeRowBounds(i, -HINF, HINF)
        o = dict(change=w, violation=v, pivots=f.simplex_iteration_count, proof=None)
        if v > 1e-7:
            o.update(self.describe(p), length=1.0 / v)
        o["time"] = time.time() - T
        return o

    @staticmethod
    def describe(p):
        """whole multipliers, commitments of the proof"""
        q = integers(p)
        com = {e: x for e, x in (q or p).items() if e[0] in "ct"}
        return dict(
            proof=q or p,
            whole=q is not None,
            size=len(com),
            unit=q is not None and all(x == 1 for x in com.values()),
        )


def impossible(pb, rules=None):
    """When no roster exists: staffing requirements that the rules cannot meet together. The linear program gives the shortest proof
    by addition, then every requirement of the list is dropped once, and the program is solved again, until none can be spared
    """
    T = time.time()
    R = rules or Rules(pb)
    V = R.ncols
    rows = Rows()
    names = R.rows.names
    st, ind, val, lo, up = R.rows.arrays()
    need = {}
    for i, t in enumerate(names):
        if t[0] == "min":
            need[t] = i
            rows.add(t, np.append(ind[st[i] : st[i + 1]], V), lo[i], up[i])
        else:
            rows.add(t, ind[st[i] : st[i + 1]], lo[i], up[i], val[st[i] : st[i + 1]])
    cost, cu = np.zeros(V + 1), np.full(V + 1, HINF)
    cost[V] = 1.0
    cu[R.nx : V] = R.free
    h = model(V + 1, cost, np.zeros(V + 1), cu, rows.arrays())
    dual_simplex(h)
    h.setBasis(R.basis(pb.s0, V + 1, len(names)))

    def solve():
        h.run()
        s = h.getSolution()
        v = h.getInfo().objective_function_value
        p = _lines(names, np.array(s.row_dual), np.array(s.col_dual), R) if v > 1e-7 else None
        return v, p, {t for t in p if t[0] == "min"} if p else set()

    def drop(E):
        for t in E:
            h.changeRowBounds(need[t], -HINF, HINF)

    v, p, M = solve()
    o = dict(violation=v, proof=None, first=len(M))
    if p:
        drop(need.keys() - M)
        todo = sorted(M)
        while todo:
            t = todo.pop()
            if t not in M:
                continue
            drop([t])
            v2, p2, M2 = solve()
            if p2:
                drop(M - M2)
                v, p, M = v2, p2, M2
            else:
                h.changeRowBounds(need[t], float(lo[need[t]]), HINF)
        q = integers(p)
        o.update(violation=v, proof=q or p, whole=q is not None, size=len(M), length=1.0 / v)
    o["time"] = time.time() - T
    return o


def integers(p, top=60):
    """smallest whole numbers proportional to the multipliers p, None when the denominators are large"""
    if not p:
        return {}
    m = min(p.values())
    for f in range(1, top + 1):
        v = {e: x / m * f for e, x in p.items()}
        if all(abs(x - round(x)) < 1e-4 * f for x in v.values()):
            return {e: int(round(x)) for e, x in v.items()}
    return None


def whole_bill(b):
    """whole numbers q and u such that q = u b, None when the denominators are large"""
    q = integers(b)
    if not q:
        return q, None
    e = next(iter(q))
    f = Fraction(q[e] / b[e]).limit_denominator(100000)
    return {k: v * f.denominator for k, v in q.items()}, f.numerator
