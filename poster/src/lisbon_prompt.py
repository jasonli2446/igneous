"""The exact prompt the threads stage's judge would send about the Lisbon thread, with the given sources opted in.
No model is called. Run from the repo's api/ folder with IGNEOUS_DATABASE_URL set:

    uv run python lisbon_prompt.py email          # only mail opted in
    uv run python lisbon_prompt.py ""             # nothing opted in: no prompt at all
"""
import sys

from sqlalchemy import text

from igneous.config import settings
from igneous.db import SessionLocal
from igneous.graph import threads

settings.llm_sources = sys.argv[1]
settings.local_sources_model_enabled = True
with SessionLocal() as s:
    key = s.execute(text("""SELECT key FROM nodes WHERE type = 'Project' AND props->>'derived' = 'threads'
                            AND props->'terms' ? 'Lisbon' ORDER BY id LIMIT 1""")).scalar_one()
    items = threads._items(s)
    rows = [r for r in threads._rows(s) if r.key == key]
    found = threads.registered(rows, items)
    candidate = threads._candidate_from(rows[0], list(found[rows[0].key].values()))
    question = threads._question(candidate)
    print(question["prompt"] if question else "(no prompt: nothing the model may read)")
