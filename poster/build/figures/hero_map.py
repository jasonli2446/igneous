"""Hero figure: the map. The synthetic student's knowledge graph around its owner, every line drawn by how it is
known (read straight from a record, or inferred by a rule), and one inferred link opened to the records it cites.

    cd poster2/build && ../vc11/venv/bin/python figures/hero_map.py

Reads igneous_persona_poster read-only (hero_map_data.py); writes figures/hero_map.svg (43.4 x 11.2 in) and
data/hero_map.json (every value drawn, with its query)."""
import json
import math
import re
import sys
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD / "lib"))
sys.path.insert(0, str(HERE))

import measure  # noqa: E402
import style as S  # noqa: E402
import svg  # noqa: E402
import hero_school  # noqa: E402
from hero_map_data import gather  # noqa: E402

W_IN, H_IN = 43.4, 11.2
ZONE = ZoneInfo("America/New_York")  # the persona's zone: its chat-day titles carry these dates

# ==============================================================================================================
# the model: what the map draws, straight from the queries
# ==============================================================================================================
data = gather()
rows = {k: v["rows"] for k, v in data.items()}

owner = rows["owner"][0]
orgs = {o["id"]: o for o in rows["orgs"]}
projects = {p["id"]: p for p in rows["projects"]}
registry = {r["key"]: r for r in rows["registry"]}
chapters = {pid: p for pid, p in projects.items() if p["derived"] == "threads"}
roles = {pid: p for pid, p in projects.items() if p["derived"] == "backbone" and p["kind"] == "role"}
org_of_thread = {o["thread"]: oid for oid, o in orgs.items()}      # an org's own Project -> the org
assert len(chapters) == 14 and len(roles) == 2 and len(orgs) == 3


def months(a: str, b: str) -> str:
    """'Apr–Jun 2026', or 'Dec 2024–Jan 2025' across a new year: the months a chapter was found in."""
    s, e = (datetime.fromisoformat(x).astimezone(ZONE) for x in (a, b))
    if (s.year, s.month) == (e.year, e.month):
        return f"{s:%b %Y}"
    return f"{s:%b}–{e:%b %Y}" if s.year == e.year else f"{s:%b %Y}–{e:%b %Y}"


for pid, c in chapters.items():
    reg = registry[c["key"]]
    c["term"] = c["name"].split(" · ")[0]
    c["origin"] = reg["origin"]
    c["is_class"] = reg["anchor"] == "course"
    c["months"] = months(reg["span_start"], reg["span_end"]) if reg["span_start"] else None
    c["display"] = c["term"] if (c["is_class"] or not c["months"]) else f"{c['term']} · {c['months']}"

placements = rows["placements"]
you_org = [r for r in rows["you_org_links"] if r["extractor"] == "profile"]   # read from your LinkedIn
people_links = rows["people_links"]
people = {}
for link in people_links:
    people.setdefault(link["src"], {"id": link["src"], "name": link["person"], "key": link["person_key"]})
    link["kind"] = ("direct" if link["direct"] else "mentions") if link["type"] == "INVOLVED_IN" else "mentioned"

opened = rows["opened"][0]
opened_records = rows["opened_records"]
chat_days = rows["iceland_chat_days"]
contrast_rows = rows["contrast"]
verdict = next(v for v in rows["verdicts"] if v["src_key"] == "Person:" + opened["person_key"]
               and v["dst_key"] == "Project:" + opened["chapter_key"])
assert verdict["source"] == "evidence" and verdict["verdict"] == "keep"
tag = rows["tag"][0]

CH = {(c["term"] if c["is_class"] else c["display"]): pid for pid, c in chapters.items()}
ORG = {o["name"]: oid for oid, o in orgs.items()}
ROLE = {r["name"]: rid for rid, r in roles.items()}
FIRST = {pid: p["name"].split()[0] for pid, p in people.items()}
PERSON = {}
for pid, p in sorted(people.items()):
    k = FIRST[pid]
    if k == "Alex":  # two different people named Alex Chen, kept apart by the resolver
        k = "Alex@school" if "lakeshore" in p["key"] else "Alex@work"
    assert k not in PERSON, k
    PERSON[k] = pid
PERSON_KEY = {pid: k for k, pid in PERSON.items()}
OPENED_PERSON = next(pid for pid, p in people.items() if p["key"] == opened["person_key"])
OPENED_CHAPTER = next(pid for pid, c in chapters.items() if c["key"] == opened["chapter_key"])
CONTRAST_PERSON = PERSON["Ama"]
assert contrast_rows[0]["person"] == people[CONTRAST_PERSON]["name"]

