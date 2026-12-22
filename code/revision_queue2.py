"""Order changed at 22 Dec 00:00: wait for the running jobs, peak memory alone (2 x 8 pinned cores), then the largest instances of D."""
import os, sys, time
sys.argv = [sys.argv[0], "20"]
import revision_queue as Q
while Q.mine():
    time.sleep(10)
Q.say("running jobs finished: peak memory alone")
Q.execute(Q.plan("mem"), 2, 6, pin=True)
Q.say("MEM DONE")
A = Q.audit("1") + Q.plan("xval") + Q.audit("2")
Q.execute([j for j in A if Q.isbig(j[1])], 3, 12)
left = [j for j in A + Q.plan("mem") + Q.plan("wt") + Q.plan("p2") if not os.path.exists(j[3])]
Q.say("END", len(left), "jobs without a result:", " ".join(j[0] + ":" + " ".join(j[2][3:]) for j in left))
