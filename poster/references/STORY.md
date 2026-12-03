# The story, as built (Dec 3)

The poster follows v2 below with these changes, each made because a claim had to match the data exactly:

- **The headline is Mira's question itself.** The claim sits in the deck under it and in the results column's title
  ("Against her answer key: every thread found and placed right").
- **Dropped claims:**
  - "No single record says who went": the trip's itinerary file and its calendar invite both list the four.
  - "No record names the trip": her task list is titled "Lisbon trip".
  - The poster instead says no app holds the trip as one thing, and shows who went from the trip's own chat.
- **Identity claims.** "Never on a name alone" applies to addresses. A profile or number takes a name only when no
  one else has it, which is why one Alex Chen profile stays apart.
- **Step 2.** Its rows count the records that say "Lisbon" (35, 9, 12, 26 = 82); the trip's 36th record, the
  spreadsheet, is shown as "+1 by its folder".
- **Stand-ins:**
  - A: the agent session;
  - B: the Why panel;
  - C: the model's name for the trip, optional;
  - D: surname, mentor, department and logo;
  - E: Ask graded with the model, optional.
  - HANDOFF.md says how to fill each.

# The story (v2, locked before any visual is made)

Inputs: the code on main, the facts ledger (FACTS.md, every number traced), the persona's data, the design brief
(scratchpad/brief_draft.txt), the Intersections rules, the team's "How It's Built" deck and Joseph's "Does It Work?"
framing (as inputs to check, never as sources). Division of work (Joseph, Dec 2): this poster carries the story, the
prose and the figures; every piece of evidence that comes from operating the product (app screens, an agent session,
anything model-backed) is a labelled stand-in in place, with exact instructions in the handoff for a teammate.

## The claim (what the substance says, in one breath)

Igneous builds a knowledge graph of a person's life on their own computer from their email, chats, calendar,
documents and contacts. It finds what no single record states (who a person is across their addresses, the trips,
classes, jobs and projects their life is made of, and where each belongs) from how the records relate, and every link
it draws cites the records behind it. Measured against a synthetic life whose right answers are known, it found every
one of them from the records alone.

## The spine: one checkable question

**"Who went to Lisbon with me?"** asked by Mira, the synthetic student. No app can answer it: the trip is 36 records
across six kinds of source, none says "Lisbon trip", 82 records say "Lisbon" (26 of them fare-sale ads), and each friend
is several identities. Her answer key says Dana, Sofia and Rafael (Theo did not go). The poster follows the question
through the system, part by part (how it's built), and checks each part against what is known to be true (does it
work), then generalises with the measurements and says what is still wrong.

## Sections, in reading order (martini glass: stem first, then the bowl)

0. **Band.** "Igneous" · the headline claim · one line of what it is · team, course, CWRU · QR to the public repo.
   Headline candidates (a measured claim, 8–12 words):
   - "No record names her trips, classes or job. Igneous found all 14."
   - "Your records never name your trips or classes. Igneous finds them."
