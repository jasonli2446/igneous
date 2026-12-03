"""§4 figure: the life of one inferred link, as a state diagram a reader can trace with a finger.

Every state and transition drawn here is one the code makes (igneous at 597dd3f):
  api/igneous/graph/verify.py (run: settle, cheap model, strong model; apply_verdicts),
  api/igneous/graph/corrections.py (reject, confirm, restore), api/igneous/graph/derived.py (Writer, rejections),
  api/migrations/versions/0012_spine_change_tracking_and_support.py (the delete trigger), and
  api/igneous/graph/entity_api.py (GET /graph/suggestions, "Links to check").
The figure draws no number. It reads the synthetic student's database read-only only to record, beside the drawing,
how many links sit in each state of that model-off build (data/lifecycle.json).

Run: P/vc11/venv/bin/python figures/lifecycle.py   (from P/build)
"""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BUILD / "lib"))

import style as S  # noqa: E402
from measure import width  # noqa: E402
from svg import Svg  # noqa: E402

W_IN, H_IN = 12.6, 6.8
s = Svg(W_IN, H_IN)
W, H = s.w, s.h

# ---- who acts: one colour each (style.py meanings) -----------------------------------------------------------------
RULE, RECORDS, AI, YOU, AUTO = S.INFERRED, S.READ, S.AI, S.YOURS, S.MUTED

# ---- collision bookkeeping -------------------------------------------------------------------------------------------
TEXT: list[tuple] = []     # (x0, y0, x1, y1, label)
INK: list[tuple] = []      # boxes of marks text must not sit on


def box_of_text(x, y, txt, size, weight, anchor):
    w = width(txt, size, weight)
    x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
    return (x0, y - 0.74 * size, x0 + w, y + 0.24 * size)


def T(x, y, txt, size=S.LABEL, weight=400, fill=S.INK, anchor="start", runs=None):
    """Text, recorded for the overlap check. `runs`: [(text, fill, weight)] set as coloured tspans."""
    if runs:
        whole = "".join(t for t, _f, _w in runs)
        s.text(x, y, [(t, {"fill": f, "font-weight": str(w)}) for t, f, w in runs], size=size, weight=weight,
               fill=fill, anchor=anchor)
        b = box_of_text(x, y, whole, size, max(w for _t, _f, w in runs), anchor)
        TEXT.append((*b, whole))
        return b
    s.text(x, y, txt, size=size, weight=weight, fill=fill, anchor=anchor)
    b = box_of_text(x, y, txt, size, weight, anchor)
    TEXT.append((*b, txt))
    return b


def ink_box(x0, y0, x1, y1, what):
    INK.append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), what))


# ---- arrows: orthogonal routes with rounded corners, a filled head at the end -------------------------------------
HEAD_L, HEAD_W = 15.0, 13.0
LINE = 3.4


def head(x, y, ang, colour):
    """A filled arrowhead whose tip is at (x, y), pointing along ang (radians)."""
    bx, by = x - HEAD_L * math.cos(ang), y - HEAD_L * math.sin(ang)
    px, py = -math.sin(ang) * HEAD_W / 2, math.cos(ang) * HEAD_W / 2
    s.add(f'<path d="M{x:.2f},{y:.2f} L{bx + px:.2f},{by + py:.2f} L{bx - px:.2f},{by - py:.2f} Z" fill="{colour}"/>')


def route(points, colour, sw=LINE, dash=None, r=14, arrow=True, what="arrow", opacity=None):
    """A polyline through `points` with rounded corners, ending in an arrowhead at the last point."""
    pts = list(points)
    if arrow:  # stop the line short of the tip so the head's point stays sharp
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        d = math.hypot(x2 - x1, y2 - y1)
        pts[-1] = (x2 - (x2 - x1) / d * (HEAD_L - 2), y2 - (y2 - y1) / d * (HEAD_L - 2))
    d = f"M{pts[0][0]:.2f},{pts[0][1]:.2f}"
    for i in range(1, len(pts) - 1):
        (ax, ay), (bx, by), (cx, cy) = pts[i - 1], pts[i], pts[i + 1]
        l1, l2 = math.hypot(bx - ax, by - ay), math.hypot(cx - bx, cy - by)
        rr = min(r, l1 / 2, l2 / 2)
        p1 = (bx - (bx - ax) / l1 * rr, by - (by - ay) / l1 * rr)
        p2 = (bx + (cx - bx) / l2 * rr, by + (cy - by) / l2 * rr)
        d += f" L{p1[0]:.2f},{p1[1]:.2f} Q{bx:.2f},{by:.2f} {p2[0]:.2f},{p2[1]:.2f}"
    d += f" L{pts[-1][0]:.2f},{pts[-1][1]:.2f}"
    s.path(d, stroke=colour, sw=sw, dash=dash, opacity=opacity, cap="butt" if dash else "round")
    if arrow:
        (x1, y1), (x2, y2) = points[-2], points[-1]
        head(x2, y2, math.atan2(y2 - y1, x2 - x1), colour)
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        ink_box(ax - sw, ay - sw, bx + sw, by + sw, what)


