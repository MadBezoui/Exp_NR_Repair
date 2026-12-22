# Campaign outputs expected by make_report.py

All files are CSV with a header row, UTF-8, comma separator, `.` as decimal
mark. Missing values are empty cells. Column names are case-insensitive and the
aliases listed in `make_report.py` (ALIASES) are accepted, so a file written with
slightly different names still loads.

    python -I make_report.py --results RESULTS_DIR --out OUT_DIR [--timing TIMING_DIR] [--label SYNTHETIC]

Outputs: `OUT/tables/tab_*.tex` (families, rq1 per family A to D, rq2, rq3,
rq3b, rq5, rq6, rq7, rq8, rq9, coverage), `OUT/figures/*.pdf` (profiles,
mus_size, scaling, anytime), `OUT/macros.tex` (numbers quoted in the text, all
named `\R...`), `OUT/supp/` (paired statistics with 5,000 bootstrap resamples,
per-dataset longtable). Every caption is written without a colon.

## runs.csv (required): one row per (scenario, method)

| column | meaning |
|---|---|
| family | A (INRC-II derived), B (Wickert et al. 2019), C (Lisbon, Moz & Pato), D (Burke & Curtois 2014); Station codes such as A-inrc2-w4 or A-req-shift are mapped to the family letter, horizon and disruption |
| dataset | e.g. n030w4, n120w8, BCV-x, Lisbon-1 |
| instance | base instance id (dataset plus history/week combination) |
| scenario | scenario id, unique within the instance |
| disruption | absence, demand, request-dayoff, request-shift, request-weekend, rule (free text is mapped: any code containing "req" plus "weekend"/"shift" goes to that kind, otherwise day-off) |
| severity | demand: +5%, +10%, +20%; requests: number of days or nurses; rule: e.g. cmax-1, nights<=3 |
| k | number of nurses absent together (absence only) |
| L | absence length in days (absence only) |
| nurses, days | instance size |
| method | CG (hybrid: SAT oracle for MUSes, CP-SAT optimisation oracle), CG-pure (pure hitting-set loop, ablation), CG-raw, CG-W, SEQ, RC2, FM, LSU, CPD, IP-W-full, IP-W-abs, IP-W-f2l, IP-W-f2e, IP-MP, FAIR, VND, LNS, GRD, REOPT, and the ablations CG-noloc, CG-nodisj, CG-nogreedy, CG-noinc, CG-nowarm (CG-nowin optional) |
| status | optimal, feasible, timeout (no repair), infeasible (proved), error, memout |
| cost | weighted cost of the returned repair **re-evaluated by the checker under the model of Section 3**, whatever the method optimises |
| changes | number of changed nurse-days |
| targets_given_up | number of staffing targets given up |
| time_first, time_best, time_total | seconds |
| lb | proven lower bound on the cost (exact methods) |
| valid | 1 if the independent checker accepts the repair |
| iterations, oracle_calls, n_mus | CG, CG-W, CG-raw and the ablations |
| cores_minimal_share | CG-raw: share of raw cores that were already minimal (0..1) |
| mus1_size | CG: size of the first MUS of the query Omega |
| forced, discretionary | CG: released commitments of the optimal repair split by Prop. 3 |
| forced_by_cores | CG: forced changes certified by the core test (Prop. 4) |
| time_forced_exact, time_forced_cores | CG: seconds spent in each test |
| cost_wickert | optional, families B/C: the repair evaluated under the objective of Wickert et al. |
| alt_costs | CG: costs of the ranked alternatives, separated by `;` (e.g. `5;5;6`) |
| reason_groups | CG: number of reason groups of the rendered first explanation |
| lb_mus | CG: weight of the cheapest hitting set of the MUS family found, the lower bound certified by the MUSes alone |
| cert_mus | CG: 1 if lb_mus equals the optimal cost (the MUS family alone certifies the optimum) |
| time_cert | CG, CG-raw: seconds until the first proof of optimality, by the cores or by the optimisation oracle (falls back to time_best with a warning) |
| time_mus1 | CG: seconds until the first MUS (alias first_mus_time; used when q1_s is empty) |
| n_nonminimal | CG: cores kept although a deletion test ran out of its conflict budget (alias nonminimal) |
| lb_cp, time_cp, cert | CG: bound and time of the optimisation oracle; cert = cores or cp, the certificate that stopped the search |
| q1_s, q2_s, q3_s, q4_s | CG and MIP-SEQ: seconds until each question is answered (Q1 why must the roster change, Q2 cheapest repair and alternatives, Q3 forced changes, Q4 first why-not query); empty if never answered |

### Methods without constraint programming (RQ2, table tab:practice, figure practice.pdf)