# ==============================================================================================================
# shapes
# ==============================================================================================================
fig = svg.Svg(W_IN, H_IN)
W, H = fig.w, fig.h

R_YOU, R_PERSON, R_ORG, R_ROLE = 27.0, 10.5, 25.0, 18.0
CH_FILL = "#E6E0D4"


def side(records: int) -> float:
    """A chapter's square: its area is proportional to its records."""
    return 8.0 * math.sqrt(records)


shape = {owner["id"]: ("you", R_YOU)}
for oid in orgs:
    shape[oid] = ("org", R_ORG)
for pid, c in chapters.items():
    shape[pid] = ("orgchapter" if pid in org_of_thread else "chapter", side(c["records"]))
for rid in roles:
    shape[rid] = ("role", R_ROLE)
for pid in people:
    shape[pid] = ("person", R_PERSON)


def boundary(node, ux, uy) -> float:
    """Distance from a node's centre to its outline along the unit direction (ux, uy)."""
    kind, size = shape[node]
    if kind in ("chapter", "orgchapter"):
        return (size / 2) / max(abs(ux), abs(uy), 1e-9)
    if kind == "role":
        return size / max(abs(ux) + abs(uy), 1e-9)
    if kind == "org":
        return size * 0.93
    return size


def extent(node) -> float:
    kind, size = shape[node]
    return size / 2 if kind in ("chapter", "orgchapter") else size


# ==============================================================================================================
# layout: you at the centre; the school to the left; the employer above right; the chapters under nothing below
# right, on spokes from you; the key, the opened link and its contrast in the right-hand column
# ==============================================================================================================
pos = {}
YOU = (1300.0, 400.0)
NW = (1635.0, 268.0)
CX0, CX1 = 2425.0, 3108.0          # the right-hand column
pos[owner["id"]] = YOU
pos[ORG["Harbor Street Coffee"]] = (1075.0, 128.0)
nw_chapter = next(pid for pid in chapters if pid in org_of_thread)
pos[nw_chapter] = NW
pos[ORG["Northwind Robotics"]] = NW


def arc_point(c, rx, ry, deg):
    t = math.radians(deg)
    return c[0] + rx * math.cos(t), c[1] - ry * math.sin(t)


# the employer: Northwind Robotics drawn with its own chapter (the app draws the org standing for it), its two
# roles read from LinkedIn, Heron under the internship, and the people on both the hiring and Heron
pos[ROLE["Software Engineering Intern"]] = (1890.0, 140.0)
pos[ROLE["Software Engineer"]] = (1800.0, 405.0)
pos[CH["Heron · May–Jul 2025"]] = (2230.0, 95.0)
for i, name in enumerate(["Priya", "Owen", "Jonah", "Alex@work"]):
    pos[PERSON[name]] = (2085.0 + (28.0 if i % 2 else 0.0), 215.0 + 58.0 * i)
for name, xy in {"Lucia": (1560.0, 100.0), "Elena": (1680.0, 60.0), "Roberto": (1745.0, 145.0)}.items():
    pos[PERSON[name]] = xy

# under nothing: three chapters on spokes from you
FREE = ["Lisbon · Jan–Mar 2025", "Tidepool", "Iceland · Apr–Jun 2026"]
pos[CH["Lisbon · Jan–Mar 2025"]] = (1530.0, 652.0)
pos[CH["Tidepool"]] = (1862.0, 738.0)
pos[CH["Iceland · Apr–Jun 2026"]] = (2228.0, 585.0)
for name, xy in {"Dana": (1990.0, 662.0), "Sofia": (1705.0, 582.0),
                 "Theo": (2226.0, 462.0), "Ama": (2352.0, 545.0), "Hannah": (2035.0, 788.0),
                 "Nico": (1745.0, 790.0)}.items():
    pos[PERSON[name]] = xy

# The school: its classes on a ring around the university, every class joined to it (the placement). The ring's
# order makes each classmate's classes a run of neighbours, so each classmate sits just outside the classes it links;
# a seeded search (hero_school.py) then makes small moves to keep lines short and crossings few.
CLASSES = [c for c, pid in CH.items() if chapters[pid]["is_class"]]
RING = ["ENVS 410", "PHIL 220", "STAT 315", "CS 452", "CS 375", "CS 481", "CS 341", "CS 362", "ENVS 210"]
assert sorted(RING) == sorted(CLASSES)
LAKE = (625.0, 365.0)
RX, RY = 335.0, 228.0
ring_deg = {c: 70.0 + 32.0 * i for i, c in enumerate(RING)}
CLASSMATES = sorted({PERSON_KEY[l["src"]] for l in people_links if chapters[l["dst"]]["is_class"]}
                    - {"Dana"})                                       # Dana sits with the chapters under nothing
