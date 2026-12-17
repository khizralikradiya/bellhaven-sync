#!/bin/bash
# Daily job: scrape the Bellhaven site and refresh the review queue.
# It never writes to the CRM. Changes land only when a reviewer approves them in the app.
set -euo pipefail

cd "$(dirname "$0")/.."              # project folder, wherever it lives
mkdir -p logs
LOG="logs/pipeline_$(date +%Y-%m-%d).log"

# A lock stops two runs from overlapping (for example a slow run and a manual one).
# If the run holding the lock died (for example kill -9), its process is gone, so clear the stale lock.
LOCK="/tmp/bellhaven_pipeline.lock"
if [ -d "$LOCK" ] && ! kill -0 "$(cat "$LOCK/pid" 2>/dev/null)" 2>/dev/null; then
  echo "$(date '+%F %T') Clearing stale lock from a run that died." >> "$LOG"
  rm -rf "$LOCK"
fi
if ! mkdir "$LOCK" 2>/dev/null; then
  echo "$(date '+%F %T') Another run is in progress, skipping." >> "$LOG"
  exit 0
fi
echo $$ > "$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT

echo "$(date '+%F %T') Starting daily run" >> "$LOG"
.venv/bin/python run_pipeline.py >> "$LOG" 2>&1
echo "$(date '+%F %T') Finished" >> "$LOG"
