"""Which of the 82 gold questions a person should check by hand, and why: from the answers file and the database.

    cd $ROOT/api && IGNEOUS_DATABASE_URL=... uv run python <this> eval/results/<date>-answers.jsonl
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path("eval").resolve()))
import gold
from sqlalchemy import text

from igneous.db import SessionLocal

STOP = set("""a an the of to in on for and or but is are was were be been with by at from as that this which who whom
what when where why how did does do it its he she they them his her their i you we our your not no will would could
should can may might has have had about into than then so if any all each also there here""".split())


def words(s: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", s.lower()) if w not in STOP and len(w) > 2]


def norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))


answers = [json.loads(line) for line in Path(sys.argv[1]).read_text().splitlines() if line.strip()]
questions = {q["id"]: q for q in gold.load()}
configs = list(dict.fromkeys(r["config"] for r in answers))
by = {(r["config"], r["id"]): r for r in answers}
flags: dict[str, list[str]] = {}

with SessionLocal() as s:
    for qid, q in questions.items():
        rows = {c: by.get((c, qid)) for c in configs}
        if not q["answerable"]:
            answered = [c for c, r in rows.items() if r and r["answerable"]]
            if answered:
                flags.setdefault(qid, []).append(f"unanswerable, but {', '.join(answered)} answered it")
            continue
        hit = {c: bool(r and r["answerable"] and any(gold.same(k, g) for k in r["cited"] for g in q["gold"]))
               for c, r in rows.items()}
        if not any(hit.values()):
            flags.setdefault(qid, []).append("no config cited its gold email")
        quote = norm(q["answer_quote"])
        for c, r in rows.items():
            if not r or hit[c]:
                continue
            if not r["answerable"]:
                flags.setdefault(qid, []).append(f"{c} declined")
                continue
            others = [k for k in r["cited"] if not any(gold.same(k, g) for g in q["gold"])]
            ids = [i for found in gold.resolve(s, others) for i in found]
            bodies = s.execute(text("SELECT coalesce(title, '') || ' ' || coalesce(body_text, '') FROM source_items "
                                    "WHERE id = ANY(:i)"), {"i": ids}).scalars().all()
            holds = any(quote and quote in norm(b) for b in bodies)
            flags.setdefault(qid, []).append(
                f"{c} answered citing {len(others)} other email(s)"
                + (", one of which holds the gold quote: the gold may be missing a copy" if holds else ""))
        overlap = words(q["answer_quote"])
        if overlap:
            share = sum(w in set(words(q["question"])) for w in overlap) / len(overlap)
            if share >= 0.6:
                flags.setdefault(qid, []).append(f"the question repeats {share:.0%} of its quote's words")
        if q["kind"] == "multihop-hard":
            flags.setdefault(qid, []).append("hard multi-hop (one of 5): check it needs the reply link")

for qid in sorted(flags):
    q = questions[qid]
    print(f"{qid} [{q['kind']}] {q['question'][:110]}")
    for f in dict.fromkeys(flags[qid]):
        print(f"    - {f}")
print(f"\n{len(flags)} of {len(questions)} questions flagged")
