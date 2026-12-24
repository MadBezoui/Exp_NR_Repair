# Exp_NR_Repair

Code, scenarios, results and independent checker of the article on the explainable repair of nurse rosters.

A nurse falls ill and the published roster must be repaired. One linear program over the whole horizon, started from
the published roster, returns a cheapest repair and the *bill* that proves its cost. A second linear program returns the
shortest *reason* of each change, a list of rules and commitments that anyone can add up. Refusals and proposals only
move a bound of the first program, which stays in memory. A separate checker verifies every roster and every proof in
whole numbers.

## Start here

```
pip install numpy psutil highspy==1.11.0
python code/duality/example/ward.py
```

prints the running example of the article: five nurses, one absence, the repair, its bill, the reasons, the answers to
refusals and proposals, and the card that a nurse manager would read.

## Folders

| Folder | Content |
|---|---|
| `code/duality/` | The method of the article, its checker (`proof.py`), its measurements and the driver of the campaign (see `code/duality/README.md`). |
| `code/` | Instances, scenarios and the methods used for comparison: integer programs (`mip.py`, `iis.py`, `mipseq.py`), constraint program and neighbourhood search (`cpm.py`, `cporacle.py`), implicit hitting sets (`cg.py`), greedy heuristic (`greedy.py`), MaxSAT, local search and other methods of the literature (`lit.py`). |
| `data/` | The scenarios of Families A to E with their `metadata.json`, the published rosters of Families A and E, `fetch_third_party.py` for the sources of the other families, `SHA256SUMS.txt`. |
| `results/duality/` | Results of the method on every scenario, as CSV tables and as the raw files of the campaign. |
| `results/` (other files) | Results of the methods used for comparison (`runs.csv`, `timing/`, `details/`, `raw/`, see `exp/analysis/SCHEMA.md`). |
| `exp/analysis/` | Scripts that rebuild every number, table and figure. |
| `exp/STATION_NOTES.txt`, `exp/logs/` | Machine, software versions, commands and logs. |

## Rebuild the numbers, tables and figures of the article

```
pip install pandas numpy scipy matplotlib
python exp/analysis/duality_report.py --new results/duality --old results --out report
python exp/analysis/figure_ward.py results/duality/example.json report/ward
python exp/analysis/figure_card.py results/duality/example.json report/card.tex
```

The first command writes one PDF and PNG per figure, the bodies of the tables, `macros_dual.tex` with every number of the
text, and `values.csv` with every plotted value.

| In the article | Output | Source |
|---|---|---|
| Figure 5, roster and card of the complete example | `card.tex` | `results/duality/example.json` |
| Figure 6, extra cost of touching each nurse-day | `ward.pdf` | `results/duality/example.json` |
| Figure 7, repairs of six approaches | `quality.pdf` | `repairs.csv`, `results/runs.csv` |
| Figure 8, times to a proved repair | `times.pdf` | `repairs.csv`, `others.csv`, `results/timing/runs.csv` |
| Figure 9, iterations of the dual simplex method | `effort.pdf` | `repairs.csv`, `others.csv` |
| Figure 10, length of the reasons | `sizes.pdf` | `reasons.csv` |
| Figure 11, four explanation methods | `compare.pdf` | `compare.csv` |
| Figure 12, answers to the people concerned | `answers.pdf` | `reasons.csv`, `dialogue.csv`, `repairs.csv` |
| Figure 13, waves of absence | `waves.pdf` | `repairs.csv` |
| Table 4, repairs and reasons per family | `body_main.tex` | `repairs.csv`, `reasons.csv`, `others.csv` |
| Table 5, other prices and further rules | `body_robust.tex` | `prices.csv`, `rules.csv` |
| Tables D1 and D2 | `body_methods.tex`, `body_starts.tex` | `repairs.csv`, `others.csv`, `results/timing/runs.csv` |

## Tables of `results/duality/`

One row per scenario unless stated otherwise.

