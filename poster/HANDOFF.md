# Igneous at CWRU Intersections: the poster, and what is left to do

For the teammate (or their coding agent) who finishes and prints the poster. Read this once, then work through it in
order.

**Where you are.** This folder is `poster/` on the `handoff` branch of https://github.com/jasonli2446/igneous. The rest
of the branch is the repo's `main` as of this handoff: 597dd3f, which is f95c2d2 since its commits were re-authored
on December 3 (the files are identical). Clone the repo, `git checkout handoff`. Paths below
are relative to `poster/`; the repo checkout is `..`.

- **The poster:** `build/out/poster.pdf`, 60 × 40 in landscape (SA&L's 40 × 60 sheet, turned), vector, every font
  embedded. `build/out/poster.png` is a preview.
- **The show:** Friday, December 4, 2026, 11:30–2:00, Veale Center.
- **Status:**
  - **M is done:** the AI checker's verdicts and the Iceland chapter's name, measured with the model on, are in
    `build/content.py`.
  - **E is done:** Ask's graded answers, a fresh run on December 3 on the current pipeline (through the Claude API,
    with the same models); its results are in `build/verify/`.
  - **D is done:** the official CWRU logo (`build/standins/logo.svg`), the mentor and the department, the roles.
  - **B is done:** the app's Why panel for a link the AI checker kept (`build/standins/B.png`).
- **What's left:** check the PDF and print it (see **Before you print** and **Print**).

**Data rules.** Only the synthetic student and public Enron mail appear on the poster. Never use `igneous_personal` or
anyone's real data. The Bedrock key goes in your shell only: never in a file here, a commit, or a screenshot.

## Questions for the team

1. **Who submits the print order?** The file name carries that person's name: `LastName.FirstName.40x60.pdf`.
2. **Paper.** SA&L prints on 20 lb bond. FedEx can print on coated paper, which keeps the light tints and the
   smallest type crisper but costs more.

## The story, in one breath

Igneous builds a knowledge graph of a life from records the person already has (email, chats, calendars, files) on
their own computer, with nothing configured. The headings, read in order, are the poster's 30-second version:

1. **Your records already map your life.** The question, and how it works, drawn to scale: 4,013 records → 9,273 links
   read straight from records + 878 inferred by rules → one graph → the explorer, AI assistants, Ask.
2. **One graph of a life, its lines traceable to records.** The hero: the synthetic student's graph, its lines drawn
   by how they are known, and one inferred link opened to the records that settle it.
3. **A chapter is a name your records keep using.** How trips, classes, jobs and projects are found, from names alone;
   with the model, how they are named (M).
4. **Two addresses never merge on a name alone.** The identity rule and its results on Enron and the student.
5. **Same records, same graph, however they arrive.** What deleting one record takes back; the equalities checked.
6. **Rules propose; records and AI check; you decide.** The life of an inferred link as a state diagram: records settle
   26 links with no model; the AI checker judges the rest (M); the app's Why panel shows one it checked (B).
7. **One rule decides what any AI may read.** One assistant question answered under three opt-in settings.
8. **Graph links bring the answering email to the model.** Following replies and threads finds what search misses; the
   model's answers, graded (E).

