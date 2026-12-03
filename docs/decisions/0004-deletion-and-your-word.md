# 0004 — A deleted record takes what only it supported, a link you confirmed included

**Status:** decided 2026-12-03. **Affects:** what deleting a record, or a whole source, removes, and what your
corrections keep.

## What had to be decided

Two rules meet when a record goes:

- **Every link cites the records it rests on, and a deleted record takes what only it supported.** This is `node_held`
  and `edge_backed` (migrations 0012 to 0023, decision 0003). Deleting a mailbox leaves the graph as if it had never
  been added.
- **Your word is final.** A link you confirmed ("This is right") is never dropped by the AI checker, and a pair you said
  is wrong is never linked again (`graph/derived.py`, `graph/corrections.py`).

When the last record behind a link you confirmed is deleted, one rule has to give way.

## Options

| | When the last record behind a link you confirmed goes |
|---|---|
| A | the link stays, held by your confirmation |
| B | the link goes, and your confirmation stays: it applies again as soon as a record shows the link again |

## Decision

**B.**

- **A link with no record behind it is a fact no one can open.** The Why view would have nothing to show, and
  `igneous check-graph`'s `link_cites_no_record` would have to exempt it. Yet you didn't state it: you agreed with what
  a record showed.
- **Deleting a record is how you take something out of the graph:** a mailbox you shouldn't have imported, a
  conversation you want gone. A confirmation that outlived its record would keep what you asked to remove.
- **Your word isn't lost.** Your verdict is stored by the two things it links (`edge_verdicts`, keyed by natural key),
  not by the link. It applies again when a record shows the link again: a re-import, another copy of the record.
- **A fact you state is different.** One you add yourself ("Add a link", or an agent's `remember`) rests on your word,
  not on a record, so deleting a record never takes it. The exception is a link to something that is its record, such
  as a message or a file: that thing goes with its record, and your link with it.

## Consequences

- "A mailbox deleted = never added" holds for links you confirmed too.
- To keep a fact whose only record you are deleting, add it as your own first.