# ---- the link glyph: the same inferred link in every state ---------------------------------------------------------
HALF = 34          # half the distance between the link's two ends
NODE_R = 7.5
BADGE_R = 15.5


def check_mark(cx, cy, colour):
    s.circle(cx, cy, BADGE_R, fill=colour)
    s.path(f"M{cx - 7.0:.2f},{cy + 0.4:.2f} L{cx - 2.0:.2f},{cy + 5.4:.2f} L{cx + 7.2:.2f},{cy - 5.2:.2f}",
           stroke=S.PAPER, sw=3.4)


def question_mark(cx, cy, colour):
    s.circle(cx, cy, BADGE_R, fill=colour)
    s.text(cx, cy + 8.6, "?", size=S.SMALL, weight=700, fill=S.PAPER, anchor="middle")


def cross_mark(cx, cy, colour, r=7.0):
    s.circle(cx, cy, r + 4.5, fill=S.PAPER)
    s.line(cx - r, cy - r, cx + r, cy + r, stroke=colour, sw=3.4)
    s.line(cx - r, cy + r, cx + r, cy - r, stroke=colour, sw=3.4)


def link(cx, cy, state, what):
    """One inferred link between two things (two dots), drawn as it is in `state`."""
    removed = state in ("dropped", "rejected")
    colour = S.WRONG if removed else RULE
    opacity = 0.55 if state == "dropped" else None
    x0, x1 = cx - HALF, cx + HALF
    s.line(x0 + NODE_R, cy, x1 - NODE_R, cy, stroke=colour, sw=4.6, dash="7 5" if removed else None,
           cap="butt" if removed else "round", opacity=opacity)
    for x in (x0, x1):
        s.circle(x, cy, NODE_R, fill=S.INK2, opacity=opacity)
    if state == "settled":
        check_mark(cx, cy, RECORDS)
    elif state == "kept":
        check_mark(cx, cy, AI)
    elif state == "unsure":
        question_mark(cx, cy, AI)
    elif state == "confirmed":
        check_mark(cx, cy, YOU)
    elif removed:
        cross_mark(cx, cy, S.WRONG)
    half_h = NODE_R if state == "proposed" else (11.5 if removed else BADGE_R)  # what is actually drawn
    ink_box(x0 - NODE_R, cy - half_h, x1 + NODE_R, cy + half_h, what)


def blocked_pair(cx, cy, what):
    """'Rejected': the pair blocked under every identity: one end is a person with two addresses (two dots joined
    by a short grey tie), the other a chapter; every link between them is dashed and crossed."""
    x0, x1 = cx - HALF, cx + HALF
    ya, yb = cy - 13, cy + 13
    s.line(x0, ya, x0, yb, stroke=S.FAINT, sw=2.4)               # the two addresses are one person
    for y in (ya, yb):
        s.line(x0 + NODE_R - 1, y + (cy - y) * 0.15, x1 - NODE_R + 1, cy - (cy - y) * 0.12, stroke=S.WRONG, sw=3.6,
               dash="7 4", cap="butt")
    for y in (ya, yb):
        s.circle(x0, y, NODE_R - 0.5, fill=S.INK2)
    s.circle(x1, cy, NODE_R, fill=S.INK2)
    cross_mark(cx + 2, cy, S.WRONG, r=6.5)
    ink_box(x0 - NODE_R, ya - NODE_R, x1 + NODE_R, yb + NODE_R, what)


