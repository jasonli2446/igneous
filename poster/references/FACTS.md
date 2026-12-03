# Facts ledger: every claim the poster may make, with what backs it

Main at `eb9ad20` (2026-12-03). Persona database rebuilt from scratch on that commit (`make persona CLEAN=1`, 87 s on
this 4-core container). Nothing below comes from the proposal or the team's slides; each line was checked against the
code, a results file, or the database.

## What Igneous is (README.md, code)

- Reads a person's records into one knowledge graph on their own computer: Postgres 16 + pgvector holds everything;
  embeddings (`BAAI/bge-small-en-v1.5`, 384-d) and the reranker (`Xenova/ms-marco-MiniLM-L-6-v2`) run locally.
- Every source is read-only; credentials in records are replaced with `[REDACTED:<kind>]` before anything is stored
  (`connectors/redact.py`).
- 16 sources on the Sources page (`api/igneous/sources.py`): Google (Gmail, Calendar, Contacts, Drive), GitHub,
  calendar feeds (Canvas), exports (ChatGPT, Claude.ai, LinkedIn, Google Takeout, vCard), and this computer's Messages,
  Contacts, Claude Code and Codex chats, local files, Apple Notes. Verified: `sources.SOURCES` has 18 entries, 16 real
  sources in three groups (6 connected accounts, 5 exports, 5 on this computer) plus 2 demo entries (Enron mailbox,
  synthetic persona).
- Pipeline (`api/igneous/pipeline.py` STAGES): redact, spine, chunk, embed, extract (opt-in, paid), self, resolve,
  thread_flags, introductions, topics, profile, organizations, threads, entities, backbone, verify, corrections.
  Derived stages publish in one transaction: readers see the previous graph until the new one is complete.
- A hosted model (Claude on Amazon Bedrock) is optional. A prompt carries text only from opted-in sources
  (`IGNEOUS_LLM_SOURCES`, empty by default), names only of what those records name (`llm.nameable`), counts for the
  rest. The MCP server's answers follow the same rule (`disclosure.py`).
- MCP server: 13 read tools (me, find, open_node, why_connected, timeline, commitments, sources, read_item,
  correspondents, topics, search, ask, research) + 2 write tools (remember, link) served only with writes on
  (`mcp_server.py`). The team deck's "eleven tools" is out of date.
- Corrections (this is wrong / this is right / same person / not the same person / rename / merge) are stored as
  intents and replayed on every rebuild; each is also a label shown to the verifier as an example
  (`graph/corrections.py`, `verify._examples`).
- Verifier: every derived link is checked against its evidence; links whose record lists the people (a group chat's
  members, an event's attendees, a shared file's editors) are settled without a model; the rest go to the cheap model
  in batches of 12, its "unsure" to the strong model (`graph/verify.py`).

## The Lisbon trip on the persona (igneous_persona, eb9ad20)

- No record is named "Lisbon trip". The thread `thread:08f15f8027836ae8` was found from a burst of the word "Lisbon"
  (registry origin `burst`, span 2025-01-23 .. 2025-03-21) and merged with the group chat "Lisbon spring break"
  (origin `name`, anchor `chat`, found as a seed; folded in by `resolve_threads.same_anchor`) and two folders
  (entities stage).
- It holds 36 records across 6 kinds of source: group chat 17, email 13, calendar 2, files 2, AI chat 1, tasks 1.
  Without a model it is named "Lisbon · Jan-Mar 2025"; with a model the judge names it (expected "Lisbon trip": needs
  the key to show).
- Who went: Dana Kimura, Sofia Lindgren, Rafael Ortiz, each "in the group chat where it was planned (17 days)".
  Theo Marsh, who didn't go, is not on it.
- Evidence (RELATED_TO, role evidence), 9 records: the flight booking (Feb 2), the guesthouse booking (Feb 6), the
  check-in mail (Mar 7), Maps "Places visited" Mar 9 and Mar 15, two searches and two YouTube days.
- 82 of Mira's records contain "Lisbon" (title or text). 35 of them are in the thread, 9 are its evidence, and 38 are
  neither: 26 monthly airline fare-sale emails ("Fares from $99"), 10 days of YouTube activity in other months, the
  group chat's September 14 day ("remember Lisbon?"), and an undated saved-places list.
