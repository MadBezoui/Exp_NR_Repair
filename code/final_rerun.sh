#!/bin/bash
# Waits for the end of pipeline.sh (S7_final), then code/final_rerun.py (6 h limit), then an updated export to Drive.
cd "$(dirname "$0")/.."
LOG=results/logs/pipeline.log; ST=results/logs/stages; DRIVE="results/export"
say() { echo "$(date '+%m-%d %H:%M:%S') final_rerun: $*" >> "$LOG"; }
say "waiting for S7_final"
while [ ! -f "$ST/S7_final.done" ]; do sleep 60; done
if ! python code/final_rerun.py gate >> "$LOG" 2>&1; then say "timing incomplete, rerun NOT started"; touch "$ST/S8_blocked.done"; exit 1; fi
say "start"
python code/final_rerun.py run >> "$LOG" 2>&1
if tail -n 5 "$LOG" | grep -q "final rerun: [1-9]"; then
  python code/export.py >> "$LOG" 2>&1
  python -W ignore code/analysis.py > /dev/null 2>> "$LOG"
  for f in results/*.csv results/summary.md; do cp "$f" "$DRIVE/"; done
  cp -r results/figures results/tables "$DRIVE/"
  (cd results && tar czf "$DRIVE/raw_final_rerun.tgz" raw)
  say "drive updated"
fi
cp results/logs/failed_parts.txt "$DRIVE/"
touch "$ST/S8_final_rerun.done"; say "done"
