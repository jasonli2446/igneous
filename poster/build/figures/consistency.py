"""§3 figure: one record deleted, before and after, on the synthetic student's real graph.

Reads `igneous_persona_poster` read-only (psql, default_transaction_read_only=on) through consistency.sql, applies the
deletion rule to one email without deleting anything, and writes figures/consistency.svg (11.8 x 6.8 in) and
data/consistency.json (every value drawn, with the query it came from).

The rule (migrations 0012 and 0020; graph/spine.py settle): deleting a record R runs the trigger
`source_items_take_derived`, cascades R's support rows, and the spine's next `settle` deletes what lost its support.
A node stays while node_held(n, R); an edge stays while edge_backed(e, e.source_item_id, R) and both its ends stay.
The script decides each drawn element from its counts (spine_node_support, spine_edge_support, edge_evidence,
source_item_id, all excluding R) and asserts the database's own functions agree.

    vc11/venv/bin/python build/figures/consistency.py
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD / "lib"))

import style as S  # noqa: E402
from measure import width  # noqa: E402
from paths import REPO  # noqa: E402
from svg import Svg  # noqa: E402

DB = "igneous_persona_poster"
# The record: Ruth Adeyemi's email introducing the student to Owen Brandt of Northwind Robotics (6 Nov 2024).
XID = "mira/Archive/cur/1730927100.M3482140P65448.mira-laptop,S=1081:2,S"
SVG_OUT = HERE / "consistency.svg"
JSON_OUT = BUILD / "data" / "consistency.json"
W_IN, H_IN = 11.8, 6.8
PG = {"PGPASSWORD": "igneous", "PGOPTIONS": "-c default_transaction_read_only=on"}


# --- data ----------------------------------------------------------------------------------------------------------

def psql(sql: str, **vars_) -> str:
    args = ["psql", "-X", "-q", "-At", "-h", "localhost", "-U", "igneous", "-d", DB, "-v", "ON_ERROR_STOP=1"]
    for k, v in vars_.items():
        args += ["-v", f"{k}={v}"]
    out = subprocess.run(args + ["-f", "-"], input=sql, capture_output=True, text=True,
                         env={**os.environ, **PG}, check=True)
    return out.stdout.strip()


# derive_introductions' own query (api/igneous/graph/history.py INTRODUCTIONS_SQL) as a SELECT, with the record's
# SENT and RECEIVED links left out: what a build that never had the record would infer.
INTRODUCTIONS_WITHOUT = """
WITH raw AS (
  SELECT dst AS msg, src AS node, true AS is_sender, valid_from AS at, source_item_id AS sid
  FROM edges WHERE type = 'SENT' AND valid_from IS NOT NULL AND source_item_id IS DISTINCT FROM :rid
  UNION ALL SELECT src, dst, false, valid_from, source_item_id FROM edges
  WHERE type = 'RECEIVED' AND valid_from IS NOT NULL AND source_item_id IS DISTINCT FROM :rid
), parts AS MATERIALIZED (
  SELECT r.msg, COALESCE(c.canonical_id, r.node) AS person, bool_or(r.is_sender) AS is_sender,
         min(r.at) AS at, min(r.sid) FILTER (WHERE r.is_sender) AS sid
  FROM raw r LEFT JOIN canonical c ON c.node_id = r.node GROUP BY r.msg, COALESCE(c.canonical_id, r.node)
), sizes AS MATERIALIZED (
  SELECT msg, count(*) AS n, count(*) FILTER (WHERE is_sender) AS senders, min(at) AS at FROM parts GROUP BY msg
), eligible AS MATERIALIZED (SELECT id FROM nodes WHERE COALESCE(props->>'kind', '') <> 'service'
), cand AS MATERIALIZED (
  SELECT a.person AS a, b.person AS b, c.person AS c, a.msg, z.at, a.sid
  FROM sizes z JOIN parts a ON a.msg = z.msg AND a.is_sender JOIN parts b ON b.msg = z.msg AND NOT b.is_sender
  JOIN parts c ON c.msg = z.msg AND NOT c.is_sender AND c.person > b.person
  WHERE z.senders = 1 AND z.n BETWEEN 3 AND 4
    AND b.person IN (SELECT id FROM eligible) AND c.person IN (SELECT id FROM eligible)
), pm AS MATERIALIZED (
  SELECT p.msg, p.person AS b, q.person AS c, z.at, z.n FROM parts p
  JOIN parts q ON q.msg = p.msg AND q.person > p.person JOIN sizes z ON z.msg = p.msg
  WHERE p.person IN (SELECT b FROM cand) AND q.person IN (SELECT c FROM cand)
), firsts AS (
  SELECT DISTINCT ON (x.b, x.c) x.* FROM cand x
  WHERE NOT EXISTS (SELECT 1 FROM pm WHERE pm.b = x.b AND pm.c = x.c AND pm.at < x.at)
    AND EXISTS (SELECT 1 FROM pm WHERE pm.b = x.b AND pm.c = x.c AND pm.n <= 4 AND pm.at > x.at
                AND pm.at <= x.at + make_interval(days => 180)
                AND NOT EXISTS (SELECT 1 FROM parts r WHERE r.msg = pm.msg AND r.person = x.a))
  ORDER BY x.b, x.c, x.at, x.msg)
