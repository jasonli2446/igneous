# The Igneous poster: source

The poster is built from data, not drawn by hand: every number, dot and name comes from a fresh build of Igneous's
synthetic persona or from a measurement in the repo. Rebuilding on a newer commit updates the poster. HANDOFF.md
says what is still to fill in and how to print it.

## How it is put together

1. **`src/make_data.sh <igneous checkout> [database] [--seeds]`** reads the graph and writes `inputs/`. It:
   - builds the persona from scratch into its own database (`make persona`);
   - runs `src/extract.py`, which reads the graph and the threads stage's own rules into `inputs/data.json`;
   - scores the persona against its answer key (`inputs/eval.txt`);
   - prints the prompts a hosted model would get about the trip, for three opt-in settings (`inputs/prompts/`);
   - with `--seeds`, scores Mira built from two other seeds (`inputs/seeds.json`).
   - It never calls a model.
   - Two measurements on Enron are kept as they were measured, each with its source: `inputs/evidence.json` (Ask's
     evidence) and `inputs/enron_er.json` (identity, with its same-name baseline).
2. **`src/figures.py`** draws each figure from `inputs/` as SVG, at the size of its box on the page (`src/layout.py`):
   - its parts: the header, three hero steps, the pipeline strip, four panels, the results column, the agent panel
     and the footer;
   - type is set in points at print size, with widths measured from the font files (`src/measure.py`), so lines wrap
     and labels fit without a browser.
3. **`src/build.py`** places the SVGs on one 60 × 40 in page (`out/poster.html`).
4. **`src/render.cjs`** prints that page with Chromium to `out/poster.pdf`, which is vector with the fonts embedded,
   and to `out/poster.png` for previews.

`src/preview.cjs figures/<name>.svg out/<name>.png 1` renders one figure for checking.

## Stand-ins

`standins.json` holds the text ones; `assets/standins/` holds the images (A.svg or A.png, B.png, logo.svg or logo.png).
A figure draws a labelled stand-in until its value or file exists. `src/agent_card.py` turns a recorded Claude Code
session into stand-in A.

## Type and colour

- **Type:**
  - Inter for text;
  - Inter Display for titles and numbers;
  - JetBrains Mono for record text quoted as stored.
  - All are under the SIL Open Font License (`assets/fonts/*.txt`).
- **Sizes at print:**
  - the headline is 168 pt, and its answer 56 pt;
  - the story's steps are 56 pt, the panels' titles 42 pt;
  - captions are 28–30 pt;
  - labels are 24–26 pt;
  - nothing in prose is under 24 pt;
  - quoted record text is 21 pt.
- **Colour:**
  - ink and greys for records;
  - one accent (vermilion) for what Igneous found;
  - CWRU blue for structure.
