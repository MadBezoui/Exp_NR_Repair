# Repair of a published roster and its explanation by duality

One linear program over the whole horizon, started from the published roster, gives a cheapest repair. The same program then
answers the questions of the people concerned, and every answer comes with lines that anyone can add up.

| File | Content |
|---|---|
| `rules.py` | the rules of the ward as rows with coefficients 0 and 1, further rules on breaks and weekends |
| `program.py` | the linear program of the repair, and the integer program on the same rows |
| `repair.py` | cheapest repair, bill, refusals, proposals, who else could be asked |
| `reasons.py` | shortest reason of every change, staffing requirements that clash when no roster exists |
| `proof.py` | independent check of a proof, whole numbers only |
| `card.py` | sentences of the card |
| `example/ward.py` | the running example of the article, needs no data |
| `complete_example.py` | the complete example of the article, a ward of 30 nurses |
| `intervals.py` | on which wards are the rules of a nurse intervals? |
| `waves.py` | the scenarios of Family E |
| `sat.py`, `baselines.py` | other explanation methods, for the comparisons only |
| `run.py` | every measurement of one scenario |
| `campaign.py` | all the scenarios, can be stopped and started again |
| `ids.txt`, `ids_rules.txt` | the scenarios of the campaign, and those with the further rules |
| `verify.py`, `expected.json` | comparison with the costs of a previous run |

Needs Python 3.11 or later, `highspy` 1.11, `numpy`, `psutil`, and `python-sat` for the comparisons.

    python code/duality/run.py n030w4_h0_k2_L1_s0 answers out
    python code/duality/campaign.py code/duality/ids.txt out
    python code/duality/verify.py out

`run.py` takes the parts `answers` (repair, bill, reasons, refusals, proposals, dialogue), `others` (same rows with the default
start and as an integer program), `prices`, `check` (is every commitment of a reason needed?), `compare` (other explanation methods)
and `rules` (further rules). Two environment variables set the limits, `LIMIT` for one question (60 seconds) and `REFUSALS` for all the
refusals of one scenario (2 400 seconds, reached only when a repair changes hundreds of commitments, whose refusals then come in random order).
