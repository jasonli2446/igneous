# Figure briefs (shared by every figure builder)

Root: `/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/poster2/` (written `P/` below).

## Read first
- The story, and your figure's section in it: `P/story/STORY.md` (v4; it is the spec). The review it answers:
  `P/story/REVIEW.md` (true wordings, numbers that check out).
- Craft: `P/substance/11-visual-craft.md` §4 (five tests, twelve techniques), §5 (words vs figure), §6.1 (sizes), §6.3
  (colour), §6.4 (annotation), §6.6 (provenance), §6.7 (evaluation charts). Exemplar images: `P/exemplars/`.
- Your mechanism's substance map(s) in `P/substance/` (named in your brief).
- The shared library in `P/build/lib/`: `style.py` (the ONLY source of colours, type sizes, strokes), `svg.py` (SVG writer
  in points at print size, 72 pt = 1 in), `measure.py` (text widths from the real font files: fit every label with it),
  `preview.py` (renders an SVG through Typst with the poster's fonts, exactly as the page will).

## Deliver
- `P/build/figures/<name>.py`: queries its data read-only and writes `P/build/figures/<name>.svg` at exactly the size
  below (root `<svg width="…in" height="…in">`), and `P/build/data/<name>.json` with every value it draws and the query
  or file each came from. Run it with `P/vc11/venv/bin/python` (it has typst, matplotlib, numpy). If you need Igneous's own
  functions, run from `/home/user/igneous/api` with `uv run --offline python` and a read-only session
  (`igneous.db.read_only_session()`), then write JSON your figure script reads.
- Previews: `P/vc11/venv/bin/python P/build/lib/preview.py P/build/figures/<name>.svg P/build/preview/<name>.png 25`
  (whole, as from 3 m) and again at 72 dpi as `<name>@72.png` (detail, as from 1 m). Look at both and iterate until it
  is right: nothing overlapping, nothing clipped, every label legible, the concept readable in 3 seconds.
- A final message of at most 300 words: what the figure shows, every number in it with its source, and anything you
  could not make true.

## Rules
- **Embody the concept.** Pass the bullet, finger, arrow-meaning, squint and instance tests. No words in boxes, no
  decorative icons, logos, drop shadows or gradients. One meaning per mark; say it in a legend sentence if needed.
- **Draw only the figure.** No panel heading and no running prose: the page sets those in Typst around your figure.
  In-figure text is direct labels and callouts only: a callout is a short bold phrase plus at most one line, on a thin
  leader line, where the eye already is. Respect your word budget.
- **True and measured.** Every number is a real count or measurement queried read-only now. Postgres localhost:5432,
  user/password igneous, `PGOPTIONS='-c default_transaction_read_only=on'`. Databases: `igneous_persona_poster` (the
  synthetic student), `igneous_eval_poster` (six Enron mailboxes), `igneous_scale` (120,139 emails). Never connect to
  `igneous_personal`. Never write to a database, run a pipeline or a sync, or change git state. Every sentence in the
  figure must be literally true of the code and data (no "every"/"never"/"all" unless it is).
- **Sizes:** nothing below 24 pt (`style.SMALL`); labels 26 pt (`style.LABEL`); callouts 30 pt (`style.CALLOUT`);
  dataset tag 22 pt (`style.TAG`) in a corner, e.g. "Synthetic student · 4,013 records · AI model off".
- **Colours (meanings fixed across the poster):** `INFERRED` (the accent) = a link a rule inferred, and what the claim is
  about; `READ` = read straight from a record; record types per `RECORD_TYPE`; `YOURS` = your word; `WRONG` =
  rejected/refused/missed (always with a dash or a cross too); `AI` = judged by an AI model. Grey for context. At most
  about four colour categories per figure.
- **Background transparent** (the page is `PAPER`); `TINT` only for a quiet backdrop. Words: "chapter" (the app calls
  them projects); "record type"; "AI assistant" (MCP); no jargon a chemistry or law judge would not know, or define it.
- Don't read the old poster (`/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/poster/`)
  or any slide deck. Don't touch other figures' files.

## The eight figures

| name | where | size (in) | in-figure words | maps |
|---|---|---|---|---|
| `lead_flow` | Lead: "how it works, to scale" | 13.4 × 5.2 | ≤ 45 | 02, 01, 07 |
| `hero_map` | Hero: the map | 43.4 × 11.2 | ≤ 80 | 02, 04, 05, 09 |
| `chapters` | §1 | 18.3 × 5.4 | ≤ 70 | 04 |
| `identity` | §2 | 11.8 × 6.8 | ≤ 60 | 03, 08 |
| `consistency` | §3 | 11.8 × 6.8 | ≤ 45 | 02, 01 |
| `lifecycle` | §4 | 12.6 × 6.8 | ≤ 70 | 05, 02 |
| `privacy` | §5 | 11.8 × 6.8 | ≤ 70 | 07 |
| `answers` | §6 | 11.8 × 6.8 | ≤ 60 | 06, 08 |
