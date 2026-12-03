#!/bin/bash
# The API on port 8027 for the explorer measurements, on the database named by $1, the model off.
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
: "${SCRATCH:?set SCRATCH to a folder for logs and the key file}"
cd $ROOT/api
export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/$1
export IGNEOUS_WEB_URL=http://localhost:3027 IGNEOUS_LLM_ENABLED=false IGNEOUS_MODEL_CACHE_DIR=$ROOT/data/models
[ "$1" = igneous_persona_poster_eval ] && export IGNEOUS_TIMEZONE=America/New_York
exec uv run --offline uvicorn igneous.main:app --reload --port 8027
