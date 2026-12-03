"""§1 figure: how chapters are found, and the 14 found in the synthetic student's records.

(a) Three small multiples on identical axes. One dot per thing that names the term (a repeating event is one thing),
coloured by record type and stacked per 60-day window; the dashed line is 3x the term's own usual rate, drawn across
the term's own lifetime; the outlined column is its densest 60-day window. Heron bursts; Northwind bursts once its 291
records (its rug, coloured by record type) are counted as 29 things; Tidepool never bursts, and is a chapter because
her LinkedIn projects list names it.
(b) The 14 chapters on one time axis: bar = its span, number = its records, fill = how it was found, grouped by where
the app placed it.

Data: `chapters_data.py` (read-only, the threads stage's own functions) -> data/chapters_query.json.
Run from P/build:  ../vc11/venv/bin/python figures/chapters.py [--refresh]
Writes figures/chapters.svg and data/chapters.json (every value drawn, and the query or function behind it).
"""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BUILD / "lib"))
import style as S  # noqa: E402
from measure import width  # noqa: E402
from paths import API  # noqa: E402
from svg import Svg  # noqa: E402

QUERY = BUILD / "data" / "chapters_query.json"
OUT_SVG = BUILD / "figures" / "chapters.svg"
OUT_JSON = BUILD / "data" / "chapters.json"
W_IN, H_IN = 18.3, 5.4

if "--refresh" in sys.argv or not QUERY.exists():
    env = {**os.environ, "PGOPTIONS": "-c default_transaction_read_only=on"}
    subprocess.run(["uv", "run", "--offline", "python", str(BUILD / "figures" / "chapters_data.py"), str(QUERY)],
                   cwd=str(API), env=env, check=True)
D = json.loads(QUERY.read_text())


def day(s):
    """A stored timestamp's date, in the record's own offset."""
    return dt.datetime.fromisoformat(s).date()


svg = Svg(W_IN, H_IN)
W, H = svg.w, svg.h
boxes = []          # every text's box, to check that none collide or leave the canvas
texts = []          # every text drawn


def text(x, y, s, size, weight=400, fill=S.INK, anchor="start", name=None):
    w = width(s, size, weight)
    x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
    below = 0.22 if any(ch in "gjpqy,;()" for ch in s) else 0.03     # room below the baseline only for descenders
    box = (x0, y - 0.74 * size, x0 + w, y + below * size, name or s)
    boxes.append(box)
    texts.append(s)
    svg.text(x, y, s, size=size, weight=weight, fill=fill, anchor=anchor)
    return box


TYPE_ORDER = ["email", "chat", "calendar", "files", "AI chats", "tasks"]
TYPE_COLOUR = {}
for _src, (_label, _colour) in S.RECORD_TYPE.items():
    TYPE_COLOUR.setdefault(_label, _colour)


def rtype(source):
    return S.RECORD_TYPE[source][0]


def dot(cx, cy, r, label):
    svg.circle(cx, cy, r, fill=TYPE_COLOUR[label], stroke=S.INK2 if label == "tasks" else None, sw=0.8)


# How a chapter was found: its bar's fill in (b), the swatch beside each route caption in (a).
ROUTES = ["burst", "course code", "LinkedIn"]
FILL = {"burst": (S.INFERRED, None, S.PAPER), "course code": (S.INFERRED_TINT, S.INFERRED, S.INK),
        "LinkedIn": (S.READ, None, S.PAPER)}


def swatch(x, ybase, route, w=20, h=15):
    fill, stroke, _ = FILL[route]
    svg.rect(x, ybase - h, w, h, fill=fill, stroke=stroke, sw=1.5 if stroke else 1, rx=2)


TOPROW = 20                       # baseline of the two legends

