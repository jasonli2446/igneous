"""§2 identity: "Two addresses never merge on a name alone".

(a) the rule: what one clue adds to the same name, against the 0.5 line (resolve.score itself, name similarity 1.0),
    and the separate rule for an identity with no mail of its own, with the synthetic student's Alex Chen;
(b) the cluster check on six Enron mailboxes: M Smith has joined Mark Smith, so its link to Mike Smith is refused;
(c) results: precision and recall with Wilson 95% intervals, Igneous against matching names, on both answer keys.

Run with poster2/vc11/venv/bin/python. It queries Postgres read-only (psql with default_transaction_read_only=on) and
runs identity_igneous.py under the project's uv environment, also read-only, for the values that need Igneous's own
functions. Writes figures/identity.svg and data/identity.json.
"""
import json
from html import escape
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

FIG = Path(__file__).resolve().parent
BUILD = FIG.parent
sys.path.insert(0, str(BUILD / "lib"))

import measure  # noqa: E402
import style as S  # noqa: E402
from svg import Svg  # noqa: E402

from paths import API  # noqa: E402

OUT_SVG = FIG / "identity.svg"
OUT_JSON = BUILD / "data" / "identity.json"
W_IN, H_IN = 11.8, 6.8


# --- data ------------------------------------------------------------------------------------------------------------
def psql(db: str, sql: str) -> list[list[str]]:
    """Rows of a read-only query (every transaction read-only; never igneous_personal)."""
    assert db in ("igneous_eval_poster", "igneous_persona_poster")
    env = {**os.environ, "PGOPTIONS": "-c default_transaction_read_only=on", "PGPASSWORD": "igneous"}
    out = subprocess.run(["psql", "-h", "localhost", "-U", "igneous", "-d", db, "-AtF", "\t", "-v", "ON_ERROR_STOP=1"],
                         input=sql, env=env, capture_output=True, text=True, check=True).stdout
    return [line.split("\t") for line in out.splitlines() if line]


