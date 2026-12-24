"""The rules of a ward as named linear rows with coefficients 0 and 1.

x[n, d, s, k] = 1 when nurse n works shift s with skill k on day d, and work[n, d] is the sum of the x of that day.
  ("one", n, d)        at most one shift on day d                                          bound work <= 1
  ("abs", n, d)        nurse n is absent on day d                                          bound work <= 0
  ("req", n, d, s)     nurse n may not work shift s on day d (request accepted by the ward)
  ("succ", n, d, j)    no shift of B on day d after a shift of A on day d - 1, (A, B) = cliques[j]
  ("cons", n, d)       maximum number of consecutive working days, stretch that ends on day d
  ("dis", n, d, s)     tightened limit on consecutive days (s = -1) or on shifts s, stretch that ends on day d
  ("cap", n)           maximum number of shifts in the contract
  ("min", d, s, k)     minimum staffing
Further rules on request, pb.further = names among "breaks", "singles", "weekends". Each one holds wherever the published roster
respects it and no absence interferes.
  ("break", n, d)      no single day off: day d is not free between two working days
  ("pause", n, d)      with breaks of two days, at most C working days among the C + 2 days that end on day d
  ("single", n, d)     no single working day: day d is not worked between two days off
  ("whole", n, d, e)   complete weekend: the nurse who works on day d also works on day e
The days t0 .. H-1 are open. The days before t0 are worked. H is the end of the horizon, except in some comparisons, where the
days from H on keep the published roster."""

import numpy as np, highspy
import inrc2, disrupt

INF, HINF, B = np.inf, highspy.kHighsInf, highspy.HighsBasisStatus


def cliques_of(inst):
    """forbidden successions as pairs (A, B): every shift of A forbids every shift of B on the next day"""
    F = {}
    for a, b in inst.forbidden:
        F.setdefault(a, set()).add(b)
    return [
        (tuple(sorted(a for a in F if F[a] >= set(f))), f)
        for f in sorted({tuple(sorted(v)) for v in F.values()})
    ]


class Rows:
    """rows stored end to end, ready for the solver"""

    def __init__(self):
        self.names, self.ind, self.val, self.len, self.lo, self.up = [], [], [], [], [], []

    def add(self, name, cols, lo, up, val=None):
        self.block(
            [name], np.asarray(cols)[None, :], lo, up, None if val is None else np.asarray(val)[None, :]
        )

    def block(self, names, cols, lo, up, val=None):
        """one row per line of the array cols"""
        m, k = cols.shape
        self.names += names
        self.ind.append(cols.ravel())
        self.len.append(np.full(m, k))
        self.lo.append(np.broadcast_to(np.asarray(lo, float), m))
        self.up.append(np.broadcast_to(np.asarray(up, float), m))
        self.val.append(np.ones(m * k) if val is None else np.broadcast_to(val, (m, k)).ravel())

    def arrays(self, more=None):
        """(start, column, coefficient, low, up) of these rows followed by the rows 'more'"""
        j = lambda f: np.concatenate(getattr(self, f) + (getattr(more, f) if more else []))
        return np.concatenate([[0], np.cumsum(j("len"))]), j("ind"), j("val"), j("lo"), j("up")


