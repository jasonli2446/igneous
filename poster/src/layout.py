"""The poster's grid, in inches from the top-left corner of a 60 x 40 inch landscape sheet. Figures are drawn at the
size of the box they sit in, so what is set here is what prints.

Five columns of 10.8 in with 0.8 in gutters inside a 1.4 in margin. The hero spans columns 1-4 above the pipeline
strip; the four panels sit under it; column 5 holds the results and, under them, the agent.
"""
PAGE_W, PAGE_H = 60.0, 40.0
MARGIN = 1.4
GUTTER = 0.8
COL = 10.8
N_COLS = 5


def col_x(i: int) -> float:
    """Left edge of column i (0-based)."""
    return MARGIN + i * (COL + GUTTER)


def span(i: int, n: int) -> float:
    """Width of n columns starting at column i, with the gutters between them."""
    return n * COL + (n - 1) * GUTTER


HEADER = dict(x=MARGIN, y=MARGIN, w=PAGE_W - 2 * MARGIN, h=6.6)
TOP = HEADER["y"] + HEADER["h"] + 0.6           # where the body starts
STRIP_Y, STRIP_H = 23.2, 3.2
BOTTOM_Y = STRIP_Y + STRIP_H + 0.6
FOOT_Y = PAGE_H - MARGIN - 0.55

HERO = dict(x=col_x(0), y=TOP, w=span(0, 4), h=STRIP_Y - 0.6 - TOP)
STRIP = dict(x=col_x(0), y=STRIP_Y, w=span(0, 4), h=STRIP_H)
PANELS = [dict(x=col_x(i), y=BOTTOM_Y, w=COL, h=FOOT_Y - 0.35 - BOTTOM_Y) for i in range(4)]
RESULTS = dict(x=col_x(4), y=TOP, w=COL, h=STRIP_Y + STRIP_H - TOP)
AGENT = dict(x=col_x(4), y=BOTTOM_Y, w=COL, h=FOOT_Y - 0.35 - BOTTOM_Y)
FOOTER = dict(x=MARGIN, y=FOOT_Y, w=PAGE_W - 2 * MARGIN, h=0.55)

# Inside the hero: lanes over columns 1-2, the two other steps stacked over columns 3-4, on the page's grid.
HERO_LEFT_W = span(0, 2)
HERO_RIGHT_W = span(2, 2)

# Figure sizes (inches), each the box it is placed in.
FIG = {
    "lanes": (HERO_LEFT_W, HERO["h"]),
    "fate": (HERO_RIGHT_W, (HERO["h"] - 0.4) / 2),
    "people": (HERO_RIGHT_W, (HERO["h"] - 0.4) / 2),
    "strip": (STRIP["w"], STRIP["h"]),
    "identities": (COL, PANELS[0]["h"]),
    "placement": (COL, PANELS[0]["h"]),
    "checks": (COL, PANELS[0]["h"]),
    "privacy": (COL, PANELS[0]["h"]),
    "results": (COL, RESULTS["h"]),
    "agent": (COL, AGENT["h"]),
    "header": (HEADER["w"], HEADER["h"]),
}
