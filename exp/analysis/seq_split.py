#!/usr/bin/env python3
"""Split of the time of the sequential pipeline SEQ (CP-SAT repair first, then one MUS, then the forced test).

runs.csv keeps only the total time of SEQ. This script reads the raw records of the full campaign and writes, for every
scenario, the time of the repair and the time of the explanation that follows it. The time of the explanation includes
the construction of the encoding, and the time of the repair includes that of the CP-SAT model.

    python seq_split.py --raw results/raw/raw_final_rerun.tgz --out results/revision/seq_split.csv
"""
import argparse
import csv
import json
import tarfile
from pathlib import Path

COLS = ["scenario", "status", "time_repair", "time_mus", "mus_status", "mus1_size", "time_forced", "time"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()
    rows = []
    with tarfile.open(a.raw) as t:
        for m in t.getmembers():
            if not m.name.endswith("/add.json"):
                continue
            rec = json.load(t.extractfile(m))
            for q in rec["methods"]:
                if q["method"] == "SEQ":
                    rows.append([m.name.split("/")[-2]] + [q.get(c) for c in COLS[1:]])
    rows.sort(key=lambda r: r[0])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        w.writerows(rows)
    print(f"{len(rows)} scenarios -> {a.out}")


if __name__ == "__main__":
    main()