| method | meaning |
|---|---|
| MIP-H, MIP-S, MIP-G | the model of Section 3 as a pure integer program solved by HiGHS, SCIP or Gurobi (aliases MIP-HiGHS, MIP-SCIP, MIP-Gurobi; plain MIP = MIP-H) |
| MIP-SEQ (= MIP-SEQ-H), MIP-SEQ-S, MIP-SEQ-G | the same program answering the four questions by re-solving: q1_s = first IIS, q2_s = proof + alternatives with no-good cuts, q3_s = proof + one test per change, q4_s = first why-not; same columns as CG |
| IP-W-full-H ... IP-W-f2e-H, IP-MP-H, FAIR-H (suffix -H, -S or -G) | the literature models solved as integer programs; when present they replace the CP-SAT versions in the tables (those become IP-W-full-CP ...) and move from Table rq1 to Table practice |
| VND-G | variable neighbourhood descent started from the greedy repair, no solver (aliases VND-GRD, VND0) |
| GRD | the nurse manager's rule: fill each gap with one qualified available nurse, no chains |
| CG-U, MIP-H-U | not used since 2026-12-11 (the complete Lisbon rules were not adopted); accepted and ignored by Table rq7 |

Statuses `optimal-restricted` (IP-W on a restricted horizon) count as feasible repairs.


## expl.csv (optional): one row per (scenario, query, explanation algorithm)

family, instance, scenario, disruption, k, L, query, algo, status, size,
locality_days, time, oracle_calls, n_mus, valid (0/1), minimal (0/1), cached
(0/1), cost_with_alpha, reason_groups.

- `query` is `omega` (why the published roster cannot be kept; also used when
  the column is empty), `alt3` (any value starting with "alt": the three ranked
  alternatives) or `whynot` (any value containing "not").
- `algo` for omega: CG-MUS1, MUSX, QX, OPTUX, MARCO, CPS-core, SAT-core, and the
  IIS computed with an integer programming solver: IIS-H (deletion filter on HiGHS), IIS-S (SCIP 10
  finder), IIS-G (Gurobi computeIIS); `oracle_calls` counts solver runs. For
  MARCO, `size` is the smallest MUS found. For alternatives: CG (ranked by the
  blocking constraint) and LBX (unranked MCS enumeration).
- For why-not rows, `cost_with_alpha` is the cost of the cheapest repair that
  contains the proposed assignment, empty when the rules alone reject it;
  `size` is the size of the MUS returned; `cached` says whether that MUS was
  already found during the repair.

## published.csv or published_wickert2019.csv (optional, RQ7): one row per published instance

group (single, consecutive, large, lisbon), instance, published, source
(e.g. wickert2019-IP, wickert2019-VND, moz2007-GA), objective (wickert or changes).

Context only. Table rq7 (RQ8 in the text) compares CG with the methods of Wickert et al. run on our
model on the same machine (IP-W four horizons, IP-MP, FAIR, VND, LNS) and never sets the published
values against ours: their model contains rules that the instance files do not state, and their
INRC-II values are aggregated over groups of ten instances. The file only feeds the macro
PubLisbonInstances; the per-instance list goes to the supplementary material.
The loader takes the first of published.csv, published_lisbon.csv, published_wickert2019.csv (in RESULTS or
RESULTS/lisbon) that holds numeric values.

## lisbon/lisbon_mp_vs_pub.csv and lisbon/lisbon_check.csv (optional, supplementary list)

From the Station's Lisbon check (2026-12-11). lisbon_mp_vs_pub.csv: base, ours (IP-MP optimum under our
rules R), pub (published complete-horizon CPLEX value of Wickert et al., empty for II7_19), status, t0,
newshift, newwkd. lisbon_check.csv: per instance, violations and change counts of their published repairs
under R (complete_hard = 0 when the complete-horizon repair satisfies R). They give supp/lisbon_context.tex
and .csv and the macros LisbonValued (67), LisbonSame (33), LisbonLower (34), LisbonPubFeasible (67).

## trace.csv (optional, anytime figure): one row per improving repair

family, instance, scenario, method, t (seconds), ub (cost of the repair found
at time t), lb (best bound at time t, optional). Methods used in the figure:
CG, CG-W, RC2, CPD, LNS, VND.

## bases.csv (optional, supplementary Table S1): one row per base instance of Family A

base, nurses, days, s0_objective (competition soft-constraint penalty of the published roster), s0_bound
(best bound proved by CP-SAT), s0_status (optimal or feasible), s0_time (seconds), validator_hard (number of
hard-constraint violations reported by the official INRC-II validator). Gives supp/bases.tex and the macros
BasesN, BasesProvedOptimal, BasesValidatorClean. Looked for in RESULTS and RESULTS/A.

## Timing run (--timing): every time of the paper