SELECT coalesce(json_agg(json_build_array(least(b, c), greatest(b, c)) ORDER BY b, c), '[]') FROM firsts;
"""


def load() -> dict:
    d = json.loads(psql((HERE / "consistency.sql").read_text(), xid=XID))
    assert d["read_only"] == "on" and d["record"], d.get("record")
    rid = d["record"]["id"]
    d["introductions_with"] = json.loads(psql(INTRODUCTIONS_WITHOUT, rid=-1))
    d["introductions_without"] = json.loads(psql(INTRODUCTIONS_WITHOUT, rid=rid))
    d["commit"] = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                                 capture_output=True, text=True, check=True).stdout.strip()
    return d


RECORD_TYPES = {"Message", "Thread", "Event", "File", "Folder", "Place"}
KEPT = {"spine", "contacts", "github", "linkedin", "spine-quoted", "spine-inferred", "user"}  # 0012: trigger skips


def whole_graph_effect(rid: int) -> tuple[set, set, dict]:
    """Everything deleting record `rid` would take, over the whole graph, simulated in memory step by step as the
    database does it: the BEFORE DELETE trigger, the cascade of the record's support rows, then the spine's settle.
    Returns (node ids, edge ids, the size of the graph read)."""
    q = lambda sql: json.loads(psql(f"SELECT coalesce(json_agg(z), '[]') FROM ({sql}) z") or "[]")  # noqa: E731
    nodes = {r["id"]: r for r in q("SELECT id, type, key, source_item_id AS sid FROM nodes")}
    edges = {r["id"]: r for r in q("SELECT id, src, dst, extractor AS ex, source_item_id AS sid FROM edges")}
    nsup, esup, ev = {}, {}, {}
    for r in q("SELECT node_id AS n, source_item_id AS s FROM spine_node_support"):
        nsup.setdefault(r["n"], set()).add(r["s"])
    for r in q("SELECT edge_id AS e, source_item_id AS s FROM spine_edge_support"):
        esup.setdefault(r["e"], set()).add(r["s"])
    for r in q("SELECT edge_id AS e, source_item_id AS s FROM edge_evidence"):
        ev.setdefault(r["e"], []).append(r["s"])
    size = {"nodes": len(nodes), "links": len(edges), "node_support_rows": sum(map(len, nsup.values())),
            "link_support_rows": sum(map(len, esup.values())), "evidence_rows": sum(map(len, ev.values()))}
    adj = {}
    for e in edges.values():
        adj.setdefault(e["src"], set()).add(e["id"])
        adj.setdefault(e["dst"], set()).add(e["id"])
    alive_n, alive_e, cascaded = set(nodes), set(edges), False
    esid = {i: e["sid"] for i, e in edges.items()}

    def sup(table, k):
        return table.get(k, set()) - ({rid} if cascaded else set())

    def backed(e, leaving):  # edge_backed
        rows = ev.get(e, [])
        return ((esid[e] is not None and esid[e] != leaving) or (bool(rows) if leaving is None else
                any(r != leaving for r in rows)) or any(s != leaving for s in sup(esup, e)))

    def held(n, leaving):  # node_held
        nd = nodes[n]
        if (nd["type"] == "Person" and nd["key"] == "me") or any(s != leaving for s in sup(nsup, n)):
            return True
        if nd["type"] in RECORD_TYPES:
            return False
        live = [e for e in adj.get(n, ()) if e in alive_e]
        return (any(edges[e]["ex"] == "user" or edges[e]["ex"].startswith("agent:") for e in live)
                or any(backed(e, leaving) for e in live))

    def drop_node(n):
        alive_n.discard(n)
        alive_e.difference_update(adj.get(n, ()))

    # 1. the trigger: derived edges the record backs alone, then the nodes they reached that nothing else holds
    hit = {i for i, e in edges.items() if e["ex"] not in KEPT and (e["sid"] == rid or rid in ev.get(i, []))}
    for k in ev:
        ev[k] = [r for r in ev[k] if r != rid]
    gone = {e for e in hit if not backed(e, rid)}
    alive_e -= gone
    reached = {edges[e][end] for e in gone for end in ("src", "dst")}
    for e in hit - gone:
        if esid[e] == rid:
            esid[e] = min((r for r in ev.get(e, []) if r is not None), default=None)
    for n in sorted(reached | {i for i, nd in nodes.items() if nd["sid"] == rid}):
        if n in alive_n and not nsup.get(n) and not held(n, rid):
            drop_node(n)
    # 2. the record goes: its support rows cascade (queueing what they supported), its ids become NULL
    cascaded = True
    queued_n = {n for n, s in nsup.items() if rid in s}
    queued_e = {e for e, s in esup.items() if rid in s}
    for e in esid:
        if esid[e] == rid:
            esid[e] = None
    # 3. the spine's settle: queued edges no record supports, then queued nodes nothing holds
    alive_e -= {e for e in queued_e if not sup(esup, e)}
    for n in sorted(queued_n):
        if n in alive_n and not sup(nsup, n) and not held(n, None):
            drop_node(n)
    return set(nodes) - alive_n, set(edges) - alive_e, size


def decide(d: dict) -> tuple[dict, dict]:
    """The rule applied to the counts, excluding the record: {node id: stays}, {edge id: stays}. Asserts the
    database's node_held / edge_backed give the same answers."""
    nodes = {n["id"]: n for n in d["nodes"]}
    edges = {e["id"]: e for e in d["edges"]}
    rid = d["record"]["id"]
    # edges: another record behind it (its own record, an evidence row not from R, or spine support not from R)
    e_backed = {}
    for e in edges.values():
        own = e["own_record"] is not None and e["own_record"] != rid
        e_backed[e["id"]] = own or e["evidence_rows_other"] > 0 or e["support_records_other"] > 0
        assert e_backed[e["id"]] == e["backed_without"], (e["id"], e_backed[e["id"]], e["backed_without"])
    # nodes: the owner, other support, or (not a record type) a backed edge touching it. The drawn subgraph holds
    # every edge of a node that could need one (asserted by the database's node_held below).
    n_stays = {}
    for n in nodes.values():
        held = (n["type"] == "Person" and n["key"] == "me") or n["support_records_other"] > 0
        if not held and n["type"] not in RECORD_TYPES:
            held = n["link_records_other"] > 0
        n_stays[n["id"]] = held
        assert held == n["held_without"], (n["id"], held, n["held_without"])
    e_stays = {i: e_backed[i] and n_stays[e["src"]] and n_stays[e["dst"]] for i, e in edges.items()}
    return n_stays, e_stays


