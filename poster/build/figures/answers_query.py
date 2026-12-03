"""Read-only data for the `answers` figure, part (a): one hard multi-hop Enron question traced through Ask's evidence
path with Igneous's own functions, exactly as `qa.gather` runs them, on igneous_eval_poster (six mailboxes).

Run from the api directory (it needs Igneous and its local models; no hosted model is called):

    cd <the repo>/api && uv run --offline python <the poster>/build/figures/answers_query.py

It writes ../data/answers_query.json, which answers.py (run with the poster venv) reads. Every session is read-only
(`read_only_session`, plus PGOPTIONS default_transaction_read_only=on set below), and the script asserts it.
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

DB = "igneous_eval_poster"
os.environ["IGNEOUS_DATABASE_URL"] = f"postgresql+psycopg://igneous:igneous@localhost:5432/{DB}"
os.environ["IGNEOUS_LLM_SOURCES"] = "email"     # Ask reads only opted-in sources; the eval opts in email
os.environ["IGNEOUS_LLM_ENABLED"] = "false"     # no hosted model call anywhere
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from paths import API, REPO  # noqa: E402

sys.path.insert(0, str(API / "eval"))

from dataclasses import replace  # noqa: E402

from sqlalchemy import text  # noqa: E402

import gold  # noqa: E402
from igneous import llm  # noqa: E402
from igneous.config import settings  # noqa: E402
from igneous.db import read_only_session  # noqa: E402
from igneous.rag import qa  # noqa: E402
from igneous.rag.constraints import apply  # noqa: E402
from igneous.rag.rerank import rerank  # noqa: E402
from igneous.rag.search import Filters, hybrid  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "answers_query.json"
PICK = "q082"  # chosen among the five hard questions: see `hard` in the output for the comparison
settings.llm_enabled = False


def lexemes(s, t: str) -> set[str]:
    """The words Postgres's english full-text configuration (the keyword search's own) makes of `t`."""
    return set(s.execute(text("SELECT unnest(tsvector_to_array(to_tsvector('english', :t)))"), {"t": t}).scalars())


def token_lexemes(s, tokens: list[str]) -> list[list[str]]:
    rows = s.execute(text("""
        SELECT i, coalesce(tsvector_to_array(to_tsvector('english', t)), '{}') FROM unnest(CAST(:t AS text[]))
        WITH ORDINALITY AS u(t, i) ORDER BY i"""), {"t": tokens}).all()
    return [list(r[1]) for r in rows]


def passage(s, item_ids: set[int]) -> dict:
    """The record's indexed passage: chunk ord 0, what search ranks and what the model is shown."""
    r = s.execute(text("""
        SELECT c.id AS chunk_id, c.node_id, c.source_item_id, c.text, si.external_id, si.title, si.occurred_at,
               si.raw_meta->'from' AS sender, si.raw_meta->'to' AS recipients,
               (SELECT count(*) FROM chunks c2 WHERE c2.source_item_id = c.source_item_id) AS chunks
        FROM chunks c JOIN source_items si ON si.id = c.source_item_id
        WHERE c.source_item_id = ANY(:i) AND c.ord = 0 ORDER BY c.id LIMIT 1"""), {"i": sorted(item_ids)}).mappings().one()
    return {**r, "occurred_at": r["occurred_at"].isoformat()}


def where(lst: list[dict], ids: set[int]) -> list[int]:
    """1-based ranks of the passages from these records in a ranked list."""
    return [i + 1 for i, h in enumerate(lst) if h["source_item_id"] in ids]


