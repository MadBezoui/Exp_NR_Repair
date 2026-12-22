"""Worked example for Section 6: one family-A scenario in full detail -> results/worked_example.json
usage: python code/worked_example.py base k L seed"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scen, cg, cpm, addenda, run_scenario as RS
from oracle import Oracle

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def cell(pb, a):
    I = pb.inst
    return "off" if a is None else f"{I.shifts[a[0]]}/{I.skills[a[1]]}"


def why_conflict(pb, e):
    """plain-words reason of one commitment in a MUS."""
    I, sc = pb.inst, pb.sc
    if e[0] == "t":
        return f"staffing target: unit {e[4]} of {I.shifts[e[2]]}/{I.skills[e[3]]} on day {e[1]} must stay covered"
    n, d = e[1], e[2]
    a = pb.s0.get((n, d))
    gaps = [pb.s0[(m, d)] for (m, dd) in sc.absent if dd == d and (m, d) in pb.s0]
    qual = [f"{I.shifts[s]}/{I.skills[k]}" for (s, k) in gaps if k in I.nurse_skills[n]]
    if a is None:
        return (f"{I.nurses[n]} keeps the published day off on day {d}"
                + (f"; this nurse is qualified for the uncovered {', '.join(qual)} of the absent nurse(s), and without "
                   f"this nurse the minimum coverage of day {d} cannot be met by the other kept assignments" if qual else
                   f"; working that day is needed to free another nurse for the gap of the absence"))
    if d in sc.block:
        return (f"{I.nurses[n]} keeps the published {cell(pb, a)} on day {d}: one assignment per day, so this nurse "
                f"cannot also take the uncovered shift of the absent nurse on that day")
    return (f"{I.nurses[n]} keeps the published {cell(pb, a)} on day {d}: combined with a move on the disrupted days it "
            f"would break a forbidden succession, the maximum of consecutive working days or the maximum total assignments")


def main(base, k, L, seed, workers=8, tl=60):
    T0 = time.time()
    pb = RS.problem(base, k, L, seed)
    I, sc = pb.inst, pb.sc
    times = {}

    def opt(t):
        o, R = cpm.b3(pb, t, workers, 0)
        return (pb.cost(R)["cost"], R, o.get("lb")) if R else (None, None, None)
    orc = Oracle(pb)
    orc.warm()
    st, R = cg.run(orc, pb, tl, True, name="CG", opt=opt)
    cores, viol = st.pop("_cores"), st.pop("_violated")
    st.pop("_hs", None)
    orc.close()
    times.update(first_mus=st.get("first_mus_time"), first_repair=st.get("time_first"), time_cert=st.get("time_cert"),
                 search_stop=st.get("time"))
    M1 = [tuple(e) for e in st.get("first_mus") or []]
    # published roster excerpt
    changed = [(n, d) for (n, d) in pb.commit if R.get((n, d)) != pb.s0.get((n, d))]
    nurses = sorted({n for n in sc.absent_nurses} | {e[1] for e in M1 if e[0] == "c"} | {n for n, _ in changed})
    days = list(range(max(0, sc.t0 - 2), min(I.n_days, sc.t0 + 5)))
    excerpt = {I.nurses[n]: {f"{DAYS[d % 7]} {d}": dict(published=cell(pb, pb.s0.get((n, d))), repaired=cell(pb, R.get((n, d))),
                                                       absent=(n, d) in set(sc.absent)) for d in days} for n in nurses}
    # forced / discretionary
    t = time.time()
    F = cg.forced(pb, cores, viol, st["cost"], 300, workers)
    times["forced_split"] = time.time() - t
    changes = []
    for (n, d) in changed:
        f = next((x for x in F if x["element"] == f"{n}:{d}"), {})
        row = dict(nurse=I.nurses[n], day=d, day_name=DAYS[d % 7], old=cell(pb, pb.s0.get((n, d))), new=cell(pb, R.get((n, d))),
                   weight=pb.commit[(n, d)], forced_exact=f.get("exact"), forced_core_test=f.get("core"),
                   cost_if_kept=f.get("exact_cost"))
        if f.get("exact") is False:              # equally cheap alternative keeping this cell
            o2, R2 = cpm.b3(pb, 30, workers, 0, keep_extra=[(n, d)])
            if R2 is not None:
                row["equally_cheap_alternative"] = dict(cost=pb.cost(R2)["cost"], changes=[
                    dict(nurse=I.nurses[m], day=dd, old=cell(pb, pb.s0.get((m, dd))), new=cell(pb, R2.get((m, dd))))
                    for (m, dd) in pb.commit if R2.get((m, dd)) != pb.s0.get((m, dd))])
        changes.append(row)
    t = time.time()
    alts = addenda.alternatives(pb, R, st["cost"], 3, workers)
    times["alternatives"] = time.time() - t
    t = time.time()
    wn = addenda.whynot(pb, cores, 1, workers, seed)
    times["whynot"] = time.time() - t
    times["all_outputs"] = time.time() - T0
    out = dict(scenario=sc.sid, base=base, t0=sc.t0, t0_day=DAYS[sc.t0 % 7],
               absent=[dict(nurse=I.nurses[n], skills=[I.skills[x] for x in sorted(I.nurse_skills[n])],
                            days=[f"{DAYS[d % 7]} {d}" for d in sc.block],
                            published=[cell(pb, pb.s0.get((n, d))) for d in sc.block]) for n in sc.absent_nurses],
               P=len(pb.commit), T=len(pb.targets), WT=pb.WT,
               published_excerpt=excerpt,
               first_mus=[dict(element=list(e), nurse=I.nurses[e[1]] if e[0] == "c" else None, day=e[2] if e[0] == "c" else e[1],
                               published=cell(pb, pb.s0.get((e[1], e[2]))) if e[0] == "c" else None, why=why_conflict(pb, e))
                          for e in M1],
               first_mus_reason_groups=addenda.reason_groups(pb, M1),
               explanation_card=addenda.render(pb, M1),
               repair=dict(cost=st["cost"], lb_cp=st.get("lb_cp"), lb_cores=st.get("lb_cores"), cert=st.get("cert"),
                           status=st["status"], changes=changes, targets_given_up=pb.cost(R)["relaxed"],
                           check_violations=len(pb.check(R))),
               ranked_alternatives=alts, whynot=wn, times_s=times)
    p = os.path.join(scen.RES, "worked_example.json")
    json.dump(out, open(p, "w"), indent=1, default=str)
    print(json.dumps(out, indent=1, default=str)[:6000])


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], int(a[1]), int(a[2]), int(a[3]))