# --- drawing -------------------------------------------------------------------------------------------------------

W, H = W_IN * 72, H_IN * 72
CAP, DESC = 0.727, 0.24          # Inter cap height and descender, in em
TEXTS: list[tuple[str, tuple]] = []   # every string drawn, with its box (for the word count and collision check)
MARKS: list[tuple] = []               # node boxes and link segments (for the collision check)


def text(s: Svg, x, y, t, size, weight=400, fill=S.INK, anchor="start", tag=""):
    w = width(t, size, weight)
    x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
    TEXTS.append((t, (x0, y - CAP * size, x0 + w, y + DESC * size), tag))
    s.text(x, y, t, size=size, weight=weight, fill=fill, anchor=anchor)


R_PERSON, R_YOU = 12, 14       # circles: a person; you
EMAIL_SIDE = 32                 # a solid square in a record-type colour: a record, on the whole poster
CH_SIDE, CH_FILL = 38, "#E6E0D4"  # a chapter: the hero's rounded square (hero_map.py CH_FILL, INK2 2.6, rx 7)


def half(kind):
    return {"person": R_PERSON, "you": R_YOU, "email": EMAIL_SIDE / 2, "chapter": CH_SIDE / 2}[kind]


def boundary(kind, ux, uy):
    """Distance from a mark's centre to its outline along the unit direction (ux, uy)."""
    if kind in ("email", "chapter"):
        return half(kind) / max(abs(ux), abs(uy), 1e-9)
    return half(kind)