1. **Hero: finding the trip from the records alone** (largest area). Mira's records as one dot each in source lanes
   (mail, chat, calendar, files, AI chats, tasks, places, searches) over Jan–Mar 2025, with a two-year strip of every
   record that says "Lisbon". Annotations carry the mechanism and its numbers:
   - the rule: a term in ≥ 6 records from ≥ 3 kinds of source within 60 days, ≥ 3× its own background
     (`threads.py`: MIN_ITEMS, MIN_SOURCES, BURST_DAYS, `_bursts`);
   - before any burst is looked for, marketing and notices are set aside (they never make or join a thread; a
     notice can only be evidence): the 26 fare-sale ads never enter;
   - "Lisbon" is a term in 34 of her 2,652 conversational records (Jan 22 – Sep 14); spread evenly that is 8.7 per 60
     days; its densest 60-day window (Jan 22 – Mar 20) holds 33 of them across 6 kinds of source: 3.8× its own
     background and more than half of all its mentions, so it is a burst (`threads._bursts`, persona at #305);
   - the group chat "Lisbon spring break" seeds a thread too; same word, same weeks, same people, so they are one;
   - members: records naming it inside its span; the trip folder's spreadsheet joins though it never says "Lisbon";
   - evidence, not members: two bookings, a check-in, two days of Maps visits, searches (9);
   - left out: 38 of the 82 records that say "Lisbon" (26 fare ads set aside as marketing, 10 days of YouTube history
     from other months, the chat's "remember Lisbon?" day in September outside the trip's window plus 30 days, an
     undated saved list);
   - who went: the group chat's members, Dana, Sofia and Rafael; the chat settles it, no model; Theo is not in it.
2. **How it's built** (the pipeline as one strip, counts at each stage on the persona, PRISMA-style): 16 sources →
   connectors (read-only, credentials redacted, resumable) → records in Postgres → spine (people, conversations,
   events, files from metadata) → identities → threads → organizations and placement → checks → one atomic publish →
   graph and search index → explorer, search, Ask, briefings, MCP.
3. **Who is who** (identity resolution): two addresses merge only on corroboration (correspondents they share,
   weighted by how rare; the same organisation's domain; contact cards and LinkedIn tying a number or profile to an
   address), never on a name alone. Dana: school address, personal address, LinkedIn profile, phone number → one
   person. Alex Chen: two different people, same name → two. Scores: persona 26 of 27 true links, 0 false; Enron F1
   0.95 (228 model-labeled pairs).
4. **Where things belong** (organizations and placement): her resume and LinkedIn give schools, employers and roles
   with dates; each thread goes under what it is (classes under the school, the field trials under the internship
   whose description names them), and trips and the side project stay on their own though their people write from
   the school's domain. 12 of 12 placed right. Figure: the map of Mira's life, drawn from the graph, labelled.
5. **Every link cites its records, and says who checked it**: a link whose own records list the people is settled by
   them (Dana → Lisbon cites the trip chat's days); every other derived link goes to the AI checker (cheap model
   first, the strong one when unsure), re-checked only when its evidence changes; your corrections win forever and
   become the checker's examples.
6. **What a hosted model may read**: everything runs locally; a model is optional; it reads text only from sources you
   opt in to, names only what those records name, counts for the rest; nothing opted in (the default) means no call.
   Figure: the trust boundary, each crossing labelled, with the real prompt about the trip when only mail is opted in
   (13 emails; `{"chat": 17, "calendar": 2, "files": 1, "AI chats": 1, "tasks": 1}` as counts).
7. **Any agent can use it, under the same rule**: the MCP server, 13 read tools (+2 write, off by default); an agent
   answers Mira's question with citations. [STAND-IN A: a real Claude Code session, captured by the teammate.]
8. **Does it work?** Scorecard with n and baselines:
   - persona (answer key by construction): threads 14/14, none twice, 0 records leaked, 12/12 placed, 0 participant
     errors; identities precision 1.00, recall 0.96 (26/27); retrieval recall@10 0.92; the same graph on every rebuild;
   - Enron (public mail): entity resolution F1 0.95; the right email reaches Ask's model for 62 of 70 questions vs 54
     of 70 for search alone; answers hidden in a reply 5/5 vs 0/5 (an earlier Ask, n = 5); declined 12 of 12
     unanswerable;
   - scale: 120,139 emails, killed and resumed to the same graph; search p50 0.46 s; a rebuild with nothing new 32 s.
   - **Still wrong / not yet shown**: one of Mira's identities stays apart (Alex Chen's LinkedIn profile: two people
     share the name, and a name alone never merges); without a model, threads are named by their word and months
     ("Lisbon · Jan–Mar 2025"); Ask's answers on the current pipeline are not yet graded (needs the model key).
9. **Footer**: names (Aadhav Bharadwaj, Joseph [surname: stand-in], Tara Girisaballa, Jason Li, Jessica Van Horne),
   CSDS 395 Senior Project, faculty mentor [stand-in], department [stand-in], CWRU logo [official vector: teammate],
   the repo, data credits (Enron corpus, CMU; the persona is synthetic).

## Stand-ins (all handed to the teammate; each sits exactly where the story needs it)

- A. The agent: Claude Code with Igneous's MCP server on the persona, asked "Who went to Lisbon with me?": the tool
  calls, the answer naming Dana, Sofia and Rafael, the chat citations. (Section 7.)
- B. The app: the explorer opened on Mira, and the Why panel for Dana ↔ the Lisbon trip ("Settled by its records",
  the chat days). (Sections 4–5.) Optionally after a model build, so threads carry model names.
- C. With the Bedrock key: the model-named thread ("Lisbon trip") and Brief me on the trip. (Section 1 caption / 7.)
- D. Header facts: Joseph's surname, faculty mentor, department line; the official CWRU logo file.

## Prose budget and voice

~450–550 words in all, no block over 50 words; headings are claims, not topics; every number carries its corpus and n;
no history of the project's iterations; no data but the persona's and Enron's.
