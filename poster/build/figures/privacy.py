"""Figure `privacy` (§5, "One rule decides what any AI may read"): one question an AI assistant asks Igneous through
its MCP server, answered under three opt-in settings, drawn as three redacted exhibits side by side.

    P/vc11/venv/bin/python P/build/figures/privacy.py

The answers are real: privacy_mcp.py runs the MCP server's own tool (`why_connected`, which builds its answer through
igneous/disclosure.py) in-process on igneous_persona_poster, once per setting, with IGNEOUS_LLM_SOURCES set for that
run and IGNEOUS_LLM_ENABLED=false, every connection read-only and no network. This script crops each answer to its
essentials (names, the link, its evidence, what was withheld), checks every drawn string against the answer it came
from, and writes privacy.svg and ../data/privacy.json (every drawn value with its source).
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD / "lib"))

import style  # noqa: E402
from measure import width  # noqa: E402
from svg import Svg  # noqa: E402

from paths import API  # noqa: E402

DATABASE_URL = "postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona_poster"
CALL = ["why_connected", {"a": 69, "b": 4082}]  # Dana Kimura (Person) and the Iceland chapter (Project)
SETTINGS = [  # (key, IGNEOUS_LLM_SOURCES, header runs: (text, colour))
    ("nothing", "", [("nothing opted in", style.INK)]),
    ("email", "email", [("email", style.EMAIL)]),
    ("email+chat", "email,takeout_chat", [("email ", style.EMAIL), ("+ ", style.INK2), ("Google Chat", style.CHAT)]),
]
# What each evidence record's line shows: a contiguous part of the snippet the answer carries, Dana's own words in
# each; "…" marks each cut.
FRAGMENT = {2095: "graduation trip ever", 2093: "Dana Kimura: seals!!", 2092: "can walk behind!!",
            2090: "it's so bright", 2089: "packing list?"}
# How the answer's `withheld` keys read on the figure (the record type's words for a takeout_chat record: a chat day).
WITHHELD_WORDS = {("nodes", "link"): ("link", "links", style.INK2),
                  ("records", "takeout_chat"): ("chat day", "chat days", style.CHAT)}
RELATION = {"INVOLVED_IN": "took part in"}  # the poster's words for a person's INVOLVED_IN link to a chapter
TAG = "Synthetic student · {records:,} records · AI model off"


# --- data ---------------------------------------------------------------------------------------------------------
def run_setting(sources: str) -> dict:
    """The MCP answers under one opt-in, computed by privacy_mcp.py in its own process."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "IGNEOUS_"))}
    env.update(IGNEOUS_LLM_SOURCES=sources, IGNEOUS_LLM_ENABLED="false", IGNEOUS_DATABASE_URL=DATABASE_URL,
               PGOPTIONS="-c default_transaction_read_only=on", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    done = subprocess.run(["uv", "run", "--offline", "python", str(HERE / "privacy_mcp.py"), json.dumps([CALL])],
                          cwd=API, env=env, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"privacy_mcp.py failed under IGNEOUS_LLM_SOURCES={sources!r}:\n{done.stderr}")
    out = json.loads(done.stdout)
    assert out["settings"]["IGNEOUS_LLM_SOURCES"] == sources and out["settings"]["IGNEOUS_LLM_ENABLED"] is False
    assert out["session"]["default_read_only"] == "on" and out["schema_status"] is None
    assert not out["calls"][0]["is_error"], out["calls"][0]
    return out


def crop(snippet: str, fragment: str) -> str:
    """`fragment` as drawn: "…" before it unless it starts the snippet, after it unless it ends it."""
    assert snippet.count(fragment) == 1, (fragment, snippet)
    start = snippet.index(fragment)
    return ("…" if snippet[:start].strip() else "") + fragment + ("…" if snippet[start + len(fragment):].strip() else "")


def withheld_label(answer: dict) -> tuple[list, list]:
    """The answer's `withheld` counts as label runs, and the (kind, key, n) they came from."""
    held = answer.get("withheld") or {}
    found = [(kind, key, n) for kind in ("records", "nodes") for key, n in (held.get(kind) or {}).items()]
    if not found:
        return [("nothing withheld", style.INK2, 400)], []
    runs = []  # separators trail their run: SVG drops a run's leading space
    for i, (kind, key, n) in enumerate(found):
        one, many, colour = WITHHELD_WORDS[(kind, key)]  # a key the figure can't word stops the build
        last = i == len(found) - 1
        runs += [(f"{n} ", style.INK, 700), ((one if n == 1 else many) + (" " if last else ", "), colour, 600)]
    runs.append(("withheld", style.INK2, 400))
    return runs, found


def exhibit(answer: dict) -> dict:
    """What one exhibit draws, read off the answer: the names, the link, its evidence lines, what was withheld."""
    links = answer["direct_links"]
    assert len(links) <= 1 and not answer["conversations"] and not answer["shared"] and not answer["events"]
    link = links[0] if links else None
    evidence = []
    if link:
        for card in link["evidence"]:
            evidence.append({**card, "drawn": crop(card["snippet"], FRAGMENT[card["item_id"]])})
    runs, counts = withheld_label(answer)
    return {"a": answer["a"], "b": answer["b"], "relation": RELATION[link["type"]] if link else None,
            "link": {k: link[k] for k in link if k != "evidence"} if link else None,
            "evidence": evidence, "withheld_runs": runs, "withheld": counts}


# --- drawing ------------------------------------------------------------------------------------------------------
W_IN, H_IN = 11.8, 6.8
GAP = 12
NAME, TEXT = 24, 24          # names and record text: the size floor, so the longest name fits a column
REDACTED = style.INK2      # redaction bars: dark slate, lighter than ink so the big block prints evenly on bond
BAR_H, BAR_W = 24, 210       # a redaction bar covers one 24-pt line: cap height above the baseline, descender below
Y_Q, Y_H, Y_RULE = 27, 80, 93
Y_A, Y_REL, Y_B = 131, 165, 199
Y_E = [243 + 34 * i for i in range(5)]
Y_LOG, Y_FOOT, Y_TAG = 401, 437, 478


def fits(text: str, size: float, room: float, weight: int = 400, family: str = "sans") -> float:
    """The width of `text`, checked against `room` with 1.5% spare for kerning."""
    w = width(text, size, weight, family)
    assert w * 1.015 <= room, f"{text!r} is {w:.1f} pt wide at {size} pt; room {room:.1f}"
    return w


def runs_text(s: Svg, x: float, y: float, runs: list, size: float, room: float) -> None:
    """Coloured runs on one line, each its own <text> placed by measured width (no reliance on tspan spacing). A
    space between runs ends the run before it: SVG drops a text's leading space but the measured advance keeps it."""
    assert not any(t[:1].isspace() for t, _, _ in runs), runs
    total = sum(width(t, size, w) for t, _, w in runs)
    assert total * 1.015 <= room, (runs, total, room)
    for t, colour, weight in runs:
        s.text(x, y, t, size=size, weight=weight, fill=colour)
        x += width(t, size, weight)


def bar(s: Svg, x: float, y_base: float, w: float = BAR_W) -> None:
    s.rect(x, y_base - 19, w, BAR_H, fill=REDACTED)


def draw(exhibits: list, records: int) -> tuple[str, list[str]]:
    s = Svg(W_IN, H_IN)
    col = (s.w - 2 * GAP) / 3
    xs = [i * (col + GAP) for i in range(3)]
    words: list[str] = []

    def say(t: str) -> str:
        words.append(t)
        return t

    # The question, once, above the three answers.
    lead = say("AI assistant asks ")
    call = say(f"{CALL[0]}(a={CALL[1]['a']}, b={CALL[1]['b']})")
    lw = fits(lead, style.LABEL, s.w, 400)
    fits(call, style.LABEL, s.w - lw, 400, "mono")
    s.text(0, Y_Q, lead, size=style.LABEL, fill=style.INK2)
    s.text(lw, Y_Q, call, size=style.LABEL, family="mono", fill=style.INK)

    for (key, _, header), ex, x in zip(SETTINGS, exhibits, xs):
        # Header: the setting, coloured by record type; a rule under it is the exhibit's top edge.
        runs_text(s, x, Y_H, [(t, c, 600) for t, c in header], style.LABEL, col)
        words.extend(t for t, _ in header)
        s.line(x, Y_RULE, x + col, Y_RULE, stroke=style.INK, sw=style.THIN, cap="butt")

        # The two ends: a name where the answer gives one, a redaction bar where it gives null.
        for y, end in ((Y_A, ex["a"]), (Y_B, ex["b"])):
            if end["name"] is None:
                bar(s, x, y)
            else:
                fits(end["name"], NAME, col, 600)
                s.text(x, y, say(end["name"]), size=NAME, weight=600, fill=style.INK)

        if ex["link"] is None:
            # The link withheld whole: its kind and all it would carry, one entry.
            bar(s, x, Y_REL)
            s.rect(x, Y_E[0] - 19, BAR_W, Y_E[-1] + 5 - (Y_E[0] - 19), fill=REDACTED)
        else:
            # The link, inferred (the accent): an arrow from a down to b, and what it says.
            ax = x + 9
            top, tip = Y_A + 10, Y_B - 23
            s.line(ax, top, ax, tip - 9, stroke=style.INFERRED, sw=style.STROKE, cap="butt")
            s.path(f"M{ax - 7:.2f},{tip - 10:.2f} L{ax + 7:.2f},{tip - 10:.2f} L{ax:.2f},{tip + 1:.2f} Z",
                   stroke="none", fill=style.INFERRED)
            fits(ex["relation"], TEXT, col - 26, 500)
            s.text(x + 26, Y_REL, say(ex["relation"]), size=TEXT, weight=500, fill=style.INFERRED)
            if ex["evidence"]:
                assert len(ex["evidence"]) == len(Y_E)
                for y, card in zip(Y_E, ex["evidence"]):
                    colour = style.RECORD_TYPE[card["source"]][1]
                    fits(card["drawn"], TEXT, col, 500)
                    s.text(x, y, say(card["drawn"]), size=TEXT, weight=500, fill=colour)
            else:
                held = {k: n for kind, k, n in ex["withheld"] if kind == "records"}
                assert sum(held.values()) == len(Y_E), held  # one bar per withheld evidence record
                for y in Y_E:
                    bar(s, x, y)

        # The privilege log's line, under a hairline: what the answer says it withheld, as counts.
        s.line(x, Y_LOG, x + col, Y_LOG, stroke=style.RULE, sw=style.HAIR, cap="butt")
        runs_text(s, x, Y_FOOT, ex["withheld_runs"], style.LABEL, col)
        words.extend(t for t, _, _ in ex["withheld_runs"])

    tag = say(TAG.format(records=records))
    tw = fits(tag, style.TAG, s.w)
    s.text(s.w - tw, Y_TAG, tag, size=style.TAG, fill=style.MUTED)
    return s.render(), words


def count_words(strings: list[str]) -> int:
    return sum(1 for t in " ".join(strings).split() if re.search(r"[A-Za-z0-9]", t))


def main() -> None:
    runs = {key: run_setting(sources) for key, sources, _ in SETTINGS}
    facts = runs["nothing"]["facts"]
    exhibits = [exhibit(runs[key]["calls"][0]["answer"]) for key, _, _ in SETTINGS]
    # The evidence drawn in the last exhibit is the evidence the middle one withheld, one bar each.
    assert [c["item_id"] for c in exhibits[2]["evidence"]] == list(FRAGMENT)
    assert exhibits[1]["withheld"] == [("records", "takeout_chat", len(FRAGMENT))]
    assert exhibits[0]["withheld"] == [("nodes", "link", 1)]

    svg, words = draw(exhibits, facts["records"])
    n_words = count_words(words)
    assert n_words <= 70, n_words
    (HERE / "privacy.svg").write_text(svg)

    commit = subprocess.run(["git", "-C", str(API.parent), "rev-parse", "--short", "HEAD"], capture_output=True,
                            text=True, check=True).stdout.strip()
    data = {
        "figure": "privacy", "size_in": [W_IN, H_IN], "in_figure_words": n_words, "drawn_text": words,
        "conditions": {
            "computed": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "igneous_commit": commit,
            "database": runs["nothing"]["session"]["database"], "migration": runs["nothing"]["session"]["migration"],
            "graph_version": runs["nothing"]["session"]["graph_version"],
            "how": ("privacy_mcp.py, run once per setting from /home/user/igneous/api with `uv run --offline python`: "
                    "mcp_server.server.call_tool(...) in-process, as an MCP client's call reaches it; each read tool "
                    "runs in igneous.db.read_only_session() and builds its answer through igneous/disclosure.py. "
                    "Every connection opened with default_transaction_read_only=on; IGNEOUS_LLM_ENABLED=false; no "
                    "model key in the environment; any non-local network connection refused."),
            "read_only_proof": {k: runs[k]["session"] for k in runs},
        },
        "question": {"tool": CALL[0], "args": CALL[1], "nodes": facts["nodes"], "stored_links": facts["links"],
                     "source": "MCP tool call; node identities from " + facts["queries"]["nodes"]},
        "tag": {"text": TAG.format(records=facts["records"]), "records": facts["records"],
                "records_by_source": facts["records_by_source"], "source": facts["queries"]["records"],
                "AI model off": "IGNEOUS_LLM_ENABLED=false in every run; the tool calls no model"},
        "exhibits": [],
        "notes": [
            "'took part in' renders the link's type INVOLVED_IN (a person's link to a chapter; edge props.role "
            "'participant'; graph/facts.py words it 'went on it / took part').",
            "A record line shows a contiguous part of the snippet the answer carries; '…' marks each cut. The "
            "answers' other fields (messages_shared 0, conversations_shared 0, empty conversations/events/shared/"
            "corrections, path null, the link's made_by/how/checked/checked_by/reason, each record's item_id/title/"
            "date, withheld.why) are cropped; each full answer is in `answer`.",
            "'chat day' is what one takeout_chat record is (one day of one Google Chat conversation).",
            "The link stores 6 evidence records; why_connected shows at most 5 per link (EDGE_EVIDENCE_LIMIT, "
            "graph/traversal.py), so the answer carries 5, and with chat not opted in it withholds those 5.",
            "With nothing opted in the answer drops the link whole (`_link` returns None before its evidence is "
            "read) and counts it as 1 link; the drawing covers the link's rows with one block, not one bar per "
            "record, because that answer does not say how many records the link has.",
        ],
    }
    for (key, sources, header), ex in zip(SETTINGS, exhibits):
        answer = runs[key]["calls"][0]["answer"]
        data["exhibits"].append({
            "setting": key, "header": "".join(t for t, _ in header), "IGNEOUS_LLM_SOURCES": sources,
            "allowed_sources": runs[key]["settings"]["allowed_sources"],
            "drawn": {
                "a_name": ex["a"]["name"], "b_name": ex["b"]["name"],
                "relation": ex["relation"], "link_type": ex["link"]["type"] if ex["link"] else None,
                "evidence": [{"item_id": c["item_id"], "source": c["source"], "date": c["date"],
                              "drawn": c["drawn"], "snippet": c["snippet"]} for c in ex["evidence"]],
                "withheld": [{"kind": k, "key": key_, "n": n} for k, key_, n in ex["withheld"]],
                "withheld_label": "".join(t for t, _, _ in ex["withheld_runs"]),
                "redaction_bars": (["a's name (null)", "b's name (null)",
                                    "the link: a bar on its kind's row and one block over its records' rows"]
                                   if ex["link"] is None else ["one withheld evidence record"] * (
                                       0 if ex["evidence"] else len(Y_E))),
                "fields": {"a_name": "answer.a.name", "b_name": "answer.b.name",
                           "relation": "answer.direct_links[0].type (INVOLVED_IN -> 'took part in')",
                           "evidence": "answer.direct_links[0].evidence[*] (source, date, snippet -> drawn)",
                           "withheld": "answer.withheld.records / answer.withheld.nodes (absent: nothing withheld)"},
            },
            "answer": answer,
        })
    (BUILD / "data" / "privacy.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"wrote privacy.svg and data/privacy.json ({n_words} in-figure words)")


if __name__ == "__main__":
    main()
