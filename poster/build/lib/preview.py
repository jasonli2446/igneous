"""Render one figure SVG the way the poster will: through Typst with the poster's fonts, then to PNG.

    python lib/preview.py figures/hero.svg preview/hero.png [dpi]

dpi 20-30 shows the whole figure as from 3 m; 72-100 shows detail as from 1 m. Uses the Typst in poster2/vc11/venv
(run this file with that venv's python)."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import typst

BUILD = Path(__file__).resolve().parent.parent
FONTS = BUILD / "fonts"


def size_in(svg: Path) -> tuple[float, float]:
    head = svg.read_text()[:400]
    w = re.search(r'width="([\d.]+)in"', head)
    h = re.search(r'height="([\d.]+)in"', head)
    if not (w and h):
        raise SystemExit(f"{svg}: the root <svg> needs width and height in inches")
    return float(w[1]), float(h[1])


def main() -> None:
    svg, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 30
    w, h = size_in(svg)
    with tempfile.TemporaryDirectory() as tmp:
        doc = Path(tmp) / "p.typ"
        doc.write_text(f'#set page(width: {w}in, height: {h}in, margin: 0pt, fill: rgb("#FBFAF6"))\n'
                       f'#image("{svg}", width: {w}in, height: {h}in)\n')
        pdf = Path(tmp) / "p.pdf"
        typst.compile(str(doc), output=str(pdf), font_paths=[str(FONTS)], root="/")
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-singlefile", str(pdf), str(out.with_suffix(""))],
                       check=True)
    print(f"wrote {out} ({w} x {h} in at {dpi} dpi)")


if __name__ == "__main__":
    main()
