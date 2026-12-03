# Final demo (~10 min): Igneous, the explorer, and the MCP server

Runs on the synthetic persona (`igneous_persona`), a fictional student's two years in every source the Sources page
reads, and on the Enron corpus (`igneous`) for Ask at scale. Never on `igneous_personal`: personal data is never
shown in a demo (CLAUDE.md, Data and privacy).

## The persona

Mira Castellanos studies computer science at Lakeshore University (fictional, like everything here) from 2022 to her
graduation in May 2026; her records cover August 2024 to October 2026: a mailbox, a Google Takeout export (chat,
tasks, Meet, Maps, My Activity, Chrome, and her calendar), LinkedIn and ChatGPT exports, her phone's contacts (a
Google Contacts export), and a documents folder with two resumes, class notes and a git checkout.
What is in them, so you know what to click:

- **Classes**, each named by its code: CS 341, ENVS 210 (fall 2024), CS 375, CS 362 (spring 2025), CS 452 with its
  Raft team chat (fall 2025), and the CS 481 capstone, Harborline (spring 2026).
- **The job**: Northwind Robotics, part-time from January 2025, full-time in summer 2025 (the Heron field trials on
  Lake Avalon) and from July 2026. Ruth Adeyemi, her advisor, introduced her to Owen Brandt, the CTO.
- **Two trips**: Lisbon over spring break 2025 with Dana, Sofia and Rafael; Iceland's Ring Road in June 2026 with
  Dana and Theo (Dana introduced Mira to her cousin Ama in Reykjavik).
- **The side project**: Tidepool, beach water-quality alerts, built with Rafael; Priya introduced Mira to Hannah
  Brooks, whose city team piloted it in 2026.
- **People**: Dana writes from a school and a personal address; two different people are named Alex Chen (a CS 452
  teammate and a Northwind firmware engineer); Priya and Mira's brother Nico are on her phone by name and number
  only, and each number joins the address they write from.

## Before you start (once, about 20 minutes)

1. **Build the persona.** `make db`, then `make persona`: it generates the exports into `data/persona`, creates the
   `igneous_persona` database, imports every export through its source on the Sources page, and builds the graph
   (embedding is most of the time). `make persona CLEAN=1` rebuilds it from scratch.
2. **Point the API at it** in `api/.env`:
   ```bash
   IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona
   IGNEOUS_LLM_SOURCES=email,fs,takeout,gcal,linkedin,ai_chats,vcard   # the sources the persona came through
   IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true                 # its documents (resumes, notes) too
   IGNEOUS_TIMEZONE=America/New_York                        # Mira's days, as make persona keyed them
   ```
