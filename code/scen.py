"""Base instances, published rosters, scenarios and the independent checker (brief, phase 1).

Base instance: INRC-II 4-week dataset, (history 0, weeks 0-3) or (history 1, weeks 4-7).
Rules R (hard): one (shift, skill) per nurse-day, skill qualification, minimum coverage,
forbidden successions incl. history border, max consecutive working days incl. history,
max total assignments over the horizon (history count included).
Scenario: t0 ~ U{7..20}; k nurses absent on [t0, t0+L-1] (truncated at the last day);
commitments P = nurse-days d >= t0 not voided by the absence, keep s0(n,d) exactly;
w = 1 (working day) / 2 (day off), +1 on Sat/Sun; staffing targets: for each cell
(d >= t0, s, k), planned level p = min(optimal, published staffing), units u = min+1..p,
weight WT = 1 + sum(w over P).
"""
from __future__ import annotations
import json, os, random
from dataclasses import dataclass, field, asdict
import inrc2

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA = os.path.join(ROOT, "data", "inrc2")
RES = os.environ.get("RESULTS_DIR") or os.path.join(ROOT, "results")
BASES_W4 = ["n030w4", "n035w4", "n040w4", "n050w4", "n060w4", "n070w4", "n080w4", "n100w4", "n110w4", "n120w4"]
COMBOS = {"h0": (0, [0, 1, 2, 3]), "h1": (1, [4, 5, 6, 7])}


def dataset_dir(ds):
    d = os.path.join(DATA, "datasets_json", ds)
    return d if os.path.isdir(d) else os.path.join(DATA, "hidden-JSON", "hidden-JSON")


def base_name(ds, combo):
    return f"{ds}_{combo}"


def is_ext(name):
    return name.startswith(("wk-", "lis"))


def load_base(name):
    if name.startswith("cur-"):
        import curtois
        return curtois.load(name)[0]
    if is_ext(name):
        import ext
        return ext.load(name)[0]
    ds, combo = name.split("_")
    h, wk = COMBOS[combo]
    return inrc2.load(dataset_dir(ds), ds, h, wk)


def s0_path(name):
    return os.path.join(ROOT, "results", "s0", name + ".json")


def load_s0(name):
    if name.startswith("cur-"):
        import curtois
        return curtois.load(name)[1]
    if is_ext(name):
        import ext
        return ext.load(name)[1]
    j = json.load(open(s0_path(name)))
    return {(n, d): (s, k) for n, d, s, k in j["roster"]}


# ----------------------------------------------------------------------------- rules R
def check_R(inst, roster, absent=(), fixed=None, t0=0):
    """Independent check of R (+ absence, + frozen past). Returns list of violation strings."""
    v = []
    N, D = inst.N, inst.n_days
    cov = {}
    for (n, d), (s, k) in roster.items():
        if not (0 <= d < D):
            v.append(f"day {d}")
        if k not in inst.nurse_skills[n]:
            v.append(f"skill n{n} d{d}")
        cov[(d, s, k)] = cov.get((d, s, k), 0) + 1
    for key, m in inst.req_min.items():
        if cov.get(key, 0) < m:
            v.append(f"mincover {key} {cov.get(key, 0)}<{m}")
    for n in range(N):
        c, h = inst.contract[n], inst.hist[n]
        wp, sp = inrc2.hist_prefix(inst, n)
        prev = sp[0] if wp[0] == 1 else None
        run = wp[1] if wp[0] == 1 else 0
        tot = h["numberOfAssignments"]
        for d in range(D):
            a = roster.get((n, d))
            cur = a[0] if a else None
            if prev is not None and cur is not None and (prev, cur) in inst.forbidden:
                v.append(f"succession n{n} d{d}")
            prev = cur
            if a:
                run += 1
                tot += 1
                if run > c["maximumNumberOfConsecutiveWorkingDays"] and (d >= 1 or True):
                    # violations caused by history alone (run reaching the limit before day 0) cannot occur at d>=0 unless a day is worked
                    v.append(f"maxconsec n{n} d{d}")
            else:
                run = 0
        if tot > c["maximumNumberOfAssignments"]:
            v.append(f"maxtotal n{n} {tot}")
    for (n, d) in absent:
        if (n, d) in roster:
            v.append(f"absent n{n} d{d}")
    if fixed is not None:
        for n in range(N):
            for d in range(t0):
                if roster.get((n, d)) != fixed.get((n, d)):
                    v.append(f"past n{n} d{d}")
    return v


# ----------------------------------------------------------------------------- scenarios
@dataclass
class Scenario:
    base: str
    k: int
    L: int
    seed: int
    t0: int = 0
    block: list = field(default_factory=list)     # days
    absent_nurses: list = field(default_factory=list)
    family: str = "A-inrc2-w4"
    cells: list = None                            # explicit absent nurse-days (external families)

    extra: dict = None

    @property
    def sid(self):
        if self.extra:
            return f"{self.base}_{self.extra['kind']}{self.extra['severity']}_s{self.seed}"
        return f"{self.base}_k{self.k}_L{self.L}_s{self.seed}"

    @property
    def absent(self):
        if self.cells is not None:
            return [tuple(c) for c in self.cells]
        return [(n, d) for n in self.absent_nurses for d in self.block]


