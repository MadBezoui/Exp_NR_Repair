"""INRC-II data loading and an independent roster evaluator (static, whole-horizon view).

A roster is a dict {(nurse_idx, day): (shift_idx, skill_idx)}; absent key = day off.
Weights follow the INRC-II specification (Ceschia, Dang, De Causmaecker, Haspeslagh, Schaerf 2019).
"""
from __future__ import annotations
import json, os
from dataclasses import dataclass, field

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DAYS3 = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
W = dict(cover=30, cons_shift=15, cons_work=30, cons_off=30, pref=10, weekend=30, total=20, wkd_max=30)


@dataclass
class Instance:
    name: str
    skills: list
    shifts: list                     # shift ids
    shift_min: list                  # min consecutive same shift
    shift_max: list
    forbidden: set                   # {(s1, s2)}: s1 on day d forbids s2 on day d+1
    nurses: list                     # nurse ids
    nurse_skills: list               # list of sets of skill idx
    contract: list                   # per nurse: dict
    hist: list                       # per nurse: dict
    n_days: int
    req_min: dict                    # (d, s, k) -> int
    req_opt: dict
    off_req: list                    # (n, d, s or None)
    weeks: list = field(default_factory=list)

    @property
    def N(self):
        return len(self.nurses)


def load(dir_, scen, hist_idx, week_idx):
    j = lambda f: json.load(open(os.path.join(dir_, f), encoding="utf-8"))
    sc = j(f"Sc-{scen}.json")
    h = j(f"H0-{scen}-{hist_idx}.json")
    skills = sc["skills"]
    shifts = [s["id"] for s in sc["shiftTypes"]]
    sidx = {s: i for i, s in enumerate(shifts)}
    forb = set()
    for f in sc["forbiddenShiftTypeSuccessions"]:
        for t in f["succeedingShiftTypes"]:
            forb.add((sidx[f["precedingShiftType"]], sidx[t]))
    contracts = {c["id"]: c for c in sc["contracts"]}
    nurses = [n["id"] for n in sc["nurses"]]
    nidx = {n: i for i, n in enumerate(nurses)}
    hist = [None] * len(nurses)
    for e in h["nurseHistory"]:
        hist[nidx[e["nurse"]]] = e
    req_min, req_opt, off = {}, {}, []
    for w, wi in enumerate(week_idx):
        wd = j(f"WD-{scen}-{wi}.json")
        for r in wd["requirements"]:
            s, k = sidx[r["shiftType"]], skills.index(r["skill"])
            for di, dn in enumerate(DAYS):
                v = r[f"requirementOn{dn}"]
                req_min[(7 * w + di, s, k)] = v["minimum"]
                req_opt[(7 * w + di, s, k)] = v["optimal"]
        for o in wd["shiftOffRequests"]:
            st = None if o["shiftType"] == "Any" else sidx[o["shiftType"]]
            off.append((nidx[o["nurse"]], 7 * w + DAYS.index(o["day"]), st))
    return Instance(
        name=f"{scen}-H{hist_idx}-W{''.join(map(str, week_idx))}", skills=skills, shifts=shifts,
        shift_min=[s["minimumNumberOfConsecutiveAssignments"] for s in sc["shiftTypes"]],
        shift_max=[s["maximumNumberOfConsecutiveAssignments"] for s in sc["shiftTypes"]],
        forbidden=forb, nurses=nurses,
        nurse_skills=[set(skills.index(k) for k in n["skills"]) for n in sc["nurses"]],
        contract=[contracts[n["contract"]] for n in sc["nurses"]], hist=hist,
        n_days=7 * len(week_idx), req_min=req_min, req_opt=req_opt, off_req=off, weeks=list(week_idx))


def hist_prefix(inst, n):
    """Return (work_prefix, shift_prefix) describing the run that ends just before day 0.
    work_prefix = (state, length) with state 1 working / 0 off; shift_prefix = (shift_idx or None, length)."""
    h = inst.hist[n]
    last = h["lastAssignedShiftType"]
    if h["numberOfConsecutiveWorkingDays"] > 0:
        wp = (1, h["numberOfConsecutiveWorkingDays"])
    else:
        wp = (0, h["numberOfConsecutiveDaysOff"])
    sp = (inst.shifts.index(last), h["numberOfConsecutiveAssignments"]) if last != "None" and wp[0] == 1 else (None, 0)
    return wp, sp


def _runs(seq):
    out, i = [], 0
    while i < len(seq):
        j = i
        while j < len(seq) and seq[j] == seq[i]:
            j += 1
        out.append((seq[i], i, j - i))
        i = j
    return out


