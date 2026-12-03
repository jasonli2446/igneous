"""Count every word the poster prints: the page text in content.py and the text inside each figure's SVG.

    vc11/venv/bin/python wordcount.py [-v]      -v also lists each figure's text lines

A word is a whitespace-separated token (a number such as 0.40 is one word), counted the same way in both places."""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import content as C  # noqa: E402
from build import SIZES  # noqa: E402

NS = "{http://www.w3.org/2000/svg}"


def svg_lines(path: Path) -> list[str]:
    """Each <text> element's string, its <tspan>s joined, in document order. A label drawn twice at one place (a halo
    under the text) counts once."""
    out, seen = [], set()
    for t in ET.parse(path).getroot().iter(f"{NS}text"):
        s = " ".join("".join(t.itertext()).split())
        key = (t.get("x"), t.get("y"), s)
        if s and key not in seen:
            seen.add(key)
            out.append(s)
    return out


def main() -> None:
    page = 0
    for k, v in vars(C).items():
        if not k.isupper() or k == "QR_URL":
            continue
        if isinstance(v, str):
            page += C.words(v)
        elif isinstance(v, list):
            page += sum(C.words(a) + C.words(b) for a, b in v)
    print(f"{'page text':14s} {page:5d}")
    total = page
    for name in SIZES:
        path = ROOT / "figures" / f"{name}.svg"
        if not path.exists():
            print(f"{name:14s}   (not built)")
            continue
        lines = svg_lines(path)
        n = sum(C.words(s) for s in lines)
        total += n
        print(f"{name:14s} {n:5d}")
        if "-v" in sys.argv:
            for s in lines:
                print(f"{'':16s}{s}")
    print(f"{'TOTAL':14s} {total:5d}")


if __name__ == "__main__":
    main()