def draw_node(s: Svg, kind, x, y, gone=False):
    h = half(kind)
    MARKS.append(("node", (x - h, y - h, x + h, y + h)))
    if kind == "email":
        if gone:
            s.rect(x - h, y - h, 2 * h, 2 * h, fill="none", stroke=S.WRONG, sw=2.6, dash="5 4")
            s.cross(x, y, h * 0.66, stroke=S.WRONG, sw=4)
        else:
            s.rect(x - h, y - h, 2 * h, 2 * h, fill=S.EMAIL)
    elif kind == "chapter":
        s.rect(x - h, y - h, 2 * h, 2 * h, fill=CH_FILL, stroke=S.INK2, sw=2.6, rx=7)
    else:
        s.circle(x, y, h, fill=S.INK if kind == "you" else S.INK2)


def draw_link(s: Svg, a, b, ka, kb, how, gone=False, strands=1):
    """how: 'read' (grey, an arrow from sender to message to recipient) or 'inferred' (the accent)."""
    gap = 5
    (x1, y1), (x2, y2) = a, b
    L = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    ra, rb = boundary(ka, ux, uy) + gap, boundary(kb, ux, uy) + gap
    p, q = (x1 + ux * ra, y1 + uy * ra), (x2 - ux * rb, y2 - uy * rb)
    MARKS.append(("seg", (p, q)))
    if gone:
        s.line(*p, *q, stroke=S.WRONG, sw=3, dash="8 6", cap="butt")
        return
    colour = S.READ if how == "read" else S.INFERRED
    nx, ny = -uy, ux
    if how == "read":
        # stop the shaft short of the arrowhead so its tip, not the line's end, touches the gap
        head = 13
        s.line(p[0], p[1], q[0] - ux * head * 0.6, q[1] - uy * head * 0.6, stroke=colour, sw=S.STROKE, cap="butt")
        back = (q[0] - ux * head, q[1] - uy * head)
        s.path(f"M{q[0]:.2f},{q[1]:.2f} L{back[0] + nx * 6.5:.2f},{back[1] + ny * 6.5:.2f} "
               f"L{back[0] - nx * 6.5:.2f},{back[1] - ny * 6.5:.2f} Z", stroke="none", fill=colour)
        return
    spacing = 4.6
    for i in range(strands):  # one strand per record behind the link
        o = (i - (strands - 1) / 2) * spacing
        sw = S.STROKE if strands == 1 else 2.0
        s.line(p[0] + nx * o, p[1] + ny * o, q[0] + nx * o, q[1] + ny * o, stroke=colour, sw=sw, cap="butt")