def _cons_cost(seq_bool, prefix_len, lo, hi, last_open=True):
    """seq_bool includes the history prefix as its first prefix_len items. Penalise runs of 1s.
    A run that ends on the last day is not penalised for being too short (it may continue)."""
    c = 0
    for v, st, ln in _runs(seq_bool):
        if not v:
            continue
        ends_at_end = st + ln == len(seq_bool)
        if st + ln <= prefix_len:      # the history run, closed at the border: only its shortfall is new
            if ln < lo and not ends_at_end:
                c += lo - ln
            continue
        if ln > hi:                    # excess days already paid in history are not paid twice
            c += ln - max(hi, prefix_len) if st == 0 else ln - hi
        if ln < lo and not (ends_at_end and last_open):
            c += lo - ln
    return c


def evaluate(inst: Instance, roster: dict, detail=False):
    """Return (hard_violations, soft_cost[, breakdown])."""
    D, N = inst.n_days, inst.N
    hard = 0
    cov = {}
    for (n, d), (s, k) in roster.items():
        if k not in inst.nurse_skills[n]:
            hard += 1
        cov[(d, s, k)] = cov.get((d, s, k), 0) + 1
    for key, m in inst.req_min.items():
        if cov.get(key, 0) < m:
            hard += m - cov.get(key, 0)
    for n in range(N):
        wp, sp = hist_prefix(inst, n)
        prev = sp[0] if wp[0] == 1 else None
        for d in range(D):
            cur = roster.get((n, d), (None,))[0]
            if prev is not None and cur is not None and (prev, cur) in inst.forbidden:
                hard += 1
            prev = cur
    b = dict(cover=0, cons_shift=0, cons_work=0, cons_off=0, pref=0, weekend=0, total=0, wkd_max=0)
    for key, o in inst.req_opt.items():
        b["cover"] += max(0, o - cov.get(key, 0))
    for (n, d, s) in inst.off_req:
        a = roster.get((n, d))
        if a is not None and (s is None or a[0] == s):
            b["pref"] += 1
    for n in range(N):
        c, h = inst.contract[n], inst.hist[n]
        wp, sp = hist_prefix(inst, n)
        work = [1 if (n, d) in roster else 0 for d in range(D)]
        # consecutive working days / days off with history prefix
        pre = [wp[0]] * wp[1]
        seq = pre + work
        b["cons_work"] += _cons_cost(seq, len(pre), c["minimumNumberOfConsecutiveWorkingDays"], c["maximumNumberOfConsecutiveWorkingDays"])
        b["cons_off"] += _cons_cost([1 - x for x in seq], len(pre), c["minimumNumberOfConsecutiveDaysOff"], c["maximumNumberOfConsecutiveDaysOff"])
        for s in range(len(inst.shifts)):
            pl = sp[1] if sp[0] == s else 0
            sseq = [1] * pl + [1 if roster.get((n, d), (None,))[0] == s else 0 for d in range(D)]
            b["cons_shift"] += _cons_cost(sseq, pl, inst.shift_min[s], inst.shift_max[s])
        tot = h["numberOfAssignments"] + sum(work)
        b["total"] += max(0, c["minimumNumberOfAssignments"] - tot) + max(0, tot - c["maximumNumberOfAssignments"])
        wkd = h["numberOfWorkingWeekends"]
        for w in range(D // 7):
            sa, su = work[7 * w + 5], work[7 * w + 6]
            wkd += sa or su
            if c["completeWeekends"] and sa != su:
                b["weekend"] += 1
        b["wkd_max"] += max(0, wkd - c["maximumNumberOfWorkingWeekends"])
    cost = sum(W[k] * v for k, v in b.items())
    return (hard, cost, b) if detail else (hard, cost)


def load_solution_files(inst, files):
    roster = {}
    nidx = {n: i for i, n in enumerate(inst.nurses)}
    for w, f in enumerate(files):
        for a in json.load(open(f, encoding="utf-8"))["assignments"]:
            roster[(nidx[a["nurse"]], 7 * w + DAYS3.index(a["day"]))] = (inst.shifts.index(a["shiftType"]), inst.skills.index(a["skill"]))
    return roster


def write_solution_files(inst, roster, outdir, prefix):
    os.makedirs(outdir, exist_ok=True)
    files = []
    for w in range(inst.n_days // 7):
        asg = [dict(nurse=inst.nurses[n], day=DAYS3[d - 7 * w], shiftType=inst.shifts[s], skill=inst.skills[k])
               for (n, d), (s, k) in sorted(roster.items()) if 7 * w <= d < 7 * w + 7]
        f = os.path.join(outdir, f"{prefix}-{w}.json")
        json.dump(dict(scenario=inst.name.split("-")[0], week=w, assignments=asg), open(f, "w"), indent=1)
        files.append(f)
    return files
