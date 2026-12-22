# Exp_NR_Repair

Code, benchmark scenarios and complete results for the article on explainable repair of nurse
rosters (minimal unsatisfiable subsets and correction sets, with a core-guided search and two
oracles). The repository holds everything needed to read, check and rerun the experiments.

## What is in this repository

| Folder | Content |
|---|---|
| `code/` | All programs that produced the results: model, oracles, the proposed method (`cg.py`), the literature and integer-programming baselines (`lit.py`, `mip.py`, `mipseq.py`, `iis.py`), campaign drivers, the timing run, export. |
| `data/` | The NR-Repair benchmark: base references, generated absence and disruption scenarios with `metadata.json`, `SHA256SUMS.txt`, and `fetch_third_party.py`. |
| `results/` | Final results of the campaigns, read by the analysis (see `exp/analysis/SCHEMA.md`). `runs.csv` has one row per method and scenario; `expl.csv`, `forced.csv`, `trace.csv`, `alternatives.csv`, `whynot.csv` hold explanations, forced changes, anytime traces and follow-up questions; `timing/` is the dedicated timing run (all running times of the article); `raw/` holds the raw JSON of every run; `s0/` holds the published rosters of family A; `worked_example.json` is the complete example of the article (scenario `n030w4_h0_k2_L1_s0`, `code/worked_example.py`), run apart from the timing run; `revision/` holds the consistency checks described below. |
| `exp/analysis/` | `make_report.py` builds the full tables, figures and numbers from `results/`; `short_figures.py` draws the eight result figures of the article and checks each plotted value against `make_report.py`; `short_macros.py` writes the additional numbers of the article; `style_tables.py` and `integrate.py` place the output in the LaTeX sources; `export_details.py` writes `results/details/`. |
| `results/details/` | Detailed results behind the tables and figures of the article, as CSV and LaTeX (see below). |
| `exp/logs/` | Campaign logs, `failed_parts.txt` (journal) and `missing_parts.csv` (final state of what is missing, with causes). |
| `exp/STATION_NOTES.txt` | Machine, exact software versions, commands to rerun one scenario, one family or the timing run, durations, and what is missing. |

## Reproduce the tables and figures (about 20 seconds)

```
pip install pandas numpy scipy matplotlib
python exp/analysis/make_report.py --results results --timing results/timing --out report
```

This writes the 24 full tables, 5 figures and 1 094 numerical macros in `report/`, and further tables in
`report/supp/`. The figures and the additional numbers of the article come from

```
python exp/analysis/short_figures.py --repo . --out report/short
python exp/analysis/short_macros.py --results results --macros report/macros.tex --out report/macros_short.tex
```

## Detailed results (`results/details/`)

The article is self-contained. Its tables and figures summarise the files below, which give the same
results per family, per dataset and per method. `results/details/csv/` holds one CSV per table, `results/details/latex/`
the same tables in LaTeX, and `results/details/captions.csv` the caption of each table. They are rebuilt by

```
python exp/analysis/export_details.py --tables report/tables report/supp --figures report/short/values.csv --out results/details
```

`FM` and `VND` were run on seed 0 of Family A only (240 scenarios), and their shares are computed on those
scenarios. `LSU` appears in `results/runs.csv` and in no table, because the PySAT implementation accepts unweighted
soft clauses only, so its runs minimise the number of elements given up instead of the weighted cost.

| File (`results/details/csv/`) | Content | In the article |
|---|---|---|
| `tab_families.csv` | Benchmark families | Table 2 |
| `tab_build.csv` | Construction times of the models | Table 4 |
| `tab_denominators.csv` | Scenarios considered and left out, per table and figure | Section 5.3 |
| `tab_rq1.csv` | Repair quality, Family A (an asterisk marks the methods run on the 240 scenarios of seed 0) | Table 5 |
| `tab_rq1_B.csv`, `tab_rq1_C.csv`, `tab_rq1_D.csv` | Repair quality, Families B, C and D | Section 6.2, Table 5 per family |
| `tab_horizon.csv` | Family D by length of the horizon | Section 6.2 |
| `tab_practice.csv`, `tab_practice_b.csv`, `tab_practice_c.csv`, `tab_practice_d.csv` | Approaches without constraint programming, per family | Figure 7, Table 6 |
| `tab_rq5.csv` | Scenarios where planned staffing cannot be restored, by k and L | Figure 7 |
| `tab_coverage.csv`, `tab_rq3b.csv` | Answers to each question and follow-up questions | Figure 9, Table 6 |
| `tab_stats.csv`, `stats_clustered.csv`, `stats.csv` | Paired comparisons, all quantities, per family | Table 7 |
| `tab_rq2.csv` | Cost and reach of explanation per family | Figure 10, Section 6.4 |
| `tab_rq9.csv` | Ablation of CG | Table 8 |
| `tab_rq3.csv` | Explanations of nine algorithms | Figure 11 |
| `tab_rq6.csv` | Forced changes and choices | Figure 12a |
| `tab_weights.csv` | Repairs and forced changes under other prices | Figure 12b |
| `tab_rq8.csv`, `tab_rq8p.csv` | Other disruptions, with paired severities | Figure 13 |
| `tab_rq7.csv`, `lisbon_context.csv` | Families B and C against published values | Section 5.1 |
| `../../bases.csv` | Published rosters of Family A | Section 5.1 |
| `memory.csv` | Peak memory | Section 5.3 |
| `timing_check.csv` | Timing run against full campaign | Section 5.3 |
| `figure_values.csv` | Every value plotted in Figures 7 to 14 | Figures 7 to 14 |

