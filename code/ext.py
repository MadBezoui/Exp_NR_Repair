"""External rerostering benchmarks (Wickert, Smet & Vanden Berghe 2019, files from
github.com/toniwickert/thesis, download/2017/reroster/instances.zip):
  family B  'wk-c-<inst>' / 'wk-r-<inst>' : INRC-II instances (dataset_history_weeks) with a published
            roster (sol-weekX.txt) and absences (sol-weekX_absent.txt), 'continuous' and 'random' absences;
  family C  'lis32-<inst>' / 'lis19-<inst>' : Lisbon hospital instances (Moz & Pato) converted by Wickert
            to the INRC-II text format, published roster + absences.
Rules R for these families: same as for INRC-II, except that the two contract caps (max consecutive working
days, max total assignments) are raised per nurse to the published roster's own value when the published
roster exceeds them (the published roster is accepted as is)."""
from __future__ import annotations
import copy, glob, os, re
import inrc2

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
WK = os.path.join(ROOT, "data", "downloads", "wickert", "instances")
DAYS3 = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _pair(s):
    a, b = re.match(r"\((\d+),(\d+)\)", s).groups()
    return int(a), int(b)


def load_text(ddir, n_weeks=4):
    """INRC-II text format (scenario.txt, history.txt, week<i>.txt)."""
    L = [l.strip() for l in open(os.path.join(ddir, "scenario.txt"), encoding="utf-8") if l.strip()]
    i = 0
    skills, shifts, smin, smax, forb, contracts, nurses, nsk, ncon = [], [], [], [], [], {}, [], [], []
    while i < len(L):
        l = L[i]
        if l.startswith("SKILLS"):
            n = int(l.split("=")[1]); skills = L[i + 1:i + 1 + n]; i += n
        elif l.startswith("SHIFT_TYPES"):
            n = int(l.split("=")[1])
            for t in L[i + 1:i + 1 + n]:
                nm, p = t.split()[0], _pair(t.split()[1]); shifts.append(nm); smin.append(p[0]); smax.append(p[1])
            i += n
        elif l.startswith("FORBIDDEN"):
            for t in L[i + 1:i + 1 + len(shifts)]:
                p = t.split(); forb += [(p[0], x) for x in p[2:2 + int(p[1])]]
            i += len(shifts)
        elif l.startswith("CONTRACTS"):
            n = int(l.split("=")[1])
            for t in L[i + 1:i + 1 + n]:
                p = t.split(); a, cw, cf = _pair(p[1]), _pair(p[2]), _pair(p[3])
                contracts[p[0]] = dict(id=p[0], minimumNumberOfAssignments=a[0], maximumNumberOfAssignments=a[1],
                                       minimumNumberOfConsecutiveWorkingDays=cw[0], maximumNumberOfConsecutiveWorkingDays=cw[1],
                                       minimumNumberOfConsecutiveDaysOff=cf[0], maximumNumberOfConsecutiveDaysOff=cf[1],
                                       maximumNumberOfWorkingWeekends=int(p[4]), completeWeekends=int(p[5]))
            i += n
        elif l.startswith("NURSES"):
            n = int(l.split("=")[1])
            for t in L[i + 1:i + 1 + n]:
                p = t.split(); nurses.append(p[0]); ncon.append(p[1]); nsk.append(set(skills.index(k) for k in p[3:3 + int(p[2])]))
            i += n
        i += 1
    H = [l.split() for l in open(os.path.join(ddir, "history.txt"), encoding="utf-8") if l.strip()]
    hist = [None] * len(nurses)
    k = [j for j, l in enumerate(H) if l[0] == "NURSE_HISTORY"][0]
    for p in H[k + 1:k + 1 + len(nurses)]:
        hist[nurses.index(p[0])] = dict(nurse=p[0], numberOfAssignments=int(p[1]), numberOfWorkingWeekends=int(p[2]),
                                        lastAssignedShiftType=p[3], numberOfConsecutiveAssignments=int(p[4]),
                                        numberOfConsecutiveWorkingDays=int(p[5]), numberOfConsecutiveDaysOff=int(p[6]))
    req_min, req_opt, off = {}, {}, []
    for w in range(n_weeks):
        W = [l.split() for l in open(os.path.join(ddir, f"week{w}.txt"), encoding="utf-8") if l.strip()]
        mode = None
        for p in W:
            if p[0] == "REQUIREMENTS":
                mode = "r"; continue
            if p[0].startswith("SHIFT_OFF_REQUESTS"):
                mode = "o"; continue
            if mode == "r" and len(p) >= 9:
                s, kk = shifts.index(p[0]), skills.index(p[1])
                for di in range(7):
                    a, b = _pair(p[2 + di]); req_min[(7 * w + di, s, kk)] = a; req_opt[(7 * w + di, s, kk)] = b
            elif mode == "o" and len(p) == 3 and p[0] in nurses:
                off.append((nurses.index(p[0]), 7 * w + DAYS3.index(p[2]), None if p[1] == "Any" else shifts.index(p[1])))
    for s in range(len(shifts)):
        for kk in range(len(skills)):
            for d in range(7 * n_weeks):
                req_min.setdefault((d, s, kk), 0); req_opt.setdefault((d, s, kk), 0)
    sidx = {s: i for i, s in enumerate(shifts)}
    return inrc2.Instance(name=os.path.basename(os.path.dirname(ddir)), skills=skills, shifts=shifts, shift_min=smin, shift_max=smax,
                          forbidden={(sidx[a], sidx[b]) for a, b in forb}, nurses=nurses, nurse_skills=nsk,
                          contract=[contracts[c] for c in ncon], hist=hist, n_days=7 * n_weeks, req_min=req_min,
                          req_opt=req_opt, off_req=off, weeks=list(range(n_weeks)))