def igneous_numbers() -> dict:
    """identity_igneous.py, run from the API directory under uv: resolve.score, er_labels.score, resolve.bearers."""
    env = {**os.environ, "PGOPTIONS": "-c default_transaction_read_only=on", "IGNEOUS_LLM_ENABLED": "false",
           "IGNEOUS_DATABASE_URL": "postgresql+psycopg://igneous:igneous@localhost:5432/igneous_eval_poster"}
    subprocess.run(["uv", "run", "--offline", "python", str(FIG / "identity_igneous.py")], cwd=API, env=env,
                   check=True, capture_output=True)
    return json.loads((BUILD / "data" / "identity_igneous.json").read_text())


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def gather() -> dict:
    ig = igneous_numbers()
    bars = {b["rung"]: b["score"] for b in ig["bars"]}
    # The Smith links and clusters, straight from the database.
    smith_sql = """
        SELECT a.key, b.key, e.extractor, e.confidence, COALESCE(ca.canonical_id, a.id), COALESCE(cb.canonical_id, b.id)
        FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
        LEFT JOIN canonical ca ON ca.node_id = a.id LEFT JOIN canonical cb ON cb.node_id = b.id
        WHERE e.type = 'SAME_AS' AND a.key IN ('m..smith@enron.com', 'mark.smith@enron.com', 'mike.smith@enron.com')
          AND b.key IN ('m..smith@enron.com', 'mark.smith@enron.com', 'mike.smith@enron.com')
        ORDER BY e.confidence DESC;"""
    smith = [{"a": r[0], "b": r[1], "extractor": r[2], "score": float(r[3]), "same_cluster": r[4] == r[5]}
             for r in psql("igneous_eval_poster", smith_sql)]
    names_sql = """SELECT key, name FROM nodes WHERE type = 'Person'
                   AND key IN ('m..smith@enron.com', 'mark.smith@enron.com', 'mike.smith@enron.com') ORDER BY key;"""
    smith_names = dict(psql("igneous_eval_poster", names_sql))
    joined = next(r for r in smith if {r["a"], r["b"]} == {"m..smith@enron.com", "mark.smith@enron.com"})
    bridge = next(r for r in smith if {r["a"], r["b"]} == {"m..smith@enron.com", "mike.smith@enron.com"})
    assert joined["same_cluster"] and not bridge["same_cluster"] and bridge["score"] >= 0.5
    refused = next(s for s in ig["enron"]["smith"]["replay"] if s["outcome"] == "refused")
    assert set(refused["link"]) == {"m..smith@enron.com", "mike.smith@enron.com"}

    alex = ig["persona"]["alex_chen"]
    alex_sql = """SELECT CASE WHEN key LIKE 'linkedin:%' THEN 'LinkedIn profile' WHEN key LIKE '%@%' THEN 'address'
                  ELSE 'other' END, count(*) FROM nodes WHERE type = 'Person' AND name = 'Alex Chen' GROUP BY 1 ORDER BY 1;"""
    alex_kinds = {k: int(n) for k, n in psql("igneous_persona_poster", alex_sql)}
    # The classmate's profile: the LinkedIn Alex Chen in no cluster. Every pair it is in scores 0 (ambiguous name).
    lone = [i for i, h in alex["clusters"].items() if int(i) == h
            and any(p["b_id"] == int(i) and p["b"] == "LinkedIn profile" for p in alex["pairs"])]
    assert len(lone) == 1
    lone_pairs = [p for p in alex["pairs"] if int(lone[0]) in (p["a_id"], p["b_id"])]
    assert lone_pairs and all(p["score"] == 0.0 and p["ambiguous_name"] for p in lone_pairs)
    two_addresses = next(p for p in alex["pairs"] if p["a"] == p["b"] == "address")

    en = ig["enron"]["er_labels_score"]["present"]
    pe = ig["persona"]["er_labels_score"]["present"]

    def metrics(r):
        tp, fp, fn = r["tp"], r["fp"], r["fn"]
        return {"precision": {"k": tp, "n": tp + fp, "value": tp / (tp + fp), "ci95": wilson(tp, tp + fp)},
                "recall": {"k": tp, "n": tp + fn, "value": tp / (tp + fn), "ci95": wilson(tp, tp + fn)}}

    return {
        "a_rule": {
            "source": "igneous.graph.resolve.score (code at 597dd3f) on invented identities with one name "
                      "(name similarity 1.0), run read-only by figures/identity_igneous.py",
            "name_alone": bars["name alone"],
            "same_mail_domain": bars["+ same mail domain"],
            "same_user_name_before_at": bars["+ same user name before the @"],
            "rare_correspondents_in_common": bars["+ rare correspondents in common (weight 3, Jaccard 1.0)"],
            "rare_correspondents_at_the_edge_weight3_jaccard015": bars["+ correspondents at the edge: weight 3.0, "
                                                                       "Jaccard 0.15"],
            "phone_exact_name": bars["phone (no mail of its own), exact name"],
            "linkedin_exact_name": bars["LinkedIn profile (no mail of its own), exact name"],
            "name_share": 0.4, "threshold": 0.5,
            "alex_chen": {
                "source": "resolve.bearers / resolve.candidates on igneous_persona_poster (read-only); identity kinds "
                          "by psql: " + " ".join(alex_sql.split()),
                "identities_named_alex_chen": alex_kinds,
                "bearers_resolve_counts": alex["n_bearers"], "bearers": alex["bearers"],
                "classmate_profile_pairs": lone_pairs,
                "two_alex_chen_addresses_score": two_addresses["score"],
                "people_named_alex_chen_in_the_answer_key": 2,
            },
            "persona_er_links": alex["er_links"],
        },
        "b_cluster_check": {
            "source": "igneous_eval_poster (six Enron mailboxes), read-only: " + " ".join(smith_sql.split()) +
                      " ; clustering order and first-name check replayed with resolve.refresh_canonical's rules "
                      "(figures/identity_igneous.py)",
            "names": smith_names, "links": smith,
            "joined_score": joined["score"], "bridge_score": bridge["score"],
            "refused_because": refused["names_that_cannot_be_one_person"],
            "clusters_when_checked": [refused["cluster_a"], refused["cluster_b"]],
            "replay": ig["enron"]["smith"]["replay"],
        },
        "c_results": {
            "source": "api/eval/er_labels.py score (Enron, igneous_eval_poster) and the same scoring on "
                      "persona/gold/people.json (persona_eval.people_pairs, igneous_persona_poster), present pairs, "
                      "run read-only 2026-12-03 by figures/identity_igneous.py; Wilson 95% intervals computed here",
            "enron": {"labels": ig["enron"]["er_labels_score"]["labels"], "pairs": en["clusters"]["pairs"],
                      "true_pairs": en["clusters"]["tp"] + en["clusters"]["fn"],
                      "igneous": {**metrics(en["clusters"]), "counts": en["clusters"]},
                      "matching_names": {**metrics(en["same name"]), "counts": en["same name"]}},
            "persona": {"labels": ig["persona"]["er_labels_score"]["labels"], "pairs": pe["clusters"]["pairs"],
                        "true_pairs": pe["clusters"]["tp"] + pe["clusters"]["fn"],
                        "igneous": {**metrics(pe["clusters"]), "counts": pe["clusters"]},
                        "matching_names": {**metrics(pe["same name"]), "counts": pe["same name"]}},
            "enron_gain": {"true_pairs": en["clusters"]["tp"] - en["same name"]["tp"],
                           "false_merges": en["clusters"]["fp"] - en["same name"]["fp"]},
        },
    }


