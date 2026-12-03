"""lead_flow: how Igneous works, drawn to scale, on the synthetic student's build (13.4 x 5.2 in).

Records (stacked by record type) -> the links they give, as two bands whose thickness is the link count: read from
records vs inferred by rules (91 : 9) -> one graph -> its readers. The inferred band is broken down by rule stage on a
magnified bar. A boundary marks the computer; the optional hosted AI model sits outside it, and the two dashed paths
that may reach it carry only text from opted-in sources.

Every number is queried read-only from igneous_persona_poster when this runs; data/lead_flow.json records each value
with its query. Run with the poster venv:  P/vc11/venv/bin/python P/build/figures/lead_flow.py
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD / "lib"))

import measure  # noqa: E402
import style as S  # noqa: E402
import svg  # noqa: E402

DB = "igneous_persona_poster"
# The read band is a large solid: a light neutral (a tint of READ's blue-grey) keeps it from printing heavy on bond
# and leaves the eye on the inferred band, the subject.
READ_FILL = "#D5D8DC"
NAME = "lead_flow"
W_IN, H_IN = 13.4, 5.2


# --------------------------------------------------------------------------------------------------------------------
# data: read-only queries
# --------------------------------------------------------------------------------------------------------------------
def query(sql: str) -> list[list[str]]:
    env = dict(os.environ, PGPASSWORD="igneous", PGOPTIONS="-c default_transaction_read_only=on")
    out = subprocess.run(["psql", "-h", "localhost", "-U", "igneous", "-d", DB, "-At", "-F", "\t", "-v",
                          "ON_ERROR_STOP=1"], input="SHOW transaction_read_only;\n" + sql, env=env, check=True,
                         capture_output=True, text=True).stdout.splitlines()
    assert out[0] == "on", "the session must be read-only"
    return [line.split("\t") for line in out[1:] if line]


Q = {
    "records_by_source": "SELECT source, count(*) FROM source_items GROUP BY 1 ORDER BY 2 DESC;",
    "links_by_extractor": "SELECT extractor, count(*) FROM edges GROUP BY 1 ORDER BY 2 DESC;",
    "links_citing_a_record": (
        "SELECT count(*) FILTER (WHERE e.source_item_id IS NOT NULL"
        " OR EXISTS (SELECT 1 FROM edge_evidence v WHERE v.edge_id = e.id AND v.source_item_id IS NOT NULL)"
        " OR EXISTS (SELECT 1 FROM spine_edge_support s WHERE s.edge_id = e.id)), count(*) FROM edges e;"),
    "graph_version": "SELECT version FROM graph_version;",
    "model_results": "SELECT (SELECT count(*) FROM llm_cache), (SELECT count(*) FROM edge_verdicts WHERE source = 'model');",
    "redaction": ("SELECT min(redaction_version), max(redaction_version),"
                  " coalesce(sum((raw_meta->>'redactions')::int), 0) FROM source_items;"),
    "search_index": "SELECT count(*), count(embedding), min(embedding_model) FROM chunks;",
}

# How a link is known, from the code: STATED in api/igneous/graph/derived.py ("Extractors that state a fact rather
# than infer it: read from your data, or added by you"). Every other extractor infers.
STATED = ("spine", "user", "profile", "contacts", "self", "github", "linkedin")
# The rule stages that inferred the persona's links, in plain words (the poster's vocabulary).
INFERRED_WORDS = {
    "threads": "chapters",
    "entities": "folders, series, chats",
    "organizations": "workplaces",
    "er": "same person",
    "backbone": "placements",
    "relationship-history": "introductions",
}
# Record types, top to bottom: the kinds that can make a chapter, then the evidence-only greys.
STACK = ["takeout_chat", "email", "gcal", "takeout_meet", "ai_chats", "fs", "linkedin", "takeout_tasks", "vcard",
         "takeout_maps", "takeout_activity", "takeout_chrome"]


def load() -> dict:
    rec = {s: int(n) for s, n in query(Q["records_by_source"])}
    links = {x: int(n) for x, n in query(Q["links_by_extractor"])}
    cite, total = (int(v) for v in query(Q["links_citing_a_record"])[0])
    version = int(query(Q["graph_version"])[0][0])
    cache, model_verdicts = (int(v) for v in query(Q["model_results"])[0])
    rmin, rmax, redactions = (int(v) for v in query(Q["redaction"])[0])
    chunks, vectors, emb_model = query(Q["search_index"])[0]
    assert set(rec) == set(STACK), f"record types changed: {sorted(rec)}"
    read = {x: n for x, n in links.items() if x in STATED}
    inferred = {x: n for x, n in links.items() if x not in STATED}
    assert set(inferred) == set(INFERRED_WORDS), f"inferring stages changed: {sorted(inferred)}"
    assert sum(links.values()) == total
    return {
        "records": rec, "records_total": sum(rec.values()), "record_types": len(rec),
        "links_total": total, "links_by_extractor": links,
        "read": read, "read_total": sum(read.values()), "read_spine": read.get("spine", 0),
        "read_stated_other": sum(n for x, n in read.items() if x != "spine"),
        "inferred": inferred, "inferred_total": sum(inferred.values()),
        "citing": cite, "graph_version": version,
        "llm_cache_rows": cache, "model_verdicts": model_verdicts,
        "redaction_version": [rmin, rmax], "credentials_found": redactions,
        "search_pieces": int(chunks), "search_vectors": int(vectors), "embedding_model": emb_model,
    }


# --------------------------------------------------------------------------------------------------------------------
# drawing helpers: every text registers its box, so overlaps and spills fail the build
# --------------------------------------------------------------------------------------------------------------------
class Fig:
    def __init__(self):
        self.s = svg.Svg(W_IN, H_IN)
        self.texts: list[tuple[str, tuple, tuple | None]] = []   # (text, box, the region it must stay inside)
        self.marks: list[tuple[str, tuple]] = []                   # solid marks text must not touch
        self.words: list[str] = []
        self.scales: dict = {}

    def text(self, x, y, s, size=S.LABEL, weight=400, fill=S.INK, anchor="start", family="sans", inside=None,
             **kw):
        w = measure.width(s, size, weight, family)
        x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
        box = (x0, y - 0.76 * size, x0 + w, y + 0.24 * size)
        self.texts.append((s, box, inside))
        self.words.append(s)
        self.s.text(x, y, s, size=size, weight=weight, fill=fill, anchor=anchor, family=family, **kw)
        return box

    def mark(self, name, x0, y0, x1, y1):
        self.marks.append((name, (x0, y0, x1, y1)))

    def check(self):
        def hit(a, b):
            return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

        bad = []
        for i, (a, ba, ins) in enumerate(self.texts):
            if ba[0] < 0 or ba[2] > self.s.w or ba[1] < 0 or ba[3] > self.s.h:
                bad.append(f"clipped: {a!r}")
            if ins and not (ins[0] <= ba[0] and ba[2] <= ins[2] and ins[1] <= ba[1] and ba[3] <= ins[3]):
                bad.append(f"spills out of its region: {a!r} {tuple(round(v) for v in ba)} vs {ins}")
            for b, bb, _ in self.texts[i + 1:]:
                if hit(ba, bb):
                    bad.append(f"overlap: {a!r} / {b!r}")
            for name, mb in self.marks:
                if hit(ba, mb) and not (ins and ins == mb):
                    bad.append(f"text on a mark: {a!r} / {name}")
        return bad


def wordcount(strings: list[str]) -> tuple[int, int]:
    """Words = whitespace tokens with a letter; numbers = tokens with a digit and no letter."""
    toks = [t for s in strings for t in s.split()]
    words = [t for t in toks if any(c.isalpha() for c in t)]
    nums = [t for t in toks if any(c.isdigit() for c in t) and not any(c.isalpha() for c in t)]
    return len(words), len(nums)


def fmt(n: int) -> str:
    return f"{n:,}"


def arrowhead(s, x, y, color, size=7.0):
    """A filled arrowhead whose tip is at (x, y), pointing right."""
    s.add(f'<path d="M{x - size:.2f},{y - size * 0.62:.2f} L{x:.2f},{y:.2f} L{x - size:.2f},{y + size * 0.62:.2f} z" '
          f'fill="{color}"/>')


# --------------------------------------------------------------------------------------------------------------------
# the figure
# --------------------------------------------------------------------------------------------------------------------
def draw(d: dict) -> Fig:
    f = Fig()
    s = f.s
    W, H = s.w, s.h

    # ---- geometry (points) -------------------------------------------------------------------------------------
    BX0, BY0, BX1, BY1 = 2.0, 16.0, 744.0, 349.0            # the computer's boundary
    INNER = (BX0 + 4, BY0 + 4, BX1 - 4, BY1 - 4)             # what lies inside it
    TOP, T = 64.0, 138.0                                     # the link bundle: top, thickness (all links)
    k = T / d["links_total"]                                 # points per link
    t_read, t_inf = d["read_total"] * k, d["inferred_total"] * k
    GAP = 1.6                                                # a paper gap between the two bands (greyscale)
    CX0, CX1 = 24.0, 66.0                                    # records column
    BAND0, SLAB0, SLAB1 = 82.0, 446.0, 540.0                 # link bands start; the one graph
    BOT = TOP + T + GAP

    # ---- the computer ------------------------------------------------------------------------------------------
    legend = "your computer"
    lw = measure.width(legend, S.LABEL, 600)
    lx, r = 28.0, 18.0
    gap0, gap1 = lx - 8, lx + lw + 8
    s.add(f'<path d="M{gap1:.1f},{BY0} H{BX1 - r} Q{BX1},{BY0} {BX1},{BY0 + r} V{BY1 - r} Q{BX1},{BY1} {BX1 - r},{BY1} '
          f'H{BX0 + r} Q{BX0},{BY1} {BX0},{BY1 - r} V{BY0 + r} Q{BX0},{BY0} {BX0 + r},{BY0} H{gap0:.1f}" '
          f'fill="{S.TINT}" stroke="{S.INK2}" stroke-width="{S.THIN}" stroke-linejoin="round"/>')
    f.text(lx, BY0 + 0.36 * S.LABEL, legend, size=S.LABEL, weight=600, fill=S.INK2)

    # ---- records column ----------------------------------------------------------------------------------------
    kr = (BOT - TOP) / d["records_total"]                    # points per record (its own scale)
    y = TOP
    for src in STACK:
        h = d["records"][src] * kr
        s.rect(CX0, y, CX1 - CX0, h, fill=S.RECORD_TYPE[src][1])
        y += h
    s.rect(CX0, TOP, CX1 - CX0, BOT - TOP, fill="none", stroke=S.MUTED, sw=S.HAIR)
    f.mark("records", CX0, TOP, CX1, BOT)
    f.text(CX0, BOT + 30, f"{fmt(d['records_total'])} records", size=S.LABEL, weight=600, inside=INNER)
    f.text(CX0, BOT + 58, f"{d['record_types']} types", size=S.SMALL, fill=S.INK2, inside=INNER)

    # ---- the link bands ----------------------------------------------------------------------------------------
    read_box = (BAND0, TOP, SLAB0, TOP + t_read)
    s.rect(BAND0, TOP, SLAB0 - BAND0, t_read, fill=READ_FILL)
    # its edges against the tint, in READ: 5.5:1 where the fill alone is 1.2:1 (inset so the thickness stays exact)
    h = S.HAIR / 2
    s.path(f"M{BAND0 + h:.2f},{TOP + t_read:.2f} V{TOP + h:.2f} H{SLAB0:.2f}", stroke=S.READ, sw=S.HAIR, cap="butt",
           join="miter")
    s.rect(BAND0, TOP + t_read + GAP, SLAB0 - BAND0, t_inf, fill=S.INFERRED)
    f.mark("read band", *read_box)
    f.mark("inferred band", BAND0, TOP + t_read + GAP, SLAB0, BOT)
    f.text(BAND0 + 20, TOP + 66, fmt(d["read_total"]), size=48, weight=700, fill=S.INK, family="display",
           inside=read_box)
    f.text(BAND0 + 20, TOP + 104, "links read from records", size=S.LABEL, weight=500, fill=S.INK,
           inside=read_box)
    pct = 100 * d["citing"] / d["links_total"]
    f.text(BAND0, TOP - 12, f"{pct:.1f}% of links cite a record ({fmt(d['citing'])} / {fmt(d['links_total'])})",
           size=S.SMALL, weight=500, fill=S.INK2, inside=INNER)

    # ---- one graph: both bands end in it, and every reader reads it -------------------------------------------
    slab = (SLAB0, TOP, SLAB1, BOT)
    s.rect(SLAB0, TOP, SLAB1 - SLAB0, BOT - TOP, fill=S.PAPER, stroke=S.INK, sw=S.STROKE)
    f.mark("one graph", *slab)
    cx = (SLAB0 + SLAB1) / 2
    f.text(cx, (TOP + BOT) / 2 - 4, "one", size=S.LABEL, weight=600, anchor="middle", inside=slab)
    f.text(cx, (TOP + BOT) / 2 + 26, "graph", size=S.LABEL, weight=600, anchor="middle", inside=slab)

    # ---- inferred: label and its breakdown, magnified -----------------------------------------------------------
    IX = 220.0
    lab = "links inferred by rules"
    f.text(IX, BOT + 30, fmt(d["inferred_total"]), size=S.LABEL, weight=700, fill=S.INFERRED, inside=INNER)
    f.text(IX + measure.width(fmt(d["inferred_total"]) + " ", S.LABEL, 700), BOT + 30, lab, size=S.LABEL,
           weight=600, fill=S.INFERRED, inside=INNER)
    BAR_Y, BAR_H, BAR_L, SEP = BOT + 42, 26.0, 304.0, 1.4
    kb = BAR_L / d["inferred_total"]                         # points per link, magnified
    x = IX
    segs = []
    for ex in sorted(d["inferred"], key=lambda e: -d["inferred"][e]):
        w = d["inferred"][ex] * kb
        segs.append((ex, x, w))
        x += w + SEP
    BAR_L = x - SEP - IX                                     # drawn length, gaps included
    for ex, x0, w in segs:
        s.rect(x0, BAR_Y, w, BAR_H, fill=S.INFERRED)
    words = lambda ex: f"{INFERRED_WORDS[ex]} {d['inferred'][ex]}"  # noqa: E731
    ex, x0, w = segs[0]
    seg0 = (x0, BAR_Y, x0 + w, BAR_Y + BAR_H)
    f.mark("chapters segment", *seg0)                        # its label sits inside it
    f.mark("rest of the bar", x0 + w, BAR_Y, IX + BAR_L, BAR_Y + BAR_H)
    f.text(x0 + 10, BAR_Y + (BAR_H + 0.52 * S.SMALL) / 2, words(ex), size=S.SMALL, weight=600, fill="#FFFFFF",
           inside=seg0)
    ex, x0, w = segs[1]
    fy = BAR_Y + BAR_H + 30
    f.text(x0 + w, fy, words(ex), size=S.SMALL, anchor="end", inside=INNER)
    s.line(x0 + w / 2, BAR_Y + BAR_H + 2, x0 + w / 2, fy - 0.76 * S.SMALL - 3, stroke=S.MUTED, sw=S.HAIR)
    # the four smallest: a bracket from their slivers to a list, in the same order
    small = segs[2:]
    LX = IX + BAR_L + 26
    first = BOT + 30 + 0.24 * S.LABEL + 3 + 0.76 * S.SMALL      # first row starts below the inferred label
    rows = [first + i * 26 for i in range(len(small))]
    for (ex, x0, w), ly in zip(small, rows):
        f.text(LX, ly, words(ex), size=S.SMALL, inside=INNER)
    mid = BAR_Y + BAR_H / 2
    bx = LX - 12
    s.line(IX + BAR_L + 2, mid, bx, mid, stroke=S.MUTED, sw=S.HAIR)
    s.line(bx, min(mid, rows[0] - 0.76 * S.SMALL), bx, rows[-1], stroke=S.MUTED, sw=S.HAIR)

    # ---- readers -----------------------------------------------------------------------------------------------
    readers = [("explorer", TOP + 30), ("AI assistants", TOP + 75), ("Ask", TOP + 120)]
    RX = SLAB1 + 34
    ends = {}
    for name, ry in readers:
        yl = ry - 0.36 * S.LABEL
        s.line(SLAB1 + 1.5, yl, RX - 9, yl, stroke=S.INK2, sw=S.THIN, cap="butt")
        arrowhead(s, RX - 4, yl, S.INK2)
        b = f.text(RX, ry, name, size=S.LABEL, weight=500, inside=INNER)
        ends[name] = (b[2], yl)

    # ---- the hosted model, outside -----------------------------------------------------------------------------
    HX0, HX1 = 790.0, 958.0
    HY0, HY1 = ends["AI assistants"][1] - 30, ends["Ask"][1] + 30
    s.rect(HX0, HY0, HX1 - HX0, HY1 - HY0, fill="none", stroke=S.AI, sw=S.THIN, rx=12, dash="7 5")
    hc = (HX0 + HX1) / 2
    host = (HX0, HY0, HX1, HY1)
    f.text(hc, (HY0 + HY1) / 2 - 4, "hosted AI", size=S.LABEL, weight=600, fill=S.AI, anchor="middle", inside=host)
    f.text(hc, (HY0 + HY1) / 2 + 26, "optional", size=S.LABEL, fill=S.AI, anchor="middle", inside=host)
    for name in ("AI assistants", "Ask"):
        x_end, yy = ends[name]
        s.line(x_end + 8, yy, HX0 - 9, yy, stroke=S.AI, sw=S.THIN, dash="7 5", cap="butt")
        arrowhead(s, HX0 - 3, yy, S.AI)
    zone = (BX1 + 6, 0, W - 2, H)
    for i, line in enumerate(["text from opted-in", "sources only"]):
        f.text(BX1 + 8, HY1 + 34 + i * 28, line, size=S.SMALL, fill=S.AI, inside=zone)

    f.scales = {"links_pt_per_link": k, "records_pt_per_record": kr, "breakdown_pt_per_link": kb,
                "read_band_pt": t_read, "inferred_band_pt": t_inf, "band_gap_pt": GAP, "breakdown_sep_pt": SEP,
                "breakdown_segments_pt": {ex: w for ex, _, w in segs}}

    # ---- dataset tag -------------------------------------------------------------------------------------------
    for i, line in enumerate(["Synthetic student", "AI model off"]):
        f.text(W - 2, H - 6 - (1 - i) * 26, line, size=S.TAG, fill=S.MUTED, anchor="end", inside=zone)
    return f


def provenance(d: dict, f: Fig) -> dict:
    """Every value the figure draws, with the query or code it came from."""
    src_q = f"psql {DB}, PGOPTIONS='-c default_transaction_read_only=on'"
    words, nums = wordcount(f.words)
    pct = 100 * d["citing"] / d["links_total"]
    return {
        "figure": NAME, "size_in": [W_IN, H_IN], "database": DB, "read_only": src_q,
        "conditions": {
            "queried": "2026-12-03 (UTC), at figure build time",
            "code": "igneous main at 597dd3f (clean checkout /home/user/igneous)",
            "build_of_this_database": "sync job 2026-12-03 05:42:46-05:42:53 UTC, pipeline job 05:42:54-05:44:03 UTC "
                                      "(jobs table); verify: calls 0, settled 26",
            "machine": "4 CPUs; load average 0.15 / 0.82 / 1.29 (1 / 5 / 15 min) when checked; counts only, no timing "
                       "is drawn",
        },
        "drawn": {
            "records_total": {"value": d["records_total"], "query": Q["records_by_source"] + " (summed)"},
            "record_types": {"value": d["record_types"], "query": Q["records_by_source"] + " (rows)"},
            "records_by_type": {"value": d["records"], "query": Q["records_by_source"],
                                "colours": "style.RECORD_TYPE (takeout_meet shares calendar's colour)",
                                "order_top_to_bottom": STACK},
            "links_read_from_records": {
                "value": d["read_total"], "query": Q["links_by_extractor"],
                "rule": "extractor in STATED (api/igneous/graph/derived.py: 'read from your data, or added by you')",
                "parts": d["read"],
                "fill": READ_FILL + " (a light tint of READ #59606A), INK text; READ hairline on its top and left "
                        "edges. Contrast: fill vs PAPER 1.37:1, vs the TINT it sits on 1.23:1, READ edge vs TINT "
                        "5.5:1, INK text on fill 12.6:1, fill vs the inferred band 3.6:1",
                "note": f"{d['read_spine']:,} by the spine + {d['read_stated_other']} stated by LinkedIn (33), the "
                        "profile stage reading the LinkedIn export (5), contact cards (3) and the owner check (1). "
                        "The 36 LinkedIn and contact-card links are built by the spine module from records "
                        "(spine.RECORD_EXTRACTORS) and have record support; the 5 profile links cite the LinkedIn "
                        "record; the owner link (signal archive_sent) cites none. Drawn as one band of 9,273."},
            "inferred_by_rules": {
                "value": d["inferred_total"], "query": Q["links_by_extractor"],
                "rule": "extractor not in STATED and not agent:* (derived.inferred)",
                "parts": {INFERRED_WORDS[x]: {"extractor": x, "links": n} for x, n in d["inferred"].items()},
                "model": f"none: llm_cache {d['llm_cache_rows']} rows, model verdicts {d['model_verdicts']}"},
            "split_read_to_inferred": f"{100 * d['read_total'] / d['links_total']:.2f} : "
                                      f"{100 * d['inferred_total'] / d['links_total']:.2f}",
            "links_total": {"value": d["links_total"], "query": Q["links_citing_a_record"]},
            "links_citing_a_record": {
                "value": d["citing"], "percent": round(pct, 1), "query": Q["links_citing_a_record"],
                "rule": "the link's own record, an evidence row with a record, or spine support"},
            "one_graph": {"graph_version": d["graph_version"], "query": Q["graph_version"],
                          "why_not_published_together": (
                              "api/igneous/pipeline.py: source stages (the spine among them) commit as they go; "
                              "only the derived stages run in one transaction that bumps the graph version. So the "
                              "figure says 'one graph' (every reader reads the same graph), not 'published "
                              "together as one version'.")},
            "readers": ["explorer", "AI assistants (MCP server)", "Ask"],
            "hosted_ai": {"optional": True, "what_crosses": "text from opted-in sources only (README, 'What leaves "
                          "this computer'); an MCP client's model is another hosted model under the same rule"},
            "tag": "Synthetic student / AI model off (two lines, bottom-right corner)",
        },
        "not_drawn": {
            "search_index": {"pieces": d["search_pieces"], "with_vectors": d["search_vectors"],
                             "embedding_model": d["embedding_model"], "query": Q["search_index"],
                             "why": "word budget: dropped first, as the brief allows"},
            "credentials_removed": {"redaction_version": d["redaction_version"],
                                    "credentials_found": d["credentials_found"], "query": Q["redaction"],
                                    "why": "word budget; and on this synthetic build no credential was found "
                                           "(0 redactions), so it could only describe the mechanism"},
        },
        "scales": d["_scales"],
        "words": {"count": words, "numbers": nums, "budget": 45,
                  "method": "whitespace tokens containing a letter; tokens of digits and punctuation counted "
                            "separately as numbers", "strings": f.words},
    }


def main() -> None:
    d = load()
    f = draw(d)
    d["_scales"] = f.scales
    out = HERE / f"{NAME}.svg"
    out.write_text(f.s.render())
    data = BUILD / "data" / f"{NAME}.json"
    data.write_text(json.dumps(provenance(d, f), indent=2, ensure_ascii=False) + "\n")
    words, nums = wordcount(f.words)
    print(f"wrote {out} and {data}; {words} words, {nums} numbers")
    problems = f.check()
    for problem in problems:
        print("  !", problem)
    if problems or words > 45:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
