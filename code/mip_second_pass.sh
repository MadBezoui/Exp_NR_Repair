#!/bin/bash
# after the first mipall pass: rerun the mip parts that failed (38 Lisbon parts at 00:37 during an edit of explain.py)
cd "$(dirname "$0")/.."
while ! grep -q "campaign done mipall" results/logs/mipall.out 2>/dev/null; do sleep 120; done
echo "mipall second pass $(date)" >> results/logs/campaign.log
POOL_SAT=3 POOL_CP=1 PARTS_SAT=mip PARTS_CP= python code/campaign.py mipall 60 1 > results/logs/mipall2.out 2>&1