def trace(s, q: dict) -> dict:
    """Ask's evidence path for one question, step by step, as qa.gather runs it (use_graph=True, mode hybrid)."""
    G, B = gold.resolve(s, q["gold"])[0], gold.resolve(s, q["bridge"])[0]
    f = apply(s, q["question"], None)                                   # the question's own filters (rules only)
    f = f if f.sources else replace(f, sources=tuple(sorted(llm.allowed_sources())))
    hits = hybrid(s, q["question"], f, k=max(settings.reranker_pool_size, qa.CONTEXT_CHUNKS), mode="hybrid")
    fused = hybrid(s, q["question"], f, k=100, mode="hybrid")        # the same fusion, uncut (<= 50 + 50 ids)
    dense = hybrid(s, q["question"], f, k=50, mode="dense")
    lexical = hybrid(s, q["question"], f, k=50, mode="lexical")
    neighbours = qa.expand(s, hits, f=f)
    pool = qa._pool(hits, neighbours, settings.reranker_pool_size)
    shown = rerank(q["question"], pool, qa.CONTEXT_CHUNKS)
    shown_without = rerank(q["question"], qa._pool(hits, [], settings.reranker_pool_size), qa.CONTEXT_CHUNKS)
    assert shown is not None and shown_without is not None, "the cross-encoder must run, as in the shipped pipeline"
    b_as = [{"relation": n["relation"], "via_hit_rank": where(hits, {h["source_item_id"] for h in hits
                                                                      if h["chunk_id"] == n["via_chunk_id"]})}
            for n in neighbours if n["source_item_id"] in G]
    return {
        "filters": str(f), "hits_returned": len(hits),
        "A_search_rank": where(fused, B), "B_search_rank": where(fused, G), "fused_list_length": len(fused),
        "A_dense_rank_top50": where(dense, B), "B_dense_rank_top50": where(dense, G),
        "A_keyword_rank_top50": where(lexical, B), "B_keyword_rank_top50": where(lexical, G),
        "A_in_16_hits": where(hits, B), "B_in_16_hits": where(hits, G),
        "B_reached_as": b_as, "pool_size": len(pool),
        "A_rank_in_8_shown": where(shown, B), "B_rank_in_8_shown": where(shown, G),
        "shown_8": [{"relation": p.get("relation") or "search hit", "source_item_id": p["source_item_id"]}
                    for p in shown],
        "B_rank_in_8_shown_without_neighbours": where(shown_without, G),
    }


def rings(s, a: dict) -> dict:
    """Every neighbour graph expansion could reach from A (A as the only hit, no per-hit cap), by relation, each
    passage once at its closest relation: what expansion chooses its 2 from, nearest relation then nearest time."""
    hit = {"chunk_id": a["chunk_id"], "node_id": a["node_id"], "source_item_id": a["source_item_id"],
           "score": 1.0, "matched": ["dense"]}
    nb = qa.expand(s, [hit], per_hit=10**6, f=Filters(sources=("email",)))
    out = {"reply": [], "thread": [], "correspondents": []}
    for n in nb:
        out[n["relation"]].append({"source_item_id": n["source_item_id"], "title": n["title"],
                                   "occurred_at": n["occurred_at"].isoformat()})
    kept = qa.expand(s, [hit], f=Filters(sources=("email",)))  # the shipped cap: 2 per hit
    return {"by_relation": out, "counts": {k: len(v) for k, v in out.items()},
            "kept_by_expansion": [{"relation": n["relation"], "source_item_id": n["source_item_id"]} for n in kept]}


