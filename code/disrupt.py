"""Disruption families beyond absences (addendum 2, P2-9), on family A bases.
kinds and severities:
  req-off      individual day-off requests on published working days, 1/2/3 nurse-days
  req-shift    shift-type change requests (published shift type forbidden that day), 1/2/3 nurse-days
  req-weekend  weekend-off requests (both days of a weekend), 1/2/3 nurses
  demand       minimum coverage +5/10/20 % (rounded up) on all cells of 3 days from t0
  cap-cons     maximum consecutive working days lowered by 1/2/3 for every contract, from t0
  cap-night    maximum consecutive night shifts lowered to 4/3/2, from t0
The extra hard constraints are stored in Scenario.extra and enforced by every oracle, model and checker.
A day-off or weekend request voids the commitment of that nurse-day (like an absence); a shift-type request
voids it too (the published assignment is no longer allowed)."""
from __future__ import annotations
import copy, math, random
import inrc2

KINDS = {"req-off": (1, 2, 3), "req-shift": (1, 2, 3), "req-weekend": (1, 2, 3), "demand": (5, 10, 20),
         "cap-cons": (1, 2, 3), "cap-night": (4, 3, 2)}


def make(base, kind, sev, seed, inst, s0):
    import scen
    rng = random.Random(f"{base}-{kind}-{sev}-{seed}")
    D = inst.n_days
    t0 = rng.randint(7, 20)
    extra = dict(kind=kind, severity=sev, forbid_shift=[], req_add={}, cap_cons=None, cap_night=None)
    cells = []
    if kind in ("req-off", "req-shift"):
        cand = [(n, d) for (n, d) in s0 if d >= t0]
        pick = rng.sample(sorted(cand), sev)
        for (n, d) in pick:
            if kind == "req-off":
                cells.append((n, d))
            else:
                extra["forbid_shift"].append((n, d, s0[(n, d)][0]))
    elif kind == "req-weekend":
        sats = [d for d in range(t0, D - 1) if d % 7 == 5]
        if not sats:
            t0 = min(t0, D - 9)
            sats = [d for d in range(t0, D - 1) if d % 7 == 5]
        sat = rng.choice(sats)
        workers = [n for n in range(inst.N) if (n, sat) in s0 or (n, sat + 1) in s0]
        for n in rng.sample(workers, min(sev, len(workers))):
            cells += [(n, sat), (n, sat + 1)]
    elif kind == "demand":
        for (d, s, k), mn in inst.req_min.items():
            if t0 <= d < t0 + 3 and mn > 0:
                extra["req_add"][(d, s, k)] = math.ceil(mn * sev / 100.0)
    elif kind == "cap-cons":
        extra["cap_cons"] = sev
    elif kind == "cap-night":
        extra["cap_night"] = sev
    days = sorted({d for _, d in cells} | {d for _, d, _ in extra["forbid_shift"]} | {d for d, _, _ in extra["req_add"]}) or [t0]
    t0 = min(t0, days[0])
    block = list(range(days[0], days[-1] + 1)) if kind not in ("cap-cons", "cap-night") else list(range(t0, D))
    sc = scen.Scenario(base, 0, 0, seed, t0, block, sorted({n for n, _ in cells}), family="A-" + kind, cells=cells)
    sc.extra = extra
    return sc


def apply_inst(inst, sc):
    """instance with the raised minimum coverage (demand disruption)."""
    ex = getattr(sc, "extra", None)
    if not ex or not ex["req_add"]:
        return inst
    I = copy.copy(inst)
    I.req_min = dict(inst.req_min)
    for c, a in ex["req_add"].items():
        I.req_min[c] += a
        I.req_opt = dict(I.req_opt) if I.req_opt is inst.req_opt else I.req_opt
        I.req_opt[c] = max(I.req_opt[c], I.req_min[c])
    return I


def night_index(inst):
    for i, s in enumerate(inst.shifts):
        if s.lower().startswith("night"):
            return i
    return None


def windows(inst, sc, n):
    """lists of day indices (with None = worked history day) that may not all be 'on' after the
    disruption: ('w', days) for working days, ('s', days) for night shifts. Only windows ending >= t0."""
    ex = getattr(sc, "extra", None)
    out = []
    if not ex:
        return out
    wp, sp = inrc2.hist_prefix(inst, n)
    if ex["cap_cons"]:
        C = max(1, inst.contract[n]["maximumNumberOfConsecutiveWorkingDays"] - ex["cap_cons"])
        pre = wp[1] if wp[0] == 1 else 0
        seq = [None] * pre + list(range(inst.n_days))
        for e in range(C, len(seq)):
            win = seq[e - C:e + 1]
            if win[-1] is not None and win[-1] >= sc.t0:
                out.append(("w", win))
    if ex["cap_night"]:
        ni = night_index(inst)
        if ni is not None:
            C = ex["cap_night"]
            pre = sp[1] if (sp[0] == ni and wp[0] == 1) else 0
            seq = [None] * pre + list(range(inst.n_days))
            for e in range(C, len(seq)):
                win = seq[e - C:e + 1]
                if win[-1] is not None and win[-1] >= sc.t0:
                    out.append(("s", win, ni))
    return out


def check(inst, sc, roster):
    v = []
    ex = getattr(sc, "extra", None)
    if not ex:
        return v
    for (n, d, s) in ex["forbid_shift"]:
        a = roster.get((n, d))
        if a and a[0] == s:
            v.append(f"forbidden shift n{n} d{d}")
    for n in range(inst.N):
        for w in windows(inst, sc, n):
            days = [d for d in w[1] if d is not None]
            if w[0] == "w" and all((n, d) in roster for d in days):
                v.append(f"cap-cons n{n} d{days[-1]}")
            if w[0] == "s" and all(roster.get((n, d), (None,))[0] == w[2] for d in days):
                v.append(f"cap-night n{n} d{days[-1]}")
    return v
