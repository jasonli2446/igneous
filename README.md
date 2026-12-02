# Igneous

A creation layer for personal knowledge graphs: ingest files, email, documents, and calendar into a typed,
provenance-tracked graph in Postgres + pgvector, then search and explore it. Backlog: GitHub Issues.

## Setup

### 1. Prerequisites

- **Docker**: runs Postgres 16 with pgvector (`pgvector/pgvector:pg16`, see `docker-compose.yml`). If you bring your
  own Postgres it must be 16+ with the `vector` and `pg_trgm` extensions available; the migrations create both.
- **[uv](https://docs.astral.sh/uv/)**: installs the API dependencies and Python 3.12, the version `api/.python-version`
  names and CI and the API image run (any Python from 3.12 on works).
- **Node 22** and npm for the web app (CI and the web image run 22; Next 16 needs at least 20.9).
- Optional: an AWS Bedrock API key for Ask and AI extraction (step 3). Search and the graph work without it.

```bash
git clone https://github.com/jasonli2446/igneous.git && cd igneous
```

### 2. Database and migrations

```bash
make db                                  # docker compose up -d --wait db  (Postgres on localhost:5432, user/password/db: igneous)
cd api && uv sync                        # create api/.venv
uv run alembic upgrade head              # create the schema (or `make migrate` from the repo root)
```

The default connection is `postgresql+psycopg://igneous:igneous@localhost:5432/igneous` (`api/igneous/config.py`).

Every table comes from a migration. After pulling, run `uv run alembic upgrade head` again (once per database). The
API, the CLI and the MCP server check the schema first and refuse to run on any other, with the reason and the fix:
a database behind the code, one migrated by newer code, no schema yet, or Postgres not reachable.

Upgrading to migration 0012 from an earlier one (0012 tracks which records each node and edge come from): the next
Rebuild or `igneous pipeline` reads every record into the graph once more, about a minute for the six Enron baseline
mailboxes (26k records), and then deletes what no record supports. Chunks and embeddings are kept.

Upgrading to migration 0014 (people's names in the order they are read, "Ina Rangel" for Outlook's "Rangel, Ina"): the
next Rebuild or `igneous pipeline` reads again the records that gave someone a name with a comma (3.9k of the baseline's
26k records, about 15 seconds), and everything that shows a person's name follows.

Upgrading to migration 0016 (people named by the display names in Enron's X-From and X-To, quoted ones too: "Mark
Skilling" for `"Mark Skilling" <markskilling@hotmail.com>`, not "Markskilling"): the next Rebuild or `igneous pipeline`
reads again every mail record with an X-From (all 26k of the baseline's records, about two minutes). A mailbox
synced before this migration has no X-To, X-cc or X-bcc stored, so someone only those headers name (a correspondent who
never wrote back) keeps the name their address spells until the mailbox is synced into a new database.

Upgrading to migration 0019 (any name a mail header gives an address outranks what the address spells, unless it only
shortens it: "Clifts" for coachcfb@, not "Coachcfb", but jennifer.white@'s "Jennifer White" over "J. White"): the next
Rebuild or `igneous pipeline` reads every mail record again (the baseline's 26k in about a minute).

Tests (`make test`) never use that database or your personal one, nor your `api/.env` or model credentials: each
run creates, migrates and finally drops its own `igneous_test_<pid>_<key>` database on the same server
(`api/tests/conftest.py`), so two runs can share a server, from any process namespace (a container, a sandbox).
`make check` runs the checks every pull request must pass: ruff and the tests for the API, then `next typegen`, `tsc`,
ESLint and the production build for the web app. CI runs them too, and audits the locked dependencies (`make audit`).
`web/README.md` covers the two browser checks: the explorer walkthrough (`npm run walkthrough`) and the corrections
check (`npm run corrections`: every kind of correction, one made while a rebuild runs among them, then Ask, Search and
Sources), each run against the demo database or the persona.

### 3. Configuration (`api/.env`)

Every API setting is an environment variable with the prefix `IGNEOUS_`; you can put them in `api/.env`
(git-ignored; read wherever a command starts, and an environment variable overrides it). `api/.env.example` lists
every setting with its default and what it means, all commented out: `cp api/.env.example api/.env`, then
uncomment what you change. The ones most setups touch:

```bash
# Which database to use. Omit for the Enron demo DB "igneous". Use a separate DB for your own data (see below).
# IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal

# Sources a hosted model may read (Ask, AI extraction, the checks on each link). Empty, the default, sends
# nothing, and Ask stays off. Comma-separated ids from the Sources page: email (the Enron demo) or gmail,ai_chats,takeout
IGNEOUS_LLM_SOURCES=

# Optional
# IGNEOUS_LLM_ENABLED=false             # turn off every hosted model call
# IGNEOUS_FILESYSTEM_ROOTS=~/Documents/notes,~/Desktop   # "Local files" folders (default: Documents, Desktop, Downloads, iCloud Drive)
# IGNEOUS_WEB_URL=http://localhost:3000 # where Google sign-in sends you back
# IGNEOUS_DATA_DIR=../data              # OAuth client, token encryption key, Enron mailboxes (relative to api/)
# IGNEOUS_MCP_WRITE=true                # let an MCP agent add facts (remember, link), each undone in one click
# IGNEOUS_TIMEZONE=America/Los_Angeles  # the zone your days are in (default: this computer's)
```

**Your days are in your zone.** Messages, AI chats and Takeout's Chat, activity, Chrome history and visits keep one
record per conversation per day: the day in `IGNEOUS_TIMEZONE`, or this computer's zone, with each line's local time. A
conversation from 5 pm to 1 am is one evening, and Ask and the explorer read and show your days. Name your zone if this
computer moves between zones (a laptop that sets its zone where it is). When the zone changes, the next sync of
Messages and AI chats moves their days stored in another zone into the new zone's days, without duplicates, and
importing an export again does the same for its days. An all-day event and a LinkedIn connection's day are dates: the
same day in every zone.

The Bedrock key is not a setting in `api/.env`. Save it once, and every process finds it (the API, the CLI, and the MCP
server its client starts):

```bash
cd api && uv run igneous connect bedrock   # type the key at the hidden prompt; it is kept encrypted in data/
```

or export it in the shell that starts the API and the CLI, which wins over the saved one:

```bash
export AWS_BEARER_TOKEN_BEDROCK=...   # your Bedrock API key
export AWS_REGION=us-east-1           # default if unset
```

Without the key, Ask says the hosted model isn't set up, research is refused with the reason (503), and extraction is
skipped; everything else works. The default chat model is `us.anthropic.claude-sonnet-5-5` (`IGNEOUS_LLM_MODEL`), with
`IGNEOUS_LLM_CHEAP_MODEL` for high-volume yes/no judgments. Embeddings and the reranker run locally (FastEmbed) for
every source, so the first search or pipeline run downloads small model files into `data/models`
(`IGNEOUS_MODEL_CACHE_DIR` moves them). A hosted model reads only the sources in `IGNEOUS_LLM_SOURCES`
([Model calls](#model-calls)); local documents and Apple Notes also need
`IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true` for that, while search indexes them on this computer either way.

### 4. Start the API and the web app

```bash
make api    # terminal 1: cd api && uv run uvicorn igneous.main:app --reload   (API on :8000, docs at /docs)
make web    # terminal 2: cd web && npm install && npm run dev                 (app on :3000)
```

Always run the API with `--reload`; otherwise you test stale code. Both Make targets already do. The web app talks to
`http://localhost:8000` unless `NEXT_PUBLIC_API_URL` is set (`web/.env.example`). `docker compose up` runs the API and
web in containers instead, against the `igneous` database; the API container reads `api/.env` for its other settings.
The stack publishes Postgres, the API and the web app on this computer only (127.0.0.1): no other device on your
network can reach them.

### 5. Open the Sources page and follow it

Open <http://localhost:3000/settings> (**Sources** in the top bar). Every source is one entry, grouped as
**Connected accounts** (Google, GitHub, calendar feeds such as Canvas's), **Exports you upload** (ChatGPT, Claude.ai, LinkedIn, Google Takeout, a
contacts export in vCard, with the upload or path box inline) and **On this computer** (Messages, Contacts, Claude Code
and Codex chats, local files, Apple
Notes). Each entry says what it reads, shows its status and last sync or import, and lists the steps to connect it.
Local files keeps absolute folder paths out of record ids and shows each root by its folder name. A repository
contains its own checkout folder. Sync Local files and then Rebuild to refresh the folder hierarchy; a reader
version change reads unchanged files once so their metadata stays current.
Messages, Contacts and Apple Notes, the scheduled sync, and opening a local file from the reader work on macOS only.
The page shows `GET /sources`, the registry in `api/igneous/sources.py`. That registry also builds each source's
connector, so **Sync now**, `igneous sync` and the scheduled sync read a source the same way, each as the same job: the
page shows a source syncing whichever of them started it, and a second sync of it is refused until the first ends.
Everything is read-only.

Connect or import at least one source, then press **Rebuild** under "Build the graph". Rebuild runs the same pipeline as
`igneous pipeline` (without model extraction): it reads what is new in your sources into people, conversations and
events, chunks and embeds text, then works out which person is you, merges duplicate people, and finds your projects,
life threads and organizations again, publishing them all at once when it finishes. It is safe to press again after
each sync or import; the first run takes a few minutes (embedding is the slow part). Then open **Graph**, **Ask** and
**Search**.

### Demo data (Enron, the synthetic persona) or your own data

Separate databases keep shareable and private data apart:

| Database | Holds | Select with |
|---|---|---|
| `igneous` | The public Enron email corpus. Safe for demos, evaluation and screenshots. | the default; no setting needed |
| `igneous_persona` | The synthetic persona: one invented life in every export format. Safe for demos, evaluation and screenshots. | `IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona` |
| `igneous_personal` | Your real data (Gmail, Calendar, Messages, Contacts, exports). **Never commit, export or demo it.** | `IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal` |

Enron demo (one mailbox, about 3k emails, end to end in a few minutes):

```bash
make enron      # download and extract the mailboxes into data/ (~450 MB, once)
make demo       # make migrate, igneous sync email (the allen-p demo mailbox), igneous pipeline --extract 100
```

`make demo` calls the model for up to 100 messages (`EXTRACT=100`); that needs `AWS_BEARER_TOKEN_BEDROCK` and
`IGNEOUS_LLM_SOURCES=email`, which Ask and the evaluation need too. Run `make demo EXTRACT=0` to skip model calls.
`make baseline` ingests six mailboxes (about 26k emails; embedding takes about 45 minutes on CPU, and search falls
back to lexical for unembedded chunks meanwhile). `make scale` ingests ten (about 120k emails) into a database of
their own, `igneous_scale`, for the scale test (`api/eval/README.md`); its embedding takes hours. The demo's Graph
page opens on Phillip Allen: one mailbox's sent folders name its owner, and the addresses he sent and received his
mail at (k..allen@enron.com, pallen@enron.com) are him too. Six mailboxes are six people's mail, so nobody is "you"
there: search for `jeff.skilling` or `phillip.allen` to start.

Enron is mail only. The synthetic persona has every kind of source, so it shows what mail alone can't: life
threads, the backbone of schools and workplaces, the profile, and evidence across sources. It is Mira Castellanos,
an invented computer science student, from August 2024 to October 2026: a mailbox, a Google Takeout export (chat,
tasks, Meet, Maps, My Activity, Chrome, and her calendar), LinkedIn, ChatGPT and contacts (vCard) exports, and a
documents folder with resumes, notes and a git checkout (`api/igneous/persona`). Generated from a seed on this
computer, with no network or model calls:

```bash
make persona          # generate data/persona, create igneous_persona, import every export, build the graph
make persona CLEAN=1  # the same, replacing an igneous_persona that exists
```

Each export goes through its own source on the Sources page (the "Synthetic persona" entry in the Demo group says
how), never with raw inserts. The persona and other records never share a database: the persona's sync refuses any
database other than `igneous_persona` that already holds records, and a persona database takes no other source's sync
or import and stores no account, from the page, a command or the scheduled sync. The build places the classes under
Lakeshore University and the job's threads under Northwind Robotics, the Heron field trials under the internship, and
leaves the trips with classmates and her side project on their own. Without a model, threads are named by their term
and month ("Lisbon · Jan-Mar 2025"); with `AWS_BEARER_TOKEN_BEDROCK` set and its sources opted in
(`IGNEOUS_LLM_SOURCES=email,fs,takeout,gcal,linkedin,ai_chats,vcard`, `IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true`), a
Rebuild also names them and checks where each was placed. Its gold set (threads, the identities that are one person,
Ask questions) makes it an eval too: `api/eval/README.md`. `docs/final-demo.md` runs on it.

Your own data goes in a separate database. Create it, migrate it, and point the API and CLI at it:

```bash
docker compose exec db createdb -U igneous igneous_personal
cd api
IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal uv run alembic upgrade head
```

Then uncomment `IGNEOUS_DATABASE_URL` in `api/.env` (step 3) and restart the API. The Sources page now shows your own data.

### Command line

Everything on the Sources page has a CLI equivalent (run from `api/`; `uv run igneous --help` lists all commands).
The CLI uses the same `IGNEOUS_DATABASE_URL`, so `igneous sync ...` fills whichever database `api/.env` selects.
A command that syncs, imports or builds runs as the job its button on the Sources page starts (`igneous pipeline`,
`extract` and `resolve` as Rebuild's), so the page shows it, and while one runs, the same job from the page, the
scheduled sync or another command is refused: the command says so and exits with 1.

```bash
cd api
uv run igneous connect google                       # sign in to a Google account (read-only); repeat to add more
uv run igneous connect github < token.txt           # a read-only GitHub token (or type it at the hidden prompt)
uv run igneous connect calendar-feed Canvas         # a calendar's feed link (Canvas: Calendar, Calendar Feed)
uv run igneous disconnect google you@gmail.com      # forget an account's token (also github LOGIN); its items stay
uv run igneous connect bedrock                      # save the model key (encrypted in data/); disconnect bedrock forgets it
uv run igneous sync gmail                           # every connected account; `igneous sync --help` lists the sources
uv run igneous sync fs                              # local files: the IGNEOUS_FILESYSTEM_ROOTS folders
uv run igneous sync fs --path ~/Documents/notes     # just this folder; other folders' files are left alone
uv run igneous sync email                           # Enron demo mailbox allen-p (--mailbox to pick others)
uv run igneous persona generate ../data/persona     # the synthetic persona's exports; make persona does it all
uv run igneous sync persona                         # import them, only into igneous_persona or an empty database

uv run igneous import takeout ~/Downloads/takeout-*.zip     # or --downloads to use ~/Downloads/takeout-*.zip
uv run igneous import linkedin ~/Downloads/Basic_LinkedInDataExport.zip   # a zip or an extracted folder
uv run igneous import ai-export ~/Downloads/chatgpt-export.zip            # ChatGPT or Claude.ai, zip or JSON
uv run igneous import vcard ~/Downloads/contacts.vcf                       # Google Contacts' or Apple's export

uv run igneous pipeline                             # read what is new and rebuild the graph (same as Rebuild)
uv run igneous pipeline --extract 200               # also LLM-extract up to 200 newest messages (costs money)
uv run igneous pipeline --stage resolve             # only some stages (in pipeline order); --help lists them
uv run igneous schedule install                     # macOS: incremental sync every 30 minutes
uv run igneous research "Brief me on Tidepool"      # a cited briefing from the research agent (calls the model)
```

The Google steps (the OAuth client file) are under [Google](#google-gmail-drive-calendar-contacts) below.

`make synthetic-corpus` writes a small, deterministic fixture corpus to `data/synthetic-cross-source/`: five
invented document-style files plus two ICS calendar events that reuse the public Enron demo persona addresses, so
they link to the Enron graph (the synthetic persona above is a separate, whole life with its own people).
It makes no network or model calls and **does not import** the data. The Local files source reads the documents
(`igneous sync fs --path ../data/synthetic-cross-source`), and the Google Takeout import reads the calendar, as it reads
any calendar file given on its own (`igneous import takeout ../data/synthetic-cross-source/calendar.ics`). Every output
is labeled synthetic and excludes real email text, credentials, and personal data.
Re-run it safely to restore the exact fixture, or validate an existing output with:

```bash
cd api && uv run igneous verify-synthetic-corpus ../data/synthetic-cross-source
```

`igneous pipeline` runs redact -> spine -> chunk -> embed -> extract -> self -> resolve -> thread_flags -> introductions
-> topics -> profile -> organizations -> threads -> entities -> backbone -> verify -> corrections
(`api/igneous/pipeline.py`, the same list Rebuild runs, without extract). The order is what each stage reads: redact
applies the current credential rules to items stored under older ones before anything reads them, who you are and
which identities are one person come before everything that counts people, your resume and the organizations your mail
shows you at before the threads placed under them, the threads before the folders, series and group chats that join the
thread they are about (one real thing is one Project), the verifier after every link it checks, and your corrections
last, so they always win. The source stages
(redact through extract) only read what is new; the stages after them recompute what is derived. The topics stage
lowercases and conservatively lemmatizes keys, merges only high-similarity local-embedding duplicates, and adds
`RELATED_TO` after three shared messages; moved `ABOUT` edges keep their original provenance. Extraction, like every
model call, reads only sources listed in `IGNEOUS_LLM_SOURCES`; set it to `email` before `make demo`, then use
`EXTRACT=0` to skip calls or `EXTRACT=500` to process more. Every chunk opens with its record's title (an email's
subject, a file's name, a conversation's name). When the chunk layout changes (`LAYOUT` in
`api/igneous/rag/chunking.py`), each item is chunked again once and only chunks whose text changed are embedded again.
`docker compose up` also runs the api and web in containers.

## Layout

| Path | What |
|---|---|
| `api/igneous/connectors/` | `base.py` connector contract + resumable sync runner, which stores every item's title, text and metadata text with the credentials `redact.py` matches replaced by `[REDACTED:<kind>]` (and `redact_stored`, the pipeline's first step, which brings items stored under an older version of those rules up to date); one module per source (`gmail.py`, `gcal.py`, `drive.py`, `github.py`, `imessage.py`, `ai_chats.py`, `filesystem.py`, `takeout.py`, `linkedin.py`, ...) |
| `api/igneous/graph/` | `spine.py` the graph read from record metadata, recording which records support each node and edge and what each says about it; `names.py` a person's name in the order it is read; `extract.py` model mentions with span provenance; `entities.py`, `threads.py`, `resolve_threads.py`, `profile.py`, `backbone.py` derived projects, life threads and your orgs (your own panel's profile: `GET /graph/you`); `resolve.py` entity resolution; `verify.py` checks every derived link; `corrections.py`, `overrides.py` your corrections as intents, applied last; `facts.py` facts you or an agent add (`POST /facts`, MCP `remember` / `link`); `traversal.py` what the explorer shows; `person_topics.py` what you talk about with someone (`GET /graph/node/{id}/topics`); `invariants.py` `igneous check-graph` |
| `api/igneous/rag/` | `chunking.py`, `embed.py` (local ONNX, 384-d), `search.py` hybrid lexical + exact dense with RRF (equal scores in chunk id order, so every build of the same data ranks alike), `constraints.py` the filters a question states, `rerank.py` optional local cross-encoder, `qa.py` graph-augmented answers with citations |
| `api/igneous/llm.py` | structured model calls and the rule for what a model may read (`allowed_sources`, `visible_nodes`); `providers.py` talks to Bedrock |
| `api/igneous/mcp_server.py` | the MCP tools; `disclosure.py` applies the model rule to what they return; `mcp_client.py` is `igneous mcp install` and `check` |
| `api/igneous/agent/` | the research agent: `research.py` its loop, budget and runs; `tools.py` the MCP tools it reads through and the ledger of what it read; `report.py` the cited briefing |
| `api/igneous/persona/` | the synthetic persona: the cast and its storylines (`school.py`, `work.py`, `trips.py`, `project.py`, `everyday.py`, `routine.py`), the export formats (`formats.py`), loading it into its own database (`load.py`), and its gold set (`gold/`) |
| `api/eval/` | gold questions, ER labels, harnesses, results (see `api/eval/README.md`); `persona_eval.py` scores the persona's gold set; `scale_eval.py` measures a build's size and API latencies |
| `api/igneous/pipeline.py` | the stage list in dependency order and the one runner `igneous pipeline` and Rebuild share; spine and chunk read only the records whose content changed since they read them, so every stage is safe to re-run |
| `api/igneous/main.py` | FastAPI app: search, ask, research, the explorer's `/graph/*` routes, sources, sync and import jobs (the full list at <http://localhost:8000/docs>) |
| `api/migrations/` | the whole schema, as plain SQL migrations (`0001_core_schema.py` onward); app code never creates tables |
| `web/` | Next.js: the 3D explorer (`Graph3D.tsx`, 3d-force-graph) with the inspector and why-view, Ask, Search, and the Sources page |

## Your own Messages (iMessage / SMS)

Use the personal database (see Setup). Reads `~/Library/Messages/chat.db` read-only; each conversation-day becomes one
item. The app that runs the API or CLI (Terminal, iTerm, your editor) needs Full Disk Access (System Settings,
Privacy & Security). Press Sync now on the Messages entry, or run the same sync from the command line (the first sync
reads the last 90 days; `--since-days` changes that):

```bash
cd api && uv run igneous sync imessage && uv run igneous pipeline
```

**Never commit or demo personal data** (proposal CO-5): use the Enron DB for anything shared.

## Adding a stage or connector

- **Connector:** a class whose `sync(cursor)` yields `SourceItem`s, a `Checkpoint` whenever what came before may be
  committed, and a `Tombstone` for each item a change feed reports removed, a `CompletedWindow` for a scope it listed
  completely from a date on (a calendar's first listing), or a final `CompletedScan` (with the scopes it listed) when it
  listed everything (`connectors/base.py`; `run_sync` redacts and stores what it yields).
  Then add its entry to `SOURCES` in `api/igneous/sources.py`, with the `build` that makes it (the CLI, the Sources
  page and the scheduler all use that one) and the steps to set it up; each value it stores in
  `source_items.source` to `source_catalog.py`; and how the spine turns its items into nodes (`graph/spine.py`'s
  `BUILDERS`; a builder that builds nothing is fine). `igneous check-graph` reports a stored value the catalog
  doesn't know.
- **Pipeline stage:** add it to `STAGES` in `api/igneous/pipeline.py`, after every stage whose output it reads, with
  the label the Sources page shows while it runs. A source stage (redact, spine, chunk, embed, extract) reads only what
  is new and commits as it goes: it finds its own work and marks it done at the version it read, in the transaction
  that writes the result, never by a timestamp (a sync can commit records stamped before the last run). See
  `rag/chunking.py`: it reads records whose `chunked_hash` differs from `content_hash` and writes back the hash it read.
  That hash covers the title, text, metadata, date and MIME type, so a date-only sync reaches the graph and search
  on the next Rebuild. Unchanged chunk text keeps its embedding.
  A derived stage runs inside the publishing transaction: it never commits, rolls back or bumps the graph version,
  rebuilds only the rows it owns (its extractor) and writes them through the Writer in `api/igneous/graph/derived.py`
  (which never links a pair you said is wrong and keeps a name you gave a Project), stores paid model results with
  `llm.cache_store` as they arrive, and leaves corrections to the last step. `igneous pipeline --stage NAME` runs it
  alone, then publishes. The spine's edges (`spine`, `contacts`, `github`, `linkedin`) list their records in
  `spine_edge_support`. One rule says what keeps a node (`node_held`, migrations 0012 and 0013): the owner, a record
  that supports it, and, for anything but a message, thread, event, file, folder or place, an edge of yours or an edge
  with a record behind it (its `source_item_id`, its `edge_evidence`, or the spine's support). So set `source_item_id`
  or `edge_evidence` on what your stage writes from a record: when the record is deleted, its edges that no other
  record backs go, and so do the nodes that pointed at it or that only those edges held (a commitment it states, a
  topic only it is about). On a node the spine built, write only props it doesn't own (`SPINE_PROPS` in
  `graph/spine.py`): it recomputes its own from the records that remain.

## Known gaps in the baseline

- Enron has no `In-Reply-To`/`References` headers. Threads are keyed on subject + participants; `REPLIES_TO` comes from
  quoted "Original Message" headers that name exactly one message, else is inferred within the thread. Mail that has
  them (the persona, any other mail archive) is threaded by its reply chain: a reply is in the thread of the message it
  answers or, when that one isn't stored, of the message that began its conversation, and that first message is in
  the thread too. Gmail threads are Gmail's conversations.
- Enron stores one email in several folders with different Message-IDs. Messages dedupe on a content fingerprint
  (`raw_meta.fingerprint`); the message stays while any copy remains.
- In a mailbox, assistants send some of the owner's mail. The owner is whoever sent most of its sent folders, so an
  executive's mailbox that an assistant ran (lay-k, skilling-j) would name the assistant if imported alone.
- The owner's other addresses join them only on what the mail shows (`graph/self_identity.py`): an address that sends
  from their sent folders under their name, one their mail came to under their exact first name and surname, or one
  nothing names but their initial and surname at the domain of an address of theirs. Enron gives recipients' names
  only in X-To, which a mailbox keeps when synced since migration 0016: there, Phillip Allen's pallen@ect.enron.com,
  which his mail came to as "Phillip K Allen", is his. In a mailbox synced before, nothing names it, and at another
  domain the same local part can be someone else's (Enron filed mail for Jennifer Arnold at jarnold@ees.enron.com in
  John Arnold's mailbox), so it stays a person of its own.
- Embeddings are made on this computer (`bge-small-en-v1.5`, 384-d, FastEmbed; `docs/decisions/0001-local-embeddings.md`);
  Bedrock as a second index was dropped (`docs/decisions/0002-bedrock-interop.md`). Each chunk records the model behind its vector: setting
  `IGNEOUS_EMBEDDING_MODEL` to another 384-dimensional model re-embeds every chunk on the next pipeline run, and search
  compares only vectors from the configured model meanwhile; another dimension needs a migration.

## Model calls

Q&A uses Claude Sonnet 5.5 on Amazon Bedrock: save the key with `igneous connect bedrock`, or set
`AWS_BEARER_TOKEN_BEDROCK` (and `AWS_REGION`, `us-east-1` by default).
All model access goes through `api/igneous/providers.py`: local FastEmbed embeddings and a local FastEmbed
cross-encoder reranker, which send nothing anywhere, and Claude on Bedrock for chat (`IGNEOUS_LLM_MODEL`, and
`IGNEOUS_LLM_CHEAP_MODEL` for high-volume checks). The Anthropic SDK retries a failed call `IGNEOUS_HOSTED_RETRIES`
times (2 by default), except the research agent's turns, which take no retry to stay within its time. `IGNEOUS_LLM_ENABLED=false` turns off hosted model calls (search and the graph keep working;
Ask says the hosted model isn't set up, and research is refused with the reason).

**What a model may read.** Only the sources listed in `IGNEOUS_LLM_SOURCES`: the comma-separated ids the Sources
page shows (`gmail,ai_chats`; `takeout` covers every Takeout product but its Gemini chats, calendar and contacts,
which count as `ai_chats`, `gcal` and `vcard` like those sources' own records; `ai_chats` covers every AI chat import).
Every hosted call follows one rule (`api/igneous/llm.py`): a prompt carries text only from records in those sources,
names only of people and things that appear in them, and counts for everything else. Local files and Apple Notes also need
`IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true`. Search and Ask may also send the question itself (never a record) to the
cheap model to pick out who, where and when (below). Empty, the default, means no model call at all; Ask then says to
opt a source in. Results the model gave earlier stay cached and keep counting. The Sources page shows, per source,
whether a model may read it.

**Filters in a question.** Search and Ask read filters out of the question (`api/igneous/rag/constraints.py`):
"from", "to", "with" or "by" a person means messages they sent or received (any of their merged addresses);
"regarding", "involving", "mentioning" or "concerning" a person means records that name them; "in my calendar", "my
texts", "in my email" or "my files" limits the sources (a source word only counts when it says where to look, so
"the events that led to the crisis" limits nothing); and "in May 2001", "since 2000" or "on May 3, 2001" limits the
dates. When the rules find none and a source is opted in, the cheap model reads the question once (cached). Filters a
request sets itself win. Both pages show the filters they applied and mark the ones read from the question. Search
also takes `-word` or `-"a phrase"` to leave matches out.

**How Ask picks its evidence** (`api/igneous/rag/qa.py`). Hybrid search retrieves a pool of
`IGNEOUS_RERANKER_POOL_SIZE` passages (32 by default), graph expansion adds each hit's direct replies and the
messages nearest to it in time in its thread, and the local cross-encoder scores hits and neighbours together and
keeps the best 8. With `IGNEOUS_RERANKER_ENABLED=false`, or when its model files can't load (Q&A logs a warning),
the 8 follow retrieval order but 3 places go to graph neighbours of the top hits, so a reply that answers without
the question's words still reaches the model. An answer cites its evidence (chunk, source item and node ids); when
the model can't answer from it, Ask says so and cites nothing. With hosted calls off or no key saved, `/ask` answers
`reason: model_not_set_up` and how to set it up, as it answers `no_opted_in_sources` when nothing is opted in; a
failed model call is a 502 and a model that can't be used now (unreachable, rate-limited) a 503, each with a message.

To verify providers without credentials, run `cd api && uv run python scripts/provider_smoke.py`. It exercises the
local embedding and reranking models only. Add `--hosted` only with an explicit real `AWS_BEARER_TOKEN_BEDROCK`: it
then sends one paid, schema-constrained request to each hosted model (`IGNEOUS_LLM_MODEL` and
`IGNEOUS_LLM_CHEAP_MODEL`), the way every model call goes, and the research agent's two kinds of turn to
`IGNEOUS_LLM_MODEL` (one that calls a tool, one that gets its result back), so a model that rejects the request fails
there first. The test suite never runs it.

## Research agent

"Brief me on the Tidepool project": the research agent (`api/igneous/agent/`) answers with a cited briefing, who is
involved and the part each plays, what happened when, and what is still open. Ask for one with **Brief me** on a
person's, project's or organization's panel in the explorer, which shows the research live and opens each citation's
record; from the command line (`uv run igneous research "Brief me on the Tidepool project"`); through the API
(`POST /research` with a `question` or a `node_id`, then `GET /research/{id}`); or from an MCP client (`research`). It
calls the hosted model, so it needs the key and an opted-in source. Brief me asks about the node by its name only when
a record the model may read names it; otherwise it says so and sends nothing.

- **How it researches.** The model works in turns. Each turn it calls the MCP server's read tools (`find`,
  `open_node`, `why_connected`, `sources`, `read_item`, `search`, `commitments`, `timeline`, `correspondents`,
  `topics`, `me`), and the conversation only grows (append-only), until it has what it needs. Its budget is 12 turns,
  30 tool calls, 200,000 tokens and 120 seconds, and it stops after two turns in a row that turn up nothing new. The
  clock is checked before each turn and each tool call, and a turn gets the time left (at least 30 seconds) with no
  retry, so the research ends within about two and a half minutes. One more call then writes the briefing from the
  records it read (up to 90 seconds, tried twice), so a run takes five and a half minutes at the very worst and
  usually one or two.
- **Citations.** Every statement cites records the agent saw text of: a search excerpt, a snippet, a record read in
  full. A citation of any other record is removed, and a statement left without one is dropped, so every citation in
  a briefing is valid. `checked` counts what was kept and dropped.
- **What it reads.** Its tools are the MCP tools, so its prompts follow the same rule as every model call: text only
  from the opted-in sources, names only of what those records name. With nothing opted in it doesn't run.
- **Live and cached.** A run's trace is stored as it happens: each turn, each tool call with what it found, and why it
  stopped. `GET /research/{id}` shows it live. The same question on an unchanged graph (the same graph version and
  opted-in sources) is answered from the stored briefing, with no model call. A rebuild or a correction makes the
  next one new.
- **Cut short.** When the model fails partway, declines to go on, or runs a turn past its length, the briefing is still
  written from what was read, and the run is `incomplete`: its `error` says why, and asking again starts over rather
  than answering from it. A failure on the first turn, or of the briefing's call, fails the run.

## MCP server (use the graph from Claude Code, Claude Desktop, Cursor)

Thirteen tools, each calling the readers the explorer and the API use, through a read-only database session
(`research` also keeps its run), and two that add facts, served only with writes on (below):

| Tool | What it returns |
|---|---|
| `me()` | Who you are: where you worked and studied, each role with its own dates (your resume, LinkedIn and corrections), and the explorer's first ring: your organizations, sustained projects and trips, closest people. Start here. |
| `find(name)` | A name to node ids: people (every address and number they use), projects, trips, classes, organizations, group chats, events, places, files |
| `open_node(node_id)` | What a node is made of, as the explorer opens it, what it is part of, and its activity (message counts and dates) |
| `why_connected(a, b)` | Each link between two nodes (its kind, the rule, AI check or person that made it, its reason and records), the conversations and events they share, your corrections to the pair; else the shortest path |
| `timeline(node_id, other_node_id, limit)` | Dated activity, or a pair's relationship history: each link's kind, direction, dates and record id, no record text |
| `commitments(node_id, status, limit)` | Promises the model found in a node's records (`open`, `resolved` or `all`), each with the span it was read from |
| `sources(node_id, limit, offset)` | The records a node is made of, newest first, with item ids and snippets |
| `read_item(item_id, offset, max_chars)` | One record in full, in pages |
| `correspondents(person_node_id, limit)` | Someone's real relationships, closest first (two-way, recency-weighted) |
| `topics(person_node_id, limit)` | What you talk about with someone, lately (the last 90 days) and earlier: topics clustered from your conversations, each with its records, dates, group chats and life thread; named by the model's cached name or its distinctive words |
| `search(query, person_node_id, include_browsing, k)` | Hybrid keyword and semantic passages, with the filters the query states |
| `ask(question)` | A cited answer from the hosted model, or "can't answer" (paid) |
| `research(question)` | A cited briefing on a person, project, organization or question: people and their parts, a timeline, open items, every statement citing records the [research agent](#research-agent) read; `incomplete` says why when the model cut it short (paid, a minute or two) |
| `remember(subject, relation, object, note)` | With writes on: records a fact, such as a person took part in a project (`INVOLVED_IN`), a record or project is part of a project (`PART_OF`), someone worked at or belongs to an organization (`WORKED_AT`, `MEMBER_OF`), or two things are related (`RELATED_TO`). Each side is a node id, or a new project or organization by name |
| `link(a, b, why)` | With writes on: records that two nodes are connected (`RELATED_TO`), and why |

**What leaves through MCP.** A tool's answer goes to the model the client runs, so it follows the rule a hosted model's
prompt follows (`api/igneous/disclosure.py`, [Model calls](#model-calls)): text only from the sources in
`IGNEOUS_LLM_SOURCES`, names only of the people and things those records name, and counts (`withheld`) for the rest.
With nothing opted in, the default, the tools return the graph's structure and counts only. Only `ask` and `research`
call a model: `ask` keeps the model's reading of the question in the model cache, like every model call, and
`research` keeps its run (its trace and its briefing) to answer the same question again on an unchanged graph.

**Writes, off by default.** With `IGNEOUS_MCP_WRITE=true` in `api/.env` (or `igneous mcp install --write` for one
server), the agent can add to your graph what you tell it or what it finds, with `remember` and `link`. Each fact goes
through the same path as one you add in the explorer (`POST /facts`, `api/igneous/graph/facts.py`): it is a correction
like your others, so it holds through every rebuild and applies now (or when the rebuild that is running publishes),
and nothing is ever written to a source. It is tagged with the agent's name as its client gives it when it connects
(Claude Code's: `agent:claude-code`): the explorer shows the link with that origin ("Added by claude-code."), and
**Remove** on it takes it out, with Undo. An agent can state facts only about what it can see (what the opted-in
records name) and about you, never that two people are one, and its answer names things by the rule above. Without
writes on, the two tools don't exist.

Register it with Claude Code, at user scope so every session has it:

```bash
cd api
uv run igneous mcp install                 # the database and opt-ins api/.env names
uv run igneous mcp install --name igneous-enron --database igneous --sources email   # a second one, on the Enron demo
uv run igneous mcp install --write         # one whose agent may add facts (remember, link)
uv run igneous mcp check                   # start it as a client does and call each tool once; --paid also calls
                                           # ask and research
uv run igneous connect bedrock             # for ask and research: save the model key where the server finds it
```

`install` registers this checkout's `api/.venv/bin/igneous mcp` (it starts in about two seconds) and puts no credential
in Claude Code's configuration: the server reads the database password from `api/.env`, and the model key from
`AWS_BEARER_TOKEN_BEDROCK` or what `igneous connect bedrock` saved. For another client (Claude Desktop, Cursor),
register the command `install` prints. Postgres must be running (`make db`). A tool given the id of nothing fails with
a message, and arguments out of range are refused before the database is read. `check` lists the write tools a server
serves and never calls them.

## Google (Gmail, Drive, Calendar, Contacts)

Igneous signs in to Google through an OAuth client in a Google Cloud project of your own. Create it once:

1. In the [Google Cloud console](https://console.cloud.google.com/) create a project.
2. Under **APIs & Services > Library** enable the Gmail API, Google Drive API, Google Calendar API and People API.
3. Under **APIs & Services > OAuth consent screen** choose **External**, give the app a name and your email, and add
   each Google account you will connect as a **test user**. Leave the app in Testing.
4. Under **APIs & Services > Credentials** create an **OAuth client ID** of type **Desktop app** and download its JSON.
5. Save it as `data/google/client_secret.json` (git-ignored). The Sources page says when it finds the file.

Then connect each account: **Connect a Google account** on the Sources page (Google sends the browser back to the API at
`http://localhost:8000/sources/google/callback`, which a Desktop client allows), or `cd api && uv run igneous connect
google` (it listens on a free local port; `--no-browser` prints the URL instead). Igneous asks only for read-only access
to Gmail, Drive, Calendar and Contacts, plus your email address. Click **Continue** past "Google hasn't verified this
app". In Testing mode Google expires the tokens after 7 days: connect again when a sync says the token expired.
Disconnecting an account (under Gmail on the Sources page, or `igneous disconnect google you@gmail.com`) forgets its
token; what it synced stays.

Sync with **Sync now** on each entry, or `uv run igneous sync gmail` (and `gcal`, `gcontacts`, `drive`), then
`uv run igneous pipeline`. Drive lists your files once (an interrupted listing continues where it stopped), then
follows the Changes API. Google Docs and Slides export as text and Sheets as a workbook, every sheet; other files are
downloaded only when they are a readable format of 20 MB or less (`MAX_DOCUMENT_BYTES` in `parsers.py`).

Gmail's first sync reads the last 90 days (`--since-days` sets another window). It skips spam, drafts, Promotions,
Social and Forums; `igneous sync gmail --all-mail` keeps the last three for that account, which remembers the choice
(`--no-all-mail` switches back and removes them). Mail moved to Spam or Trash, or deleted, goes at the next sync.
**Quota:** a Google Cloud project in Testing mode is cut off near 730 Gmail units/min (about 120 messages/min), far
below Google's published 15,000. The connector paces itself to `IGNEOUS_GMAIL_UNITS_PER_MIN` (default 600; raise it in
`api/.env` if your project's quota page allows more), so a large inbox takes a while but won't error out. Resuming
continues mid-page.
