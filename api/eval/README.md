# Evaluation

Every measurement here is reproducible on a fresh build of its corpus. Ask and entity resolution run on the
six-mailbox Enron baseline, the threads and identities on the synthetic persona, and the scale test on ten mailboxes.
The gold records and the labeled pairs are keyed by stable ids, never by database row ids, so they score the same on
any build. `runs/2026-12-03/` keeps the scripts that took the 2026-12-03 measurements on a shared machine: the paid
Ask and grading runs, the rebuild and explorer timings with their load gate, the passage comparison between two
commits, and the list of gold questions to check by hand. Each sets `ROOT` to this checkout and needs `SCRATCH`, a
folder for logs; the paid ones read the model key as Igneous does (`igneous connect claude-api`, or
`ANTHROPIC_API_KEY`).

## The corpus

```bash
make enron                      # download the mailboxes into data/ (once)
make baseline EXTRACT=0         # sync lay-k skilling-j allen-p arnold-j delainey-d lavorato-j, then the pipeline
```

That is 26,259 emails (13,902 messages after duplicate copies merge). On a 4-core machine the sync took 104 seconds
and the spine, self and resolve stages 46 (2026-12-02); embedding takes most of the time (about 45 minutes on CPU).
`EXTRACT=0` skips the extract stage; with nothing opted in to a model (`IGNEOUS_LLM_SOURCES` empty), the build makes
no model call at all.

## Ask

`questions.jsonl` holds 82 questions: 50 single-email, 15 multi-hop (asked in terms of email A, answered only by a
reply B in the same thread), 5 hard multi-hop and 12 unanswerable. A hard multi-hop question comes from a verified
reply pair (REPLIES_TO from quoted headers) and is kept only if dense search finds the parent email but not the reply
that holds the answer, so answering it requires following the graph edge. `make_gold.py` generated the set from the
corpus and kept a question only if its answer quote appears verbatim in its gold email. **Spot-check by hand before
the final report**: generated questions can be oddly specific.

Each answerable question names its gold email (and, for multi-hop, its bridge email A) by key: the source, the
external id (the maildir path) and the content fingerprint (`gold.py`). At run time a key resolves to every copy of
that email in the database, since Enron files one message in several folders. Every key in the set resolves on a
fresh build, and each answer quote is in its gold email there.

```bash
uv run python eval/run_eval.py --no-qa                    # retrieval only: free, no model calls
IGNEOUS_LLM_SOURCES=email uv run python eval/run_eval.py  # + Ask, full and baseline configs
uv run python eval/run_eval.py --configs full,graph,baseline   # + the graph without the cross-encoder
uv run python eval/run_eval.py --score eval/results/2026-12-03-answers.jsonl   # rescore saved answers
uv run python eval/grade_ab.py eval/results/2026-12-03-answers.jsonl   # blind A/B grades of the answers, by a model
```

What each number means:

- **recall@10**: the share of answerable questions with a gold email among the top 10 passages, per search mode, with
  no question filters (the index alone).
- **cited_gold**: the share of answerable questions that Ask answered (`answerable: true`) citing a gold email. An
  abstention never counts, even if the model listed a gold email.
- **abstention**: the share of unanswerable questions Ask declined (`answerable: false`).
- **p50 / p95**: latency of the whole answer, retrieval and model call.

The configs: **full** is Ask as it ships (hybrid retrieval, graph expansion, the cross-encoder keeps the best 8
passages); **graph** is the same without the cross-encoder (retrieval order, 3 of the 8 places held for graph
neighbours); **baseline** is dense retrieval only, 8 passages, no graph.

Cost: Ask makes one call on the main model per question and config that finds any evidence, at most 164 for full and
baseline (246 with all three). Reading filters out of the questions takes at most one cheap-model call per question
the first time, cached after. `grade_ab.py` makes one call on Claude Opus 5.5 per question and pair of configs whose
answers differ, each cached in the database it runs on. Ask, `grade_ab.py`, `make_gold.py` and `er_labels.py
draft|review` send records to the model, so they run only when every source in the database is opted in
(`IGNEOUS_LLM_SOURCES=email` on the Enron database); otherwise they stop and say which aren't.

`results/<date>.json` records the numbers and what produced them: the commit, the database and its corpus, the
models, and the settings. `results/<date>-answers.jsonl` holds every config's answer to each question, its citations
as keys, for `--score` and for `grade_ab.py`, which writes `results/<date>-ab.json`: each verdict, which answer the
grader read first, its reason, and the tally.

### Results

Measured 2026-12-03 with `run_eval.py --configs full,graph,baseline` at main `35df7ac`, on a copy of the six-mailbox
build (`igneous_eval_poster`, migrated to 0023 and rebuilt with the model off at that commit), through the Claude API:
the answers by Claude Sonnet 5.5, the filters questions state by Claude Haiku 4.5 (`results/2026-12-03.json`,
`results/2026-12-03-answers.jsonl`). On main at `5cd0095` Ask shows the model the same passages, in the same order,
for every question in every config (compared one by one, with the model off), and its prompt is unchanged, so these
answers stand for that commit too.

| | full (hybrid + graph + cross-encoder) | graph (no cross-encoder) | baseline (dense, no graph) |
|---|---|---|---|
| answered citing a gold email, all answerable (70) | **0.857** (60) | 0.786 (55) | 0.743 (52) |
| ... single-email (50) | 0.84 | 0.78 | 0.76 |
| ... multi-hop (15) | 0.93 | 0.87 | 0.93 |
| ... **hard multi-hop** (5) | **4/5** | 3/5 | **0/5** |
| abstains on unanswerable (12) | 1.00 | 1.00 | 1.00 |
| p50 / p95 latency, the whole answer | 3.77 s / 5.10 s | 2.00 s / 3.07 s | 1.77 s / 2.68 s |
| evidence recall (a gold email among the passages the model sees) | 0.914 | 0.871 | 0.800 |
| recall@10 of its search mode | 0.843 (hybrid) | 0.843 (hybrid) | 0.829 (dense) |