# Layout of one panel (x in points across the figure, y within the panel). Both panels use it unchanged.
X_RUTH, X_EMAIL, X_OWEN = 215, 355, 615
X_MID = (X_EMAIL + X_OWEN) / 2
Y_TOP, Y_MID, Y_BOT = 58, 122, 186
POS = {"ruth": (X_RUTH, Y_MID), "email": (X_EMAIL, Y_MID), "owen": (X_OWEN, Y_MID),
       "you": (X_MID, Y_TOP), "chapter": (X_MID, Y_BOT)}
KIND = {"ruth": "person", "email": "email", "owen": "person", "you": "you", "chapter": "chapter"}
PANEL_Y = {"before": 0, "after": 224}
DIVIDER_Y = 216
COUNT_LINE = 26                 # a count's baseline below its name's


def panel(s: Svg, which: str, model: dict):
    y0 = PANEL_Y[which]
    after = which == "after"
    P = {k: (x, y + y0) for k, (x, y) in POS.items()}
    text(s, 0, y0 + 26, "Before" if not after else "After deleting the email", S.CALLOUT, 600, S.INK,
         tag="title")

    for name, (a, b, how, strands) in model["links"].items():
        draw_link(s, P[a], P[b], KIND[a], KIND[b], how, gone=after and not model["link_stays"][name],
                  strands=strands)
    for k in POS:
        draw_node(s, KIND[k], *P[k], gone=after and not model["node_stays"][k])

    lab, small = S.LABEL, S.SMALL
    ex, ey = P["email"]
    rx, ry = P["ruth"]
    ox, oy = P["owen"]
    yx, yy = P["you"]
    cx, cy = P["chapter"]
    mid_oy = ((ox + yx) / 2, (oy + yy) / 2)
    mid_oc = ((ox + cx) / 2, (oy + cy) / 2)
    mid_ec = ((ex + cx) / 2, (ey + cy) / 2)
    m, c = model["labels"], model["counts"]
    # each name where its node has room (Ruth left, Owen right, you above, the chapter below-left, clear of the
    # link that reaches it); after the deletion, what stays keeps its name and gets its count on the next line
    names = {"ruth": (rx - 20, ry + 9, "end"), "owen": (ox + 20, oy + 9, "start"),
             "chapter": (cx - CH_SIDE / 2 - 8, cy + 17, "end")}
    for k, (x, y, anchor) in names.items():
        text(s, x, y, m[k], lab, 500, anchor=anchor, tag=k)
        if after:
            text(s, x, y + COUNT_LINE, c[k], small, 500, S.MUTED, anchor=anchor, tag=k + "_count")
    text(s, yx, yy - 24, m["you"], lab, 500, anchor="middle", tag="you")
    tx, ty = mid_oc[0] + 26, mid_oc[1] + 38
    text(s, tx, ty, m["took_part"], lab, 600, S.INFERRED, tag="took_part")
    if not after:
        text(s, ex - 10, ey - 30, m["email"], lab, 600, S.EMAIL, anchor="end", tag="email")
        text(s, mid_oy[0] + 26, mid_oy[1] - 4, m["introduced"], lab, 600, S.INFERRED, tag="introduced")
        text(s, mid_ec[0] - 44, mid_ec[1] + 12, m["part_of"], lab, 600, S.INFERRED, anchor="end", tag="part_of")
    else:
        text(s, tx, ty + COUNT_LINE, c["took_part"], small, 500, S.MUTED, tag="took_part_count")
        # the key for what went, under the title where the eye goes next: a cross (a node) or a dash (a link)
        ky = y0 + 62
        s.cross(7, ky - 8, 6.5, stroke=S.WRONG, sw=3)
        s.line(22, ky - 8, 52, ky - 8, stroke=S.WRONG, sw=3, dash="8 6", cap="butt")
        MARKS.append(("node", (0, ky - 15, 53, ky - 1)))
        text(s, 62, ky, m["gone"], small, 500, S.WRONG, tag="gone_key")


