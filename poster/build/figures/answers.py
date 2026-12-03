"""Figure `answers` (§6, 11.8 x 6.8 in): following a reply link brings the answering email to the model.

(a) One hard multi-hop Enron question (q082) traced through Ask's evidence path on igneous_eval_poster (six mailboxes):
    search ranks the email the question's words match (A) 1st and the reply that holds the answer (B) 31st, past the
    16 that Ask takes; A's reply link brings B in. Both emails are drawn word by word, to scale, from their indexed
    passages: each bar is one word, dark where the word is one of the question's (the keyword search's own analysis),
    orange for the answer quote.
(b) The shipped pipeline with vs without the graph's neighbours: is the right email among the 8 passages the model
    reads? Points with Wilson 95% intervals, per corpus, for the 20 multi-hop questions and the 5 hard ones.

Run with the poster venv:  P/vc11/venv/bin/python P/build/figures/answers.py
Reads ../data/answers_query.json (written read-only by answers_query.py, which uses Igneous's own functions) and the
two re-runs of the graph ablation in ../verify/. Writes answers.svg here and ../data/answers.json.
"""
import json
import math
import re
import sys
from html import unescape
from pathlib import Path

BUILD = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BUILD / "lib"))
import measure as M  # noqa: E402
import style as S  # noqa: E402
import svg as V  # noqa: E402

W_IN, H_IN = 11.8, 6.8
from paths import API  # noqa: E402

QUESTIONS = API / "eval" / "questions.jsonl"
QUERY = BUILD / "data" / "answers_query.json"
RUNS = {"six": BUILD / "verify" / "isolate-igneous_eval_poster.json",
        "scale": BUILD / "verify" / "isolate-igneous_scale.json"}
LOGS = {"six": BUILD / "verify" / "isolate-eval.log", "scale": BUILD / "verify" / "isolate-scale.log"}
WORD_BUDGET = 60

# The question as drawn: verbatim fragments of the real question, in order, joined by ellipses (checked below).
SHOWN_QUESTION = ["6,606 shares", "who else did Phillip ask to include in the conference call"]
# The answer quote as drawn: its opening words, verbatim (checked below).
SHOWN_ANSWER = "Scott Neal and Tom Martin would like to attend"

PAPER, INK, INK2, MUTED, FAINT, RULE = S.PAPER, S.INK, S.INK2, S.MUTED, S.FAINT, S.RULE
ACCENT = S.INFERRED
WORD_BAR = S.RULE         # an ordinary word, drawn as a bar
QWORD_BAR = S.INK2        # a word that is one of the question's words
CARD_EDGE = S.FAINT       # an email: its passage drawn inside a hairline card
ELL = "…"
DOT = "·"


# ---------------------------------------------------------------------------------------------------------- data
def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def results() -> dict:
    """Per corpus and question group: how many questions have a right email among the 8 passages, as shipped and
    with the graph's neighbours removed, from the re-runs' per-question files."""
    kinds = {q["id"]: q["kind"] for q in map(json.loads, filter(None, QUESTIONS.read_text().splitlines()))}
    out = {}
    for corpus, path in RUNS.items():
        run = json.loads(path.read_text())
        log = LOGS[corpus].read_text()
        row = {"file": str(path), "log": str(LOGS[corpus]),
               "log_start": re.search(r"^start .*$", log, re.M)[0], "log_end": re.search(r"^exit .*$", log, re.M)[0],
               "log_lines": [ln for ln in log.splitlines() if ln.startswith(("full", "scored"))]}
        for group, pick in (("multihop20", lambda k: k.startswith("multihop")),
                            ("hard5", lambda k: k == "multihop-hard")):
            ids = [q for q in run["full"] if pick(kinds[q])]
            for cfg, key in (("full minus neighbours", "off"), ("full", "on")):
                k = sum(run[cfg][q] for q in ids)
                lo, hi = wilson(k, len(ids))
                row[f"{group}_{key}"] = {"k": k, "n": len(ids), "share": k / len(ids), "wilson95": [lo, hi],
                                         "config": cfg, "questions": ids}
        on, off = run["full"], run["full minus neighbours"]
        row["gained_by_neighbours"] = [q for q in on if on[q] and not off[q]]
        row["lost_by_neighbours"] = [q for q in on if off[q] and not on[q]]
        out[corpus] = row
    return out