- How the burst is found (`threads.candidates` / `_bursts` on the #305 build, no model): `_items` keeps only the
  life sources' records that are not marketing or notifications (2,652 of the persona's records). "Lisbon" is a term
  in 34 of them, from 2025-01-22 to 2025-09-14 (235 days): 8.69 per 60 days on average. The densest 60-day window,
  2025-01-22 → 2025-03-20, holds 33 (email 12, chat 17, AI chats 1, files 1, calendar 1, tasks 1): ≥ 6 records, 6 ≥ 3
  kinds, 33 ≥ 3 × 8.69 = 26.1 and ≥ 34 / 2. The fare-sale ads are marketing: they never enter. Rules: MIN_ITEMS 6,
  MIN_SOURCES 3, BURST_DAYS 60, MAX_DF 2% (BACKGROUND_FLOOR 50), PAD 30 days.
- The thread's 36th record never says "Lisbon": the trip's expenses spreadsheet (`expenses.xlsx`), which joined
  through the trip's folder (entities stage: a folder a thread is about brings its files from while it happened).
- What a hosted model would read about it (the thread judge's prompt, `threads._question`, no call made):
  with only email opted in, 13 emails and `Also, records not shown (counts only): {"ai_chats": 1, "fs": 1, "gcal": 2,
  "takeout_chat": 17, "takeout_tasks": 1}`; with every source opted in, 35 records across chat, mail, files, AI
  chat, calendar and tasks. (`poster/privacy/lisbon_prompt.py`)

## The persona as an evaluation (`api/eval/persona_eval.py` on the fresh build, eb9ad20)

- 4,472 records (takeout_chat 1,209; email 880; takeout_maps 804; gcal 641; takeout_activity 259; ai_chats 226;
  takeout_meet 189; takeout_chrome 146; fs 74; linkedin 30; takeout_tasks 9; vcard 5) from 7 export formats:
  a mailbox, Google Takeout, LinkedIn, ChatGPT, a contacts export, and a documents folder.
- Graph: 4,683 nodes; 81 people nodes (identities) of whom Dana Kimura is 4 identities, one person.
- Threads: 14 of 14 gold threads found, 0 found twice, 0 records that must stay out leaked in, 12 of 12 placed right
  (classes under Lakeshore University, the Heron field trials under the Northwind internship, the trips and Tidepool
  under nothing), 0 participant errors.
- Identities: clusters precision 1.000, recall 0.963 (F1 0.981) over 36 true pairs.
- Ask retrieval recall@10 over 13 answerable questions: hybrid 0.923, dense 0.923, lexical 0.846.
- Deterministic: a second rebuild changes nothing (eval README; `test_life_threads.py` two hash seeds).

## Enron (api/eval/README.md, results/*.json)

- Ask, 2026-10-18, commit 3478204, 6-mailbox baseline (26,259 emails, 13,902 messages), 82 questions (70
  answerable, 12 unanswerable), model-generated, answer quote verbatim in the gold email:
  cited the gold email 0.871 (graph + hybrid) vs 0.743 (dense only, no graph); hard multi-hop 5/5 vs 0/5; abstained
  on 12/12 unanswerable; p50/p95 2.2 s / 3.06 s. Ask at that commit: 12 passages, no cross-encoder, no question
  filters. **Ask as it ships now has not been graded with a model (needs the key).**
- Ask's evidence (what reaches the model), no model calls:
  - 2026-11-23, commit 877e045: 0.886 with hybrid, graph and cross-encoder (pool 16) vs 0.771 dense only; graph
    without the cross-encoder 0.871.
  - **Re-measured 2026-12-03 on main 93e01ce** (copy of the ER build at head, every stage run, then
    `run_eval.py --no-qa --pools 16`, load about 5):
    - full 0.914 (64/70), graph without the cross-encoder 0.871 (61/70), dense only 0.800 (56/70);
    - recall@10: hybrid 0.843, dense 0.829, lexical 0.400;
    - results in `poster/inputs/evidence-run.json`.
- recall@10 (index alone): hybrid 0.814, dense 0.786 (0.800 on 11-23), lexical 0.414.
- Entity resolution, 2026-12-02, commit e3d426d: deployed clusters, 228 model-labeled pairs present: P 0.955 R 0.949
  F1 0.952 (235 labeled, counting 7 absent as unmerged: R 0.932 F1 0.943). Labels by Claude (draft) and a stronger
  Claude review, not by hand. An exact full name alone never merges two addresses.

## Scale (api/eval/README.md, results/2026-12-02-scale*.json, this session)

- Ten Enron mailboxes, 120,139 emails, 51,211 messages after duplicates merge, 81,285 chunks; 2.2 GB database.
- Killed with SIGKILL mid-sync, mid-embed and mid-derived-stage; each resumed by running the same command; the
  resumed build equals the uninterrupted one (same nodes, edges, clusters, chunks).
- Ask's evidence at 120k: 0.843 vs 0.771 dense only. API p50/p95: /search hybrid 0.46 / 0.85 s.
- Rebuild with nothing new: 32.4 s at load ~0.1–0.5 (was 95.4 s before #304); all derived stages warm 42 s.

## Rebuild with a model (#170, simulated, persona)

- First build, every judgment uncached, stand-in answering as a careful reader, 1.5 s per cheap call, 5 s per strong:
  126 calls one at a time 275 s → 112 calls four at a time 80 s.

## Blocked on the Bedrock key (stand-ins + handoff)

- Model-named threads in the explorer ("Lisbon trip" instead of "Lisbon · Jan-Mar 2025").
- Ask's cited answer on the persona (e.g. "Who went to Lisbon with me?").
- Brief me / research: a cited briefing on Tidepool.
- The verifier's verdict and reason on a derived link in the Why panel.
- Ask graded with the model on the current pipeline (criterion re-measure, #190).
- A full first rebuild of a ~100k archive with the model (#170 done-when).

## Unknown here (ask the team)

- Registered title, presenters' full names, faculty mentor and department line (the abstract compendium needs a
  signed-in browser).

## The poster's claims, checked (persona built on final main 0c55e34, `igneous_persona_poster`; Dec 3)

The persona generator changed at #329 (chats that read as one life). These are the poster's numbers on the build it
is printed from. Everything about the trip, the burst, who went, the identities and the answer-key scores is the same
as on 93e01ce; the persona's size changed.

Every number on the poster is read from `inputs/` by the figures; these are the claims in words, and what backs each.

- **Header.** "Every link it shows cites the records behind it":
  - 10,129 of the graph's 10,151 links cite a record: their own `source_item_id`, `edge_evidence`, or the spine's
    support.
  - The 22 that cite none are identity joins (21 `er`, 1 `self` SAME_AS). They merge identities into one person rather
    than appear as links between two things, and they store the match itself (shared correspondents and their
    weight, an exact unique name).
  - "Two years of her records": nearly all are from Aug 2024 – Oct 2026; a few profile dates reach back to 2022.
- **Step 1.**
  - 797 records from Jan to Apr 2025, one dot each.
  - The trip is 36 records: email 13, chat 17, calendar 2, files 2, AI chat 1, tasks 1; plus 9 that show it happened.
  - "Jan 22, Sofia: “Lisbon for spring break … Who’s in?”" quotes the first email (item 125, 9:10 pm Jan 22, New York
    time).
  - The fare-sale ad is `item_class = marketing`.
  - `expenses.xlsx` never contains "Lisbon"; the entities stage joins it by the trip's folder.
  - Maps has "Places visited" records on Mar 9 and Mar 15.
  - Searches and YouTube activity are notices: they can be evidence, never members.
- **Step 2.**
  - 82 records contain "Lisbon": 35 in the trip, 9 evidence, 12 outside the trip (10 YouTube days in other months, the
    Sep 14 chat day, an undated saved list), and 26 marketing.
  - The trip's 36th record is the spreadsheet.
  - The densest 60-day window of the eligible records, Jan 22 – Mar 20, holds 33 records from 6 kinds of source,
    3.8 × the word's rate of 8.69 per 60 days (34 eligible records over 235 days).
- **Step 3.**
  - Days each person sent a message to Mira, Jan–Apr 2025:
    - Dana: 69 days, 14 of them in the trip;
    - Sofia: 20 days, 12 in the trip;
    - Rafael: 51 days, 12 in the trip;
    - Theo: 26 days, none in the trip.
  - Theo is on the Iceland trip (gold: Dana, Theo).
  - Each traveller's link has `verified_by = evidence` and cites 6 of the chat's days.
- **Strip.**
  - 16 sources on the Sources page; 4,013 records; 3,358 chunks; 67 identities in 45 people; 14 threads; 4,082 nodes
    and 10,151 links.
  - Source and derived stages as in `pipeline.py` and CLAUDE.md.
- **Who is who.**
  - Dana's four identities and their joins: contacts 1.0; `er` 0.628 with 2 shared peers, weight 1.148; `er` 0.8
    exact unique name.
  - Two Alex Chens in the cast:
    - the classmate, `achen7@`, whose profile `alex-chen-a7c21e` shares no email;
    - Northwind's firmware engineer, `alex@northwind`, whose `alexchen-firmware` profile is paired by her LinkedIn
      export.
  - The classmate's profile is the eval's one false negative (tp 26, fn 1).
- **Where it belongs.** `PART_OF` from the backbone and profile stages, as in the eval README.
- **Checks.**
  - 26 edges are `verified_by = evidence`.
  - The Why view's chips: "Settled by its records", "Checked by AI", "Confirmed by you".
  - An unchecked derived link reads "… Not checked yet." (`traversal._how`).
- **What a model may read.**
  - The threads judge's prompt for the trip with only email opted in: 13 emails, then
    `{"ai_chats": 1, "fs": 1, "gcal": 2, "takeout_chat": 17, "takeout_tasks": 1}` (`inputs/prompts/email.txt`).
  - With nothing opted in, there is no prompt.
- **Any agent.** 13 read tools; `remember` and `link` only with writes on (`mcp_server.py`).
- **Does it work?**
  - `inputs/eval.txt`:
    - threads 14/14, 0 found twice, 0 leaks;
    - 12/12 placed; 0 participant errors;
    - clusters P 1.000, R 0.963 (tp 26, fp 0, fn 1);
    - recall@10: hybrid 0.923, lexical 0.846 (12 and 11 of 13).
  - Enron, from `api/eval/README.md` and `results/`: entity resolution F1 0.952; Ask's evidence 0.914 vs 0.800 (64 and
    56 of 70, re-measured on 93e01ce); scale, kill and resume, latencies, and the 32 s rebuild.

## Added for the poster's second version (Dec 3, after an outside review)

- **Other seeds of Mira**, built on main 93e01ce (`igneous persona generate --seed N`; same life, other times and
  everyday noise), scored against the default seed's answer key (`api/eval/persona_eval.py`). Seeds 7 and 1234 both
  score:
  - threads 14/14 found, 0 found twice, 0 leaks;
  - 12/12 placed, 0 participant errors;
  - identity clusters P 1.000, R 0.963 (tp 26, fp 0, fn 1).
  - Ask's gold records only partly resolve on another seed (8 of 13 questions), so retrieval is quoted for the default
    seed only.
  - Outputs: `poster/inputs/eval-seed7.txt` and `eval-seed1234.txt`; `src/make_data.sh --seeds` reruns it. Build time
    282 s and 240 s at load 7–10.
- **Who took part.** The answer key names 13 people across six threads (Lisbon 3, Iceland 2, CS 452 2, CS 481 3,
  Heron 2, Tidepool 1). It also names 3 who must not be linked: Theo on Lisbon; Sofia and Rafael on Iceland.
  `participant_errors` 0 means all 13 were found and none of the 3 linked.
- **Enron identity baseline.** On the scorer's own 228 present pairs (`eval/er_labels.py score` at 93e01ce, labels
  AI-reviewed, 158 positives):
  - Igneous's clusters: P 0.955, R 0.949, F1 0.952 (tp 150, fp 7, fn 8);
  - merging identities whose display names match (letters only, case ignored): P 0.975, R 0.728, F1 0.833 (tp 115,
    fp 3, fn 43).
  - So corroboration buys recall at about the same precision. `poster/inputs/enron_er.json`.
- **Latency conditions.** `/search` hybrid p50 0.461 s and p95 0.85 s over n = 82 queries on 4 CPUs, load 3.1–3.3
  (`api/eval/results/2026-12-02-scale-igneous_scale.json`).
- **Kill and resume.** Killed once each mid-sync, mid-embedding and mid-publish; each run resumed to the identical
  graph (`api/eval/README.md`, Scale).
- **Ask's evidence, n.** 70 answerable questions, generated from the mail with each answer quoted verbatim in its
  gold email; Ask passes 8 passages to its model (`context_chunks` 8).

## Rebuilt on the handoff's code (main 597dd3f; Dec 3)

`src/make_data.sh .. igneous_persona_verify --seeds` on the `handoff` branch (main 597dd3f plus this folder): 287 s on
4 CPUs, load 0.03 at the start. `src/make_data.sh ..` alone: 97 s, load 0.8–2.2.
- `data.json`, the prompts and `seeds.json` are identical to the build on 0c55e34, and the poster renders to the same
  pixels.
- `eval.txt` and the seed files add the same-name baseline the eval prints for identities. On Mira, merging identities
  whose display names match scores P 0.900, R 1.000, F1 0.947 (tp 27, fp 3, fn 0): it finds every true pair and also
  joins 3 pairs of different people. Igneous's clusters score P 1.000, R 0.963, F1 0.981 (tp 26, fp 0, fn 1). Seeds 7
  and 1234 score the same.
- `inputs/` is this build, and `inputs/commit.txt` names it.