| File | Content |
|---|---|
| `repairs.csv` | status, cost, bound, how the cost was proved (`addition` by the multipliers alone, `search` with the integer program), times, iterations, size of the program, lines of the bill, verdicts of the checker, nurses who could also be asked |
| `reasons.csv` | one row per change: size of the reason, multipliers, time, verdict of the checker, and what happens when the change is refused (`choice`, `forced`, `rules` when no roster exists without it, `late` when the refusals of the scenario had reached their time limit) |
| `dialogue.csv` | five successive refusals |
| `proposals.csv` | qualified colleagues proposed for the shifts of the absent nurses |
| `impossible.csv` | clashing staffing requirements where no roster exists |
| `others.csv` | the same program with the default start of the solver, and as an integer program |
| `prices.csv`, `rules.csv` | other prices, further rules |
| `check.csv` | is every commitment of every reason needed? |
| `compare.csv` | one change of every scenario explained by four methods |
| `example.json` | the complete example, scenario `n030w4_h0_k2_L1_s0` |
| `raw/` | the files of the campaign, one archive per part with one JSON per scenario, from which `duality_tables.py` writes the tables above |

## Run the method

```
pip install -r code/requirements.txt
python data/fetch_third_party.py                                  # Families B, C and D, from their original sources
python code/duality/run.py n030w4_h0_k2_L1_s0 answers out         # one scenario
python code/duality/campaign.py code/duality/ids.txt out          # all of them, can be stopped and started again
python code/duality/verify.py out                                 # same costs as in a previous run?
python exp/analysis/duality_tables.py out tables
```

Families A and E need the instances of INRC-II from <https://mobiz.vives.be/inrc2/>, unpacked as described in
`exp/STATION_NOTES.txt`. Keep `results/s0/`: the published rosters of these families come from a parallel run of CP-SAT, so
recomputing them can give other rosters and other scenarios.

## Scenarios

| Family | Source | Scenarios |
|---|---|---|
| A | 20 rosters built for the four-week datasets of INRC-II | 720 absences and 360 other disruptions |
| B | rerostering instances of Wickert, Smet and Vanden Berghe (2019) | 120 |
| C | Lisbon hospital, Moz and Pato (2004, 2007) | 68 |
| D | instances 1 to 24 of Burke and Curtois (2014) | 288 absences over 2 to 52 weeks |
| E | the rosters of Family A | 120 waves, 10, 20 or 30 % of the ward absent for 7 or 14 days (`code/duality/waves.py`) |

Families B, C and D are not redistributed because their sources state no licence. The script fetches them. The files of Family C use first
names, which our metadata and results replace by numbers.

## Results of the compared methods

`results/runs.csv` and `results/timing/` come from an earlier campaign on the same machine. There, `CG` is the implicit
hitting-set search, which takes its conflicts from the SAT solver CaDiCaL and its repairs from CP-SAT, `IP-W` the integer program
of the rerostering literature, `CPD` CP-SAT alone, `RC2` the MaxSAT solver, `LNS`, `VND` and `GRD` the heuristics and `REOPT` the
full reoptimisation. `python exp/analysis/make_report.py --results results --timing results/timing --out report/earlier` and
`exp/analysis/export_details.py` rebuild the detailed tables of `results/details/`.

* All times of these methods come from `results/timing/`, a separate run on 142 scenarios, two processes of eight threads on
  performance cores, nothing else running. The construction of the model is included (`results/revision/build_times.csv`).
* `FM` and `VND` ran on seed 0 of Family A only (240 scenarios). `LSU` accepts unweighted soft clauses only and appears in no table.
* 96 parts of that campaign and 8 of the timing run have no result, all because of the memory or time limits of the machine. The list,
  with causes, is in `exp/logs/missing_parts.csv`.
* `results/revision/` holds consistency checks: cross-validation of the SAT and CP-SAT encodings (`oracle_xval.csv`), costs declared and
  recomputed (`checker_agreement.csv`), audit of the stored conflicts (`core_audit.csv`), peak memory, construction times.
* In `results/forced.csv`, an empty `exact` means that the exact test reached its limit before it could decide.

## Machine and times

Intel Core i7-14700, 32 GB, Windows 11. In the campaign of the method, eight scenarios (three for the largest instances) run side by
side, each on one thread bound to its own performance core, and the time of a repair is the median of three runs. Personal paths in the
logs were replaced by `<ROOT>` and `<HOME>`.

## Licence

Code: MIT (`LICENSE`). Generated scenarios, results and tables: CC BY 4.0. Derived INRC-II data keep the
terms of their source (INRC-II organisers); check them before reuse. Third-party instances are not included.

## How to cite

See `CITATION.cff`. A DOI will be added after the archive on Zenodo.
