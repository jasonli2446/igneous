# Adversarial review of `story/STORY.md` (v3)

Reviewed 2026-12-03 against `main` at 597dd3f, the substance maps, and the shareable databases (read-only). Every
claim below was checked in the code or with a query; the queries and scripts I ran are given with each item, and the
two measurements I made are in the last section. Line numbers `S:n` are lines of `STORY.md`.

Ranked most serious first. Items 1–9 are statements that the code or the data contradict (the team's own standard
calls each a defect). Items 10–14 are density, rubric, identity, audience and craft. Item 15 lists small fixes.

---

## 1. §2's heading is false on the poster's own dataset

**Problem.** "A name alone never makes two people one" (S:116) and "a name needs a second, independent clue"
(S:126-127) contradict the resolver. A phone number, a LinkedIn profile or a name found in text joins another
identity **on its exact full name alone** (score 0.80) whenever no other bearer has that name. On the synthetic
student, **20 of the 21** identity joins the resolver made are exactly that. Only one join (Dana Kimura's two
addresses, 0.628) used a second clue. So the persona result printed under this heading (P 1.00, R 0.96) rests
mostly on the mechanism the heading denies. Separately, the ladder rung "+ same organization 0.55" (S:118) is really
"+ same mail domain": `score()` adds the 0.25 for any shared domain, aol.com and yahoo.com included.

**Evidence.**
- `api/igneous/graph/resolve.py:9-11`: "A phone handle or a name extracted from text has no mail of its own: it
  joins on its exact full name, and only when no other bearer of that name could be the one it means."
- `resolve.py:326, 334-335`: `mention_pair` → `return (0.8 if exact_name else 0.0)`.
- `resolve.py:323`: `same_domain = a.is_email and b.is_email and a.domain == b.domain`, with no
  `PERSONAL_DOMAINS` test. Compare `:354`, where `_same_bearer` does exclude personal domains.
- `api/eval/README.md:206-207` and `:310-311` say this in the project's own words.
- Query on `igneous_persona_poster`: `SELECT confidence, props FROM edges WHERE type='SAME_AS' AND extractor='er'`
  returns 21 rows. 20 are at 0.8 with `shared_peers 0, shared_weight 0, same_domain false`: a LinkedIn profile or a
  phone number joined to an address. The other is at 0.628, with 2 shared correspondents.
- On `igneous_eval_poster`, jhduncan@aol.com ↔ jnduncan@aol.com and mweisblatt@yahoo.com ↔ mgweisblatt@yahoo.com
  merged at 0.55, with `shared_peers 0` and `same_local false`.

**Fix.**
- Heading, true and still sharp: **"Two addresses never merge on a name alone"** (eval README:199 says exactly
  this). Avoid "a name counts only when no one else has it": two addresses still merge on a non-unique name when they
  share correspondents.
- Draw the two-address rungs, then one separate rung: "a phone or LinkedIn profile + a name no one else in your
  records has → 0.80 ✓; 'Alex Chen' has three bearers → joins neither".
- Relabel "+ same organization" as "+ same mail domain".
- Words: "Between two addresses a name needs a second, independent clue … An identity with no mail of its own (a
  phone, a profile) joins on its name only when no one else bears it."

## 2. "Every inference cites its records … is checked" is false, and the story says it three times

**Problem.** The story's ground rule (S:18-20) forbids "every link". The thesis breaks it anyway:
- the claim: "every inference stays bound to its evidence: it cites its records, is checked against them" (S:30-31);
- the lead prose: "Every inference cites its records, answers to a checker and to you" (S:79-80);
- the judge Q&A: "cites records for every link" (S:195-196).

The counts:
- **Synthetic student:** 22 of 878 inferred links cite no record: all 21 same-person joins and one folder→Project link.
- **Six Enron mailboxes:** 1,731 of 1,769 inferred links have no record of their own. That is 1,152 identity joins
  plus 579 reply links inferred from quoted headers or timing. The reply links connect two messages, but they are
  not among the verifier's claims, so nothing ever checks them.
- **"Is checked against them":** in the hero's model-off build, 852 of 878 inferred links were never checked. The 26
  that were checked are "took part" links settled by their own records.

