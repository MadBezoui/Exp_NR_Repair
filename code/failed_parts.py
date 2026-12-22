"""Appends to results/logs/failed_parts.txt the parts of a campaign mode that are still not done.
python code/failed_parts.py STAGE MODE SEEDS PART[,PART...]"""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import campaign, scen
stage, mode, seeds, parts = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4].split(",")
miss = [(j, p) for j in campaign.jobs(mode, seeds) for p in parts if not campaign.done(j, p)]
with open(os.path.join(scen.RES, "logs", "failed_parts.txt"), "a") as f:
    for j, p in miss:
        f.write(f"{time.strftime('%m-%d %H:%M')}\t{stage}\t{mode}\t{j}\t{p}\n")
print(stage, "failed parts after retry:", len(miss))
