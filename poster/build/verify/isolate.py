"""Read-only: Ask's evidence recall per config on the six-mailbox Enron DB, split by question kind, with two extra
configs that isolate the graph (hybrid without graph; the shipped pipeline with graph neighbours removed)."""
import os, sys, json, time
db = sys.argv[1]
assert db in ("igneous_eval_poster", "igneous_scale"), db
os.environ["IGNEOUS_DATABASE_URL"] = f"postgresql+psycopg://igneous:igneous@localhost:5432/{db}"
os.environ["IGNEOUS_LLM_SOURCES"] = "email"
os.environ["IGNEOUS_LLM_ENABLED"] = "false"
sys.path.insert(0, "/home/user/igneous/api/eval")
from sqlalchemy import text
import gold
from igneous.config import settings
from igneous.db import read_only_session
from igneous.rag import qa

settings.llm_enabled = False
questions = gold.load()
with read_only_session() as s:
    assert s.execute(text("select current_setting('transaction_read_only')")).scalar() == "on"
    answerable = [q for q in questions if q["answerable"]]
    resolved = gold.resolve(s, [k for q in answerable for k in q["gold"]])
    golds, at = {}, 0
    for q in answerable:
        golds[q["id"]] = set().union(*resolved[at:at + len(q["gold"])])
        at += len(q["gold"])
    scored = [q for q in answerable if golds[q["id"]]]
    print("scored", len(scored))
    real_expand = qa.expand
    configs = {
        "dense8 (baseline)": dict(use_graph=False, mode="dense", rerank=False, neighbours=True),
        "hybrid8 (no graph)": dict(use_graph=False, mode="hybrid", rerank=False, neighbours=True),
        "dense+graph": dict(use_graph=True, mode="dense", rerank=False, neighbours=True),
        "hybrid+graph (graph)": dict(use_graph=True, mode="hybrid", rerank=False, neighbours=True),
        "full minus neighbours": dict(use_graph=True, mode="hybrid", rerank=True, neighbours=False),
        "full": dict(use_graph=True, mode="hybrid", rerank=True, neighbours=True),
    }
    per = {}
    for name, c in configs.items():
        saved = settings.reranker_enabled
        settings.reranker_enabled = saved and c["rerank"]
        qa.expand = real_expand if c["neighbours"] else (lambda *a, **k: [])
        try:
            qa.gather(s, scored[0]["question"], use_graph=c["use_graph"], mode=c["mode"])
            hits = {}
            for q in scored:
                ev = qa.gather(s, q["question"], use_graph=c["use_graph"], mode=c["mode"])
                hits[q["id"]] = bool({p["source_item_id"] for p in ev.passages} & golds[q["id"]])
        finally:
            settings.reranker_enabled = saved
            qa.expand = real_expand
        multi = [q for q in scored if q["kind"].startswith("multihop")]
        hard = [q for q in scored if q["kind"] == "multihop-hard"]
        single = [q for q in scored if not q["kind"].startswith("multihop")]
        per[name] = hits
        print(f"{name:24s} all {sum(hits.values())}/{len(scored)}  single {sum(hits[q['id']] for q in single)}/{len(single)}"
              f"  multihop {sum(hits[q['id']] for q in multi)}/{len(multi)}  hard {sum(hits[q['id']] for q in hard)}/{len(hard)}", flush=True)
    json.dump(per, open(f"/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/poster2/build/verify/isolate-{db}.json", "w"), indent=1)
