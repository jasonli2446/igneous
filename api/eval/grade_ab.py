"""Blind A/B grading of Ask's answers: which of two configs answered each gold question better, judged by a model.

    IGNEOUS_LLM_SOURCES=email uv run python eval/grade_ab.py eval/results/<date>-answers.jsonl
    uv run python eval/grade_ab.py eval/results/<date>-answers.jsonl --pairs full:baseline,full:graph

For each pair of configs and each question both answered, the grader sees the question, a reference and the two
answers, in an order drawn per question from `--seed`, never which config wrote which. The reference is the gold
record's answer quote, or, for an unanswerable question, that the corpus doesn't hold the answer. Citation markers
([c123]) are taken out of both answers: they are chunk ids the grader can't open. Two answers with the same text are a
tie, with no call. The grader is a model (GRADER_MODEL, stronger than the one that wrote the answers,
settings.llm_model), so its verdicts are a model's judgment, not a person's.

It sends the questions, quotes and answers, text from the corpus, so it runs only when every source in the database
is opted in. Each verdict is cached (llm.cache_store) under its prompt: grading the same answers again asks nothing.
The verdicts and their tally go beside the answers, as <date>-ab.json; the sign test treats each question's win as a
coin flip when the two configs are equally good, ties left out.
"""
import argparse
import hashlib
import json
import random
import re
import subprocess
from collections import Counter
from datetime import date
from math import comb
from pathlib import Path

import gold

from igneous import llm
from igneous.db import SessionLocal, engine

HERE = Path(__file__).parent
GRADER_MODEL = "us.anthropic.claude-opus-5-5"  # a different, stronger model than the one that wrote the answers
VERSION = "v1"  # part of the cache key: change it when the prompt or schema changes
DEFAULT_PAIRS = ("full:baseline", "full:graph")
CITATION = re.compile(r"\s*\[c\d+\]")

SYSTEM = """You grade two answers to a question about an email archive. The answers came from two versions of a
question-answering system that read the same archive; you are not told which wrote which, and their order is random.

You get the question, a reference and the two answers. For an answerable question the reference is a quote from the
email that holds the answer: an answer may say it in other words, and may add detail the quote doesn't have. For an
unanswerable question the archive does not hold the answer: the right answer says so.

Judge, most important first:
1. Correctness: does it answer what was asked, in agreement with the reference? An answer that declines when the
   reference answers the question is wrong; so is one that answers an unanswerable question.
2. Completeness: does it give everything the question asks for?
3. Clarity: is it direct and concise? Length is not merit.

Say which answer is better, or "tie" when they are equally good (or equally wrong), with one or two sentences why."""

SCHEMA = {
    "type": "object",
    "properties": {
        "better": {"type": "string", "enum": ["1", "2", "tie"]},
        "reason": {"type": "string"},
    },
    "required": ["better", "reason"],
    "additionalProperties": False,
}


def plain(answer: str) -> str:
    """The answer as the grader reads it: no citation markers, whitespace collapsed."""
    return " ".join(CITATION.sub("", answer).split())


def kind_of(q: dict) -> str:
    return "unanswerable" if not q["answerable"] else q["kind"] if q["kind"].startswith("multihop") else "single"


def shown_first(seed: int, a: str, b: str, qid: str) -> str:
    """Which of the configs `a` and `b` the grader reads first for question `qid`: a coin flip fixed by `seed`."""
    return a if random.Random(f"{seed}|{a}|{b}|{qid}").random() < 0.5 else b


def prompt(q: dict, first: str, second: str) -> str:
    reference = (f"Quote from the email that holds the answer: \"{q['answer_quote']}\"" if q["answerable"]
                 else "The archive does not hold the answer to this question.")
    return f"Question: {q['question']}\n\nReference: {reference}\n\nAnswer 1: {first}\n\nAnswer 2: {second}"


def sign_test(wins: int, losses: int) -> float:
    """Two-sided exact binomial test of `wins` against `losses` at even odds."""
    n, k = wins + losses, min(wins, losses)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def tally(verdicts: list[dict]) -> dict:
    """Per pair, overall and per kind of question: how often each config's answer was better, and ties."""
    out: dict = {}
    for pair in dict.fromkeys(v["pair"] for v in verdicts):
        a, b = pair.split(":")
        mine = [v for v in verdicts if v["pair"] == pair]
        by: dict[str, Counter] = {"all": Counter()}
        for v in mine:
            if v["better"] is not None:
                for k in ("all", v["kind"]):
                    by.setdefault(k, Counter())[v["better"]] += 1
        out[pair] = {k: {f"{a}_better": c[a], f"{b}_better": c[b], "tie": c["tie"], "questions": c.total(),
                         "sign_test_p": round(sign_test(c[a], c[b]), 4)} for k, c in by.items()}
        # Position bias: of the questions one answer won, how many the answer read first won.
        out[pair]["all"]["shown_first_better"] = sum(v["better"] == v["shown_first"] for v in mine)
        out[pair]["all"]["errors"] = sum(v["better"] is None for v in mine)
    return out