classes_of = {}
for l in people_links:
    if chapters[l["dst"]]["is_class"]:
        classes_of.setdefault(PERSON_KEY[l["src"]], []).append(chapters[l["dst"]]["term"])
start_pos = {"Lakeshore": LAKE, **{c: arc_point(LAKE, RX, RY, ring_deg[c]) for c in RING}}
same_run = {}
for n in CLASSMATES:
    if n == "Rafael":
        continue
    degs = sorted(ring_deg[c] for c in classes_of[n])
    span = degs[-1] - degs[0]
    deg = (degs[0] + degs[-1]) / 2
    k = same_run.setdefault(tuple(degs), 0)
    same_run[tuple(degs)] += 1
    deg += (k - 0.5) * 12.0 if len(degs) == 1 and k else 0.0
    rf = 1.28 + span / 140.0                                          # a longer run sits further out
    start_pos[n] = arc_point(LAKE, RX * rf, RY * rf, deg)
start_pos["Rafael"] = (930.0, 760.0)
fixed = {"you": YOU, "Harbor": pos[ORG["Harbor Street Coffee"]], "Dana": pos[PERSON["Dana"]],
         **{c: pos[CH[c]] for c in FREE}}
school_links = [("you", "Harbor")]
for l in people_links:
    who, ch = PERSON_KEY[l["src"]], chapters[l["dst"]]
    if ch["is_class"] or who in CLASSMATES:
        school_links.append((who, ch["term"] if ch["is_class"] else ch["display"]))
SCHOOL_SEED = 11
placed_school, school_crossings, _ = hero_school.layout(
    fixed=fixed, classes={c: side(chapters[CH[c]]["records"]) for c in CLASSES}, people=CLASSMATES,
    links=school_links, hub="Lakeshore", hub_link="you", region=(40.0, 70.0, 1190.0, 792.0),
    hub_box=(560.0, 300.0, 690.0, 430.0), start=start_pos, seed=SCHOOL_SEED, iters=12000, step0=30.0,
    temp0=120.0, anchor=0.02, boxes={"Rafael": (700.0, 660.0, 1320.0, 792.0)})
pos[ORG["Lakeshore University"]] = placed_school["Lakeshore"]
for c in CLASSES:
    pos[CH[c]] = placed_school[c]
for n in CLASSMATES:
    pos[PERSON[n]] = placed_school[n]
assert all(p in pos for p in people), [people[p]["name"] for p in people if p not in pos]

# ==============================================================================================================
# lines: every stored link the map shows, styled by how it is known
# ==============================================================================================================
drawn_as = {o["thread"]: oid for oid, o in orgs.items() if o["thread"] not in chapters}  # org's Project -> org
lines = []   # (a, b, style, row)
for r in you_org:
    lines.append((owner["id"], ORG[r["org"]], "read", r))
for p in placements:
    lines.append((p["src"], drawn_as.get(p["dst"], p["dst"]), "read" if p["extractor"] == "profile" else "inferred", p))
for link in people_links:
    st = {"direct": "settled", "mentions": "inferred", "mentioned": "mentioned"}[link["kind"]]
    lines.append((link["src"], link["dst"], "opened" if link["id"] == opened["id"] else st, link))

LINE = {
    "read": dict(stroke=S.READ, sw=3.4),
    "inferred": dict(stroke=S.INFERRED, sw=2.0),
    "settled": dict(stroke=S.INFERRED, sw=5.0),
    "mentioned": dict(stroke=S.INFERRED, sw=3.4, dash="0.01 9"),
    "opened": dict(stroke=S.INFERRED, sw=7.0),
}
SPOKE = dict(stroke=S.FAINT, sw=2.2)


def ends(a, b, pad=3.0):
    (x0, y0), (x1, y1) = pos[a], pos[b]
    d = math.hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / d, (y1 - y0) / d
    ra, rb = boundary(a, ux, uy) + pad, boundary(b, -ux, -uy) + pad
    return (x0 + ux * ra, y0 + uy * ra), (x1 - ux * rb, y1 - uy * rb)


spokes = [(owner["id"], CH[c]) for c in FREE]
segments = [ends(a, b, 0) for a, b, _, _ in lines] + [ends(a, b, 0) for a, b in spokes]

# ==============================================================================================================
# text: fixed blocks first (key, callouts, tag), then term labels and node labels where they collide least
# ==============================================================================================================
TEXT = []        # (x, y, text, size, weight, fill, anchor, italic, kind) ; kind: name | words | tag
obstacles = []   # rectangles labels must avoid
marks = []       # extra drawing for the key and the callouts: (fn, args)