# ------------------------------------------------------------------------------------------------------- drawing
def greek(s: V.Svg, x: float, y: float, w: float, lines: list[list[dict]], size: float) -> tuple[float, list]:
    """Draw a passage word by word as bars at `size` (its true layout, wrapped at width w; a blank line is drawn at
    half height). Returns the height used and every bar as (x, y, width, height, kind)."""
    lead, space, bar_h = size * 1.32, M.width(" ", size), size * 0.62
    cy, boxes = y + size, []
    for line in lines:
        if not line:
            cy += lead * 0.5
            continue
        cx = x
        for tok in line:
            tw = M.width(tok["t"], size)
            if cx > x and cx + tw > x + w:
                cx, cy = x, cy + lead
            kind = "answer" if tok.get("answer") else "question" if tok["question_word"] else "word"
            s.rect(cx, cy - bar_h, tw, bar_h, fill={"answer": ACCENT, "question": QWORD_BAR, "word": WORD_BAR}[kind],
                   rx=bar_h * 0.3)
            boxes.append((cx, cy - bar_h, tw, bar_h, kind))
            cx += tw + space
        cy += lead
    return cy - lead + size * 0.4 - y, boxes


def words(s: V.Svg, x: float, y: float, text: str, size: float, style_of) -> float:
    """Words on one baseline, each its own <text> so its underline can be measured; style_of(word) gives
    (fill, weight, underline colour or None). Returns the end x."""
    for word in text.split(" "):
        fill, weight, under = style_of(word)
        s.text(x, y, word, size=size, weight=weight, fill=fill)
        if under:
            pre = M.width(word[:len(word) - len(word.lstrip(ELL))], size, weight)
            body = word.strip(ELL + "?")
            s.rect(x + pre, y + 5, M.width(body, size, weight), 3, fill=under, rx=1)
        x += M.width(word + " ", size, weight)
    return x


def words_in(svg_text: str) -> list[str]:
    """Every word set as text in the figure (a token with a letter or digit), for the word budget."""
    texts = re.findall(r"<text[^>]*>(.*?)</text>", svg_text, re.S)
    plain = unescape(" ".join(re.sub(r"<[^>]+>", " ", t) for t in texts))
    return [t for t in plain.split() if re.search(r"[A-Za-z0-9]", t)]


def arrowhead(s: V.Svg, x: float, y: float, dx: float, dy: float, size: float, colour: str) -> None:
    """A filled arrowhead with its tip at (x, y), pointing along (dx, dy)."""
    n = math.hypot(dx, dy)
    ux, uy = dx / n, dy / n
    bx, by = x - ux * size, y - uy * size
    px, py = -uy * size * 0.55, ux * size * 0.55
    s.path(f"M{x:.2f},{y:.2f} L{bx + px:.2f},{by + py:.2f} L{bx - px:.2f},{by - py:.2f} Z",
           stroke=colour, sw=1, fill=colour)


