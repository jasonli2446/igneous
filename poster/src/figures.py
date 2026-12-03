"""The poster's figures, drawn from inputs/data.json (src/extract.py), written to figures/*.svg at their printed size.

    python src/figures.py inputs/data.json figures/ [name ...]

Every figure is drawn in points at the size of the box it sits in (src/layout.py), so a 26-point label prints at 26
points. Type: Inter for text, Inter Display for titles and numbers, JetBrains Mono for record text.
"""
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import layout
from measure import width, wrap
from svg import ACCENT, ACCENT_TINT, BLUE, BLUE_TINT, DOT, FAINT, INK, MUTED, OK, RULE, Svg

PT = 72
LANES = ["Mail", "Chat", "Calendar", "Files", "AI chats", "Tasks", "Places", "Search, YouTube", "Browsing"]
LANE_OF = {"Searches": "Search, YouTube"}

# Type sizes (points), the same in every figure.
STEP = 56        # a hero step's title: the story, the largest heads after the headline
TITLE = 42       # a panel's title
BODY = 30        # captions and explanations
LABEL = 26       # labels on a figure
SMALL = 24       # axis ticks, secondary labels
DETAIL = 24      # the smallest prose anywhere: notes under a label, record counts
MONO = 21        # record text quoted as it is stored


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def _jitter(key, spread: float) -> float:
    """A stable offset in [-spread/2, spread/2] for a record, so the same data always draws the same picture."""
    h = int(hashlib.blake2b(str(key).encode(), digest_size=4).hexdigest(), 16)
    return (h / 0xFFFFFFFF - 0.5) * spread


def _fig(name: str) -> Svg:
    w, h = layout.FIG[name]
    return Svg(w, h)


def _para(svg: Svg, x, y, text, size=BODY, max_w=None, weight=400, fill=INK, leading=1.3, family="sans",
          anchor="start") -> float:
    """A wrapped paragraph whose first baseline is at y; returns the baseline after its last line."""
    rows = wrap(text, size, max_w, weight, family) if max_w else [text]
    for i, row in enumerate(rows):
        svg.text(x, y + i * size * leading, row, size=size, weight=weight, fill=fill, family=family, anchor=anchor)
    return y + len(rows) * size * leading


def _runs(svg: Svg, x, y, runs, size=BODY, anchor="start"):
    """One line of text in runs [(text, weight, fill)], drawn as tspans."""
    svg.text(x, y, [(t, {"font-weight": w, "fill": f}) for t, w, f in runs], size=size, anchor=anchor)


def _card(svg: Svg, x, y, rows, size=LABEL, pad=8, bold_first=False, fill=INK, anchor="start", bg="#FFFFFF",
          leading=1.22) -> tuple[float, float, float, float]:
    """Rows of text on a white card, first baseline at y. Returns the card's box (x, y, w, h)."""
    weights = [600 if (bold_first and i == 0) else 400 for i in range(len(rows))]
    w = max(width(r, size, wt) for r, wt in zip(rows, weights)) * 1.02 + 2 * pad
    h = (len(rows) - 1) * size * leading + size * 1.25 + pad
    x0 = x - (w if anchor == "end" else w / 2 if anchor == "middle" else 0)
    y0 = y - size * 0.95 - pad / 2
    svg.rect(x0, y0, w, h, fill=bg, opacity=0.94, rx=6)
    for i, (row, wt) in enumerate(zip(rows, weights)):
        svg.text(x0 + pad, y + i * size * leading, row, size=size, weight=wt, fill=fill)
    return x0, y0, w, h


def _key_dot(svg: Svg, kind: str, x, y, scale=1.0):
    """The hero's marks: a trip record, a record that shows it happened, one that says the word but was left out,
    and any other record."""
    if kind == "member":
        svg.circle(x, y, 8.5 * scale, fill=ACCENT, stroke="#FFFFFF", sw=1.6)
    elif kind == "evidence":
        svg.circle(x, y, 7.2 * scale, fill="#FFFFFF", stroke=ACCENT, sw=3.2 * scale)
    elif kind == "out":
        svg.cross(x, y, 6.2 * scale, stroke=INK, sw=2.6 * scale)
    else:
        svg.circle(x, y, 3.3 * scale, fill=DOT)


# ------------------------------------------------------------------------------------------------------------------
# The hero: three steps that follow Mira's question.

def _step(svg: Svg, n: int, title: str, y: float = STEP) -> None:
    """A step's number in an accent disc, then its title."""
    r = STEP * 0.62
    svg.circle(r, y - STEP * 0.36, r, fill=ACCENT)
    svg.text(r, y - STEP * 0.36 + STEP * 0.36, str(n), size=STEP * 0.95, weight=800, family="display",
             fill="#FFFFFF", anchor="middle")
    svg.text(2 * r + 16, y, title, size=STEP, weight=700, family="display")