def balanced(text, size, max_w, weight=400, italic=False):
    """Lines no wider than max_w, as even in length as the words allow."""
    lines = measure.wrap(text, size, max_w, weight)
    if len(lines) < 2:
        return lines
    words = text.split()
    best = None
    def splits(ws, k):
        if k == 1:
            yield [ws]
            return
        for i in range(1, len(ws)):
            for rest in splits(ws[i:], k - 1):
                yield [ws[:i]] + rest
    for parts in splits(words, len(lines)):
        ls = [" ".join(p) for p in parts]
        widths = [measure.width(l, size, weight, italic=italic) for l in ls]
        if max(widths) <= max_w and (best is None or max(widths) < best[0]):
            best = (max(widths), ls)
    return best[1] if best else lines


def put(x, y, s, size, weight=400, fill=S.INK, anchor="start", italic=False, kind="words"):
    TEXT.append((x, y, s, size, weight, fill, anchor, italic, kind))
    w = measure.width(s, size, weight, italic=italic)
    x0 = x - (w if anchor == "end" else w / 2 if anchor == "middle" else 0)
    return (x0, y - size * 0.8, x0 + w, y + size * 0.25)


# --- the key (top of the right-hand column) ----------------------------------------------------------------------
KEY_Y = 36.0
key_lines = [("read", "read from a record"), ("inferred", "inferred by a rule"),
             ("settled", "settled by its records"), ("mentioned", "only mentioned")]
key_rows = [(0, 0), (0, 1), (1, 0), (1, 1)]   # (row, column)
KEY_SAMPLE, KEY_GAP = 58.0, 12.0
KEY_COL2 = KEY_SAMPLE + KEY_GAP + max(measure.width(w, S.SMALL) for (_, w), (_, c) in zip(key_lines, key_rows)
                                      if c == 0) + 30
assert CX0 + 6 + KEY_COL2 + KEY_SAMPLE + KEY_GAP + max(measure.width(w, S.SMALL) for (_, w), (_, c)
                                                      in zip(key_lines, key_rows) if c == 1) <= CX1
for (st, words), (r, c) in zip(key_lines, key_rows):
    kx, ky = CX0 + 6 + c * KEY_COL2, KEY_Y + r * 38
    marks.append(("keyline", (kx, ky, st)))
    obstacles.append(put(kx + KEY_SAMPLE + KEY_GAP, ky + 8, words, S.SMALL, 400, S.INK2))
shape_key = [[("person", "person"), ("org", "organization"), ("role", "role")],
             [("chapter", "chapter, area = records")]]
sy = KEY_Y + 2 * 38 + 8
for row in shape_key:
    sx = CX0 + 6
    for kind, words in row:
        marks.append(("keyshape", (kind, sx + 14, sy)))
        b = put(sx + 38, sy + 8, words, S.SMALL, 400, S.INK2)
        sx = b[2] + 30
    sy += 40
obstacles.append((CX0 - 10, KEY_Y - 26, CX1, sy - 20))
key_bottom = sy - 20

# --- the contrast: someone only mentioned in the same chapter (under the key, beside her) -------------------
contrast = {"person": contrast_rows[0]["person"], "why": contrast_rows[0]["props"]["why"],
            "records": [(r["source"], r["local_day"], r["title"]) for r in contrast_rows]}
n_emails = sum(1 for r in contrast_rows if r["source"] == "email")
assert n_emails == len(contrast_rows) == contrast_rows[0]["props"]["items"]
ct_lines = [(f"{contrast['person']}: mentioned in it, not part of it", S.CALLOUT, 700, S.INK)]
ct_y = None  # set beside her, once the panel's top is known
# --- the opened link: a callout panel at the foot of the column -----------------------------------------------
PAD = 30.0
x = CX0 + PAD
INNER = CX1 - CX0 - 2 * PAD
title = f"{opened['person']} took part in the Iceland trip"
why = opened["props"]["why"]
title_lines = balanced(title, S.CALLOUT, INNER, 700)
why_lines = balanced(f"“{why}”", S.LABEL, INNER, 400, italic=True)
panel_h = (PAD + 24 + len(title_lines) * S.CALLOUT * 1.22 + 2 + len(why_lines) * S.LABEL * 1.25 + 14
           + S.SMALL * 1.55 + S.LABEL * 1.75 + S.LABEL * 1.5 + 26)
panel_bottom = H - 8
panel_top = panel_bottom - panel_h
y = panel_top + PAD + 24
for ln in title_lines:
    put(x, y, ln, S.CALLOUT, 700, S.INK)
    y += S.CALLOUT * 1.22
