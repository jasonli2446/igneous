#!/bin/bash
# The web app's development server (what make web runs) on port 3027, talking to the API on 8027.
ROOT=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
: "${SCRATCH:?set SCRATCH to a folder for logs and the key file}"
cd $ROOT/web
export NEXT_PUBLIC_API_URL=http://localhost:8027
exec npm run dev -- -p 3027
