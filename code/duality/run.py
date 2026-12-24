"""Every measurement of one scenario, one thread.

    python run.py <scenario id> [answers,others,compare,prices,check] [output folder]

answers   repair, bill, reasons, refusals, proposals, dialogue, nurses who could also be asked
others    the same rows given to the solver with its default options, linear program and integer program
compare   other explanation methods on one change of the scenario
prices    the repair and the reasons under other prices of the commitments
check     is every commitment of every reason necessary?
rules     further rules, breaks of two days, no single working day, complete weekends, then the three together
One file per part, <output folder>/<part>/<scenario id>.json."""

import copy, json, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.dirname(HERE)
sys.path[:0] = [HERE, CODE]
import scen, run_scenario
from rules import Rules, cliques_of
from program import Program
from repair import Repair, changes
from reasons import Reasons, impossible, whole_bill
from card import role, groups
import proof

LIMIT = float(os.environ.get("LIMIT", 60))  # seconds per question
REFUSALS = float(os.environ.get("REFUSALS", 2400))  # seconds for all the refusals of one scenario


def arguments(sid):
    """(base, k, L, seed) of a scenario id"""
    if scen.is_ext(sid.rsplit("_k", 1)[0]) and not sid.startswith("cur-"):
        return sid.rsplit("_k", 1)[0], 0, 0, 0
    base, seed = sid.rsplit("_s", 1)
    if "_k" in base:
        base, r = base.rsplit("_k", 1)
        k, L = r.split("_L")
        return base, int(k), int(L), int(seed)
    base, kind = base.rsplit("_", 1)
    name = kind.rstrip("0123456789")
    return base, name, int(kind[len(name) :]), int(seed)


def proposals(pb, seed=0):
    """a qualified nurse who is present takes a published shift of an absent nurse"""
    rng = random.Random(seed)
    I = pb.inst
    absent = set(pb.sc.absent)
    gaps = [(d,) + pb.s0[n, d] for n, d in pb.sc.absent if (n, d) in pb.s0]
    c = [
        (n, d, s, k)
        for d, s, k in gaps
        for n in range(I.N)
        if k in I.nurse_skills[n] and (n, d) not in absent and pb.s0.get((n, d)) != (s, k)
    ]
    rng.shuffle(c)
    return c


def verified(pb, o):
    """the roster of an answer passes the checker and has the announced cost"""
    return (
        None
        if o.get("roster") is None
        else (not pb.check(o["roster"]) and pb.cost(o["roster"])["cost"] == o["cost"])
    )


def answers(pb, r, out):
    I = pb.inst
    cl = cliques_of(I)
    C = changes(pb, r.roster)
    out["changes"] = len(C)
    out["verified"] = verified(pb, dict(roster=r.roster, cost=r.cost))
    t = time.time()
    b = r.bill()
    tb = time.time() - t
    q, u = whole_bill(b)
    t = time.time()
    f = proof.pays(pb, q, u, cl) if q else None
    out["bill"] = dict(
        lines=len(b),
        commitments=sum(e[0] in "ct" for e in b),
        unit=u,
        pays=f,
        time=tb,
        check=time.time() - t,
        full=sum(r.margin(w) < 1e-6 for w in C if w[0] == "c"),
        days=len(pb.commit),
        safe=sum(r.margin(("c",) + c) > 1e-6 for c in pb.commit),
    )
    Z = Reasons(pb, r.roster, C, r.rules)
    out["t_reasons_build"] = Z.t_build
    rows = out["reasons"] = []
    for w in C:
        o = Z.reason(w)
        x = dict(change=str(w), time=o["time"], pivots=o["pivots"], found=o["proof"] is not None)
        rows.append(x)
        if not o["proof"]:
            continue
        t = time.time()
        ok = o["whole"] and proof.adds_up(pb, o["proof"], cl)
        com = [e for e in o["proof"] if e[0] in "ct"]
        x.update(
            check=time.time() - t,
            ok=ok,
            size=o["size"],
            length=round(o["length"], 6),
            unit=o["unit"],
            lines=len(o["proof"]),
            own=set(com) & set(C) == {w},
            nurses=len({e[1] for e in com if e[0] == "c"}),
            days=len({pb.day(e) for e in com}),
            spread=max(abs(pb.day(e) - pb.day(w)) for e in com),
            far=max(pb.dist(e) for e in com),
            groups=len(groups(pb, com, w)),
        )
        if w[0] == "c":
            x["role"] = [v[0] for v in role(pb, r.roster, w)]
    order = list(zip(C, rows))
    T = time.time()
    if len(order) > 100:
        random.Random(pb.sc.sid + "refusals").shuffle(order)
    for w, x in order:
        if time.time() - T > REFUSALS:
            x["kind"] = "late"
            continue  # long rosters with hundreds of changes, a random sample of them is refused
        o = r.spare(w, limit=LIMIT)
        x.update(
            kind=o["kind"],
            price=o.get("price"),
            t_spare=o["time"],
            how_spare=o["how"],
            ok_spare=verified(pb, o),
        )
    P = out["proposals"] = []
    for p in proposals(pb)[:3]:
        o = r.propose(*p, limit=LIMIT)
        e = ("c",) + p[:2]
        P.append(
            dict(
                proposal=list(map(int, p)),
                status=o["status"],
                price=o.get("price"),
                how=o["how"],
                time=o["time"],
                ok=verified(pb, o),
                margin=r.margin(e) if e[1:] in pb.commit else None,
            )
        )
    D = out["dialogue"] = []
    rng = random.Random(pb.sc.sid)
    refused, R = [], r.roster
    for i in range(5):
        c = [w for w in changes(pb, R) if w[0] == "c" and w not in refused]
        if not c:
            break
        refused.append(rng.choice(c))
        o = r.spare(*refused, limit=LIMIT)
        D.append(dict(status=o["status"], cost=o["cost"], how=o["how"], time=o["time"], ok=verified(pb, o)))
        if o["roster"] is None:
            break
        R = o["roster"]
    t = time.time()
    v = r.involve(120.0)
    hit = {w[1] for w in C if w[0] == "c"}
    if v:
        out["nurses"] = dict(
            all=len(v),
            changed=len(hit),
            could=sum(x[1] for n, x in v.items() if n not in hit),
            away=sum(x[0] > 0 for n, x in v.items() if n not in hit),
            time=time.time() - t,
        )


