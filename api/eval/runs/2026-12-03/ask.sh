#!/bin/bash
# Criterion 4: Ask on the six Enron mailboxes (a copy of igneous_eval_poster rebuilt at main), three configs, the model on.
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
: "${SCRATCH:?set SCRATCH to a folder for logs}"
set -euo pipefail
P=$SCRATCH
E=$P/eval
DB=igneous_eval_poster_eval
cd $ROOT/api
export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/$DB
export IGNEOUS_LLM_ENABLED=true IGNEOUS_LLM_SOURCES=email
export IGNEOUS_MODEL_CACHE_DIR=$ROOT/data/models
unset AWS_BEARER_TOKEN_BEDROCK
# The model key: ANTHROPIC_API_KEY in this shell, or the one `igneous connect claude-api` saved.
cache() { PGPASSWORD=igneous psql -h localhost -U igneous -d $DB -Atc "SELECT count(*) FROM llm_cache WHERE cache_key LIKE 'constraints:%'"; }
echo "commit $(git -C $ROOT rev-parse --short HEAD), $(git -C $ROOT status --porcelain | wc -l) uncommitted paths"
echo "question-filter readings cached before: $(cache)"
date -u +"start %F %H:%M:%S"; uptime
uv run --offline python eval/run_eval.py --configs full,graph,baseline
date -u +"end %F %H:%M:%S"; uptime
echo "question-filter readings cached after: $(cache)"