# ---------------------------------------------------------------------------------------------------------------
# Horizontal layout. (b) is a time axis at S_B points per day, as narrow as its course codes allow (each, 26 pt and
# centred over its bar, clears the next class in its lane); (a) takes the rest.
B_T0, B_T1 = dt.date(2024, 8, 1), dt.date(2026, 10, 31)
S_B = 0.80
BAX1 = W - 4
BAX0 = BAX1 - (B_T1 - B_T0).days * S_B
B_X0 = BAX0 - 10
GUT = 34
A_X0, A_X1 = 0.0, B_X0 - GUT

# ---- (a) small multiples ---------------------------------------------------------------------------------------
A_T0, A_T1 = dt.date(2024, 10, 1), dt.date(2026, 11, 30)   # holds every 60-day column of the three terms
PANEL_GAP = 16
PW = (A_X1 - A_X0 - 2 * PANEL_GAP) / 3
PITCH, DOT_R, YMAX = 8.0, 3.6, 24
TITLE_Y = 50
BASE = 60 + YMAX * PITCH          # zero things
RANGE_A = (A_T1 - A_T0).days


def ax(i, d):
    return A_X0 + i * (PW + PANEL_GAP) + (d - A_T0).days / RANGE_A * PW


def mid(b):
    b0, b1 = dt.datetime.fromisoformat(b["start"]), dt.datetime.fromisoformat(b["end"])
    return (b0 + (b1 - b0) / 2).date()


x = A_X0
for label in TYPE_ORDER:
    dot(x + 6, TOPROW - 7.5, 6, label)
    b = text(x + 16, TOPROW, label, S.SMALL, 400, S.INK2, name=f"legend {label}")
    x = b[2] + 17

TERMS = ["Heron", "Northwind", "Tidepool"]
OUT = {"figure": "chapters", "size_in": [W_IN, H_IN], "meta": D["meta"], "provenance": D["provenance"],
       "sql": D.get("sql", {}),
       "a": {"x_axis": [A_T0.isoformat(), A_T1.isoformat()], "y": "things per 60-day window (one dot per thing)",
             "y_max": YMAX, "dot_order_in_a_column": "record type (" + ", ".join(TYPE_ORDER) + "), then time",
             "terms": {}},
       "b": {"x_axis": [B_T0.isoformat(), B_T1.isoformat()], "points_per_day": S_B, "chapters": [],
             "routes": {}, "groups": {}}}
G = {}
for i, term in enumerate(TERMS):
    t = D["terms"][term]
    things = t["things"]
    px0, px1 = ax(i, A_T0), ax(i, A_T1)
    text(px0, TITLE_Y, term, S.CALLOUT, 700, S.INK, name=f"title {term}")
    svg.line(px0, BASE, px1, BASE, stroke=S.FAINT, sw=S.THIN, cap="butt")
    cols = []
    for b in t["bins"]:
        cx = ax(i, mid(b))
        order = sorted(b["things"], key=lambda k: (TYPE_ORDER.index(rtype(things[k]["source"])), things[k]["date"]))
        for j, k in enumerate(order):
            things[k]["xy"] = (cx, BASE - (j + 0.5) * PITCH)
            dot(*things[k]["xy"], DOT_R, rtype(things[k]["source"]))
        cols.append({"window": [b["start"][:10], b["end"][:10]], "things": len(order), "densest": b["k"] == 0,
                     "dots_bottom_up": [{"date": things[k]["date"][:10], "record_type": rtype(things[k]["source"]),
                                         "source": things[k]["source"], "record_id": things[k]["record_id"]}
                                        for k in order]})
    anchor = next(b for b in t["bins"] if b["k"] == 0)
    n = len(anchor["things"])
    cx = ax(i, mid(anchor))
    top = BASE - n * PITCH
    burst = bool(t["bursts"])
    rect = (cx - DOT_R - 3.5, top - 3.5, 2 * DOT_R + 7, n * PITCH + 3.5)
    if burst:
        svg.rect(*rect, stroke=S.INFERRED, sw=2.5, rx=4)
    else:
        svg.rect(*rect, stroke=S.INK2, sw=2, rx=4, dash="5 4")
    ly = BASE - t["three_x"] * PITCH
    lx0, lx1 = ax(i, day(t["first"])), ax(i, day(t["last"]))
    svg.line(lx0, ly, lx1, ly, stroke=S.INK2, sw=S.THIN, dash="7 5", cap="butt")
    G[term] = dict(cx=cx, top=top, n=n, ly=ly, lx1=lx1, px0=px0, anchor=anchor, burst=burst)
    OUT["a"]["terms"][term] = {
        "columns": cols, "things": len(things), "records": t["records"], "span_days": round(t["span_days"]),
        "first": t["first"][:10], "last": t["last"][:10], "usual_per_60d": round(t["background_per_60d"], 2),
        "three_x": round(t["three_x"], 2), "half_of_all": t["half"], "densest": n,
        "densest_window": [t["densest"]["start"][:10], t["densest"]["end"][:10]],
        "record_types_in_densest": sorted({rtype(s) for s in t["densest"]["sources"]}),
        "source_values_in_densest": t["densest"]["sources"], "burst": burst,
        "bursts_found_by_threads._bursts": t["bursts"], "stage_candidate": t["candidate"]}

