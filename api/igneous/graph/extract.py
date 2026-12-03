"""Stage two: model-derived MENTIONS (people, organizations) and ABOUT (topics), each with span provenance, and the
promises and decisions people make in a message (graph/history.py).

It reads the newest opted-in messages that are conversations (`source_items.item_class`, graph/item_class.py):
marketing and notifications are never worth a call. The model sees a message's sender, subject and body, and returns
the exact quoted text for each mention; offsets are computed here by searching the body, because models are
unreliable at counting characters. A mention whose quote isn't found verbatim is dropped, so every stored edge points
at real text. A message is read once per VERSION: a new version reads the newest messages again, and what it finds
in one replaces what the last reading found there (`store`).
"""
import json
import re
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import llm
from igneous.config import settings

EXTRACTOR = "llm-extract"
VERSION = "3"  # the prompt and what it asks for; a new one reads the newest messages again
MIN_CHARS = 200     # short notes ("Thanks!", "See attached") aren't worth a call
MAX_CHARS = 6000

SYSTEM = """You extract a knowledge graph from one email: its sender, its subject and its body. Return:
- people: individuals named in the BODY (not just the From/To header) with what they are doing in it.
- organizations: companies, agencies, or groups named in the body.
- topics: 1-4 short noun phrases for what the email is about (e.g. "California price caps").
- commitments: promises a person makes in it to do something: the sender ("I'll send the report Friday") or someone
  the sender says is taking something on ("Andy is taking the lead on due diligence"). `who` is that person, by name
  when the email gives it (the sender's is on the From line), else "sender"; `what` is a concise description; and
  `by_when` is an explicit deadline or null. Never turn a question, wish, or vague intention into a commitment, nor a
  company's offer, an advertisement's or a newsletter's promise, or what an announcement to everyone says will happen.
- decisions: explicit choices the people writing or named in it made; `what` is the chosen outcome. News a newsletter
  reports and announcements to everyone are not decisions.

For every person, organization, commitment, and decision, `quote` must be copied EXACTLY from the body,
character for character, as the shortest evidence span. Do not include the sender's signature. Skip generic
references ("everyone", "the team") and do not infer facts not stated in the body."""

SCHEMA = {
    "type": "object",
    "properties": {
        "people": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string", "description": "full name as best known"},
            "quote": {"type": "string"},
            "role": {"type": "string", "description": "what they are doing in this email, a few words"},
        }, "required": ["name", "quote", "role"], "additionalProperties": False}},
        "organizations": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "quote": {"type": "string"},
        }, "required": ["name", "quote"], "additionalProperties": False}},
        "topics": {"type": "array", "items": {"type": "string"}},
        "commitments": {"type": "array", "items": {"type": "object", "properties": {
            "who": {"type": "string"}, "what": {"type": "string"},
            "by_when": {"type": ["string", "null"]}, "quote": {"type": "string"},
        }, "required": ["who", "what", "by_when", "quote"], "additionalProperties": False}},
        "decisions": {"type": "array", "items": {"type": "object", "properties": {
            "what": {"type": "string"}, "quote": {"type": "string"},
        }, "required": ["what", "quote"], "additionalProperties": False}},
    },
    "required": ["people", "organizations", "topics", "commitments", "decisions"],
    "additionalProperties": False,
}


def locate(body: str, quote: str) -> tuple[int, int] | None:
    """Exact match first, then whitespace-insensitive (email bodies wrap lines mid-name)."""
    if not quote.strip():
        return None
    i = body.find(quote)
    if i >= 0:
        return i, i + len(quote)
    pattern = r"\s+".join(re.escape(w) for w in quote.split())
    m = re.search(pattern, body, flags=re.IGNORECASE)
    return (m.start(), m.end()) if m else None


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip()


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _topic_key(name: str) -> str:
    # Keep topic vocabulary stable from the first extraction; broader duplicate detection lives in topics.py.
    from igneous.graph.topics import normalize_key

    return normalize_key(name)


def extract_one(body: str, sender: str | None = None, subject: str | None = None) -> tuple[dict, dict]:
    """One message read by the model: its sender and subject (the record's own header) above its body."""
    head = "".join(f"{label}: {value}\n" for label, value in (("From", sender), ("Subject", subject)) if value)
    return llm.structured(SYSTEM, f"{head}\nEmail body:\n\n{body}" if head else f"Email body:\n\n{body}", SCHEMA,
                          max_tokens=3000)