def check(pb, r, out):
    C = changes(pb, r.roster)
    Z = Reasons(pb, r.roster, C, r.rules)
    found = {}
    for w in C:
        o = Z.reason(w)
        if o["proof"]:
            found[w] = [e for e in o["proof"] if e[0] in "ct"]
    n = dict(asked=0, needed=0, superfluous=0, open=0, bad=0, reasons=0, minimal=0, late=0)
    T = time.time()
    for w, M in found.items():
        if time.time() - T > 300:
            n["late"] += 1
            continue
        A = r.needed(M, w, 20.0)
        s = [o["status"] for _, o in A]
        n["asked"] += len(A)
        n["needed"] += s.count("optimal")
        n["superfluous"] += s.count("infeasible")
        n["open"] += s.count("open")
        n["bad"] += sum(verified(pb, o) is False for _, o in A)
        n["reasons"] += 1
        n["minimal"] += all(x == "optimal" for x in s)
    n["time"] = time.time() - T
    out["needed"] = n


def others(pb, r, out):
    """the same rows with the default options of the solver: linear program, then integer program"""
    P = Program(pb, start=False)
    st, v, t = P.solve(LIMIT)
    out["default_lp"] = dict(
        status=st, value=v if st == "Optimal" else None, time=P.t_build + t, solve=t, pivots=P.pivots
    )
    P = Program(pb, integer=True)
    st, v, t = P.solve(LIMIT)
    out["integer"] = dict(
        status=st, value=v if st == "Optimal" else None, lower=P.lower, time=P.t_build + t, solve=t
    )


def compare(pb, r, out):
    import baselines

    C = [w for w in changes(pb, r.roster) if w[0] == "c"]
    if not C:
        return
    w = random.Random(pb.sc.sid + "compare").choice(C)
    kept = set(pb.elements) - set(changes(pb, r.roster))
    Z = Reasons(pb, r.roster, changes(pb, r.roster), r.rules)
    o = Z.reason(w)
    c = out["compare"] = dict(
        change=str(w),
        dual=dict(
            build=Z.t_build, time=o["time"], size=o.get("size"), length=o.get("length"), unit=o.get("unit")
        ),
    )
    for name in ("sat", "iis", "smus"):
        x = getattr(baselines, name)(pb, None, kept, w, LIMIT)
        x.pop("reason", None)
        c[name] = x


def priced(pb, name):
    """the same scenario with other prices"""
    q = copy.copy(pb)
    rng = random.Random(pb.sc.sid + name)
    t0 = pb.sc.t0
    f = dict(
        equal=lambda n, d, w: 1,  # as few changes as possible
        rest=lambda n, d, w: w if (n, d) in pb.s0 else w + 4,  # a day off weighs much more than a working day
        notice=lambda n, d, w: 3 * w if d < t0 + 7 else w,  # a change within one week weighs three times more
        personal=lambda n, d, w: rng.randint(1, 9),
    )[
        name
    ]  # every nurse gives every day a value from 1 to 9
    q.commit = {(n, d): f(n, d, w) for (n, d), w in sorted(pb.commit.items())}
    q.WT = 1 + sum(q.commit.values())
    q.weight = {e: q.commit[e[1:]] if e[0] == "c" else q.WT for e in q.elements}
    return q