The run made 237 calls to the main model and 69 to the cheap one. Three unanswerable questions name a year no record
has (2005, 2007 and 2012), so in every config Ask found no evidence and declined without a call. The 4-core machine was
shared with other jobs: the load average was 1.3 when the run started, 1.3 to 5.0 while it measured the evidence (its
own cross-encoder among that), and 0.4 to 4.4 (mean 2.1) while it asked, highest during the full config, which ran
first. Lexical recall@10 was 0.400.

How to read it:
- **The graph** answers 8 more of the 70 questions from the email that holds the answer (0.857 against 0.743, +15%
  relative; every question the baseline answers so, full does too), and the hard multi-hop questions, whose answer
  only a reply link reaches, 4 of 5 against none. Only 5
  questions passed the "needs the hop" filter, so n=5 is small, and model answers vary by several points from run to
  run on the same questions: treat differences under about 5 points as noise.
- **The cross-encoder** (full against graph) shows the model a gold email for 3 more questions (evidence recall 0.914
  against 0.871), and Ask answers 5 more citing one (3 single-email, 1 multi-hop, 1 hard multi-hop; none the other
  way): 7 points, more than the noise. Finding the evidence took 1.24 s against 0.46 s at p50 (2.42 s against 1.08 s at p95), at a load
  of 1.3 to 5.0. The graded answers below are otherwise as good either way. It stays on: what it buys is answers that
  cite the record they come from. `IGNEOUS_RERANKER_ENABLED=false` trades that for sub-second retrieval.

### Answer quality, graded blind by a model

`grade_ab.py` shows a grader each gold question, a reference and two configs' answers. The reference is the gold
email's answer quote, or for an unanswerable question that the archive doesn't hold the answer. The answers come
without their citation markers, in an order drawn per question (seed 0), and nothing says which config wrote which.
The grader says which answer is better, judging correctness first, then completeness, then clarity, or that they
tie. **The grader is a model, Claude Opus 5.5, not a person**: a stronger model than the one that wrote the answers.

Graded 2026-12-03 at `5a1941d`, through the Claude API (`results/2026-12-03-ab.json`): 146 calls, and 18 pairs of
identical answers tied without one. Each row counts the 82 gold questions:

| Pair | Questions | First config better | Second better | Tie | Sign test p |
|---|---|---|---|---|---|
| **full against baseline** | all | 11 | 8 | 63 | 0.65 |
| | single-email (50) | 5 | 5 | 40 | 1.00 |
| | multi-hop (15) | 1 | 3 | 11 | 0.63 |
| | **hard multi-hop (5)** | **5** | 0 | 0 | 0.06 |
| | unanswerable (12) | 0 | 0 | 12 | 1.00 |
| **full against graph** | all | 12 | 10 | 60 | 0.83 |
| | single-email (50) | 9 | 6 | 35 | 0.61 |
| | multi-hop (15) | 2 | 2 | 11 | 1.00 |
| | hard multi-hop (5) | 1 | 0 | 4 | 1.00 |
| | unanswerable (12) | 0 | 2 | 10 | 0.50 |

Most answers are as good either way: where both configs found the answer, or both declined, the grader calls a tie.
Where they differ, full and the baseline are as likely as not to be better (11 against 8, p 0.65), except on the
hard multi-hop questions, where full is better all five times. Full and graph split 12 against 10. The sign test
counts each question one config won as a coin flip if the two were equally good, ties left out. The answer the grader
read first won 11 of the 19 pairs one side won against the baseline, and 12 of 22 against graph: no sign of a bias
for either position.

### What Ask shows the model, and how long finding it takes

Measured 2026-11-23 on the six-mailbox baseline built with main at `16494f3` (`results/2026-11-23.json`, commit
`877e045`, no model calls). Recall@10 on this build: 0.814 hybrid, 0.800 dense, 0.414 lexical; on the 20 multi-hop
questions 0.65 hybrid, 0.75 dense. **Evidence recall** is the share of the 70 answerable questions with a gold email
among the passages Ask would show the model (`qa.gather`); the seconds are for finding them, before any model call.

| Ask's evidence | evidence recall | p50 / p95 |
|---|---|---|
| hybrid + graph + cross-encoder, pool 8 | 0.871 | 1.55 s / 3.81 s |
| hybrid + graph + cross-encoder, **pool 16 (default)** | **0.886** | 3.04 s / 5.17 s |
| hybrid + graph + cross-encoder, pool 24 | 0.886 | 5.38 s / 8.00 s |
| hybrid + graph + cross-encoder, pool 32 | 0.886 | 4.53 s / 9.41 s |
| hybrid + graph, no cross-encoder (graph slots), any pool | 0.871 | 0.42 s / 1.02 s |
| dense only, no graph (the baseline) | 0.771 | 0.04 s / 0.06 s |

How the defaults follow: a pool of 16 finds every gold email 24 and 32 find, at about half their p95, so it is
`IGNEOUS_RERANKER_POOL_SIZE`'s default. On that build the cross-encoder added one question of 70 over the graph slots,
at about seven times the time; what it adds to the answers is in Results above. The graph itself is worth ten
questions over the baseline. These timings were taken while other jobs kept the 4-core machine at a load of about 6 to
8: an idle machine is faster, the ratios hold. Retrieval has changed since this sweep, so read it for how recall and
time grow with the pool, not for today's values.

Today's are in Results above, measured with Ask's run at `35df7ac` (`results/2026-12-03.json`, the same passages at
`5cd0095`): with the defaults (hybrid, graph and cross-encoder, pool 16) Ask's evidence holds a gold email for 64 of
the 70 questions (0.914, p50 / p95 1.24 / 2.42 s), 61 without the cross-encoder (0.871, 0.46 / 1.08 s) and 56 for
dense search alone with no graph (0.800, 0.07 / 0.10 s), at a load of 1.3 to 5.0. Recall@10 on that build is 0.843
hybrid, 0.829 dense and 0.400 lexical; on the multi-hop questions 0.65 hybrid and 0.75 dense. Rerun with
`IGNEOUS_LLM_SOURCES=email uv run python eval/run_eval.py --no-qa --pools 16`.

The cross-encoder reads the first 1,000 characters of each passage (`rerank.SCORED_CHARS`): the title every chunk
opens with and the start of its text. Reading only 600, 1,000 or 1,500 characters chose evidence with the same recall
(0.886) as reading whole passages (about 1,400 characters on average), and the cross-encoder took 20 to 60% less time
at the same machine load. Rerun with
`IGNEOUS_LLM_SOURCES=email uv run python eval/run_eval.py --no-qa --pools 8,16,24,32`.

