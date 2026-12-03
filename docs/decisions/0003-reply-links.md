# 0003 — Reply links: a quoted header is read from the reply, a reply no record names is inferred

**Status:** decided 2026-12-03. **Affects:** which reply links (`REPLIES_TO`) the spine reads and which a derived stage
infers, the records each cites, when each is published, and whether you can call one wrong.

## What had to be decided

Every link cites a record it rests on, and the links inferred by a rule or a model are published together, in one
transaction, at the end of a build. Mail gives a reply's parent in one of three ways, and the spine wrote all three as
it read records, a batch at a time:

- **In-Reply-To.** The reply's header names its parent by Message-ID. The spine records the reply's records as the
  link's support (`spine_edge_support`), as for every link a header gives.
- **A quoted "Original Message" header** (Enron mail has no In-Reply-To). The reply's own text names its parent by
  sender, the minute it was sent and its subject; `graph/quoted.py` looks that message up among the stored ones.
  Extractor `spine-quoted`. It cited no record, and it was treated as inferred: `graph/derived.py` did not count it as
  stated, so a rejection removed it, and the Why view said "Inferred from the text the reply quotes".
- **Neither.** A "Re:" message whose parent no record names was linked to the latest earlier message of its thread from
  someone else. Extractor `spine-inferred`. It cited no record.

On the six Enron mailboxes (`igneous_eval_poster`, measured 2026-12-03), 450 quoted and 129 inferred replies cited no
record, and both kinds were inferred links written outside the publishing transaction.

## Options

| | A quoted header | A reply no record names |
|---|---|---|
| A | read by the spine, citing the reply | read by the spine, citing the reply |
| B | read by the spine, citing the reply | inferred by a derived stage, citing the reply, published with the others |
| C | inferred by a derived stage | inferred by a derived stage |

## Decision

**B.**

- **A quoted header is read from the reply.** The quote is the reply's own text, and it names one message: who sent it,
  the minute it was sent and its subject. The spine looks that message up the way it looks up the Message-ID an
  In-Reply-To names, with no model. The one thing the quote leaves open is the zone its Sent time was written in, a
  whole number of hours (4 to 8 for Enron's US mail), and the spine writes no link when two messages match it equally
  well. So the link is the spine's, like a header's. Its `source_item_id` is the replying email. `spine_edge_support`
  lists every copy of the reply (one email filed in two folders). It goes when the last copy goes. It is stated: the
  Why view says "Read from the reply, which quotes this message's header", and you can't call it wrong, any more than
  a link an In-Reply-To header gives.
- **A reply no record names is inferred.** No record says which message a bare "Re:" answers: the rule guesses the
  latest earlier one from someone else. So it is a derived link, written by the `replies` stage (`graph/replies.py`)
  inside the publishing transaction. A reader sees it with the rest of a build, and a build that fails publishes none
  of it. It is written through the Writer, so a pair you said is wrong is never linked again, and it cites the replying
  email's records as its evidence (`edge_evidence`, kind `reply`). A deleted record takes it, as it takes any derived
  link.

Not A: no record names the parent of a bare "Re:". Calling that link read would make the transaction rule true by
naming a guess a fact. Not C: a quote does name its parent. Treating it as a guess would tell you a header's link is
inferred, and every build would match every quote again, where the spine matches only the quotes and candidate parents
that changed.

## Consequences

- Migration 0023 moves the stored links. A `spine-quoted` link gets its support rows and its record. A `spine-inferred`
  link becomes a `replies` link citing its reply, and so do the verdicts and the corrections that name it. A deleted
  record now takes it (`source_items_take_derived`).
- The spine reads replies only from what a record says. Inferred replies follow a sync at the next rebuild, like every
  other derived link. `igneous pipeline --stage replies` runs the stage alone, then publishes.
- A quoted reply you said was wrong before this (it was an inferred link then) is read from the reply now, and a
  rejection removes only inferred links: it comes back once the spine reads its reply, or a message near the time it
  quotes, again.
- `igneous check-graph` checks both: a quoted reply lists the records it was read from (`spine_edge_unsupported`), and
  every link cites a record (`link_cites_no_record`).