def fig_lanes(data: dict) -> str:
    """Four months of her records, one dot each, in lanes by kind of source."""
    svg = _fig("lanes")
    W, H = svg.w, svg.h
    start, end = date(2025, 1, 1), date(2025, 5, 1)
    recs = [dict(r, lane=LANE_OF.get(r["lane"], r["lane"])) for r in data["records"]
            if r["at"] and start <= _d(r["day"]) < end]
    recs = [r for r in recs if r["lane"] in LANES]

    words = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}
    n_kinds = len(data["trip"]["sources"])
    _step(svg, 1, f"The trip is {data['trip']['records']} records in {words.get(n_kinds, n_kinds)} apps")
    cap_y = _para(svg, 0, STEP + 52,
                  f"One dot per record: Mira’s {len(recs):,} from January to April 2025. The trip is spread across "
                  "six of her apps. Igneous gathers it into one thread, as it does each class, job and project.",
                  size=BODY, max_w=W - 10)

    x0, x1 = 252.0, W - 468.0                       # plot; the callouts sit to its right
    y0, y1 = cap_y + 44, H - 150.0
    lane_h = (y1 - y0) / len(LANES)

    def X(at: str) -> float:
        t = datetime.fromisoformat(at)
        days = (t.date() - start).days + (t.hour + t.minute / 60) / 24
        return x0 + days / (end - start).days * (x1 - x0)

    def Y(lane: str) -> float:
        return y0 + (LANES.index(lane) + 0.5) * lane_h

    trip_from, trip_to = data["trip"]["start"], data["trip"]["end"]
    bx0, bx1 = X(trip_from + "T00:00:00"), X(trip_to + "T23:59:00")
    svg.rect(bx0, y0, bx1 - bx0, y1 - y0, fill=ACCENT_TINT, opacity=0.8)

    # Month grid, lane rules and labels.
    for m in range(1, 6):
        x = X(f"2025-{m:02d}-01T00:00:00")
        svg.line(x, y0, x, y1 + 8, stroke=RULE, sw=1.4)
        if m < 5:
            svg.text(x + 8, y1 + 34, date(2025, m, 1).strftime("%B"), size=SMALL + 1, fill=MUTED)
    for i, lane in enumerate(LANES):
        y = y0 + i * lane_h
        if i:
            svg.line(x0, y, x1, y, stroke=RULE, sw=0.9)
        svg.text(x0 - 16, y + lane_h / 2 + 9, lane, size=LABEL, weight=600, anchor="end")
    svg.line(x0, y1, x1, y1, stroke=MUTED, sw=1.4)
    # The trip's span, bracketed under the months.
    by = y1 + 62
    svg.path(f"M{bx0:.1f},{by - 10} L{bx0:.1f},{by} L{bx1:.1f},{by} L{bx1:.1f},{by - 10}", stroke=ACCENT, sw=2.4)
    span = f"{_d(trip_from).strftime('%b')} {_d(trip_from).day} – {_d(trip_to).strftime('%b')} {_d(trip_to).day}"
    lab = f"the trip, first message to settling up: {span}"
    lw = width(lab, SMALL + 1, 600)
    svg.rect((bx0 + bx1) / 2 - lw / 2 - 10, by - 14, lw + 20, 30, fill="#FFFFFF")
    svg.text((bx0 + bx1) / 2, by + 9, lab, size=SMALL + 1, weight=600, fill=ACCENT, anchor="middle")

    # Dots: everything else first, then what the trip is made of on top. A record left out sits high in its lane,
    # clear of the trip's dots.
    spread = lane_h * 0.72
    pos = {}
    for layer in ("other", "names-out", "evidence", "member"):
        for r in recs:
            if r["role"] != layer:
                continue
            if layer == "names-out":
                y = Y(r["lane"]) - lane_h * 0.34
            else:
                y = Y(r["lane"]) + _jitter(r["id"], spread * (0.42 if layer != "other" else 1.0))
            x = X(r["at"])
            pos[r["id"]] = (x, y)
            _key_dot(svg, {"names-out": "out"}.get(layer, layer), x, y)

    def find(role, lane, title, on=None):
        hits = [r for r in recs if r["role"] == role and r["lane"] == lane and (r["title"] or "").startswith(title)
                and (on is None or r["day"] == on)]
        if not hits:
            raise KeyError((role, lane, title))
        return hits[-1]

    # The first message, labelled above the plot.
    inv = find("member", "Mail", "Spring break: Lisbon?", on="2025-01-22")
    ix, iy = pos[inv["id"]]
    svg.line(ix, iy - 11, ix, y0 - 14, stroke=INK, sw=1.6)
    _runs(svg, ix - 8, y0 - 22, [("Jan 22, Sofia: ", 600, INK), ("“Lisbon for spring break … Who’s in?”", 400, INK)],
          size=LABEL)

    # Callouts to the right of the plot, each level with its record.
    gx = x1 + 36
    notes = [
        (find("names-out", "Mail", "Fares from $99"), ["A fare-sale ad says “Lisbon”.", "Marketing never joins."]),
        (find("member", "Chat", "Lisbon spring break, 2025-03-20"),
         ["Their group chat, “Lisbon", f"spring break”: {data['trip']['sources'].get('takeout_chat', 0)} days"]),
        (find("member", "Files", "expenses.xlsx"), ["expenses.xlsx never says", "“Lisbon”: it joins by the",
                                                    "trip’s folder"]),
        (find("evidence", "Places", "Places visited, 2025-03-15"), ["Bookings, Maps, searches:", "automatic records show",
                                                                     "it happened, never join it"]),
    ]
    last_bottom = y0 - 40
    for r, rows in notes:
        px, py = pos[r["id"]]
        ty = max(py - (len(rows) - 1) * LABEL * 0.61 + 9, last_bottom + LABEL + 16)
        bx, by_, bw, bh = _card(svg, gx, ty, rows, size=LABEL, pad=6)
        last_bottom = by_ + bh
        svg.path(f"M{px + 10:.1f},{py:.1f} L{gx - 14:.1f},{ty - LABEL * 0.33:.1f}", stroke=INK, sw=1.5)

    # Key.
    ky = H - 14
    kx = x0 - 236
    for kind, label in (("member", "in the trip (36)"), ("evidence", "shows it happened (9)"),
                        ("out", "says “Lisbon”, left out"), ("other", "any other record")):
        _key_dot(svg, kind, kx + 9, ky - 9)
        svg.text(kx + 26, ky, label, size=LABEL)
        kx += 26 + width(label, LABEL) + 50
    return svg.render()


FATES = [
    ("member", "In the trip", "35 say it; one joins by its folder"),
    ("evidence", "Shows it happened", "bookings, check-in, Maps, searches"),
    ("outside", "Outside the trip", "videos, a later chat, an undated list"),
    ("marketing", "Fare-sale ads", "marketing: set aside before any search"),
]


def _fate(r: dict) -> str | None:
    if r["role"] == "member":
        return "member"
    if r["role"] == "evidence":
        return "evidence"
    if r["role"] == "names-out":
        return "marketing" if r["class"] == "marketing" else "outside"
    return None


def fig_fate(data: dict) -> str:
    """Every record that says the word, over two years, by what Igneous did with it: each row counts the records
    that say it, so the rows add up to the total."""
    svg = _fig("fate")
    W, H = svg.w, svg.h
    term = data["term"]
    burst = term["bursts"][0]
    recs = [dict(r, fate=_fate(r)) for r in data["records"] if _fate(r) and r["names"]]
    counts = Counter(r["fate"] for r in recs)

    _step(svg, 2, "A burst of one word finds it")
    cap_y = _para(svg, 0, STEP + 52, "Igneous looks for a word that crowds into a few weeks, across kinds of source.",
                  size=BODY, max_w=W - 10)
    rate = burst["records"] / term["background_per_window"]
    checks = [("Its densest 60 days:", 700, ACCENT), ("   ✓ ", 700, OK), (f"{burst['records']} records", 700, INK),
              (" (needs 6)", 400, MUTED), ("   ✓ ", 700, OK), (f"{len(burst['sources'])} kinds of source", 700, INK),
              (" (needs 3)", 400, MUTED), ("   ✓ ", 700, OK), (f"{rate:.1f} × its average rate", 700, INK),
              (" (needs 3)", 400, MUTED)]
    _runs(svg, 0, cap_y + 4, checks, size=SMALL)

    start, end = date(2024, 8, 1), date(2026, 11, 1)
    lab_w = 470.0
    x0, x1 = lab_w, W - 120.0
    unit = 10.0                                      # one record: a mark this wide, stacked by week
    rows_h = {"member": unit * 8.6, "evidence": 54.0, "outside": 54.0, "marketing": 54.0}
    gap = 6.0
    top = cap_y + 26

    def X(d: date) -> float:
        return x0 + (d - start).days / (end - start).days * (x1 - x0)

    total_h = sum(rows_h.values()) + gap * (len(rows_h) - 1)
    for y_, m in ((2024, 8), (2025, 1), (2025, 7), (2026, 1), (2026, 7)):
        x = X(date(y_, m, 1))
        svg.line(x, top, x, top + total_h + 6, stroke=RULE, sw=1.2)
        svg.text(x + 5, top + total_h + 30, date(y_, m, 1).strftime("%b %Y"), size=SMALL, fill=MUTED)
    svg.text(0, top + total_h + 30, "one mark per record, by week", size=DETAIL, fill=MUTED)

    wx0, wx1 = X(_d(burst["from"])), X(_d(burst["to"]) + timedelta(days=1))
    svg.rect(wx0 - 4, top, wx1 - wx0 + 8, total_h + 6, fill=ACCENT_TINT, opacity=0.9)

    y = top
    for fate, label, note in FATES:
        h = rows_h[fate]
        mid = y + h / 2
        if fate != "member":
            svg.line(0, y - gap / 2, W, y - gap / 2, stroke=RULE, sw=0.9)
        svg.text(0, mid - 3, label, size=LABEL, weight=600)
        svg.text(0, mid + 25, note, size=DETAIL, fill=MUTED)
        weeks = defaultdict(list)
        for r in sorted((r for r in recs if r["fate"] == fate and r["at"]), key=lambda r: (r["at"], r["id"])):
            d = _d(r["day"])
            weeks[d - timedelta(days=d.weekday())].append(r)
        base = y + h - unit * 0.7 if fate == "member" else mid + unit / 2
        for wk, rs in weeks.items():
            for i, _r in enumerate(rs):
                cx, cy = X(wk + timedelta(days=3)), base - i * unit
                if fate == "member":
                    svg.circle(cx, cy, unit / 2 - 0.5, fill=ACCENT)
                elif fate == "evidence":
                    svg.circle(cx, cy, unit / 2 - 1.4, fill="#FFFFFF", stroke=ACCENT, sw=2.2)
                else:
                    svg.cross(cx, cy, unit / 2 - 1.5, stroke=INK if fate == "outside" else MUTED, sw=2.0)
        svg.text(W, mid + 15, str(counts[fate]), size=46, weight=800, family="display", anchor="end",
                 fill=ACCENT if fate in ("member", "evidence") else INK)
        y += h + gap
    # The rows add up to every record that says the word.
    svg.line(W - 96, top + total_h + 4, W, top + total_h + 4, stroke=INK, sw=2)
    svg.text(W, top + total_h + 34, f"= {len(recs)}", size=32, weight=800, family="display", anchor="end")
    return svg.render()