def loop(cx, cy, side, what):
    """A rebuild's self-loop on a state glyph: it leaves the link's right end, swings out (down or up), and comes
    back into the same end, the head pointing at it."""
    nx = cx + HALF                     # the right end's dot
    sgn = 1 if side == "down" else -1
    reach, depth = 40.0, 42.0
    tip = (nx, cy + sgn * (NODE_R + 3))
    back = (nx, cy + sgn * (NODE_R + 3 + HEAD_L - 2))
    s.path(f"M{nx + NODE_R + 1:.2f},{cy:.2f} C{nx + reach:.2f},{cy:.2f} {nx + reach:.2f},{cy + sgn * depth:.2f} "
           f"{nx + reach / 2:.2f},{cy + sgn * depth:.2f} Q{nx:.2f},{cy + sgn * depth:.2f} {back[0]:.2f},{back[1]:.2f}",
           stroke=AUTO, sw=2.6)
    head(tip[0], tip[1], -sgn * math.pi / 2, AUTO)
    ink_box(nx - 2, cy + sgn * (NODE_R + 2), nx + reach - 8, cy + sgn * depth, what)


# =====================================================================================================================
# Layout (points; the figure is 907 x 490). Rows: K = kept by a check, M = the link's path while undecided,
# D = hidden or removed. The tinted region is what is shown on your map.
yK, yM, yD = 104.0, 214.0, 340.0
yE = 274.0                       # the map's lower edge
X_START, X_PROP = 22.0, 108.0
F1, U, F2 = 258.0, 340.0, 422.0  # the fast AI's fork, the AI states' column, the stronger AI's fork
X_CHECK = 523.0                  # a link to check
FY, X_YOU = 628.0, 712.0         # your fork, your states' column
GAP = HALF + NODE_R + 7          # from a glyph's centre to an arrow tip at its end

# the map: every state shown on it is inside
s.rect(4, 4, W - 8, yE - 4, fill=S.TINT, rx=18)
T(W - 16, 31, "on your map", size=S.SMALL, weight=600, fill=S.MUTED, anchor="end")

# --- a rule proposes ---------------------------------------------------------------------------------------------------
s.circle(X_START, yM, 7.5, fill=S.INK)
ink_box(X_START - 8, yM - 8, X_START + 8, yM + 8, "start")
route([(X_START + 10, yM), (X_PROP - GAP, yM)], RULE, what="a rule")
T((X_START + X_PROP - HALF) / 2 + 2, yM - 22, "a rule", fill=RULE, anchor="middle")
link(X_PROP, yM, "proposed", "proposed")
T(X_PROP, yM + 44, "proposed", weight=600, anchor="middle")

# --- its records settle what they list ---------------------------------------------------------------------------------
route([(X_PROP, yM - BADGE_R - 2), (X_PROP, yK + BADGE_R + 6)], RECORDS, what="its records")
T(X_PROP + 12, (yK + yM) / 2 + 4, "its records", fill=RECORDS)
link(X_PROP, yK, "settled", "settled")
T(X_PROP + HALF + NODE_R + 7, yK + 9, "settled", weight=600)
T(X_PROP - HALF - NODE_R, 33, "a group chat's members;", size=S.SMALL, fill=S.INK2)
T(X_PROP - HALF - NODE_R, 60, "an event's attendees", size=S.SMALL, fill=S.INK2)

# --- a fast AI: keep, unsure or drop -----------------------------------------------------------------------------------
route([(X_PROP + HALF + NODE_R + 4, yM), (F1, yM), (U - GAP, yM)], AI, what="a fast AI")
route([(F1, yM), (F1, yK), (U - GAP, yK)], AI, what="fast keep")
route([(F1, yM), (F1, yD), (U - GAP, yD)], AI, what="fast drop")
s.circle(F1, yM, 5.5, fill=AI)
T(F1 - 9, yM - 19, "a fast AI", fill=AI, anchor="end")
link(U, yK, "kept", "kept")
T(U, yK + 46, "kept", weight=600, anchor="middle")
link(U, yM, "unsure", "unsure")
T(U, yM + 44, "unsure", weight=600, anchor="middle")
link(U, yD, "dropped", "dropped")
T(U, yD + 49, "dropped, hidden", weight=600, anchor="middle", fill=S.INK2)

