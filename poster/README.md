# The Igneous poster (CWRU Intersections, December 4, 2026)

- `build/out/poster.pdf`: the print file, 60 × 40 in landscape. `build/out/poster.png` is a preview.
- `HANDOFF.md`: what is left to fill in, how to fill it, how to rebuild, and how to print. Start there.
- `build/`: the source. `build.py` places the page; `content.py` holds every word on the page outside the figures and
  the stand-in values; `figures/` has one script and one SVG per figure; `data/` has every value each figure draws,
  with the query it came from; `FIGURES.md` is the brief the figures were drawn to.
- `story/`: how the story was derived from the code and data (`STORY.md`), and the review that checked every claim
  (`REVIEW.md`).
