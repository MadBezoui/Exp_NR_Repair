"""Cheapest repair, its bill and the answers that follow from it.

    r = Repair(pb)            r.status optimal / infeasible / open, r.cost, r.roster, r.how
    r.bill()                  the proof that no roster costs less, one line per rule or commitment
    r.spare(w, ...)           what if these changes are refused?
    r.propose(n, d, s, k)     why not give this shift to this nurse?
    r.involve()               who else could be asked?
    r.needed(M, w)            is every commitment of the reason M of the change w necessary?

The linear program starts from the published roster. When its solution is a roster, this roster is a cheapest repair and the
multipliers prove it by addition. Otherwise the integer program finishes the search (how = "search")."""

import math, time
import numpy as np
from program import Program, EPS
from rules import Rules, HINF


def changes(pb, roster):
    """commitments that a roster gives up: nurse-days, and one element per missing nurse in a published staffing"""
    c = pb.cost(roster)
    out = [("c",) + tuple(x) for x in sorted(c["changed_cells"])]
    if c["relaxed"]:
        cov = {}
        for (n, d), (s, k) in roster.items():
            cov[d, s, k] = cov.get((d, s, k), 0) + 1
        for cell, p in pb.level.items():
            for u in range(max(cov.get(cell, 0), pb.inst.req_min[cell]) + 1, p + 1):
                out.append(("t",) + cell + (u,))
    return out