UPSERT_NODE = text("""
INSERT INTO nodes (type, key, name, props) VALUES (:type, :key, :name, CAST(:props AS jsonb))
ON CONFLICT (type, key) DO UPDATE SET name = nodes.name RETURNING id
""")
UPSERT_EDGE = text("""
INSERT INTO edges (src, dst, type, props, valid_from, extractor, extractor_version, model, confidence,
                   source_item_id, span_start, span_end)
VALUES (:src, :dst, :type, CAST(:props AS jsonb), :at, :extractor, :version, :model, :conf, :sid, :s0, :s1)
ON CONFLICT (src, dst, type, extractor) DO UPDATE SET props = EXCLUDED.props, valid_from = EXCLUDED.valid_from,
    extractor_version = EXCLUDED.extractor_version, model = EXCLUDED.model, confidence = EXCLUDED.confidence,
    source_item_id = EXCLUDED.source_item_id, span_start = EXCLUDED.span_start, span_end = EXCLUDED.span_end
RETURNING id
""")


def _replace(s: Session, item, edges: list[int], claims: list[str]) -> None:
    """What an earlier reading found in this message and this one didn't: its links (MENTIONS, ABOUT) and its
    promises and decisions go, and so does what only they held (a topic or a name no other record mentions,
    node_held)."""
    from igneous.graph.history import forget_claims

    ends = s.execute(text("DELETE FROM edges WHERE src = :m AND extractor = :ex AND id <> ALL(:keep) RETURNING dst"),
                     {"m": item.node_id, "ex": EXTRACTOR, "keep": edges}).scalars().all()
    forget_claims(s, item.id, keep=claims)
    _unheld(s, ends)


def _unheld(s: Session, ids) -> None:
    """Delete the nodes among `ids` nothing holds any more (node_held: a topic or a name no record mentions now)."""
    if ids:
        s.execute(text("DELETE FROM nodes WHERE id = ANY(:ids) AND NOT node_held(id, NULL)"), {"ids": sorted(set(ids))})


# The records extraction reads: conversations (graph/item_class.py; a record with no class is read).
CONVERSATION = "COALESCE(si.item_class, 'conversation') = 'conversation'"


def forget_unread(s: Session) -> None:
    """What an earlier reading found in records extraction doesn't read (marketing, notifications): their links and
    their promises and decisions, and what only those held."""
    from igneous.graph.history import forget_claims

    ends = s.execute(text(f"""
        DELETE FROM edges e USING source_items si
        WHERE e.extractor = :ex AND si.id = e.source_item_id AND NOT ({CONVERSATION}) RETURNING e.dst
    """), {"ex": EXTRACTOR}).scalars().all()
    for item in s.execute(text(f"""
            SELECT DISTINCT si.id FROM nodes n JOIN source_items si ON si.id = n.source_item_id
            WHERE n.type IN ('Commitment', 'Decision') AND NOT ({CONVERSATION}) ORDER BY si.id""")).scalars().all():
        forget_claims(s, item)
    _unheld(s, ends)


def store(s: Session, item, body: str, out: dict) -> dict:
    """Write one item's extraction, in place of what an earlier reading found in it (`_replace`). Mentions attach to
    the Message node. A person resolves to an existing Person by exact name when exactly one has it, else to a
    `name:<slug>` node that entity resolution may merge; an organization is keyed `org:<slug>`, the node a contact
    card, LinkedIn or your resume gives that company."""
    stats = {"mentions": 0, "dropped": 0, "topics": 0, "commitments": 0, "decisions": 0, "dropped_claims": 0}
    common = {"at": item.occurred_at, "extractor": EXTRACTOR, "version": VERSION, "model": settings.llm_model,
              "sid": item.id}
    edges: list[int] = []
    for kind, typ in (("people", "Person"), ("organizations", "Organization")):
        for m in out[kind]:
            span = locate(body, m["quote"])
            if span is None:
                stats["dropped"] += 1
                continue
            name = _norm(m["name"])
            target = None
            if typ == "Person":
                ids = s.execute(text("SELECT id FROM nodes WHERE type = 'Person' AND lower(name) = lower(:n) LIMIT 2"),
                                {"n": name}).scalars().all()
                target = ids[0] if len(ids) == 1 else None
            if target is None:
                key = f"org:{_key(name)}" if typ == "Organization" else f"name:{_key(name)}"
                target = s.execute(UPSERT_NODE, {"type": typ, "key": key, "name": name,
                                                 "props": json.dumps({"origin": EXTRACTOR})}).scalar_one()
            edges.append(s.execute(UPSERT_EDGE, {
                **common, "src": item.node_id, "dst": target, "type": "MENTIONS",
                "props": json.dumps({"role": m.get("role"), "quote": m["quote"]}),
                "conf": 0.9 if body[span[0]:span[1]] == m["quote"] else 0.7, "s0": span[0], "s1": span[1]}).scalar_one())
            stats["mentions"] += 1
    for t in out["topics"][:4]:
        name = _norm(t)
        if not name:
            continue
        tid = s.execute(UPSERT_NODE, {"type": "Topic", "key": _topic_key(name), "name": name,
                                      "props": json.dumps({"origin": EXTRACTOR})}).scalar_one()
        # ABOUT applies to the whole item, so its span is the whole body.
        edges.append(s.execute(UPSERT_EDGE, {**common, "src": item.node_id, "dst": tid, "type": "ABOUT", "props": "{}",
                                             "conf": 0.8, "s0": 0, "s1": len(body)}).scalar_one())
        stats["topics"] += 1
    from igneous.graph.history import store_claims
    claimed, claims = store_claims(s, item, body, out, settings.llm_model)
    for key, value in claimed.items():
        stats[key] += value
    _replace(s, item, edges, claims)
    return stats