y += 2
for ln in why_lines:
    put(x, y, ln, S.LABEL, 400, S.INK2, italic=True)
    y += S.LABEL * 1.25
y += 14
n_cited = len(opened_records)
assert {r["source"] for r in opened_records} == {"takeout_chat"}
put(x, y, f"the {n_cited} chat days it cites", S.SMALL, 400, S.MUTED)
y += S.SMALL * 1.55
# every record it cites, oldest first: a square in its record type's colour, and its day (the month when it changes)
rec_rows = []
rx_, last_month = x, None
for rec in sorted(opened_records, key=lambda r: r["local_day"]):
    day = datetime.strptime(rec["local_day"], "%Y-%m-%d")
    name = re.sub(r",\s*\d{4}-\d{2}-\d{2}$", "", rec["title"])          # the chat's name; its day is the date
    assert rec["title"] == f"{name}, {rec['local_day']}", rec["title"]
    label = f"{day:%b} {day.day}" if day.month != last_month else f"{day.day}"
    last_month = day.month
    rec_rows.append((rx_, y, S.RECORD_TYPE[rec["source"]][1]))
    b_ = put(rx_ + 32, y, label, S.LABEL, 500, S.INK2, kind="name")
    rx_ = b_[2] + 24
assert rx_ < CX1 - PAD, rx_
y += S.LABEL * 1.75
BADGE = "Settled by its records"
badge_w = measure.width(BADGE, S.SMALL, 600) + 36
badge = (x, y - 30, badge_w, 42)
put(x + 18, y, BADGE, S.SMALL, 600, S.INK2)
put(x + badge_w + 20, y, "in the app’s Why? panel", S.SMALL, 400, S.MUTED, italic=True)
obstacles.append((CX0 - 10, panel_top - 10, CX1, panel_bottom + 10))

ct_y = min(pos[CONTRAST_PERSON][1] - 92.0, panel_top - 58.0)
cy = ct_y
for t, size, wt, fill in ct_lines:
    for ln in balanced(t, size, CX1 - CX0 - 20, wt):
        put(CX0 + 6, cy, ln, size, wt, fill)
        cy += size * 1.24
ct_bottom = cy - S.CALLOUT * 0.9
obstacles.append((CX0 - 10, ct_y - 34, CX1, ct_bottom + 12))

# --- the leaders: from the opened line to the panel, and from her to the contrast ---------------------------------
def bezier(c, n=40):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = c
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, cc, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        out.append((a * x0 + b * x1 + cc * x2 + d * x3, a * y0 + b * y1 + cc * y2 + d * y3))
    return out


_p, _q = ends(OPENED_PERSON, OPENED_CHAPTER)
LEAD_FROM = (_p[0] + (_q[0] - _p[0]) * 0.45, _p[1] + (_q[1] - _p[1]) * 0.45)
lead_y = max(panel_top + 70, LEAD_FROM[1] + 70)
LEADER = [LEAD_FROM, (LEAD_FROM[0] + 110, LEAD_FROM[1] + 60), (CX0 - 140, lead_y), (CX0, lead_y)]
ama = pos[CONTRAST_PERSON]
CT_LEADER = [(ama[0] + R_PERSON + 6, ama[1] - 6), (CX0 - 6, ct_y - 9)]
leader_pts = bezier(LEADER)
segments += list(zip(leader_pts, leader_pts[1:])) + [tuple(CT_LEADER)]

# --- the dataset tag (top left) ------------------------------------------------------------------------------
tag_text = f"Synthetic student · {tag['records']:,} records · AI model off"
obstacles.append(put(30, 34, tag_text, S.TAG, 400, S.MUTED, kind="tag"))

# --- node labels ------------------------------------------------------------------------------------------------
labels = {owner["id"]: [("you", 36, 700, S.INK)]}
for oid, o in orgs.items():
    labels[oid] = [(o["name"], 27, 700, S.INK)]   # an org drawn with its own chapter keeps the org's name alone
for pid, c in chapters.items():
    if pid not in org_of_thread:
        labels[pid] = [(c["term"] if c["is_class"] else c["display"], S.LABEL, 600, S.INK)]
for rid, r in roles.items():
    labels[rid] = [(r["name"], S.LABEL, 400, S.INK2)]
LABELLED = {l["src"] for l in people_links if l["type"] == "INVOLVED_IN" and not chapters[l["dst"]]["is_class"]}
LABELLED |= {OPENED_PERSON}          # the contrast callout names the person it points to
for pid in people:
    if pid in LABELLED:
        labels[pid] = [(FIRST[pid], S.LABEL, 400, S.INK2)]