class Repair:
    def __init__(self, pb, limit=60.0):
        T = time.time()
        self.pb, self.ip = pb, None
        self.rules = Rules(pb)
        P = self.lp = Program(pb, rules=self.rules)
        self.t_build = time.time() - T
        self.status, self.how, self.roster, self.cost, self.bound, self.t_ip = (
            "open",
            None,
            None,
            None,
            None,
            0.0,
        )
        st, b, self.t_lp = P.solve(limit)
        self.pivots, self.whole = P.pivots, False
        if st == "Infeasible":
            self.status, self.how = "infeasible", "addition"
        elif st == "Optimal":
            self.bound, self.whole, self.prices = b, P.whole(), (P.y, P.d)
            if self.whole:
                self.cost, self.roster, self.status, self.how = round(b), P.roster(), "optimal", "addition"
            else:
                t = time.time()
                I = self._integer()
                si, c, _ = I.solve(max(1.0, limit - (t - T)), math.ceil(b - EPS))
                self.t_ip = time.time() - t
                if si == "Optimal":
                    self.cost, self.roster, self.status = round(c), I.roster(), "optimal"
                    self.how = "addition" if math.ceil(b - EPS) >= self.cost else "search"
                elif len(I.v) and math.isfinite(c) and not pb.check(I.roster()):
                    self.cost, self.roster = round(c), I.roster()
        self.time = time.time() - T

    def _integer(self):
        if self.ip is None:
            self.ip = Program(self.pb, integer=True, rules=self.rules)
        return self.ip

    # ------------------------------------------------------------------------------------------------ the bill
    def bill(self):
        """{name: multiplier}, the smallest multipliers of the commitments that go with the prices of the other rules"""
        P, pb = self.lp, self.pb
        R = P.R
        st, ind, val = P.csr[:3]
        y = np.array(self.prices[0])
        names = P.names
        out = {}
        day = np.array([t[0] == "day" for t in names])
        y[day] = 0.0
        y[np.abs(y) < 1e-9] = 0.0
        s = np.zeros(P.n)
        np.add.at(s, ind, val * np.repeat(y, np.diff(st)))
        for i in np.nonzero(y)[0]:
            out[names[i]] = abs(float(y[i]))
        self.worth = {}  # value of every duty for the ward, minus what the contract charges
        for n in range(R.N):
            q = R.q[n]
            g = (
                s[R.base[n] : R.base[n + 1]].reshape(R.T, R.S * q)
                + s[R.nx + n * R.T : R.nx + (n + 1) * R.T][:, None]
            )
            for i in np.nonzero(np.abs(g).max(axis=1) > 1e-9)[0]:
                d, v = R.t0 + int(i), g[i]
                a = pb.s0.get((n, d))
                w = pb.commit.get((n, d), 0)
                self.worth[n, d] = v
                if a and w:
                    j = R.x(n, d, *a) - int(R.base[n]) - int(i) * R.S * q
                    m = max(0.0, float(np.delete(v, j).max(initial=0.0)))
                    lam = min(max(m - float(v[j]), 0.0), w)
                    one = max(m, float(v[j]) + lam)
                else:
                    m = max(0.0, float(v.max()))
                    lam = min(m, w)
                    one = m - lam
                if lam > 1e-9:
                    out["c", n, d] = lam
                if one > 1e-9:
                    out["abs" if R.free[n * R.T + i] == 0 else "one", n, d] = one
        self._bill = out
        return out

    def margin(self, e):
        """a repair that touches the nurse-day e = ("c", n, d) costs at least this much more than the bill"""
        return self.pb.commit[e[1:]] - self._bill.get(e, 0.0)

    # ------------------------------------------------------------------------------------------------ the answers
    def ask(self, bounds, limit=60.0):
        """cheapest repair under extra bounds: dict(status, cost, how, roster, time)"""
        T = time.time()
        P = self.lp
        P.bounds(bounds)
        st, b, _ = P.solve(limit)
        o = dict(status="open", cost=None, how=None, roster=None)
        if st == "Infeasible":
            o.update(status="infeasible", how="addition")
        elif st == "Optimal" and P.whole():
            o.update(status="optimal", cost=round(b), how="addition", roster=P.roster())
        elif st == "Optimal":
            I = self._integer()
            I.bounds(bounds)
            si, c, _ = I.solve(limit, math.ceil(b - EPS))
            if si == "Optimal":
                o.update(
                    status="optimal",
                    cost=round(c),
                    roster=I.roster(),
                    how="addition" if math.ceil(b - EPS) >= round(c) else "search",
                )
            elif si == "Infeasible":
                o.update(status="infeasible", how="search")
        if o["cost"] is not None:
            o["price"] = o["cost"] - self.cost
        o["time"] = time.time() - T
        return o

    def spare(self, *refused, limit=60.0):
        """cheapest repair that keeps the commitments 'refused'"""
        o = self.ask(self.lp.kept(refused), limit)
        o["kind"] = {"infeasible": "rules", "open": None}.get(
            o["status"], "choice" if o.get("price") == 0 else "forced"
        )
        return o

    def involve(self, limit=60.0):
        """{nurse: (extra, shown)}. extra: every repair that changes one of their days costs at least this much more than the cheapest one;
        shown: a cheapest repair that changes one of their days has been found. None when the time limit is reached
        """
        T = time.time()
        P, R = self.lp, self.lp.R
        P.bounds({})
        h = P.h
        m = h.getNumRow()
        who = sorted({n for n, d in self.pb.commit if d < R.H})
        low, out = {}, {}
        for n in who:
            on = [j for e, j in P.duty.items() if e[1] == n]
            off = [j for e, j in P.off.items() if e[1] == n]
            h.addRow(
                -HINF,
                HINF,
                len(on) + len(off),
                np.array(on + off, dtype=np.int32),
                np.append(np.full(len(on), -1.0), np.ones(len(off))),
            )
            low[n] = 1.0 - len(on)
        P.solve()
        home = h.getBasis()  # every question starts from the cheapest repair
        for i, n in enumerate(who):
            if time.time() - T > limit:
                out = None
                break
            h.setBasis(home)
            h.changeRowBounds(m + i, low[n], HINF)
            st, v, _ = P.solve()
            h.changeRowBounds(m + i, -HINF, HINF)
            extra = math.inf if st == "Infeasible" else max(0, math.ceil(v - EPS) - self.cost)
            out[n] = (extra, extra == 0 and P.whole() and round(v) == self.cost)
        h.setBasis(home)
        h.deleteRows(len(who), np.arange(m, m + len(who), dtype=np.int32))
        return out

    def propose(self, n, d, s, k, limit=60.0):
        """cheapest repair in which nurse n works shift s with skill k on day d"""
        return self.ask({self.lp.R.x(n, d, s, k): (1.0, HINF)}, limit)

    def needed(self, M, w, limit=60.0):
        """[(f, answer)] for the commitments f of M other than w: the others can be kept without f, a roster shows it"""
        return [(f, self.ask(self.lp.kept([e for e in M if e != f]), limit)) for f in M if f != w]