def main() -> None:
    questions = {q["id"]: q for q in gold.load()}
    hard = [q for q in questions.values() if q["kind"] == "multihop-hard"]
    with read_only_session() as s:
        assert s.execute(text("SELECT current_setting('transaction_read_only')")).scalar() == "on"
        commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                                capture_output=True, text=True, check=True).stdout.strip()
        comparison = {}
        for q in hard:
            G, B = gold.resolve(s, q["gold"])[0], gold.resolve(s, q["bridge"])[0]
            a, b = passage(s, B), passage(s, G)
            ql = lexemes(s, q["question"])
            comparison[q["id"]] = {
                "question_words": len(ql),
                "A_shares": sorted(ql & lexemes(s, a["text"])), "B_shares": sorted(ql & lexemes(s, b["text"])),
                "answer_quote_shares": sorted(ql & lexemes(s, q["answer_quote"])),
                "question_word_count": len(q["question"].split()), "answer_quote_word_count": len(q["answer_quote"].split()),
                **{k: v for k, v in trace(s, q).items() if k in ("A_search_rank", "B_search_rank", "B_reached_as",
                                                                  "B_rank_in_8_shown")},
            }

        q = questions[PICK]
        G, B = gold.resolve(s, q["gold"])[0], gold.resolve(s, q["bridge"])[0]
        a, b = passage(s, B), passage(s, G)
        ql = lexemes(s, q["question"])
        edge = s.execute(text("""SELECT src, dst, extractor, confidence FROM edges WHERE type = 'REPLIES_TO'
                                 AND src = :b AND dst = :a"""), {"a": a["node_id"], "b": b["node_id"]}).mappings().all()
        threads = s.execute(text("""SELECT src, dst FROM edges WHERE type = 'IN_THREAD' AND src IN (:a, :b)"""),
                            {"a": a["node_id"], "b": b["node_id"]}).all()

        def tokens(p: dict) -> list[dict]:
            """The passage as lines of tokens (hard line breaks kept), each token flagged when one of its words is
            one of the question's words."""
            lines = p["text"].split("\n")
            flat = [t for line in lines for t in line.split()]
            lex = token_lexemes(s, flat)
            out, i = [], 0
            for line in lines:
                row = []
                for t in line.split():
                    row.append({"t": t, "question_word": bool(set(lex[i]) & ql), "lexemes": lex[i]})
                    i += 1
                out.append(row)
            return out

        # The answer quote's tokens inside B's passage (the quote is copied verbatim from B; whitespace may differ).
        b_tokens = tokens(b)
        quote = q["answer_quote"].split()
        flat = [tok for row in b_tokens for tok in row]
        start = next(i for i in range(len(flat)) if [x["t"] for x in flat[i:i + len(quote)]] == quote)
        for x in flat[start:start + len(quote)]:
            x["answer"] = True

        data = {
            "provenance": {
                "database": DB, "commit": commit, "queried_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "session": "igneous.db.read_only_session(), transaction_read_only = on (asserted)",
                "settings": "IGNEOUS_LLM_SOURCES=email, IGNEOUS_LLM_ENABLED=false, reranker as shipped "
                            f"(enabled={settings.reranker_enabled}, pool {settings.reranker_pool_size})",
                "code": "answers_query.py: gold.resolve, rag.constraints.apply, rag.search.hybrid, qa.expand, "
                        "qa._pool, rag.rerank.rerank (the steps of qa.gather)",
                "words": "a question word = a word whose Postgres english lexeme (to_tsvector('english', ...), the "
                         "keyword search's own analysis) is one of the question's lexemes",
            },
            "question": {"id": q["id"], "kind": q["kind"], "text": q["question"], "answer_quote": q["answer_quote"],
                         "gold_key": q["gold"], "bridge_key": q["bridge"], "lexemes": sorted(ql),
                         "tokens": [{"t": t, "lexemes": lx} for t, lx in
                                    zip(q["question"].split(), token_lexemes(s, q["question"].split()), strict=True)]},
            "A": {**{k: a[k] for k in ("chunk_id", "node_id", "source_item_id", "external_id", "title",
                                         "occurred_at", "sender", "recipients", "chunks")},
                  "chars": len(a["text"]), "shares": sorted(ql & lexemes(s, a["text"])), "lines": tokens(a)},
            "B": {**{k: b[k] for k in ("chunk_id", "node_id", "source_item_id", "external_id", "title",
                                         "occurred_at", "sender", "recipients", "chunks")},
                  "chars": len(b["text"]), "shares": sorted(ql & lexemes(s, b["text"])), "lines": b_tokens,
                  "answer_quote_shares": sorted(ql & lexemes(s, q["answer_quote"]))},
            "replies_to": [dict(r) for r in edge],
            "in_thread": [list(r) for r in threads],
            "trace": trace(s, q),
            "A_neighbours": rings(s, a),
            "hard": comparison,
        }
    OUT.write_text(json.dumps(data, indent=1, default=str))
    print(f"wrote {OUT}")
    t = data["trace"]
    print(f"{q['id']}: A search rank {t['A_search_rank']}, B search rank {t['B_search_rank']} of {t['fused_list_length']}"
          f" (Ask takes {t['hits_returned']}); B reached as {t['B_reached_as']}; shown 8: A {t['A_rank_in_8_shown']}"
          f" B {t['B_rank_in_8_shown']}; without neighbours B {t['B_rank_in_8_shown_without_neighbours']}")
    print("A shares", len(data["A"]["shares"]), "of", len(ql), "| B shares", len(data["B"]["shares"]),
          "| quote shares", len(data["B"]["answer_quote_shares"]))
    print("A neighbours", data["A_neighbours"]["counts"], "kept", data["A_neighbours"]["kept_by_expansion"])
    for k, v in comparison.items():
        print(k, {x: (len(y) if isinstance(y, list) and x.endswith("shares") else y) for x, y in v.items()})


if __name__ == "__main__":
    main()
