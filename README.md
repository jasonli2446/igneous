# Igneous

Igneous reads your email, calendar, documents, chats and contacts into one knowledge graph on your own computer. Its
nodes are the people you know; the trips, classes, jobs and projects your life is made of; the schools and companies
behind them; and the messages, events and files they come from. Every link cites the records it rests on. You
explore the graph in 3D, search it, ask it questions that are answered with citations, get a cited briefing on a
person or a project, and correct it. A correction holds through every rebuild. Other tools can read the graph too:
Claude Code or any other MCP client through its MCP server, and LightRAG through an export.

It runs on your computer. Postgres with pgvector holds everything, search and embeddings run locally, and every
source is read-only. A hosted model (Claude, on Amazon Bedrock or the Claude API) is optional. It answers Ask, writes research briefings
and sharpens the graph, and it reads only the sources you opt in to it.

You can try it without your own data. Two demo datasets build graphs of their own: the public Enron email corpus,
and a synthetic persona, an invented student's two years across every kind of source.

**Contents:**
[Architecture](#architecture) ·
[Requirements](#requirements) ·
[Quick start: the Enron demo](#quick-start-the-enron-demo) ·
[Quick start: your own data](#quick-start-your-own-data) ·
[Hosted models and privacy](#hosted-models-and-privacy) ·
[Configuration](#configuration) ·
[Command line](#command-line) ·
[MCP server](#mcp-server) ·
[LightRAG export](#lightrag-export) ·
[Evaluation](#evaluation) ·
[Troubleshooting](#troubleshooting) ·
[Known limits](#known-limits) ·
[Layout](#layout) ·
[Contributing](#contributing)

## Architecture

```text
your sources ──▶ connectors ──▶ records ──▶ pipeline ──▶ graph: nodes, links and the records each cites
 (read-only)     (redacting)   (Postgres)       │          search index: chunks and their vectors
                                                │                          │
            hosted model, optional ◀────────────┘                          ▼
            (opted-in sources only)          API ──▶ web app: Graph, Ask, Search, Sources
                                              ├───▶ CLI
                                              └───▶ MCP server and LightRAG export
```

### Storage

One Postgres database holds everything. Its tables come only from the migrations in `api/migrations/versions/`.

| Tables | What they hold |
|---|---|
| `source_items` | Every record a source gave: its title, text, metadata, date and content hash, with credentials redacted |
| `sync_state`, `oauth_tokens` | Each connector's cursor per account, so a sync continues where it stopped; account tokens, encrypted |
| `chunks` | Each record's text in pieces, each with its 384-dimensional vector and the model that made it |
| `nodes`, `edges` | The graph: people, projects, organizations, threads, messages, events, files, places and topics, and the typed links between them, each with the stage that made it, its dates and its record |
| `spine_node_support`, `spine_edge_support`, `spine_quotes`, `spine_gc_nodes`, `spine_gc_edges` | Which records support each node and link the spine built, so that a deleted record takes away only what it gave |
| `edge_evidence` | The records each derived link cites |
| `canonical` | Which identities (addresses, numbers, profiles) are one person |
| `thread_registry`, `organization_keys` | Stable keys for life threads and organizations, so each keeps its identity (and your corrections to it) through rebuilds |
| `overrides`, `edge_verdicts`, `edges_dropped` | Your corrections and facts, as intents applied on every rebuild; the verifier's verdicts and yours; the links it dropped |
| `jobs`, `pipeline_changes`, `graph_version` | Syncs, imports and builds with their progress; source changes a build hasn't covered yet; the published graph's version |
| `llm_cache`, `research` | Every model result, so a rebuild never pays for one twice; research runs with their traces and briefings |

### Connectors and redaction

A connector reads one source, read-only, and yields its records. The sync runner (`api/igneous/connectors/base.py`)
stores what is new or changed, by content hash. It commits a checkpoint as it goes, so a sync that stops continues
where it stopped. Before anything is stored, credentials in a record's title, text and metadata are replaced with
`[REDACTED:<kind>]`: tokens, API keys, private keys, connection strings, and passwords written out in text
(`connectors/redact.py`). The first pipeline stage applies the current rules to records stored under older ones. A
record its source no longer has is removed, along with whatever only that record supported.

Each source is one entry in `api/igneous/sources.py`, which says what it reads and how to connect it, and builds its
connector. The Sources page, `igneous sync` and the scheduled sync all read a source through that entry.

### The pipeline

`igneous pipeline` and the Sources page's **Rebuild** run these stages in order (`STAGES` in
`api/igneous/pipeline.py`). Rebuild leaves out extract.

The five source stages read only what is new and commit as they go. Spine and chunk keep a marker per record (the
content hash they last read), so a record is read again only when it changes. The derived stages recompute what they
own (their own rows) and publish together in one transaction: readers see the previous graph until the new one is
complete, and a build killed partway leaves nothing half-written.

Every link cites at least one record it rests on: its own record, an evidence row (`edge_evidence`), or the records
the spine read it from (`spine_edge_support`). A link inferred from several records cites them; two identities joined
as one person cite the record that names each and the messages each exchanged with the correspondents they share. The
one exception is a link you or an agent add, which rests on your word. `igneous check-graph` reports any other link that
cites none.

| Stage | What it does |
|---|---|
| redact | Removes credentials from records stored under older rules |
| spine | Reads records into people, conversations, messages, events, files and places, and replies into the messages they name, noting which records support each |
| chunk | Splits text into searchable pieces, each opening with its record's title |
| embed | Embeds each piece on this computer (`BAAI/bge-small-en-v1.5`, 384 dimensions) |
| extract | Only with `--extract N`: reads the N newest conversations (never marketing or notifications) with the model for the people, topics, promises and decisions in them, each with the span it was read from; a new version of its prompt reads them again, and what it finds in a message replaces what it found there before |
| self | Works out which person is you, citing the records that show each of your addresses is yours |
| resolve | Merges the identities that are one person (it runs only when a source changed), citing the records each match rests on |
| thread_flags | Finds your group conversations |
| replies | Infers which earlier message a "Re:" that names none answers, within its conversation |
| introductions | Finds who introduced whom |
| topics | Merges duplicate topics |
| profile | Reads your resume and LinkedIn: where you worked and studied, and when |
| organizations | Finds where people work: one organization per company, holding its email domains |
| threads | Finds your trips, classes, jobs and projects in bursts of activity |
| entities | Folds the folders, group chats and event series you return to into the thread they are about |
| backbone | Places threads under your schools and workplaces |
| verify | Checks each derived link against its records: direct evidence settles a link, and the model judges the rest |
| corrections | Applies your corrections, last, so they always win |

### Retrieval

- **Search** fuses lexical search (Postgres full text) with exact dense search (every vector the filters let through),
  using reciprocal rank fusion. Equal scores go in chunk id order, so every build of the same records ranks alike.
- **Filters** read from a question ("from Jeff Skilling", "in my calendar", "in May 2001") narrow both Search and Ask.
- **Ask** retrieves a pool of passages and adds each hit's neighbours in the graph: its replies, and the messages
  nearest it in its thread. A local cross-encoder keeps the best 8, and the model answers from them with citations,
  or says it can't answer.
- **Research** is an agent: the model reads the graph through the MCP server's tools, then writes a cited briefing.

### The model boundary

Every hosted model call goes through `api/igneous/llm.py`. A prompt carries:

- text only from records in the sources opted in to it (`IGNEOUS_LLM_SOURCES`);
- names only of the people and things those records name;
- counts for everything else.

An MCP tool's answer reaches the client's model, so it follows the same rule (`api/igneous/disclosure.py`). Every
model result is cached, so a rebuild of unchanged data asks nothing again. [Hosted models and
privacy](#hosted-models-and-privacy) covers what this means in practice.

### Interfaces

- **The web app** (`web/`): **Graph**, the 3D explorer, with each node's panel, why two things are linked, Brief me
  and every correction; **Ask**; **Search**; and **Sources**, where you connect, sync, import and Rebuild.
- **The API** (`api/igneous/main.py`): <http://localhost:8000/docs> lists every route by group. It answers only this
  computer and the web app's origin (`access.py`).
- **The CLI** (`igneous`): everything the Sources page does, plus search, research, checks and exports.
- **The MCP server** (`igneous mcp`): the graph as tools for Claude Code, Claude Desktop, Cursor or any MCP client.
- **The LightRAG export** (`igneous export lightrag FILE`): the graph's facts and the records each cites, as
  LightRAG's custom knowledge graph ([LightRAG export](#lightrag-export); `api/eval/README.md` measures it).

## Requirements

- **Postgres 16 with pgvector.** `make db` runs it in Docker (`pgvector/pgvector:pg16`, as CI does). Your own
  Postgres works too: version 16, as tested, or later, with the `vector` and `pg_trgm` extensions installed. The
  migrations create both extensions; `vector` needs a superuser to create, so the steps below make the `igneous` role
  one. The tests also create and drop databases of their own.
- **[uv](https://docs.astral.sh/uv/)**: it installs the API's dependencies and Python 3.12, the version
  `api/.python-version` names (CI and the API image run it; 3.12 or later works).
- **Node 22** and npm, for the web app (CI and the web image run 22; Next.js 16 needs at least 20.9).
- **macOS or Linux.** Everything runs on both, except the sources that read this Mac's apps: Messages, Contacts and
  Apple Notes. The scheduled sync and opening a local file from the record reader are also macOS only.
- **Optional:** an Amazon Bedrock API key or a Claude API key, for Ask, research and the model's judgments in a build
  ([Hosted models and privacy](#hosted-models-and-privacy)). Everything else works without it.

## Quick start: the Enron demo

This needs no keys and no accounts.

**1. Postgres.** With Docker:

```bash
git clone https://github.com/jasonli2446/igneous.git && cd igneous
make db    # Postgres 16 with pgvector on localhost:5432; user, password and database: igneous
```

Without Docker, on Ubuntu or Debian (`postgresql-16-pgvector` is in Ubuntu 24.04's universe repository):

```bash
sudo apt-get install -y postgresql-16 postgresql-16-pgvector
sudo -u postgres psql -c "CREATE ROLE igneous LOGIN SUPERUSER PASSWORD 'igneous'"
sudo -u postgres createdb -O igneous igneous
```

Without Docker, on macOS with Homebrew. Homebrew builds pgvector for Postgres 18 and later, which these steps
haven't been tested on:

```bash
brew install postgresql@18 pgvector
brew services start postgresql@18
export PATH="$(brew --prefix postgresql@18)/bin:$PATH"   # postgresql@18 isn't linked into your PATH
psql -d postgres -c "CREATE ROLE igneous LOGIN SUPERUSER PASSWORD 'igneous'"
createdb -O igneous igneous
```

**2. Build the demo graph** from one Enron mailbox (allen-p, 3,034 emails):

```bash
make enron            # download the corpus into data/ (about 450 MB, once) and extract the mailboxes used here
make demo EXTRACT=0   # migrate the database, sync the mailbox, run the pipeline
```

On a 4-core machine `make demo EXTRACT=0` took 107 seconds: 1,622 chunks embedded, and a graph of 3,938 nodes and
7,387 links. The first run also downloads the embedding and reranking models (152 MB) into `data/models`.

**3. Start the API and the web app**, each in its own terminal:

```bash
make api    # the API on http://localhost:8000, with --reload
make web    # npm install, then the web app on http://localhost:3000
```

Or run both in containers with `docker compose up`. That stack serves the `igneous` database and reads `api/.env`
for its other settings. Every port it publishes is on 127.0.0.1, so no other device on your network can reach it.

**What you'll see** at <http://localhost:3000>:

- **Graph** opens on Phillip Allen. The mailbox's sent folders name its owner, so he is "you" in this graph, and the
  addresses he sent and received mail at (k..allen@enron.com, pallen@enron.com) are one person. Click a node for its
  panel: what it connects to, its records, and what you talk about with someone. **Why?** on a link shows the
  records behind it.
- **Search** finds passages by words and by meaning, and reads filters from the query ("from John Arnold in 2001").
- **Ask** answers only with a hosted model. Without one, it says what to set up.
- **Sources** shows the demo mailbox's records and the last build.

`make baseline` builds six mailboxes (26,259 emails; embedding takes about 45 minutes on CPU, and search falls back to
lexical for chunks not embedded yet). `make scale` builds ten (120,139 emails) into a database of their own for the
scale test. Both are described in `api/eval/README.md`. Six mailboxes are six people's mail, so nobody is "you" in
those graphs: search for `jeff.skilling` or `phillip.allen` to start.

## Quick start: your own data

**1. A database of its own.** Your own data never goes in the demo database:

```bash
docker compose exec db createdb -U igneous igneous_personal   # without Docker: createdb -h localhost -U igneous igneous_personal
cd api && IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal uv run alembic upgrade head
```

Then select it in `api/.env` ([Configuration](#configuration)), and restart the API:

```bash
IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal
```

| Database | Holds | Share it? |
|---|---|---|
| `igneous` | The public Enron corpus | Yes: demos, evaluation, screenshots |
| `igneous_persona` | The synthetic persona | Yes: demos, evaluation, screenshots |
| `igneous_personal` | Your real data | **Never**: don't commit, export or demo it |

**2. Open the Sources page** (<http://localhost:3000/settings>) and follow it. Each source is one entry. It says what
it reads, lists the steps to connect it, and shows its status and last sync or import. The entries are grouped:

- **Connected accounts:** Google (Gmail, Calendar, Contacts, Drive), GitHub, and calendar feeds such as Canvas's.
- **Exports you upload:** ChatGPT, Claude.ai, LinkedIn, Google Takeout, and a contacts export in vCard. Each has its
  upload or path box inline.
- **On this computer:** Messages, Contacts, Claude Code and Codex chats, Local files and Apple Notes.

Connect or import at least one source, then press **Rebuild** under "Build the graph". It reads what is new into
people, conversations and events, chunks and embeds the text, then works out who you are, merges duplicate people,
finds your projects, threads and organizations, and publishes them all at once. Press it again after each sync or
import. The first build of a large mailbox takes a while, mostly embedding.

**3. Google** needs an OAuth client of your own, once. Google calls it the Google Auth platform:

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project. Under **APIs & Services >
   Library**, enable the Gmail API, Google Drive API, Google Calendar API and People API.
2. Open **Google Auth platform > Branding** and click **Get started**. Give the app a name and your email, choose
   **External** as its audience, and create it. Leave it in **Testing**.
3. Under **Audience > Test users**, add each Google account you will connect.
4. Under **Clients**, click **Create client**, choose **Desktop app**, and create it. Choose **Download JSON** in the
   dialog that shows the new client: Google may not show its secret again.
5. Save the file as `data/google/client_secret.json` (git-ignored). The Sources page says when it finds the file.

Then connect each account: **Connect a Google account** on the Sources page, or `cd api && uv run igneous connect
google`. The Sources page's sign-in sends the browser back to the API at
`http://localhost:8000/sources/google/callback`; the CLI listens on a free local port, and `--no-browser` prints the
URL instead of opening it. Igneous asks only for read-only access to Gmail, Drive, Calendar and Contacts, plus your
email address (`SCOPES` in `connectors/google_auth.py`). Click **Continue** past "Google hasn't verified this app".

In Testing mode, Google expires the tokens after 7 days: connect the account again when a sync says its token
expired. Disconnecting an account (on the Sources page, or `igneous disconnect google you@gmail.com`) forgets its
token; what it synced stays.

- **Gmail's** first sync reads the last 90 days (`--since-days` sets another window). It skips spam, drafts,
  Promotions, Social and Forums; `igneous sync gmail --all-mail` keeps the last three for that account. Mail moved to
  Spam or Trash, or deleted, goes at the next sync. A Google Cloud project in Testing mode is cut off near 730 Gmail
  quota units a minute (about 120 messages), far below Google's published 15,000. The connector paces itself to
  `IGNEOUS_GMAIL_UNITS_PER_MIN` (600 by default), so a large inbox takes a while but won't fail.
- **Drive** lists your files once, continuing an interrupted listing where it stopped, then follows Google's change
  feed. Docs and Slides export as text and Sheets as a workbook, every sheet. Other files are downloaded only when they
  are a readable format of 20 MB or less. Who owns, edits or shared each file with you is kept too.

**4. Messages, Contacts and Notes (macOS).** These read this Mac's own databases, read-only. The app that runs the API
or the CLI (Terminal, iTerm, your editor) needs Full Disk Access: System Settings, Privacy & Security. Messages keeps
one record per conversation per day; its first sync reads the last 90 days. `igneous schedule install` syncs
everything you set up and rebuilds every 30 minutes.

**The synthetic persona** shows what mail alone can't: life threads, the backbone of schools and workplaces, the
profile, and evidence across sources. Mira Castellanos is an invented computer science student, at university from
2022 to her graduation in May 2026 and then a software engineer; her records cover August 2024 to October 2026. She
has a mailbox, Google Takeout (chat, tasks, Meet, Maps, My Activity, Chrome, Calendar), LinkedIn, ChatGPT and contacts
exports, and a documents folder with resumes, notes and a git checkout (`api/igneous/persona`).
It is generated on this computer from a seed, with no network or model calls, and imported through the real
importers into a database of its own:

```bash
make persona          # generate data/persona, create igneous_persona, import every export, build the graph (88 s on 4 cores)
make persona CLEAN=1  # the same, replacing an igneous_persona that exists
```

Point the API at it with `IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona`.
The persona database takes no other source and stores no account. The build places her classes under Lakeshore
University, her job's threads under Northwind Robotics and the Heron field trials under her internship, and leaves
her trips and her side project on their own. Without a model, a thread is named by its term and the months it is
shown with, each year where its months are ("Lisbon · Jan-Mar 2025", "Northwind · Nov 2024-Feb 2025"); a class's
months are its term. With a key and the persona's sources opted in
(`IGNEOUS_LLM_SOURCES=email,fs,takeout,gcal,linkedin,ai_chats,vcard`, `IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true`), a
build also names them and checks each placement. It reads her resumes too: the projects she did for a class are
parts of that class, and the library job on her 2024 resume is an organization inside the school. Its gold set makes it an evaluation too (`api/eval/README.md`), and
`docs/final-demo.md` is the demo that runs on it.

## Hosted models and privacy

### What needs a key

| | Without a key | With a key and an opted-in source |
|---|---|---|
| Graph, Search, Sources, corrections, the MCP server's read tools | Work | Work |
| Ask | Says what to set up | A cited answer: one call to the main model, and at most one cheap call to read filters from the question |
| Research (Brief me) | Refused, with the reason | A cited briefing: up to 12 turns, then one call that writes it |
| A build (Rebuild, `igneous pipeline`) | Rules only; threads keep their term-and-month names | The model also checks derived links, names threads and organizations, and reads your resume |
| `igneous pipeline --extract N` | Skipped | One call per message, for the N newest conversations |
| A node's summary, topic names | Written from the graph's facts and a topic's distinctive words | Written by the cheap model, cached |

How many calls a build makes depends on the data, and every answer is cached: a rebuild of unchanged data makes none.
On a first build with every source opted in, the persona made 103: 77 batches of link checks, 13 judgments of its
threads, 8 asking whether a name several threads share is an organization over them, 2 batches of thread pairs, 1
batch of its folders and series, and 2 reading the resume. The Enron demo made 7: 6 batches of link checks (2 of them
asking whether two identities are one person) and 1 naming an organization, plus one per message `--extract` reads.
These were counted with a stand-in for the model that answers as a careful reader of the persona would. A real model's
"unsure" verdicts on the links the cheap model checks are asked once more of the main model, which adds a few calls.
Of the persona's 103, the 18 that judge threads, screen folders, read the resume and check whether two identities are
one person (2 of the batches of link checks) go to the main model and the rest to the cheap one: with four calls at a
time, if each took 1.5 s on the cheap model and 5 s on the main one, its first build would wait about 70 s for the
model; one at a time, about 220 s.

### The key

Save a model key once, and every process finds it: the API, the CLI, and the MCP server its client starts. Either an
Amazon Bedrock key or a Claude API key (from the Claude Console) works; both reach the same models.

```bash
cd api && uv run igneous connect bedrock      # a Bedrock key, typed at the hidden prompt
cd api && uv run igneous connect claude-api   # or a Claude API key
```

The key is stored encrypted in `data/secrets/`, under the key in `data/google/token.key`, which also encrypts
account tokens in the database. `igneous disconnect bedrock` (or `claude-api`) forgets it. A key exported in the shell
wins over the saved one, and a Bedrock key wins over a Claude API key:

```bash
export AWS_BEARER_TOKEN_BEDROCK=...   # a Bedrock API key
export AWS_REGION=us-east-1           # Bedrock's region; the default when unset
export ANTHROPIC_API_KEY=...          # or a Claude API key
```

The main model is `IGNEOUS_LLM_MODEL` (`us.anthropic.claude-sonnet-5-5`, `claude-sonnet-5-5` on the Claude API), for Ask, research, extraction and the
nuanced judgments. `IGNEOUS_LLM_CHEAP_MODEL` handles the high-volume ones. A build makes up to `IGNEOUS_LLM_WORKERS`
calls at once (4); lower it if the service answers that it is getting too many requests. The Anthropic SDK retries a failed
call `IGNEOUS_HOSTED_RETRIES` times (2), except the research agent's turns, which stay within its time.
`IGNEOUS_LLM_ENABLED=false` turns off every hosted call.

To check the providers, run `cd api && uv run python scripts/provider_smoke.py`. Without flags it exercises the local
embedding and reranking models only. With `--hosted` and a real key, it sends one paid request to each hosted model,
plus the research agent's two kinds of turn, so a model that rejects the request fails there first.

### What a model may read

Only the sources listed in `IGNEOUS_LLM_SOURCES`, by the ids the Sources page shows (`gmail,ai_chats`). It is empty
by default, which means no model call at all; Ask then says to opt a source in (`reason: no_opted_in_sources`).

- `takeout` covers every Takeout product except its Gemini chats, calendar and contacts. Those count as `ai_chats`,
  `gcal` and `vcard`, like those sources' own records.
- `ai_chats` covers every AI chat import.
- A person's address, phone number or profile goes into a prompt only when an opted-in record carries it. Otherwise
  the prompt says only what kind it is: a phone number, or an address at a domain the opted-in records show.
- Local files and Apple Notes also need `IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true`; search indexes them on this
  computer either way.
- Search and Ask may send the question itself (never a record) to the cheap model, to read who, where and when from
  it.
- Results the model gave earlier stay cached and keep counting.
- The Sources page shows, per source, whether a model may read it.

### What leaves this computer

| What | Where to | When |
|---|---|---|
| Prompts: text from the opted-in sources only, names only of what those records name, an address or number only when they carry it, counts for the rest | Amazon Bedrock, or the Claude API with a Claude API key | Ask, research, `--extract`, a build's judgments, the LightRAG demo's questions (`api/eval/lightrag_demo.py`), and the eval's model-made labels and grades (`api/eval/make_gold.py`, `er_labels.py`'s draft and review, `grade_ab.py`, only with every source of the database opted in), with a key and an opted-in source |
| MCP tool answers, under the same rule | The model your MCP client runs | When an agent calls a tool |
| Read-only requests, with your token | Google, GitHub, and a calendar feed's host | When you sync that source |
| Downloads | Hugging Face (the embedding and reranking models, once); Carnegie Mellon (the Enron corpus, `make enron`); the npm registry (Next.js checking for a newer version of itself) | Once, or when the web app starts |

Nothing else leaves. The web app's scripts turn off Next.js's usage telemetry (`NEXT_TELEMETRY_DISABLED`). The
reason for this boundary: the graph holds your whole life, and a hosted model is the only part that can't run here.
So it reads only what you choose. An MCP client's model is another hosted model, so the same rule applies to it.

### How Ask picks its evidence

Hybrid search retrieves a pool of `IGNEOUS_RERANKER_POOL_SIZE` passages (16). Graph expansion then adds neighbours
of each hit: its direct replies, the messages nearest it in its thread, and the mail its sender and recipients sent
each other within 14 days. The local cross-encoder scores hits and neighbours together and keeps the best 8.

With `IGNEOUS_RERANKER_ENABLED=false`, or when its model can't load (Ask logs a warning), the 8 follow retrieval
order, but 3 places go to graph neighbours of the top hits. That way a reply that answers without the question's
words still reaches the model.

An answer cites its evidence (chunk, record and node ids). When the model can't answer from it, Ask says so and cites
nothing. Without a key, or with hosted calls off, `/ask` answers `reason: model_not_set_up` and how to set it up. A
failed model call is a 502, and a model that can't be used right now (unreachable, rate-limited) is a 503, each with
a message.

### Filters in a question

Search and Ask read filters out of the question (`api/igneous/rag/constraints.py`):

- "from", "to", "with" or "by" a person means messages they sent or received, from any of their merged addresses.
- "regarding", "involving", "mentioning" or "concerning" a person means records that name them.
- "in my calendar", "my texts", "in my email" or "my files" limits the sources. A source word counts only when it
  says where to look, so "the events that led to the crisis" limits nothing.
- "in May 2001", "since 2000" or "on May 3, 2001" limits the dates.

When the rules find nothing and a source is opted in, the cheap model reads the question once (cached). Filters a
request sets itself win. Both pages show the filters they applied and mark the ones read from the question. Search
also takes `-word` or `-"a phrase"` to leave matches out.

### Research agent

"Brief me on the Tidepool project": the research agent (`api/igneous/agent/`) answers with a cited briefing. It says
who is involved and the part each plays, what happened when, and what is still open. There are four ways to ask:

- **Brief me** on a person's, project's or organization's panel, which shows the research live and opens each
  citation's record;
- `uv run igneous research "Brief me on the Tidepool project"`;
- `POST /research` with a `question` or a `node_id`, then `GET /research/{id}`;
- `research` from an MCP client.

Brief me asks about a node by its name only when a record the model may read names it; otherwise it says so and sends
nothing.

- **How it researches.** The model works in turns. Each turn it calls the MCP server's read tools (`find`,
  `open_node`, `why_connected`, `sources`, `read_item`, `search`, `commitments`, `timeline`, `correspondents`,
  `topics`, `me`), until it has what it needs.
  - It reads the subject through: a node's records a page of 50 at a time back to its first, or, with no node for it,
    searches until nothing new turns up. Before it calls a request or a promise open, it looks for the answer among
    the exchanges with the person it involves.
  - Its budget is 12 turns, 30 tool calls, 200,000 tokens and 120 seconds.
  - It stops after two turns in a row that turn up nothing new.
  - The clock is checked before each turn and each tool call. A turn gets the time left (at least 30 seconds) and no
    retry, so the research ends within about two and a half minutes.
  - One more call then writes the briefing (up to 90 seconds, tried twice). A run takes five and a half minutes at
    the very worst, and usually one or two.
- **Citations.** Every statement cites records the agent saw the text of: a search excerpt, a snippet, or a record
  read in full. A citation of any other record is removed, and a statement left without one is dropped. `checked`
  counts what was kept and what was dropped. The writer sees who each record is from and whom "you" means (your name,
  where an opted-in record gives it), so a reply is credited to whoever wrote it.
- **Live and cached.** A run's trace is stored as it happens. The same question on an unchanged graph (the same graph
  version and opted-in sources) is answered from the stored briefing, with no model call.
- **Cut short.** When the model fails partway, declines to go on, or runs a turn past its time, the briefing is still
  written from what was read. The run is then `incomplete`, and its `error` says why. A failure on the first turn, or
  of the call that writes the briefing, fails the run.

## Configuration

Every API setting is an environment variable named `IGNEOUS_<NAME>`. You can put them in `api/.env`, which is
git-ignored and read wherever a command starts; an environment variable overrides it. `api/.env.example` lists every
setting with its default and what it does, all commented out: `cp api/.env.example api/.env`, then uncomment what you
change. The ones most setups touch:

| Setting | What it does |
|---|---|
| `IGNEOUS_DATABASE_URL` | The database; omit it for the Enron demo's `igneous` |
| `IGNEOUS_LLM_SOURCES` | The sources a hosted model may read; empty sends nothing |
| `IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED` | Local files and Apple Notes may also reach a model when listed above |
| `IGNEOUS_LLM_ENABLED` | `false` turns off every hosted model call |
| `IGNEOUS_FILESYSTEM_ROOTS` | Local files' folders; by default Documents, Desktop, Downloads and iCloud Drive |
| `IGNEOUS_TIMEZONE` | The zone your days are in; by default this computer's |
| `IGNEOUS_WEB_URL` | Where the web app runs: the only site whose pages may call the API, and where Google sign-in returns |
| `IGNEOUS_MCP_WRITE` | Lets an MCP agent add facts (`remember`, `link`), each undone in one click |
| `IGNEOUS_DATA_DIR` | The data folder: the OAuth client, the encryption key, the saved model key, the Enron mailboxes, the persona and the local models |

**Your days are in your zone.** Messages, AI chats, and Takeout's Chat, activity, Chrome history and visits keep one
record per conversation per day: the day in `IGNEOUS_TIMEZONE`, or in this computer's zone, with each line's local
time. A conversation from 5 pm to 1 am is one evening. Name your zone if this computer moves between zones. When the
zone changes, the next sync of Messages and AI chats moves their days into the new zone's, without duplicates, and
importing an export again does the same. An all-day event and a LinkedIn connection's day are dates: the same day in
every zone.

The web app talks to `http://localhost:8000` unless `NEXT_PUBLIC_API_URL` says otherwise (`web/.env.example`).

## Command line

Everything on the Sources page has a CLI equivalent. Run it from `api/`; `uv run igneous --help` lists every command,
and `uv run igneous COMMAND --help` explains one. The CLI uses the same `IGNEOUS_DATABASE_URL`, so a sync fills
whichever database `api/.env` selects.

A command that syncs, imports or builds runs as the same job its button on the Sources page starts, so the page shows
it. While one runs, the same job from the page, the scheduled sync or another command is refused: the command says so
and exits with 1.

```bash
cd api
uv run igneous connect google                       # sign in to a Google account (read-only); repeat to add more
uv run igneous connect github < token.txt           # a read-only GitHub token (or type it at the hidden prompt)
uv run igneous connect calendar-feed Canvas         # a calendar's feed link (in Canvas: Calendar, Calendar Feed)
uv run igneous connect bedrock                      # save the model key, encrypted (or claude-api)
uv run igneous disconnect google you@gmail.com      # forget an account's token (also github LOGIN, calendar-feed NAME, bedrock, claude-api)

uv run igneous sync gmail                           # every connected account; `igneous sync --help` lists the sources
uv run igneous sync fs --path ~/Documents/notes     # local files: just this folder (without --path, every root)
uv run igneous sync email                           # the Enron demo mailbox allen-p (--mailbox picks others)

uv run igneous import takeout ~/Downloads/takeout-*.zip                   # or --downloads for ~/Downloads/takeout-*.zip
uv run igneous import linkedin ~/Downloads/Basic_LinkedInDataExport.zip   # a zip or an extracted folder
uv run igneous import ai-export ~/Downloads/chatgpt-export.zip            # ChatGPT or Claude.ai, zip or JSON
uv run igneous import vcard ~/Downloads/contacts.vcf                      # Google Contacts' or Apple's export

uv run igneous pipeline                             # read what is new and rebuild the graph (as Rebuild does)
uv run igneous pipeline --extract 200               # also read the 200 newest conversations with the model (paid)
uv run igneous pipeline --stage resolve             # only some stages, in pipeline order; --help lists them
uv run igneous check-graph                          # check the graph's invariants, changing nothing
uv run igneous schedule install                     # macOS: sync and rebuild every 30 minutes

uv run igneous search "from John Arnold in 2001"   # as the Search page does, with the filters it reads
uv run igneous research "Brief me on Tidepool"      # a cited briefing from the research agent (paid)
uv run igneous export lightrag ../data/kg.json     # the graph and its evidence for LightRAG, from the opted-in sources

uv run igneous persona generate ../data/persona     # the synthetic persona's exports (make persona does it all)
uv run igneous sync persona                         # import them: only into igneous_persona or an empty database
```

`make synthetic-corpus` writes a small, deterministic fixture to `data/synthetic-cross-source/`. It holds five
invented documents and two calendar events, reusing the Enron demo's addresses so that they link to its graph (the
persona is a separate, whole life). It makes no network or model calls and imports nothing. Local files reads the
documents (`igneous sync fs --path ../data/synthetic-cross-source`), and the Takeout import reads the calendar file
(`igneous import takeout ../data/synthetic-cross-source/calendar.ics`).
`igneous verify-synthetic-corpus ../data/synthetic-cross-source` checks an existing copy.

## MCP server

The MCP server gives an agent the graph as tools: thirteen that read it, and two that add facts, served only with
writes on. Each read tool calls the same readers the explorer and the API use, through a read-only database session.
The exception is `research`, which also keeps its run.

| Tool | What it returns |
|---|---|
| `me()` | Who you are: where you worked and studied, each role with its dates as stated ("2022", "2025-01": your resume, LinkedIn and corrections), and the explorer's first ring, weighted by how much each is your life now: the organizations you're part of now, sustained projects and trips, closest people. Start here. |
| `find(name)` | A name to node ids: people (every address and number they use, each other one listed with what joined it and the records it rests on), projects, trips, classes, organizations, conversations, events, places, files. Each says what it is in a line: how many messages a person shares with you, what a conversation is (an email thread, a group chat, a chat, an AI chat, a code discussion) and how many take part. A person's `detail` tells them apart from a namesake: where they work or study, when the records shared with the client name it, else the kind of identity they are (a LinkedIn profile, a phone number); never their address's domain |
| `open_node(node_id)` | What a node is made of, as the explorer opens it; apart from that, the neighbours it adds for context when it has few things of its own (`nearby`); what it is part of; and its activity (message counts and dates). A thread that is an organization's own records (how you were hired there) says it stands for the organization, which names it as its own |
| `why_connected(a, b)` | Each link between two nodes (its kind; what it says where its kind alone would say it wrong, such as a degree "studied at" a school, and who introduced two people; the rule, AI check or person that made it; who checked it: its own records, the AI checker or you; its reason and records), every message they share and how many conversations hold them, the busiest of those and the events they share, your corrections to the pair; else the shortest path. For two identities of one person, the identity links that make them one, each with its records |
| `timeline(node_id, other_node_id, limit)` | Dated activity, one entry per record and counterpart with every link between them (a chat day you wrote in and read is one entry), or a pair's history: the links between the two and the records both are on (a mail one sent the other, a chat day both were in). Kinds, directions, dates as written (a date-only record's day, a role's "2025-01"), record ids and who made an introduction; no record text |
| `commitments(node_id, status, limit)` | Promises the model found in a node's records (`open`, `resolved` or `all`), each with the span it was read from |
| `sources(node_id, limit, offset)` | The records a node is made of, newest first, with item ids, who each is from (an email's sender, an event's organizer, as its header says) and snippets |
| `read_item(item_id, offset, max_chars)` | One record in full, in pages |
| `correspondents(person_node_id, limit)` | Someone's real relationships, closest first (two-way, recency-weighted) |
| `topics(person_node_id, limit)` | What you talk about with someone, lately (the last 90 days) and earlier: topics clustered from your conversations, each with its records, dates, group chats and life thread; named by the model's cached name or its distinctive words |
| `search(query, person_node_id, include_browsing, k)` | Hybrid keyword and semantic passages, each with who its record is from, with the filters the query states |
| `ask(question)` | A cited answer from the hosted model, or "can't answer" (paid) |
| `research(question)` | A cited briefing on a person, project, organization or question: people and their parts, a timeline, open items, every statement citing records the [research agent](#research-agent) read; `incomplete` says why when the model cut it short (paid, a minute or two) |
| `remember(subject, relation, object, note)` | With writes on: records a fact, such as a person took part in a project (`INVOLVED_IN`), a record or project is part of a project (`PART_OF`), someone worked at or belongs to an organization (`WORKED_AT`, `MEMBER_OF`), or two things are related (`RELATED_TO`). Each side is a node id, or a new project or organization by name |
| `link(a, b, why)` | With writes on: records that two nodes are connected (`RELATED_TO`), and why |

Register it with Claude Code, at user scope so every session has it:

```bash
cd api
uv run igneous mcp install                 # the database and opt-ins api/.env names
uv run igneous mcp install --name igneous-enron --database igneous --sources email   # a second one, on the Enron demo
uv run igneous mcp install --write         # one whose agent may add facts (remember, link)
uv run igneous mcp check                   # start it as a client does, with this shell's settings, and call each
                                           # tool once; --paid also calls ask and research
```

`install` registers this checkout's `api/.venv/bin/igneous mcp`, which starts in about two seconds. It puts no
credential in Claude Code's configuration: the server reads the database password from `api/.env`, and the model key
(only `ask` and `research` need it) from the environment or what `igneous connect bedrock` (or `claude-api`) saved. For
another client (Claude Desktop, Cursor), register the command `install` prints. Postgres must be running. A tool given
the id of nothing fails with a message, and arguments out of range are refused before the database is read. `check`
starts the server with the environment of the shell it runs in, so it checks what that shell configures (api/.env, and
any IGNEOUS_* variables over it); it lists the write tools a server serves and never calls them.

**What leaves through MCP.** A tool's answer goes to the model the client runs, so it follows the rule a hosted
model's prompt follows (`api/igneous/disclosure.py`): text only from the sources in `IGNEOUS_LLM_SOURCES`, names only
of the people and things those records name, and counts (`withheld`) for the rest, each record and node once
however many parts of an answer it would have been in. With nothing opted in, the default, the tools return the
graph's structure and counts only. Only `ask` and `research` call a model.

**Writes, off by default.** With `IGNEOUS_MCP_WRITE=true` (or `igneous mcp install --write` for one server), the agent
can add to your graph what you tell it or what it finds, with `remember` and `link`. Each fact takes the same path as
one you add in the explorer (`POST /facts`, `api/igneous/graph/facts.py`): it is a correction like your others, so it
holds through every rebuild, and nothing is ever written to a source. It is tagged with the agent's name, as its
client gives it when it connects (Claude Code's: `agent:claude-code`). The explorer shows the link with that origin
("Added by claude-code."), and **Remove** on it takes it out, with Undo. An agent can state facts only about you and
about what it can see (what the opted-in records name), and never that two people are one.

## LightRAG export

`igneous export lightrag FILE` writes the graph as LightRAG's custom knowledge graph, which LightRAG loads with
`insert_custom_kg` instead of extracting entities of its own. It holds the graph's facts, each citing a record:

- **Entities:** the people (each person once, under all their identities), organizations, projects and life threads the
  explorer shows, and the topics, commitments and decisions messages state. An organization's own thread is the
  organization, as the explorer draws it, so what is placed under it is part of it. Messages, events, files and group
  conversations are evidence, not entities.
- **Facts:** who took part in what, what is part of what (a class in its school, a role at its company, a project in
  its role), who worked or studied where, who belongs to what (a LinkedIn connection's company), who introduced whom,
  what is connected (a person to a thread, two threads, two topics the same messages are about), and what a person's
  messages mention, are about, promise and decide. Each says how many records support it when more than one does.
- **Left out:** anything hidden or a service, a link the verifier dropped or a pair you rejected, what marketing mail
  or a notification says, and a fact with no record a model may read.

LightRAG sends what it loads to its model, so the export follows the rule every prompt follows ([What a model may
read](#what-a-model-may-read)): text only from records in the sources in `IGNEOUS_LLM_SOURCES`, and each entity under
the name a prompt may use, or not at all. A record is cited by its source and id (`email:412`, which `GET /items/412`
opens), never by its address, path or handle. Use the Enron demo or the persona for anything you share, never
personal data.

```bash
cd api
IGNEOUS_LLM_SOURCES=email uv run igneous export lightrag ../data/kg.json
uv run --with lightrag-hku==1.5.7 python eval/lightrag_demo.py ../data/kg.json \
  "Who introduced Barry Tycholiz to Phillip Allen?"
```

- Exporting makes no model call and changes nothing in the database. `--limit N` keeps the facts the newest N records
  support, from any source.
- A fact cites one of the records behind it: a stated link's before an inferred one's, the link's own before its
  other evidence, then the newest. It cites the chunk of that record that holds the fact's quoted span, or else the
  one that names its two ends. A record search doesn't index (a LinkedIn profile) is chunked for the export alone. The
  other records behind the fact are counted in its description, not cited.
- LightRAG keeps one relationship per pair of entities, so the facts about a pair share it: its description says each
  one, and when they cite different records it cites a bundle of their excerpts, each with its source and id.
  Namesakes are told apart as `find` tells them apart: Alex Chen (Northwind Robotics) and Alex Chen (Lakeshore
  University).
- Loading makes no model call: LightRAG takes the entities and relationships as they are and embeds them on this
  computer. A question costs two calls, for its keywords and its answer, through `igneous.llm`, and the answer is
  cached: the same question on the same export asks nothing again. `--context-only`, with the entity to look up named
  by `--keyword`, shows what LightRAG retrieves without any call:

```bash
uv run --with lightrag-hku==1.5.7 python eval/lightrag_demo.py ../data/kg.json \
  "Who introduced Barry Tycholiz to Phillip Allen?" --context-only --keyword "Barry Tycholiz"
```

`api/eval/README.md` records what LightRAG answered from the persona and the Enron demo. `tests/test_lightrag.py`
checks the export; run it with LightRAG installed to check LightRAG's own loader and retrieval on it too: `uv run
--with lightrag-hku==1.5.7 python -m pytest -q tests/test_lightrag.py`.

## Evaluation

`api/eval/README.md` has every measurement, how to reproduce it, and the conditions it was taken under.

| What | Result | Measured |
|---|---|---|
| Ask's evidence: the share of 70 answerable gold questions (on six Enron mailboxes) with a gold email among the passages Ask shows the model | **0.914** with hybrid search, the graph and the cross-encoder; 0.871 without the cross-encoder; 0.800 with dense search alone | 2026-12-03, commit `35df7ac` (the same passages at `5cd0095`) |
| Ask's answers citing a gold email, same questions | **0.857** against 0.743 for dense search alone, 0.786 without the cross-encoder; hard multi-hop questions 4 of 5 against 0 of 5. Graded blind by a model (Claude Opus 5.5), not a person: against dense search alone 11 answers better, 8 worse, 63 ties; all 5 hard multi-hop better | 2026-12-03, commit `35df7ac` |
| Entity resolution: 228 pairs labeled by a model, not by hand | Precision 0.955, recall 0.949, F1 **0.952** | 2026-12-03, commit `5cd0095` |
| The persona's life threads and identities | 14 of 14 threads found, none twice, 12 of 12 placed; identities: precision 1.00, recall 0.96 | 2026-12-02, commit `e3d426d` |
| The same, with the model on (the Claude API; `api/eval/README.md`) | The same numbers. Ask cited a gold record for 12 of 13 answerable questions, and abstained on both unanswerable ones | 2026-12-03, commit `3f1282c` |
| Scale: ten Enron mailboxes, 120,139 emails | Built end to end, killed and resumed with the same graph; hybrid search p50 0.46 s; Ask's evidence 0.843; the derived graph rebuilt with the model off in 45.2 s, 43.6 s with nothing new (median of three) | 2026-12-02 (`api/eval/results/2026-12-02-scale*.json`); rebuilds 2026-12-03, commit `5cd0095` |
| The explorer, in software rendering (no GPU): the largest view every click on the opening view reaches, and each click's latency | The student: 84 nodes at 33.8 fps, clicks 0.53 s at p95. Scale, centred on the person with the most mail: 103 nodes and 813 links at 4.7 fps, clicks 1.47 s at p95. The explorer draws bounded views, never 10k nodes | 2026-12-03, commit `5cd0095` |
| LightRAG answering from the export: who worked on a project and what is under an organization (the persona), who introduced two people (the Enron demo) | 3 of 3 right, each citing records; no model call to load, two per question | 2026-12-03, commit `2ce0fcb` |

## Troubleshooting

- **The API, the CLI or the MCP server won't start and names the schema.** Each refuses to run on a database that
  isn't at the code's schema, and says why: the database is behind the code, has no schema yet, or was migrated by
  newer code. After pulling, run `cd api && uv run alembic upgrade head` once per database (`make migrate` for the one
  `api/.env` names). A migration that changes how records are read makes the next Rebuild read the affected records
  again.
- **"cannot reach database".** Start Postgres (`make db`), or fix `IGNEOUS_DATABASE_URL`.
- **The Graph page is empty.** Connect or import a source on the Sources page, then press Rebuild.
- **Ask says the model isn't set up, or to opt a source in.** Save the key (`igneous connect bedrock` or `claude-api`) and list a
  source in `IGNEOUS_LLM_SOURCES` ([Hosted models and privacy](#hosted-models-and-privacy)), then restart the API.
- **Search finds only exact words right after a sync.** New text is embedded by the next Rebuild; until then, search
  is lexical for it.
- **A Google sync says the token expired.** In Testing mode Google expires tokens after 7 days: connect the account
  again.
- **A sync or import is refused because another is running.** One job per source runs at a time, from the page, the
  CLI or the schedule. The Sources page shows the one running.
- **Messages, Contacts or Notes find nothing.** Give the app that runs the API Full Disk Access (System Settings,
  Privacy & Security), restart it and the API, then sync again.
- **The API answers 400 or 403 to a page.** It answers only this computer by a local host name (`localhost`,
  `127.0.0.1`), and only the web app's origin, `IGNEOUS_WEB_URL`. Set that if the web app runs anywhere else.
- **Code changes don't show.** Run the API with `--reload` (`make api` does). After changing a route or a `@theme`
  block in `web/src/app/globals.css`, stop the web app, `rm -rf web/.next`, and start it again.
- **The web app can't reach the API.** Check `NEXT_PUBLIC_API_URL` (`web/.env.local`), and restart `npm run dev` after
  changing it: Next.js inlines it when it compiles.

## Known limits

- **Enron has no `In-Reply-To` or `References` headers.** Its threads are keyed on subject and participants.
  `REPLIES_TO` is read from quoted "Original Message" headers that name exactly one message; otherwise the replies
  stage infers it within the thread (`docs/decisions/0003-reply-links.md`). Mail that has those headers (the persona,
  any other archive) is threaded by its reply chain, and Gmail threads are Gmail's own conversations.
- **Enron stores one email in several folders, with different Message-IDs.** Messages dedupe on a content fingerprint,
  and the message stays while any copy remains.
- **Assistants send some of a mailbox owner's mail.** The owner is whoever sent most of its sent folders, so an
  executive's mailbox that an assistant ran (lay-k, skilling-j) names the assistant if imported alone.
- **An owner's other addresses join them only on what the mail shows** (`graph/self_identity.py`): an address that
  sends from their sent folders under their name; one their mail came to under their exact first name and surname;
  or one nothing names except their initial and surname at the domain of an address of theirs. Phillip Allen's
  pallen@ect.enron.com, which his mail came to as "Phillip K Allen", is his. At another domain the same local part can
  be someone else's (Enron filed mail for Jennifer Arnold at jarnold@ees.enron.com in John Arnold's mailbox), so it
  stays a person of its own.
- **Embeddings are made on this computer** (`docs/decisions/0001-local-embeddings.md`). Each chunk records the model
  behind its vector. Setting `IGNEOUS_EMBEDDING_MODEL` to another 384-dimensional model re-embeds every chunk on the
  next build, and search compares only vectors from the configured model meanwhile. Another dimension needs a
  migration.

## Layout

| Path | What |
|---|---|
| `api/igneous/connectors/` | `base.py`, the connector contract and the resumable sync runner; `redact.py`, the credential rules; one module per source (`gmail.py`, `gcal.py`, `drive.py`, `github.py`, `calendar_feed.py`, `imessage.py`, `ai_chats.py`, `filesystem.py`, `takeout.py`, `linkedin.py`, ...); `secrets.py`, the encrypted store |
| `api/igneous/sources.py` | The Sources page's registry: each source's entry, steps, status and connector |
| `api/igneous/pipeline.py` | The stages in order, and the one runner `igneous pipeline` and Rebuild share |
| `api/igneous/graph/` | The stages and readers: `spine.py`, the graph read from record metadata; `replies.py`, the replies no record names; `resolve.py`, identity resolution; `threads.py`, `entities.py`, `profile.py`, `organizations.py`, `backbone.py`, your threads, projects and organizations; `verify.py`, the link checks; `corrections.py`, `overrides.py`, `facts.py`, your corrections and facts; `traversal.py`, what the explorer shows; `invariants.py`, `igneous check-graph` |
| `api/igneous/rag/` | `chunking.py`, `embed.py`, `search.py` (hybrid search), `constraints.py` (the filters a question states), `rerank.py`, `qa.py` (Ask) |
| `api/igneous/llm.py` | Every model call and the rule for what a model may read; `providers.py` talks to Bedrock or the Claude API and runs the local models |
| `api/igneous/mcp_server.py` | The MCP tools; `disclosure.py` applies the model rule to what they return; `mcp_client.py` is `igneous mcp install` and `check` |
| `api/igneous/agent/` | The research agent: `research.py`, its loop, budget and runs; `tools.py`, the tools it reads through; `report.py`, the cited briefing |
| `api/igneous/persona/` | The synthetic persona: its people and storylines, the export formats, loading it, and its gold set |
| `api/igneous/main.py` | The API (its reference at <http://localhost:8000/docs>) |
| `api/migrations/` | The whole schema, as migrations |
| `api/eval/` | Gold sets, harnesses and results (`api/eval/README.md`) |
| `web/` | The web app (`web/README.md`) |
| `docs/` | `final-demo.md`, the demo on the persona; `decisions/`, decisions and why |
| `poster/` | The Intersections poster: the print file, its source, and the data and runs behind each number (`poster/README.md`) |

## Contributing

`CLAUDE.md` has the process: issues first, a branch per issue, the checks, and the rules for data, privacy and
connectors. `make check` runs what every pull request must pass, as CI does: ruff and the tests for the API, then
`next typegen`, `tsc`, ESLint and the production build for the web app. CI also audits the locked dependencies
(`make audit`).

The tests (`make test`) never touch your databases, your `api/.env` or your model key. Each run creates, migrates and
finally drops its own `igneous_test_<pid>_<key>` database on the same server, so runs can share a server.
`web/README.md` covers the two browser checks: the explorer walkthrough (`npm run walkthrough`) and the corrections
check (`npm run corrections`).