def grade(answers: Path, pairs: list[tuple[str, str]], seed: int = 0) -> dict:
    """Grade every question two configs of each pair both answered; returns the report written beside `answers`."""
    questions = {q["id"]: q for q in gold.load()}
    rows = [json.loads(line) for line in answers.read_text().splitlines() if line.strip()]
    by = {(r["config"], r["id"]): r for r in rows}
    with SessionLocal() as s:
        llm.require_whole_corpus(s)  # the questions, quotes and answers are the corpus's text
    todo, verdicts = [], []
    for a, b in pairs:
        for qid in sorted(questions):
            if (a, qid) not in by or (b, qid) not in by or by[(a, qid)].get("error") or by[(b, qid)].get("error"):
                continue  # a failed call has no answer to grade
            first = shown_first(seed, a, b, qid)
            second = b if first == a else a
            text_1, text_2 = plain(by[(first, qid)]["answer"]), plain(by[(second, qid)]["answer"])
            v = {"pair": f"{a}:{b}", "id": qid, "kind": kind_of(questions[qid]), "shown_first": first,
                 "better": None, "reason": "", "identical": text_1 == text_2}
            verdicts.append(v)
            if v["identical"]:
                v["better"], v["reason"] = "tie", "The two answers are the same text."
                continue
            user = prompt(questions[qid], text_1, text_2)
            key = f"abgrade:{VERSION}:" + hashlib.sha256(f"{GRADER_MODEL}\n{SYSTEM}\n{user}".encode()).hexdigest()
            todo.append((v, key, user, (first, second)))

    cached = llm.cache_lookup_many(k for _v, k, _u, _o in todo)
    asked = [t for t in todo if t[1] not in cached]

    def call(user: str):
        return lambda: llm.structured(SYSTEM, user, SCHEMA, max_tokens=1500, effort="medium", model=GRADER_MODEL)[0]

    for (_v, key, _u, _o), out in zip(asked, llm.concurrently(call(u) for _v, _k, u, _o in asked), strict=True):
        if isinstance(out, Exception):
            print(f"  {key[-12:]}: {out}")
            continue
        llm.cache_store(key, out)
        cached[key] = out
    for v, key, _u, (first, second) in todo:
        out = cached.get(key)
        if out and out.get("better") in ("1", "2", "tie"):
            v["better"] = {"1": first, "2": second, "tie": "tie"}[out["better"]]
            v["reason"] = str(out.get("reason", ""))[:500]

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True).stdout.strip()

    return {
        "date": date.today().isoformat(),
        "provenance": {"commit": git("rev-parse", "HEAD") or None,
                       "uncommitted_changes": bool(git("status", "--porcelain")),
                       "database": engine.url.database, "answers": answers.name, "grader": GRADER_MODEL,
                       "seed": seed, "pairs": [f"{a}:{b}" for a, b in pairs],
                       "calls": len(asked), "cached": len(todo) - len(asked),
                       "identical": sum(v["identical"] for v in verdicts)},
        "summary": tally(verdicts),
        "verdicts": verdicts,
    }


def main(answers: Path, pairs: list[tuple[str, str]], seed: int) -> None:
    report = grade(answers, pairs, seed)
    out = answers.with_name(answers.name.replace("-answers.jsonl", "") + "-ab.json")
    out.write_text(json.dumps(report, indent=2) + "\n")
    p = report["provenance"]
    print(f"graded by {p['grader']} (a model, not a person): {p['calls']} calls, {p['cached']} cached, "
          f"{p['identical']} identical pairs")
    for pair, kinds in report["summary"].items():
        for kind, c in kinds.items():
            print(f"  {pair:16} {kind:14} " + ", ".join(f"{k} {v}" for k, v in c.items()))
    print(f"-> {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("answers", type=Path, help="an answers file run_eval.py wrote (results/<date>-answers.jsonl)")
    ap.add_argument("--pairs", default=",".join(DEFAULT_PAIRS), help="config pairs to grade, a:b, comma-separated")
    ap.add_argument("--seed", type=int, default=0, help="draws which answer of each pair the grader reads first")
    a = ap.parse_args()
    chosen = [tuple(p.strip().split(":")) for p in a.pairs.split(",") if p.strip()]
    if any(len(p) != 2 or p[0] == p[1] for p in chosen):
        ap.error("--pairs takes two different configs per pair, a:b")
    main(a.answers, chosen, a.seed)
