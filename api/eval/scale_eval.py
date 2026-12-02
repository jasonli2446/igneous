"""How much a built graph holds, how big its database is, and how long the API takes to answer on it: the scale
test's measurements (eval/README.md, "Scale").

    IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_scale \
      uv run python eval/scale_eval.py

It only reads, and calls no model. Each route runs through the app in this process (FastAPI's TestClient, no server)
once per input, after warm-up requests that load the embedding model and the caches every reader shares; the
explorer's view, which a reader keeps per graph version, is timed on its first call for each centre. The inputs come
from the database, so any build can be measured: the ten people (identity heads, no automated senders) with the most
mail, the five largest conversations, pairs of consecutive people, each person's last name for /graph/find, and the
gold questions (questions.jsonl) for /search in each mode. Ask's evidence is timed by run_eval.py --no-qa.

Writes results/<date>-scale-<database>.json, or --out.
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import time
from datetime import date
from itertools import pairwise
from pathlib import Path

import gold
from fastapi.testclient import TestClient
from sqlalchemy import text

from igneous.config import settings
from igneous.db import SessionLocal, engine
from igneous.graph.visibility import shown

HERE = Path(__file__).parent
MODES = ("hybrid", "lexical", "dense")


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(p * (len(xs) - 1)))] if xs else 0.0


def inputs(s) -> dict:
    """What to ask about: the people with the most mail and the largest conversations, by id."""
    people = s.execute(text(f"""
        WITH mail AS (SELECT src AS p FROM edges WHERE type = 'SENT' UNION ALL
                      SELECT dst FROM edges WHERE type = 'RECEIVED'),
        heads AS (SELECT COALESCE(c.canonical_id, mail.p) AS id, count(*) AS n FROM mail
                  LEFT JOIN canonical c ON c.node_id = mail.p GROUP BY 1)
        SELECT h.id, n.name, n.key FROM heads h JOIN nodes n ON n.id = h.id AND n.type = 'Person' AND {shown('n')}
        ORDER BY h.n DESC, h.id LIMIT 11
    """)).all()
    threads = s.execute(text("""
        SELECT dst FROM edges WHERE type = 'IN_THREAD' GROUP BY dst ORDER BY count(*) DESC, dst LIMIT 5
    """)).scalars().all()

    def last_name(name: str, key: str) -> str:
        words = re.findall(r"[A-Za-z][A-Za-z'-]+", name if "@" not in name else key.split("@")[0])
        return words[-1] if words else key

    # The eleventh person warms the readers up, so no measured centre is already in a cache.
    return {"people": [p.id for p in people[:10]], "spare": people[10].id if len(people) > 10 else None,
            "names": [last_name(p.name, p.key) for p in people[:10]], "threads": list(threads)}


def corpus(s) -> dict:
    """What the database holds, and how big it is on disk."""
    tables = s.execute(text("""
        SELECT c.relname, pg_total_relation_size(c.oid) FROM pg_class c JOIN pg_namespace ns ON ns.oid = c.relnamespace
        WHERE ns.nspname = 'public' AND c.relkind = 'r' ORDER BY 2 DESC LIMIT 8
    """)).all()
    chunks = s.execute(text("SELECT count(*) AS chunks, count(embedding) AS embedded FROM chunks")).one()
    return {
        "source_items": dict(s.execute(text("SELECT source, count(*) FROM source_items GROUP BY 1 ORDER BY 1")).all()),
        "nodes": dict(s.execute(text("SELECT type, count(*) FROM nodes GROUP BY 1 ORDER BY 2 DESC")).all()),
        "edges": s.execute(text("SELECT count(*) FROM edges")).scalar(),
        "chunks": chunks.chunks, "embedded": chunks.embedded,
        "database_mb": round(s.execute(text("SELECT pg_database_size(current_database())")).scalar() / 2**20),
        "largest_tables_mb": {name: round(size / 2**20) for name, size in tables},
    }


def measure(client: TestClient, calls: list[tuple[str, dict]]) -> dict:
    """p50 / p95 / max seconds of each call (path, params), once each."""
    seconds = []
    for path, params in calls:
        t = time.perf_counter()
        r = client.get(path, params=params)
        seconds.append(time.perf_counter() - t)
        if r.status_code != 200:
            raise RuntimeError(f"{path} {params}: {r.status_code} {r.text[:200]}")
    return {"n": len(seconds), "p50_s": round(statistics.median(seconds), 3), "p95_s": round(pct(seconds, 0.95), 3),
            "max_s": round(max(seconds), 3)}


def main(out: Path | None) -> None:
    settings.llm_enabled = False  # a question's filters are read by rules only: no model call
    from igneous.main import app

    questions = [q["question"] for q in gold.load()]
    load_before = os.getloadavg()
    with SessionLocal() as s:
        report = {"date": date.today().isoformat(), "database": engine.url.database, "corpus": corpus(s)}
        pick = inputs(s)
    people, threads = pick["people"], pick["threads"]
    pairs = list(pairwise(people))
    routes = {
        **{f"/search {mode}": [("/search", {"q": q, "mode": mode, "k": 10}) for q in questions] for mode in MODES},
        "/graph/find": [("/graph/find", {"q": name}) for name in pick["names"]],
        "/graph/view": [("/graph/view", {"seed": p}) for p in people],
        "/graph/expand": [("/graph/expand", {"seed": a, "node": b, "visible": [a]}) for a, b in pairs],
        "/graph/explain": [("/graph/explain", {"a": a, "b": b}) for a, b in pairs],
        "/graph/node/{id}": [(f"/graph/node/{n}", {}) for n in people + threads],
        "/graph/node/{id}/sources": [(f"/graph/node/{n}/sources", {}) for n in people + threads],
        "/timeline (one node)": [("/timeline", {"a": n}) for n in people + threads],
        "/timeline (a pair)": [("/timeline", {"a": a, "b": b}) for a, b in pairs],
    }
    with TestClient(app, base_url="http://localhost") as client:
        for mode in MODES:  # loads the embedding model
            client.get("/search", params={"q": "warm-up", "mode": mode})
        if pick["spare"]:
            client.get("/graph/view", params={"seed": pick["spare"]})  # the caches every explorer reader shares
        report["latency"] = {}
        for name, calls in routes.items():
            report["latency"][name] = measure(client, calls)
            print(f"{name:26s} {json.dumps(report['latency'][name])}", flush=True)
    report["machine"] = {"cpus": os.cpu_count(), "load_before": [round(x, 2) for x in load_before],
                         "load_after": [round(x, 2) for x in os.getloadavg()]}
    report["commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True,
                                      text=True).stdout.strip() or None
    out = out or HERE / "results" / f"{report['date']}-scale-{report['database']}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["corpus"], indent=2))
    print(f"-> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, help="where to write the results (default results/<date>-scale-<db>.json)")
    main(ap.parse_args().out)
