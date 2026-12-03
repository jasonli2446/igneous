"""Replies inferred within a conversation: a derived stage, after the spine has read every reply a record names.

The spine reads a reply's parent from the record that names it: In-Reply-To names it by Message-ID, and a quoted
"Original Message" header by sender, minute and subject (graph/quoted.py). A "Re:" message that names none answers
some earlier message of its conversation, and this stage infers which: the latest strictly earlier message in its
thread from someone else (when the reply's own sender wrote the latest ones, the message before that run of theirs).
No record says so, so it is an inference (docs/decisions/0003-reply-links.md): it publishes with the other derived
stages, is checked and corrected as they are (a pair you said is wrong is never linked again: graph/derived.py), and
each link cites the records it is read from, every record of the reply ("Re:" is its subject; its sender and time
place it in its thread). A deleted record takes its citation, and the link with its last one.

Every run infers every thread's replies again (one pass over the conversations, a fraction of a second on six
mailboxes), so they always follow the threads and replies the spine reads now. Messages and senders are told apart by
their keys, never by row ids, so the same records infer the same replies however the graph was built.
"""
from collections import defaultdict

from sqlalchemy import text
from sqlalchemy.orm import Session

EXTRACTOR = "replies"
VERSION = "1"
CITES = "reply"  # edge_evidence kind: a record of the reply

# Window functions, per thread: `last_before` is the last message before the reply; if the reply's own sender wrote
# it, the parent is the message just before that sender's run of messages. A reply already has a parent when a record
# names one (any REPLIES_TO this stage didn't write).
INFER = text(f"""
WITH m AS MATERIALIZED (
    SELECT it.dst AS thread, it.src AS id, msg.key, it.valid_from AS at, msg.name AS title,
           (SELECT min(p.key COLLATE "C") FROM edges snd JOIN nodes p ON p.id = snd.src
            WHERE snd.dst = it.src AND snd.type = 'SENT') AS sender,
           EXISTS (SELECT 1 FROM edges r WHERE r.src = it.src AND r.type = 'REPLIES_TO'
                   AND r.extractor <> '{EXTRACTOR}') AS has_parent
    FROM edges it JOIN nodes msg ON msg.id = it.src AND msg.type = 'Message'
    WHERE it.type = 'IN_THREAD' AND it.valid_from IS NOT NULL),
o AS (
    SELECT m.*, row_number() OVER w AS idx,
           CASE WHEN sender IS DISTINCT FROM lag(sender) OVER w THEN 1 ELSE 0 END AS starts_run
    FROM m WINDOW w AS (PARTITION BY thread ORDER BY at, key COLLATE "C")),
r AS (
    SELECT o.*, sum(starts_run) OVER (PARTITION BY thread ORDER BY at, key COLLATE "C") AS run,
           max(idx) OVER (PARTITION BY thread ORDER BY at
                          RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW EXCLUDE GROUP) AS last_before
    FROM o),
runs AS (SELECT thread, run, min(idx) AS first FROM r GROUP BY thread, run)
SELECT DISTINCT child.id AS child, child.at,
       CASE WHEN p.sender IS DISTINCT FROM child.sender THEN p.id ELSE q.id END AS parent
FROM r child
JOIN r p ON p.thread = child.thread AND p.idx = child.last_before
JOIN runs ON runs.thread = p.thread AND runs.run = p.run
LEFT JOIN r q ON q.thread = child.thread AND q.idx = runs.first - 1
WHERE child.title ~* '^\\s*re\\s*:' AND NOT child.has_parent
""")


def run(s: Session) -> dict:
    """Infer every thread's replies again, in place of the last run's, through the Writer (a pair you rejected is
    never linked), each citing its reply's records. Returns {replies: links written, rejected: links a rejection of
    yours left out}."""
    from igneous.graph.derived import Writer

    s.execute(text("DELETE FROM edges WHERE type = 'REPLIES_TO' AND extractor = :x"), {"x": EXTRACTOR})
    inferred = sorted({(r.child, r.parent, r.at) for r in s.execute(INFER) if r.parent is not None})
    records: dict[int, list[int]] = defaultdict(list)
    for node, sid in s.execute(text("""
            SELECT node_id, source_item_id FROM spine_node_support
            WHERE node_id = ANY(:ids) AND represents ORDER BY node_id, source_item_id"""),
            {"ids": sorted({c for c, _p, _at in inferred})}):
        records[node].append(sid)
    w = Writer(s, EXTRACTOR, VERSION)
    written = sum(1 for child, parent, at in inferred
                  if w.edge(child, parent, "REPLIES_TO", valid_from=at, valid_to=at,
                            evidence=[(sid, CITES, {}) for sid in records[child]]) is not None)
    return {"replies": written, "rejected": w.skipped}
