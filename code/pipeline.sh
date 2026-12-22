#!/bin/bash
# Unattended pipeline for everything left after family A (replaces chain.sh, chain2.sh, mip_second_pass.sh).
# Idempotent: each stage writes results/logs/stages/<name>.done and is skipped on a relaunch; campaigns skip done parts.
# Every campaign runs twice (2nd run = one retry of the parts that failed, with fewer processes to spare memory);
# parts still missing are listed in results/logs/failed_parts.txt and skipped, so the pipeline never stops.
cd "$(dirname "$0")/.."
LOG=${PIPE_LOG:-results/logs/pipeline.log}
DRIVE="${PIPE_DRIVE:-results/export}"
ST=${PIPE_ST:-results/logs/stages}
mkdir -p "$ST"
say() { echo "$(date '+%m-%d %H:%M:%S') $*" >> "$LOG"; }
isdone() { [ -f "$ST/$1.done" ]; }
mark() { touch "$ST/$1.done"; say "stage $1 done"; }
# camp STAGE MODE SEEDS POOL_SAT POOL_CP PARTS_SAT PARTS_CP
camp() {
  say "$1: $2 pass 1"
  POOL_SAT=$4 POOL_CP=$5 PARTS_SAT=$6 PARTS_CP=$7 python code/campaign.py $2 60 $3 >> "$LOG" 2>&1
  say "$1: $2 retry pass"
  POOL_SAT=$(( ($4 + 2) / 3 )) POOL_CP=1 PARTS_SAT=$6 PARTS_CP=$7 python code/campaign.py $2 60 $3 >> "$LOG" 2>&1
  python code/failed_parts.py $1 $2 $3 "$(echo $6,$7 | sed 's/^,//;s/,$//')" >> "$LOG" 2>&1
}
sync_drive() {
  python code/export.py >> "$LOG" 2>&1
  python -W ignore code/analysis.py > /dev/null 2>> "$LOG"
  mkdir -p "$DRIVE"
  for f in results/*.csv results/summary.md; do cp "$f" "$DRIVE/"; done
  cp -r results/figures results/tables "$DRIVE/"
  [ -d results/NR-Repair ] && cp -r results/NR-Repair "$DRIVE/"
  (cd results && tar czf "$DRIVE/raw_$1.tgz" raw)
  say "drive synced after $1"
}
say "pipeline (re)start"

if ! isdone S1_BC_mip; then          # B/C (all parts) and the comparison without CP, side by side
  camp S1_BC ext 3 4 2 sat,exp cp,add,lit &
  camp S1_mip mipall 1 3 1 mip "" &
  wait
  sync_drive BC
  mark S1_BC_mip
fi
if ! isdone S2_mip1thread; then      # one-thread HiGHS rerun of the 71 mip parts started before the fix
  python code/mip_rerun.py 8 >> "$LOG" 2>&1
  python code/failed_parts.py S2_mip1thread mipall 1 mip >> "$LOG" 2>&1
  mark S2_mip1thread
fi
if ! isdone S3_Aadd; then            # addenda + literature on A
  camp S3_Aadd add 3 1 3 "" add,lit
  sync_drive Aadd
  mark S3_Aadd
fi
if ! isdone S4_P2; then
  camp S4_P2 disrupt 1 12 2 sat,exp cp,add
  sync_drive P2
  mark S4_P2
fi
if ! isdone S5_D; then
  camp S5_D curtois 1 6 2 sat,exp cp,add
  python code/nrrepair.py >> "$LOG" 2>&1
  sync_drive D
  mark S5_D
fi
if ! isdone S6_timing; then          # dedicated timing run: nothing else may run (timing.py checks it)
  for i in $(seq 1 60); do
    python code/timing.py run 2 pcores >> "$LOG" 2>&1 && break
    say "timing refused or failed (try $i), waiting 5 min"; sleep ${PIPE_WAIT:-300}
  done
  mark S6_timing
fi
if ! isdone S7_final; then
  RESULTS_DIR=results/timing python code/export.py >> "$LOG" 2>&1
  mkdir -p "$DRIVE/timing"
  for f in results/timing/*.csv results/timing/summary.md; do [ -f "$f" ] && cp "$f" "$DRIVE/timing/"; done
  [ -d results/timing/figures ] && cp -r results/timing/figures "$DRIVE/timing/"
  [ -d results/timing/tables ] && cp -r results/timing/tables "$DRIVE/timing/"
  cp results/logs/failed_parts.txt "$DRIVE/" 2>/dev/null
  sync_drive final
  mark S7_final
  say "PIPELINE DONE"
fi