for term in TERMS:
    g = G[term]
    text(g["cx"] + DOT_R + 7, g["top"] + 14, str(g["n"]), S.LABEL, 700, S.INFERRED if g["burst"] else S.INK2,
         name=f"n {term}")
    level = "3×" if term == "Northwind" else "3× usual"
    text(g["lx1"], g["ly"] - 7, level, S.SMALL, 400, S.INK2, anchor="end", name=f"level {term}")
    OUT["a"]["terms"][term]["level_label"] = level

# Heron: its column is one 60-day window
g = G["Heron"]
b0 = ax(0, day(g["anchor"]["start"]))
b1 = ax(0, day(g["anchor"]["end"]))
yb = BASE + 9
svg.path(f"M{b0:.1f},{yb - 4:.1f} L{b0:.1f},{yb:.1f} L{b1:.1f},{yb:.1f} L{b1:.1f},{yb - 4:.1f}", stroke=S.INK2,
         sw=S.THIN)
text((b0 + b1) / 2, BASE + 30, "60 days", S.SMALL, 400, S.INK2, anchor="middle", name="60 days")

# Northwind: its 291 records as a rug, coloured by record type; the standup's 226 meetings are one dot
N_ = D["terms"]["Northwind"]
for d, src in zip(N_["record_dates"], N_["record_sources"]):
    xx = ax(1, day(d))
    svg.line(xx, BASE + 3, xx, BASE + 12, stroke=TYPE_COLOUR[rtype(src)], sw=0.7, cap="butt")
standup = N_["repeating"][0]
st = next(th for th in N_["things"] if th["unit"] == standup["unit"])
sx, sy = st["xy"]
svg.circle(sx, sy, DOT_R + 2.7, stroke=S.INK, sw=1.6)
text(ax(1, day(standup["first"])), BASE + 30, f"standup ×{standup['records']}", S.SMALL, 600, S.INK,
     name="standup")
text(sx + DOT_R + 8, sy + 0.727 * S.SMALL / 2 - 2, "= 1 thing", S.SMALL, 400, S.INK, name="1 thing")  # beside the ring
OUT["a"]["terms"]["Northwind"]["rug"] = {"records": len(N_["record_dates"]),
                                         "dates": [d[:10] for d in N_["record_dates"]],
                                         "record_types": [rtype(s) for s in N_["record_sources"]]}
OUT["a"]["terms"]["Northwind"]["standup"] = {**{k: standup[k] for k in ("title", "records", "first", "last",
                                                                         "weekdays")},
                                             "its_one_dot": st["date"][:10]}
OUT["a"]["terms"]["Northwind"]["repeating_things"] = [{k: r[k] for k in ("title", "records", "weekdays")}
                                                      for r in N_["repeating"]]

