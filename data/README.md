# NR-Repair benchmark

Post-publication nurse roster repair scenarios (Ouali, Bezoui, Amroun).

* `bases/<base>/published_roster.json`: published roster s0 as [nurse index, day, shift index, skill index]
  (family A: computed by CP-SAT with the rules R hard, 300 s, 8 workers, seed 0; families B and C: the
  published roster distributed by Wickert et al. 2019).
* `scenarios/<id>/metadata.json`: one disruption on one base.

Base references
* Family A: INRC-II dataset `nXXXw4`, `h0` = history 0 + weeks 0,1,2,3; `h1` = history 1 + weeks 4,5,6,7
  (INRC-II files: https://mobiz.vives.be/inrc2/ , hidden datasets included).
* Families B (`wk-c-*`, `wk-r-*`) and C (`lis32-*`, `lis19-*`): rerostering instances of Wickert, Smet and
  Vanden Berghe (2019), https://github.com/toniwickert/thesis (download/2017/reroster/instances.zip);
  family C are the Lisbon hospital instances of Moz and Pato in the INRC-II text format.

Model: rules R hard (one assignment per nurse-day, skills, minimum coverage, forbidden successions with history,
max consecutive working days and max total assignments with history); commitments = published nurse-days from
t0 on, weight 1 (working day) or 2 (day off), +1 on Saturday/Sunday; staffing targets between the minimum and
min(optimal, published) with weight 1 + sum of commitment weights. See code/scen.py and code/disrupt.py.

Third-party data: the Wickert et al. repository states no licence and the Curtois-Qu benchmark site gives none,
so NR-Repair does not redistribute their instances, published rosters or absence files. For families B, C and D
it keeps identifiers, our scenario metadata and our results; `fetch_third_party.py` downloads the instances from
their original sources.
