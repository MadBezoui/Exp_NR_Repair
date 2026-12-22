#!/bin/bash
# Family D (Curtois-Qu, 24 instances x k{1,2,3} x L{1,3,5,7} x 1 seed = 288 scenarios), after chain.sh.
cd "$(dirname "$0")/.."
LOG=results/logs/chain.log
DRIVE="results/export"
while ! grep -q "chain done" $LOG 2>/dev/null; do sleep 60; done
echo "$(date +%H:%M:%S) D start" >> $LOG
POOL_SAT=6 POOL_CP=2 PARTS_SAT=sat,exp PARTS_CP=cp,add python code/campaign.py curtois 60 1 >> $LOG 2>&1
python code/export.py >> $LOG 2>&1
python -W ignore code/analysis.py > /dev/null 2>> $LOG
python code/nrrepair.py >> $LOG 2>&1
for f in results/*.csv results/summary.md; do cp "$f" "$DRIVE/"; done
cp -r results/figures results/tables results/NR-Repair "$DRIVE/"
(cd results && tar czf "$DRIVE/raw_D.tgz" raw)
echo "$(date +%H:%M:%S) drive synced after D; chain2 done" >> $LOG