def main() -> None:
    q = json.loads(QUERY.read_text())
    res = results()
    question, quote = q["question"]["text"], q["question"]["answer_quote"]
    at = 0
    for frag in SHOWN_QUESTION:  # verbatim and in order
        at = question.index(frag, at) + len(frag)
    assert quote.startswith(SHOWN_ANSWER)
    qwords = {t["t"].strip(",?").lower() for t in q["question"]["tokens"] if t["lexemes"]}
    tr = q["trace"]
    assert tr["A_search_rank"] == [1] and tr["B_search_rank"] == [31] and tr["B_in_16_hits"] == []
    assert tr["hits_returned"] == 16
    assert tr["B_reached_as"] == [{"relation": "reply", "via_hit_rank": [1]}]
    assert q["replies_to"] and q["replies_to"][0]["extractor"] == "spine-quoted"
    assert q["B"]["answer_quote_shares"] == []

    s = V.Svg(W_IN, H_IN)
    W = s.w

    # ---------------------------------------------------------------- dataset tag (top right)
    tag = f"Enron {DOT} 2026-12-03 {DOT} {q['provenance']['commit']}"
    s.text(W, 20, tag, size=S.TAG, fill=MUTED, anchor="end")

    # ---------------------------------------------------------------- (a) the question: its own words underlined dark
    QSIZE, QLEAD, QY = 28, 36, 26
    shown = f"{ELL}{SHOWN_QUESTION[0]}{ELL} {SHOWN_QUESTION[1]}{ELL}?"
    cut = shown.index(" ask ")
    q_lines = [shown[:cut], shown[cut + 1:]]          # break after "Phillip"

    def q_style(word):
        core = [p for p in word.replace(ELL, " ").replace("?", " ").split() if p]
        is_q = any(p.strip(",").lower() in qwords for p in core)
        return (INK, 600, QWORD_BAR) if is_q else (INK2, 400, None)

    for i, ln in enumerate(q_lines):
        words(s, 0, QY + i * QLEAD, ln, QSIZE, q_style)
    q_bottom = QY + QLEAD + 10

    # ---------------------------------------------------------------- (a) the two emails, word by word, same scale
    GS, PAD = 6.4, 10
    CARD_TOP = q_bottom + 34
    AX, AW = 0, 455
    BX = 548
    BW = W - BX
    tmp = V.Svg(W_IN, H_IN)                       # measure, then draw the cards behind the bars
    a_h, _ = greek(tmp, AX + PAD, CARD_TOP + PAD, AW - 2 * PAD, q["A"]["lines"], GS)
    b_h, _ = greek(tmp, BX + PAD, CARD_TOP + PAD, BW - 2 * PAD, q["B"]["lines"], GS)
    a_bottom, b_bottom = CARD_TOP + a_h + 2 * PAD, CARD_TOP + b_h + 2 * PAD
    s.rect(AX, CARD_TOP, AW, a_h + 2 * PAD, fill="none", stroke=CARD_EDGE, sw=S.HAIR, rx=5)
    s.rect(BX, CARD_TOP, BW, b_h + 2 * PAD, fill="none", stroke=CARD_EDGE, sw=S.HAIR, rx=5)
    greek(s, AX + PAD, CARD_TOP + PAD, AW - 2 * PAD, q["A"]["lines"], GS)
    _, b_boxes = greek(s, BX + PAD, CARD_TOP + PAD, BW - 2 * PAD, q["B"]["lines"], GS)
    ans = [b for b in b_boxes if b[4] == "answer"]

    # what a dark bar is
    ky = a_bottom + 27
    s.rect(0, ky - GS * 0.62 * 1.6, 34, GS * 0.62 * 1.6, fill=QWORD_BAR, rx=2)
    s.text(44, ky, "question's words", size=S.SMALL, fill=INK2)

    # search: A 1st; B 31st, past the 16 that Ask takes
    lab_y = CARD_TOP - 12
    xa = AX + 170
    s.line(xa, q_bottom + 2, xa, CARD_TOP - 12, stroke=INK2, sw=S.STROKE)
    arrowhead(s, xa, CARD_TOP - 2, 0, 1, 13, INK2)
    s.text(xa - 12, lab_y, "search", size=S.LABEL, fill=INK2, anchor="end")
    s.text(xa + 12, lab_y, "1st", size=S.LABEL, weight=600, fill=INK)
    xb = BX + 60
    s.line(xb, q_bottom + 2, xb, CARD_TOP - 20, stroke=MUTED, sw=S.THIN, dash="5 6")
    s.cross(xb, CARD_TOP - 11, 6, stroke=MUTED, sw=S.THIN)
    s.text(xb + 14, lab_y, "31st", size=S.LABEL, weight=600, fill=MUTED)

    # the reply link (B replies to A): following it from A reaches B
    ly = CARD_TOP + 26
    s.line(AX + AW + 6, ly, BX - 16, ly, stroke=ACCENT, sw=S.BOLD, cap="butt")
    arrowhead(s, BX - 4, ly, 1, 0, 16, ACCENT)
    s.text((AX + AW + BX) / 2, ly - 13, "reply", size=S.LABEL, weight=600, fill=INK, anchor="middle")

    # the answer, quoted, its words underlined in the accent; a leader from B's answer bars
    ASIZE, ALEAD = 28, 36
    QAX = AX + AW + 26
    a_lines = M.wrap(SHOWN_ANSWER + ELL, ASIZE, W - QAX - 2, 500)
    QAY = b_bottom + 36
    for i, ln in enumerate(a_lines):
        words(s, QAX, QAY + i * ALEAD, ln, ASIZE, lambda w: (INK, 500, ACCENT))
    # the leader drops from the answer's last line of bars through a gap: no bar of B below it, inside the quote
    last_top = max(b[1] for b in ans)
    last = [b for b in ans if b[1] == last_top]
    below = [b for b in b_boxes if b[1] > last_top + 1]
    quote_x1 = QAX + M.width(a_lines[0], ASIZE, 500)
    lx = next(x for x in (b[0] + b[2] / 2 for b in last)
              if QAX + 8 < x < quote_x1 - 8 and not any(b[0] - 5 < x < b[0] + b[2] + 5 for b in below))
    s.line(lx, last_top + last[0][3] + 2, lx, QAY - ASIZE * 0.82, stroke=ACCENT, sw=S.THIN)
    a_part_bottom = max(ky + 6, QAY + (len(a_lines) - 1) * ALEAD + 8)

    # ---------------------------------------------------------------- (b) points with Wilson 95% intervals
    TOP = a_part_bottom + 12
    s.line(0, TOP, W, TOP, stroke=RULE, sw=S.HAIR)
    s.text(0, TOP + 31, "Right email among the 8 passages the model reads", size=S.LABEL, weight=600, fill=INK)
    head_y = TOP + 63
    # the key sits in the grid's empty top-left cell
    x = words(s, 0, head_y, "links", S.SMALL, lambda w: (INK2, 400, None)) + 4
    s.circle(x + 7, head_y - 8, 7, fill=PAPER, stroke=MUTED, sw=2.6)
    x = words(s, x + 20, head_y, "off", S.SMALL, lambda w: (INK2, 400, None)) + 6
    s.circle(x + 7, head_y - 8, 7.5, fill=ACCENT, stroke=PAPER, sw=2)
    key_end = words(s, x + 20, head_y, "on", S.SMALL, lambda w: (INK2, 400, None))

    span = 240
    col_x = {"six": 230, "scale": 230 + span + 35 + 40 + 25}
    cols = {"six": "six mailboxes", "scale": "120,139 emails"}
    assert key_end < col_x["six"] - 20, key_end
    for c, label in cols.items():
        s.text(col_x[c], head_y, label, size=S.SMALL, fill=INK2)
    rows = [("multihop20", ["20 two-email", "questions"], head_y + 46), ("hard5", ["5 hardest"], head_y + 99)]
    drawn = {}
    for key, label, y in rows:
        for i, ln in enumerate(label):
            s.text(0, y + 9 - (len(label) - 1) * 15 + i * 30, ln, size=S.LABEL, fill=INK)
        for c in cols:
            x0 = col_x[c]
            s.line(x0, y + 18, x0 + span, y + 18, stroke=RULE, sw=S.HAIR)       # recessive axis: none .. all
            for t in (0, 0.25, 0.5, 0.75, 1):
                s.line(x0 + t * span, y + 14, x0 + t * span, y + 22, stroke=FAINT if t in (0, 1) else RULE,
                       sw=S.HAIR)
            off, on = res[c][f"{key}_off"], res[c][f"{key}_on"]
            for d, dy, state in ((off, -7, "off"), (on, 7, "on")):
                lo, hi = d["wilson95"]
                colour = MUTED if state == "off" else ACCENT
                s.line(x0 + lo * span, y + dy, x0 + hi * span, y + dy, stroke=colour, sw=S.STROKE, cap="butt")
                px = x0 + d["share"] * span
                if state == "off":
                    s.circle(px, y + dy, 7, fill=PAPER, stroke=MUTED, sw=2.6)
                    s.text(x0 + lo * span - 12, y + dy + 9, str(d["k"]), size=S.LABEL, fill=INK2, anchor="end")
                else:
                    s.circle(px, y + dy, 7.5, fill=ACCENT, stroke=PAPER, sw=2)
                    s.text(x0 + hi * span + 12, y + dy + 9, str(d["k"]), size=S.LABEL, weight=600, fill=INK)
                drawn[f"{c}/{key}/{state}"] = {**d, "x_pt": round(px, 2), "y_pt": round(y + dy, 2)}
    bottom = rows[-1][2] + 22
    print(f"(a) 0-{a_part_bottom:.0f} pt, (b) {TOP:.0f}-{bottom:.0f} pt, of {s.h:.0f}")
    assert bottom < s.h - 4, f"(b) overflows by {bottom - s.h + 4:.0f} pt"

    out = s.render()
    Path(__file__).with_suffix(".svg").write_text(out)
    used = words_in(out)
    print(f"{len(used)} words:", " ".join(used))
    assert len(used) <= WORD_BUDGET, len(used)

    # ---------------------------------------------------------------- every value drawn, with its source
    data = {
        "figure": "answers", "size_in": [W_IN, H_IN], "words": len(used), "word_list": used, "dataset_tag": tag,
        "a": {
            "source": str(QUERY), "query_script": str(Path(__file__).with_name("answers_query.py")),
            "provenance": q["provenance"],
            "question_id": q["question"]["id"], "question_full": question, "question_shown": shown,
            "answer_quote_full": quote, "answer_shown": SHOWN_ANSWER + ELL,
            "A": {k: q["A"][k] for k in ("external_id", "source_item_id", "chunk_id", "chars", "shares")},
            "B": {k: q["B"][k] for k in ("external_id", "source_item_id", "chunk_id", "chars", "shares",
                                         "answer_quote_shares")},
            "question_words": q["question"]["lexemes"],
            "A_tokens": sum(len(r) for r in q["A"]["lines"]),
            "A_question_word_tokens": sum(t["question_word"] for r in q["A"]["lines"] for t in r),
            "B_tokens": sum(len(r) for r in q["B"]["lines"]),
            "B_question_word_tokens": sum(t["question_word"] for r in q["B"]["lines"] for t in r),
            "B_answer_tokens": sum(bool(t.get("answer")) for r in q["B"]["lines"] for t in r),
            "search_rank_A": tr["A_search_rank"][0], "search_rank_B": tr["B_search_rank"][0],
            "search_list_length": tr["fused_list_length"], "hits_ask_takes": tr["hits_returned"],
            "B_dense_rank_top50": tr["B_dense_rank_top50"], "B_keyword_rank_top50": tr["B_keyword_rank_top50"],
            "B_reached_as": tr["B_reached_as"], "replies_to_edge": q["replies_to"], "in_thread": q["in_thread"],
            "A_rank_in_8_shown": tr["A_rank_in_8_shown"], "B_rank_in_8_shown": tr["B_rank_in_8_shown"],
            "B_rank_in_8_without_neighbours": tr["B_rank_in_8_shown_without_neighbours"],
            "A_neighbours_counts": q["A_neighbours"]["counts"],
            "kept_by_expansion": q["A_neighbours"]["kept_by_expansion"],
            "the_five_hard_questions_compared": q["hard"],
            "encoding": f"each bar is one word of the indexed passage (chunk ord 0) at its place, Inter at {GS} pt "
                        "wrapped at the card's width, blank lines at half height; dark = one of the question's words "
                        "(a Postgres english lexeme of the question, the keyword search's own analysis); orange = "
                        "the gold answer quote; cards drawn at the same scale",
        },
        "b": {
            "measure": "evidence recall: a gold (right) email is among the 8 passages qa.gather returns, the "
                       "passages the model reads; no model call",
            "configs": {"on": "full, as shipped: hybrid search, graph neighbours, cross-encoder, 8 passages",
                        "off": "full minus neighbours: the same with qa.expand returning nothing"},
            "intervals": "Wilson score, 95%, z = 1.96",
            "groups": {"multihop20": "the 20 multi-hop questions (kinds multihop, multihop-hard): asked in terms of "
                                     "one email, answered by a later one; 14 of the 20 answers are a direct reply "
                                     "to that email", "hard5": "kind multihop-hard"},
            "corpora": {"six": "igneous_eval_poster, six Enron mailboxes", "scale": "igneous_scale, 120,139 emails"},
            "conditions": "re-run 2026-12-03 at commit 597dd3f on 4 CPUs, no model calls; six mailboxes 13:27 UTC "
                          "(221 s), 120,139 emails 13:31 UTC (696 s); loads in each log_start/log_end",
            "runs": res, "drawn": drawn,
        },
    }
    (BUILD / "data" / "answers.json").write_text(json.dumps(data, indent=1, default=str))
    print("wrote answers.svg and data/answers.json")


if __name__ == "__main__":
    main()