**Evidence.**
- Persona query (citing = `source_item_id`, an `edge_evidence` row with a record, or `spine_edge_support`): 10,128
  of 10,151 links cite a record. The 23 that don't are `er SAME_AS` 21, `self SAME_AS` 1 and `entities PART_OF` 1
  (Folder "apartment" → Project "apartment").
- `graph/derived_invariants.py:18-19`: `derived_edge_unsupported` exempts identity links ("needs none"), so
  check-graph's 0 doesn't mean every inference cites a record.
- `igneous_eval_poster` inferred links by extractor: er 1,152 (all uncited), spine-quoted 450 (all uncited),
  spine-inferred 129 (all uncited), relationship-history 38 (cited).
- `graph/verify.py:47-77`: CLAIMS has no REPLIES_TO.
- `edge_verdicts` on the persona: 17 threads INVOLVED_IN + 9 entities INVOLVED_IN, all `source 'evidence'`, keep.
  The pipeline job reports `verify: calls 0, settled 26`.

**Fix.** Say what is exactly true:
- "Every link into a chapter cites its records (637 of 637), and so does every placement (10 of 10); 99.8% of all
  links do (10,128 of 10,151)." A query of the links into the 14 thread Projects found 637 of 637 citing, and the 10
  backbone placements all cite.
- "Every inferred link can be checked: by the records that settle it, by an AI if you opt one in, and by you."
- Remove "every link" from the Q&A.
- Keep "disappears with its evidence" only in the form "a deleted record takes with it what only it supported".

## 3. The hero's "14 / 14" is not its 14 bars, and four of the key's entries are read from LinkedIn

**Problem.**
- **(a)** The big numeral "14 / 14" sits on 14 bars, but these are different 14s. The key's entries are 11 of the
  bars plus Lakeshore University and the two Northwind roles. Three bars (ENVS 410, PHIL 220, STAT 315) aren't in
  the key. The footnote (S:100-101) has to correct a misreading the layout invites.
- **(b)** "14 of 14 chapters found" (S:99) is wrong in its noun. Three of the key's entries are not chapters: a school
  and two job roles. They are read straight from the LinkedIn export, and the Software Engineer role holds 0 records.
  Tidepool exists in the graph because her LinkedIn project list names it.
- **(c)** "Nobody named or tagged any of them" (S:103) is false for Tidepool and for both roles.
- **(d)** "12 of 12 placed" includes 3 "under nothing" and 2 role placements read from LinkedIn. 7 are inferences.

**Evidence.**
- `api/igneous/persona/gold/threads.json`: Lakeshore University, Northwind Robotics, 2 roles, Lisbon, Iceland,
  6 classes, Heron, Tidepool.
- `persona_eval.py` on `igneous_persona_poster` today: `found 14 of 14, duplicated 0, leaks 0, hierarchy 12/12,
  participant_errors 0`, and the line "Software Engineer found=Software Engineer records=0".
- `thread_registry`: Tidepool `origin profile, pinned`.
- Placement edges: the roles are `PART_OF` Northwind with `extractor profile`, "your LinkedIn: …".

**Fix.**
- Label the numeral for what it counts: "14 of 14 answer-key entries", or lead with "11 of 11 chapters in the key".
- Tick each keyed bar and lane, and outline the three extras.
- Mark how each bar was found (see item 4).
- Replace "Nobody named or tagged any of them" with "Nothing was configured: no categories, tags or per-person rules".
- Give placements as the rules in the callouts, or as "12 of 12 placed (7 inferred, 2 from LinkedIn, 3 correctly
  under nothing)".

## 4. §1 defines a chapter by the burst rule, but only 4 of the 14 chapters were found that way

**Problem.**
- "A chapter is a word that spikes in several kinds of record at once" (S:105) is false for 10 of the hero's 14 bars.
  Nine classes came from course codes in mail and calendar titles, and Tidepool came from LinkedIn. Only Heron,
  Iceland, Lisbon and Northwind are bursts.
- "Tidepool … found instead from the résumé" (S:110) is false. With the model off, the résumé files are never read.
  The profile stage read one document, the LinkedIn export, whose project list names Tidepool.
- The hero callout "classes that left only a calendar series" (S:96) is false. ENVS 410, PHIL 220 and STAT 315 each
  hold a calendar series, one or two note files and a Tasks list. Their placement rule is "a class you took while at
  Lakeshore University".