def label_size(rowsl):
    return (max(measure.width(t, s, wt) for t, s, wt, _ in rowsl) + 2, sum(s * 1.2 for _, s, _, _ in rowsl))


def seg_rect_len(p, q, r):
    """Length of segment pq inside rectangle r = (x0, y0, x1, y1)."""
    (x0, y0), (x1, y1) = p, q
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, x0 - r[0]), (dx, r[2] - x0), (-dy, y0 - r[1]), (dy, r[3] - y0)):
        if pp == 0:
            if qq < 0:
                return 0.0
            continue
        t = qq / pp
        if pp < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 > t1:
            return 0.0
    return (t1 - t0) * math.hypot(dx, dy)


def overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


node_box = {n: (pos[n][0] - extent(n), pos[n][1] - extent(n), pos[n][0] + extent(n), pos[n][1] + extent(n))
            for n in shape if n in pos}
placed = {}


def candidates(n, w, h):
    x, y = pos[n]
    out = []
    for gap in (7.0, 22.0):
        e = extent(n) + gap
        for dx, dy in ((1, 0), (-1, 0), (0, -1), (0, 1), (1, -1), (-1, -1), (1, 1), (-1, 1)):
            k = (1.0 if shape[n][0] in ("chapter", "orgchapter") else 0.74) if dx and dy else 1.0
            bx = x + e * k if dx > 0 else (x - e * k - w if dx < 0 else x - w / 2)
            by = y - h / 2 if dy == 0 else (y - e * k - h if dy < 0 else y + e * k)
            out.append((bx, by, bx + w, by + h))
    return out


def cost(n, box):
    k = 0.0
    if box[0] < 12 or box[1] < 6 or box[2] > W - 12 or box[3] > H - 6:
        k += 1e7
    for r in obstacles:
        k += overlap(box, r) * 80
    for m, b in placed.items():
        if m != n:
            k += overlap(box, b) * 80
    for m, b in node_box.items():
        if m != n:
            k += overlap(box, (b[0] - 7, b[1] - 7, b[2] + 7, b[3] + 7)) * 50
    for p, q in segments:
        k += seg_rect_len(p, q, box) * 8
    return k


PRIORITY = ([owner["id"]] + list(orgs) + [c for c in chapters if c not in org_of_thread] + list(roles) +
            sorted(LABELLED, key=lambda p: -sum(1 for l in people_links if l["src"] == p)))
for rnd in range(3):  # place, then re-place each label against all the others
    for n in PRIORITY:
        w, h = label_size(labels[n])
        cands = candidates(n, w, h)
        placed[n] = min(cands, key=lambda b: cost(n, b) + cands.index(b) * 3)
for n in PRIORITY:
    yy = placed[n][1]
    for t, s, wt, fill in labels[n]:
        yy += s * 0.93
        TEXT.append((placed[n][0], yy, t, s, wt, fill, "start", False, "name"))
        yy += s * 0.27

# ==============================================================================================================
# drawing
# ==============================================================================================================


def text_el(x, y, s, size, weight, fill, anchor="start", italic=False, halo=None):
    a = (f'x="{x:.2f}" y="{y:.2f}" font-family="Inter, sans-serif" font-size="{size}" font-weight="{weight}" '
         f'text-anchor="{anchor}"')
    if italic:
        a += ' font-style="italic"'
    if halo:
        fig.add(f'<text {a} fill="{halo}" stroke="{halo}" stroke-width="{size * 0.34:.1f}" '
                f'stroke-linejoin="round">{escape(s)}</text>')
    fig.add(f'<text {a} fill="{fill}">{escape(s)}</text>')


def hexagon(cx, cy, r):
    pts = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in range(0, 360, 60)]
    return "M" + " L".join(f"{px:.2f},{py:.2f}" for px, py in pts) + " Z"


def diamond(cx, cy, r):
    return f"M{cx:.2f},{cy - r:.2f} L{cx + r:.2f},{cy:.2f} L{cx:.2f},{cy + r:.2f} L{cx - r:.2f},{cy:.2f} Z"