# --- drawing helpers ------------------------------------------------------------------------------------------------
ASC, DESC = 0.74, 0.22  # Inter's cap-ish ascent and descent, as fractions of the size, for collision boxes
BOXES: list[tuple[str, float, float, float, float]] = []  # (what, x0, y0, x1, y1) of every text and mark
WORDS: list[str] = []
DRAWN: list[str] = []  # every string set in the figure, in drawing order


def descent(t: str, size: float) -> float:
    """How far below the baseline the text's ink goes: only letters with descenders (and @, brackets) go below."""
    return DESC * size if re.search(r"[gjpqy@()\[\]{},;]", t) else 0.02 * size


def text(s: Svg, x, y, t, size=S.LABEL, weight=400, fill=S.INK, anchor="start", family="sans", count=True, **kw):
    w = measure.width(t, size, weight, family)
    x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
    BOXES.append((f"text:{t}", x0, y - ASC * size, x0 + w, y + descent(t, size)))
    DRAWN.append(t)
    if count:
        WORDS.extend(t.split())
    s.text(x, y, t, size=size, weight=weight, fill=fill, anchor=anchor, family=family, **kw)
    return x0, x0 + w


def halo(s: Svg, x, y, t, size=S.LABEL, weight=400, anchor="start"):
    """A paper-coloured outline under a label, drawn first, so a line passing behind the label breaks around it."""
    s.parts.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="Inter, sans-serif" font-size="{size}" '
                   f'font-weight="{weight}" text-anchor="{anchor}" fill="{S.PAPER}" stroke="{S.PAPER}" '
                   f'stroke-width="9" stroke-linejoin="round">{escape(t)}</text>')


def runs(s: Svg, x, y, parts, size, anchor="start"):
    """One line of text in several styles: parts = [(text, weight, fill)]."""
    widths = [measure.width(t, size, wt) for t, wt, _ in parts]
    total = sum(widths)
    x0 = {"start": x, "middle": x - total / 2, "end": x - total}[anchor]
    whole = "".join(t for t, _, _ in parts)
    BOXES.append(("text:" + whole, x0, y - ASC * size, x0 + total, y + descent(whole, size)))
    DRAWN.append(whole)
    for t, _, _ in parts:
        WORDS.extend(t.split())
    s.text(x0, y, [(t, {"font-weight": wt, "fill": f}) for t, wt, f in parts], size=size)
    return x0, x0 + total


def mark(what, x0, y0, x1, y1):
    BOXES.append((f"mark:{what}", min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))


def check_tick(s: Svg, x, y, size=S.LABEL, fill=S.INK2):
    """A check mark drawn as a path (one weight with the crosses), centred vertically on y, starting at x."""
    h = size * 0.5
    s.path(f"M{x:.1f},{y:.1f} L{x + h * 0.38:.1f},{y + h * 0.4:.1f} L{x + h:.1f},{y - h * 0.5:.1f}",
           stroke=fill, sw=3.2)
    mark("tick", x, y - h * 0.5, x + h, y + h * 0.4)
    return x + h


