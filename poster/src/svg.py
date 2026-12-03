"""A small SVG writer for the poster's figures. Every figure is drawn in points at its printed size (72 points to the
inch), so a 26-point label in a figure is 26 points on paper. Colours and type come from poster.css's classes."""
from html import escape

PT_PER_IN = 72

# The palette (poster.css defines the same names for HTML).
INK = "#15171A"
MUTED = "#555B63"
FAINT = "#8E949C"
RULE = "#D5D9DE"
DOT = "#B9BEC5"          # a record that is part of nothing shown
ACCENT = "#C84D14"       # what Igneous found: the trip, its records, its people (Okabe–Ito vermilion, darkened for bond)
ACCENT_TINT = "#F7E3D7"
BLUE = "#003071"         # CWRU blue: structure, headings
BLUE_TINT = "#E3E9F2"
OK = "#1B7A4C"


class Svg:
    def __init__(self, w_in: float, h_in: float):
        self.w, self.h = w_in * PT_PER_IN, h_in * PT_PER_IN
        self.parts: list[str] = []

    def add(self, s: str) -> None:
        self.parts.append(s)

    def rect(self, x, y, w, h, fill="none", stroke=None, sw=1, rx=0, opacity=None, dash=None, cls=None):
        a = f'x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{fill}"'
        if stroke:
            a += f' stroke="{stroke}" stroke-width="{sw}"'
        if rx:
            a += f' rx="{rx}"'
        if opacity is not None:
            a += f' opacity="{opacity}"'
        if dash:
            a += f' stroke-dasharray="{dash}"'
        if cls:
            a += f' class="{cls}"'
        self.add(f"<rect {a}/>")

    def circle(self, x, y, r, fill="none", stroke=None, sw=1, opacity=None):
        a = f'cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{fill}"'
        if stroke:
            a += f' stroke="{stroke}" stroke-width="{sw}"'
        if opacity is not None:
            a += f' opacity="{opacity}"'
        self.add(f"<circle {a}/>")

    def line(self, x1, y1, x2, y2, stroke=INK, sw=1, dash=None, cap="round", opacity=None):
        a = f'x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{stroke}" stroke-width="{sw}" stroke-linecap="{cap}"'
        if dash:
            a += f' stroke-dasharray="{dash}"'
        if opacity is not None:
            a += f' opacity="{opacity}"'
        self.add(f"<line {a}/>")

    def path(self, d, stroke=INK, sw=1, fill="none", dash=None, opacity=None, cap="round", join="round", marker=None):
        a = f'd="{d}" stroke="{stroke}" stroke-width="{sw}" fill="{fill}" stroke-linecap="{cap}" stroke-linejoin="{join}"'
        if dash:
            a += f' stroke-dasharray="{dash}"'
        if opacity is not None:
            a += f' opacity="{opacity}"'
        if marker:
            a += f' marker-end="url(#{marker})"'
        self.add(f"<path {a}/>")

    def cross(self, x, y, r, stroke=MUTED, sw=1.6):
        self.line(x - r, y - r, x + r, y + r, stroke, sw)
        self.line(x - r, y + r, x + r, y - r, stroke, sw)

    def text(self, x, y, s, size=26, weight=400, fill=INK, anchor="start", family="sans", italic=False,
             baseline=None, spacing=None, cls=None):
        fam = {"sans": "Inter, sans-serif", "display": "'Inter Display', Inter, sans-serif",
               "mono": "'JetBrains Mono', monospace"}[family]
        a = (f'x="{x:.2f}" y="{y:.2f}" font-family="{fam}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
             f'text-anchor="{anchor}"')
        if italic:
            a += ' font-style="italic"'
        if baseline:
            a += f' dominant-baseline="{baseline}"'
        if spacing is not None:
            a += f' letter-spacing="{spacing}"'
        if cls:
            a += f' class="{cls}"'
        if isinstance(s, str):
            self.add(f"<text {a}>{escape(s)}</text>")
        else:  # [(text, {attrs}), ...] runs as tspans
            runs = "".join(f'<tspan {" ".join(f"{k}=\"{v}\"" for k, v in attrs.items())}>{escape(t)}</tspan>'
                           for t, attrs in s)
            self.add(f"<text {a}>{runs}</text>")

    def lines(self, x, y, rows, size=26, leading=1.28, **kw):
        """Several lines of text, top line's baseline at y."""
        for i, row in enumerate(rows):
            self.text(x, y + i * size * leading, row, size=size, **kw)

    def markers(self) -> str:
        return (f'<defs><marker id="arrow" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" '
                f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker>'
                f'<marker id="arrow-accent" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" '
                f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{ACCENT}"/></marker>'
                f'<marker id="arrow-muted" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" '
                f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{FAINT}"/></marker></defs>')

    def render(self) -> str:
        w_in, h_in = self.w / PT_PER_IN, self.h / PT_PER_IN
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w_in:.3f}in" height="{h_in:.3f}in" '
                f'viewBox="0 0 {self.w:.2f} {self.h:.2f}">' + self.markers() + "".join(self.parts) + "</svg>")