### Dense retrieval is exact

Dense search compares the query with every vector the filters let through (`search.dense`). Every ranking puts equal
scores in chunk id order: lexical, dense, their fusion and the cut at k, as graph expansion already did. The
cross-encoder keeps the order of its pool for equal scores. A build numbers chunks in the order it stores them, and a
rebuild of the same data repeats that order, so two builds of the same records give the same results. An HNSW index
(migration 0017 drops it) would answer approximately:

- **Its graph is random,** so two builds found different passages.
- **Re-ranking its candidates exactly changes only the order of ties.** pgvector already returns exact distances, in
  order, for the candidates it finds. Only a deeper search (`hnsw.ef_search`, at most 1000) finds more.
- **A filter applies after it,** so passages that pass the filter go missing, and Ask always filters to the opted-in
  sources. With only the persona's email (a quarter of its chunks), the index at `ef_search` 100 returned fewer than
  50 passages for 14 of 15 questions. Dense recall@10 fell to 0.31, against 0.85 exact.

Two persona builds from scratch hold the same chunks (same ids, texts and vectors). Each was measured against an
exact search, on the 50 passages the dense leg fetches. The timings are the dense query alone, at a machine load of 8
to 9 on 4 cores:

| Dense leg | Same 50 as exact, per build | Same 50 on both builds | Dense / hybrid recall@10, per build | Dense query p50 |
|---|---|---|---|---|
| HNSW, `ef_search` 100 | 6, 2 of 15 | 4 of 15 | 0.77 / 0.85, 0.38 / 0.62 | 2 ms |
| HNSW, `ef_search` 400 | 12, 8 | 10 | 0.85 / 0.85 on both | 3–4 ms |
| HNSW, `ef_search` 1000 | 13, 12 | 14 | 0.92 / 0.92 on both | 6–9 ms |
| **exact** | **15, 15** | **15** | **0.92 / 0.92 on both** | 12–21 ms |

