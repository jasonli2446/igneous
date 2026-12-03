"""Text widths from the poster's own font files, so figures can size cards, wrap lines and avoid collisions without a
browser. Advance widths only (no kerning): Inter's kerning moves a line by about 1%, so callers leave a little room."""
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FILES = {
    ("sans", 400, False): "Inter-Regular.ttf", ("sans", 400, True): "Inter-Italic.ttf",
    ("sans", 500, False): "Inter-Medium.ttf", ("sans", 600, False): "Inter-SemiBold.ttf",
    ("sans", 700, False): "Inter-Bold.ttf",
    ("display", 500, False): "InterDisplay-Medium.ttf", ("display", 600, False): "InterDisplay-SemiBold.ttf",
    ("display", 700, False): "InterDisplay-Bold.ttf", ("display", 800, False): "InterDisplay-ExtraBold.ttf",
    ("display", 900, False): "InterDisplay-Black.ttf",
    ("mono", 400, False): "JetBrainsMono-Regular.ttf", ("mono", 500, False): "JetBrainsMono-Medium.ttf",
}


@lru_cache(maxsize=None)
def _font(family: str, weight: int, italic: bool):
    key = (family, weight, italic)
    if key not in FILES:  # nearest weight of the family
        options = [k for k in FILES if k[0] == family and k[2] == italic] or [k for k in FILES if k[0] == family]
        key = min(options, key=lambda k: abs(k[1] - weight))
    f = TTFont(FONTS / FILES[key], lazy=True)
    return f.getBestCmap(), f["hmtx"].metrics, f["head"].unitsPerEm


def width(text: str, size: float, weight: int = 400, family: str = "sans", italic: bool = False) -> float:
    """The advance width of text, in points, at size points."""
    cmap, metrics, upm = _font(family, weight, italic)
    space = metrics[cmap[ord(" ")]][0]
    total = 0
    for ch in text:
        glyph = cmap.get(ord(ch))
        total += metrics[glyph][0] if glyph else space
    return total * size / upm


def wrap(text: str, size: float, max_w: float, weight: int = 400, family: str = "sans") -> list[str]:
    """Greedy line breaks so no line is wider than max_w points."""
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}" if line else word
        if line and width(trial, size, weight, family) > max_w:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines
