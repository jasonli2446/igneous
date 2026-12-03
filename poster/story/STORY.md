# The Igneous poster: the story (v4, after the adversarial review; the build spec)

v3 was derived three times independently (`STORY-mine.md`, `derivation-A.md`, `derivation-B.md`) and then attacked
(`REVIEW.md`). v4 adopts the review's fixes: no sentence says more than the code and data do. Craft rules:
`substance/11-visual-craft.md`. Every number is re-queried when its figure is built; the ledger is at the end.

## Ground rules

- **About the project, not an example.** Headings state what Igneous does. Real instances appear inside each
  mechanism's figure, chosen per mechanism. No example is the spine.
- **Medium by content.** Figures where the eye has a task; prose for claims, universals, definitions, reasons;
  callouts in figures. Assertion headings (one sentence, a verb, ≤ 12 words).
- **Present as working; every sentence literally true.** No hedging, no limits section; no "every"/"never" the code
  doesn't guarantee; no unmeasured number; no AI-checker accuracy; no October answer grading; methods stated plainly
  (how answer keys were made) because methods are not hedging.
- **Budget:** ≤ 800 words in all (counted by script, headings and captions included). Body 32–36 pt, claims 60–72 pt,
  title ≥ 120 pt, labels ≥ 24 pt. Rubric: purpose, objectives, significance, methods, audience, independent
  contribution; ~30% visuals, 40% text, 30% space.
- **Words used one way:** "16 sources" = what you can connect; the persona = "6 exports, 12 record types"; the burst
  rule counts "record types"; "chapters (the app calls them projects)"; "knowledge graph" defined once; no "spine",
  "MCP" only as "AI assistants (through the open MCP standard)"; "33 automatic consistency checks".

## The research question and claim (lead)

**Question:** Can a knowledge graph of a person's life be built automatically from the records they already have, on
their own computer, so that what it infers can be traced to records, checked, corrected, and taken back when the
records go?
**Objectives:** find the structure no record states (who is who; the chapters of a life) · bind each inference to its
evidence and to the owner's word · keep the graph consistent as records arrive, change and disappear · let people and
AI assistants use it under one disclosure rule · measure it against answer keys.
**Answer, in one line:** yes; the measured panels below.

## Layout (60 × 40 in landscape; the wireframe fixes the sizes)