- The rule has a second density clause (≥ half of all the term's mentions), and Iceland bursts only through it: 13 ≥
  10, while 3× its background is 39.9.

**Evidence.**
- `thread_registry` on `igneous_persona_poster`: 4 rows `origin burst`, 9 `origin name, anchor course`, 1
  `origin profile`.
- `graph/profile.py:190-197`: a résumé is read only by the model; LinkedIn is read without one.
- `llm_cache` holds 0 rows. The pipeline job reports `profile: documents 1, projects 1`. The LinkedIn profile item's
  `projects` = [Tidepool].
- The three extra classes' `PART_OF` members are 1 Event (gcal), 1–2 Files (fs) and 1 Tasks file each.
- Their backbone `why` is "a class you took while at Lakeshore University".
- `graph/threads.py:216` gives both clauses.
- I recomputed the bursts with the code's own functions (`/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/review/bursts.py`, read-only):
  - Heron: 23 units from 5 sources, 2025-05-28…07-03; background 2.83 per 60 days, so 3× = 8.5 ✓.
  - Northwind: 291 records but 29 units, because the 226-occurrence series "Northwind standup (remote)" counts once.
    Burst of 17 units from 4 sources ✓.
  - Tidepool: 47 units over 583 days; background 4.84; best window 13 < 14.5 ✓.

**Fix.**
- Heading true of all 14: **"A chapter is a name your records keep using"**, with three routes drawn: a burst across
  sources (Heron, Northwind), a recurring name such as a course code, and the projects on your LinkedIn (Tidepool).
- Keep the three small multiples, the best figure in the story, and caption each one's route.
- State the rule with both clauses.
- Change "résumé" to "LinkedIn" in S:110 and in the seeds sentence (S:111). Add repositories to that list.
- Hero callout 2 becomes "a class taken while she was at one school goes under that school".

## 5. §6's ladder cannot carry its heading. The measurement that can exists: I ran it today

**Problem.**
- "Answers follow the graph" (S:164) credits the graph. The ladder's middle step adds keywords and the graph together.
- At 120,139 emails that step adds nothing (54 → 54), so the ladder credits the whole gain there to the
  cross-encoder. The README says the same (`api/eval/README.md:375`), and the ablation below shows that is wrong.
- "Answers" invites reading 64 of 70 as answer accuracy. It is evidence recall: whether the answering email is among
  the 8 passages. The shipped Ask's answers have never been graded (`README.md:590`; eval README:67-68).
- The 120k ladder was measured 2026-12-02 at a625bf3 **with uncommitted changes** (`results/2026-12-02-scale.json`
  provenance).

**Evidence.** The ablation in the last section, on the current build: `igneous_eval_poster`, code 597dd3f, which is
identical to 5999d2f under `api/igneous`. It needed no model calls.
- The shipped pipeline **with vs without the graph's neighbours**: 64 vs 59 of 70.
- All five of the gained questions are among the 20 whose answer is in a reply: **20/20 vs 15/20**.
- The five hardest: **5/5 vs 0/5**.
- It reproduces the README's 56 / 61 / 64 exactly.
- At 120,139 emails it reproduces 54 / 54 / 59. There the shipped pipeline with vs without the graph's neighbours
  gives **59 vs 54**, again all on reply questions (19 vs 14 of 20; hard 5 vs 0). The cross-encoder without the graph
  gives 54, no better than dense alone.
- So the graph's contribution is real and measurable in both corpora. The ladder as drawn hides it, and at 120k it
  makes the graph look useless.

**Fix.**
- Heading: **"Following reply links brings the answering email to the model"**.
- The points chart: the 20 reply questions with vs without the graph's neighbours, 15 → 20 of 20 (six mailboxes) and
  14 → 19 of 20 (120,139 emails); the 5 hardest, 0 → 5 in both.
- Then one summary line: "overall 56 → 64 of 70 vs meaning search alone".
- Drop "54 → 54 → 59".
- State the conditions: date, database, commit and load.
- Rerun `/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/review/isolate.py` yourselves, or cite this run, before printing.

## 6. The creation-layer claim names readers that don't read this graph

**Problem.**
- "It builds the graph once, correctly, and the explorer, Ask, any AI agent and other engines read it" (S:32-33)
  and the lead flow's readers "(explorer, Ask, any MCP agent, LightRAG)" (S:86-87) overreach.
- The LightRAG export takes only messages that have MENTIONS edges, and only the model-run extract stage makes
  those. No database here has any, so on the hero's model-off build the export is empty.
- The export carries no chapters, placements or inferred links (#191; draft PR #195 is open). Its entity names also
  bypass the naming rule.
- Ask refuses before it searches when no model is set up. So two of the four readers drawn on the model-off build
  return nothing.
- "Correctly" is not a measurement.

**Evidence.**
- `api/igneous/interop/lightrag.py:28-36`: `EXISTS … e.type = 'MENTIONS'`.
- `lightrag.py:43-77`: names come from `nodes.name` unchecked.
- `rag/qa.py:261-262`: `LLMDisabled` is raised first.
- `SELECT count(*) FROM edges WHERE type IN ('MENTIONS','ABOUT')` returns 0 in all four databases.
- Decision 0002's "done, verified" has no results file.

**Fix.**
- Make the claim with the readers that do read the same graph: "Every reader uses the same graph through the same
  code: the explorer, and any AI agent through the MCP server's 13 read tools, Igneous's own research agent
  included" (`mcp_server.py:1-10`).
- Draw Ask as "with a model you opt in".
- Drop LightRAG from the figure, or footnote it as an export.
- Delete "once, correctly".
- Define "creation layer" in one clause if it appears.

## 7. §3: four roads to "one identical graph signature" that isn't one, partly from older code

**Problem.** The figure implies one graph and one comparison (S:131-135). In fact there are three corpora, three code
versions and three different comparisons:
- **One mailbox at a time = all at once:** six Enron mailboxes, natural keys, 652 = 652 identity links. Measured
  2026-11-23 at 6c5c47d, before migrations 0013–0022 and the spine changes since.
- **A mailbox deleted = never added:** same date and code. In the issue's words, "the only exception is that 4 of 428
  `er` links are stored with their endpoints swapped". So the graphs are not identical.
- **Killed and resumed = uninterrupted:** 120,139 emails, 2026-12-02. Compared by item ids and content hashes for the
  sync, and by "nodes per type, edges per type and stage, identity clusters and chunks" for the build. These are
  counts per type, not key by key.
- **Two builds from scratch = identical:** the synthetic student, by natural keys. An earlier persona (4,648 nodes) on
  2026-12-02, and the README says the same of the current persona on 12-03.

By the team's rule, roads 1–2 are measurements of older code presented as current.

Three more problems:
- The heading "The graph is exactly what its records support" (S:130) claims more than path-independence shows. Your
  corrections and the name-only identity joins are not record support.
- The panel label "Correct under change" claims correctness where the evidence shows consistency.
- The four roads fail the bullet test: as a list of four equalities, nothing is lost.

**Evidence.**
- Issue #203 comment of 2026-11-23 (jmf277) and PR #223's "Verified".
- `api/eval/README.md:381-389`.
- Issue #84 comment of 2026-12-02 ("4,648 nodes, 12,046 links").
- `api/eval/README.md:276-277` ("A second build from scratch gives the same graph too").

**Fix.**
- Heading: **"The same records give the same graph, however they arrive"**. The state-function bridge (S:138-139)
  then fits exactly.
- Make the deletion before/after the figure: it passes the finger test.
- List the four roads in four rows: corpus · date · what was compared. Write the deletion as "the same graph
  (identity links compared as unordered pairs)".
- Or rerun roads 1–2 at 597dd3f on scratch copies of the six-mailbox build before calling them current. The spine
  takes about 60 s per build.
- Drop "(different hash seeds)": it is jargon to this audience.
- Rename the panel "Consistent under change".

## 8. §5 states an outcome where the code states a rule; its figure (a) misleads

**Problem.**
- "An AI sees what your chosen records show; the rest is a count" (S:153) is a universal about outcomes, and the
  code has known exceptions:
  - The verifier's same-person prompt writes each identity's key. Under an email-only opt-in, 19 of the 20 persona
    same-person prompts would carry phone numbers or LinkedIn slugs that only the contacts and LinkedIn exports hold
    (map 07 L2: probe5, probe8).
  - Contact names are written into iMessage chunk text before the boundary (L3).
  - Summaries use display labels (L4).
  - The LightRAG export writes names unchecked (L5).
- By design, more than counts passes: "Ids, types, categories, dates and counts … pass". With nothing opted in, MCP
  still reports a node's dates, its sources and pair counts (L7).
- Figure (a) (S:158-159) shows the persona's source mix, not a mechanism. "34% of names" means 34% of all nodes,
  mostly messages and email threads. Email alone makes **65 of 81 people (80%)** nameable, which is the number a
  privacy reader cares about.

**Evidence.**
- `graph/verify.py:173` (`identifier {n[0]}`).
- `disclosure.py:13`.
- `substance/07-agents-privacy.md` §5 V5 table (rows Person 65/81) and §6 L2–L8.

**Fix.**
- State the rule as a rule, with where it lives and how it is tested: "The rule: a hosted model or an AI agent gets
  text only from sources you opt in, names only where those records give them, and of everything else only its
  shape: counts, dates, types. It lives in one module for model calls (`llm.py`) and one for agent answers
  (`disclosure.py`), and 52 tests plant private records that must never come through" (27 in
  `tests/test_model_policy.py`, 25 in `tests/test_mcp_policy.py`).
- Don't write "every prompt obeys it": the verifier's identity keys (above) are the counterexample.
- Heading: **"One rule decides what any AI may read"**.
- Cut figure (a), or reduce it to one line about people ("email alone: 22% of records, 65 of 81 people"). Keep (b),
  the redacted exhibits.

## 9. The lead figure gives the spine all 10,151 links and can't draw "checks" to scale honestly

**Problem.** "4,013 records → the spine, no model → 10,151 links: 9,273 read … 878 inferred" (S:83-84) attributes
every link to the spine. The links come from three places:

| Made by | Links | Breakdown |
|---|---|---|
| The spine | 9,231 | |
| LinkedIn, contact cards and the owner check | 42 stated | linkedin 33, profile 5, contacts 3, self 1 |
| Six rule stages | 878 inferred | threads 615, entities 207, organizations 22, er 21, backbone 10, relationship-history 3 |

The next stage, "→ checks (its records → AI → you)", sits in a figure drawn to scale from the model-off build:

| How a link was checked | Links |
|---|---|
| Settled by its own records | 26 |
| By an AI | 0 |
| By you | 0 |
| Never checked | 852 |

Running all 878 through "checks" would be false. Drawing 26 tells the lead's reader that 97% are unchecked.

The figure is also missing two things the later panels depend on:
- chunk and embed into the local search index, which §6 needs;
- the computer's boundary, with the optional model outside it, which §5 needs.

**Evidence.** On the persona, `SELECT extractor, type, count(*) FROM edges GROUP BY 1,2`. The verify job result:
`calls 0, settled 26`.

**Fix.**
- Draw two stage groups with their counts: "read straight from records: 9,231 (+42 stated by LinkedIn and contacts)"
  and "inferred by rule stages: 878". Then "published as one version", then the readers.
- Leave the checker to §4, and give the persona's honest instance there: "26 'took part' links settled by their own
  records, with no model".
- Draw the laptop boundary around everything except the optional model.

## 10. Density: about twice the story's own budget

**Problem.** The budget is 650–800 words (S:22), and the craft map's is 500–800 (`substance/11-visual-craft.md`
§6.2). The parts' descriptions come to about **1,540 words**, nearly all of it planned poster text, before axis labels.

