# Igneous at CWRU Intersections: the poster, and what is left to fill in

For the teammate (or their coding agent) who finishes the poster. Read this once top to bottom, then work through the
checklist at the end.

**Where you are.** This folder is `poster/` on the `handoff` branch of https://github.com/jasonli2446/igneous. The rest
of the branch is the repo's `main` as of this handoff. `git clone` the repo, `git checkout handoff`, `cd poster`.
Paths below are relative to `poster/`, and the repo checkout is `..`.

- **The poster:** `out/poster.pdf`, 60 × 40 in landscape, vector, fonts embedded.
- **Show:** Friday, December 4, 2026, 11:30–2:00.
- **What's left:** everything on it is final except the **stand-ins**, the places marked STAND-IN or [in brackets]. Each
  one needs something this build could not make here:
  - a capture from running the product;
  - a fact only the team has;
  - a measurement that needs the Bedrock key.
- **What you do:** this file says what each one is, where it goes, how to make it, what it should show, and how to
  rebuild.
  - D (names and logo) must be filled.
  - A and B are best filled. If you can't, set them to `"omit"` and the panels print without them.
  - C and E are optional and leave no trace when empty.

**Data rules.** Only the synthetic persona (Mira) and the public Enron mail appear on the poster. Never use
`igneous_personal` or anyone's real data. Never put a secret (the Bedrock key, a token) in a file here.

## The story, in one breath

The headline is Mira's question: **"Who went to Lisbon with me?"** Mira is a student we generated, two years of records
with an answer key. Every number on the poster is measured on her or on public Enron mail, and comes from
`inputs/` (see Where every number comes from).

The poster's parts are numbered as they appear: steps 1–3 in the hero, then 4–8 for the parts under the pipeline
strip. The strip marks each of them on its stage.

1. **Hero (steps 1–3), how Igneous answers the question:**
   1. Her trip is 36 of her 4,013 records, across six kinds of source.
   2. Igneous finds it from a burst of the word "Lisbon": 33 records in 58 days, 3.8 × the word's usual rate. The 26
      fare-sale ads are set aside first.
   3. The people in the trip's own group chat are Dana, Sofia and Rafael. Their links are settled by those records,
      with no model.
2. **The strip** is the pipeline with Mira's counts.
3. **Four panels**, one per stage:
   - who is who (Dana is four identities, one person; two Alex Chens stay two);
   - where each thread belongs;
   - every link cites its records and says who checked it;
   - what a hosted model may read.
4. **The right column**, "Does it work?": the scores against her answer key (and on two other seeds of her life),
   on Enron with baselines, at scale, and the limits. Under it, **any agent** can ask Igneous the same question over
   MCP.

## Questions for the team (Joseph is away; decide these yourselves)

1. **Who submits the print order?** Their name goes in the file name: `LastName.FirstName.40x60.pdf`.
2. **Joseph's surname, the faculty mentor and the department line** (stand-in D). Ask the mentor how they want to be
   named.