TIMING_DIR is the results folder of code\timing.py (144 stratified scenarios, seed 20261211, two processes of
eight threads pinned to the performance cores, nothing else running), with the same files and columns as above.
The report is then made twice and merged:

- the throughput campaign (--results) gives every status, cost, bound, count and share that does not depend on
  time;
- the timing run gives every time and every quantity computed from times: table columns whose header ends with
  "(s)", is "Ratio" or reads "N s (\%)", the "(s)" rows of tab_rq2, the time rows of supp_stats, and the macros
  whose value is a time or whose name starts with Cov, CertRatioRaw, SeqRatio, AblRatio, Slower, AnyFirst or
  AnyBest. Rows are matched by their leading label cells (two for tab_rq8, three for supp_stats); a case that the
  timing run does not contain shows "--".
- Each merged caption ends with a sentence saying that the times come from the timing run and on how many
  scenarios; the macro TimingScenarios gives that number.
- Figures: practice, scaling and anytime come from the timing run; mus_size from the throughput campaign; in
  profiles, panel (a) (time to proven optimum) comes from the timing run and panel (b) (cost) from the throughput
  campaign.
- supp_per_dataset loses its Time column (the timing run is too small for a median per dataset).
- supp/timing_check.tex (tab:supp-timing, Section S7 of the supplement) and timing_check.csv set the two runs
  side by side on the scenarios of the timing run, per method (CP-SAT copies of the literature models with suffix
  -CP and the unused CG-U and MIP-H-U left out): paired scenarios, median time in each run (time_opt for the exact
  methods, time_best for the heuristics, as in Table rq1), median per-scenario ratio timing / full, share of
  scenarios with the same status (optimal, repair, infeasible, none). Macros TimingCheckTau (Kendall's tau between
  the orderings by median time, methods with at least five paired scenarios), TimingCheckMethods,
  TimingCheckPairs, TimingCheckSameStatus, TimingCheckRatio.

Without --timing, the output is the same as before (all values from --results).

## Supplementary material

paper_ORHC/supplementary.tex inputs results/supp/bases.tex, results/tables/tab_rq1_{B,C,D}.tex,
results/tables/tab_practice_{b,d}.tex, results/supp/lisbon_context.tex, results/supp/supp_stats.tex and
results/supp/supp_per_dataset.tex (integrate.py copies the report outputs to results/). A missing file prints
a red note. Every longtable carries its caption and label on the first page only.

## Patch 17 (final campaign export)
- alternatives.csv and whynot.csv (one row per alternative, one row per query) are read next to expl.csv and turned into
  rows of expl (query alt3 and whynot, algorithm CG); a whynot row carries cost_alpha and status_alpha (optimal or feasible
  means the proposal has a finite cost, infeasible means the rules alone reject it).
- Curtois Instance24 (EXCLUDED_INSTANCES in make_report.py) is dropped from every file: it needs more memory than the machine has.
- tab_rq1 leaves out the scenarios proved infeasible on the hard rules alone (CG, CPD, MIP-H or MIP-S status infeasible) and says
  how many in the caption (macro HardInfeasibleExcluded<family>).
- tab_rq9 compares every variant on the scenarios where all variants were run.
- supp_per_dataset escapes underscores.

## Patch 18 (revision after a colleague's review, 2026-12-21)
- merge_tables matches continuation rows by filled-down key cells (fixes repeated CG times in tab_rq8).
- tab_rq1: Cost is the median with its interquartile range, Tgt the share of repairs that give up a staffing target,
  Gap the median gap (macros MedCost<tag><fam>, Tgt<tag><fam>). Practice tables: GRD is the "greedy heuristic", Gap median.
- tab_rq2: row "Cores not certified minimal within the conflict budget, CG (% of cores)" and "Scenarios whose cores are all
  certified MUSes" (AllCertified<fam>); the CG-raw "already minimal" row is gone (CG-raw never minimises).
- tab_rq8: severity labels, Tgt and median Cost; caption says that severities are drawn independently.
- tab_families: Family D says 23 of 24 instances, 276 of 288 scenarios.
- New: tab_stats.tex (label tab:stats) and tables/stats_clustered.csv: paired ratios or differences, bootstrap over scenarios
  and cluster bootstrap over base instances (5000 resamples), Wilcoxon on scenarios and on per-base medians, Holm,
  rank-biserial r. Macros StatRatio/StatCIlo/StatCIhi/StatN/StatBases{QOne..QFour}{A,All}, StatDiff{LNS,REOPT}A.
- New: tab_denominators.tex (tab:denominators), macros Den*. New: tab_rq8p.tex from results/revision/p2_paired.csv and
  tab_weights.tex from results/revision/weights.csv when present.

