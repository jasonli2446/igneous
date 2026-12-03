#!/usr/bin/env bash
# Everything the poster draws, rebuilt from a checkout of Igneous: a fresh synthetic persona, the figures' data, the
# persona scored against its answer key, and the prompts a hosted model would get about the Lisbon trip. No model
# call is made. Postgres must be running with the igneous user (README).
#
#   src/make_data.sh <path to an Igneous checkout> [database name] [--seeds]
#
# Writes inputs/data.json, inputs/eval.txt, inputs/prompts/*.txt and inputs/commit.txt next to this script's folder. With
# --seeds it also builds Mira from seeds 7 and 1234 (the same life with other times and everyday noise), scores each
# against the default seed's answer key, and writes inputs/seeds.json: about three more minutes on 4 idle cores.
set -euo pipefail
REPO=$(cd "$1" && pwd)
DB=${2:-igneous_persona_poster}
HERE=$(cd "$(dirname "$0")/.." && pwd)
URL=postgresql+psycopg://igneous:igneous@localhost:5432/$DB
mkdir -p "$HERE/inputs/prompts"

git -C "$REPO" rev-parse HEAD > "$HERE/inputs/commit.txt"
make -C "$REPO" persona CLEAN=1 PERSONA_URL="$URL"

cd "$REPO/api"
export IGNEOUS_DATABASE_URL=$URL IGNEOUS_TIMEZONE=America/New_York
uv run python "$HERE/src/extract.py" "$HERE/inputs" > /dev/null
uv run python eval/persona_eval.py > "$HERE/inputs/eval.txt"
for opt in "email" "email,takeout_chat,gcal,fs,ai_chats,takeout_tasks" ""; do
  name=${opt:-none}
  uv run python "$HERE/src/lisbon_prompt.py" "$opt" > "$HERE/inputs/prompts/${name//,/+}.txt"
done
if [ "${3:-}" = "--seeds" ]; then
  for seed in 7 1234; do
    export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/${DB}_seed$seed
    uv run igneous persona generate ../data/persona --seed $seed > /dev/null
    uv run igneous persona database --clean > /dev/null
    uv run igneous sync persona > /dev/null
    uv run igneous pipeline > /dev/null
    uv run python eval/persona_eval.py > "$HERE/inputs/eval-seed$seed.txt"
  done
  uv run igneous persona generate ../data/persona > /dev/null      # the default seed's export back in place
  python3 - "$HERE" <<'PY'
import json, re, sys
from pathlib import Path
data = Path(sys.argv[1]) / "inputs"
out = []
for seed in (7, 1234):
    text = (data / f"eval-seed{seed}.txt").read_text()
    threads = json.loads(re.search(r"^threads (.*)$", text, re.M)[1])
    m = re.search(r"clusters +present .*?precision ([\d.]+) recall ([\d.]+).*?tp (\d+) fp (\d+) fn (\d+)", text)
    out.append({"seed": seed, "threads": threads, "ids": {"p": float(m[1]), "r": float(m[2]), "tp": int(m[3]),
                                                         "fp": int(m[4]), "fn": int(m[5])}})
(data / "seeds.json").write_text(json.dumps(out, indent=1) + "\n")
PY
fi
echo "data from $(cat "$HERE/inputs/commit.txt") in $DB"