## Consistency checks (`results/revision/`)

| File | Content |
|---|---|
| `oracle_xval.csv` | Cross-validation of the SAT and CP-SAT encodings: 30 queries on each of 119 stratified scenarios (random subsets, subsets at the satisfiability boundary, MUSes with one element added or removed), both answers and the checker verdict on every returned roster. |
| `checker_agreement.csv` | For every run, the cost declared by the method and the cost recomputed by the common checker from the returned roster. |
| `core_audit.csv` | Independent audit of the stored cores: satisfiability and minimality by deletion (300 000 conflicts per test), tag given by the search. |
| `p2_paired.csv` | Other disruptions with paired severities on the 20 bases of family A (the stronger level extends the weaker one). |
| `weights.csv` | Repairs and forced changes under five weightings (W0 of the article, unit weights, stronger days off, stronger weekends, random preferences) on 240 absence scenarios of family A and the 68 of family C. |
| `plans/` | Lists of the jobs of each check (seed 20261221). |
| `peak_memory.csv` | Peak memory, wall-clock and process time of the three solver calls that dominate memory, on 30 scenarios of the timing run, measured alone on the machine. |
| `build_times.csv` | Construction time of the SAT encoding, of the CP-SAT model and of the integer programs on every scenario of the timing run, measured alone on the machine. `make_report.py` adds it to the methods whose clock starts once their model is built (see the timing protocol). |
| `seq_split.csv` | Time of the repair, of the explanation and of the forced test inside the sequential pipeline SEQ, for every scenario of the full campaign. |

The scripts are in `code/` (`revision.py`, `revision_audit.py`, `revision_checker.py`, `revision_queue.py`,
`revision_queue2.py`, `revision_report.py`, `revision_build.py`); they only read the campaign code and results and
write to `results/revision/`.

```
python code/revision.py plan          # the plans used are in results/revision/plans/
python code/revision_queue.py 20      # all jobs, at most 20 processes, 25 min per job, resumable
python code/revision_checker.py       # checker_agreement.csv
python code/revision_report.py        # the other files and a summary
python code/revision_build.py         # build_times.csv, with nothing else running
python exp/analysis/seq_split.py --raw results/raw/raw_final_rerun.tgz --out results/revision/seq_split.csv
```

In `results/forced.csv`, an empty `exact` means that the exact test reached its limit (30 s per change, 120 s per
repair) before it could decide. Shares of forced changes refer to the changes that it decided.

## Rerun experiments

Install the pinned software (`pip install -r code/requirements.txt`), fetch the third-party
benchmarks, then follow `exp/STATION_NOTES.txt`.

```
python data/fetch_third_party.py      # families B, C and D (original sources)
cd data && sha256sum -c SHA256SUMS.txt
```

Family A needs the INRC-II instances from <https://mobiz.vives.be/inrc2/>, unpacked as described in
`exp/STATION_NOTES.txt`. Keep `results/s0/`: the published rosters of family A come from a 300 s parallel
CP-SAT run, so recomputing them can give other rosters and other scenarios.

## Benchmark families

- A: 20 INRC-II bases, 720 absence scenarios and 360 other disruptions.
- B: 120 rerostering instances of Wickert et al. (2019).
- C: 68 Lisbon instances (Moz and Pato).
- D: instances 1 to 23 of Burke and Curtois, 276 absence scenarios over 2 to 52 weeks. The column `days` of
  the result files holds a default value of 28 for this family; `make_report.py` restores the true horizons. Instance 24 (150 nurses) needs more than
  22 GB of memory for one integer program or one SAT call and has no result.

1 544 scenarios are analysed in the article. Third-party instances (B, C, D) are not redistributed; the script fetches them from their original sources.

## What is missing

96 campaign parts and 8 timing parts have no result, all caused by the memory or time limits of the
machine (32 GB, 2 400 s per part): Curtois instance 24 entirely, 18 parts of instance 23, and 30
integer-programming parts. The list, with causes, is in `exp/logs/missing_parts.csv`. The article
states these limits.

## Hardware and timing protocol

Intel Core i7-14700, 32 GB, Windows 11. Throughput campaigns give statuses, costs, bounds and
explanations; all running times in the article come from the separate timing run on 142 stratified
scenarios (`results/timing/`), two processes of eight threads on performance cores, nothing else
running. Every method has the same limit of 60 s: a repair or a proof that arrives after 61 s is counted
as not found (the pipelines SEQ and MIP-SEQ, which answer several questions, are left as they are).
Every time in the article includes the construction of the model. The clock of the integer programs, of the
heuristics and of the pipelines includes it. The clock of CG and of the other SAT-based methods starts once the
encoding is loaded, and that of CP-SAT alone once its model is built, so `make_report.py` adds the construction
time of `results/revision/build_times.csv` to them. The limit applies to the clock of the method.
The integer programs are set to one thread; on the three largest instances of family D, HiGHS used
several cores despite this setting (see `results/revision/peak_memory.csv`), which can only favour it.
Personal paths in the logs and error messages were replaced by `<ROOT>` and `<HOME>`.

## Licence

Code: MIT (`LICENSE`). Generated scenarios, results and tables: CC BY 4.0. Derived INRC-II data keep the
terms of their source (INRC-II organisers); check them before reuse. Third-party instances are not included.

## How to cite

See `CITATION.cff`. A DOI will be added after the archive on Zenodo.
