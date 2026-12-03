"""The QR code in the title band: it opens the repository (public), where the README says how to run Igneous.

    vc11/venv/bin/python figures/qr.py      writes figures/qr.svg (3.0 x 3.0 in, ink on transparent)"""
import re
import sys
from pathlib import Path

import segno

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lib"))
from style import INK  # noqa: E402

URL = "https://github.com/jasonli2446/igneous"

qr = segno.make(URL, error="q", micro=False)
out = HERE / "qr.svg"
qr.save(out, kind="svg", scale=10, border=0, dark=INK, light=None, xmldecl=False, svgns=True)
svg = out.read_text()
n = qr.symbol_size(border=0, scale=10)[0]
svg = re.sub(r'width="\d+" height="\d+"', f'width="3.0in" height="3.0in" viewBox="0 0 {n} {n}"', svg, count=1)
out.write_text(svg)
print(f"wrote {out}: version {qr.version}, error level {qr.error}, {qr.symbol_size(border=0)} modules -> {URL}")
