#!/bin/bash
# Runs after campaign A: resume A (crashed parts), families B/C, addenda+literature on A seed 0, P2 disruptions.
# After each stage: export, analysis, copy of results/ (without raw/) to Google Drive.
cd "$(dirname "$0")/.."
LOG=results/logs/chain.log
DRIVE="results/export"
stage() { echo "$(date +%H:%M:%S) $*" >> $LOG; }
sync_drive() {
  python code/export.py >> $LOG 2>&1
  python -W ignore code/analysis.py > /dev/null 2>> $LOG
  mkdir -p "$DRIVE"
  for f in results/*.csv results/summary.md; do cp "$f" "$DRIVE/"; done
  cp -r results/figures results/tables "$DRIVE/"
  (cd results && tar czf "$DRIVE/raw_$1.tgz" raw)
  stage "drive synced after $1"
}
while ! grep -q "campaign done full" results/logs/full.out 2>/dev/null; do sleep 60; done
stage "A finished"
POOL_SAT=12 POOL_CP=3 python code/campaign.py full 60 3 >> $LOG 2>&1
sync_drive A
stage "B/C start"
POOL_SAT=10 POOL_CP=3 PARTS_SAT=sat,exp PARTS_CP=cp,add,lit python code/campaign.py ext 60 >> $LOG 2>&1
sync_drive BC
stage "A addenda+lit start"
POOL_SAT=1 POOL_CP=3 PARTS_SAT= PARTS_CP=add,lit python code/campaign.py add 60 >> $LOG 2>&1
sync_drive Aadd
stage "P2 start"
POOL_SAT=12 POOL_CP=3 PARTS_SAT=sat,exp PARTS_CP=cp,add python code/campaign.py disrupt 60 >> $LOG 2>&1
sync_drive P2
stage "chain done"