def check_layout() -> list[str]:
    """Text boxes against each other, against node marks, and against link segments."""
    problems = []
    boxes = [(t, b, tag) for t, b, tag in TEXTS]

    def inter(a, b, pad=2):
        return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])

    for i, (t1, b1, _) in enumerate(boxes):
        if b1[0] < 0 or b1[2] > W or b1[1] < 0 or b1[3] > H:
            problems.append(f"outside the figure: {t1!r} {b1}")
        for t2, b2, _ in boxes[i + 1:]:
            if inter(b1, b2):
                problems.append(f"text/text: {t1!r} {t2!r}")
        for kind, geo in MARKS:
            if kind == "node" and inter(b1, geo, pad=3):
                problems.append(f"text/node: {t1!r} {geo}")
            if kind == "seg" and seg_hits_box(*geo, b1, pad=4):
                problems.append(f"text/link: {t1!r}")
    return problems


def seg_hits_box(p, q, box, pad=0):
    x0, y0, x1, y1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    for i in range(41):
        t = i / 40
        x, y = p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False


def words(strings) -> int:
    return sum(1 for t in strings for w in t.split() if re.search(r"[A-Za-z0-9]", w))


def main():
    d = load()
    n_stays, e_stays = decide(d)
    nodes = {n["id"]: n for n in d["nodes"]}
    edges = {e["id"]: e for e in d["edges"]}
    rid = d["record"]["id"]

    def one(pred, what):
        hits = [x for x in what if pred(x)]
        assert len(hits) == 1, hits
        return hits[0]

    # the elements drawn, found by what they are
    email = one(lambda n: n["type"] == "Message" and n["own_record"] == rid, nodes.values())
    sender_key = d["record"]["from"][0]["email"]
    ruth = one(lambda n: n["type"] == "Person" and n["key"] == sender_key, nodes.values())
    owen = one(lambda n: n["type"] == "Person" and n["key"] == "owen@northwind.example.com", nodes.values())
    you_addr = one(lambda n: n["type"] == "Person" and n["key"] == "mcastellanos@lakeshore.example.edu",
                   nodes.values())
    me = one(lambda n: n["type"] == "Person" and n["key"] == "me", nodes.values())
    chapter = one(lambda n: n["type"] == "Project", nodes.values())
    thread = one(lambda n: n["type"] == "Thread", nodes.values())
    E = lambda t, ex, s_, d_: one(lambda e: e["type"] == t and e["extractor"] == ex and e["src"] == s_["id"]  # noqa
                                  and e["dst"] == d_["id"], edges.values())
    sent = E("SENT", "spine", ruth, email)
    to_you = E("RECEIVED", "spine", email, you_addr)
    to_owen = E("RECEIVED", "spine", email, owen)
    introduced = E("INTRODUCED", "relationship-history", owen, me)
    part_of = E("PART_OF", "threads", email, chapter)
    took_part = E("INVOLVED_IN", "threads", owen, chapter)
    in_thread = E("IN_THREAD", "spine", email, thread)
    drawn_edges = {sent["id"], to_you["id"], to_owen["id"], introduced["id"], part_of["id"], took_part["id"]}
    assert set(edges) - drawn_edges == {in_thread["id"]}, "an edge in the neighbourhood is not accounted for"

    # The figure's story must be what the rule gives. Fail rather than draw something false.
    expect_nodes = {email["id"]: False, thread["id"]: False, ruth["id"]: True, owen["id"]: True,
                    you_addr["id"]: True, me["id"]: True, chapter["id"]: True}
    assert {k: n_stays[k] for k in expect_nodes} == expect_nodes, n_stays
    expect_edges = {sent["id"]: False, to_you["id"]: False, to_owen["id"]: False, introduced["id"]: False,
                    part_of["id"]: False, in_thread["id"]: False, took_part["id"]: True}
    assert {k: e_stays[k] for k in expect_edges} == expect_edges, e_stays
    pair = sorted([owen["id"], me["id"]])
    assert pair in d["introductions_with"] and pair not in d["introductions_without"]
    # and nothing else anywhere in the graph goes with it
    all_gone_n, all_gone_e, graph_size = whole_graph_effect(rid)
    assert all_gone_n == {email["id"], thread["id"]}, all_gone_n
    assert all_gone_e == {k for k, v in expect_edges.items() if not v}, all_gone_e

    took_part_records = sorted({v["record"] for v in took_part["evidence"] if v["record"] is not None})
    assert rid not in took_part_records
    n_owen, n_ruth = owen["support_records_other"], ruth["support_records_other"]
    # The chapter's own records, as the chapters panel prints them (its Project props), less the email: the email is
    # one of them (its "part of" link, asserted above), so a judge reading both panels sees one count for one chapter.
    chapter_records = int(psql("SELECT props->>'records' FROM nodes WHERE id = :cid", cid=chapter["id"]))
    n_chapter = chapter_records - 1
    model = {
        "links": {  # name: (from, to, how, strands = records behind it)
            "sent": ("ruth", "email", "read", 1), "to_you": ("email", "you", "read", 1),
            "to_owen": ("email", "owen", "read", 1), "introduced": ("owen", "you", "inferred", 1),
            "part_of": ("email", "chapter", "inferred", 1),
            "took_part": ("owen", "chapter", "inferred", len(took_part_records)),
        },
        "link_stays": {"sent": e_stays[sent["id"]], "to_you": e_stays[to_you["id"]],
                       "to_owen": e_stays[to_owen["id"]], "introduced": e_stays[introduced["id"]],
                       "part_of": e_stays[part_of["id"]], "took_part": e_stays[took_part["id"]]},
        "node_stays": {"ruth": n_stays[ruth["id"]], "email": n_stays[email["id"]], "owen": n_stays[owen["id"]],
                       "you": n_stays[you_addr["id"]] and n_stays[me["id"]], "chapter": n_stays[chapter["id"]]},
        "labels": {"ruth": "Ruth Adeyemi", "email": "the email", "you": "you", "owen": "Owen Brandt",
                   "chapter": "Northwind chapter", "introduced": "introduced", "took_part": "took part",
                   "part_of": "part of", "gone": "only the email supported it"},
        "counts": {"ruth": f"{n_ruth:,} other records", "owen": f"{n_owen:,} other records",
                   "chapter": f"{n_chapter:,} other records",
                   "took_part": f"{len(took_part_records):,} other records"},
    }
    # the strands drawn for each link are the records behind it: check the single ones really are one record
    for e in (sent, to_you, to_owen, introduced, part_of):
        behind = {e["own_record"]} | {v["record"] for v in (e["evidence"] or [])}
        behind.discard(None)
        assert behind == {rid} and e["support_records"] <= 1, e

    TEXTS.clear()
    MARKS.clear()
    s = Svg(W_IN, H_IN)
    panel(s, "before", model)
    s.line(0, DIVIDER_Y, W, DIVIDER_Y, stroke=S.RULE, sw=S.HAIR)
    panel(s, "after", model)
    tag = f"Synthetic student · {d['records_total']:,} records"
    text(s, W, H - 6, tag, S.TAG, 400, S.MUTED, anchor="end", tag="dataset")
    SVG_OUT.write_text(s.render())

    problems = check_layout()
    n_words = words(t for t, _, _ in TEXTS)
    data = {
        "figure": "consistency", "size_in": [W_IN, H_IN], "words_in_figure": n_words,
        "texts": [t for t, _, _ in TEXTS],
        "conditions": {"database": d["database"], "read_at": d["read_at"], "read_only": d["read_only"],
                       "graph_version": d["graph_version"], "code_commit": d["commit"],
                       "gc_queues_empty_when_read": d["gc_queues_empty"], "records_total": d["records_total"],
                       "how": "psql with PGOPTIONS='-c default_transaction_read_only=on'; nothing was deleted"},
        "query": "build/figures/consistency.sql (neighbourhood, counts, node_held/edge_backed) and "
                 "INTRODUCTIONS_WITHOUT in this script (graph/history.py's query as a SELECT)",
        "record": d["record"],
        "rule": ("node stays while node_held(n, R): owner, or spine_node_support from another record, or (not a "
                 "message/thread/event/file/folder/place) an edge touching it with another record behind it; edge "
                 "stays while edge_backed(e, source_item_id, R): own record is another one, evidence from another "
                 "record, or spine_edge_support from another record; and while both ends stay"),
        "drawn": {
            "nodes": {
                "email": {"node": email, "stays": n_stays[email["id"]], "drawn_as": "blue square; after: dashed, x"},
                "ruth": {"node": ruth, "stays": n_stays[ruth["id"]], "label_after": model["counts"]["ruth"]},
                "owen": {"node": owen, "stays": n_stays[owen["id"]], "label_after": model["counts"]["owen"],
                         "identity_note": f"his identity (address, LinkedIn profile, phone) has "
                                          f"{owen['identity_records_other']} other records in all; the figure "
                                          f"counts the node the email names, as node_held does"},
                "you": {"nodes": [you_addr, me], "stays": model["node_stays"]["you"],
                        "note": "the owner: the address the email went to and 'me' (identity head)"},
                "chapter": {"node": chapter, "stays": n_stays[chapter["id"]],
                            "label_after": model["counts"]["chapter"],
                            "count_is": "distinct records behind the links that touch it, the email excluded"},
            },
            "edges": {k: {"edge": e, "stays": e_stays[e["id"]]} for k, e in
                      (("sent", sent), ("to_you", to_you), ("to_owen", to_owen), ("introduced", introduced),
                       ("part_of", part_of), ("took_part", took_part))},
            "took_part_strands": {"records": took_part_records, "evidence": took_part["evidence"]},
        },
        "also_goes_not_drawn": {"thread": thread, "in_thread": in_thread,
                                "why": "the email's one-message conversation (a Thread node) and its IN_THREAD link"},
        "whole_graph_check": {
            "what": "the trigger, the cascade and the spine's settle simulated in memory over every node, link, "
                    "support row and evidence row of the graph, deleting nothing",
            "graph_read": graph_size,
            "nodes_gone": sorted(all_gone_n), "links_gone": sorted(all_gone_e),
            "result": "exactly the drawn elements that go, plus the email's thread and its IN_THREAD link",
        },
        "rebuild_check": {
            "what": "derive_introductions' query run as a SELECT with and without the email's SENT/RECEIVED links",
            "pairs_with": d["introductions_with"], "pairs_without": d["introductions_without"],
            "owen_you_pair": pair,
            "result": "the introduced link exists only with the email: a build without it would not infer it",
        },
        "values_drawn": {
            model["counts"]["ruth"]: {"value": n_ruth, "from": f"spine_node_support rows of node {ruth['id']} "
                                 f"({ruth['key']}) from records other than {rid}", "by_source": ruth["other_by_source"]},
            model["counts"]["owen"]: {"value": n_owen, "from": f"spine_node_support rows of node {owen['id']} "
                                  f"({owen['key']}) from records other than {rid}", "by_source": owen["other_by_source"]},
            model["counts"]["chapter"]: {"value": n_chapter, "from": f"node {chapter['id']} ({chapter['name']}) "
                                 f"props.records = {chapter_records} (as the chapters panel prints it), less the email "
                                 f"{rid}, which is one of them", "records_behind_its_links_other":
                                 chapter["link_records_other"]},
            model["counts"]["took_part"] + " (and as many strands)": {"value": len(took_part_records), "from": f"edge_evidence rows of "
                                                f"link {took_part['id']} (INVOLVED_IN, threads)",
                                                "records": took_part_records},
            tag: {"value": d["records_total"], "from": "SELECT count(*) FROM source_items"},
            "crossed / dashed": "elements whose only record is the email (stays = false above)",
        },
        "layout_problems": problems,
    }
    JSON_OUT.parent.mkdir(parents=True, exist_ok=True)
    JSON_OUT.write_text(json.dumps(data, indent=2, default=str, ensure_ascii=False))
    print(f"wrote {SVG_OUT} and {JSON_OUT}; {n_words} words")
    for p in problems:
        print("  LAYOUT:", p)
    assert n_words <= 50, n_words


if __name__ == "__main__":
    main()