# --- a stronger AI, for what the fast one was unsure of; still unsure, it is a link for you to check -------------------
route([(U + HALF + NODE_R + 4, yM), (F2, yM), (X_CHECK - GAP, yM)], AI, what="a stronger AI")
route([(F2, yM), (F2, yK), (U + GAP, yK)], AI, what="strong keep")
route([(F2, yM), (F2, yD), (U + GAP, yD)], AI, what="strong drop")
s.circle(F2, yM, 5.5, fill=AI)
T(F2 + 12, yK + 54, "a stronger AI", fill=AI)
link(X_CHECK, yM, "unsure", "a link to check")
T(X_CHECK, yM + 44, "a link to check", weight=600, anchor="middle")

# --- you: right or wrong ------------------------------------------------------------------------------------------------
route([(X_CHECK + HALF + NODE_R + 4, yM), (FY, yM)], YOU, arrow=False, what="to you")
s.circle(FY, yM, 6.5, fill=YOU)
route([(FY, yM), (FY, yK), (X_YOU - GAP, yK)], YOU, what="you right")
route([(FY, yM), (FY, yD), (X_YOU - GAP, yD)], YOU, what="you wrong")
T(FY + 13, yM + 9, "you", weight=700, fill=YOU)
T(FY + 13, yK + 54, "right", fill=YOU)
T(FY + 13, yD - 40, "wrong", fill=YOU)
link(X_YOU, yK, "confirmed", "confirmed")
T(X_YOU, yK - 26, "confirmed", weight=600, anchor="middle")
blocked_pair(X_YOU, yD, "rejected")
T(X_YOU, yD + 56, "rejected", weight=600, anchor="middle")
T(X_YOU, yD + 84, "blocks the pair", size=S.SMALL, fill=S.INK2, anchor="middle")
T(X_YOU, yD + 110, "under every identity", size=S.SMALL, fill=S.INK2, anchor="middle")

# undo: back onto the map, exactly as before
UX = FY - 22                     # the way back runs beside the way in
route([(X_YOU - HALF, yD + 27), (UX, yD + 27), (UX, yE + 5)], YOU, what="undo")
T(UX - 10, yE + 36, "undo: exactly", fill=YOU, anchor="end")
T(UX - 10, yE + 64, "as before", fill=YOU, anchor="end")

# each rebuild replays your word
loop(X_YOU, yK, "down", "rebuild loop 1")
loop(X_YOU, yD, "up", "rebuild loop 2")
T(W - 14, (yK + yD) / 2 + 4, "each rebuild", fill=AUTO, anchor="end")
T(W - 14, (yK + yD) / 2 + 32, "replays your word", fill=AUTO, anchor="end")

# --- a deleted record takes back what only it supported -----------------------------------------------------------------
DX = 28.0
route([(DX, yE + 5), (DX, 358)], AUTO, sw=2.8, what="a deleted record")
s.circle(DX, 371, 9, fill="none", stroke=AUTO, sw=2.4)
s.circle(DX, 371, 4.2, fill=AUTO)
ink_box(DX - 10, 361, DX + 10, 381, "gone")
T(DX + 16, yE + 28, "a deleted record", fill=AUTO)
T(DX + 16, yE + 57, "takes back what", fill=AUTO)
T(DX + 16, yE + 86, "only it supported", fill=AUTO)

# --- the legend: who acts ----------------------------------------------------------------------------------------------
T(18, H - 12, None, size=S.SMALL, runs=[("Who acts: ", S.INK2, 400), ("a rule", RULE, 600), (", ", S.INK2, 400),
                                        ("its records", RECORDS, 600), (", ", S.INK2, 400), ("an opted-in AI", AI, 600),
                                        (", ", S.INK2, 400), ("you", YOU, 600), (".", S.INK2, 400)])

# =====================================================================================================================
OUT = BUILD / "figures" / "lifecycle.svg"
OUT.write_text(s.render())


def overlaps(a, b, pad=2.0):
    return a[0] < b[2] + pad and b[0] < a[2] + pad and a[1] < b[3] + pad and b[1] < a[3] + pad


problems = []
for i, a in enumerate(TEXT):
    if a[0] < 2 or a[2] > W - 2 or a[1] < 2 or a[3] > H - 2:
        problems.append(f"clipped: {a[4]!r} {tuple(round(v) for v in a[:4])}")
    for b in TEXT[i + 1:]:
        if overlaps(a, b):
            problems.append(f"text/text: {a[4]!r} x {b[4]!r}")
    for b in INK:
        if overlaps(a, b, pad=1.0):
            problems.append(f"text/ink: {a[4]!r} x {b[4]}")
