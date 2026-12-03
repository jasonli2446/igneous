#!/bin/bash
# #170: how long a rebuild of the derived graph takes on the 120k-email scale copy, model off.
# Run 0 is the first rebuild after the copy: resolve scores again (its links are of an older scoring version). Then
# three full rebuilds, each after marking source records changed (dirty.mark_rebuild, as a sync that deletes records
# does), so the gated stage, resolve, scores again and every derived stage does all of its work; then three no-op
# rebuilds, nothing new. Each starts once the 1-minute load average is under 1.5 (after 15 minutes, anyway).
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
: "${SCRATCH:?set SCRATCH to a folder for logs and the key file}"
set -uo pipefail
P=$SCRATCH
DB=igneous_scale_eval
cd $ROOT/api
export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/$DB
export IGNEOUS_LLM_ENABLED=false IGNEOUS_MODEL_CACHE_DIR=$ROOT/data/models

waitload() {
  local waited=0
  while awk '{exit !($1 >= 1.5)}' /proc/loadavg && [ $waited -lt 900 ]; do sleep 15; waited=$((waited + 15)); done
  awk '{exit !($1 >= 1.5)}' /proc/loadavg && echo "   (load never fell under 1.5 in 15 min: started anyway)"
  echo "   waited ${waited} s for the load"
}
one() {
  waitload
  echo "== $1 at $(date -u +%H:%M:%S), load before $(cut -d' ' -f1-3 /proc/loadavg)"
  local s e
  s=$(date +%s.%N)
  uv run --offline igneous pipeline 2>&1 | grep -v UV_NATIVE | grep -E "^[a-z_]+ +" | cut -c1-160
  e=$(date +%s.%N)
  echo "   wall $(python3 -c "print(round($e - $s, 1))") s, load after $(cut -d' ' -f1-3 /proc/loadavg)"
}
mark() {
  uv run --offline python -c "
from igneous.db import SessionLocal
from igneous.graph import dirty
with SessionLocal() as s:
    dirty.mark_rebuild(s)
    s.commit()" 2>&1 | grep -v UV_NATIVE
}

echo "commit $(git -C $ROOT rev-parse --short HEAD), database $DB, $(nproc) CPUs, $(date -u +%F)"
one "run 0: first rebuild after the copy (full)"
for i in 1 2 3; do mark; one "full $i"; done
for i in 1 2 3; do one "no-op $i"; done
date -u +"end %H:%M:%S"