# captions: the route (its fill, as in (b)), then its numbers
CAP = BASE + 56
H_ = D["terms"]["Heron"]
CAPS = {
    "Heron": ("burst", [f"{len(H_['densest']['sources'])} record types"]),
    "Northwind": ("burst", [f"{N_['records']} records,", f"{len(N_['things'])} things"]),
    "Tidepool": ("LinkedIn", []),
}
for i, term in enumerate(TERMS):
    route, lines = CAPS[term]
    x0 = G[term]["px0"]
    swatch(x0, CAP - 1, route, w=20, h=17)
    text(x0 + 28, CAP, route, S.LABEL, 700, S.INK, name=f"route {term}")
    for k, ln in enumerate(lines):
        text(x0, CAP + 25 * (k + 1), ln, S.SMALL, 400, S.INK2, name=f"cap {term} {k}")
    OUT["a"]["terms"][term]["caption"] = [route] + lines

# ---- (b) the 14 chapters ---------------------------------------------------------------------------------------
def bx(d):
    return BAX0 + (d - B_T0).days * S_B


chapters = {}
for c in D["chapters"]:
    c = dict(c)
    c["short"] = c["name"].split(" · ")[0]
    c["d0"], c["d1"] = day(c["start"]), day(c["end"])
    c["route"] = {"burst": "burst", "name": "course code", "profile": "LinkedIn"}[c["origin"]]
    chapters[c["short"]] = c

# Each group's lanes, in order; a lane's chapters never overlap. Classes are named above their bars (lanes packed so
# that no two names meet) and counted inside; the others are named beside their bars.
GROUPS = [
    ("Lakeshore University", "header", [["CS 341", "CS 362", "CS 452", "CS 481"], ["ENVS 210", "CS 375", "ENVS 410"],
                                        ["STAT 315", "PHIL 220"]]),
    ("Northwind Robotics", "header", [["Northwind"], ["Heron"]]),
    ("on their own", "left", [["Tidepool"], ["Lisbon", "Iceland"]]),
]
assert sorted(s for _, _, lanes in GROUPS for lane in lanes for s in lane) == sorted(chapters), "each chapter once"
for gname, _, lanes in GROUPS:
    for lane in lanes:
        for s in lane:
            assert chapters[s]["group"] == gname, (s, chapters[s]["group"], gname)
        spans = sorted((chapters[s]["d0"], chapters[s]["d1"]) for s in lane)
        assert all(a[1] < b[0] for a, b in zip(spans, spans[1:])), lane

lx = BAX1
for route in reversed(ROUTES):
    lx -= width(route, S.SMALL, 400)
    text(lx, TOPROW, route, S.SMALL, 400, S.INK2, name=f"key {route}")
    lx -= 7 + 20
    swatch(lx, TOPROW - 1, route)
    lx -= 20

BAR = 22
NAMED_LEFT = {"Iceland"}          # its lane is empty before it, and the axis ends soon after it


def chapter_bar(s, y, names_y=None):
    c = chapters[s]
    x0, x1 = bx(c["d0"]), bx(c["d1"])
    fill, stroke, ink = FILL[c["route"]]
    svg.rect(x0, y, x1 - x0, BAR, fill=fill, stroke=stroke, sw=1.5 if stroke else 1, rx=3)
    by = y + BAR / 2 + 0.727 * S.SMALL / 2          # digits centred in the bar
    count = str(c["records"])
    fits = width(count, S.SMALL, 600) + 10 <= x1 - x0
    if s == "Tidepool":
        text(x0 + 9, by, f"Tidepool · {count} records", S.SMALL, 600, ink, name="Tidepool")
        drawn = f"Tidepool · {count} records, inside"
    else:
        if fits:
            text((x0 + x1) / 2, by, count, S.SMALL, 600, ink, anchor="middle", name=f"n {s}")
        if names_y is not None:
            text((x0 + x1) / 2, names_y, s, S.LABEL, 600, S.INK, anchor="middle", name=f"name {s}")
            drawn = f"{s} above, {count} inside"
        else:
            gap = width(" ", S.LABEL, 400)
            lw = width(s, S.LABEL, 600) + (0 if fits else gap + width(count, S.LABEL, 400))
            lx0 = x0 - 8 - lw if s in NAMED_LEFT else x1 + 8
            nb = text(lx0, by + 0.7, s, S.LABEL, 600, S.INK, name=f"name {s}")
            if not fits:
                text(nb[2] + gap, by + 0.7, count, S.LABEL, 400, S.INK, name=f"n {s}")
            side = "left" if s in NAMED_LEFT else "right"
            drawn = f"{s} {side}, {count} " + ("inside" if fits else "after the name")
    OUT["b"]["chapters"].append({
        "chapter": s, "app_name": c["name"], "key": c["key"], "route": c["route"], "registry_origin": c["origin"],
        "anchor": c["anchor"], "group": c["group"], "placed_through": c["placed_through"],
        "bar": [c["start"][:10], c["end"][:10]], "records": c["records"], "label": drawn})
    OUT["b"]["routes"][c["route"]] = OUT["b"]["routes"].get(c["route"], 0) + 1
    return by