def cross(s: Svg, x, y, r=7.5, fill=S.WRONG, sw=3.6):
    s.cross(x, y, r, stroke=fill, sw=sw)
    mark("cross", x - r, y - r, x + r, y + r)


def collisions() -> list[str]:
    bad = []
    for i, a in enumerate(BOXES):
        for b in BOXES[i + 1:]:
            if not (a[0].startswith("text") or b[0].startswith("text")):
                continue
            if a[1] < b[3] - 0.5 and b[1] < a[3] - 0.5 and a[2] < b[4] - 0.5 and b[2] < a[4] - 0.5:
                bad.append(f"{a[0]!r} x {b[0]!r}")
    return bad


# --- the figure -----------------------------------------------------------------------------------------------------
def draw(d: dict) -> Svg:
    s = Svg(W_IN, H_IN)
    W, H = s.w, s.h
    a = d["a_rule"]

    # ===== (a) the rule: left column ===========================================================================
    LW = 425.0            # column width
    X0 = 2.0              # where every bar starts (score 0)
    SC = 370.0            # points per 1.0 of score
    xs = lambda v: X0 + v * SC  # noqa: E731
    BH = 14.0             # bar height
    GAP = 29.0            # from a bar's bottom to the next label's baseline
    LEAD = 31.0           # between the lines of one label
    rows = [  # (label, name's share, total, outcome)
        ("name alone", a["name_alone"], a["name_alone"], "apart"),
        ("+ same mail domain", a["name_share"], a["same_mail_domain"], "linked"),
        ("+ same user name before the @", a["name_share"], a["same_user_name_before_at"], "linked"),
        ("+ rare correspondents in common", a["name_share"], a["rare_correspondents_in_common"], "linked"),
    ]
    assert a["phone_exact_name"] == a["linkedin_exact_name"]
    y0 = 26.0             # first label's baseline
    x5 = xs(a["threshold"])
    y = y0
    bar_rows = []
    for label, share, total, outcome in rows:
        halo(s, X0, y, label)
        text(s, X0, y, label)
        top = y + 8
        bar_rows.append((top, share, total, outcome))
        y = top + BH + GAP
    # the rule for an identity with no mail of its own, set apart from the two-address rungs
    y += 10
    for dy, t in ((0, "phone or LinkedIn,"), (LEAD, "name nobody else bears")):
        halo(s, X0, y + dy, t)
        text(s, X0, y + dy, t)
    lone_top = y + LEAD + 8
    y = lone_top + BH + GAP
    text(s, X0, y, "two Alex Chens")
    alex_top = y + 8
    line_bottom = alex_top + BH + 2

    def value(top, v, outcome):
        """The score after the bar's end; a bar that stops short of the line has its score just past the line, so
        the gap between the two shows the shortfall."""
        cy = top + BH / 2
        x = xs(v) + 8 if (v >= a["threshold"] or v == 0) else x5 + 9
        _, vx1 = text(s, x, cy + 0.36 * S.LABEL + 3, f"{v:.2f}" if v else "0", weight=600, count=False)
        if outcome == "linked":
            check_tick(s, vx1 + 9, cy)
        else:
            cross(s, vx1 + 17, cy)
        return vx1

    for top, share, total, outcome in bar_rows:
        s.rect(xs(0), top, share * SC, BH, fill=S.MUTED)
        mark("bar", xs(0), top, xs(share), top + BH)
        if total > share:
            s.rect(xs(share), top, (total - share) * SC, BH, fill=S.INFERRED)
            mark("bar", xs(share), top, xs(total), top + BH)
        value(top, total, outcome)
    v = a["phone_exact_name"]
    s.rect(xs(0), lone_top, v * SC, BH, fill=S.MUTED)
    mark("bar", xs(0), lone_top, xs(v), lone_top + BH)
    value(lone_top, v, "linked")
    vx1 = value(alex_top, 0.0, "apart")
    cy = alex_top + BH / 2
    text(s, vx1 + 36, cy + 0.36 * S.LABEL, "joins neither", fill=S.INK2)
    text(s, LW, cy + 0.36 * S.TAG, "synthetic student", size=S.TAG, fill=S.MUTED, anchor="end")

    line_top = y0 - ASC * S.LABEL - 2
    text(s, x5 + 8, y0, "linked ≥ 0.5", weight=600, fill=S.INK)
    # the 0.5 line: light behind the labels, dark where it crosses each bar's row; it ends above the row with no bar
    zone_bottom = lone_top + BH + 6
    s.parts.insert(0, f'<line x1="{x5:.2f}" y1="{line_top:.2f}" x2="{x5:.2f}" y2="{zone_bottom:.2f}" '
                      f'stroke="{S.FAINT}" stroke-width="{S.THIN}"/>')
    for top in [r[0] for r in bar_rows] + [lone_top]:
        s.line(x5, top - 5, x5, top + BH + 5, stroke=S.INK, sw=S.THIN + 0.5, cap="butt")

    # ===== (b) the cluster check: under (a) ====================================================================
    b = d["b_cluster_check"]
    y_dot = line_bottom + 62
    y_score = y_dot - 22
    xa, xb, xc = 72.0, 210.0, 355.0
    s.line(xa, y_dot, xb, y_dot, stroke=S.INFERRED_TINT, sw=28)   # one person: the cluster M Smith has joined
    mark("hull", xa - 14, y_dot - 14, xb + 14, y_dot + 14)
    s.line(xa, y_dot, xb, y_dot, stroke=S.INFERRED, sw=S.BOLD - 1)
    s.line(xb + 9, y_dot, xc - 9, y_dot, stroke=S.WRONG, sw=S.BOLD - 1, dash="10 8", cap="butt")
    for x in (xa, xb, xc):
        s.circle(x, y_dot, 9, fill=S.INK2, stroke=S.PAPER, sw=2)
        mark("dot", x - 9, y_dot - 9, x + 9, y_dot + 9)
    text(s, (xa + xb) / 2, y_score, f"{b['joined_score']:.3f}", weight=600, fill=S.INFERRED, anchor="middle",
         count=False)
    xcross = 274.0
    s.rect(xcross - 12, y_dot - 12, 24, 24, fill=S.PAPER)  # a gap in the dashes for the cross
    cross(s, xcross, y_dot, r=8)
    text(s, xcross, y_score, f"{b['bridge_score']:.3f}", weight=600, fill=S.WRONG, anchor="middle", count=False)
    y_name = y_dot + 14 + 4 + ASC * S.LABEL
    names = b["names"]
    text(s, xa, y_name, names["mark.smith@enron.com"], anchor="middle")
    text(s, xb, y_name, names["m..smith@enron.com"], weight=700, anchor="middle")
    text(s, xc, y_name, names["mike.smith@enron.com"], anchor="middle")
    y_call = y_name + 34
    runs(s, LW, y_call, [("refused: ", 700, S.WRONG), ("Mark ≠ Mike", 700, S.INK)], S.CALLOUT, anchor="end")
    s.line(xcross, y_dot + 11, xcross, y_call - ASC * S.CALLOUT - 4, stroke=S.INK2, sw=S.HAIR)
    text(s, 0, y_call, "Enron", size=S.TAG, fill=S.MUTED)

    # ===== (c) results: right column ===========================================================================
    c = d["c_results"]
    RX = 455.0
    PX0, PX1 = RX + 125, W - 20
    lo, hi = 0.6, 1.0
    xv = lambda v: PX0 + (v - lo) / (hi - lo) * (PX1 - PX0)  # noqa: E731
    SUB = 24.0            # Igneous above, matching names below
    groups = [("Enron", f"{c['enron']['pairs']} AI-labelled pairs", c["enron"]),
              ("Synthetic student", f"{c['persona']['pairs']} pairs, answer key", c["persona"])]
    y = 24.0
    bands = []
    for gi, (title, sub, g) in enumerate(groups):
        text(s, RX, y, title, weight=700)
        text(s, RX, y + 26, sub, size=S.SMALL, fill=S.MUTED)
        y_row = y + 26 + 30
        band_top = y_row - 14
        rec_y = None
        for metric in ("precision", "recall"):
            y_ig, y_nm = y_row, y_row + SUB
            text(s, RX, (y_ig + y_nm) / 2 + 0.36 * S.LABEL, metric)
            for yy_, who, col in ((y_ig, "igneous", S.INFERRED), (y_nm, "matching_names", S.MUTED)):
                m = g[who][metric]
                ci0, ci1 = m["ci95"]
                s.line(xv(ci0), yy_, xv(ci1), yy_, stroke=col, sw=S.STROKE, cap="round")
                s.circle(xv(m["value"]), yy_, 7.5, fill=col, stroke=S.PAPER, sw=1.5)
                mark(f"ci:{who}", xv(ci0) - 2, yy_ - 7.5, xv(ci1) + 2, yy_ + 7.5)
                if gi == 0 and metric == "precision":
                    if who == "igneous":
                        text(s, xv(ci0) - 12, yy_ + 0.36 * S.LABEL, "Igneous", weight=700, fill=S.INFERRED,
                             anchor="end")
                    else:
                        text(s, xv(ci0) - 12, yy_ + 0.36 * S.SMALL, "matching names", size=S.SMALL,
                             fill=S.MUTED, anchor="end")
            if metric == "recall":
                rec_y = y_ig
            y_row += 2 * SUB + 12
        band_bottom = y_row - 12 - SUB + 14
        bands.append((band_top, band_bottom))
        y = band_bottom
        if gi == 0:
            gain = c["enron_gain"]
            y_c1 = band_bottom + 34
            _, x_c1 = runs(s, PX0, y_c1, [(f"+{gain['true_pairs']} true pairs", 700, S.INFERRED)], S.CALLOUT)
            text(s, PX0, y_c1 + 31, f"for +{gain['false_merges']} false merges")
            x_pt = xv(g["igneous"]["recall"]["value"])
            s.line(x_c1 + 6, y_c1 - 12, x_pt - 3, rec_y + 9, stroke=S.INK2, sw=S.HAIR)
            y = y_c1 + 31 + 46
    for t, bt in bands:
        for v in (0.6, 0.7, 0.8, 0.9, 1.0):
            s.parts.insert(0, f'<line x1="{xv(v):.2f}" y1="{t:.2f}" x2="{xv(v):.2f}" y2="{bt:.2f}" '
                              f'stroke="{S.RULE}" stroke-width="{S.HAIR}"/>')
    y_tick = bands[-1][1] + 30
    for v in (0.6, 0.7, 0.8, 0.9, 1.0):
        text(s, xv(v), y_tick, f"{v:.1f}", size=S.SMALL, fill=S.MUTED, anchor="middle", count=False)
    return s


