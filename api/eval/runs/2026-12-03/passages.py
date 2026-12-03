"""The passages Ask would show the model for every gold question in every config, in order (no model call: question
filters come from the rules and the readings the cheap model gave before, cached). Compare two commits' dumps.

    cd $ROOT/api && IGNEOUS_DATABASE_URL=... IGNEOUS_LLM_SOURCES=email uv run python <this> OUT.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path("eval").resolve()))
import gold
import run_eval

from igneous.db import SessionLocal
from igneous.rag import qa

out = {}
with SessionLocal() as s, run_eval.no_model_calls():
    for name, config in run_eval.CONFIGS.items():
        with run_eval.reranker(config["reranker"]):
            for q in gold.load():
                ev = qa.gather(s, q["question"], use_graph=config["use_graph"], mode=config["mode"])
                out[f"{name}:{q['id']}"] = [p["chunk_id"] for p in ev.passages]
Path(sys.argv[1]).write_text(json.dumps(out, indent=1, sort_keys=True))
print(f"{len(out)} question-configs, {sum(map(len, out.values()))} passages -> {sys.argv[1]}")