def fig_people(data: dict) -> str:
    """Each day four of her friends wrote to her, in the trip or not, and the answer as the graph holds it: each
    friend's link to the trip, with the records it cites."""
    svg = _fig("people")
    W, H = svg.w, svg.h
    act = data["trip"]["activity"]
    linked = {p["name"]: p for p in data["trip"]["people"]}

    _step(svg, 3, "Who went: the friends in its own chat")
    cap_y = _para(svg, 0, STEP + 52,
                  "Each day a friend wrote to Mira, Jan–Apr 2025. The trip’s chat lists its members, so their links "
                  "are settled by its records, with no model. Her answer key agrees: Theo, who writes all spring, "
                  "did not go.", size=BODY, max_w=W - 10)

    start, end = date(2025, 1, 1), date(2025, 5, 1)
    lab_w = 270.0
    gx0 = W - 560.0                                  # the graph of the answer, right of the rows
    x0, x1 = lab_w, gx0 - 40
    top = cap_y + 2
    row_h = (H - top - 40) / 4

    def X(d: date) -> float:
        return x0 + (d - start).days / (end - start).days * (x1 - x0)

    tb0, tb1 = X(_d(data["trip"]["start"])), X(_d(data["trip"]["end"]) + timedelta(days=1))
    svg.rect(tb0, top, tb1 - tb0, row_h * 4, fill=ACCENT_TINT, opacity=0.8)
    for m in range(1, 6):
        x = X(date(2025, m, 1))
        svg.line(x, top, x, top + row_h * 4 + 6, stroke=RULE, sw=1.2)
        if m < 5:
            svg.text(x + 6, top + row_h * 4 + 30, date(2025, m, 1).strftime("%b"), size=SMALL, fill=MUTED)
    names = ["Dana Kimura", "Sofia Lindgren", "Rafael Ortiz", "Theo Marsh"]
    node_x = gx0 + 70
    trip_x, trip_y = W - 130, top + row_h * 1.5
    for i, name in enumerate(names):
        y = top + (i + 0.5) * row_h
        if i:
            svg.line(0, top + i * row_h, x1 + 10, top + i * row_h, stroke=RULE, sw=0.9)
        went = name in linked
        svg.text(0, y - 4, name, size=LABEL + 2, weight=600, fill=INK if went else MUTED)
        days = defaultdict(bool)
        for r in act[name]:
            days[_d(r["day"])] |= r["in_trip"]
        for d, in_trip in sorted(days.items(), key=lambda kv: kv[1]):
            if in_trip:
                svg.circle(X(d) + 2, y, 7.5, fill=ACCENT, stroke="#FFFFFF", sw=1.4)
            else:
                svg.circle(X(d) + 2, y + _jitter((name, str(d)), row_h * 0.3), 3.8, fill=DOT)
        svg.text(0, y + 24, f"in it on {sum(days.values())} of {len(days)} days", size=DETAIL, fill=MUTED)
        # The person's node, and their link to the trip with the records it cites.
        svg.line(x1 + 10, y, node_x - 16, y, stroke=RULE, sw=1.2, dash="3,5")
        if went:
            p = linked[name]
            svg.path(f"M{node_x + 16:.1f},{y:.1f} C{node_x + 150:.1f},{y:.1f} {trip_x - 170:.1f},{trip_y:.1f} "
                     f"{trip_x - 86:.1f},{trip_y:.1f}", stroke=ACCENT, sw=3)
            svg.circle(node_x, y, 15, fill=ACCENT, stroke="#FFFFFF", sw=2)
        else:
            svg.circle(node_x, y, 15, fill="#FFFFFF", stroke=FAINT, sw=2.4, opacity=None)
            svg.text(node_x + 28, y + 8, "no link", size=DETAIL, fill=MUTED)
        svg.text(node_x, y + 6, name[0], size=17, weight=800, fill="#FFFFFF" if went else MUTED, anchor="middle")
    # The trip's node.
    svg.rect(trip_x - 86, trip_y - 46, 172, 92, fill=ACCENT_TINT, stroke=ACCENT, sw=2.6, rx=14)
    svg.text(trip_x, trip_y - 6, "Lisbon ·", size=DETAIL, weight=700, anchor="middle")
    svg.text(trip_x, trip_y + 24, "Jan–Mar 2025", size=DETAIL, weight=700, anchor="middle")
    svg.text(gx0 + 10, top - 12 + 0, "In the graph", size=DETAIL, weight=700, fill=BLUE)
    cited = sorted({p["cited"] for p in data["trip"]["people"]})
    for j, line in enumerate((f"each link cites {'/'.join(map(str, cited))} of", "the chat’s days, settled",
                              "by its own records")):
        svg.text(W, trip_y + 80 + j * 28, line, size=DETAIL, fill=ACCENT, weight=600, anchor="end")
    return svg.render()


# ------------------------------------------------------------------------------------------------------------------
# How it is built: the pipeline as one strip, with Mira's counts.

def _stages(c: dict) -> list:
    """The pipeline's stages: (name, big value, note, group, the number of its part of the poster)."""
    return [
        ("Sources", "16", "kinds it can read", None, None),
        ("Records", f"{c['records']:,}", "secrets blanked out", None, None),
        ("People, messages", "", "who wrote to whom, from headers", "source", None),
        ("Search index", f"{c['chunks']:,}", "passages, embedded here (bge-small)", "source", None),
        ("Who is who", f"{c['identities']} → {c['people']}", "identities → people", "derived", "4"),
        ("Threads", f"{c['threads']}", "trips, classes, projects", "derived", "1–3"),
        ("Where it belongs", "", "school, job, role or none", "derived", "5"),
        ("Checks", "", "each link vs its records", "derived", "6"),
        ("Graph", f"{c['links']:,}", f"links, {c['nodes']:,} nodes", None, None),
        ("Use", "", "explorer, search, Ask, agents", None, "8"),
    ]


def _badge(svg: Svg, cx, cy, label: str, r: float = 17.0) -> None:
    """A part's number in an accent disc, as the hero's steps carry theirs."""
    rw = max(r, width(label, r * 1.2, 800, "display") / 2 + 8)
    svg.rect(cx - rw, cy - r, 2 * rw, 2 * r, fill=ACCENT, rx=r)
    svg.text(cx, cy + r * 0.42, label, size=r * 1.2, weight=800, family="display", fill="#FFFFFF", anchor="middle")