y = TOPROW
for gname, how, lanes in GROUPS:
    OUT["b"]["groups"][gname] = [s for lane in lanes for s in lane]
    if how == "header":
        y += 26
        text(B_X0, y, gname, S.LABEL, 700, S.INK, name=f"group {gname}")
        if gname == "Lakeshore University":          # names above: a names row, then the bars
            for k, lane in enumerate(lanes):
                y += 26 if k == 0 else 25
                names_y = y
                y += 6
                for s in lane:
                    chapter_bar(s, y, names_y)
                y += BAR
        else:
            y += 8
            for k, lane in enumerate(lanes):
                for s in lane:
                    chapter_bar(s, y)
                y += BAR + 5
            y -= 5
    else:                                              # labelled at the left of its lanes, where the axis is empty
        y += 8
        bys = []
        for lane in lanes:
            for s in lane:
                by = chapter_bar(s, y)
            bys.append(by + 0.7)
            y += BAR + 5
        y -= 5
        words_ = gname.split()
        text(B_X0, bys[0], " ".join(words_[:2]), S.LABEL, 700, S.INK, name="group on their")
        text(B_X0, bys[1], " ".join(words_[2:]), S.LABEL, 700, S.INK, name="group own")

AXY = y + 5
svg.line(BAX0, AXY, BAX1, AXY, stroke=S.FAINT, sw=S.THIN, cap="butt")
for d in (dt.date(2025, 1, 1), dt.date(2026, 1, 1)):
    svg.line(bx(d), AXY, bx(d), AXY + 7, stroke=S.FAINT, sw=S.THIN, cap="butt")
    text(bx(d) + 4, AXY + 22, str(d.year), S.SMALL, 400, S.MUTED, name=f"b {d.year}")

TAG = "Synthetic student · AI model off"
text(A_X0, H - 5.5, TAG, S.TAG, 400, S.MUTED, name="tag")
OUT["tag"] = TAG

# ---------------------------------------------------------------------------------------------------------------
problems = []
for b in boxes:
    if b[0] < -0.5 or b[2] > W + 0.5 or b[1] < -0.5 or b[3] > H + 0.5:
        problems.append(f"outside: {b[4]} {tuple(round(v) for v in b[:4])}")
for p in range(len(boxes)):
    for q in range(p + 1, len(boxes)):
        a, b = boxes[p], boxes[q]
        if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
            problems.append(f"overlap: {a[4]!r} / {b[4]!r}")
print("\n".join(problems) or "no text collisions, all inside")
n_words = sum(sum(any(ch.isalnum() for ch in tok) for tok in s.split()) for s in texts)
print(f"in-figure words (tokens with a letter or digit): {n_words}")
OUT["words"] = {"tokens_with_a_letter_or_digit": n_words, "texts": texts}
OUT_SVG.write_text(svg.render())
OUT_JSON.write_text(json.dumps(OUT, indent=1, default=str))
print("wrote", OUT_SVG, "and", OUT_JSON)