def prices(pb, r, out):
    P = out["prices"] = {}
    for name in ("equal", "rest", "notice", "personal"):
        q = priced(pb, name)
        r = Repair(q, LIMIT)
        o = P[name] = dict(
            status=r.status,
            how=r.how,
            cost=r.cost,
            bound=r.bound,
            whole=r.whole,
            pivots=r.pivots,
            time=r.time,
        )
        if not r.roster:
            continue
        C = changes(q, r.roster)
        cl = cliques_of(q.inst)
        Z = Reasons(q, r.roster, C, r.rules)
        T = [Z.reason(w) for w in C]
        b, u = whole_bill(r.bill())
        o.update(
            verified=verified(q, dict(roster=r.roster, cost=r.cost)),
            changes=len(C),
            found=sum(x["proof"] is not None for x in T),
            ok=sum(bool(x["proof"]) and x["whole"] and proof.adds_up(q, x["proof"], cl) for x in T),
            unit=sum(bool(x.get("unit")) for x in T),
            sizes=[x.get("size") for x in T],
            t_reasons=sum(x["time"] for x in T),
            pays=proof.pays(q, b, u, cl) if b else None,
        )


def rules(pb, r, out):
    P = out["rules"] = {}
    for name in ("breaks", "singles", "weekends", "breaks,singles,weekends"):
        q = copy.copy(pb)
        q.further = tuple(name.split(","))
        r = Repair(q, LIMIT)
        o = P[name] = dict(
            status=r.status,
            how=r.how,
            cost=r.cost,
            bound=r.bound,
            whole=r.whole,
            pivots=r.pivots,
            time=r.time,
            rows=len(r.lp.names),
        )
        cl = cliques_of(q.inst)
        if r.status == "infeasible":
            z = impossible(q, r.rules)
            o["impossible"] = dict(
                size=z.get("size"),
                ok=bool(z["proof"]) and z["whole"] and proof.adds_up(q, z["proof"], cl),
                time=z["time"],
            )
        if not r.roster:
            continue
        C = changes(q, r.roster)
        Z = Reasons(q, r.roster, C, r.rules)
        T = [Z.reason(w) for w in C]
        o.update(
            verified=verified(q, dict(roster=r.roster, cost=r.cost)) and not proof.further(q, r.roster),
            changes=len(C),
            found=sum(x["proof"] is not None for x in T),
            ok=sum(bool(x["proof"]) and x["whole"] and proof.adds_up(q, x["proof"], cl) for x in T),
            unit=sum(bool(x.get("unit")) for x in T),
            sizes=[x.get("size") for x in T],
            t_reasons=sum(x["time"] for x in T),
            used=sum(any(e[0] in ("break", "pause", "single", "whole") for e in x["proof"] or ()) for x in T),
        )


PARTS = dict(answers=answers, others=others, compare=compare, prices=prices, check=check, rules=rules)


def main(sid, part, folder):
    t = time.time()
    pb = run_scenario.problem(*arguments(sid))
    out = dict(pb.info(), days=pb.inst.n_days, shifts=len(pb.inst.shifts), t_load=time.time() - t)
    r = Repair(pb, LIMIT)
    T = [(r.time, r.t_build, r.t_lp, r.t_ip)]
    if part == "answers":
        for _ in range(2):
            if sum(x[0] for x in T) < LIMIT:
                q = Repair(pb, LIMIT)
                T.append((q.time, q.t_build, q.t_lp, q.t_ip))
    T.sort()
    out.update(zip(("time", "t_build", "t_lp", "t_ip"), T[len(T) // 2]))
    out["times"] = [x[0] for x in T]
    out.update(
        status=r.status,
        how=r.how,
        cost=r.cost,
        bound=r.bound,
        whole=r.whole,
        pivots=r.pivots,
        cols=r.lp.n,
        rows=len(r.lp.names),
    )
    if r.status == "infeasible" and part == "answers":
        o = impossible(pb, r.rules)
        out["impossible"] = dict(
            time=o["time"],
            first=o["first"],
            size=o.get("size"),
            nurses=len({e[1] for e in o["proof"] or () if e[0] != "min"}),
            length=o.get("length"),
            lines=len(o["proof"] or ()),
            ok=bool(o["proof"]) and o["whole"] and proof.adds_up(pb, o["proof"], cliques_of(pb.inst)),
        )
    if part == "others" or r.roster:
        PARTS[part](pb, r, out)
    out["seconds"] = time.time() - t
    f = os.path.join(folder, part, sid + ".json")
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + ".tmp", "w") as h:
        json.dump(out, h)
    os.replace(f + ".tmp", f)
    return out


if __name__ == "__main__":
    folder = sys.argv[3] if len(sys.argv) > 3 else os.path.join(scen.ROOT, "results", "duality")
    for part in (sys.argv[2] if len(sys.argv) > 2 else ",".join(PARTS)).split(","):
        o = main(sys.argv[1], part, folder)
        print(part, {k: o[k] for k in ("scenario", "status", "how", "cost", "time", "seconds")})