def fig_strip(data: dict) -> str:
    svg = _fig("strip")
    W, H = svg.w, svg.h
    STAGES = _stages(data["counts"])
    n = len(STAGES)
    arrow = 30.0
    box_w = (W - arrow * (n - 1)) / n
    top, box_h = 50.0, 122.0
    xs = [i * (box_w + arrow) for i in range(n)]

    svg.text(0, top - 20, "HOW IT WORKS", size=SMALL, weight=800, fill=BLUE, spacing=2.6)
    for group, text_ in (("source", "Source stages: only what’s new"),
                         ("derived", "Derived stages: rebuilt together, swapped in at once")):
        idx = [i for i, st in enumerate(STAGES) if st[3] == group]
        a_, b_ = xs[idx[0]], xs[idx[-1]] + box_w
        svg.path(f"M{a_:.1f},{top - 4} L{a_:.1f},{top - 12} L{b_:.1f},{top - 12} L{b_:.1f},{top - 4}", stroke=BLUE,
                 sw=2.2)
        svg.text(a_, top - 20, text_, size=SMALL, weight=600, fill=BLUE)

    for i, (name, value, note, group, part) in enumerate(STAGES):
        x = xs[i]
        hero = name == "Threads"
        svg.rect(x, top, box_w, box_h, fill=ACCENT_TINT if hero else ("#FFFFFF" if part else "#F4F5F7"),
                 stroke=ACCENT if hero else (INK if part else RULE), sw=2.6 if part else 1.4, rx=10)
        svg.text(x + 14, top + 32, name, size=LABEL - 1, weight=700)
        y = top + 32
        if value:
            svg.text(x + 14, y + 42, value, size=36, weight=800, family="display", fill=ACCENT if hero else INK)
            y += 42
        for j, row in enumerate(wrap(note, DETAIL, box_w - 24)[:2]):
            svg.text(x + 14, y + 30 + j * 27, row, size=DETAIL, fill=MUTED)
        if part:
            _badge(svg, x + box_w - 6, top, part)
        if i < n - 1:
            ax = x + box_w + 5
            svg.path(f"M{ax:.1f},{top + box_h / 2} L{ax + arrow - 13:.1f},{top + box_h / 2}", stroke=INK, sw=2.4,
                     marker="arrow")

    # The hosted model: optional, under the stages that may ask it.
    my = top + box_h + 14
    mx0, mx1 = xs[5], xs[9] + box_w
    svg.rect(mx0, my, mx1 - mx0, H - my - 3, fill="#FFFFFF", stroke=MUTED, sw=1.8, rx=10, dash="10,7")
    _badge(svg, mx0 + 26, my + (H - my) / 2, "7")
    svg.text(mx0 + 56, my + (H - my) / 2 + 8, [("Cloud AI model, optional (Claude on Bedrock): ",
                                                    {"font-weight": 700}),
                                                   ("names threads, checks links, answers Ask; reads only what she "
                                                    "opts in to", {})], size=DETAIL)
    for k in (5, 7, 9):
        cx = xs[k] + box_w / 2
        svg.line(cx, top + box_h + 2, cx, my - 1, stroke=MUTED, sw=1.8, dash="5,5")
    svg.text(0, my + (H - my) / 2 + 8, "Mira’s six: a mailbox, Google Takeout, LinkedIn, ChatGPT, contacts, a folder",
             size=DETAIL, fill=MUTED)
    return svg.render()


# ------------------------------------------------------------------------------------------------------------------
# The panels under the strip: a kicker naming the stage, a claim, a figure, a caption.

def _panel(name: str, kicker: str, title: str, caption: str, draw, title_size=TITLE, part: str | None = None) -> str:
    svg = _fig(name)
    W, H = svg.w, svg.h
    if part:
        _badge(svg, 17, 16, part)
    svg.text(44 if part else 0, 24, kicker.upper(), size=SMALL, weight=800, fill=BLUE, spacing=2.4)
    rows = wrap(title, title_size, W - 4, 700, "display")
    y = 24 + 18 + title_size
    for i, row in enumerate(rows):
        svg.text(0, y + i * title_size * 1.06, row, size=title_size, weight=700, family="display")
    fig_top = y + (len(rows) - 1) * title_size * 1.06 + 34
    cap = wrap(caption, BODY - 2, W - 4)
    cap_top = H - 8 - (len(cap) - 1) * (BODY - 2) * 1.28
    for i, row in enumerate(cap):
        svg.text(0, cap_top + i * (BODY - 2) * 1.28, row, size=BODY - 2)
    draw(svg, 0, fig_top, W, cap_top - (BODY - 2) - 24 - fig_top)
    return svg.render()


def _chip(svg: Svg, x, y, text_, size=19, family="mono", fill="#F1F2F4", stroke=None, dash=None, color=INK,
          weight=400, pad=11, h=None):
    """A rounded label; (x, y) is its top-left. Returns its width."""
    w = width(text_, size, weight, family) + 2 * pad
    h = h or size * 1.75
    svg.rect(x, y, w, h, fill=fill, stroke=stroke, sw=1.8 if stroke else 1, rx=h / 2 if family != "mono" else 7,
             dash=dash)
    svg.text(x + pad, y + h / 2 + size * 0.36, text_, size=size, family=family, fill=color, weight=weight)
    return w


def fig_identities(data: dict) -> str:
    def draw(svg, X, Y, W, H):
        groups = [
            ("Dana Kimura: one person", ACCENT, [
                ("dkimura@lakeshore.example.edu", "her school address", "solid"),
                ("dana.kimura@inbox.example.net", "shares rare correspondents", "solid"),
                ("+1 440 555 0123", "her contact card pairs them", "solid"),
                ("linkedin: dana-kimura-wq41", "only profile with her name", "solid"),
            ]),
            ("Alex Chen, a classmate", INK, [
                ("achen7@lakeshore.example.edu", "in her CS 452 class", "solid"),
                ("linkedin: alex-chen-a7c21e", "missed: two share the name", "apart"),
            ]),
            ("Alex Chen, at Northwind", INK, [
                ("alex@northwind.example.com", "a firmware engineer", "solid"),
                ("linkedin: alexchen-firmware", "her LinkedIn pairs them", "solid"),
            ]),
        ]
        n_rows = sum(len(g[2]) for g in groups)
        head_h, gap = 32.0, 10.0
        row_h = min(40.0, (H - len(groups) * head_h - (len(groups) - 1) * gap) / n_rows)
        chip_x, reason_x = 24.0, 420.0
        y = Y
        for head, color, ids in groups:
            svg.text(X, y + 24, head, size=LABEL, weight=700, fill=color)
            y += head_h
            y_first = y
            for key, reason, kind in ids:
                apart = kind == "apart"
                _chip(svg, X + chip_x, y + 2, key, size=MONO, fill="#FFFFFF" if apart else "#F1F2F4",
                      stroke=FAINT if apart else None, dash="6,5" if apart else None, color=MUTED if apart else INK,
                      h=row_h - 5, pad=9)
                svg.text(X + reason_x, y + row_h / 2 + 8, reason, size=DETAIL, fill=ACCENT if apart else MUTED,
                         weight=700 if apart else 400)
                y += row_h
            joined = sum(1 for k in ids if k[2] == "solid")
            cy0, cy1 = y_first + row_h / 2, y_first + (joined - 0.5) * row_h
            svg.line(X + 8, cy0, X + 8, cy1, stroke=color, sw=5, cap="round")
            for j in range(joined):
                svg.line(X + 8, y_first + (j + 0.5) * row_h, X + chip_x - 2, y_first + (j + 0.5) * row_h, stroke=color,
                         sw=3)
            if joined < len(ids):
                ya = y_first + (joined + 0.5) * row_h
                svg.line(X + 8, cy1, X + 8, ya - 9, stroke=FAINT, sw=2.4, dash="4,4")
                svg.cross(X + 8, ya, 6.5, stroke=ACCENT, sw=2.8)
            y += gap
    return _panel("identities", "Who is who", "Four identities make one Dana; two Alex Chens stay two",
                  "Two addresses join only when something corroborates it: shared correspondents, a contact card, a "
                  "LinkedIn connection. A profile takes a name only if it is unique, so one Alex Chen profile stays "
                  "apart: the only miss in her answer key.", draw, part="4")