def draw_shape(kind, x, y, size, ring=False):
    if kind == "you":
        fig.circle(x, y, size, fill=S.INK)
    elif kind == "person":
        if ring:
            fig.circle(x, y, size + 7, fill=S.PAPER, stroke=S.INFERRED, sw=3.5)
        fig.circle(x, y, size, fill=S.INK2)
    elif kind == "org":
        fig.path(hexagon(x, y, size), fill=S.INK2, stroke=S.INK2, sw=1)
    elif kind == "role":
        fig.path(diamond(x, y, size), fill="#FFFFFF", stroke=S.INK2, sw=2.6)
    else:
        if ring:
            fig.rect(x - size / 2 - 8, y - size / 2 - 8, size + 16, size + 16, fill=S.PAPER, stroke=S.INFERRED,
                     sw=3.5, rx=11)
        fig.rect(x - size / 2, y - size / 2, size, size, fill=CH_FILL, stroke=S.INK2, sw=2.6, rx=7)
        if kind == "orgchapter":
            fig.path(hexagon(x, y, R_ORG * 0.78), fill=S.INK2, stroke=S.INK2, sw=1)


# spokes to the chapters under nothing (no stored link: they sit under no organization)
for a, b in spokes:
    p, q = ends(a, b, 4)
    fig.line(*p, *q, stroke=SPOKE["stroke"], sw=SPOKE["sw"])

# lines, the opened one last, over a soft halo
ORDER = ["read", "inferred", "mentioned", "settled", "opened"]
for a, b, st, _ in sorted(lines, key=lambda l: ORDER.index(l[2])):
    p, q = ends(a, b)
    if st == "opened":
        fig.line(*p, *q, stroke=S.INFERRED_TINT, sw=26)
    fig.line(*p, *q, stroke=LINE[st]["stroke"], sw=LINE[st]["sw"], dash=LINE[st].get("dash"))

# nodes
for n, (kind, size) in shape.items():
    if kind == "org" and orgs[n]["thread"] in chapters:
        continue  # drawn inside its own chapter
    draw_shape(kind, *pos[n], size, ring=n in (OPENED_PERSON, OPENED_CHAPTER))

# the callout panel and its leader, from the opened line
fig.circle(*LEAD_FROM, 6.5, fill=S.INK)
fig.path("M{:.1f},{:.1f} C{:.1f},{:.1f} {:.1f},{:.1f} {:.1f},{:.1f}".format(*[v for pt in LEADER for v in pt]),
         stroke=S.INK, sw=S.THIN)
fig.rect(CX0, panel_top, CX1 - CX0, panel_bottom - panel_top, fill=S.TINT, rx=14)
for (rx_, yy, colour) in rec_rows:
    fig.rect(rx_, yy - 20, 22, 22, fill=colour, rx=3)
fig.rect(*badge, fill="#FFFFFF", stroke=S.INK2, sw=1.6, rx=21)
# the contrast's leader, from her
fig.line(*CT_LEADER[0], *CT_LEADER[1], stroke=S.INK, sw=S.THIN)

# the key's marks
for what, args in marks:
    if what == "keyline":
        kx, ky, st = args
        fig.line(kx, ky, kx + KEY_SAMPLE, ky, stroke=LINE[st]["stroke"], sw=LINE[st]["sw"],
                 dash=LINE[st].get("dash"))
    else:
        kind, kx, ky = args
        draw_shape(kind, kx, ky, {"person": R_PERSON, "chapter": 24.0, "org": 13.5, "role": 12.0}[kind])

# text last, each with a halo of the page (none inside the panel)
for (tx, ty, s, size, wt, fill, anchor, italic, kind) in TEXT:
    in_panel = CX0 <= tx <= CX1 and panel_top <= ty <= panel_bottom
    text_el(tx, ty, s, size, wt, fill, anchor, italic, halo=None if in_panel else S.PAPER)

(HERE / "hero_map.svg").write_text(fig.render())

# ==============================================================================================================
# checks: no text on text or on a node, nothing off the page; how many school lines cross
# ==============================================================================================================
def text_box(t):
    tx, ty, s_, size, wt, _f, anchor, italic, _k = t
    w = measure.width(s_, size, wt, italic=italic)
    x0 = tx - (w if anchor == "end" else w / 2 if anchor == "middle" else 0)
    return (x0, ty - size * 0.74, x0 + w, ty + size * 0.2)


boxes_ = [(t[2], text_box(t)) for t in TEXT]
problems = []
for i, (sa, a) in enumerate(boxes_):
    if a[0] < 0 or a[1] < 0 or a[2] > W or a[3] > H:
        problems.append(f"off the page: {sa}")
    for sb, b in boxes_[i + 1:]:
        if overlap(a, b) > 1.0:
            problems.append(f"text on text: {sa!r} / {sb!r}")
    for n, nb in node_box.items():
        if overlap(a, nb) > 1.0:
            problems.append(f"text on a node: {sa!r} / {labels.get(n, [[n]])[0][0]!r}")
assert not problems, problems