words = sum(len([w for w in t[4].split() if any(c.isalnum() for c in w)]) for t in TEXT)
print(f"wrote {OUT} ({W_IN} x {H_IN} in); {words} words")
print("\n".join(problems) or "no overlaps")


# =====================================================================================================================
# Provenance: what each drawn state and step is in the code, and (not drawn) how many links sit in each state of the
# synthetic student's model-off build, read-only.
from paths import REPO  # noqa: E402

DB = "igneous_persona_poster"
QUERIES = {
    "verdicts_by_source": """SELECT source, verdict, split_part(evidence, ':', 1) AS evidence_kind, type, extractor,
        count(*) FROM edge_verdicts GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3, 4, 5""",
    "inferred_live_links_by_verdict": """SELECT COALESCE(e.props->>'verdict', '(none)') AS verdict,
        COALESCE(e.props->>'verified_by', '-') AS checked_by, count(*) FROM edges e
        WHERE e.extractor NOT IN ('spine', 'user', 'profile', 'contacts', 'self', 'github', 'linkedin')
          AND e.extractor NOT LIKE 'agent:%' GROUP BY 1, 2 ORDER BY 1, 2""",
    "edges_dropped": "SELECT count(*) FROM edges_dropped",
    "overrides": "SELECT count(*) FROM overrides",
    "verify_stage_report": "SELECT result->'verify' FROM jobs WHERE kind = 'pipeline' ORDER BY started_at DESC LIMIT 1",
    "schema": "SELECT version_num FROM alembic_version",
}


def psql(sql: str) -> list[list[str]]:
    env = {**os.environ, "PGPASSWORD": "igneous", "PGOPTIONS": "-c default_transaction_read_only=on"}
    out = subprocess.run(["psql", "-h", "localhost", "-U", "igneous", "-d", DB, "-At", "-F", "\t"], input=sql + ";",
                         capture_output=True, text=True, env=env, check=True).stdout
    return [line.split("\t") for line in out.splitlines() if line]


try:
    context = {name: {"query": " ".join(q.split()), "rows": psql(q)} for name, q in QUERIES.items()}
except (OSError, subprocess.CalledProcessError) as e:  # the drawing does not depend on it
    context = {"error": str(e)}
commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True,
                        text=True).stdout.strip()