class Rules:
    def __init__(self, pb, H=None):
        I, sc, s0 = pb.inst, pb.sc, pb.s0
        self.pb, self.t0, self.D = pb, sc.t0, I.n_days
        self.H = H = min(H or I.n_days, I.n_days)
        t0 = sc.t0
        N, S, T, D = I.N, len(I.shifts), H - t0, I.n_days
        self.N, self.S, self.T = N, S, T
        self.skills = [sorted(k) for k in I.nurse_skills]
        q = self.q = [len(k) for k in self.skills]
        self.base = np.concatenate([[0], np.cumsum([T * S * v for v in q])]).astype(np.int64)
        self.nx = int(self.base[-1])
        self.ncols = self.nx + N * T
        self.free = np.ones(N * T)  # upper bound of work
        for n, d in sc.absent:
            if t0 <= d < H:
                self.free[n * T + d - t0] = 0.0
        self.cliques = cliques_of(I)
        extra = sc.extra or {}
        R = self.rows = Rows()
        self.dayrow = []
        for n in range(N):
            c, h = I.contract[n], I.hist[n]
            wp, sp = inrc2.hist_prefix(I, n)
            x = self.base[n] + np.arange(T * S * q[n]).reshape(T, S, q[n])
            w = self.nx + n * T + np.arange(T)
            self.dayrow.append(len(R.names))
            R.block(
                [("day", n, t0 + i) for i in range(T)],
                np.concatenate([x.reshape(T, -1), w[:, None]], axis=1),
                0.0,
                0.0,
                np.append(np.ones(S * q[n]), -1.0),
            )
            prev = (s0.get((n, t0 - 1)) or (None,))[0] if t0 > 0 else (sp[0] if wp[0] == 1 else None)
            after = (s0.get((n, H)) or (None,))[0] if H < D else None
            for j, (A, B) in enumerate(self.cliques):
                if prev in A:
                    R.add(("succ", n, t0, j), x[0, list(B)].ravel(), -INF, 0.0)
                R.block(
                    [("succ", n, t0 + i, j) for i in range(1, T)],
                    np.concatenate(
                        [x[:-1, list(A)].reshape(T - 1, -1), x[1:, list(B)].reshape(T - 1, -1)], axis=1
                    ),
                    -INF,
                    1.0,
                )
                if after in B:
                    R.add(("succ", n, H, j), x[T - 1, list(A)].ravel(), -INF, 0.0)
            C = c["maximumNumberOfConsecutiveWorkingDays"]
            run = wp[1] if wp[0] == 1 else 0
            on = lambda d: (n, d) in s0
            for d in range(t0, min(D, H + C)):
                self._stretch(("cons", n, d), n, d, C, w, run, on)
            if t0 + C < H:
                R.block(
                    [("cons", n, t0 + i) for i in range(C, T)],
                    w[np.arange(T - C)[:, None] + np.arange(C + 1)],
                    -INF,
                    float(C),
                )
            for win in disrupt.windows(I, sc, n) if extra else ():
                if win[0] == "w":
                    self._window(("dis", n, win[1][-1], -1), win[1], lambda i: w[i : i + 1], on)
                else:
                    self._window(
                        ("dis", n, win[1][-1], win[2]),
                        win[1],
                        lambda i, s=win[2]: x[i, s],
                        lambda d, s=win[2]: s0.get((n, d), (None,))[0] == s,
                    )
            room = (
                c["maximumNumberOfAssignments"]
                - h["numberOfAssignments"]
                - sum(1 for d in range(D) if not t0 <= d < H and (n, d) in s0)
            )
            if room < T:
                R.add(("cap", n), w, -INF, float(room))
            if getattr(pb, "further", ()):
                self._further(n, C, w, pb.further)
        for n, d, s in (tuple(c) for c in (extra.get("forbid_shift") or [])):
            if t0 <= d < H:
                R.add(("req", n, d, s), self.x(n, d, s, self.skills[n][0]) + np.arange(q[n]), -INF, 0.0)
        who = [
            [(n, self.skills[n].index(k)) for n in range(N) if k in I.nurse_skills[n]]
            for k in range(len(I.skills))
        ]
        first = [np.array([self.base[n] + j for n, j in v], dtype=np.int64) for v in who]
        step = [np.array([q[n] for n, _ in v], dtype=np.int64) for v in who]
        self.cover = {}
        for (d, s, k), m in I.req_min.items():
            if t0 <= d < H:
                c = self.cover[d, s, k] = first[k] + ((d - t0) * S + s) * step[k]
                if m > 0:
                    R.add(("min", d, s, k), c, float(m), INF)

    def _stretch(self, name, n, d, C, w, run, on):
        """stretches of C + 1 days ending on day d that touch the past or the days after the window"""
        if d - C >= self.t0 and d < self.H:
            return
        days = [e if e >= 0 else None for e in range(d - C, d + 1)]
        if sum(e is None for e in days) <= run:
            self._window(name, days, lambda i: w[i : i + 1], on)

    def _window(self, name, days, cols, on):
        """not all of 'days' may be worked (None = day worked before the horizon)"""
        t0, H = self.t0, self.H
        dd = [d for d in days if d is not None and t0 <= d < H]
        if dd and all(on(d) for d in days if d is not None and not t0 <= d < H):
            self.rows.add(name, np.concatenate([cols(d - t0) for d in dd]), -INF, float(len(dd) - 1))

    def _further(self, n, C, w, kinds):
        """rules of minimal length and complete weekends for nurse n"""
        s0, t0, D = self.pb.s0, self.t0, self.D
        away = {d for m, d in self.pb.sc.absent if m == n}
        W = [int((n, d) in s0) for d in range(D)]

        def row(name, terms, up):
            if any(d in away for d, _ in terms) or sum(a * W[d] for d, a in terms) > up:
                return
            up -= sum(a * W[d] for d, a in terms if d < t0)
            now = [(d, a) for d, a in terms if d >= t0]
            if sum(a for _, a in now if a > 0) > up:
                self.rows.add(name, [w[d - t0] for d, _ in now], -INF, float(up), [float(a) for _, a in now])

        if "breaks" in kinds:
            free = [
                d for d in range(1, D - 1) if not {d - 1, d, d + 1} & away and W[d - 1] - W[d] + W[d + 1] <= 1
            ]
            for d in free:
                if d + 1 >= t0:
                    row(("break", n, d), [(d - 1, 1), (d, -1), (d + 1, 1)], 1)
            for d in range(max(t0, C + 1), D):
                if set(range(d - C, d)) <= set(free):
                    row(("pause", n, d), [(e, 1) for e in range(d - C - 1, d + 1)], C)
        if "singles" in kinds:
            for d in range(max(1, t0 - 1), D - 1):
                row(("single", n, d), [(d, 1), (d - 1, -1), (d + 1, -1)], 0)
        if "weekends" in kinds and self.pb.inst.contract[n].get("completeWeekends"):
            for d in range(5, D - 1, 7):
                if d + 1 >= t0 and W[d] == W[d + 1]:
                    row(("whole", n, d, d + 1), [(d, 1), (d + 1, -1)], 0)
                    row(("whole", n, d + 1, d), [(d + 1, 1), (d, -1)], 0)

    def basis(self, roster, cols, rows):
        """a roster as a basis: a duty is basic in the row of its day, every other row keeps its own slack"""
        cs, rs = np.full(cols, B.kLower), np.full(rows, B.kBasic)
        for (n, d), a in roster.items():
            if self.t0 <= d < self.H:
                cs[self.x(n, d, *a)] = B.kBasic
                cs[self.work(n, d)] = B.kUpper
                rs[self.dayrow[n] + d - self.t0] = B.kLower
        b = highspy.HighsBasis()
        b.col_status, b.row_status, b.valid = list(cs), list(rs), True
        return b

    def x(self, n, d, s, k):
        return int(self.base[n]) + ((d - self.t0) * self.S + s) * self.q[n] + self.skills[n].index(k)

    def work(self, n, d):
        return self.nx + n * self.T + d - self.t0

    def roster(self, v):
        """solution v on the open days, published roster on the others"""
        R = {c: a for c, a in self.pb.s0.items() if not self.t0 <= c[1] < self.H}
        for j in np.nonzero(np.asarray(v[: self.nx]) > 0.5)[0]:
            n = int(np.searchsorted(self.base, j, side="right")) - 1
            r, k = divmod(int(j - self.base[n]), self.q[n])
            i, s = divmod(r, self.S)
            R[n, self.t0 + i] = (s, self.skills[n][k])
        return R


def model(ncols, cost, lower, upper, arrays, offset=0.0, integer=0):
    """HiGHS model from the rows, the first 'integer' columns are integer"""
    st, ind, val, lo, up = arrays
    lp = highspy.HighsLp()
    lp.num_col_, lp.num_row_, lp.offset_ = ncols, len(lo), offset
    lp.col_cost_, lp.col_lower_, lp.col_upper_ = cost, lower, upper
    lp.row_lower_, lp.row_upper_ = np.where(np.isinf(lo), -HINF, lo), np.where(np.isinf(up), HINF, up)
    if integer:
        lp.integrality_ = [highspy.HighsVarType.kInteger] * integer + [highspy.HighsVarType.kContinuous] * (
            ncols - integer
        )
    lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
    lp.a_matrix_.start_, lp.a_matrix_.index_, lp.a_matrix_.value_ = (
        st.astype(np.int32),
        ind.astype(np.int32),
        val,
    )
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("threads", 1)
    h.passModel(lp)
    return h


def dual_simplex(h):
    """restart from the basis at hand after every change of the bounds"""
    for k, v in (("presolve", "off"), ("solver", "simplex"), ("simplex_strategy", 1)):
        h.setOptionValue(k, v)
