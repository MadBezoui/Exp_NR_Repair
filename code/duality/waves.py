"""Family E, waves of absence: 10, 20 or 30 % of the ward for 7 or 14 days on the 20 rosters of Family A.

python waves.py <folder of the scenarios>      writes <folder>/<scenario id>/metadata.json"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
SIZES = (30, 35, 40, 50, 60, 70, 80, 100, 110, 120)


def scenarios():
    """(base, absent nurses, days, seed), the number of nurses is rounded half up"""
    for nurses in SIZES:
        for history in (0, 1):
            for share in (10, 20, 30):
                for days in (7, 14):
                    yield f"n{nurses:03d}w4_h{history}", (nurses * share + 50) // 100, days, 100


def main(folder):
    import run_scenario

    for base, k, L, seed in scenarios():
        pb = run_scenario.problem(base, k, L, seed)
        meta = dict(pb.info(), absent_cells=[list(c) for c in pb.sc.absent], extra=None)
        meta["family"] = "E-waves"
        path = os.path.join(folder, pb.sc.sid)
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "metadata.json"), "w") as h:
            json.dump(meta, h, indent=1)


if __name__ == "__main__":
    main(sys.argv[1])