def fig_placement(data: dict) -> str:
    def draw(svg, X, Y, W, H):
        def box(x, y, w, h, name, kind, fill="#FFFFFF"):
            svg.rect(x, y, w, h, fill=fill, stroke=INK, sw=2, rx=10)
            svg.text(x + 14, y + 30, name, size=LABEL - 2, weight=700)
            svg.text(x + 14 + width(name, LABEL - 2, 700) + 10, y + 30, kind, size=DETAIL, fill=MUTED)

        classes = ["CS 341", "CS 362", "CS 375", "CS 452", "CS 481", "ENVS 210", "ENVS 410", "PHIL 220", "STAT 315"]
        lw = W * 0.49
        box(X, Y, lw, 190, "Lakeshore University", "school", fill=BLUE_TINT)
        cw = (lw - 28 - 2 * 10) / 3
        for i, c_ in enumerate(classes):
            cx = X + 14 + (i % 3) * (cw + 10)
            cy = Y + 50 + (i // 3) * 44
            svg.rect(cx, cy, cw, 36, fill="#FFFFFF", stroke=RULE, sw=1.4, rx=7)
            svg.text(cx + cw / 2, cy + 26, c_, size=SMALL - 1, anchor="middle", weight=500)
        # Northwind: its own records (the hiring) and a thread per role; the field trials under the internship.
        nx = X + lw + 16
        nw = W - lw - 16
        box(nx, Y, nw, 262, "Northwind Robotics", "employer", fill=BLUE_TINT)
        svg.text(nx + 14, Y + 62, "its own records: the hiring", size=DETAIL, fill=MUTED)
        svg.rect(nx + 14, Y + 78, nw - 28, 120, fill="#FFFFFF", stroke=INK, sw=1.6, rx=8)
        svg.text(nx + 26, Y + 104, "Intern", size=SMALL, weight=700)
        svg.text(nx + 26 + width("Intern", SMALL, 700) + 8, Y + 104, "role", size=DETAIL, fill=MUTED)
        svg.rect(nx + 26, Y + 118, nw - 52, 62, fill=ACCENT_TINT, stroke=ACCENT, sw=1.6, rx=7)
        svg.text(nx + 38, Y + 144, "Heron field trials", size=DETAIL, weight=600)
        svg.text(nx + 38, Y + 170, "its description names them", size=DETAIL - 2, fill=MUTED)
        svg.rect(nx + 14, Y + 208, nw - 28, 42, fill="#FFFFFF", stroke=INK, sw=1.6, rx=8)
        svg.text(nx + 26, Y + 236, "Software Engineer", size=SMALL, weight=700)
        svg.text(nx + 26 + width("Software Engineer", SMALL, 700) + 8, Y + 236, "role", size=DETAIL,
                 fill=MUTED)
        box(X, Y + 206, lw, 56, "Harbor Street Coffee", "employer", fill=BLUE_TINT)
        # On their own.
        oy = Y + 290
        svg.text(X, oy + 22, "On their own, though their people use school email:", size=DETAIL, fill=MUTED)
        svg.text(X, Y + H - 6, "Against her answer key: 12 of 12 placed right.", size=DETAIL, weight=700,
                 fill=ACCENT)
        x = X
        by_word = {p["name"].split(" ·")[0]: p["name"] for p in data["life"]["projects"]}
        for name in (by_word.get(w, w).replace("-", "–") for w in ("Lisbon", "Iceland", "Tidepool")):
            w = _chip(svg, x, oy + 38, name, size=SMALL - 2, family="sans", fill=ACCENT_TINT if "Lisbon" in name
                      else "#FFFFFF", stroke=ACCENT if "Lisbon" in name else INK, weight=600)
            x += w + 12
    return _panel("placement", "Where it belongs", "Each thread sits under what it is part of",
                  "Her LinkedIn and résumé name her school, employers and roles. Classes go under the school, the "
                  "field trials under the internship that names them; her trips and side project stay on their "
                  "own.", draw, part="5")


def fig_checks(data: dict, standins: dict) -> str:
    omit_b = (standins.get("B") or "").strip() == "omit"

    def draw(svg, X, Y, W, H):
        lw = W if omit_b else W * 0.5
        tiers = [
            ("Settled by its records", ACCENT_TINT, ACCENT,
             "they list the people: a chat’s members, an event’s guests"),
            ("Checked by AI", BLUE_TINT, BLUE,
             "a cheap model, and a strong one if it is unsure"),
            ("Confirmed by you", BLUE_TINT, BLUE,
             "a correction wins on every rebuild"),
        ]
        gap = 14.0
        th = (H - 2 * gap) / 3
        for i, (chip, bg, fg, text_) in enumerate(tiers):
            ty = Y + i * (th + gap)
            svg.rect(X, ty, lw - 14, th, fill="#FFFFFF", stroke=INK, sw=1.8, rx=10)
            _chip(svg, X + 14, ty + 14, chip, size=DETAIL, family="sans", fill=bg, color=fg, weight=700, h=34)
            for j, r in enumerate(wrap(text_, DETAIL, lw - 40)[:3]):
                svg.text(X + 16, ty + 78 + j * 27, r, size=DETAIL, fill=INK)
        if not omit_b:
            _standin_image(svg, standins, "B", X + lw + 6, Y, W - lw - 6, H)
    return _panel("checks", "Checks", "Every link cites its records and says who checked it",
                  f"Mira’s graph has {data['counts']['settled']} links settled by their own records, Dana’s to the "
                  f"trip among them: it cites {_dana_cited(data)} of the days she wrote in its chat. With no model, "
                  "the rest say “Not checked yet.”", draw, part="6")


def _dana_cited(data: dict) -> str:
    n = {p["name"]: p["cited"] for p in data["trip"]["people"]}.get("Dana Kimura", 0)
    return {6: "six", 5: "five", 4: "four", 3: "three", 2: "two", 1: "one"}.get(n, str(n))


def fig_privacy(data: dict, prompts: dict) -> str:
    def draw(svg, X, Y, W, H):
        import re
        prompt = prompts["email"]
        shown = json.loads(re.search(r"counts only\): (\{.*\})", prompt)[1])
        n_mail = sum(1 for line in prompt.splitlines() if re.match(r"\d+\. \[email", line))
        names = {"takeout_chat": "chat days", "gcal": "calendar", "fs": "file", "ai_chats": "AI chat",
                 "takeout_tasks": "task list"}
        kinds = [("emails", n_mail, True)] + [(names.get(k, k), v, False) for k, v in
                                               sorted(shown.items(), key=lambda kv: -kv[1])]
        window = int(re.search(r"\((\d+) records", prompt)[1])
        lw = 318.0
        svg.text(X, Y + 20, "ON HER COMPUTER", size=DETAIL, weight=700, fill=BLUE, spacing=2)
        svg.text(X, Y + 50, "The trip, as its judge", size=SMALL, weight=700)
        svg.text(X, Y + 78, f"sees it: {window} records", size=SMALL, weight=700)
        u, g, per = 15.0, 3.5, 9
        y = Y + 100
        rows_y = {}
        for label, n, sent in kinds:
            rows_y[label] = y
            for k in range(n):
                svg.rect(X + (k % per) * (u + g), y + (k // per) * (u + g), u, u, fill=ACCENT if sent else DOT, rx=2.5)
            lines = (n - 1) // per + 1
            svg.text(X + min(n, per) * (u + g) + 10, y + u - 2, f"{n} {label}" + ("s" if n > 1 and label in
                                                                                ("file", "task list") else ""),
                     size=DETAIL, fill=ACCENT if sent else MUTED, weight=700 if sent else 400)
            y += lines * (u + g) + 12
        svg.text(X, y + 24, "Only her mail is", size=DETAIL, weight=700)
        svg.text(X, y + 52, "opted in.", size=DETAIL, weight=700)

        bx = X + lw + 18
        svg.line(bx, Y + 34, bx, Y + H - 40, stroke=INK, sw=2.6, dash="10,8")
        svg.text(bx, Y + H - 12, "the rule", size=DETAIL, weight=700, fill=INK, anchor="middle")

        px = bx + 30
        pw = X + W - px
        svg.text(px, Y + 20, "WHAT A MODEL READS", size=DETAIL, weight=700, fill=BLUE, spacing=2)
        size, lead = MONO, 24.0
        blocks = []
        for raw in prompts["email"].splitlines():
            if raw.startswith(("Shared terms", "Window")):
                blocks.append(("head", raw, INK))
            elif raw.startswith("0."):
                blocks.append(("mail", "0. [email, 2025-01-22] Spring break: Lisbon? :: Okay hear me out: Lisbon "
                               "for spring break…", INK))
                blocks.append(("more", f"… and {n_mail - 1} more emails", MUTED))
            elif raw.startswith("Also"):
                blocks.append(("counts", raw, ACCENT))
        wrapped = [(kind, wrap(t, size, pw - 26, family="mono"), col) for kind, t, col in blocks]
        box_h = sum(len(r) * lead + 10 for _, r, _ in wrapped) + 22
        svg.rect(px, Y + 36, pw, box_h, fill="#F6F7F9", stroke=RULE, sw=1.2, rx=8)
        yy = Y + 36 + 30
        where = {}
        for kind, rows, col in wrapped:
            where[kind] = yy - 6
            for r in rows:
                svg.text(px + 13, yy, r, size=size, family="mono", fill=col)
                yy += lead
            yy += 10
        # What crosses: the emails as text, the rest as counts.
        ey = rows_y["emails"] + u / 2
        svg.path(f"M{X + per * (u + g) + 160:.1f},{ey:.1f} C{bx:.1f},{ey:.1f} {bx - 10:.1f},{where['mail']:.1f} "
                 f"{px - 6:.1f},{where['mail']:.1f}", stroke=ACCENT, sw=2.6, marker="arrow-accent")
        cy = rows_y[kinds[2][0]] + u / 2
        svg.path(f"M{X + per * (u + g) + 130:.1f},{cy:.1f} C{bx:.1f},{cy:.1f} {bx - 10:.1f},{where['counts']:.1f} "
                 f"{px - 6:.1f},{where['counts']:.1f}", stroke=FAINT, sw=2.6, marker="arrow-muted")
    return _panel("privacy", "What a model may read", "A cloud AI model reads only what she opts in to",
                  "Everything runs on her computer, search models too. A cloud model is optional: it reads text only "
                  "from sources she opts in to, and counts the rest. With nothing opted in, the default, it is "
                  "never called.", draw, part="7")


def _standin_image(svg: Svg, standins: dict, letter: str, x, y, w, h):
    """A teammate's capture when it is in place (assets/standins/<letter>.png), else a labelled stand-in."""
    item = STANDINS[letter]
    vector = ROOT / "assets" / "standins" / f"{letter}.svg"
    path = ROOT / "assets" / "standins" / f"{letter}.png"
    if vector.exists():                              # inlined, so its text keeps the poster's fonts
        import re
        src = vector.read_text()
        view = re.search(r'viewBox="([^"]+)"', src)[1]
        inner = src[src.index(">", src.index("<svg")) + 1:src.rindex("</svg>")]
        svg.add(f'<svg x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" viewBox="{view}" '
                f'preserveAspectRatio="xMidYMid meet">{inner}</svg>')
        return
    if path.exists():
        import base64
        b64 = base64.b64encode(path.read_bytes()).decode()
        svg.rect(x, y, w, h, fill="#FFFFFF", stroke=RULE, sw=1.4, rx=8)
        svg.add(f'<image x="{x + 6:.1f}" y="{y + 6:.1f}" width="{w - 12:.1f}" height="{h - 12:.1f}" '
                f'preserveAspectRatio="xMidYMid meet" href="data:image/png;base64,{b64}"/>')
        return
    svg.rect(x, y, w, h, fill=ACCENT_TINT, opacity=0.45, rx=10)
    svg.rect(x, y, w, h, fill="none", stroke=ACCENT, sw=2.4, rx=10, dash="14,9")
    svg.text(x + 16, y + 32, f"STAND-IN {letter}", size=DETAIL, weight=800, fill=ACCENT, spacing=2)
    yy = y + 70
    for r in wrap(item["title"], LABEL - 2, w - 32, 700):
        svg.text(x + 16, yy, r, size=LABEL - 2, weight=700)
        yy += 31
    yy += 8
    for r in wrap(item["shows"], DETAIL, w - 32):
        svg.text(x + 16, yy, r, size=DETAIL, fill=INK)
        yy += 25
    w_in, h_in = (w - 12) / PT, (h - 12) / PT
    note = (f"assets/standins/{letter}.png: {w_in:.1f} × {h_in:.1f} in, at least {round(w_in * 200)} × "
            f"{round(h_in * 200)} px. HANDOFF.md says how.")
    rows = wrap(note, DETAIL - 2, w - 32)
    for j, r in enumerate(rows):
        svg.text(x + 16, y + h - 16 - (len(rows) - 1 - j) * 26, r, size=DETAIL - 2, fill=MUTED)


# ------------------------------------------------------------------------------------------------------------------
# Does it work: the scores, each with its corpus, its n and a baseline.

def _scores(eval_txt: str) -> dict:
    """The persona's scores from eval/persona_eval.py's output."""
    import re
    out = {}
    for line in eval_txt.splitlines():
        if line.startswith("threads "):
            out["threads"] = json.loads(line[len("threads "):])
        elif line.startswith("ask "):
            out["ask"] = json.loads(line[len("ask "):])
        elif line.strip().startswith("clusters") and "present" in line and "ids" not in out:
            m = re.search(r"precision ([\d.]+) recall ([\d.]+).*tp (\d+) fp (\d+) fn (\d+)", line)
            out["ids"] = {"p": float(m[1]), "r": float(m[2]), "tp": int(m[3]), "fp": int(m[4]), "fn": int(m[5])}
    return out


def _filled(standins: dict, key: str) -> str | None:
    """A stand-in's value: None while it is empty (draw the stand-in), "" when it is to be left out."""
    v = (standins.get(key) or "").strip()
    return None if not v else ("" if v == "omit" else v)


def fig_results(data: dict, standins: dict, scores: dict, evidence: dict, er: dict, seeds: list) -> str:
    svg = _fig("results")
    W, H = svg.w, svg.h
    t, ids, ask = scores["threads"], scores["ids"], scores["ask"]["recall@10"]
    n_q = scores["ask"]["answerable"]
    svg.text(0, 24, "DOES IT WORK?", size=SMALL, weight=800, fill=BLUE, spacing=2.4)
    y = 24 + 18 + TITLE
    for row in wrap("Every thread found, placed right", TITLE, W - 4, 700, "display"):
        svg.text(0, y, row, size=TITLE, weight=700, family="display")
        y += TITLE * 1.06
    y -= 8

    def section(label, sub):
        nonlocal y
        y += 30
        svg.line(0, y - 26, W, y - 26, stroke=INK, sw=2)
        svg.text(0, y, label.upper(), size=SMALL, weight=800, fill=BLUE, spacing=2)
        if sub:
            sx = width(label.upper(), SMALL, 800) + 2.0 * len(label) + 14
            for j, r in enumerate(wrap(sub, DETAIL, W - sx)):
                svg.text(sx, y + j * 26, r, size=DETAIL, fill=MUTED)
            y += 26 * (len(wrap(sub, DETAIL, W - sx)) - 1)
        y += 10

    def stat(big, lines, color=INK, big_size=42):
        nonlocal y
        top = y
        svg.text(0, top + big_size * 0.88, big, size=big_size, weight=800, family="display", fill=color)
        lx = 178
        yy = top + 26
        for j, line in enumerate(lines):
            for r in wrap(line, DETAIL, W - lx):
                svg.text(lx, yy, r, size=DETAIL, fill=INK if j == 0 else MUTED, weight=600 if j == 0 else 400)
                yy += 27
        y = max(top + big_size * 1.02, yy - 10) + 6

    def bullet(text_, color=INK, weight=400):
        nonlocal y
        for j, r in enumerate(wrap(text_, DETAIL, W - 26)):
            if j == 0:
                svg.circle(8, y + 15, 5, fill=color)
            svg.text(24, y + 23, r, size=DETAIL, weight=weight)
            y += 28
        y += 6

    section("On Mira", f"{data['counts']['records']:,} records with an answer key; no model")
    stat(f"{t['found']}/{t['of']}", ["threads found: school, job, trips, classes, projects",
                                    "none twice; no record in one it isn’t part of"], color=ACCENT)
    stat(f"{t['hierarchy_ok']}/{t['hierarchy_of']}", ["placed under the right school, job or role, or none",
                                                      "the other two are the school and the company"])
    g = data["gold"]
    stat(f"{g['participants'] - t['participant_errors']}/{g['participants']}",
         ["people who took part, found", f"and none of the {g['not_participants']} who didn’t"])
    stat(f"{ids['tp']}/{ids['tp'] + ids['fn']}", ["true identity links found, " + ("none" if not ids["fp"] else
                                                   str(ids["fp"])) + " false",
                                                   f"precision {ids['p']:.2f}, recall {ids['r']:.2f}"])
    stat(f"{round(ask['hybrid'] * n_q)}/{n_q}", ["questions whose answer search ranks in its top 10"])
    if seeds:
        same = all(sd["threads"] == t and sd["ids"]["tp"] == ids["tp"] and sd["ids"]["fp"] == ids["fp"] for sd in seeds)
        bullet(("Same scores on " if same else "Scores differ on ") +
               f"{len(seeds)} other seeds; a rebuild changes nothing.")
    else:
        bullet("A second build gives the same graph, link for link.")

    section("On Enron mail", "6 public mailboxes, 26,259 emails; no model")
    stat(f"{er['igneous']['f1']:.2f}", ["F1 for “same person?”",
                                       f"merging identical names: {er['same_name']['f1']:.2f}; {er['pairs']} pairs, "
                                       "labelled by an AI model"])
    svg.text(0, y + 22, f"Questions whose answer email Ask retrieves, of {evidence['of']}", size=DETAIL, weight=600)
    y += 34
    for key, label, col in (("ours", "Igneous: graph, keywords and meaning, reranker", ACCENT),
                            ("dense", "meaning search alone", FAINT)):
        v = evidence[key]
        svg.text(0, y + 22, label, size=DETAIL, fill=INK if key == "ours" else MUTED, weight=600 if key == "ours" else 400)
        svg.rect(0, y + 32, W - 74, 20, fill="#F1F2F4", rx=4)
        svg.rect(0, y + 32, (W - 74) * v / evidence["of"], 20, fill=col, rx=4)
        svg.text(W, y + 50, str(v), size=SMALL + 2, weight=800, family="display", fill=ACCENT if key == "ours" else MUTED,
                 anchor="end")
        y += 58
    cited, declined = _filled(standins, "E_ask_cited"), _filled(standins, "E_ask_declined")
    if cited and declined:
        stat(f"{cited}/70", ["answers that cite the right email", f"declines {declined} of the 12 it can’t answer"])

    section("At scale", "10 mailboxes, 120,139 emails; 4 cores")
    bullet("Killed in the sync, the embedding and the publish: each run resumed to the identical graph.")
    stat("0.46 s", ["median search, 82 queries under load", "p95 0.85 s; a rebuild with nothing new: 32 s"])

    section("Limits", "")
    named = _filled(standins, "C_model_name")
    for line in ("Mira is ours, and Igneous was built against her.",
                 "Threads are scored only on her.",
                 "“Who went” means who was in its chat or at its events.",
                 "Enron’s identity labels are an AI model’s, not people’s.",
                 "No result here used a cloud model; its checker is unmeasured.",
                 "Without one, threads get placeholder names" + (f" (with one: “{named}”)." if named else ".")):
        bullet(line, color=ACCENT)
    if y > H:
        print(f"results: the column runs {y - H:.0f} pt past its box", file=sys.stderr)
    return svg.render()


def _text_standin(svg: Svg, x, y, w, letter: str, what: str) -> None:
    """A labelled stand-in for text a teammate fills in (standins.json)."""
    rows = wrap(what, DETAIL, w - 32)
    h = 44 + len(rows) * 26
    svg.rect(x, y, w, h, fill=ACCENT_TINT, opacity=0.45, rx=8)
    svg.rect(x, y, w, h, fill="none", stroke=ACCENT, sw=2, rx=8, dash="10,7")
    svg.text(x + 14, y + 28, f"STAND-IN {letter}", size=DETAIL, weight=800, fill=ACCENT, spacing=2)
    for j, r in enumerate(rows):
        svg.text(x + 14, y + 56 + j * 26, r, size=DETAIL)


# ------------------------------------------------------------------------------------------------------------------
# Any agent: the MCP server, and the teammate's session.

TOOLS = [("me", "who you are: roles, closest people"), ("find", "a name to the things it names"),
         ("open_node", "what a thread or person is made of"),
         ("why_connected", "each link, its reason, who checked it"), ("timeline", "dated activity, or a pair’s history"),
         ("sources", "the records behind a node"), ("read_item", "one record in full"),
         ("correspondents", "someone’s real relationships"), ("topics", "what you talk about with someone"),
         ("search", "passages by words and meaning"), ("commitments", "promises found in the records"),
         ("ask", "a cited answer (hosted model)"), ("research", "a cited briefing (hosted model)")]


def fig_agent(data: dict, standins: dict) -> str:
    def draw(svg, X, Y, W, H):
        if (standins.get("A") or "").strip() != "omit":
            _standin_image(svg, standins, "A", X, Y, W, H)
            return
        rows = (len(TOOLS) + 1) // 2
        cw, rh = W / 2, H / rows
        for i, (name, what) in enumerate(TOOLS):
            x, y = X + (i // rows) * cw, Y + (i % rows) * rh
            svg.text(x, y + 26, name, size=MONO + 1, family="mono", fill=BLUE, weight=500)
            for j, r in enumerate(wrap(what, DETAIL, cw - 24)[:2]):
                svg.text(x, y + 52 + j * 24, r, size=DETAIL, fill=INK)
    return _panel("agent", "Any agent", "Agents can ask it too, under the same rule",
                  "Igneous speaks MCP, the protocol AI agents use to call tools: 13 read-only tools such as find, "
                  "why_connected and ask, under the same rule as a model’s prompt. Two that write exist only if she "
                  "turns them on.", draw, part="8")


# ------------------------------------------------------------------------------------------------------------------
# The header and the footer.

def _qr(svg: Svg, x, y, size, url):
    import segno
    q = segno.make(url, error="m", micro=False)
    m = q.matrix
    n = len(m)
    border = 2
    cell = size / (n + 2 * border)
    svg.rect(x, y, size, size, fill="#FFFFFF")
    d = []
    for r, row in enumerate(m):
        for c, v in enumerate(row):
            if v:
                d.append(f"M{x + (c + border) * cell:.2f},{y + (r + border) * cell:.2f}h{cell:.2f}v{cell:.2f}h-{cell:.2f}z")
    svg.add(f'<path d="{"".join(d)}" fill="{INK}"/>')


def fig_header(data: dict, standins: dict) -> str:
    svg = _fig("header")
    W, H = svg.w, svg.h
    svg.text(0, 34, "IGNEOUS  ·  A KNOWLEDGE GRAPH OF YOUR LIFE, BUILT ON YOUR OWN COMPUTER", size=30, weight=800,
             fill=BLUE, spacing=3.2)
    svg.text(-5, 196, "“Who went to Lisbon with me?”", size=168, weight=900, family="display", spacing=-1.5)
    # The answer, as large as a heading: who, and how it was found.
    people = [p["name"].split()[0] for p in data["trip"]["people"]]
    who = ", ".join(people[:-1]) + " and " + people[-1] + "."
    svg.text(0, 276, [(who, {"font-weight": 800, "fill": ACCENT}),
                      ("  Igneous found them in her own records, on her own computer.", {"font-weight": 600})],
             size=56, family="display")
    # Below: what Igneous is (left), who made it (right).
    lede = ("Igneous builds a graph of a person’s life from their email, chats, calendar and files, and every link "
            "it shows cites the records behind it. Mira is a student we made up: two years of her records, generated "
            "with an answer key.")
    yy = 336
    for r in wrap(lede, 32, layout.span(0, 2) * PT - 30):
        svg.text(0, yy, r, size=32)
        yy += 42
    surname = _filled(standins, "surname")
    mentor, dept = _filled(standins, "mentor"), _filled(standins, "department")
    sep = ("  ·  ", None)
    rx = (layout.col_x(2) - layout.MARGIN) * PT
    _line(svg, rx, 336, [("Aadhav Bharadwaj", None), sep, ("Joseph ", None), (surname, "surname"), sep,
                         ("Tara Girisaballa", None), sep, ("Jason Li", None), sep, ("Jessica Van Horne", None)],
          size=30, weight=700, fill=INK, sep_fill=FAINT)
    _line(svg, rx, 378, [("Faculty mentor: ", None), (mentor, "mentor’s name"), sep, (dept, "department")],
          size=26, weight=500, fill=MUTED, sep_fill=FAINT)
    _line(svg, rx, 416, [("CSDS 395 Senior Project", None), sep, ("Case Western Reserve University", None)],
          size=26, weight=500, fill=MUTED, sep_fill=FAINT)
    # Right: the logo (a stand-in until the official file is in place) and the QR code to the repository.
    cx = (layout.col_x(4) - layout.MARGIN) * PT
    qr = 236.0
    _logo(svg, cx, 0, W - cx, H - qr - 64)
    _qr(svg, W - qr, H - qr - 40, qr, "https://github.com/jasonli2446/igneous")
    svg.text(W - qr - 18, H - 120, "Code, data generator", size=SMALL, fill=MUTED, anchor="end")
    svg.text(W - qr - 18, H - 90, "and evaluation:", size=SMALL, fill=MUTED, anchor="end")
    svg.text(W, H - 6, "github.com/jasonli2446/igneous", size=SMALL, weight=700, anchor="end")
    return svg.render()


def _line(svg: Svg, x, y, parts, size, weight, fill, sep_fill) -> None:
    """One line of text runs and blanks: (text, None) is text, (value, label) a blank a teammate fills in
    (standins.json), drawn as a marked space while its value is None."""
    for value, slot in parts:
        if slot is not None and value is None:
            x += _slot(svg, x, y, slot, size)
        elif value.strip() == "·":                    # SVG collapses spaces, so a separator is placed, not typed
            gap = size * 1.1
            svg.text(x + gap / 2, y, "·", size=size, weight=weight, fill=sep_fill, anchor="middle")
            x += gap
        elif value:
            svg.text(x, y, value.strip(), size=size, weight=weight, fill=fill)
            x += width(value.rstrip(), size, weight) + (size * 0.28 if value.endswith(" ") else 0)


def _slot(svg: Svg, x, y, what: str, size: float) -> float:
    """A blank a teammate fills in (standins.json), drawn as a marked space. Returns its width."""
    label = f"[{what}]"
    w = width(label, size * 0.8, 600) + 24
    svg.rect(x, y - size * 0.86, w, size * 1.12, fill=ACCENT_TINT, stroke=ACCENT, sw=1.6, rx=6, dash="6,4")
    svg.text(x + 12, y - size * 0.08, label, size=size * 0.8, weight=600, fill=ACCENT)
    return w


def _logo(svg: Svg, x, y, w, h):
    for ext in ("svg", "png"):
        path = ROOT / "assets" / "standins" / f"logo.{ext}"
        if path.exists():
            import base64
            mime = "image/svg+xml" if ext == "svg" else "image/png"
            b64 = base64.b64encode(path.read_bytes()).decode()
            svg.add(f'<image x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                    f'preserveAspectRatio="xMaxYMin meet" href="data:{mime};base64,{b64}"/>')
            return
    svg.rect(x, y, w, h, fill=ACCENT_TINT, opacity=0.45, rx=10)
    svg.rect(x, y, w, h, fill="none", stroke=ACCENT, sw=2, rx=10, dash="12,8")
    svg.text(x + 16, y + 34, "STAND-IN D", size=DETAIL, weight=800, fill=ACCENT, spacing=2)
    svg.text(x + 16, y + 70, "The official CWRU logo", size=LABEL - 2, weight=700)
    svg.text(x + 16, y + 100, f"assets/standins/logo.svg, fits {w / PT:.1f} × {h / PT:.1f} in", size=DETAIL,
             fill=MUTED)


def fig_footer(data: dict) -> str:
    svg = Svg(layout.FOOTER["w"], layout.FOOTER["h"])
    W, H = svg.w, svg.h
    svg.line(0, 2, W, 2, stroke=RULE, sw=1.4)
    svg.text(0, H - 8, "Mira and every record of hers are synthetic: Igneous’s persona generator made them, with an "
             "answer key. Enron mail is the public corpus from CMU. No real person’s data appears on this poster.",
             size=20, fill=MUTED)
    svg.text(W, H - 8, "Set in Inter and JetBrains Mono (SIL Open Font License)", size=20, fill=MUTED,
             anchor="end")
    return svg.render()


STANDINS = {
    "A": {"title": "Claude Code answers “Who went to Lisbon with me?” through Igneous’s MCP server",
          "shows": "The session in a terminal: the tool calls it makes (find, open_node, why_connected), then its "
                   "answer naming Dana, Sofia and Rafael, each with the chat days it cites."},
    "B": {"title": "The explorer’s Why panel: Dana ↔ Lisbon · Jan–Mar 2025",
          "shows": "Opened from the link between them: the reason (in the group chat where it was planned, 17 days), "
                   "the “Settled by its records” chip and the chat days it cites."},
}
ROOT = Path(__file__).resolve().parent.parent


FIGURES = {"lanes": fig_lanes, "fate": fig_fate, "people": fig_people, "strip": fig_strip,
           "identities": fig_identities, "placement": fig_placement, "checks": fig_checks,
           "privacy": fig_privacy, "results": fig_results, "agent": fig_agent, "header": fig_header,
           "footer": fig_footer}


def main(data_path: Path, out: Path, only: list[str]) -> None:
    data = json.loads(data_path.read_text())
    standins = json.loads((ROOT / "standins.json").read_text()) if (ROOT / "standins.json").exists() else {}
    prompts = {p.stem: p.read_text() for p in (data_path.parent / "prompts").glob("*.txt")}
    scores = _scores((data_path.parent / "eval.txt").read_text())
    evidence = json.loads((data_path.parent / "evidence.json").read_text())
    er = json.loads((data_path.parent / "enron_er.json").read_text())
    seeds_path = data_path.parent / "seeds.json"
    seeds = json.loads(seeds_path.read_text()) if seeds_path.exists() else []
    extra = {"checks": (standins,), "privacy": (prompts,), "results": (standins, scores, evidence, er, seeds),
             "agent": (standins,), "header": (standins,)}
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in FIGURES.items():
        if not only or name in only:
            (out / f"{name}.svg").write_text(fn(data, *extra.get(name, ())))
            print("wrote", out / f"{name}.svg")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
