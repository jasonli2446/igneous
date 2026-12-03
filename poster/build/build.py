"""Assemble the poster: content.py's words and figures/*.svg, placed on one 60 x 40 in page by Typst.

    vc11/venv/bin/python build.py [--png DPI]

Writes out/poster.typ, out/poster.pdf and out/poster.png. A figure that doesn't exist yet is drawn as a labelled
placeholder, so the page can be checked while figures are built. All geometry is in inches; every vertical gap is
explicit (stacks), so nothing depends on Typst's paragraph spacing."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT))
import content as C  # noqa: E402
import style as S  # noqa: E402

FIG, OUT, STANDINS = ROOT / "figures", ROOT / "out", ROOT / "standins"

# --- the grid (inches) ----------------------------------------------------------------------------------------------
M, W = 1.0, 58.0                 # margin; usable width
GUT = 0.6                        # gutter between columns
TITLE_H, ROW1_H, ROW_H, FOOT_H = 3.6, 12.6, 8.8, 2.5
LEAD_W = 14.0
HERO_W = W - LEAD_W - GUT        # 43.4
COL = (W - 2 * GUT) / 3          # 18.93
Y_TITLE = M
Y_ROW1 = Y_TITLE + TITLE_H + 0.5
Y_ROW2 = Y_ROW1 + ROW1_H + 0.4
Y_ROW3 = Y_ROW2 + ROW_H + 0.4
Y_FOOT = Y_ROW3 + ROW_H + 0.4
HEAD_GAP = 0.38                  # heading baseline to what follows
B_H = 3.6                        # stand-in B's box height

# figure name -> (width, height) in inches, as commissioned in FIGURES.md
SIZES = {"lead_flow": (13.4, 5.2), "hero_map": (43.4, 11.2), "chapters": (18.3, 5.4), "identity": (11.8, 6.8),
         "consistency": (11.8, 6.8), "lifecycle": (12.6, 6.8), "privacy": (11.8, 6.8), "answers": (11.8, 6.8)}

PREAMBLE = f"""
#set page(width: 60in, height: 40in, margin: 0in, fill: rgb("{S.PAPER}"))
#set text(font: "{S.SANS}", size: {S.BODY}pt, fill: rgb("{S.INK}"), hyphenate: false, lang: "en")
#set par(justify: false, leading: 0.42em, spacing: 0.6em)
#set block(spacing: 0pt)
#let ink = rgb("{S.INK}")
#let ink2 = rgb("{S.INK2}")
#let muted = rgb("{S.MUTED}")
#let accent = rgb("{S.INFERRED}")
#let head(body) = block(text(font: "{S.DISPLAY}", weight: "bold", size: {S.HEAD}pt, fill: ink, body))
#let prose(size: {S.BODY}pt, fill: ink, body) = block(width: 100%, text(size: size, fill: fill, body))
#let missing(name, w, h) = block(width: w, height: h, stroke: (paint: rgb("{S.FAINT}"), thickness: 3pt,
  dash: "dashed"), inset: 0.3in, text(size: 30pt, fill: muted)[figure: #name])
#let standin(w, h, body) = block(width: w, height: h, fill: rgb("{S.TINT}"), stroke: (paint: accent,
  thickness: 3pt, dash: "dashed"), inset: 0.3in, text(size: 26pt, fill: ink2)[
    #text(weight: "bold", fill: accent, tracking: 0.08em)[STAND-IN] #linebreak() #body])
"""


def esc(s: str) -> str:
    """Escape Typst markup characters that are text here; keep *bold* and _italic_."""
    for a, b in (("\\", "\\\\"), ("#", "\\#"), ("$", "\\$"), ("@", "\\@"), ("<", "\\<"), ("[", "\\["),
                 ("]", "\\]"), ("`", "\\`"), ("//", "/\\/"), ("~", "\\~")):
        s = s.replace(a, b)
    return s


def fig(name: str) -> str:
    w, h = SIZES[name]
    path = FIG / f"{name}.svg"
    if path.exists():
        return f'image("{path}", width: {w}in, height: {h}in)'
    return f'missing("{name} ({w} × {h} in)", {w}in, {h}in)'


def standin_file(stem: str) -> Path | None:
    """A filled stand-in: standins/<stem>.svg, .png or .jpg, whichever exists."""
    for ext in (".svg", ".png", ".jpg"):
        if (STANDINS / f"{stem}{ext}").exists():
            return STANDINS / f"{stem}{ext}"
    return None


def place(x: float, y: float, w: float, h: float, body: str) -> str:
    return f'#place(top + left, dx: {x:.3f}in, dy: {y:.3f}in, block(width: {w:.3f}in, height: {h:.3f}in, {body}))\n'


def stack(*items: str, gap: float) -> str:
    return f'stack(dir: ttb, spacing: {gap}in, {", ".join(items)})'


def head(s: str) -> str:
    return f'head[{esc(s)}]'


def prose(s: str, size: float = S.BODY, fill: str = "ink") -> str:
    return f'prose(size: {size}pt, fill: {fill})[{esc(s)}]'


def model_sentence(template: str, size: float, fill: str = "ink") -> str | None:
    """A sentence measured with the AI model (content.MODEL): plain prose once every value is filled; until then a
    STAND-IN with a blank where each missing value goes; None when MODEL_OMIT leaves it out."""
    if C.MODEL_OMIT:
        return None
    parts = re.split(r"\{(\w+)\}", template)  # text, key, text, key, ..., text
    keys = parts[1::2]
    if all(C.MODEL.get(k) not in (None, "") for k in keys):
        return prose(template.format(**{k: C.MODEL[k] for k in keys}), size, fill)
    blank = '#box(width: 1.6em, height: 0.7em, stroke: (bottom: 2.5pt + accent))'
    body = "".join(esc(t.replace("*", "")) if n % 2 == 0 else
                   (esc(str(C.MODEL[t])) if C.MODEL.get(t) not in (None, "") else blank)
                   for n, t in enumerate(parts))
    return (f'block(width: 100%, stroke: (paint: accent, thickness: 2.5pt, dash: "dashed"), inset: 0.16in, '
            f'text(size: {size}pt, fill: ink2)[#text(weight: "bold", fill: accent, tracking: 0.06em)[STAND-IN M] '
            f'{body}])')


def title_band() -> str:
    # gaps differ per line: kicker→title 0.32, title→team 0.62 (the title's descenders), team→course 0.24
    left = (f'stack(dir: ttb, '
            f'text(font: "{S.DISPLAY}", weight: "bold", size: 44pt, tracking: 0.16em, fill: accent)[{esc(C.KICKER)}], '
            f'v(0.32in), text(font: "{S.DISPLAY}", weight: "black", size: 132pt, fill: ink)[{esc(C.TITLE)}], '
            f'v(0.62in), text(size: 36pt, weight: "semibold")[{esc(C.TEAM)}], '
            f'v(0.24in), text(size: 28pt, fill: ink2)[{esc(C.COURSE + (' · ' + C.MENTOR if C.MENTOR else ''))}])')
    qr = FIG / "qr.svg"
    qr_body = (f'image("{qr}", width: 3.0in, height: 3.0in)' if qr.exists()
               else 'missing("QR to the repository", 3.0in, 3.0in)')
    url = (f'block(width: 9.0in, align(right, stack(dir: ttb, spacing: 0.22in, '
           f'text(size: 26pt, fill: muted)[{esc(C.QR_LABEL)}], '
           f'text(size: 28pt, weight: "semibold")[{esc(C.QR_URL)}])))')
    # The university's wordmark sits above the link, both right-aligned against the QR code; the official CWRU logo is a
    # wide two-line lockup, so it gets the column's width rather than a box of its own.
    logo_file = standin_file("logo")
    logo = (f'block(width: 9.0in, height: 1.05in, align(right + top, image("{logo_file}", width: 9.0in, '
            f'height: 1.05in, fit: "contain")))' if logo_file
            else 'standin(9.0in, 1.05in)[D: the CWRU logo (official artwork)]')
    right = (f'stack(dir: ltr, spacing: 0.5in, '
             f'block(width: 9.0in, height: 3.0in, stack(dir: ttb, {logo}, v(1fr), {url})), {qr_body})')
    rule = f'#place(top + left, dx: {M}in, dy: {Y_TITLE + TITLE_H + 0.2:.3f}in, line(length: {W}in, ' \
           f'stroke: 2pt + rgb("{S.RULE}")))\n'
    return (place(M, Y_TITLE, 36.0, TITLE_H, left)
            + f'#place(top + right, dx: -{M}in, dy: {Y_TITLE + 0.25:.3f}in, {right})\n' + rule)


def lead() -> str:
    body = stack(head(C.LEAD_HEAD),
                 stack(prose(C.LEAD_BODY, 35), prose(C.LEAD_QUESTION, 35), prose(C.LEAD_WHY, 35, "ink2"), gap=0.3),
                 gap=HEAD_GAP)
    return (place(M, Y_ROW1, LEAD_W, ROW1_H, body)
            + place(M, Y_ROW1 + ROW1_H - SIZES["lead_flow"][1], LEAD_W, SIZES["lead_flow"][1], fig("lead_flow")))


def hero() -> str:
    x = M + LEAD_W + GUT
    return place(x, Y_ROW1, HERO_W, ROW1_H, stack(head(C.HERO_HEAD), fig("hero_map"), gap=HEAD_GAP))


def side_panel(x: float, y: float, heading: str, name: str, side: str) -> str:
    fw = SIZES[name][0]
    tw = COL - fw - GUT
    grid = f'grid(columns: ({fw}in, {tw:.3f}in), column-gutter: {GUT}in, {fig(name)}, block(width: {tw:.3f}in, {side}))'
    return place(x, y, COL, ROW_H, stack(head(heading), grid, gap=HEAD_GAP))


def panels() -> str:
    xs = [M, M + COL + GUT, M + 2 * (COL + GUT)]
    out = ""
    # §1: a band of text under the heading, the figure across the whole panel
    s1_parts = [prose(C.S1_BODY, 28), model_sentence(C.S1_MODEL, 28), prose(C.S1_RESULT, 28, "ink2")]
    s1 = stack(head(C.S1_HEAD), stack(*[x for x in s1_parts if x], gap=0.2), gap=HEAD_GAP)
    out += place(xs[0], Y_ROW2, COL, ROW_H, s1)
    out += place(xs[0] + (COL - SIZES["chapters"][0]) / 2, Y_ROW2 + ROW_H - SIZES["chapters"][1],
                 SIZES["chapters"][0], SIZES["chapters"][1], fig("chapters"))
    out += side_panel(xs[1], Y_ROW2, C.S2_HEAD, "identity",
                      stack(prose(C.S2_BODY, 33), prose(C.S2_KEY, 28, "ink2"), gap=0.4))
    checks = ", ".join(
        f'block(width: 100%, par(leading: 0.3em)[#text(size: 26pt, weight: "semibold")[{esc(a)}] #linebreak() '
        f'#text(size: 24pt, fill: muted)[{esc(b)}]])' for a, b in C.S3_CHECKS)
    out += side_panel(xs[2], Y_ROW2, C.S3_HEAD, "consistency",
                      stack(prose(C.S3_BODY, 28), f'stack(dir: ttb, spacing: 0.22in, {checks})', gap=0.34))
    b_w = COL - SIZES["lifecycle"][0] - GUT
    b_file = standin_file("B")
    if b_file:
        b = f'image("{b_file}", width: {b_w:.3f}in, height: {B_H}in, fit: "contain")'
    else:
        b = (f'standin({b_w:.3f}in, {B_H}in)[B: the app\'s "Why?" panel for one link the AI model checked (chip '
             f'"Checked by AI"): its reason and the records it read. Steps: HANDOFF.md.]')
    words4 = [x for x in (prose(C.S4_BODY, 26), model_sentence(C.S4_MODEL, 26)) if x]
    side4 = (stack(*words4, gap=0.22) if C.OMIT_B and not b_file else stack(b, *words4, gap=0.26))
    out += side_panel(xs[0], Y_ROW3, C.S4_HEAD, "lifecycle", side4)
    side5 = stack(f'block(width: 100%, fill: rgb("{S.INFERRED_TINT}"), inset: 0.24in, radius: 0.06in, '
                  f'{prose(C.S5_RULE, 32)})', prose(C.S5_BODY, 30, "ink2"), gap=0.36)
    out += side_panel(xs[1], Y_ROW3, C.S5_HEAD, "privacy", side5)
    s6 = [prose(C.S6_BODY, 26), prose(C.S6_RESULT, 26), model_sentence(C.S6_MODEL, 26)]
    out += side_panel(xs[2], Y_ROW3, C.S6_HEAD, "answers", stack(*[x for x in s6 if x], gap=0.26))
    return out


def footer() -> str:
    n = len(C.FOOT)
    cw = (W - (n - 1) * GUT) / n
    cols = ", ".join(
        stack(f'text(size: 26pt, weight: "bold")[{esc(h)}]', prose(t, S.SMALL, "ink2"), gap=0.2)
        for h, t in C.FOOT)
    rule = f'line(length: {W}in, stroke: 2pt + rgb("{S.RULE}"))'
    return place(M, Y_FOOT, W, FOOT_H,
                 stack(rule, f'grid(columns: ({cw:.3f}in,) * {n}, column-gutter: {GUT}in, {cols})', gap=0.3))


def page() -> str:
    return PREAMBLE + title_band() + lead() + hero() + panels() + footer()


def main() -> None:
    import typst
    OUT.mkdir(exist_ok=True)
    src = OUT / "poster.typ"
    src.write_text(page())
    typst.compile(str(src), output=str(OUT / "poster.pdf"), font_paths=[str(ROOT / "fonts")], root="/")
    dpi = sys.argv[sys.argv.index("--png") + 1] if "--png" in sys.argv else "20"
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm", "-r", dpi, "-png", "-singlefile", str(OUT / "poster.pdf"), str(OUT / "poster")],
                       check=True)
        print(f"wrote {OUT / 'poster.pdf'} and poster.png at {dpi} dpi")
    else:
        print(f"wrote {OUT / 'poster.pdf'} (no preview: pdftoppm is not installed; on a Mac, brew install poppler)")


if __name__ == "__main__":
    main()