```
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│ TITLE: Igneous — A map of your life that shows its work · team · CSDS 395 · mentor · QR       │
├────────────────────┬─────────────────────────────────────────────────────────────────────────┤
│ LEAD               │ HERO: the map — a synthetic student's knowledge graph; links drawn by   │
│ question · why it  │ how they are known (read from a record / inferred); one inferred link   │
│ matters · HOW IT   │ opened to the records it cites and how it was settled                   │
│ WORKS (to scale)   │                                                                         │
├────────────────────┴────────────┬────────────────────────────┬───────────────────────────────┤
│ §1 chapters: three routes + the │ §2 identity: name + one    │ §3 same records, same graph   │
│    14 chapters on a timeline    │    clue, bars vs 0.5 line  │    (deletion before/after)    │
├─────────────────────────────────┼────────────────────────────┼───────────────────────────────┤
│ §4 the life of an inferred link │ §5 one rule for any AI     │ §6 reply links bring the      │
│    (state diagram) + Why panel  │    (three redacted answers)│    answering email (points)   │
├─────────────────────────────────┴────────────────────────────┴───────────────────────────────┤
│ FOOTER: how we measured · closest prior work · team roles · built with · thanks · data note   │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

Visual system (identical in every figure): record types = one categorical palette (chat, email, calendar, files, AI
chats, tasks) + greys for evidence-only types (Maps, My Activity, browsing); links: read from a record = ink/grey,
inferred = one warm accent; settled by its records / checked by AI / your word (right, wrong) = four distinct marks;
dataset tag in each figure's corner.

## Title band
- "Igneous" · **A map of your life that shows its work** · Aadhav Bharadwaj · Joseph Falkenburg (confirm spelling) ·
  Tara Girisaballa · Jason Li · Jessica Van Horne · CSDS 395 Senior Project · Faculty mentor [stand-in] · Department
  [stand-in] · CWRU logo [stand-in] · QR to the repository.

## Lead (prose + figure) — heading: "Your records already hold a map of your life"
- **Prose (≈ 90 words):** the question (above, shortened); one-clause definition: a knowledge graph is dots (people,
  chapters, records) joined by lines saying how they relate. Igneous reads 16 sources you can connect, read-only, into
  one on your own computer. Why it matters: assistants now offer "personal context" inside one company's apps; this map
  spans them, stays on your computer, and shows its work.
- **Figure — how it works, to scale (the synthetic student's build):** 4,013 records (12 record types; credentials
  removed at the door) → **read straight from the records: 9,231 links** (+ 42 stated by LinkedIn, contact cards and the
  owner check) → **inferred by rule stages: 878** (chapters 615 via threads, folders/series/chats 207, workplaces 22,
  same person 21, placements 10, introductions 3) → published together as one graph version → read by the explorer,
  by AI assistants (open MCP standard) and, with a model you opt in, by Ask. A laptop boundary around everything except
  the optional hosted model. Local search index (pieces of text + meaning vectors made on your computer) drawn as a
  side branch. Overline: "99.8% of links cite a record (10,128 of 10,151)."

## Hero (figure) — heading: "One graph of a life, every line traceable to records"
- **Figure: the map.** Drawn from `igneous_persona_poster`: you at the centre; Lakeshore University with its 9 classes;
  Northwind Robotics (its hiring chapter) with the intern and engineer roles, Heron under the intern role; Harbor Street
  Coffee; trips and the side project under nothing; the people who took part around their chapters. Line style: read
  from a record (ink) vs inferred (accent). Node size: records per chapter / closeness per person.
- **One inferred link opened** (callout): "Dana Kimura took part in the Iceland trip" → settled by its own records:
  she is a member of the trip's group chat (N chat days, its records listed with type and date) → shown in the app's
  "Why?" panel (stand-in B) → your "right" or "wrong" is final. A second, contrasting callout: "Ama is mentioned in it,
  not part of it."
- **Caption (≈ 40 words):** what the colours mean; dataset tag "Synthetic student · 2 years · 6 exports · 4,013 records
  · AI model off"; "Nothing was configured: no categories, tags or per-person rules."

## §1 Chapters (figure + prose) — heading: "A chapter is a name your records keep using"
- **Figure, two parts.** (a) Three small multiples, same axes, dots = things naming the term (a weekly series counts
  once), coloured by record type, the 60-day window and the 3×-background line: Heron (a burst: 23 things from 5 record
  types in one window); Northwind (291 records but 29 things: the daily standup counts once, so the hiring burst
  survives); Tidepool (steady 583 days, never a burst; its name comes from her LinkedIn projects). Each captioned with
  its route. (b) The 14 chapters on a time axis (fixed bar height, record count as a label), marked by route (burst 4 ·
  course code in titles 9 · LinkedIn 1), grouped by placement (school · employer · under nothing).
- **Words:** the rule with both clauses ("≥ 3× its own usual rate, or half of all its mentions, across ≥ 3 record types
  within 60 days"); recurring names (course codes, calendar series, group chats, repositories); "one real thing, one
  node: a trip's chat, folder and calendar series fold into it". Bridge: "a peak above its own background, confirmed in
  independent channels".
- **Result:** "All 14 answer-key entries found (11 chapters, the school, two roles), none twice; 12 of 12 placed (7
  inferred, 2 read from LinkedIn, 3 correctly under nothing); 0 errors in who took part. Re-generated twice with other
  dates and everyday noise: the same. AI model off."

## §2 Identity (figure + prose) — heading: "Two addresses never merge on a name alone"
- **Figure, two parts.** (a) Bars from 0 against the 0.5 line, each "the same name + one clue": name alone 0.40 ✗ ·
  + same mail domain 0.55 ✓ · + same user name before the @ 0.76 ✓ · + rare correspondents in common 0.85 ✓; and a
  separate rung: a phone or LinkedIn profile + a name no one else in your records has → 0.80 ✓; "Alex Chen" has three
  bearers → joins neither. (b) The cluster check: "M Smith" scores 0.57 with Mike Smith but has already joined Mark Smith,
  so the bridge is refused (dashed) (Enron, six mailboxes).
- **Results (points with intervals, baseline grey, Igneous accent):** Enron, 228 pairs labelled by two AI models (one
  drafts, a stronger one reviews blind): precision 0.955 / recall 0.949 vs matching names 0.975 / 0.728: +35 true pairs
  for +4 false merges. Synthetic student (answer key): precision 1.00 / recall 0.96, where matching names would merge two
  different Alex Chens (precision 0.90).
- **Words:** "In your mail every namesake writes to you, so between two addresses a name needs a second clue. You are
  identified by proof (your account, your sent mail), never by name."

## §3 Consistency (figure + list) — heading: "The same records give the same graph, however they arrive"
- **Figure: deletion before/after** on a real small subgraph (identical layout): a record is deleted; only what it alone
  supported goes; a person named in 200 other records stays. Rule in one line: each node and link built from records
  stores which records support it; one database rule decides what a deleted record takes with it.
- **Four checks as four rows (corpus · date · what was compared):** built one mailbox at a time = all at once (six
  Enron mailboxes, Nov 23, every node and link by key) · a mailbox deleted = never added (same) · a sync and a build
  killed mid-run and resumed = uninterrupted (120,139 emails, Dec 2) · two builds from scratch = identical (synthetic
  student, Dec 3). Plus "checked on every commit by the test suite" and "33 automatic consistency checks: 0 violations on
  the 120,139-email graph (Dec 3)". (Confirm road 2's wording against #203: identity links compared as unordered pairs.)
- **Words:** derived stages publish together in one transaction, so readers keep the previous graph until the new one
  is complete; a paid AI answer is kept even if a build fails. Bridge: "like a state function: the path doesn't matter".

## §4 Accountability (figure + stand-in) — heading: "Rules propose; records and models check; you decide"
- **Figure: the life of an inferred link, a state diagram you can trace:** proposed by a rule → settled by its own
  records (a group chat lists its members; an event, its attendees) → or judged by a fast AI from its cited records:
  keep / drop / unsure → unsure to a stronger AI, then to you → your "right" or "wrong" is final for every automatic
  step; "wrong" blocks the pair under every identity; undo restores exactly; each rebuild replays your word; a deleted
  record takes back what only it supported. One legend sentence names the actors.
- **Instance:** "In the synthetic student's build, 26 'took part' links were settled by their own records, with no
  model." Stand-in B: the app's "Why?" panel for one link.
- **Words:** read vs inferred in one line; "a verdict is asked again only when what the AI read changes"; bridge: "the
  owner's ruling is final and becomes precedent: corrections are shown to the checker as examples".

## §5 Privacy (prose + figure) — heading: "One rule decides what any AI may read"
- **The rule, boxed:** a hosted model or an AI assistant gets text only from sources you opt in, names only where those
  records give them, and of everything else only its shape (counts, dates, types). Search and its index run on your
  computer; every source is read-only. It lives in one module for model calls and one for assistants' answers, and 52
  tests plant private records that must never come through.
- **Figure:** one assistant question answered under three opt-in settings (nothing · email · email + chats), drawn as
  redacted exhibits: text shown, names shown, counts withheld. Bridge: "withheld counts work like a privilege log".

## §6 Answers (figure) — heading: "Following reply links brings the answering email to the model"
- **Figure, two parts.** (a) One real Enron question from the hard set: its words match email A; the answer is in reply
  B, which shares none of them, one link away; drawn as A's rings (replies, its thread, the same two people within
  14 days). (b) Points chart: the 20 reply questions, with vs without the graph's neighbours in the shipped pipeline:
  15 → 20 of 20 (six mailboxes) and 14 → 19 of 20 (120,139 emails); the 5 hardest: 0 → 5 in both.
- **Summary line:** "Overall, the right email reaches the model for 64 of 70 questions, against 56 for meaning search
  alone." **Words:** "An answer must cite the passages it was shown, or it is withheld." Conditions: date, database,
  commit, load (rerun today; verify before print).

## Footer
- **How we measured:** a synthetic student generated with an answer key and imported through the real importers;
  public Enron mail: 82 questions written by an AI model, each kept only if its answer is quoted word for word in its
  email; 228 identity pairs labelled by two AI models; a 120,139-email corpus for scale.
- **Closest prior work:** Thymeflow (CIKM 2016), GraphRAG/LightRAG, platform assistants with personal context.
- **Team** (roles from the plan's epics; team to confirm): Tara Girisaballa (foundation, evaluation), Jason Li
  (connectors), Joseph Falkenburg (graph construction), Aadhav Bharadwaj (retrieval), Jessica Van Horne (explorer and
  Ask).
- **What we built:** 16 read-only sources, a 17-stage pipeline, an MCP server with 15 tools, a 3D explorer; 180
  issues, 134 merged pull requests, 1,001 tests passing.
- **Built with:** Python, FastAPI, PostgreSQL 16 + pgvector, local bge-small embeddings and a MiniLM reranker, Next.js +
  3d-force-graph, MCP; Claude on Amazon Bedrock optional. Data note: no real personal data; synthetic student and public
  Enron mail only. Thanks; mentor and department [stand-ins].

## Number ledger (verify each at build time; ✓ = checked by the review on Dec 3)
- 4,013 records, 12 record types, 6 exports ✓ · 10,151 links: 9,231 spine + 42 stated + 878 inferred ✓ · 10,128 cite ✓ ·
  637 of 637 chapter links cite (review) · inferred by extractor 615/207/22/21/10/3 ✓.
- Persona eval: 14/14 key entries, 0 twice, 0 leaks, 12/12 placed, 0 participant errors ✓; identity P 1.000 R 0.963;
  same name P 0.900 R 1.000 ✓. Seeds 7, 1234: same (README) ✓.
- Bursts: Heron 23 units/5 types; Northwind 291 records/29 units, burst 17 units/4 types; Tidepool 47 units/583 days,
  best window 13 < 14.5 ✓. Routes: 4 burst, 9 course, 1 profile ✓.
- Enron identity: P 0.955 R 0.949 F1 0.952 (150/7/8) vs same name 0.975/0.728/0.833 (115/3/43) ✓; M Smith bridge 0.568
  (refused) ✓ (six mailboxes).
- Ask evidence: 56/61/64 and 54/54/59 ✓; graph ablation 64 vs 59 (six), 59 vs 54 (120k); reply questions 20/15, 19/14;
  hard 5/0 (review run; re-run by me in progress).
- check-graph 33 codes, 0 violations persona and scale ✓. 26 settled by records ✓. 52 policy tests (27 + 25) ✓.
- 180 issues, 134 merged PRs, 1,001 tests, 15 MCP tools, 17 stages ✓.