def run(s: Session, limit: int = 200, log=print, progress: Callable[[int, int], None] | None = None) -> int:
    """Extract the newest opted-in messages that are conversations, committing each as it is stored;
    `progress(done, total)` after each. Empty ``IGNEOUS_LLM_SOURCES`` means no automatic model calls."""
    from igneous.items import sender

    sources = llm.allowed_sources()
    if not sources:
        log("  extraction skipped: set IGNEOUS_LLM_SOURCES to opt in a source")
        return 0
    forget_unread(s)
    s.commit()
    rows = s.execute(text(f"""
        SELECT si.id, si.title, si.raw_meta, si.body_text, si.occurred_at, n.id AS node_id
        FROM nodes n JOIN source_items si ON si.id = n.source_item_id
        WHERE n.type = 'Message' AND si.source = ANY(CAST(:sources AS text[])) AND length(si.body_text) >= :min
          -- marketing and notifications (graph/item_class.py: Gmail's categories, list mail, automated senders)
          -- aren't worth a model call
          AND {CONVERSATION}
          AND NOT EXISTS (SELECT 1 FROM edges e WHERE e.src = n.id AND e.extractor = :ex
                                                 AND e.extractor_version = :v)
          AND NOT (si.raw_meta ? ('extracted_v' || :v))
        ORDER BY si.occurred_at DESC NULLS LAST LIMIT :limit
    """), {"sources": sorted(sources), "min": MIN_CHARS, "ex": EXTRACTOR, "v": VERSION, "limit": limit}).all()
    if not rows:
        return 0
    from igneous.rag.chunking import QUOTE_START

    def own_text(body: str) -> str:
        # A prefix of the stored body_text (no strip), so offsets computed on it index body_text exactly.
        m = QUOTE_START.search(body)
        return (body[: m.start()] if m else body)[:MAX_CHARS]

    bodies = {r.id: own_text(r.body_text) for r in rows}
    totals = {"mentions": 0, "dropped": 0, "topics": 0, "commitments": 0, "decisions": 0,
              "dropped_claims": 0, "input_tokens": 0, "output_tokens": 0, "failed": 0}
    def ask(r):
        body = bodies[r.id].strip()
        if len(body) < MIN_CHARS:
            return lambda: None
        who = sender(r.raw_meta)  # read here: only the model call runs on a worker thread
        return lambda: extract_one(body, who, r.title)

    # IGNEOUS_LLM_WORKERS calls at a time, each answer stored as it comes, in order.
    for done, (r, answer) in enumerate(zip(rows, llm.concurrently(ask(r) for r in rows), strict=True), 1):
        if isinstance(answer, llm.LLMDisabled):
            totals["failed"] += len(rows) - done + 1
            log(f"  extraction stopped: {answer}")
            break  # off or not configured: every other call would fail the same way
        if isinstance(answer, Exception):  # one bad item shouldn't sink the batch
            totals["failed"] += 1
            log(f"  item {r.id}: {type(answer).__name__}: {str(answer)[:100]}")
            continue
        if answer is not None:
            out, usage = answer
            for k, v in store(s, r, bodies[r.id], out).items():
                totals[k] += v
            for k in ("input_tokens", "output_tokens"):
                totals[k] += usage[k]
        # Mark processed even when nothing was found, so it isn't retried every run.
        s.execute(text("UPDATE source_items SET raw_meta = raw_meta || CAST(:m AS jsonb) WHERE id = :id"),
                  {"m": json.dumps({f"extracted_v{VERSION}": True}), "id": r.id})
        s.commit()
        if progress:
            progress(done, len(rows))
    # Conservative and cached: only explicit later confirmation can resolve a derived promise.
    from igneous.graph.history import refresh_commitment_status
    totals["resolved"] = refresh_commitment_status(s)
    s.commit()
    log(f"  {totals}")
    return len(rows)