def make_scenario(base, k, L, seed, inst=None, s0=None):
    if is_ext(base):
        import ext
        inst2, s02, cells = ext.load(base)
        days = sorted({d for n, d in cells})
        return Scenario(base, 0, 0, 0, days[0], list(range(days[0], days[-1] + 1)), sorted({n for n, d in cells}),
                        family=ext.family(base), cells=cells)
    inst = inst or load_base(base)
    s0 = s0 or load_s0(base)
    rng = random.Random(f"{base}-{k}-{L}-{seed}")
    D = inst.n_days
    for _ in range(1000):
        t0 = rng.randint(7, 20) if D >= 28 else rng.randint(3, max(3, D - L - 1))
        block = list(range(t0, min(D - 1, t0 + L - 1) + 1))
        cand = [n for n in range(inst.N) if any((n, d) in s0 for d in block)]
        if len(cand) >= k:
            ab = sorted(rng.sample(cand, k))
            if base.startswith("cur-"):
                import curtois
                off = curtois.load(base)[2]
                cells = sorted(set((n, d) for n in ab for d in block) | set(off))
                return Scenario(base, k, L, seed, t0, block, ab, family="D-curtois", cells=cells)
            return Scenario(base, k, L, seed, t0, block, ab)
    raise RuntimeError("no scenario")


class Problem:
    """Soft elements (commitments, target units) with weights for a scenario."""

    def __init__(self, sc: Scenario, inst=None, s0=None):
        import disrupt
        self.sc, self.inst = sc, disrupt.apply_inst(inst or load_base(sc.base), sc)
        self.s0 = s0 or load_s0(sc.base)
        I, s0 = self.inst, self.s0
        absent = set(sc.absent) | {(n, d) for (n, d, _) in ((sc.extra or {}).get("forbid_shift") or [])}
        self.commit = {}                         # (n, d) -> weight
        for n in range(I.N):
            for d in range(sc.t0, I.n_days):
                if (n, d) in absent:
                    continue
                w = (1 if (n, d) in s0 else 2) + (1 if d % 7 in (5, 6) else 0)
                self.commit[(n, d)] = w
        self.WT = 1 + sum(self.commit.values())
        pub = {}
        for (n, d), (s, k) in s0.items():
            pub[(d, s, k)] = pub.get((d, s, k), 0) + 1
        self.level, self.targets = {}, []        # level[(d,s,k)] = p ; targets: (d,s,k,u)
        for (d, s, k), mn in I.req_min.items():
            if d < sc.t0:
                continue
            p = min(I.req_opt[(d, s, k)], pub.get((d, s, k), 0))
            self.level[(d, s, k)] = p
            for u in range(mn + 1, p + 1):
                self.targets.append((d, s, k, u))
        self.elements = [("c", n, d) for (n, d) in sorted(self.commit)] + [("t",) + t for t in self.targets]
        self.weight = {e: (self.commit[(e[1], e[2])] if e[0] == "c" else self.WT) for e in self.elements}
        skill_count = [sum(1 for n in range(I.N) if k in I.nurse_skills[n]) for k in range(len(I.skills))]
        self.scarce = [k for k, c in enumerate(skill_count) if c <= 0.2 * I.N]
        self.scarce_flag = any(k in self.scarce for n in sc.absent_nurses for k in I.nurse_skills[n])

    def day(self, e):
        return e[2] if e[0] == "c" else e[1]

    def dist(self, e):
        """distance in days from the element to the absence block"""
        d, b = self.day(e), self.sc.block
        return 0 if b[0] <= d <= b[-1] else min(abs(d - b[0]), abs(d - b[-1]))

    def cost(self, roster):
        """weighted cost of a repair + details; independent of any solver."""
        changed = [(n, d) for (n, d) in self.commit if roster.get((n, d)) != self.s0.get((n, d))]
        cov = {}
        for (n, d), (s, k) in roster.items():
            cov[(d, s, k)] = cov.get((d, s, k), 0) + 1
        relaxed = sum(max(0, p - max(cov.get(c, 0), self.inst.req_min[c])) for c, p in self.level.items())
        cost = sum(self.commit[c] for c in changed) + self.WT * relaxed
        return dict(cost=cost, changed=len(changed), relaxed=relaxed, changed_cells=changed)

    def check(self, roster):
        import disrupt
        return check_R(self.inst, roster, self.sc.absent, self.s0, self.sc.t0) + disrupt.check(self.inst, self.sc, roster)

    def info(self):
        return dict(scenario=self.sc.sid, family=self.sc.family, base=self.sc.base, n_nurses=self.inst.N,
                    t0=self.sc.t0, k=self.sc.k, L=self.sc.L, seed=self.sc.seed, block=f"{self.sc.block[0]}-{self.sc.block[-1]}",
                    absent_nurses=" ".join(self.inst.nurses[n] for n in self.sc.absent_nurses),
                    voided_worked=sum(1 for c in self.sc.absent if c in self.s0),
                    P=len(self.commit), T=len(self.targets), WT=self.WT, scarce_flag=self.scarce_flag,
                    disruption=(self.sc.extra or {}).get("kind", "absence"), severity=(self.sc.extra or {}).get("severity", ""))