def read_assign(inst, f, w):
    out = []
    for p in (l.split() for l in open(f, encoding="utf-8")):
        if len(p) == 4 and p[1] in DAYS3 and p[0] in inst.nurses:
            n = inst.nurses.index(p[0]); d = 7 * w + DAYS3.index(p[1])
            s = inst.shifts.index(p[2]) if p[2] in inst.shifts else None
            k = inst.skills.index(p[3]) if p[3] in inst.skills else None
            out.append((n, d, s, k))
    return out


def base_dir(name):
    fam, inst = name.split("-", 2)[0:2] if name.startswith("wk-") else (name.split("-")[0], None)
    if name.startswith("wk-c-"):
        return os.path.join(WK, "inrcii_instances", "continuous", name[5:])
    if name.startswith("wk-r-"):
        return os.path.join(WK, "inrcii_instances", "random", name[5:])
    g, i = name.split("-", 1)
    return os.path.join(WK, "lisbon_instances", {"lis32": "32_nurses", "lis19": "19_nurses"}[g], "instances", i)


def list_bases():
    out = []
    for sub, pre in (("continuous", "wk-c-"), ("random", "wk-r-")):
        out += [pre + os.path.basename(d) for d in sorted(glob.glob(os.path.join(WK, "inrcii_instances", sub, "*")))]
    for sub, pre in (("32_nurses", "lis32-"), ("19_nurses", "lis19-")):
        out += [pre + os.path.basename(d) for d in sorted(glob.glob(os.path.join(WK, "lisbon_instances", sub, "instances", "*")))]
    return out


def family(name):
    return {"wk-c": "B-wickert-cont", "wk-r": "B-wickert-rand", "lis32": "C-lisbon32", "lis19": "C-lisbon19"}[
        name[:4] if name.startswith("wk-") else name.split("-")[0]]


_orig = {}


def load_original(name):
    """the instance with its own contract caps (for the INRC-II cost and Wickert's objective)."""
    if name not in _orig:
        d = base_dir(name)
        if name.startswith("wk-"):
            ds, h, wk = os.path.basename(d).split("_")
            import scen
            _orig[name] = inrc2.load(scen.dataset_dir(ds), ds, int(h), [int(x) for x in wk.split("-")])
        else:
            _orig[name] = load_text(os.path.join(os.path.dirname(os.path.dirname(d)), "data"))
    return _orig[name]


def wickert_cost(name, s0, absent, R):
    """Objective of Wickert, Smet and Vanden Berghe (2019), as printed by their code (log.txt):
    INRC-II soft cost of the whole roster (original contracts) + 10000 x min-coverage shortfall
    + 100 x nurse-days of present nurses whose working/off status changed + 50 x sum over nurses of
    |number of assignments - published number|. Checked on their published reroster solutions."""
    I = load_original(name)
    hard, nrp = inrc2.evaluate(I, R)[:2]
    ab = set(absent)
    ch = sum(1 for n in range(I.N) for d in range(I.n_days) if (n, d) not in ab and ((n, d) in R) != ((n, d) in s0))
    orig = sum(abs(sum(1 for c in R if c[0] == n) - sum(1 for c in s0 if c[0] == n)) for n in range(I.N))
    cov = {}
    for (n, d), (s, k) in R.items():
        cov[(d, s, k)] = cov.get((d, s, k), 0) + 1
    short = sum(max(0, m - cov.get(c, 0)) for c, m in I.req_min.items())
    return dict(cost_wickert=nrp + 10000 * short + 100 * ch + 50 * orig, nrp_cost=nrp, wk_changes=ch, wk_orig=orig, wk_short=short)


def load(name):
    """returns (inst, s0, absent cells)"""
    d = base_dir(name)
    if name.startswith("wk-"):
        ds, h, wk = os.path.basename(d).split("_")
        weeks = [int(x) for x in wk.split("-")]
        import scen
        inst = inrc2.load(scen.dataset_dir(ds), ds, int(h), weeks)
    else:
        inst = load_text(os.path.join(os.path.dirname(os.path.dirname(d)), "data"))
    nw = inst.n_days // 7
    s0, absent = {}, set()
    for w in range(nw):
        for n, dd, s, k in read_assign(inst, os.path.join(d, f"sol-week{w}.txt"), w):
            s0[(n, dd)] = (s, k)
        fa = os.path.join(d, f"sol-week{w}_absent.txt")
        if os.path.exists(fa):
            for n, dd, s, k in read_assign(inst, fa, w):
                absent.add((n, dd))
    inst = copy.copy(inst)
    if name.startswith("lis"):         # the source files name the nurses of the hospital, numbers replace these names
        inst.nurses = [f"nurse{n}" for n in range(inst.N)]
    inst.contract = [dict(c) for c in inst.contract]
    for n in range(inst.N):            # accept the published roster: raise the two caps if it exceeds them
        c, h = inst.contract[n], inst.hist[n]
        tot = h["numberOfAssignments"] + sum(1 for (m, dd) in s0 if m == n)
        c["maximumNumberOfAssignments"] = max(c["maximumNumberOfAssignments"], tot)
        wp, _ = inrc2.hist_prefix(inst, n)
        run = wp[1] if wp[0] == 1 else 0
        mx = 0
        for dd in range(inst.n_days):
            run = run + 1 if (n, dd) in s0 else 0
            if (n, dd) in s0:
                mx = max(mx, run)
        c["maximumNumberOfConsecutiveWorkingDays"] = max(c["maximumNumberOfConsecutiveWorkingDays"], mx)
    return inst, s0, sorted(absent)