## Patch 19 (same limit for every method)
- A repair whose first arrival (time_first, else time_best) is after 61 s becomes status timeout; a proof (time_opt) after 61 s
  becomes feasible. Pipelines SEQ and MIP-SEQ (any solver suffix) are left as they are. Applied to the full campaign and
  to the timing run. Macros Late{Campaign,Timing}{All,Share,Max,CG,CPD,MIPH,MIPFAIR,REOPT,LNS}.

## Patch 20 (consistency checks of the revision, results/revision/)
- oracle_xval.csv (scenario, family, q_type, sat_status, cp_status, agree, sat_roster_ok, cp_roster_ok, ...): macros
  Xval{Scen,ScenA..D,Queries,Decided,Agree,Disagree,Undecided,Rosters,RostersOK}.
- checker_agreement.csv (method, status, valid, declared, recomputed, equal, ...): macros Checker{Runs,Declared,Equal,
  Unequal,NoDeclared,Invalid,InvalidMethods}.
- core_audit.csv (full run only; unsat, minimal, was_flagged_nonminimal, which = first / core_k / whynot_k, note):
  macros Core{Tested,Satisfiable,NotRebuilt,UndecTests,TagMUS,TagMUSMin,TagCORE,TagCORENonmin,TagCOREMin,TagCOREUndec,
  ScenD,MaxInstD} and Core{First,All,WhyNot}{Min,N}{A..D}.
- p2_paired.csv (base, kind, severity, level 1..3, status, cost, targets_missing, n_changes): tab_rq8p compares costs
  only (runs outside the timing run); demand levels 1 and 2 are the same disruption and appear once. Macros
  Paired{Pairs,Monotone,Scen,Bases}; decreasing cases are printed.
- weights.csv (scenario, family, scheme W0-W4, status, n_changes, n_forced, n_forced_W0, forced_kept (count), forced_undecided,
  W0_repair_optimal, same_targets, jaccard_changes, jaccard_forced, jaccard_control on W0 rows): tab_weights, one row per
  family and weighting; comparisons on scenarios optimal under both weightings, forced sets on those whose exact test is
  complete under both. Macros Weights{Scen,ScenA,ScenC,Runs,Incomplete,Exact,Ctrl} and Weights{WzeroOpt,Kept,JForced,
  JChanges,SameTargets}{WOne..WFour}[A|C]. A placeholder table is written while the file is missing.

## Patch 22 (construction of the model counted for every method, 22 December 2026)
- The clocks of the timing run did not all start at the same point: integer programs, heuristics, neighbourhood searches and
  pipelines include the construction of their model, CG and its variants, RC2, FM, LSU and the SAT-based explanation
  algorithms start once the SAT encoding is loaded, CPD, REOPT and the "-CP" copies once the CP-SAT model is built.
- revision/build_times.csv (code/revision_build.py, one row per scenario of the timing run, seconds, median of three
  repetitions, same machine with nothing else running): t_sat (SAT encoding, loaded), t_first (the same, the first check and
  its shrinking), t_cp (CP-SAT model), t_ip and t_ipo (integer programs of the repair and of the explanations), then the
  parts of the why-not answer read in the timing run (ip_whynot_reason and ip_whynot_total, cg_whynot_reason and
  cg_whynot_price). Looked for in RESULTS/revision when --timing is RESULTS/timing.
- make_report.py adds t_sat or t_cp to the times of the methods whose clock starts after the construction (columns time_*,
  q1_s to q3_s, traces, explanation times). The limit of 61 s stays on the clock of the method in both runs, and
  tab:supp-timing compares the two runs on that clock (columns *_clock). The why-not time of the pipeline is that of its
  reason, as for CG. tab_build.tex (tab:build) reports the construction times and the price of the proposal, macros
  Build{Sat,Cp,Ip}<fam>, BuildMax..., Price{Cg,Ip}<fam>.
- revision/seq_split.csv (exp/analysis/seq_split.py, one row per scenario of the full campaign): time of the repair, of the
  explanation and of the forced test inside the sequential pipeline SEQ. tab_horizon.tex (tab:horizon) uses it with runs.csv
  to report, by length of the horizon of Family D, the share of scenarios without a repair and with a first explanation,
  macros Horizon*.
- tab_practice, its figure and the numbers of the article on the waiting times leave out the scenarios whose hard rules
  alone cannot be satisfied, as tab_rq1 does. UnrestorableShareA refers to the same scenarios.
- IP-W: the horizon strategy is chosen on the full campaign and kept for the timing run. A restricted horizon proves
  optimality on the days it frees only, so its Opt. cell shows n/a.
- supp_stats.tex is a longtable with readable differences. Rows of failed tasks (method starting with ERROR) are dropped.