They also plan about **17 figure units**:
- the lead flow;
- the hero: river, bars, lanes, 4 callouts, result strip;
- §1: three multiples;
- §2: ladder, cluster and results chart;
- §3: four roads and a before/after;
- §4: state diagram and screenshot;
- §5: boxed rule, bar chart, three exhibits, and an optional screenshot;
- §6: rings, query funnel and points chart;
- a five-part footer.

At 60 × 40 in the six panels are about 20 × 10 in each. After a two-line 66-pt heading (about 2 in), a panel holds
one figure and about 60 words at 32 pt. The rubric's 30% blank space can't survive this plan.

**Fix: cut in this order.**
1. §5(a) bar.
2. §3's four-roads figure, which becomes a four-line list (item 7).
3. §2 down to one figure: the cluster with its refused bridge, with the ladder as a formula line or as edge labels.
4. §6(b) query funnel, which becomes one sentence. Use the ablation points (item 5).
5. Stand-in A.
6. The hero's person dots and stacked source fills.
7. Fold "Built with" into the lead figure's labels.
8. §1's "Numbers" line, which repeats the hero.

Count the final text with a script and hold it to 800 words or fewer, including headings, callouts and captions.

## 11. Rubric gaps: hypothesis, objectives, independent contribution, methods

**Problem and fix.**
- **No research question, hypothesis or objectives** (rubric items "research purpose or hypothesis" and "objectives
  clearly communicated").
  - Open the lead with one question, e.g. "Can a personal knowledge graph be built from the records people already
    have, with nothing configured, so that every inference can be traced, checked, corrected and retracted?"
  - Follow it with three objectives mapped to the panels: found (§1–2), bound to evidence (§3–4), private (§5),
    useful (§6).
- **No evidence of independent contribution.** Add one line: who built what.
  - The epics name the owners: Tara Girisaballa, foundation (#1) and interop and evaluation (#6); Jason Li, connectors
    (#2); Joseph, graph construction (#3); Aadhav Bharadwaj, retrieval (#4); Jessica Van Horne, explorer and Ask UI
    (#5).
  - The team must confirm the line.
  - Presenters should be ready to explain how they worked: 86 of the 134 merged PRs carry a Claude Code attribution,
    and CLAUDE.md sets out the parallel-session process.
- **Methods conditions are missing.** Stating them isn't hedging; the professor's rule forbids a limitations section,
  not methods.
  - The 82 Enron questions were written by a model and kept only if the answer is quoted verbatim in the gold email.
    They are not hand-checked (eval README:23-30; #190 open).
  - The 228 identity pairs were sampled across the resolver's score range (¼ low, ½ middle, ¼ high; eval
    README:156), so precision and recall are on that sample.
  - The 0.5 threshold, the pool of 16 and the 1,000 characters were chosen on these same sets.
  - The persona and its key were developed alongside the pipeline (the generator changed in 0c55e34 on 12-03).
  - None of these numbers is held out; never imply otherwise.

## 12. Identity: no picture of the graph, and the hero still reads as a demo

**Problem.**
- The title promises "a map", but no knowledge graph is drawn anywhere. The explorer appears only in a footer list
  and a stand-in.
- The largest element is one synthetic person's timeline of chapters: the output of 4 of the 17 stages (profile,
  threads, entities, backbone). So the 3-second layer (title, hero and headings) reads "an app that finds the chapters of a student's
  life". That is close to the demo framing the team rejected.
- The project's technical identity sits in the smaller lead figure: most of the graph read straight from records,
  the rest inferred and bound to evidence, one published version, one graph for every reader.

**Fix, either of:**
- **(a)** Make the to-scale records → graph figure the hero: the river of records as its base, the read links and
  inferred links above it, the 14 chapters as its top layer. The chapter lanes then move into §1 as the result of its
  three routes.
- **(b)** Keep the hero, but give it an assertion heading about the system ("With no model and nothing configured,
  Igneous recovered every chapter in the answer key"). Then add one real rendering of the graph to the lead: the
  explorer's view of the persona, or a drawn subgraph with the owner, people, a chapter, the school and the employer,
  with read and inferred links.

## 13. Terminology and audience

- **"Kind" means four things on one poster.**

  | Where | What it counts |
  |---|---|
  | "16 kinds of source" (S:77) | Sources-page entries |
  | "12 sources" (S:83) | stored record types; one Takeout import writes six |
  | "5 kinds" (S:108) | distinct record types, which the burst rule counts (`threads.py:76, 206-215`) |
  | The palette (S:60) | six colours plus greys |

  A judge reads "12 sources" as 12 of the 16. Fix: "16 sources" is what you connect. The persona is "6 exports, 12
  record types". §1 says "from 5 different sources". The palette is "kinds of record".
- **Undefined terms for a chemistry or law judge:** knowledge graph, spine, MCP, LightRAG, cross-encoder, embeddings,
  F1/P/R, hash seeds, invariants, transaction, derived stage, background rate. Fixes:
  - Define "knowledge graph" in one clause: dots for people, chapters and records; lines for how they relate.
  - "spine" → "read straight from records".
  - "MCP agent" → "an AI assistant (through the open MCP standard)".
  - "cross-encoder" → "a small local model that rereads each passage with the question".
  - Lead with "+35 true pairs for +4 false merges" and define F1 or drop it.
  - Cut "hash seeds".
  - "33 invariants" → "33 automatic consistency checks".
- **"Chapter" is a word only the poster uses.** The app calls them Projects; the code calls them threads. Stand-in B's
  Why panel will say "Project". Add one clause: "chapters (the app calls them projects)".

## 14. Figure craft

- **§2 ladder:** the rungs are alternatives, not cumulative. Cumulatively the scores would be 0.40 → 0.55 → 0.91
  (+ mailbox name) → 1.00 (+ correspondents). Draw four bars from 0, each "name + one clue", against the 0.5 line.
  "Same mailbox name" → "same user name before the @".
- **Hero:** too many encodings for a 3-second element: x-span, height ∝ records, stacked source fills, four lanes
  (one empty), outlined extras, optional dots, and a river.
  - Height ∝ records on a bar as wide as its span makes area = span × records. Tidepool (583 days × 57 records) would
    dominate, though it is the steadiest chapter.
  - Use a fixed height with the record count as a label.
  - Drop the stacked fills: the river already shows the source mix.
  - Drop or label the empty Harbor Street Coffee lane ("a job; no chapter").
- **§3 four roads** fail the bullet test (item 7). **§5(a)** embodies no mechanism (item 8). **§6(b)** duplicates
  the lead flow (item 5).
- **"Points with intervals":** Wilson intervals suit P, R and the 70-question shares. F1 has none: show P and R, or
  bootstrap F1.

## 15. Small fixes (verify before print)

- **Joseph's surname:** STORY and NOTES say "Falkenburg"; epic #3's body says "**Owner:** Joseph Falkenberg".
  Confirm with Joseph.
- **"one map across all of them"** (S:80-81): it reads Google, Apple's Mac apps, OpenAI and Anthropic exports,
  LinkedIn and GitHub, not every vendor. Write "across those walls" or "across vendors".
- **§3's "How" sentence** (S:136-137), "each node and link stores the records that support it and what each
  contributes", is true only of what the spine builds. Inferred links store the records they cite; identity joins
  store none.
- **§2(b) mixes corpora.** Kenneth Lay's 13 identities and 40 links (0.55–1.0) are on six mailboxes ✓. The
  "L Taylor" refusal happens only at 120,139 emails: in `igneous_scale`, l..taylor ↔ larry.taylor is stored at 0.507
  and the clusters stay apart. On six mailboxes L Taylor has no link to Larry. Either tag that part
  "Enron · 10 mailboxes", or use the six mailboxes' own refused bridge: mike.smith@ ↔ m..smith@ (0.568), refused
  because M Smith already joined Mark Smith (0.606).
- **Hero river "all 4,013 records"** (S:91): 12 LinkedIn records are dated before Aug 2024 and 9 have no date. Write
  "3,992 dated records", or extend the axis.
- **"two other random seeds"** (S:99, S:176): the README says "the same life with other times and everyday noise".
  Write "re-generated twice with other dates and everyday noise", so no one assumes three different people.
- **"threads stage 2.5 s"** (S:114) needs its conditions (4 cores, load), per CLAUDE.md.
- **"three answer keys … 120,139 emails for scale"** (S:175-176): the scale corpus has no key of its own; it reuses
  the Enron questions. Write "two answer keys, and a 120,139-email corpus for scale".
- **"16 read-only connectors"** (S:181): 5 of the 16 are export importers. Write "16 read-only sources".
- **Scale ladder provenance:** 2026-12-02 at a625bf3 plus uncommitted changes. Since then the retrieval code changed
  only the correspondents query (`git diff a625bf3 597dd3f -- api/igneous/rag/qa.py`). My rerun at 597dd3f reproduces
  54 / 54 / 59 exactly (last section), so cite the rerun with today's date.
- **check-graph on 124,858 nodes:** `igneous_scale` is at migration 0021 (head is 0022). Its graph was last built
  2026-12-02 23:03. The 0-violation run was on 12-03, with 597dd3f's checks. Give the dates.
- **Readability:** "a person 200 other records mention stays" (S:135) is hard to parse at poster size. Write "a person
  named in 200 other records stays".
- **Spelling:** pick "résumé" or "resume" (the app says "resume") and use it everywhere.
- **Stand-in screenshots** must come from `igneous_persona_poster`. Put that in the handoff note, since the data note
  promises no real personal data.

---

## What checks out (no need to re-verify)

- **The persona's records:** 4,013 records in 12 record types (`igneous_persona_poster`).
- **The persona's links:** 10,151 links, 9,273 stated and 878 inferred. The eight-way split of the 878 is exact: 334,
  249, 197, 42, 22, 21, 10, 3. 10,128 of the links cite a record.
- **The persona eval,** rerun today: 14/14, none twice, no leaks, 12/12, 0 participant errors. Clusters P 1.000,
  R 0.963 (36 pairs); same name P 0.900, R 1.000; recall@10 0.923 / 0.923 / 0.846.
- **Enron identity,** rerun today on `igneous_eval_poster`: clusters P 0.955, R 0.949, F1 0.952 (150 / 7 / 8);
  same name 0.975 / 0.728 / 0.833 (115 / 3 / 43). That is +35 true pairs for +4 false merges.
- **Kenneth Lay:** 13 identities joined by 40 links, scores 0.55–1.0.
- **Burst numbers** for Heron, Northwind and Tidepool (item 4).
- **The Ask ladder:** 56 / 61 / 64 of 70 on six mailboxes, and 54 / 54 / 59 at 120k. Both are the right configs in the
  right order (dense → hybrid + graph → + cross-encoder) and reproduce today.
- **/search p50** 0.461 s at 120k, load 3.1–3.3 on 4 CPUs.
- **check-graph:** 33 violation codes; 0 on `igneous_persona_poster` (0.3 s) and on `igneous_scale` (14.3 s).
- **Threads stage:** 2.5 s on the persona.
- **Opt-in record shares:** 21.9% / 79.2% / 98.2% / 100%.
- **Counts:** 180 issues, 134 merged PRs, 1,001 tests passing, 15 MCP tools, 17 stages.

## Measurements made for this review

**Ask's evidence, isolating the graph.**
- Script: `/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/review/isolate.py <db>`, run from `/home/user/igneous/api` with `uv run --offline python`; read-only session, `IGNEOUS_LLM_SOURCES=email`,
  `IGNEOUS_LLM_ENABLED=false`, no model calls.
- Date: 2026-12-03, at 597dd3f. `api/igneous` is identical to 5999d2f.
- Machine: 4 CPUs, load 1.3–2.6.
- Questions: the 70 answerable gold questions, of which 20 are multi-hop and 5 of those are the hard ones.
- "Full minus neighbours" is the shipped pipeline with graph expansion returning nothing. That isolates the graph.

| Config | Six mailboxes: all / multi-hop / hard | 120,139 emails: all / multi-hop / hard |
|---|---|---|
| Dense, no graph (baseline) | 56 / 15 / 0 | 54 / 14 / 0 |
| Hybrid, no graph | 57 / 13 / 0 | 51 / 12 / 0 |
| Dense + graph | 58 / 18 / 3 | 58 / 18 / 3 |
| Hybrid + graph (README "graph") | 61 / 18 / 4 | 54 / 17 / 4 |
| Full minus graph neighbours | 59 / 15 / 0 | 54 / 14 / 0 |
| **Full (as shipped)** | **64 / 20 / 5** | **59 / 19 / 5** |

**What the table shows.**
- The current code reproduces every published ladder number: 56 / 61 / 64 and 54 / 54 / 59.
- In the shipped pipeline, removing the graph's neighbours costs 5 of 70 in both corpora. All five are reply
  questions: 20 → 15 and 19 → 14 of 20. The hard ones fall from 5 to 0 of 5.
- At 120k the cross-encoder without the graph gains nothing over dense alone (54 = 54). So the README's sentence "at
  this size the cross-encoder is what keeps Ask's evidence ahead" (`api/eval/README.md:375`) misattributes the gain.
  It takes both: the graph brings the reply in, and the cross-encoder ranks it into the 8.

Per-question results: `/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/review/isolate-igneous_eval_poster.json` and `/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/review/isolate-igneous_scale.json`.

**Persona.** `eval/persona_eval.py` on `igneous_persona_poster`, and `/tmp/claude-0/-home-user-igneous/d2958df3-4ecf-5eb3-b8cf-1e52d96e4c2e/scratchpad/review/bursts.py` (bursts recomputed
with `graph/threads.py`'s own functions).

**Identity.** `eval/er_labels.py score` on `igneous_eval_poster`.
