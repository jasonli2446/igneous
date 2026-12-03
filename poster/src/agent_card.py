"""Stand-in A from a real session: a Claude Code run recorded as stream-json becomes the agent panel's card, in the
poster's type, at the size of its box. The card shows the question, every Igneous tool the agent called, and the
start of its answer, in the agent's own words.

    claude -p "Who went to Lisbon with me? Name the records that say so, in at most six lines." \\
        --output-format stream-json --verbose > A.jsonl
    python src/agent_card.py A.jsonl --commit <the Igneous commit it ran on>

Writes assets/standins/A.svg; src/build.py then places it in the agent panel.
"""
import argparse
import json
import re
from datetime import date
from pathlib import Path

from measure import width, wrap
from svg import ACCENT, BLUE, INK, MUTED, RULE, Svg

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "mcp__igneous"


def read_session(path: Path) -> dict:
    """The prompt, the Igneous tool calls in order, the final answer, and the run's time and turns."""
    prompt, calls, answer, seconds, turns = None, [], "", None, None
    for line in path.read_text().splitlines():
        e = json.loads(line)
        if e.get("type") == "user" and prompt is None:
            content = e["message"]["content"]
            if isinstance(content, str):
                prompt = content
            else:
                texts = [c.get("text", "") for c in content if c.get("type") == "text"]
                if texts:
                    prompt = texts[0]
        elif e.get("type") == "assistant":
            for c in e["message"]["content"]:
                if c.get("type") == "tool_use" and c["name"].startswith(PREFIX):
                    calls.append(c["name"].split("__")[-1])
        elif e.get("type") == "result":
            answer = e.get("result") or ""
            seconds = (e.get("duration_ms") or 0) / 1000
            turns = e.get("num_turns")
    return {"prompt": prompt, "calls": calls, "answer": answer, "seconds": seconds, "turns": turns}


def _grouped(calls: list[str]) -> list[str]:
    """Consecutive calls of one tool as one entry: read_item ×10."""
    out = []
    for name in calls:
        if out and out[-1][0] == name:
            out[-1][1] += 1
        else:
            out.append([name, 1])
    return [f"{n} ×{k}" if k > 1 else n for n, k in out]


def _plain(markdown: str) -> list[str]:
    """The answer's lines without markdown markup, table rows dropped."""
    rows = []
    for line in markdown.splitlines():
        if line.strip().startswith("|"):
            continue
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        line = re.sub(r"`([^`]+)`", r"\1", line)
        line = re.sub(r"^\s*[-*] ", "• ", line)
        line = re.sub(r"^#+\s*", "", line)
        rows.append(line.rstrip())
    return rows


def card(session: dict, w_in: float, h_in: float, commit: str, on: str, question: str | None) -> str:
    svg = Svg(w_in, h_in)
    W, H = svg.w, svg.h
    pad = 22.0
    svg.rect(0, 0, W, H, fill="#FFFFFF", stroke=RULE, sw=1.4, rx=10)
    y = pad + 24
    q = question or (session["prompt"] or "").strip()
    svg.text(pad, y, "you", size=19, family="mono", fill=MUTED)
    for j, r in enumerate(wrap(q, 24, W - 2 * pad - 70, 600)):
        svg.text(pad + 70, y + j * 30, r, size=24, weight=600)
    y += 30 * len(wrap(q, 24, W - 2 * pad - 70, 600)) + 16
    tools = "  →  ".join(_grouped(session["calls"]))
    svg.text(pad, y, "tools", size=19, family="mono", fill=MUTED)
    for j, r in enumerate(wrap(tools, 19, W - 2 * pad - 70, family="mono")):
        svg.text(pad + 70, y + j * 26, r, size=19, family="mono", fill=BLUE)
    y += 26 * len(wrap(tools, 19, W - 2 * pad - 70, family="mono")) + 8
    meta = f"{len(session['calls'])} Igneous tool calls"
    if session["seconds"]:
        meta += f", {session['seconds']:.0f} s"
    svg.text(pad + 70, y, meta, size=19, fill=MUTED)
    y += 22
    svg.line(pad, y, W - pad, y, stroke=RULE, sw=1.2)
    y += 34
    svg.text(pad, y, "agent", size=19, family="mono", fill=ACCENT)
    bottom = H - pad - 34
    lines = []
    for para in _plain(session["answer"]):
        lines += wrap(para, 21, W - 2 * pad - 70) if para else [""]
    shown = []
    for r in lines:
        if y + 28 * (len(shown) + 1) > bottom:
            if shown:
                shown[-1] = shown[-1].rstrip() + " …"
            break
        shown.append(r)
    while shown and not shown[-1]:
        shown.pop()
    for j, r in enumerate(shown):
        svg.text(pad + 70, y + j * 28, r, size=21)
    foot = f"Claude Code + Igneous MCP server · synthetic persona · {on} · {commit[:7]}"
    size = 19.0
    while width(foot, size) > W - 2 * pad and size > 14:
        size -= 0.5
    svg.text(pad, H - pad, foot, size=size, fill=MUTED)
    return svg.render()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session", type=Path, help="the stream-json recording")
    ap.add_argument("--commit", required=True, help="the Igneous commit the session ran on")
    ap.add_argument("--on", default=date.today().strftime("%b %-d, %Y"), help="the day it ran")
    ap.add_argument("--question", help="the question to show, if the prompt carries more than it")
    ap.add_argument("--size", default="10.6x5.7", help="the box in inches (the agent panel's stand-in box)")
    ap.add_argument("--out", type=Path, default=ROOT / "assets" / "standins" / "A.svg")
    a = ap.parse_args()
    w_in, h_in = (float(v) for v in a.size.split("x"))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(card(read_session(a.session), w_in, h_in, a.commit, a.on, a.question))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