3. **Let the model read it** (needs a model key: `igneous connect bedrock` or `claude-api`): start the API and press
   **Rebuild** on the Sources page (or run `cd api && uv run igneous pipeline`), then once more: the second run checks
   the few links the first one changed (10 of the persona's), and a third makes no call. The model names the threads
   ("Lisbon spring break", "CS 452 Distributed Systems") and says what kind each is, reads the resumes for where Mira
   studied and worked and the projects she did for her classes (Harborline is CS 481's), and checks every derived link,
   the placements under her school and job among them. Without a key the graph still
   builds and every section below works, but threads keep their fallback names ("Lisbon · Jan-Mar 2025", kind
   "thread") and nothing checks the derived links, the placements among them (see the last table).
4. **Freeze the graph.** Don't press Rebuild or run the pipeline during the demo: the explorer keeps the previous
   graph while a rebuild runs, then switches to the new one when it publishes, and trips and their members can change
   under you. Finish any rebuild first.
5. **Start the stack.**
   ```bash
   make api                         # :8000 (runs with --reload)
   make web                         # :3000
   ```
6. **Register the MCP server once** (user scope, so every new Claude Code session has it), a second one on the
   Enron database for Ask at scale (prompt 8), and a third that may add facts (prompt 9):
   ```bash
   cd api
   uv run igneous mcp install --database igneous_persona --sources email,fs,takeout,gcal,linkedin,ai_chats,vcard
   uv run igneous mcp install --name igneous-enron --database igneous --sources email
   uv run igneous mcp install --name igneous-write --database igneous_persona --sources email,fs,takeout,gcal,linkedin,ai_chats,vcard --write
   uv run igneous connect bedrock     # for `ask` and `research`: the model key (or claude-api), saved where the server finds it
   claude mcp list | grep igneous     # -> ✔ Connected, three times
   ```
   The persona's documents also need `IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true` in `api/.env` (step 2). Nothing
   secret goes into Claude Code's configuration.
7. **Quiet other MCP servers.** Claude Code waits for every configured server at startup. A server that times out
   (for example a stale `figma` entry) shows as one failed "waiting for MCP servers" step at the start of the session.
   Remove or disable it before recording.
8. **Check it.** `uv run igneous mcp check --database igneous_persona --sources email,fs,takeout,gcal,linkedin,ai_chats,vcard`
   starts the server as Claude Code does, with the settings of the shell you run it in (api/.env, and any IGNEOUS_*
   variables set there), and calls every tool once (add `--paid` to try `ask` and `research`, which cost model calls). It also brings what the tools read into the database's memory, so the first prompt doesn't wait
   on the disk.

## 1. What Igneous is (1–1.5 min)

> Everything about your life is already written down: email, chats, calendar, documents, AI chats, exports from the
> services you use. But none of those apps know about each other. "Who did I work with on that project, and what did
> we decide?" has no single place to ask.
>
> Igneous builds one personal knowledge graph out of all of it, locally. It reads every source read-only, works out
> who's who, and finds the real structure of a life: who you're close to, the group chats that matter, and the
> trips, classes, jobs and projects you've had, placed under the schools and workplaces on your resume. Every
> connection can show you the records it came from.
>
> Today's life is invented: Mira, a student whose two years were generated in the exact formats Google, LinkedIn and
> OpenAI export, so we can show every source without showing anyone's real data.
>
> Three ideas: **everything is inferred** (no categories to set up), **every link has evidence** (an AI checker
> reviews each one against its records), and **you can correct it** (corrections stick through every rebuild and
> teach the checker).

## 2. The explorer (4–5 min)

| Do | Say |
|---|---|
| Open **Sources** | Setup lives in the UI: each source says what it reads and how to connect it. The persona's records came through Google Takeout, LinkedIn, ChatGPT, the contacts export and Local files, each ready with its count, and through a mailbox, which the Demo group's Synthetic persona entry counts; it says how they were made and where the rest count. Every record counts once, so the entries add up to all of the persona's records. This database takes nothing else, as the note at the top says, so no personal source can end up in the demo. Rebuild runs the whole pipeline. |
| Open **Graph** | It opens on Mira. The first ring is only what matters most: her school and workplace, her sustained projects and trips, and her closest people. Closeness is recency-weighted, so it reflects her life now: the Iceland trip is in it, and the Lisbon trip of spring 2025 comes in with the people who went. One-off emails, newsletters and bots are never nodes. Every dot carries its whole name where there is room for it; zoom in and the rest appear. |
| Click **Lakeshore University** | It opens to her classes, all nine: CS 341 through the CS 481 capstone (and, with the model, Lakeshore University Library, where her 2024 resume says she worked). Nobody configured this; it comes from her resume and LinkedIn plus which threads involve the school's people and dates. The trips with her classmates and Tidepool aren't under it: a trip or a side project isn't the school's, whoever is in it. |
| Click **Northwind Robotics** | The job, once, with both of her roles from LinkedIn: Software Engineering Intern (January 2025 to May 2026), where the Heron field trials sit, and Software Engineer (since July 2026). How she was hired is the company's own thread, not a node beside it: its people, files and chat hang on the company (Owen Brandt, the offer letter, the interview prep), its panel names it ("Also known as Northwind internship" with the model, "Northwind · Nov 2024-Feb 2025" without) and its records are among the company's Sources. Open Heron: it links the colleagues she wrote and chatted with. |
| Click **Dana Kimura** | One person, four identities: her school address, under her name, and her personal address, her LinkedIn profile and the phone number on her contact card, listed under Also known as. Each has **Why**: the link that makes it hers, what the match rests on and the records it cites (her two addresses share two correspondents; her profile and her number carry her exact name, which no one else in her records has). And each has **Not the same person** should a match be wrong. And the two Alex Chens stay two people: type "Alex Chen" in the top bar and each row says which (Northwind Robotics, Lakeshore University), beside a LinkedIn profile no address joins. Her trips come in with her, the Lisbon trip among them. |
| Click the **Lisbon trip** (it came in with Dana) | Who went comes from the trip's own group chat, not from everyone who mentioned it: Dana, Sofia and Rafael, each linked to it on the graph. Theo, who never went, isn't on it, and a "remember Lisbon?" message six months later isn't part of it. |
| Click a **line** between two nodes | Why they're connected: the kind of link, who made it (a rule, the AI checker, or you), who checked it (its own records, the AI checker, or you), its reason, and the exact records. A traveller's link (Dana to the Lisbon trip) cites the trip's group chat. Open any record. |
| **This is wrong** on a link | It disappears in place with Undo. That's a permanent verdict: never rebuilt, and used as an example for the checker. |
| **+ Connect to…** / **Same person as…** | Add what it missed in plain words, or merge two identities once you confirm. Stored as yours, never second-guessed: a link you added shows as yours in Why, with Remove. |
| Search a new centre (top bar), e.g. **Priya Raman** | Re-centres on her and opens her connections. The pill top-left says whose graph you're on, one click back. |

## 3. The MCP server (3–4 min)

> The same graph is an MCP server, so any agent can use it as memory: Claude Code, Claude Desktop, Cursor. One
> command to register, read-only unless you let it write. The tools are the explorer's own functions, so the agent
> sees exactly what the UI shows.

| Tool | What it does |
|---|---|
| `me` | The big picture: work and school history and the most meaningful things in life now |
| `find` | Name to node: people (all addresses), projects, trips, classes, orgs, chats |
| `open_node` | What something is made of: a trip's travellers and chat, an org's projects, a person's world |
| `why_connected` | Why two things are linked, with the reason and the records behind it |
| `sources`, `read_item` | The records behind a node, and the full text of one |
| `correspondents` | Someone's real relationships, closest first |
| `topics` | What you talk about with someone, lately and earlier, each topic with its records |
| `timeline`, `commitments` | Dated activity or a pair's history (the records the two share), and the promises found in a node's records |
| `search` | Keyword + semantic search over the shared records (skips browsing history unless asked) |
| `ask` | A cited answer from the text, or "can't answer" |
| `research` | A cited briefing: Igneous's own agent reads the graph with the tools above, then writes people and their parts, a timeline and open items, every statement citing records it read |
| `remember`, `link` | Only on a server registered with `--write`: add a fact the agent was told or found, shown in the explorer as added by it, with Remove and Undo |

Everything a tool returns reaches the agent's model, so it carries text and names only from the sources opted in
(here, everything the persona came through); the rest would show as counts.

**Does it show its steps?** Yes. In an interactive Claude Code session every tool call shows as a line
(`igneous - open_node (node_id: …)`) with its result collapsed under it; press `ctrl+o` to expand one. That's the
demo: the audience watches it resolve a name, open the node, follow a link, and read the record before it answers.
Run it in the **interactive** session (`claude`), not `claude -p`, so the steps are visible.

### Prompts (open a fresh `claude` session)

Pick 3–4. Each needs no setup beyond registration. Speak as Mira: the server's "me" is her.

1. **Overview** (start here):
   > Using igneous, give me a quick overview of my life right now: where I work and study, what I'm working on, and who I'm closest to.

   Expect: `me`, often alone (`open_node` and `correspondents` when it looks further). Lakeshore University and
   Northwind Robotics with dates (both of her Northwind roles: the internship from January 2025 to May 2026 and the job
   since July 2026), Tidepool and the recent trips, and Dana, Rafael and Priya among the closest people.

2. **Who went, and how do you know** (shows evidence):
   > Using igneous: who went on my Lisbon trip, and how do you know? Show the evidence.

   Expect: `find` → `open_node` (travellers + the trip's group chat) → `why_connected` or `sources` → `read_item`.
   Dana, Sofia and Rafael, cited via the trip's emails ("Spring break: Lisbon?", the bookings) and its group chat.

3. **Structure** (shows the backbone):
   > Using igneous: what's under Northwind Robotics, and who did I work with on the Heron field trials?

   Expect: `find` → `open_node` on the org (its two roles and the hiring) → `open_node` on the internship (the
   Heron field trials) → `open_node` on the project (Jonah, Priya, Alex Chen).

4. **Explain a link** (shows trust):
   > Using igneous: why is Dana Kimura connected to the Lisbon trip? Cite the records. Two records is enough.

   Expect: `find` ×2 → `why_connected` (the link, its kind, the records, and with the model the checker's verdict
   and reason) → `read_item`.

5. **Brief me** (shows synthesis):
   > Using igneous: brief me on CS 452: what it is, who's in it, and the latest activity.

   Expect: `find` → `open_node` → `sources` → `read_item`: the Raft labs, Jordan and Alex, the 46/50 on Lab 3, the
   final demo on December 10.

6. **Refuses to make things up**:
   > Using igneous: what did Owen Brandt say about the Tokyo office?

   Expect: `find` comes back empty for Tokyo and nothing `search` returns mentions it (semantic search still returns
   its nearest records), and it says there's no record of it, with no invented citations.

7. **Research** (shows Igneous's own agent; needs the model key, about a minute the first time):
   > Using igneous, research: brief me on the Tidepool project.

   Expect, from what the persona's records hold: Rafael Ortiz, who builds it with Mira, and Hannah Brooks of the city's
   parks department, who piloted it; a timeline from its start in February 2025 through the CSV importer (March 2025),
   the city's sampling data (September 2025) and the 2026 pilot; what is still open; every statement citing item_ids,
   and `checked` showing nothing cited that the agent didn't read. Asked again, it answers at once from the stored
   briefing. `uv run igneous research "Brief me on the Tidepool project"` prints each step as it happens, and Brief me
   on Tidepool's panel in the explorer shows them live. With the model, on a copy of the persona (2026-12-03), the
   agent paged through all 139 of Tidepool's records in 5 turns and the session answered in 39 seconds: the people
   above, a timeline from the pitch to Rafael on 2025-02-08 to issue #57 in October 2026, and 26 statements, every one
   citing records it read.

8. **Ask at scale** (the Enron corpus, `igneous-enron`):
   > Using igneous-enron, ask: what is the deadline for Phillip, Tim and Yevgeny to respond with approval on the revised high level design?

   Expect: `ask` answers with the deadline and cites the emails it comes from: the request of 10/19 asks for an answer
   "no later then COB 10/23" (question q002 of the Enron gold set, `api/eval/questions.jsonl`), and Kirk's reminder of
   10/23 moves it to COB the next day. With the model (2026-12-03) it answered COB 10/24, citing both.

9. **Remember something** (`igneous-write`, the server registered with `--write` in setup step 6):
   > Using igneous-write: remember that Dana Kimura comes to my Thursday board game night.

   Expect: `find` (Dana) → `remember` with a new project "Board game night" (kind hobby). In the explorer, open Dana:
   the project is there, and clicking the line says "Added by claude-code." with the note; **Remove** takes it out,
   with Undo. It holds through every rebuild.

Adding "two records is enough" to prompt 4 keeps it short; without it the agent may keep reading. Time each prompt
in a fresh session before recording: times depend on the model and on the warm cache (setup step 8). In fresh
`claude -p --model sonnet` sessions on a copy of the persona (2026-12-03, a 4-core machine at a load of about 2),
prompts 1 to 6, 8 and 9 each answered in 6 to 11 seconds for $0.01 to $0.07, and prompt 7 in 39 seconds.

## 4. Capabilities to mention

- **Sources:** 16, and the two demo ones; multiple Google accounts with duplicate detection; addresses, LinkedIn
  profiles and contact cards fold into one person; the resume and LinkedIn are the backbone.
- **Structure found, not configured:** trips, classes, jobs and projects from activity bursts, course codes, repos and
  recurring events; a persistent registry keeps them stable across rebuilds; classes and projects sit under the
  school or employer they belong to; course codes are whole identifiers (CS 341 is not ENVS 341), and a class is one
  thread with its project and its demo day as its parts (CS 481 holds Harborline).
- **People done right:** who took part comes from group chats and attendance; people judged relative to a thread's
  core (a passing mention next to people who talk about it constantly is dropped); automated senders and bots are
  never people.
- **Trust:** an AI checker reviews each derived link against its evidence and keeps what it read; your corrections are
  permanent, undoable and teach it; high-volume checks run on a cheap model, merges and naming on a stronger one.
- **Eval:** the persona is also a gold set (`api/eval/persona_eval.py`: its threads, the identities that are one
  person, and Ask questions with their records), and the Enron baseline measures Ask and entity resolution at scale
  (`api/eval/README.md`: hybrid recall@10 0.84 vs 0.40 lexical; Ask cited the gold email on 86% of answerable
  questions against 74% for dense search alone, and on 4 of the 5 that only a reply link answers against none;
  entity resolution P 0.95 / R 0.93, never on a name alone).
- **Other engines:** `igneous export lightrag` gives LightRAG the graph to answer from, with nothing extracted again:
  loading it makes no model call. It carries the people, projects and organizations, who took part in what, what is
  under what and the introductions, each fact citing a record, so LightRAG answers "Who worked on Heron?" and "What is
  under Lakeshore University?" as the explorer would (`api/eval/README.md`).
- **Privacy:** local, read-only, per-source opt-in before any model sees content, secrets encrypted or git-ignored.
  The MCP server shares only what is opted in, and writes only when you let it: each fact an agent adds carries its
  name and is removed in one click. The demo's data is invented.

## If something goes wrong

| Symptom | Fix |
|---|---|
| `make persona` says the database exists | Use it as it is, or rebuild from scratch: `make persona CLEAN=1`. |
| The Synthetic persona entry says it never goes beside other records | The API points at another database. Set `IGNEOUS_DATABASE_URL` to `igneous_persona` and restart the API. |
| Threads are named like "Lisbon · Jan-Mar 2025" | The model hasn't read the persona: save a model key and set the opt-ins (step 2), then Rebuild once. Without it the classes, the job and its roles are still placed, but no thread has a name of its own and nothing checks the links. |
| First tool call says "waiting for MCP servers" | Another configured server is slow; igneous still connects. Remove the slow one before recording. |
| `claude -p` answers that igneous is still connecting, or uses another server | `claude -p` starts on the prompt without waiting for MCP servers, and each igneous server takes about a second to start. Run `MCP_CONNECTION_NONBLOCKING=false claude -p "..."`, or use the interactive session, where you type once they have connected. |
| A trip or org opens with almost nothing | Its records arrived after the last build. Press Rebuild (or run `igneous pipeline`); the graph switches over when it publishes. |
| `ask` returns "ask is unavailable" | The server found no model key: run `cd api && uv run igneous connect bedrock` (or `claude-api`) and start a new session. |
| `ask` says no source is opted in, or answers show `withheld` counts | The server was registered without the persona's opt-ins: run step 6's `igneous mcp install` again. |
| `me` takes a second or more | Each `claude` session starts its own server, which works out the view on its first `me` (1.2 s on the persona) and keeps it until the graph changes. |
