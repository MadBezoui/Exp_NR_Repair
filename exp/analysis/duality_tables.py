"""From the result files of the campaign (one JSON file per scenario and part) to one CSV table per kind of answer.

python duality_tables.py <folder with answers/, others/, ...> <output folder>"""

import csv, glob, json, os, sys

FAMILY = {"A-inrc2-w4": "A", "B-wickert": "B", "C-lisbon": "C", "D-curtois": "D"}


def family(o):
    b = o["base"]
    if o["scenario"].endswith("_s100"):
        return "E"
    return "D" if b.startswith("cur-") else "B" if b.startswith("wk") else "C" if b.startswith("lis") else "A"


def head(o):
    return dict(
        scenario=o["scenario"],
        family=family(o),
        base=o["base"],
        disruption=o["disruption"],
        severity=o["severity"],
        k=o["k"],
        L=o["L"],
        nurses=o["n_nurses"],
        days=o["days"],
        shifts=o["shifts"],
    )


def write(folder, name, rows):
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(os.path.join(folder, name + ".csv"), "w", newline="") as h:
        w = csv.DictWriter(h, keys)
        w.writeheader()
        w.writerows(rows)
    print(name, len(rows))


def main(src, out):
    os.makedirs(out, exist_ok=True)
    load = lambda p: [json.load(open(f)) for f in sorted(glob.glob(os.path.join(src, p, "*.json")))]
    rep, rea, dia, pro, imp = [], [], [], [], []
    for o in load("answers"):
        h = head(o)
        b, n = o.get("bill", {}), o.get("nurses", {})
        rep.append(
            dict(
                h,
                open_days=o["days"] - o["t0"],
                absent=len(o["absent_nurses"].split()),
                lost=o["voided_worked"],
                commitments=o["P"],
                targets=o["T"],
                WT=o["WT"],
                status=o["status"],
                how=o["how"],
                cost=o["cost"],
                bound=o["bound"],
                whole=o["whole"],
                verified=o.get("verified"),
                changes=o.get("changes"),
                time=o["time"],
                t_build=o["t_build"],
                t_lp=o["t_lp"],
                t_ip=o["t_ip"],
                pivots=o["pivots"],
                cols=o["cols"],
                rows=o["rows"],
                bill_lines=b.get("lines"),
                bill_commitments=b.get("commitments"),
                bill_pays=b.get("pays"),
                bill_time=b.get("time"),
                bill_check=b.get("check"),
                bill_full=b.get("full"),
                bill_safe=b.get("safe"),
                reasons_build=o.get("t_reasons_build"),
                nurses_all=n.get("all"),
                nurses_changed=n.get("changed"),
                nurses_could=n.get("could"),
                nurses_away=n.get("away"),
                nurses_time=n.get("time"),
                seconds=o["seconds"],
            )
        )
        for i, r in enumerate(o.get("reasons", [])):
            rea.append(
                dict(
                    scenario=o["scenario"],
                    family=h["family"],
                    disruption=h["disruption"],
                    how=o["how"],
                    number=i,
                    **{k: (" ".join(v) if isinstance(v, list) else v) for k, v in r.items()},
                )
            )
        for i, r in enumerate(o.get("dialogue", [])):
            dia.append(
                dict(
                    scenario=o["scenario"],
                    family=h["family"],
                    disruption=h["disruption"],
                    first=o["cost"],
                    step=i + 1,
                    **r,
                )
            )
        for i, r in enumerate(o.get("proposals", [])):
            pro.append(
                dict(
                    scenario=o["scenario"],
                    family=h["family"],
                    disruption=h["disruption"],
                    number=i,
                    **{k: (" ".join(map(str, v)) if isinstance(v, list) else v) for k, v in r.items()},
                )
            )
        if "impossible" in o:
            imp.append(dict(h, **o["impossible"]))
    for n, r in (
        ("repairs", rep),
        ("reasons", rea),
        ("dialogue", dia),
        ("proposals", pro),
        ("impossible", imp),
    ):
        write(out, n, r)
    write(
        out,
        "others",
        [
            dict(
                head(o),
                cost=o["cost"],
                status=o["status"],
                time=o["time"],
                pivots=o["pivots"],
                **{f"{m}_{k}": v for m in ("default_lp", "integer") for k, v in o[m].items()},
            )
            for o in load("others")
            if "default_lp" in o
        ],
    )
    write(
        out,
        "prices",
        [
            dict(
                head(o),
                prices=p,
                **{k: (" ".join(map(str, v)) if isinstance(v, list) else v) for k, v in r.items()},
            )
            for o in load("prices")
            for p, r in o.get("prices", {}).items()
        ],
    )
    write(
        out,
        "check",
        [dict(head(o), changes=o.get("changes"), **o["needed"]) for o in load("check") if "needed" in o],
    )
    write(
        out,
        "compare",
        [
            dict(
                head(o),
                change=o["compare"]["change"],
                **{f"{m}_{k}": v for m, r in o["compare"].items() if m != "change" for k, v in r.items()},
            )
            for o in load("compare")
            if "compare" in o
        ],
    )
    write(
        out,
        "rules",
        [
            dict(
                head(o),
                rules=p.replace(",", "+"),
                first_cost=o["cost"],
                **{
                    k: (" ".join(map(str, v)) if isinstance(v, list) else v)
                    for k, v in r.items()
                    if k != "impossible"
                },
                **{f"impossible_{k}": v for k, v in r.get("impossible", {}).items()},
            )
            for o in load("rules")
            for p, r in o.get("rules", {}).items()
        ],
    )


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
