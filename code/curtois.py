"""Family D: shift scheduling benchmark of Curtois and Qu (Instance1..Instance24, schedulingbenchmarks.org),
mapped to the repair model.
Published roster s0 = best known solution distributed with the benchmark (instances1_24solutions.zip, the
lowest-penalty roster file per instance).
Rules R: one shift per nurse-day, one skill, minimum coverage = min(requirement, published coverage) (coverage is
soft in the benchmark, the published roster is accepted as is), forbidden successions ("cannot follow" lists),
max consecutive shifts, max total shifts (sum of the per-type maxima, capped by max total minutes / shortest
shift), no history; both caps raised to the published roster's own value if it exceeds them.
Pre-assigned days off (SECTION_DAYS_OFF, hard in the benchmark) are unavailable nurse-days in every scenario.
Staffing targets: requirement above the minimum (req_opt = requirement)."""
from __future__ import annotations
import glob, os, re
import inrc2

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CD = os.path.join(ROOT, "data", "downloads", "curtois")
INST = os.path.join(CD, "inst", "instances1_24")
SOL = os.path.join(CD, "sols", "instances1_24solutions", "Solutions", "XML")
_cache = {}


def bases():
    return [f"cur-Instance{i}" for i in range(1, 25)]


def _sections(path):
    sec, out = None, {}
    for l in open(path, encoding="utf-8"):
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        if l.startswith("SECTION_"):
            sec = l
            out[sec] = []
        else:
            out[sec].append(l)
    return out


def best_solution(i):
    fs = glob.glob(os.path.join(SOL, f"Instance{i}.Solution.*.roster"))
    return min(fs, key=lambda f: int(re.search(r"Solution\.(\d+)\.roster", f).group(1)))


def load(name):
    if name in _cache:
        return _cache[name]
    i = int(name.split("Instance")[1])
    S = _sections(os.path.join(INST, f"Instance{i}.txt"))
    D = int(S["SECTION_HORIZON"][0])
    shifts, length, forb_raw = [], [], []
    for l in S["SECTION_SHIFTS"]:
        p = l.split(",")
        shifts.append(p[0])
        length.append(int(p[1]))
        forb_raw.append([x for x in (p[2].split("|") if len(p) > 2 else []) if x])
    sidx = {s: j for j, s in enumerate(shifts)}
    forbidden = {(sidx[a], sidx[b]) for a, lst in zip(shifts, forb_raw) for b in lst}
    nurses, contract = [], []
    for l in S["SECTION_STAFF"]:
        p = l.split(",")
        nurses.append(p[0])
        maxs = sum(int(x.split("=")[1]) for x in p[1].split("|") if "=" in x)
        maxtot = min(maxs, int(p[2]) // min(length))
        contract.append(dict(id=p[0], minimumNumberOfAssignments=0, maximumNumberOfAssignments=maxtot,
                             minimumNumberOfConsecutiveWorkingDays=int(p[5]), maximumNumberOfConsecutiveWorkingDays=int(p[4]),
                             minimumNumberOfConsecutiveDaysOff=int(p[6]), maximumNumberOfConsecutiveDaysOff=D,
                             maximumNumberOfWorkingWeekends=int(p[7]), completeWeekends=0))
    nidx = {n: j for j, n in enumerate(nurses)}
    days_off = []
    for l in S.get("SECTION_DAYS_OFF", []):
        p = l.split(",")
        days_off += [(nidx[p[0]], int(d)) for d in p[1:] if d != ""]
    # published roster
    xml = open(best_solution(i), encoding="utf-8").read()
    s0 = {}
    for emp, body in re.findall(r'<Employee ID="([^"]+)">(.*?)</Employee>', xml, re.S):
        for d, s in re.findall(r"<Day>(\d+)</Day><Shift>([^<]+)</Shift>", body):
            s0[(nidx[emp], int(d))] = (sidx[s], 0)
    cov = {}
    for (n, d), (s, k) in s0.items():
        cov[(d, s, 0)] = cov.get((d, s, 0), 0) + 1
    req_min, req_opt = {}, {}
    for d in range(D):
        for s in range(len(shifts)):
            req_min[(d, s, 0)] = 0
            req_opt[(d, s, 0)] = 0
    for l in S["SECTION_COVER"]:
        p = l.split(",")
        c = (int(p[0]), sidx[p[1]], 0)
        req_opt[c] = int(p[2])
        req_min[c] = min(int(p[2]), cov.get(c, 0))
    hist = [dict(nurse=n, numberOfAssignments=0, numberOfWorkingWeekends=0, lastAssignedShiftType="None",
                 numberOfConsecutiveAssignments=0, numberOfConsecutiveWorkingDays=0, numberOfConsecutiveDaysOff=0)
            for n in nurses]
    inst = inrc2.Instance(name=name, skills=["any"], shifts=shifts, shift_min=[1] * len(shifts), shift_max=[D] * len(shifts),
                          forbidden=forbidden, nurses=nurses, nurse_skills=[{0} for _ in nurses], contract=contract,
                          hist=hist, n_days=D, req_min=req_min, req_opt=req_opt, off_req=[], weeks=list(range((D + 6) // 7)))
    for n in range(inst.N):             # accept the published roster
        c = inst.contract[n]
        c["maximumNumberOfAssignments"] = max(c["maximumNumberOfAssignments"], sum(1 for (m, d) in s0 if m == n))
        run = mx = 0
        for d in range(D):
            run = run + 1 if (n, d) in s0 else 0
            mx = max(mx, run)
        c["maximumNumberOfConsecutiveWorkingDays"] = max(c["maximumNumberOfConsecutiveWorkingDays"], mx)
    off = sorted(c for c in days_off if c not in s0)
    _cache[name] = (inst, s0, off)
    return _cache[name]
