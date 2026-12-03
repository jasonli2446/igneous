#!/bin/bash
# Blind A/B grading of the 2026-12-03 Ask answers (full against baseline, full against graph), through the Claude API.
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
: "${SCRATCH:?set SCRATCH to a folder for logs}"
set -euo pipefail
P=$SCRATCH
cd $ROOT/api
export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_eval_poster_eval
export IGNEOUS_LLM_ENABLED=true IGNEOUS_LLM_SOURCES=email
export IGNEOUS_MODEL_CACHE_DIR=$ROOT/data/models
unset AWS_BEARER_TOKEN_BEDROCK
# The model key: ANTHROPIC_API_KEY in this shell, or the one `igneous connect claude-api` saved.
echo "commit $(git -C $ROOT rev-parse --short HEAD), $(git -C $ROOT status --porcelain | wc -l) uncommitted paths"
date -u +"start %F %H:%M:%S"
uv run --offline python eval/grade_ab.py eval/results/2026-12-03-answers.jsonl
date -u +"end %F %H:%M:%S"
