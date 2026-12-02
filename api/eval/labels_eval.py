"""Your corrections as labels: how right each stage's links are, and how right the verifier was about them.

    IGNEOUS_DATABASE_URL=...igneous_personal uv run python eval/labels_eval.py

Every link you called right ("This is right", or Right on a suggestion) or wrong ("This is wrong", taking something out
of a project, "Not the same person") is a label: your verdict in `edge_verdicts`. Per claim (the link's kind and the
stage that made it, as graph/verify.py judges it), the report gives how many you checked and how many were right:
the stage's precision on the links you looked at. Against the verdict your correction replaced (`prior_verdict`, the
verifier's or one the link's own record settled; none where nothing had judged the link, or the correction is older
than the column), it gives how often the verifier kept a link you then called wrong, and dropped or doubted one you
called right, and the verifier's precision: of the links it kept that you checked, how many were right. A split ("Not
the same person") is its own row, `SAME_AS/user`, since it holds whatever proposed the pair. The links you checked are
the ones you came across, so a stage's precision here is on that sample, not on all its links. Counts only, no names.
"""
import json
from collections import Counter

from sqlalchemy import text

from igneous.db import SessionLocal

PRIORS = ("keep", "unsure", "drop", "none")  # what was there before you: a verdict, or nothing


def score(s) -> dict:
    """{claims: {"TYPE/extractor": {labels, right, wrong, precision, prior: {keep|unsure|drop|none: {right, wrong}}}},
    summary: {labels, right, wrong, precision, verifier: {kept, kept_right, precision}}}."""
    claims: dict[str, dict] = {}
    for kind, extractor, verdict, prior in s.execute(text("""
            SELECT type, extractor, verdict, prior_verdict FROM edge_verdicts WHERE source = 'user'
            ORDER BY type, extractor""")):
        c = claims.setdefault(f"{kind}/{extractor}", {"labels": 0, "right": 0, "wrong": 0,
                                                     "prior": {p: Counter() for p in PRIORS}})
        said = "right" if verdict == "keep" else "wrong"
        c["labels"] += 1
        c[said] += 1
        c["prior"][prior if prior in PRIORS else "none"][said] += 1
    for c in claims.values():
        c["precision"] = round(c["right"] / c["labels"], 3)
        c["prior"] = {p: {"right": n["right"], "wrong": n["wrong"]} for p, n in c["prior"].items() if n}
    total = Counter()
    for c in claims.values():
        total.update({"labels": c["labels"], "right": c["right"], "wrong": c["wrong"],
                      "kept_right": c["prior"].get("keep", {}).get("right", 0),
                      "kept_wrong": c["prior"].get("keep", {}).get("wrong", 0)})
    kept = total["kept_right"] + total["kept_wrong"]
    return {"claims": claims, "summary": {
        "labels": total["labels"], "right": total["right"], "wrong": total["wrong"],
        "precision": round(total["right"] / total["labels"], 3) if total["labels"] else None,
        "verifier": {"kept": kept, "kept_right": total["kept_right"],
                     "precision": round(total["kept_right"] / kept, 3) if kept else None}}}


if __name__ == "__main__":
    with SessionLocal() as session:
        out = score(session)
    for claim, c in sorted(out["claims"].items()):
        before = "  ".join(f"{p}: {n['right']} right / {n['wrong']} wrong" for p, n in c["prior"].items())
        print(f"{claim:34s} {c['labels']:4d} checked  {c['right']:4d} right  precision {c['precision']:.2f}  ({before})")
    print(json.dumps(out["summary"]))