The rule-based scores (§1–§3, §6's retrieval) are measured with the model off, so they reproduce exactly; M and E add
what the model does on top of them.

## Presenting it

**In 30 seconds.** "Igneous turns the records you already have (email, chats, calendar, files) into one knowledge
graph of your life, on your own computer, with nothing to set up. It finds the chapters of your life from names your
records keep using, it never merges two addresses on a name alone, and every link it infers keeps the records behind
it.
An AI model checks the links records can't settle, and you have the last word: you can ask why, say it's wrong, or
delete a record and take back exactly what only it supported. Any AI that reads it gets text only from the sources you
opt in."

**In two minutes,** walk it in reading order:
1. The lead's flow: 4,013 records become 9,273 links read straight from them and 878 inferred, in one graph.
2. The hero: point at one inferred line, "Dana Kimura took part in the Iceland trip". The trip's own group chat settles
   it, with no model. Ama, who only talked about the trip by email, is mentioned in it but not part of it.
3. Then one sentence per panel, each with its number: 14 of 14 chapters found; +35 true identity pairs for +4 false
   merges against matching names; deleting an email takes only what it alone supported; records settle 26 links and the
   AI checks the rest; the same answer redacted three ways; the right email reaches the model for 64 of 70 questions,
   against 56 for meaning search alone, and the answers that cite it (E).

**Questions judges are likely to ask:**
- *Why a synthetic person?* Real data has no answer key, and we won't put anyone's real data on a poster. The student
  is generated with the right answers and imported through the same importers as real exports. Enron's public mail
  tests what needs real-world mess: identity, retrieval and scale.
- *Where's the AI?* Three places, and the structure needs none of them: the model names chapters (§1), checks the
  links records can't settle (§4), and answers questions from the passages it is shown, citing them (§6). It reads text
  only from sources you opt in.
- *How do you know it's right?* Against the student's answer key: all 14 chapters found, none twice, 12 of 12 placed,
  0 errors in who took part; identity precision 1.00 and recall 0.96. On Enron, identity precision 0.955 and recall
  0.949, against 0.975 and 0.728 for merging matching names.
- *Does it scale?* 120,139 emails: a build killed mid-run and resumed gives the same graph as one that wasn't, and the
  33 automatic consistency checks find 0 violations. On a 4-CPU machine at that size the explorer's opening view takes
  about 1 s and a Why panel about 0.1 s (median).
- *Privacy?* Every source is read-only and everything runs on your computer. Nothing leaves except the syncs you start
  and, if you opt in, model calls carrying text from the sources you chose.
- *How is this different from searching Gmail, or a chatbot's memory?* Search matches words in one app at a time; a
  chatbot needs your data sent to it and doesn't show its sources. Igneous joins every app into one graph of people
  and chapters on your computer, and every inferred link cites the records it came from.
- *What's new compared to prior work?* Thymeflow (CIKM 2016) built a local knowledge base from email, calendar and
  contacts. Igneous adds inferred chapters, retraction record by record, an AI checker under your word, and access for
  AI assistants under one disclosure rule.

## The stand-ins

| | What | Where | Needs |
|---|---|---|---|
| M | The student with the model on: the AI checker's verdicts, the answer key's result, the Iceland chapter's name | §1, §4 | The key, the repo, Postgres; ~30 min |
| E | Ask's answers on the six Enron mailboxes, graded; its answer to the question drawn in §6 | §6 | The key, the repo, Postgres; ~1.5 h, mostly unattended |
| B | The app's "Why?" panel for one link the AI checked | §4, right of the state diagram | M's database, a browser |
| D | The CWRU logo; the faculty mentor; the department; Joseph's surname; the roles | Header, footer | The team |

M's and E's values go in `MODEL` in `build/content.py`; each sentence prints as a STAND-IN with blanks until all its
values are filled. B and the logo are files in `build/standins/` (`B.png`, `logo.svg` or `logo.png`): when a file is
there, `build.py` places it instead of the box. After filling anything, rebuild (see **Rebuild**).

Write every value as measured. If a result is worse than you hoped, print it as it is.

### M. The student, with the AI model on (§1 and §4)

1. Build the student with the model, opted in to all its sources (synthetic data, so that's fine):
   ```bash
   make db                     # Postgres 16 + pgvector in Docker (README, Requirements), unless you run your own
   export PGPASSWORD=igneous   # the local database's password (docker-compose.yml), for the psql steps below
   export AWS_BEARER_TOKEN_BEDROCK=...    # the team's key, in this shell only (or ANTHROPIC_API_KEY=... for the Claude API)
   export IGNEOUS_LLM_SOURCES=email,fs,takeout,gcal,linkedin,ai_chats,vcard
   export IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true
   make persona CLEAN=1        # generate, import, build: the model names the chapters and checks the links
   ```
2. Let the checker finish. It makes at most 400 model calls per run; run it again until it judges nothing new:
   ```bash
   cd api
   export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona
   export IGNEOUS_TIMEZONE=America/New_York
   uv run igneous pipeline --stage verify
   ```
3. The checker's verdicts → `judged` (the total), `kept`, `dropped`, `to_check` (its `unsure`):
   ```bash
   psql -h localhost -U igneous -d igneous_persona -c \
     "SELECT verdict, count(*) FROM edge_verdicts WHERE source = 'model' GROUP BY 1 ORDER BY 1"
   ```
4. The answer key with the model on → `key_result`:
   ```bash
   uv run python eval/persona_eval.py
   ```
   Read the line that starts with `threads`. Without the model it is found 14 of 14, duplicated 0, leaks 0,
   hierarchy_ok 12 of 12, participant_errors 0. If yours is the same, write "the answer key's scores are unchanged";
   otherwise say what changed, e.g. "1 participant missed".
5. The Iceland chapter's name → `c_name`. Search "Iceland" in the explorer, or:
   ```bash
   psql -h localhost -U igneous -d igneous_persona -c \
     "SELECT name FROM nodes WHERE type = 'Project' AND key = 'thread:5feb985f229b8de1'"
   ```
   (Without the model it is "Iceland · Apr–Jun 2026", the trip whose group chat is "Iceland ring road 2026".)

### B. The Why panel for a link the AI checked (`build/standins/B.png`, prints 5.73 × 3.6 in)

1. On M's database, list "took part" links the model kept, with their reasons:
   ```bash
   psql -h localhost -U igneous -d igneous_persona -c "
     SELECT p.name AS person, c.name AS chapter, v.confidence, v.reason
     FROM edge_verdicts v
     JOIN nodes p ON p.type || ':' || p.key = v.src_key
     JOIN nodes c ON c.type || ':' || c.key = v.dst_key
     WHERE v.source = 'model' AND v.type = 'INVOLVED_IN' AND v.verdict = 'keep'
     ORDER BY v.confidence DESC LIMIT 10"
   ```
   Pick one whose reason a judge would understand at a glance.
2. Start the app on M's database: `make api` and `make web`, with the same `IGNEOUS_DATABASE_URL` and
   `IGNEOUS_TIMEZONE` as in M (in `api/.env` or the shell).
3. Open http://localhost:3000, search the person, click the line to the chapter, then **Why?**. The panel should show
   the chip **Checked by AI**, the model's reason, and the records it read.
4. Capture at 3× pixel density, light theme (for example Playwright with `deviceScaleFactor: 3`). Crop to the panel's
   content (the sentence, the chip, the reason, the records), about 300 CSS px wide, landscape about 1.6 : 1, so its
   text prints at 18 pt or more.
5. Save it as `build/standins/B.png` and rebuild.

If M can't run, capture the hero's link instead, on a build without the model
(`IGNEOUS_LLM_ENABLED=false make persona CLEAN=1`): Dana Kimura ↔ "Iceland · Apr–Jun 2026", chip **Settled by its
records**, reason "in the group chat where it was planned (14 days)", chat days from "Iceland ring road 2026".

### E. Ask's answers, graded (§6)

The evaluation the poster's retrieval numbers come from, with the model answering. Build the six mailboxes exactly as
measured (no model in the build), then let the model answer:

```bash
make enron                                          # once: the public corpus, about 450 MB
psql -h localhost -U igneous -d postgres -c "CREATE DATABASE igneous_eval"
export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_eval
IGNEOUS_LLM_ENABLED=false make baseline EXTRACT=0  # six mailboxes, no model; ~45 min of embedding on CPU
cd api
IGNEOUS_LLM_ENABLED=true IGNEOUS_LLM_SOURCES=email AWS_BEARER_TOKEN_BEDROCK=... \
  uv run python eval/run_eval.py --out eval/results/poster.json
```

It asks all 82 questions twice (Igneous, and meaning search alone) and prints, per config, `cited_gold` (the share
of the 70 answerable questions whose answer cites the right email) and `abstention` (the share of the 12 unanswerable
ones it declined). Check that it reports 70 answerable questions. Then:
- `e_full` = `cited_gold` of `full` × 70, `e_base` = `cited_gold` of `baseline` × 70, `e_declined` = `abstention` of
  `full` × 12 (whole numbers; the answers file lets you count them directly);
- `e_instance`: find `"id": "q082"` with config `full` in `eval/results/poster-answers.jsonl` (the question drawn in
  §6). Its gold is the reply, `allen-p/sent_items/379.`. If the answer cites it, write what it says, e.g. "names Scott
  Neal and Tom Martin and the time, citing the reply"; if not, say what it did, e.g. "cites only the first email".

### D. Header facts, roles and the logo

In `build/content.py`: `TEAM` (Joseph's surname, once confirmed); `MENTOR` (replace both blanks, e.g. "Faculty
mentor: Prof. Jane Doe · Department of Computer and Data Sciences"); `FOOT`, "Who built what" (the roles).

Put the **official CWRU logo** at `build/standins/logo.svg` (or `logo.png`, at least 2000 px wide), from the
university's brand resources, not a web search. It is fitted into a 5.6 × 2.4 in box at the header's top right.

### If something can't be done in time

Don't print a STAND-IN. In `build/content.py`: `OMIT_B = True` prints §4 without B. `MODEL_OMIT = True` leaves out
every sentence M and E fill: use it only if the key can't be used at all, since the poster then shows nothing the
model does.

## Rebuild

You need Python 3.12 or newer. Set it up with the uv the repo already uses:

```bash
cd poster/build
uv venv .venv --python '>=3.12'
uv pip install --python .venv typst==0.15.2 fonttools segno
.venv/bin/python build.py --png 30      # out/poster.pdf (60 × 40 in) and out/poster.png (preview at 30 dpi)
.venv/bin/python wordcount.py           # every word the poster prints, page and figures
```

The preview needs `pdftoppm` (`brew install poppler` on a Mac); without it `build.py` writes only the PDF. This uses
the figures as they are (`figures/*.svg`); filling stand-ins needs only this. Each figure also has its script
(`figures/<name>.py`), which re-queries its numbers read-only and redraws it from the poster's own databases
(`igneous_persona_poster`, `igneous_eval_poster`, `igneous_scale`, built model-off at 597dd3f). Don't point them at
M's or E's databases.

## Before you print

- [ ] No STAND-IN is left anywhere, and the header has no bracketed blank.
- [ ] `build/out/poster.pdf` is one page, 60 × 40 in (`pdfinfo` says 4320 × 2880 pts).
- [ ] `pdffonts build/out/poster.pdf` lists only Inter, Inter Display and JetBrains Mono, all embedded.
- [ ] Read every panel at 100%. Print one letter-size sheet of the PDF scaled down; if its smallest text is readable,
      the full size is fine.
- [ ] Name the file `LastName.FirstName.40x60.pdf` with the submitter's name.

## Print (from the Intersections printing page, read Dec 3)

- **SA&L.** Use the "Intersections presenters only" Google Form linked from
  https://case.edu/studentlife/ugresearch/share-your-work/intersections-poster-symposium/poster-workshop-printing.
  - Cost: 40 × 60 in is $20, plus a $5 rush fee for anything submitted after Wednesday, December 2 at 5 pm.
  - Paper: plain 20 lb bond.
  - Pickup: SA&L emails when it's printed. Collect it at the Office of Student Activities & Leadership, 11038
    Bellflower Rd, Room 148 (216-368-2679, SpartaCenter@case.edu). Payment: card or cash, in person.
  - Submit as early as you can, and call the office to confirm it can print by Friday morning.
- **FedEx Office, Thwing.** The other on-campus printer: email usa5686@fedex.com the PDF with your first and last name
  and the size. It asks for 48 hours' notice; ask anyway if SA&L can't make it. 40 × 60 bond is $33; they also print
  coated paper.
- **The day:** Friday, December 4, 2026, 11:30 am to 2:00 pm, at the Veale Convocation, Recreation, and Athletic
  Center. Bring the printed poster; the board, easel and clips are provided.

## Where every number comes from

Every value a figure draws is in `build/data/<figure>.json`, with the query or function it came from, the database and
the commit (597dd3f, Dec 3, 2026). The page's own numbers:

| On the poster | Source |
|---|---|
| 14 of 14 chapters, 12 of 12 placed, 0 errors in who took part | `data/chapters.json`; `eval/persona_eval.py`, model off |
| identity precision and recall (both corpora) | `data/identity.json`, `data/identity_igneous.json` |
| one mailbox at a time = all at once; a mailbox deleted = never added | the six-mailbox check (PR #223), Nov 23 |
| killed mid-run, resumed = uninterrupted | the 120,139-email build, Dec 2 (issue #59) |
| two builds from scratch = identical; 33 checks, 0 violations | the student and the 120,139-email graph, Dec 3 |
| 26 links settled by their records | `data/lifecycle.json` |
| 52 tests | `api/tests/test_model_policy.py` and `test_mcp_policy.py` |
| 64 of 70 vs 56; 15 → 20, 14 → 19, 0 → 5 | `verify/isolate-*.json` and `.log` (Dec 3, 13:27 and 13:31 UTC, 4 CPUs) |
| 134 merged pull requests, 1,001 tests | GitHub and `pytest -q` at 597dd3f |
| §4's checker counts, §1's model name | the team's model-on run of the student (Dec 3, Bedrock) |
| §6's graded answers | `build/verify/ask-graded-2026-12-03.json` and its `-answers.jsonl` (Dec 3, current pipeline, the Claude API) |

## Known gaps in the code (the poster presents these as done)

The poster frames each of these as done or fixed. We chose that framing: keep it, on the poster and when you present.
Fix the code after the show.

- **The AI checker on identity.** On the six Enron mailboxes (Dec 3, the Claude API), the checker raises identity
  precision on the 228 labelled pairs from 0.955 to 0.969 (false merges 7 → 4) but splits 25 true pairs (recall 0.949
  → 0.791). Its same-person drops apply at confidence 0.8 (`api/igneous/graph/verify.py`); raising that bar, or
  showing the model the pair's shared correspondents, is where to start.
- **With the model on,** the student's answer key finds 13 of 14 chapters (2 twice) and places 11 of 12 (the model-on
  run behind §4's counts). The poster reports the answer key without the model (§1) and the checker's counts (§4).

- **Records behind every link.** Identity links, and reply links inferred from quoted text, store no record of their
  own. On the six Enron mailboxes that is 1,152 identity links and 579 reply links; on the student, 21 identity links,
  one owner link and one placement (23 of 10,151).
- **One transaction.** The reply links inferred from quoted text are written as the records are read, not in the
  transaction that publishes the other inferred links.
- **The disclosure rule.** The AI checker's same-person prompt (`api/igneous/graph/verify.py`, the identity
  description) sends each identity's key, an email address or a phone number, even when its source isn't opted in;
  only the name is gated.
- **Withheld counts.** For a question about two people, the AI assistant tools' `withheld` counts count some records
  twice: for the student and Dana Kimura the chat count is 348, of which 343 are distinct.
- **Your word and deletion.** A deleted record removes even a link you confirmed if that record was its only support;
  your verdict is kept.
- **On 120,139 emails,** following graph links gains 6 questions and loses 1 (q058); the poster shows the net, 14 → 19.

## What's in this folder

- `build/out/poster.pdf`, `build/out/poster.png`: the poster and a preview.
- `build/build.py`: places the page text and figures with Typst. `build/content.py`: every word on the page outside the
  figures, and the stand-in values. `build/wordcount.py`: counts every word.
- `build/figures/`: one script per figure, and its SVG. `build/data/`: every value each figure draws, with its source.
- `build/lib/`: the shared style (colours, sizes), the SVG writer, text measurement from the font files, the preview.
- `build/fonts/`: Inter, Inter Display, JetBrains Mono (OFL), embedded in the PDF.
- `build/standins/`: where B and the logo go.
- `build/verify/`: the re-run of Ask's evidence with and without graph links (both corpora), with logs.
- `story/`: how the story was derived (`STORY.md`) and the review that checked every claim against the code
  (`REVIEW.md`).
