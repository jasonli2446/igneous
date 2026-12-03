"""Assemble the poster: every figure (figures/*.svg, drawn by src/figures.py) placed at its box in src/layout.py on
one 60 x 40 inch page, written to out/poster.html; src/render.cjs prints it to a vector PDF and a preview PNG.

    python src/build.py            # figures + page
"""
import subprocess
import sys
from pathlib import Path

import layout

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / "figures"


def place(name: str, box: dict, dy: float = 0.0) -> str:
    svg = (FIG / f"{name}.svg").read_text()
    return (f'<div class="fig" id="{name}" style="left:{box["x"]}in;top:{box["y"] + dy}in;'
            f'width:{box["w"]}in;height:{box["h"] - dy}in">{svg}</div>')


def main() -> None:
    subprocess.run([sys.executable, str(ROOT / "src" / "figures.py"), str(ROOT / "inputs" / "data.json"), str(FIG)],
                   check=True, stdout=subprocess.DEVNULL)
    hero = layout.HERO
    right_x = hero["x"] + layout.HERO_LEFT_W + layout.GUTTER
    fate_h, people_h = layout.FIG["fate"][1], layout.FIG["people"][1]
    parts = [
        place("header", layout.HEADER),
        place("lanes", dict(x=hero["x"], y=hero["y"], w=layout.HERO_LEFT_W, h=hero["h"])),
        place("fate", dict(x=right_x, y=hero["y"], w=layout.HERO_RIGHT_W, h=fate_h)),
        place("people", dict(x=right_x, y=hero["y"] + hero["h"] - people_h, w=layout.HERO_RIGHT_W, h=people_h)),
        place("strip", layout.STRIP),
        place("results", layout.RESULTS),
        place("agent", layout.AGENT),
        place("footer", layout.FOOTER),
    ] + [place(n, box) for n, box in zip(("identities", "placement", "checks", "privacy"), layout.PANELS)]
    # Hairlines between the hero's steps and between the columns, on the page grid.
    rules = [
        dict(x=right_x - layout.GUTTER / 2, y=hero["y"], w=0, h=hero["h"]),
        dict(x=right_x, y=hero["y"] + fate_h + 0.2, w=layout.HERO_RIGHT_W, h=0),
        dict(x=layout.col_x(4) - layout.GUTTER / 2, y=hero["y"], w=0, h=layout.AGENT["y"] + layout.AGENT["h"] - hero["y"]),
        dict(x=layout.MARGIN, y=layout.HEADER["y"] + layout.HEADER["h"] + 0.3, w=layout.PAGE_W - 2 * layout.MARGIN, h=0),
    ] + [dict(x=layout.col_x(i) - layout.GUTTER / 2, y=layout.BOTTOM_Y, w=0, h=layout.PANELS[0]["h"]) for i in (1, 2, 3)]
    lines = "".join(f'<div class="rule" style="left:{r["x"]}in;top:{r["y"]}in;width:{r["w"]}in;height:{r["h"]}in">'
                    f'</div>' for r in rules)
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Igneous: Who went to Lisbon with me?</title>
<link rel="stylesheet" href="../src/fonts.css">
<style>
@page {{ size: {layout.PAGE_W}in {layout.PAGE_H}in; margin: 0; }}
html, body {{ margin: 0; padding: 0; background: #FFFFFF; }}
.page {{ position: relative; width: {layout.PAGE_W}in; height: {layout.PAGE_H}in; overflow: hidden; background: #FFFFFF; }}
.fig {{ position: absolute; }}
.fig > svg {{ display: block; overflow: visible; }}
.rule {{ position: absolute; border-left: 0.02in solid #D5D9DE; border-top: 0.02in solid #D5D9DE; }}
</style></head>
<body><div class="page">{lines}{''.join(parts)}</div></body></html>"""
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    (out / "poster.html").write_text(html)
    print("wrote", out / "poster.html")


if __name__ == "__main__":
    main()