def main() -> None:
    d = gather()
    s = draw(d)
    bad = collisions()
    bad += [f"outside the figure: {b[0]!r}" for b in BOXES
            if b[1] < -0.5 or b[2] < -0.5 or b[3] > s.w + 0.5 or b[4] > s.h + 0.5]
    words = [w for w in WORDS if any(ch.isalpha() for ch in w)]
    OUT_SVG.write_text(s.render())
    commit = subprocess.run(["git", "-C", str(API.parent), "rev-parse", "--short", "HEAD"], capture_output=True,
                            text=True, check=True).stdout.strip()
    d["measured"] = {"date": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), "commit": commit,
                     "databases": ["igneous_eval_poster (six Enron mailboxes)",
                                   "igneous_persona_poster (synthetic student)"],
                     "access": "read-only (default_transaction_read_only=on; READ ONLY transactions); no model calls"}
    d["figure"] = {"size_in": [W_IN, H_IN], "words_rule": "a word is a whitespace-separated token with a letter",
                   "in_figure_words": len(words), "words": words, "strings_drawn": DRAWN}
    OUT_JSON.write_text(json.dumps(d, indent=1, default=str))
    print(f"wrote {OUT_SVG} and {OUT_JSON}; {len(words)} words")
    for x in bad:
        print("OVERLAP", x)


if __name__ == "__main__":
    main()