V, C, D = "api/igneous/graph/verify.py", "api/igneous/graph/corrections.py", "api/igneous/graph/derived.py"
data = {
    "figure": "lifecycle",
    "size_in": [W_IN, H_IN],
    "in_figure_words": words,
    "in_figure_text": [t[4] for t in TEXT],
    "draws_numbers": False,
    "code": f"igneous at {commit} (/home/user/igneous)",
    "states": {
        "proposed": {"is": "an inferred link a rule stage wrote, with no verdict yet (the Why view says 'Not checked yet')",
                     "code": [f"{D}:245-271 Writer.edge", f"{V}:121-136 _edges"]},
        "settled": {"is": "verdict keep, source 'evidence', evidence 'direct', confidence 1.0; the app says 'Settled by "
                          "its records'",
                    "code": [f"{V}:405-424", "api/igneous/graph/threads.py:782-811 (props.direct: in the thread's main "
                             "group chat, an attendee of its events, on its shared files)",
                             "api/igneous/graph/entities.py:549-551, 614-616", "web/src/components/WhyConnected.tsx:16"]},
        "kept": {"is": "verdict keep, source 'model' (the fast model's digest, or 'strong:' + digest); the app says "
                       "'Checked by AI'", "code": [f"{V}:482-504"]},
        "unsure": {"is": "verdict unsure from the fast model (evidence = digest), queued for the stronger model",
                   "code": [f"{V}:453-458, 491-495"]},
        "a link to check": {"is": "verdict unsure from the stronger model (evidence 'strong:' + digest): never asked "
                                  "again until what it read changes; listed for you in 'Links to check'",
                            "code": [f"{V}:453-454", "api/igneous/graph/entity_api.py:250-284 (filter at 273)",
                                     "web/src/components/Suggestions.tsx:41"]},
        "dropped, hidden": {"is": "a model drop: the link moves to edges_dropped (an identity link only at confidence "
                                  ">= 0.8; below that it stays but is hidden from the Why view and traversal)",
                            "code": [f"{V}:548-572", "api/igneous/graph/traversal.py:304-306"]},
        "confirmed": {"is": "your keep (source 'user'); the verifier never overwrites or re-judges it",
                      "code": [f"{C}:351-361 confirm", f"{V}:626-644 record_correction", f"{V}:324-331, 410-411"]},
        "rejected": {"is": "your drop on the pair (evidence 'override:<id>'); no inferred link of any type joins the "
                           "pair again, in either direction, under any of its identities",
                     "code": [f"{C}:111-168 reject/_reject", f"{D}:1-12, 115-212 rejections", f"{D}:225-229 Writer.allows",
                              f"{V}:545-547"]},
    },
    "transitions": [
        {"actor": "a rule", "from": "(start)", "to": "proposed", "code": [f"{D}:225-271"],
         "note": "never between a pair you rejected (Writer.allows)"},
        {"actor": "its records", "from": "proposed", "to": "settled", "code": [f"{V}:405-424"],
         "tests": ["api/tests/test_verifier.py:241 test_a_link_its_record_settles_needs_no_model"],
         "note": "runs whether or not any model may be used"},
        {"actor": "a fast AI", "from": "proposed", "to": ["kept", "unsure", "dropped, hidden"],
         "code": [f"{V}:425-497", "api/igneous/config.py:51-54 (llm_sources defaults to '': nothing opted in, no call)"],
         "note": "only with a model and sources you opt in ('an opted-in AI' in the legend)"},
        {"actor": "a stronger AI", "from": "unsure", "to": ["kept", "a link to check", "dropped, hidden"],
         "code": [f"{V}:453-458, 487-504"],
         "tests": ["api/tests/test_verifier.py:131 test_an_unsure_link_is_asked_once_of_the_strong_model_and_your_"
                   "answer_to_it_is_a_label"],
         "note": "asked once per digest of what it read"},
        {"actor": "you", "from": "a link to check", "to": "confirmed", "label": "right",
         "code": ["POST /graph/edge/confirm", f"{C}:351-361"]},
        {"actor": "you", "from": "a link to check", "to": "rejected", "label": "wrong",
         "code": ["POST /graph/edge/wrong", f"{C}:111-168"]},
        {"actor": "you", "from": "rejected", "to": "back on the map as before", "label": "undo: exactly as before",
         "code": ["DELETE /overrides/{id}", f"{C}:268-348 restore/undo"],
         "tests": ["api/tests/test_pair_corrections.py:99 test_undo_restores_exact_edges_evidence_and_previous_verdict"]},
        {"actor": "a rebuild", "from": ["confirmed", "rejected"], "to": "itself", "label": "each rebuild replays your word",
         "code": ["api/igneous/pipeline.py:237-243 final_step -> corrections.apply_all", f"{V}:410-411, 330",
                  f"{D}:225-229"],
         "tests": ["api/tests/test_corrections_hold.py:136 test_a_rejected_link_never_comes_back_mid_rebuild_through_"
                   "another_address_or_after_a_merge",
                   "api/tests/test_pair_corrections.py:71 test_rejection_blocks_all_derived_types_and_directions_after_"
                   "a_rebuild"]},
        {"actor": "a deleted record", "from": "any link on the map", "to": "(gone)",
         "label": "a deleted record takes back what only it supported",
         "code": ["api/migrations/versions/0012_spine_change_tracking_and_support.py:132-139 edge_backed, 161-188 "
                  "source_items_take_derived"],
         "note": "an inferred link another record still backs stays; verdict rows are kept"},
    ],
    "true_but_not_drawn": [
        "'This is wrong' works on any inferred link on the map (WhyConnected.tsx shows it on every inferred link), not "
        "only on a link to check; the API's 'This is right' accepts any inferred link, the UI offers it on unsure ones.",
        "A verdict is asked again when what the AI read changes (verify.py:451-460); the page's prose says this.",
        "A settled verdict is forgotten when the link is no longer listed by its records (verify.py:419-421).",
        "'Links to check' leaves out a link between two identities of one person and links to hidden nodes "
        "(entity_api.py:273).",
        "A dropped link can't be confirmed from the UI: it is not on the map.",
    ],
    "context_not_drawn": {"database": DB, "read_only": True, **context},
}
(BUILD / "data" / "lifecycle.json").write_text(json.dumps(data, indent=2) + "\n")
print(f"wrote {BUILD / 'data' / 'lifecycle.json'}")