school_nodes = {ORG["Lakeshore University"], *[CH[c] for c in CLASSES], *[PERSON[n] for n in CLASSMATES]}
school_lines = [ends(a, b, 0) for a, b, _, _ in lines if a in school_nodes or b in school_nodes]
school_ends = [(a, b) for a, b, _, _ in lines if a in school_nodes or b in school_nodes]


def crossings(segs, ends_):
    n_ = 0
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            if set(ends_[i]) & set(ends_[j]):
                continue
            (p1, p2), (p3, p4) = segs[i], segs[j]
            d = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
            if abs(d) < 1e-9:
                continue
            t = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d
            u = ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / d
            n_ += 0 < t < 1 and 0 < u < 1
    return n_


school_cross = crossings(school_lines, school_ends)
print("checks: no text collisions; school lines:", len(school_lines), "crossings among them:", school_cross)

# ==============================================================================================================
# what was drawn, for the record
# ==============================================================================================================
words = [t for t in TEXT if t[8] == "words"]
names = [t for t in TEXT if t[8] == "name"]
tags = [t for t in TEXT if t[8] == "tag"]


def count(ts):
    return sum(len([w for w in t[2].split() if re.search(r"[A-Za-z0-9]", w)]) for t in ts)


summary = {
    "figure": "hero_map", "size_in": [W_IN, H_IN], "database": "igneous_persona_poster (read-only)",
    "words": {"callouts_key_and_notes": count(words), "names_dates_and_record_titles": count(names),
              "tag": count(tags), "all": count(TEXT)},
    "owner": {"label": "you", "key": owner["key"]},
    "organizations": [{"name": o["name"], "kind": o["kind"]} for o in orgs.values()],
    "you_to_org_links": [{"org": r["org"], "type": r["type"], "how": "read from a record (your LinkedIn)",
                          "why": r["why"], "record": r["source_item_id"]} for r in you_org],
    "chapters": [{"stored_name": c["name"], "shown": "drawn inside the Northwind Robotics node, unlabelled (its own chapter)"
                  if pid in org_of_thread else c["term"] if c["is_class"] else c["display"],
                  "months": c["months"], "records": c["records"], "found": c["origin"],
                  "square_side_pt": round(side(c["records"]), 1)} for pid, c in chapters.items()],
    "roles": [{"name": r["name"], "start": r["start"], "end": r["end_"]} for r in roles.values()],
    "placements": [{"child": p["child"], "parent": p["parent"], "how": "read from a record" if p["extractor"] ==
                    "profile" else "inferred by a rule", "extractor": p["extractor"], "why": p["why"],
                    "cited_records": p["evidence_records"] + (1 if p["source_item_id"] else 0)} for p in placements],
    "people_links": [{"person": l["person"], "chapter": l["chapter"], "type": l["type"], "drawn_as": l["kind"],
                      "why": l["why"], "verdict": l["verdict"], "verified_by": l["verified_by"],
                      "cited_records": l["evidence_records"]} for l in people_links],
    "people_link_counts": {k: sum(1 for l in people_links if l["kind"] == k) for k in ("direct", "mentions", "mentioned")},
    "opened_link": {"sentence": title, "edge": opened["id"], "type": opened["type"], "extractor": opened["extractor"],
                    "why": why, "direct": opened["props"].get("direct"), "verdict": verdict,
                    "records_cited": [{"type": r["source"], "day": r["local_day"], "title": r["title"]}
                                      for r in opened_records],
                    "shown": len(opened_records),
                    "group_chat_days_in_chapter": len(chat_days),
                    "days_she_wrote": sum(1 for d in chat_days if d["dana_wrote"])},
    "contrast_link": contrast,
    "tag": {"text": tag_text, "records": tag["records"], "record_types": tag["record_types"],
            "model_answers_cached": tag["model_answers_cached"], "verify": tag["verify_result"],
            "span": [tag["bulk_first_month"], tag["last_month"]]},
    "people_labelled": sorted(FIRST[p] for p in LABELLED),
    "people_unlabelled": {"classmates": len(CLASSMATES) - 1, "only_mentioned": sorted(
        people[l["src"]]["name"] for l in people_links if l["kind"] == "mentioned")},
    "school_layout": {"ring_order": RING, "seed": SCHOOL_SEED, "lines": len(school_lines),
                      "crossings_among_them": school_cross,
                      "how": "classes on a ring around the university in an order that makes each classmate's "
                             "classes neighbours; a seeded search (hero_school.py) then moved nodes a little "
                             "to shorten lines and avoid crossings"},
    "queries": {k: v["query"] for k, v in data.items()},
}
(BUILD / "data" / "hero_map.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False, default=str))
print("wrote", HERE / "hero_map.svg", "| words:", summary["words"])