3. **The title.** The poster leads with the question and names the project in the line above it ("IGNEOUS · A
   KNOWLEDGE GRAPH OF YOUR LIFE, BUILT ON YOUR OWN COMPUTER"). If your registered abstract has a title the symposium
   expects to see, put it in that line. It is the first `svg.text` in `fig_header`, `src/figures.py`.
4. **Paper.** SA&L prints on 20 lb bond. FedEx can print on coated paper, which keeps the light tints and the
   smallest type crisper but costs more.
5. **The optional stand-ins.** C and E need the Bedrock key and about an hour. Skip them if time is short; the poster
   is complete without them.
6. **If stand-in A or B can't be captured in time,** don't print a box that still holds instructions. Set `"A": "omit"`
   or `"B": "omit"` in `standins.json` and rebuild.
   - Without A, the agent panel lists the 13 tools an agent can call.
   - Without B, the checks panel's three tiers take its full width.

7. **A product decision, recorded here because no one was awake to make it.** Northwind Robotics' hiring thread
   ("Northwind · Dec-Jan 2025") isn't drawn as a node beside the company. The company *is* that thread (issue #275,
   PR #285), and the persona's answer key counts a separate one as a duplicate. The explorer names it on Northwind's
   panel ("Also known as…") and lists its records under Northwind's sources. To show it as a separate node is a
   backbone and answer-key change; open an issue if the team wants it.

## Presenting it

**In 30 seconds.** "We built Igneous, which turns your email, chats, calendar and files into a graph of your life, on
your own computer. Ask it 'Who went to Lisbon with me?' and it finds the trip itself: 36 records across six apps,
found from a burst of one word. Then it answers from the trip's own group chat, and every link shows the records
behind it. We tested it on a synthetic student whose right answers we know. It found all 14 threads in her answer
key, from her trips and classes to her school and internship, and placed all 12 that belong under something."

**In two minutes,** walk the hero left to right:
1. Point at the haystack: the trip's 36 records among her 797 that spring.
2. Show the burst: 82 records say "Lisbon", but 26 are fare ads, set aside first. The densest 60 days pass the rule.
3. Point at who went: the chat's members, settled by its own records with no model. Theo writes to her all spring but
   never in it.
4. Then the strip, "how it's built", then the right column, "does it work".

**Questions judges are likely to ask:**
- *Why a synthetic person?* Because real data has no answer key, and we won't put anyone's real data on a poster. Mira
  is generated with the right answers. Enron's public mail tests the parts that need real-world mess: identity,
  retrieval and scale.
- *Does it need an LLM?* No. Everything on the hero runs without one. A hosted model is optional: it names threads,
  checks links that records don't settle, and answers Ask. It reads only the sources you opt in to.
- *How do you know it's right?*
  - Against her answer key: 14 of 14 threads found, 12 of 12 placed, all 13 people who took part found, and none of
    the 3 who didn't. Identities score precision 1.00 and recall 0.96 (F1 0.98), against 0.95 for merging identical
    names, which joins 3 pairs of different people.
  - On Enron, entity resolution scores F1 0.95.
  - Ask retrieves the email with the answer for 64 of 70 questions, against 56 for meaning search alone.
- *What's still wrong?* One identity stays apart (two Alex Chens). Without a model, threads get placeholder names.
  Identity joins store their match, not the records behind it (issue #313).
- *Does it scale?* We tested 120,139 emails. We killed the build mid-run and it resumed to the identical graph.
  Search answers in under half a second, and a rebuild with nothing new takes about 30 seconds.
- *Privacy?* Everything runs locally. Sources are read-only, and credentials are redacted before anything is stored.
  Nothing leaves the computer unless you opt a source in to the model.
- *Isn't 14/14 a training-set score?* Partly, and the poster says so: Mira is ours, and Igneous was built against
  her. Two other seeds of her life, with other times and everyday noise, score the same against the same answer key.
  Enron is the outside check, for identity (F1 0.95 against 0.83 for merging identical names) and retrieval.
- *How is this different from searching Gmail, or asking ChatGPT?* Search matches words in one app at a time:
  "Lisbon" returns 82 records, 26 of them ads. A chat assistant needs your data sent to it and answers without
  showing its sources. Igneous joins every app on your computer into one graph of people and threads. Each link
  cites its records, and a model sees only what you opt in to.

## The stand-ins

| | What | Where on the poster | Needs |
|---|---|---|---|
| A | An agent's session answering "Who went to Lisbon with me?" | Bottom right, "Any agent" | Claude Code, the repo, Postgres |
| B | The explorer's Why panel for Dana ↔ the Lisbon trip | Bottom row, "Checks", right half | The repo, Postgres, a browser |
| C | The name the model gives the trip (optional) | Results, "Still wrong", second line | The Bedrock key |
| D | Joseph's surname, the faculty mentor, the department, the official CWRU logo | Header | The team |
| E | Ask's answers graded with the model (optional) | Results, under the Enron bars | The Bedrock key |

Text stand-ins live in `standins.json`. An empty string draws the labelled blank; `"omit"` leaves it out.
- Image stand-ins are files in `assets/standins/`: `A.svg` or `A.png`, `B.png`, `logo.svg` or `logo.png`.
- Their keys `"A"` and `"B"` in `standins.json` take `"omit"`.
- After filling any of them, rebuild (see Rebuild).

### Before A, B, C or E: build the persona from this branch

Everything is measured on a persona built from this branch's code (`main` as of the handoff), so build it fresh.
One shared step:

```bash
git clone https://github.com/jasonli2446/igneous.git && cd igneous && git checkout handoff
make db                      # Postgres 16 + pgvector in Docker (README, Requirements), unless you run your own
make persona CLEAN=1         # generate Mira's exports, import them, build the graph: about 90 s on 4 cores
```

Then rebuild the poster's data from that same checkout (see Rebuild), so the poster's numbers and your captures agree.

### A. The agent's session (`assets/standins/A.svg`, 10.6 × 5.7 in)

**What it shows.** Claude Code, with Igneous's MCP server on the persona, is asked "Who went to Lisbon with me?". The
card shows:
- the tools it called, in order;
- the start of its answer, in its own words.

The answer should name Dana Kimura, Sofia Lindgren and Rafael Ortiz and cite the trip's group-chat days.

**Steps.**

1. Register the server on the persona, with its sources opted in (synthetic data, so that's fine):
   ```bash
   cd api
   uv run igneous mcp install --name igneous-persona --database igneous_persona --sources email,fs,takeout,gcal,linkedin,ai_chats,vcard
   uv run igneous mcp check --database igneous_persona --sources email,fs,takeout,gcal,linkedin,ai_chats,vcard
   ```
   `check` starts the server as a client would and calls each read tool once; every line should say `ok`.
2. Record one session from an empty folder, so no project files leak in:
   ```bash
   mkdir -p /tmp/agent && cd /tmp/agent
   claude -p "Using igneous: who went to Lisbon with me? Name the records that say so, in at most six lines." \
     --output-format stream-json --verbose > A.jsonl
   ```
3. Make the card. It is vector, in the poster's type, and sized to the box:
   ```bash
   cd <the repo>/poster
   .venv/bin/python src/agent_card.py /tmp/agent/A.jsonl --commit $(git rev-parse HEAD) \
     --question "Who went to Lisbon with me?"
   ```
   This writes `assets/standins/A.svg`. Rebuild, then look at the panel.
4. If the answer runs long and the card cuts it ("…"), run the session again. Or pass `--question` as is and accept
   the first lines, as long as they name the three and cite records.

**Expected.** A reference run on an earlier build is in `references/agent-sessions/02-lisbon-who-went.md`: 21 tool
calls, the right three people, every citation correct. It ran before the fix that makes `why_connected` report "who
checked: its own records" and cite the chat days, so don't reuse it. On this branch the agent should say the links
were settled by the trip's own records.

**Check before you use it.**
- Every person it names is one of Dana, Sofia, Rafael (and Mira herself).
- It invents nothing: compare its record ids with `sources` and `read_item` output in the jsonl.
- If it gets anything wrong, don't print it. Leave the stand-in, and file an issue with the jsonl.

### B. The Why panel (`assets/standins/B.png`, 5.2 × 6.2 in, at least 1040 × 1240 px)

**What it shows.** The explorer with the link between Dana Kimura and the Lisbon trip selected and its Why panel open,
showing:
- the reason: "in the group chat where it was planned (17 days)";
- the chip **Settled by its records**;
- the chat days it cites. Six, all from the group chat "Lisbon spring break".

**Steps.**

1. Start the stack on the persona: `make api` and `make web`, with the API pointed at `igneous_persona`. Set
   `IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona` and
   `IGNEOUS_TIMEZONE=America/New_York` in `api/.env` or the shell.
2. Open http://localhost:3000. The graph opens on Mira as she is now, so the spring-2025 trip isn't in her first
   ring.
3. Click **Dana Kimura**. The trip, "Lisbon · Jan-Mar 2025", comes in linked to her, and to Sofia and Rafael. Search
   "Lisbon" and picking the trip works too.
4. Click the line between Dana and the trip, then **Why?**.
5. Capture at 2× pixel density, for example with Playwright:
   ```js
   const page = await browser.newPage({ deviceScaleFactor: 2, viewport: { width: 1600, height: 1000 } });
   await page.screenshot({ path: "B-full.png" });
   ```
6. Crop to the link and the panel, portrait, about 5.2 : 6.2.
7. Save the crop as `assets/standins/B.png`. Light theme, so it sits on the white poster.

**Expected.** `references/ui-tour/25-why-dana-lisbon.png` and `26-why-dana-lisbon-panel-full.png` show the panel on an
older build. There it cites emails and has no chip. On this branch it cites the chat days and shows the chip. If yours
still cites emails or lacks the chip, the build is stale: rebuild the persona from this branch.

### C. The trip's name with the model on (optional; `standins.json` → `C_model_name`)

**What it shows.** Without a model, a thread is named by its word and months ("Lisbon · Jan–Mar 2025"); with one, the
threads judge names it. The results column's "Still wrong" line then ends: "…; with one, “Lisbon trip”."

**Steps.**

1. With the key in the environment (`AWS_BEARER_TOKEN_BEDROCK`, or `uv run igneous connect bedrock`; README, The key),
   opt the persona's sources in and rebuild its graph:
   ```bash
   cd api
   export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona
   export IGNEOUS_LLM_SOURCES=email,fs,takeout,gcal,linkedin,ai_chats,vcard IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true
   uv run igneous pipeline
   psql postgresql://igneous:igneous@localhost:5432/igneous_persona -c \
     "SELECT name FROM nodes WHERE type='Project' AND props->>'derived'='threads' AND props->'terms' ? 'Lisbon'"
   ```
2. Put that name in `standins.json` as `C_model_name`. Rebuild.

**Caution.** This build changes the persona database (names, verdicts). Do it after A and B are captured, or in a copy:
`createdb -T igneous_persona igneous_persona_model`, then point the commands at that copy.

### D. Header facts and the logo

In `standins.json`, fill in:
- `surname`: Joseph's surname;
- `mentor`: the faculty mentor's name, as it should print (for example "Prof. Jane Doe");
- `department`: the department line (for example "Department of Computer and Data Sciences").

Check the exact wording with the team and the mentor. Then put the **official CWRU logo** at
`assets/standins/logo.svg` (or `logo.png`, at least 2000 px wide). Get it from the university's brand resources, not a
web search. It is right-aligned in a 10.8 × 2.4 in box at the header's top right.

### E. Ask graded with the model (optional; `standins.json` → `E_ask_cited`, `E_ask_declined`)

**What it shows.** The poster reports whether the right email reaches Ask's model (64 of 70 vs 56 for dense search,
no model needed). With the key, grade Ask's answers themselves on the current pipeline:

```bash
make enron                                                    # once: the corpus, about 450 MB
createdb -h localhost -U igneous igneous_baseline             # password: igneous
export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_baseline
make baseline EXTRACT=0      # six mailboxes, 26,259 emails; about 45 min of embedding on CPU
cd api && IGNEOUS_LLM_SOURCES=email uv run python eval/run_eval.py   # Ask with the model; costs a few dollars
```

It writes `eval/results/<date>.json`. From the default config's row, set in `standins.json`:
- `E_ask_cited`: the number of the 70 answerable questions whose answer cites a gold email;
- `E_ask_declined`: how many of the 12 unanswerable ones it declined.

The row "answers that cite the right email" appears under the bars. Commit the results file to the repo, with its
date, commit and machine load, as `api/eval/README.md` does for the others.

## Rebuild

You need:
- Python 3.12 or newer with `fonttools` and `segno`, set up with the uv the repo already uses:
  `uv venv .venv --python '>=3.12' && uv pip install --python .venv fonttools segno`;
- Node 22 with Playwright and its Chromium (`npm i playwright && npx playwright install chromium`);
- for the data, a checkout of Igneous and Postgres as above.

```bash
cd poster
src/make_data.sh ..                 # fresh persona (its own database), data.json, scores, prompts: 100 s on 4 cores
.venv/bin/python src/build.py       # every figure, then out/poster.html
node src/render.cjs                 # out/poster.pdf (60 × 40 in) and out/poster.png
```

You only need `make_data.sh` if the code changed since `inputs/commit.txt` or you want fresh numbers. The poster as
handed off was built from that commit. Filling stand-ins needs only `build.py` and `render.cjs`.

- `make_data.sh` builds into `igneous_persona_poster`, so it never touches the persona you captured from.
- Run it on the same commit you captured A and B on.
- The Enron bars come from `inputs/evidence.json`, a measurement on the six-mailbox build. They change only if Ask's
  retrieval changes; re-measure with `run_eval.py --no-qa --pools 16`.

## Check before printing

- [ ] Open `out/poster.pdf`: one page, 60 × 40 in.
- [ ] `pdffonts out/poster.pdf` lists only Inter, Inter Display and JetBrains Mono, all embedded.
- [ ] No STAND-IN box is left that you meant to fill; the header has no [bracketed] blank.
- [ ] Zoom to 100% and read every panel. Print one 8.5 × 11 sheet of the PDF scaled down. If the smallest text is
      still readable there, it is fine at full size.
- [ ] The numbers still match `inputs/` (they come from it), and A and B were captured on the commit in
      `inputs/commit.txt`.
- [ ] Name the file `LastName.FirstName.40x60.pdf`, with the submitter's name (the page's pattern is
      LastName.FirstName.Size).

## Print (from the Intersections printing page, read Dec 3)

- **SA&L.** Use the "Intersections presenters only" Google Form linked from
  https://case.edu/studentlife/ugresearch/share-your-work/intersections-poster-symposium/poster-workshop-printing.
  - Cost: 40 × 60 in is $20, plus a $5 rush fee for anything submitted after Wednesday, December 2 at 5 pm.
  - Paper: plain 20 lb bond.
  - Pickup: SA&L emails when it's printed. Collect it at the Office of Student Activities & Leadership, 11038
    Bellflower Rd, Room 148 (216-368-2679, SpartaCenter@case.edu).
  - Payment: card or cash, in person.
  - Submit as early on Thursday as you can, and call the office to confirm it can print by Friday morning.
- **FedEx Office, Thwing.** The other on-campus printer: email usa5686@fedex.com the PDF with your first and last name
  and the size.
  - It asks for 48 hours' notice; ask them anyway if SA&L can't make it.
  - 40 × 60 bond is $33. They also print coated paper, which holds this poster's light tints and fine type better
    than bond.
- **The day:** Friday, December 4, 2026, 11:30 am to 2:00 pm, at the Veale Convocation, Recreation, and Athletic
  Center. Bring the printed poster; the board, easel and clips are provided. The board is 40 × 60 and can be turned
  to landscape.

## The code, as of this handoff

The poster was built from `main` at the commit in `inputs/commit.txt`. Tonight these merged (each PR's description
says what was checked):

| PR | What it fixed |
|---|---|
| #306 | An agent's `why_connected` and the explorer's Why panel say exactly which records back a link and who checked it |
| #316 | The right introducer named; a school is "studied at"; no newsletter as evidence; every shared message counted |
| #317 | MCP `open_node` keeps a node's own contents apart from context; `timeline` lists each record once, pairs included |
| #318 | Opening a node links who is already on screen; every class shows; namesakes told apart in search |
| #319 | `igneous mcp check` checks the server your shell configures |
| #320 | Dates as written (role months, LinkedIn years); an old job fades from your first ring |
| #321 | Ask says it needs a model before searching; the Sources page counts every record once |
| #326 | Explorer labels name their node and never collide; the opening view fits; links read the right way |
| #329 | The persona's chats read as one life; the Lisbon settlement matches its spreadsheet; CS 452 ends with the fall |
| #332 | The eval README records tonight's measurements: Ask's evidence, the same-name baseline, the other seeds |

Still open, none of them shown on the poster:
- **#313:** identity joins cite no records.
- **#322:** an organization's reason says "mail" for chat.
- **#323:** with no model, a friend's first name can make a thread.
- **#324:** a late email can stretch a class into the next term.
- **#325:** names made without a model can mislabel their months.
- **#327:** an agent can't tell two Alex Chens apart.
- **#328:** a two-person thread is called a group.
- **#330:** a date-only record's interval reads as the evening before.
- **#256 and #190:** checks that need the Bedrock key.

Don't demo the things these describe.

## Where every number comes from

`references/FACTS.md` is the ledger, with the commit, the command and the result behind each claim. In brief:
- **Mira's threads, placement, identities and retrieval:** `api/eval/persona_eval.py` on the fresh persona
  (`inputs/eval.txt`).
- **The trip, the burst, who went:** the graph itself (`src/extract.py` → `inputs/data.json`, the threads stage's own
  rules).
- **What a model would read:** `src/lisbon_prompt.py`, which prints the threads judge's exact prompt without calling
  the model (`inputs/prompts/`).
- **The two other seeds:** `inputs/seeds.json`, from `src/make_data.sh .. igneous_persona_poster --seeds`.
- **Enron entity resolution:** 0.95 F1 on 228 model-labelled pairs, against 0.83 for merging identical names
  (`inputs/enron_er.json`).
- **Scale:** 120,139 emails, kill and resume, latencies, the 32 s rebuild (`api/eval/README.md` and
  `api/eval/results/`).
- **The Enron bars:** `inputs/evidence.json`, whose `_source` says when and how they were measured. The full run is in
  `inputs/evidence-run.json`.

## What's in this folder

- `HANDOFF.md`: this file. `README.md`: how the source is put together.
- `out/poster.pdf` and `out/poster.png`: the poster as of this handoff.
- `src/`:
  - `layout.py` (the grid), `figures.py` (every figure), `build.py`, `render.cjs`, `svg.py`, `measure.py`;
  - `extract.py`, `make_data.sh`, `lisbon_prompt.py`;
  - `agent_card.py` (stand-in A), `preview.cjs` (one figure to PNG), `fonts.css`.
- `inputs/`: everything the figures draw, with the commit it came from. It isn't named `data/` because the repo ignores every folder of that name: that is where personal data lives.
- `assets/fonts/`: Inter, Inter Display, JetBrains Mono, and their SIL Open Font License texts.
- `assets/standins/`: where A, B and the logo go.
- `standins.json`: the text stand-ins.
- `references/`:
  - `FACTS.md` (the ledger), `STORY.md` (why the poster says what it says), `DESIGN-BRIEF.txt` (type sizes, word
    budget, layout research);
  - `agent-sessions/`: six earlier Claude Code sessions on the persona, each checked claim by claim;
  - `ui-tour/`: an earlier walk through the app, with NOTES.md and the frames it names.