An exact search takes time in proportion to the chunks it reads. On a synthetic table of 150,240 chunks (about 45
times the persona's), the dense query took about 0.25 s with two parallel workers, at a load of 5 to 6. Most of
that time goes to reading vectors stored out of line (TOAST). With each vector stored in its row, the same scan took
0.08 s. The scale test didn't need that: at its 81,285 chunks a dense search took 0.16 s at p50 (Scale, below).
Rerun with `eval/persona_eval.py` on each build.

## Entity resolution

`er_pairs.csv`: 240 Person pairs sampled across the resolver's score range (¼ low, ½ middle, ¼ high), each named by
the two identities' keys (an email address, or `name:<slug>` for a person model extraction found).

**Labels, two passes:**
1. *Draft*: Claude Sonnet 5.5, shown each identity's 3 most recent sent emails (`draft_label`).
2. *Review*: Claude Opus 5.5, a different and stronger model, shown more evidence (6 sent and 3 received emails and
   top correspondents) and **not shown the draft label or rationale** (`label`, `reviewer`, `review_rationale`). It
   changed 17 of 235 labels: 16 drafted "different" were the same person (Steve/Stephen Swain, Jeff/Jeffery McMahon,
   Ken/Kenneth Rice), 1 the reverse. It marked 46 pairs "unsure".

Five mailing-list pairs are `label=n/a` (lists aren't people). `reviewed=1` is reserved for human review; none is done
yet. **These are model labels, not hand labels**, so report them as such.

```bash
uv run python eval/er_labels.py score --sweep   # P/R/F1 of the resolver on this database; no model calls
uv run python eval/er_labels.py review          # independent second pass (resumable; skips reviewed rows)
```

`score` judges the resolver's real decisions, matching each labeled pair by its two keys: the **deployed clusters**,
the identities the graph shows as one person after the resolve stage, and the **pairwise decision** at a threshold
(the scores of `resolve.candidates()`, after its precision rules). Beside them it scores a baseline, **same name**:
two identities are one person when their display names match (letters only, case ignored). Measured 2026-12-02 on the six mailboxes synced
into a new database (so their X-To, X-cc and X-bcc names are kept) and built with the spine, self and resolve stages.
7 of the 235 AI-reviewed pairs name a `name:` identity that only model extraction creates; "present" leaves them out,
"every labeled" counts them as not merged:

| Decision | Labels | Pairs | Precision | Recall | F1 |
|---|---|---|---|---|---|
| **Deployed clusters** | AI-reviewed, present | 228 | 0.955 | 0.949 | **0.952** |
| Deployed clusters | AI-reviewed, every labeled | 235 | 0.955 | 0.932 | 0.943 |
| Pairwise, threshold 0.5 | AI-reviewed, present | 228 | 0.949 | 0.949 | 0.949 |
| Pairwise, threshold 0.5 | AI-reviewed, every labeled | 235 | 0.949 | 0.932 | 0.940 |
| Pairwise, threshold 0.6 | AI-reviewed, present | 228 | 0.983 | 0.734 | 0.841 |
| Deployed clusters | AI-reviewed, reviewer confident, present | 186 | 0.985 | 0.964 | 0.975 |
| Same name (the baseline) | AI-reviewed, present | 228 | 0.975 | 0.728 | 0.833 |

The deployed clusters and the same-name baseline were measured again on main at `5cd0095` (2026-12-03, a copy of the
six mailboxes migrated to 0023 and every stage run with the model off): the same numbers. The baseline is nearly as precise, and finds 115 of the 158 true pairs where the clusters find
150: corroboration is what joins one person's differently named addresses.

Two addresses merge only on corroboration: correspondents they share (counted on merged identities, each weighted by
how few people it corresponds with, never you or an automated sender), the same organizational domain, or the same
local part (for a first name that is only an initial, with other evidence too: j.smith@ and jsmith@ elsewhere are any
two J. Smiths). An exact full name alone never merges two addresses, because in personal mail every namesake shares
you: here that leaves three true pairs apart (Katherine Brown, Ed Robinson and Adam Bayer, each at Enron and at
another domain, with no correspondent in common). Names are read as people write them: different generational
suffixes are different people (Leo Linbeck Jr. and Leo Linbeck III), a name an address spells is compared either way
round but only as one name (Enron's last.first addresses, cullum.david@ as David Cullum, join their owners;
mark.andrew@ never meets andrews.mark@), an address that spells another person's name while writing as someone
(eva_quearry@ as "Leo Linbeck", an assistant for her principal) merges with no one by name, and a role mailbox
(postmaster@) is no person. A phone or a name extracted from text still joins on its exact name when no other bearer
has it, and automated senders are never candidates (two companies' customer_service@ mailboxes). The threshold is 0.5
because raising it buys little precision for much recall. On that build the resolver scores 1,152 links; Larry Taylor
stays separate from Liz Taylor, and Kenneth Lay is one node (13 email identities).

### With the AI checker

The checker (the pipeline's verify stage, `graph/verify.py`) asks the main model whether the two identities of each
link the resolver made are one person. It shows the model each identity's opted-in mail, who it writes with, its
subjects and how it signs, and what the two have in common. A drop at confidence 0.8 or more keeps the two apart
(`resolve.DROP_CONFIDENCE`), so the model is told to drop only on records that show two people.

To measure it, copy the model-off build of the six mailboxes above (`make baseline EXTRACT=0`; here the database
`igneous_eval_poster`). Bring the copy to the code you measure (`alembic upgrade head`, then `igneous pipeline` with
the model off) and score it for rules only. Then run the stage on the copy until a run judges nothing new, and score
it again:

```bash
export IGNEOUS_LLM_ENABLED=true IGNEOUS_LLM_SOURCES=email   # and a model key
uv run igneous pipeline --stage verify                     # again until it judges nothing new
uv run python eval/er_labels.py score
```

Measured 2026-12-03 at `f269ce6` through the Claude API. It took three runs and 103 calls:
- **99 to the main model (Claude Sonnet 5.5),** for the same-person links: all 1,150 in the first run, and 25 again in
  the second, because the first run's drops changed who their correspondents are.
- **4 to the cheap model (Claude Haiku 4.5),** for the 38 introductions.
- **None in the third run,** which judged nothing new.

On the 228 AI-reviewed pairs present:

| Deployed clusters | Precision | Recall | F1 | False merges | Missed true pairs |
|---|---|---|---|---|---|
| Rules only | 0.955 | 0.949 | 0.952 | 7 | 8 |
| With the checker | **0.974** | **0.949** | **0.962** | 4 | 8 |

What the checker did:
- **Kept 956 links and was unsure of 140.** Neither removes a link.
- **Dropped 54, 45 of them at 0.8 or more.** Those 45 split no labeled true pair, and undid three labeled false
  merges:
  - Michael Brown from Michael R Brown: his own mail signs "Michael L. Brown".
  - Richard J. V. Johnson from Richard C. Johnson.
  - The two Office of the Chairman mailboxes: a role, not a person.
- **Left four false merges.**
  - Michelle and Michel Nelson sign as two people, and Joann and Joan Collins have different first names, but both
    drops were at 0.7.
  - Carmen Perez at FedEx and at Enron, and Joe Allen and Joseph H. Allen, were judged unsure.
- **Can't fix the 8 missed pairs.** The checker only removes links, and the resolver never proposed those.

The model's answers vary from run to run. Measured earlier the same day at `473407f`, before this branch took in
main's changes, the same 1,150 links scored the same 0.974 / 0.949. That run undid Joann and Joan Collins instead of
the Office of the Chairman.

On every labeled pair the clusters score 0.974 / 0.932 / 0.952 (precision / recall / F1). On the reviewer-confident
pairs they score 0.985 / 0.964 / 0.975, the same as rules only: all three false merges it undid are pairs the reviewer
was unsure of.

## Life threads and projects

`threads_eval.py` scores the derived projects and life threads against a personal gold file kept in git-ignored
`data/eval/threads_gold.json` (it names a person's projects and people, so it never belongs in the repo); its
docstring gives the format. It runs on your own database and makes no model calls:

```bash
IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal \
  uv run python eval/threads_eval.py
```

The tests score a synthetic life the same way: `tests/life_threads.py` writes a year of invented records and their
gold threads (`GOLD`, in that format), and `tests/test_life_threads.py` requires every one found once, under its
parent.

## The verifier against your corrections

Every link you call right or wrong in the explorer ("This is right", "This is wrong", Right or Wrong on a suggestion,
taking something out of a project, "Not the same person") is a label, and the verdict it replaced stays with it
(`edge_verdicts.prior_verdict`). `labels_eval.py` reports, per claim (a link's kind and the stage that made it), how
many you checked and how many were right, and how the verifier had judged them: the links it kept that you called
wrong, the ones it doubted or dropped that you called right, and its precision on the ones it kept. It runs on your
own database, prints counts only, and makes no model calls:

```bash
IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal \
  uv run python eval/labels_eval.py
```

The links you check are the ones you came across, so these are precisions on that sample, not on every link a stage
made. `tests/test_verifier.py` scores two corrections of the verifier's introductions this way.

## The synthetic persona

`make persona` builds `igneous_persona` from a fictional student's generated exports (`api/igneous/persona`). Its gold
set lives beside the generator (`api/igneous/persona/gold`), keyed by stable record keys (a local file by its path in
the documents folder, since its id starts with a hash of where the folder sits), and describes the default seed:

- `threads.json`: the trips, classes, job and project, each with the records that must and must not be in it, who
  took part, and the organization it sits under, in `threads_eval.py`'s format;
- `people.json`: the identities that are one person and pairs that are two (true by construction), scored like
  `er_pairs.csv` by `er_labels.py`'s scoring;
- `questions.jsonl`: Ask questions with their gold records and quotes, in `questions.jsonl`'s format.

`persona_eval.py` scores all three on the database it runs on, without model calls unless `--qa`:

```bash
IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona \
  uv run python eval/persona_eval.py
```

On the default seed with the model off (measured 2026-12-03), after `make persona` (one pipeline run) and after a
second run:

| | One run | Two runs |
|---|---|---|
| Gold threads found (and the two roles at Northwind) | 14 of 14 | 14 of 14 |
| Found twice or more (another Project for the same thing) | 0 | 0 |
| Records that must not be in their thread, but are | 0 | 0 |
| Placed right (under its school, job or role, or under nothing) | 12 of 12 | 12 of 12 |
| Who took part: missing or wrongly there | 0 | 0 |
| Identities: clusters P / R | 1.00 / 0.96 | 1.00 / 0.96 |
| Identities: pairs ≥ 0.5, P / R | 1.00 / 0.74 | 1.00 / 0.74 |
| Ask retrieval, recall@10 over 13 answerable questions: hybrid / dense / lexical | 0.92 / 0.92 / 0.85 | the same |

The second run changes nothing: the same nodes, links and identities, compared by their keys. A second build from
scratch gives the same graph too.

**With the model on.** The model-on build is `igneous_persona_poster_mon_fresh`, measured 2026-12-03 at commit
`3f1282c` (main at `5cd0095` with #338's fixes):
- It started as a copy of `igneous_persona_poster`, the model-off build, migrated to head and rebuilt.
- It was then built through the Claude API with `IGNEOUS_LLM_SOURCES=email,fs,takeout,gcal,linkedin,ai_chats,vcard`,
  `IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true` and `IGNEOUS_TIMEZONE=America/New_York`.
- `igneous pipeline` ran until a run made no model call: three runs.

The model-off column is another copy of the same template, rebuilt by the same code with `IGNEOUS_LLM_ENABLED=false`
(two runs).

| | Model off | Model on |
|---|---|---|
| Gold threads found (and the two roles at Northwind) | 14 of 14 | 14 of 14 |
| Found twice or more | 0 | 0 |
| Records that must not be in their thread, but are | 0 | 0 |
| Placed right | 12 of 12 | 12 of 12 |
| Who took part: missing or wrongly there | 0 | 0 |
| Identities: clusters P / R | 1.00 / 0.96 | 1.00 / 0.96 |
| Identities: pairs ≥ 0.5, P / R | 1.00 / 0.74 | 1.00 / 0.74 |
| Ask retrieval, recall@10: hybrid / dense / lexical | 0.92 / 0.92 / 0.85 | the same |
| Ask (`--qa`): answers citing a gold record; unanswerable questions abstained | needs the model | 12 of 13; 2 of 2 |

The build made 89 model calls, all of them the checker's: 87 in its first run, 2 in the second and none in the third.
- **Haiku 4.5:** 78 batches of link checks.
- **Sonnet 5.5:** 2 batches of same-person checks, and 9 second looks at links Haiku was unsure of.

Every other question the build asked was answered from the cache of earlier builds of the same template, copied in:
its judgments of threads, its readings of the resumes, its batches of thread pairs and umbrella questions, and its
screen of folders and series. Those builds made the same calls through the same API, with the same prompts.

`--qa` made 29 more calls: 15 to Sonnet and 14 to Haiku. Every answer states its question's fact. One cites a record
outside its gold set.

What the model changes, against the model-off build:
- **Names and kinds.** The judge names and kinds the threads: "Lisbon spring break" and "Iceland Ring Road graduation
  trip" (trips), "CS 452 Distributed Systems" and the other classes (class), "Heron field trials" (project), and
  "Northwind internship" for Northwind's hiring (job).
- **More records.** Its defining terms find records the fallback's single term doesn't: Lisbon's flight and its Sintra
  day on the calendar, the mail that introduced Ama in Reykjavik, and the days of the Harborline team chat in CS 481.
- **The resumes are read.**
  - Their class projects are parts of their classes: Harborline of CS 481, and the Raft key-value store of CS 452.
  - Mira's degree, which her resumes and LinkedIn spell differently, is one degree.
  - The 2024 resume's job at Lakeshore University Library is an organization inside the school. The answer key doesn't
    count it as the school found twice.
- **The checker.** It holds a verdict on 916 links:
  - 30 were settled by their own records;
  - the model kept 848, dropped 20 and was unsure of 18;
  - it dropped no same-person link.

  Some drops are wrong (#348), and the resumes become records of the classes their coursework names (#349). Neither
  changes a number above.

Before #338's fixes, a build the same way at `35df7ac` (121 calls) found 13 of 14 threads, two of them twice, and
placed 11 of 12:
- **CS 341 and CS 452 were folded into the resume's Raft key-value store.**
  - The store's thread took "based" as a word that stands for it. That word is in "Raft-based", and only one other
    record holds it, a ChatGPT chat about inode-based file systems for CS 341.
  - Holding that chat and the resume, the store's records named three courses, so it counted as the same course as
    both classes, and a resume project was kept over a class.
- **Harborline, CS 481's capstone, stood beside its class.** The pair judge called it part of CS 481, which made it a
  Project under the class rather than the class's part.
- **Lakeshore University was counted twice.** The answer key read the library inside the school as the school again.

A copy built with the model before the checker's same-person instructions changed (#345) keeps that checker's
same-person drops (#347). On such a copy, rebuilt at `3f1282c`, identity clusters stay at P 1.00 / R 0.74, while the
thread rows above hold.

Two other seeds, the same life with other times and everyday noise, score the same against the default seed's answer
key (main at `0c55e34`, 2026-12-03): every gold thread found, none twice, no record leaked, 12 of 12 placed, no
participant error, and identity clusters P 1.00 / R 0.96. Build each with `igneous persona generate ../data/persona
--seed 7` (then `--seed 1234`), `igneous persona database`, `igneous sync persona` and `igneous pipeline` into a
database of its own (`igneous_persona_<name>`), and score it with `persona_eval.py`. Ask's gold records exist only
partly on another seed, so its retrieval is scored on the default seed alone.

- Each gold thread is one Project:
  - The trip's group chat ("Lisbon spring break") and the field trials' calendar series ("Heron field trials") are
    found as threads of their own, then folded into the threads found from the bursts of activity about the same
    things ("Lisbon · Jan-Mar 2025", "Heron · May-Jul 2025"): same word, same weeks, same people
    (graph/resolve_threads.py `same_anchor`). The chat's days after the trip stay out of it.
  - The capstone team's chat ("Harborline capstone") joins CS 481, whose own mail and design doc name Harborline.
  - The hiring ("Northwind · Nov 2024-Feb 2025": the interviews and the offer, mostly mail with northwind.example.com)
    is Northwind Robotics' own thread, the one the company stands for, and holds both roles.
- Every gold thread holds all of its gold records, and none holds a record that must stay out: the "remember
  Lisbon?" chat six months after the trip isn't in the trip.
- Each organization is one node from the first run on: the company Mira's LinkedIn and her connections name
  (`org:lakeshore-university`), which holds the email domain its people write from (`lakeshore.example.edu`).
- Northwind Robotics shows once, with a thread for each role on Mira's LinkedIn: Software Engineering Intern
  (Jan 2025 - May 2026) and Software Engineer (since Jul 2026). The Heron field trials (June 2025) sit under the
  internship; the hiring, before either role, is the company's own records.
- Each placement is by what the thread is, with the model off too: the classes go under Lakeshore University, by its
  email domain or as classes she took while she was there; the Heron field trials, which Mira's LinkedIn description
  of the internship names, under that role. The Lisbon and Iceland trips and Tidepool, a side project her LinkedIn
  lists as her own, stay under nothing, though most of their people write from the school's domain.
- Five people's phone numbers come from her contacts export: Dana's, Owen's and her mother's cards tie each number to
  an address; Priya's and Mira's brother Nico's hold only a number and a name, which resolution joins to their mail.
  All five join their person. A number joins one identity of its person (the card's address, or the mail of that
  name), so the pairs it makes with the others (Dana's number and her LinkedIn profile) count only in the clusters
  row.
- The only identity left apart is classmate Alex Chen's LinkedIn profile: two people share the name, so the name
  alone joins neither.
- Retrieval is the same on every build of the seed, because equal scores go in chunk id order and dense search is
  exact ("Dense retrieval is exact" above): two builds from scratch give the same recall@10 and the same ten results,
  record for record, for every gold question in every mode.
- With the model off, threads keep their fallback names ("Lisbon · Jan-Mar 2025", kind "thread"). `--qa` needs the
  model.

## Scale

The scale test builds the ten Enron mailboxes `make enron` extracts (the baseline's six and kaminski-v, kean-s,
dasovich-j and beck-s): 120,139 emails, 51,211 messages once duplicate copies merge, into a database of their own.

```bash
make enron                                          # once
createdb -h localhost -U igneous igneous_scale      # with Docker: docker compose exec db createdb -U igneous igneous_scale
make scale EXTRACT=0                                # migrate, sync the ten mailboxes, then the pipeline
export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_scale
uv run python eval/scale_eval.py                    # what it holds, its size, API latencies: results/<date>-scale-<db>.json
IGNEOUS_LLM_SOURCES=email uv run python eval/run_eval.py --no-qa --out eval/results/<date>-scale.json
```

A run that stops (a killed sync or pipeline) is resumed by running the same command again. `scale_eval.py` times each
explorer route once per input taken from the database (the ten people with the most mail, their consecutive pairs,
the five largest conversations) and `/search` in each mode over the gold questions; `run_eval.py --no-qa` measures
recall and Ask's evidence at that size.

Measured on a 4-CPU (Xeon, 2.1 GHz), 16 GB virtual machine shared with other jobs the whole time, the build niced
below them: sync, spine and chunk on 2026-11-23; embedding, a pipeline killed and resumed, and the latencies with every
vector in place on 2026-12-02. The rebuilds of the derived graph were timed on 2026-12-03 at main `5cd0095`, on a copy
of the database migrated to 0023, with the model off; each started once the 1-minute load average was under 1.5, and
each time is the median of three runs, every run's beside it. The load average (4 means every core busy) is beside each
time; at loads like these an idle machine is several times faster.

| Step | Result | Time | Load |
|---|---|---|---|
| sync | 120,139 new, 344 credentials redacted | 13.4 min (CPU 8.4 min, 109 MB) | 8.9 (4.9 to 16) |
| spine | 51,211 messages, 43,126 threads, 30,521 people; 371,559 RECEIVED edges | 20.7 min | 24 (20 to 30) |
| chunk | 81,285 chunks | 2.6 min | 17 |
| embed | 81,285 chunks: 10,084 in 26 min (6.5 chunks/s), then the other 69,406 in 2.0 h (9.6 chunks/s) | about 2.5 h | 4.7 to 5.6 |
| rebuild of the derived graph, full: resolve scores every pair again, as after a sync that changed records | self 0.8 s, resolve 7.6 s (2,120 links, 1,245 clusters), thread flags 2.8 s, replies 3.6 s (2,202), introductions 11.6 s (186), threads 15.4 s (none found: mail is one kind of source), the rest under 1.2 s each | 45.2 s (43.2, 45.9, 45.2) | 0.95 to 1.36 before a run, 1.21 to 1.86 after |
| rebuild with nothing new | resolve 0.5 s (it scores nothing), thread flags 8.8 s, replies 3.7 s, introductions 11.2 s, threads 16.0 s, the rest under 1.2 s each | 43.6 s (43.6, 46.6, 43.2) | 1.20 to 1.47 before, 1.69 to 2.03 after |

Each time is from the command's start to its end, about 1.5 s of it starting the CLI; the stages themselves took 43.0 s
and 41.3 s. With the model off a rebuild with nothing new is hardly faster than a full one: resolve is the one stage
that skips its work when no record changed, and every other derived stage rebuilds what it owns on every run. Thread
flags took 8.8 s when resolve had not just scored, against 2.8 s after it did (not investigated). The first rebuild on
the copy, whose links were from an older scoring version, took 43.0 s. A full rebuild here is `igneous pipeline` after
`dirty.mark_rebuild` records a change, as a sync that deletes records does; a rebuild with nothing new is `igneous
pipeline` run again. A full rebuild with the model on has not been timed at this size.

The database holds 2.2 GB with every vector (source items 804 MB, chunks and their vectors 463 MB, spine support
656 MB, nodes 162 MB, edges 117 MB). Ten people's mailboxes have no owner, so the stages that start from you
(organizations, profile, backbone) have nothing to do here; a single person's archive of this size would exercise them.

API latencies with every vector in place, at a load of about 3.3, p50 / p95: `/search` hybrid 0.46 / 0.85 s, lexical
0.28 / 0.65 s and dense 0.16 / 0.20 s; `/graph/find` 0.10 / 1.3 s; `/graph/view` 0.96 / 1.3 s and `/graph/expand` 0.78
/ 0.99 s (most of it the centre's relationships, in proportion to their mail); `/graph/explain` 0.10 / 0.51 s;
`/graph/node/{id}/sources` 0.07 / 0.13 s; `/graph/node/{id}` 0.006 / 0.008 s. The timeline reader
(igneous/timeline.py, which `/timeline` calls), timed alone on the same inputs on 2026-12-03 at a load of 5 to 6: 0.04 /
0.06 s for one node, and 0.04 / 0.09 s for a pair, whose history (the records both are on) held 47 entries at the
median.

Retrieval at this size (`run_eval.py --no-qa`, the 70 answerable gold questions, no model calls;
`results/2026-12-02-scale.json`): recall@10 is 0.743 hybrid, 0.814 dense and 0.243 lexical, and 0.60 hybrid and 0.75
dense on the 20 multi-hop questions. Against the six-mailbox build above (0.814, 0.800, 0.414), dense holds while
lexical falls by 40%: twice the mail holds twice the messages that share a question's words, and its misses pull the
hybrid fusion down. Ask's evidence recall (a gold email among the passages Ask would show the model):

| Ask's evidence, 120k emails | evidence recall | p50 / p95 |
|---|---|---|
| hybrid + graph + cross-encoder, pool 16 (default) | **0.843** | 2.15 s / 4.65 s |
| hybrid + graph, no cross-encoder | 0.771 | 1.76 s / 4.12 s |
| dense only, no graph (the baseline) | 0.771 | 0.15 s / 0.17 s |

At this size the cross-encoder is what keeps Ask's evidence ahead of plain dense retrieval: five more of the 70
questions (0.886 on the six-mailbox build). The times are at a load of 1.5 to 2.

**Resume after kill.** Each was killed with SIGKILL, as a crash would stop it, and the same command run again:

- **The sync**, into an empty database, at 60,000 stored items: those were kept (the last checkpoint). The next run
  stored 60,139 new, 0 updated, 0 unchanged, leaving 120,139 items with no duplicate id and the same ids and content
  hashes as the uninterrupted build.
- **The pipeline mid-embed**, once 10,000 more chunks were embedded: the next run embedded from the 11,879 already
  stored, and the killed job shows as failed ("Interrupted").
- **The pipeline mid-derived-stage**, inside the threads stage: the derived stages publish in one transaction, so none
  of their work was left half-written. The next run redid them in 86 s and finished.
- **The resumed build is the uninterrupted one.** Every derived stage run again from the same records gave the same
  nodes per type, edges per type and stage, identity clusters and chunks.

`igneous check-graph` on the resumed build found the last bug below. With it fixed, a name whose two halves are one
word gets no link to itself.

What the scale test found:

- **Embedding pads less and holds less.** The model pads every text in a batch to the batch's longest. On 16,395 Enron
  chunks (224 tokens on average, 4.8% at the 512-token limit), batches of 128 in stored order ran 2.24 times the real
  tokens; each window of 16 batches embedded shortest first runs 1.07 times, 2.1 times fewer tokens and 2.8 times less
  attention work (counted, so machine load doesn't change it). A batch's memory grows with its padded size times its
  longest text: 128 chunks at the limit took 4.4 GB, so a batch now holds at most 64,000 characters, padded (32 long
  chunks, 1.3 GB peak), for 14% more time (18% more CPU) on those batches only (`rag/embed.py`).
- **The explain path search checks each node once.** With no message in common, `/graph/explain` searches for a route
  of up to three hops that avoids hubs. It counted every reached node's links once per edge that reached it, reading
  all of a busy person's links each time: 29 s for the second hop from a person with a thousand messages. It now
  checks each node once and stops counting at the hub limit: 0.6 s, the same edges at every hop (`graph/traversal.py`).
- **Ask's graph expansion looks the other party up by message.** A hit's correspondent neighbours are the mail its
  sender and each recipient sent each other within 14 days. The query matched each message one of them sent against
  every message the other received, thousands for a busy person: up to 4.7 s a question at this size, 10 s at Ask's
  p95. It now looks the other party up on the message itself (the edges' unique index), 0.02 to 0.11 s for the same
  passages; `tests/test_qa.py` keeps who counts (`rag/qa.py`).
- **A name whose two halves are one word is compared once.** Identity resolution reads a name its address spells
  either way round ("Cullum David" is also David Cullum), and put each reading in its block. "Xi Xi" read either way
  is one block, which held it twice, so it was scored against itself: six identities (two of Xi Xi's, and Bob Bob,
  Thomas Thomas, Fang Fang and Locklear Locklear) had a SAME_AS link to themselves. A block holds each person once
  (`graph/resolve.py`), and `tests/test_resolve.py` keeps it so.

## The explorer

The explorer never draws the whole graph. It opens on a centre's view, about 20 nodes: the organizations the centre
is part of now, then its strongest people, groups and sustained projects. Each click opens a node and adds its top
connections that aren't on screen yet: a person's at most 12, a group's or an event's members at most 25, what a
project or an organization is made of. `/graph/expand` takes at most 2,000 nodes on screen.

`explorer_eval.mjs` measures it in a browser, as you use it, against the web app's development server, which `make
web` starts and which gives browser checks the graph (`window.__fg`):

```bash
make api && make web    # on the database to measure
cd api && node eval/explorer_eval.mjs --web http://localhost:3000 [--seed NODE_ID] --runs 3 --database NAME
```

Each run opens the centre's view in a new headless Chromium page, 1440x900. It counts frames for 5 s at rest and 5 s
while the camera turns about the view, as dragging it does, and times how long a frame takes to draw. Then it clicks
every node of the opening view, in the order the API lists them: a fixed list. It points at each node, presses once
the graph shows the node's name, and times the press to the first frame that draws what the click revealed. Then it
waits for the layout to settle. With every node of the opening view open, the view is the largest the clicks reach,
and the run measures it the same way. Each number below is the median of three runs, each started once the 1-minute
load average was under 1.5 (`results/2026-12-03-explorer-*.json` hold every run and click).

**Headless Chromium draws in software here.** The machine has no GPU, so WebGL runs on the CPU (SwiftShader, through
ANGLE). Drawing shares the 4 cores with the browser, the API, the database and other jobs. A frame rate measured here
is a floor: a computer that draws on a GPU draws the same views in a fraction of the time, and less load leaves more
time for drawing. Frames are shown at the 60 Hz refresh, so a frame that takes a little more than 16.7 ms to draw
shows at 30 fps and one a little less at 60. The time to draw a frame (a render, until reading one of its pixels back
says it is drawn) is the steadier measure. A click's latency is mostly the API's answer, and depends little on
drawing.

Measured 2026-12-03 at main `5cd0095`, the web app's development server and the API (`--reload`) on the same machine,
on copies of the student (`igneous_persona_poster`) and of the scale database (`igneous_scale`), each migrated to 0023
and rebuilt with the model off:

| | The student, centred on Mira | Scale (120,139 emails), centred on Jeff Dasovich, who has the most mail |
|---|---|---|
| Opening view | 20 nodes, 33 links | 19 nodes, 40 links |
| ... frames a second at rest / turning; a frame's draw, p50 | 59.4 / 59.6 fps; 11.3 ms | 53.0 / 49.2 fps; 15.2 ms |
| Largest view: every node of the opening view open | 84 nodes, 166 links, after 19 clicks | 103 nodes, 813 links, after 18 clicks |
| ... frames a second at rest / turning | **33.8 / 32.7 fps** | **4.7 / 4.8 fps** (9.6 / 10.2 in one of the three runs) |
| ... a frame's draw, p50 / p95 | 20.3 / 27.3 ms | 197 / 277 ms (89, 197 and 204 ms at p50 in the three runs) |
| A click, from the press to the first frame that draws what it revealed, p50 / **p95** | 0.42 / **0.53 s** | 0.81 / **1.47 s** |
| ... of which the API's answer, p95 | 0.38 s | 1.42 s |
| Load average before a run / after it | 1.08 to 1.44 / 1.91 to 2.08 | 1.41 to 1.49 / 1.41 to 1.82 |

How to read it, and the proposal's target of 10k nodes at 30 fps:
- **The explorer doesn't draw 10,000 nodes,** so the target isn't met as written, and it isn't the test of this
  explorer. Its views are bounded: about 20 nodes when it opens, and at most 12 to 25 more for each click.
- **Links, not nodes, set a frame's cost.** The student's largest view (84 nodes, 166 links) draws in 20 ms. The scale
  one has 103 nodes and 813 links, the ties among a busy person's correspondents, and takes 197 ms.
- **For bounded views the criterion reads:** the views a session reaches draw at 30 fps or more, and a click shows what
  it reveals within about a second.
- **In software rendering on this machine,** the student meets it: its largest view shows at 33.8 fps, and clicks take
  0.53 s at p95. At scale the opening view meets it (53 fps), but the largest view the clicks reach shows at 4.7 fps,
  and clicks take 1.47 s at p95, 1.42 s of it the API's answer.
- **On a GPU** the same views would draw in a fraction of the time. That wasn't measured here, so whether the scale
  view reaches 30 fps on a GPU is still open.

## LightRAG on Igneous's graph

`lightrag_demo.py` loads `igneous export lightrag` into LightRAG 1.5.7 (`insert_custom_kg`, with Igneous's own
embedding model) and asks it a question. LightRAG reads the question's keywords and writes its answer through
`igneous.llm.complete`: two calls, each answer cached, so the same question on the same export asks nothing again.
`--load-only` checks the load alone, and `--context-only --keyword NAME` prints what LightRAG retrieves, with no call.

```bash
cd api
export IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona
IGNEOUS_LLM_SOURCES=email,fs,takeout,linkedin,ai_chats IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true \
  uv run igneous export lightrag ../data/persona_kg.json
uv run --with lightrag-hku==1.5.7 python eval/lightrag_demo.py ../data/persona_kg.json "Who worked on Heron?"
```

Measured 2026-12-03 with the Claude API's `claude-sonnet-5-5`, on copies of the persona (built without the model) and
of the Enron demo (built without extraction), each at migration 0023 and rebuilt with main's stages. The export at
commit `2ce0fcb` is, byte for byte, the one LightRAG answered from. The export timings are the median of three runs of
`export` on a 4-core Xeon at 2.1 GHz, under a load average near 7 from other builds.

| | The persona | The Enron demo |
|---|---|---|
| Opted in | `email,fs,takeout,linkedin,ai_chats`, local files too | `email` |
| Export | 85 chunks; 71 entities (41 people, 12 organizations, 18 projects); 96 relationships; 0.24 s | 37 chunks; 41 entities; 38 relationships; 0.04 s |
| Load | No model call | No model call |

Each question made two model calls, and loading made none:

- **Who worked on Heron?** (the persona) LightRAG answered Jonah Feld, Alex Chen (Northwind's firmware engineer),
  Priya Raman and Owen Brandt, citing the Heron chat days their links cite (`takeout_chat:2343`, `:2345`, `:2347`),
  and added Mira from her LinkedIn profile (`linkedin:3900`), whose internship lists Heron. Right: those four are the
  people the graph says took part in Heron, as the explorer opens it, and Heron is part of Mira's internship.
- **What is under Lakeshore University?** (the persona) Its nine classes: CS 341, STAT 315 and ENVS 210 (fall
  2024), CS 362 and CS 375 (spring 2025), CS 452 and ENVS 410 (fall 2025), CS 481 and PHIL 220 (spring 2026). Then the
  people who were there, with their roles from their LinkedIn connections (`linkedin:3916`, `:3901`, `:3914`,
  `:3928`). Right: the nine classes the backbone placed under the university, as the explorer opens it. The classes'
  facts cite one record each (`email:735` for CS 341).
- **Who introduced Barry Tycholiz to Phillip Allen?** (the Enron demo) Tiffany Miller, citing `email:976` ("System
  Development", 2000-12-07). Right: the graph's introduction, read from her mail to the two of them. LightRAG also said
  the cited record doesn't describe the introduction: a mail's chunk is its subject and body, and an introduction is
  read from whom the mail went to.

Asked again with the model off, the Enron question was answered from the cache, with no call.
