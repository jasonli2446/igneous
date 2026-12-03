"""The graph as LightRAG's custom knowledge graph (`LightRAG.insert_custom_kg`), checked against lightrag-hku 1.5.7.

LightRAG then answers from the graph's own entities and facts instead of extracting its own from raw text. Exporting
makes no model call and changes nothing in the database.

- **Entities** are the things the explorer shows (graph/visibility.py: nothing hidden, no service): people, each as
  their identity head (graph/identity.py); organizations, each with its own thread, since the thread an organization
  stands for is the organization (graph/backbone.py); projects and life threads; and, from what messages say, topics,
  commitments and decisions. Messages, events, files and group conversations are evidence, not entities.
- **Facts** are the links between them: who took part in what (INVOLVED_IN), what is part of what (PART_OF), who
  worked or studied where (WORKED_AT) and belongs to what (MEMBER_OF), introductions with who made them (INTRODUCED),
  what is connected to what (RELATED_TO: a person to a thread, two threads, two topics the same messages are about),
  and what a message says, as its sender's: who and what it mentions (MENTIONS), its topics (ABOUT) and the commitments
  and decisions it states. Mail that is marketing or a notification says nothing of its sender's. A link the verifier
  dropped is not in `edges`, and a pair you rejected (graph/derived.py) is left out whatever links it.
- **Evidence:** a fact cites one record behind it, as every link cites one (graph/invariants.py `uncited_violations`):
  its link's own record, one of its `edge_evidence`, or one the spine read it from (`spine_edge_support`); a link
  stated in your data before an inferred one, then the link's own record, then the newest. The citation is the chunk
  of that record that holds the fact's quoted span, or else the one that names its ends. A record search doesn't index
  (a LinkedIn profile) is chunked for the export alone.

LightRAG sends what it loads to its model, so the export follows the rule every prompt follows (igneous/llm.py):
text only from records in the opted-in sources (`allowed_sources`), each entity under the name `nameable` gives it
(an introducer too), and no record's external id, which can be an address, a handle or a path: a chunk's `file_path`
is its record's source and id ("email:412", the record `GET /items/412` reads; LightRAG keeps only what follows a
path's last slash), and a bundle's lists its records'. A fact with no record a model may read is left out, and so is
one whose ends a prompt may not name.

LightRAG keeps one relationship per pair of entities, citing one chunk, so the facts about a pair share it: its
description says each, and when they cite different records it cites a bundle of their excerpts. Namesakes are told
apart as the MCP server's `find` tells them apart: a person by where they work or study, a thing by its type, and two
still alike by their node ids.

Schema (from LightRAG.ainsert_custom_kg):
  chunks:        content, source_id, chunk_order_index, file_path
  entities:      entity_name, entity_type, description, source_id, file_path
  relationships: src_id, tgt_id, description, keywords, weight, source_id, file_path
"""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous.graph import identity
from igneous.graph.derived import STATED
from igneous.graph.traversal import relation
from igneous.graph.visibility import rejected, shown, visible
from igneous.llm import allowed_sources, nameable
from igneous.rag.chunking import chunks_for

# Links between two things, read as they are; topics are related by the messages about both (graph/topics.py).
LINKS = ("INVOLVED_IN", "PART_OF", "WORKED_AT", "MEMBER_OF", "INTRODUCED", "RELATED_TO")
THINGS = ("Person", "Organization", "Project", "Topic")
# What a message says, read as its sender's, and what it can say it of.
SAID = ("MENTIONS", "ABOUT", "HAS_COMMITMENT", "HAS_DECISION")
SAID_OF = ("Person", "Organization", "Topic", "Commitment", "Decision")
# Links whose span quotes their record; ABOUT's spans the whole message.
QUOTED = ("MENTIONS", "HAS_COMMITMENT", "HAS_DECISION")
# What each fact says after its subject; WORKED_AT and INTRODUCED say it as the explorer does (`relation`).
VERB = {"INVOLVED_IN": "took part in", "PART_OF": "is part of", "MEMBER_OF": "is a member of",
        "RELATED_TO": "is connected to", "MENTIONS": "mentioned", "ABOUT": "wrote about",
        "HAS_COMMITMENT": "wrote of the commitment", "HAS_DECISION": "wrote of the decision"}
KEYWORDS = {"INVOLVED_IN": "took part in", "PART_OF": "part of", "WORKED_AT": "worked or studied at",
            "MEMBER_OF": "member of", "INTRODUCED": "introduction", "RELATED_TO": "connected", "MENTIONS": "mentioned",
            "ABOUT": "topic", "HAS_COMMITMENT": "commitment", "HAS_DECISION": "decision"}

# Every fact with its two ends as the explorer shows them, and the records behind it that it can cite (from an opted-in
# source, with text): one row per fact and record, for the newest :lim records (every one when :lim is NULL), each
# with the chunk to cite when search has chunked it.
FACTS = text(f"""
    WITH orgs AS (
        SELECT CAST(o.props->>'thread' AS bigint) AS thread, max(o.id) AS org FROM nodes o
        WHERE o.type = 'Organization' AND o.props ? 'thread' AND {visible('o')} GROUP BY 1
    ), links AS (
        SELECT e.id, e.src, e.dst, e.type, e.extractor, e.props, e.source_item_id AS own, CAST(NULL AS text) AS quote
        FROM edges e
        WHERE e.type = ANY(CAST(:links AS text[])) AND COALESCE(e.props->>'verdict', '') <> 'drop'
        UNION ALL
        SELECT e.id, snd.src, e.dst, e.type, e.extractor, e.props, e.source_item_id,
               CASE WHEN e.type = ANY(CAST(:quoted AS text[])) AND e.span_end > e.span_start
                    THEN substring(si.body_text FROM e.span_start + 1 FOR e.span_end - e.span_start) END
        FROM edges e JOIN nodes m ON m.id = e.src AND m.type = 'Message'
        JOIN edges snd ON snd.dst = m.id AND snd.type = 'SENT'
        JOIN source_items si ON si.id = e.source_item_id
        WHERE e.type = ANY(CAST(:said AS text[])) AND COALESCE(e.props->>'verdict', '') <> 'drop'
          AND COALESCE(si.item_class, '') NOT IN ('marketing', 'notification')
    ), facts AS (
        SELECT l.*, a.id AS a, b.id AS b, a.name AS a_name, b.name AS b_name
        FROM links l JOIN nodes a0 ON a0.id = l.src JOIN nodes b0 ON b0.id = l.dst
        LEFT JOIN canonical ca ON ca.node_id = l.src LEFT JOIN orgs oa ON oa.thread = l.src
        LEFT JOIN canonical cb ON cb.node_id = l.dst LEFT JOIN orgs ob ON ob.thread = l.dst
        JOIN nodes a ON a.id = COALESCE(ca.canonical_id, oa.org, l.src)
        JOIN nodes b ON b.id = COALESCE(cb.canonical_id, ob.org, l.dst)
        WHERE {shown('a0')} AND {shown('b0')} AND {shown('a')} AND {shown('b')} AND a.id <> b.id
          AND CASE WHEN l.type = ANY(CAST(:said AS text[]))
                   THEN a.type = 'Person' AND b.type = ANY(CAST(:said_of AS text[]))
                   ELSE a.type = ANY(CAST(:things AS text[])) AND b.type = ANY(CAST(:things AS text[])) END
    ), refs AS (
        SELECT f.id, f.a, f.b, f.type, f.extractor, f.props, f.a_name, f.b_name, si.id AS item, si.source,
               si.occurred_at, si.id = f.own AS own, CASE WHEN si.id = f.own THEN f.quote END AS quote
        FROM facts f
        JOIN LATERAL (
            SELECT f.own AS item WHERE f.own IS NOT NULL
            UNION SELECT ev.source_item_id FROM edge_evidence ev WHERE ev.edge_id = f.id AND ev.source_item_id IS NOT NULL
            UNION SELECT x.source_item_id FROM spine_edge_support x WHERE x.edge_id = f.id
        ) r ON true
        JOIN source_items si ON si.id = r.item AND si.source = ANY(CAST(:sources AS text[]))
        WHERE btrim(COALESCE(si.body_text, '')) <> ''
           OR EXISTS (SELECT 1 FROM chunks c WHERE c.source_item_id = si.id AND btrim(c.text) <> '')
    ), items AS (
        SELECT item FROM (SELECT DISTINCT item, occurred_at FROM refs) i
        ORDER BY occurred_at DESC NULLS LAST, item DESC LIMIT :lim
    )
    SELECT r.*, c.id AS chunk, c.ord
    FROM refs r JOIN items USING (item)
    LEFT JOIN LATERAL (
        SELECT c.id, c.ord FROM chunks c
        WHERE c.source_item_id = r.item AND btrim(c.text) <> '' AND (r.quote IS NULL OR strpos(c.text, r.quote) > 0)
        ORDER BY strpos(lower(c.text), lower(r.b_name)) > 0 DESC, strpos(lower(c.text), lower(r.a_name)) > 0 DESC,
                 c.ord, c.id
        LIMIT 1
    ) c ON true
    ORDER BY r.a, r.b, r.type, r.extractor = ANY(CAST(:stated AS text[])) DESC, r.own DESC,
             r.occurred_at DESC NULLS LAST, r.item DESC, r.id
""")


def _cite(s: Session, rows: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Each row with the chunk it cites (`source_id`), and the text of the chunks made for the export alone: a record
    search doesn't index (a LinkedIn profile) is chunked here as search would chunk it, and never stored. A row whose
    record has no part that holds its quote is dropped."""
    missing = sorted({r["item"] for r in rows if r["chunk"] is None})
    parts = {r["id"]: chunks_for(SimpleNamespace(**dict(r))) for r in s.execute(text("""
        SELECT id, source, title, body_text, raw_meta, occurred_at FROM source_items WHERE id = ANY(:ids)
    """), {"ids": missing}).mappings()} if missing else {}
    ready, texts = [], {}
    for r in rows:
        if r["chunk"] is not None:
            ready.append({**r, "source_id": f"igneous-c{r['chunk']}"})
            continue
        candidates = [(i, p) for i, p in enumerate(parts.get(r["item"], []))
                      if p.strip() and (r["quote"] is None or r["quote"] in p)]
        if not candidates:
            continue
        order, content = max(candidates, key=lambda part: (r["b_name"].casefold() in part[1].casefold(),
                                                           r["a_name"].casefold() in part[1].casefold(), -part[0]))
        source_id = f"igneous-r{r['item']}-{order}"
        texts[source_id] = content
        ready.append({**r, "ord": order, "source_id": source_id})
    return ready, texts


def _introducer(props: dict | None) -> int | None:
    """The node an introduction's `introducer` names (graph/history.py), or None."""
    try:
        return int((props or {})["introducer"])
    except (KeyError, TypeError, ValueError):
        return None


def _says(fact: dict, a: str, b: str, introducer: str | None, records: int) -> str:
    """One fact as a sentence, with how many records support it when more than one does."""
    t = fact["type"]
    verb = relation(t, fact["extractor"], fact["props"]) if t in ("WORKED_AT", "INTRODUCED") else VERB[t]
    said = f"{a} {verb} {b}" + (f" by {introducer}" if introducer else "")
    return said + (f" ({records} records)." if records > 1 else ".")


def _month(value) -> str | None:
    return str(value)[:7] if value else None


def _about(node: dict, roles: list[str]) -> str:
    """What an entity is, for its description: its type and kind, a project's months, and for a person the parts the
    messages that mention them say they played."""
    p = node["props"] or {}
    t = node["type"]
    if t == "Person":
        about = "The person whose records these are." if node["key"] == identity.OWNER_KEY else "A person."
        return about + (f" Mentioned as: {'; '.join(roles)}." if roles else "")
    if t == "Commitment":
        due = f", due {p['by_when']}" if p.get("by_when") else ""
        return f"A commitment{due}, {p.get('status') or 'open'}."
    kind = p.get("kind") if t in ("Organization", "Project") else None
    about = f"{'An' if t[0] in 'AEIOU' else 'A'} {t.lower()}" + (
        f" ({kind})" if kind and kind not in ("thread", t.lower()) else "")
    start, end = (_month(p.get("start")), _month(p.get("end"))) if t == "Project" else (None, None)
    if start and end:
        about += f", {start} to {end}" if start != end else f", {start}"
    elif start:
        about += f", since {start}"
    return about + "."


def _labels(s: Session, names: dict[int, str], nodes: dict[int, dict], sources) -> dict[int, str]:
    """Each entity's name, and for namesakes what tells them apart, as the MCP server's `find` says it: a person by
    where they work or study (graph/find.py `who`), under the name a prompt may use for it, or else by the kind of
    identity they are (a LinkedIn profile), never by a domain read from an address; anything else by its type. Two
    namesakes still alike are told apart by their node ids."""
    from igneous.graph.find import IDENTITY_KINDS, who

    namesakes = defaultdict(list)
    for i in sorted(names):
        namesakes[names[i].casefold()].append(i)
    alike = [i for group in namesakes.values() if len(group) > 1 for i in group]
    people = who(s, [i for i in alike if nodes[i]["type"] == "Person"])
    orgs = nameable(s, {w.org for w in people.values() if w.org is not None}, sources)
    detail = {}
    for i in alike:
        if nodes[i]["type"] != "Person":
            detail[i] = nodes[i]["type"].lower()
        elif (w := people.get(i)) is not None:
            detail[i] = orgs.get(w.org) if w.org is not None else w.text if w.text in IDENTITY_KINDS else None
    label = {}
    for group in namesakes.values():
        said = [detail.get(i) for i in group]
        for i in group:
            if len(group) == 1:
                label[i] = names[i]
            elif detail.get(i) is not None and said.count(detail[i]) == 1:
                label[i] = f"{names[i]} ({detail[i]})"
            else:
                label[i] = f"{names[i]} ({nodes[i]['type'].lower()}, igneous:{i})"
    return label


def export(s: Session, limit: int | None = None) -> dict:
    """The graph's facts, each citing a record from an opted-in source; with `limit`, only the facts the newest
    `limit` such records support. Changes nothing in the database."""
    if limit is not None and limit < 1:
        raise ValueError("the export limit must be at least 1")
    empty = {"chunks": [], "entities": [], "relationships": []}
    sources = allowed_sources()
    if not sources:
        return empty
    rows = [dict(r) for r in s.execute(FACTS, {
        "links": list(LINKS), "said": list(SAID), "quoted": list(QUOTED), "things": list(THINGS),
        "said_of": list(SAID_OF), "stated": list(STATED), "sources": sorted(sources), "lim": limit}).mappings()]
    rows, made = _cite(s, rows)

    # The names a prompt may use: each fact's two ends, and who made each introduction.
    by = {r["id"]: i for r in rows if r["type"] == "INTRODUCED" and (i := _introducer(r["props"])) is not None}
    introducers = identity.heads(s, by.values())
    shown_introducers = set(s.execute(text(f"SELECT n.id FROM nodes n WHERE n.id = ANY(:ids) AND {shown('n')}"),
                                      {"ids": sorted(set(introducers.values()))}).scalars())
    names = nameable(s, {r[k] for r in rows for k in ("a", "b")} | shown_introducers, sources)
    # The pairs you rejected, as identities, an organization's own thread as the organization.
    stands = dict(s.execute(text(f"""SELECT CAST(o.props->>'thread' AS bigint), o.id FROM nodes o
                                     WHERE o.type = 'Organization' AND o.props ? 'thread' AND {visible('o')}""")).all())
    blocked = {frozenset(stands.get(x, x) for x in pair) for pair in rejected(s)}

    # A fact is its two ends and its type; it cites its first row and counts every record behind it.
    facts: dict[tuple[int, int, str], dict] = {}
    records: dict[tuple[int, int, str], set[int]] = defaultdict(set)
    roles: dict[int, set[str]] = defaultdict(set)
    for r in rows:
        if r["a"] not in names or r["b"] not in names or frozenset((r["a"], r["b"])) in blocked:
            continue
        key = (r["a"], r["b"], r["type"])
        facts.setdefault(key, r)
        records[key].add(r["item"])
        if r["type"] == "MENTIONS" and (role := str((r["props"] or {}).get("role") or "").strip()):
            roles[r["b"]].add(role)
    if not facts:
        return empty

    used = {i for a, b, _t in facts for i in (a, b)}
    made_by = {}
    for key, r in facts.items():
        head = introducers.get(by.get(r["id"]))
        if head in shown_introducers and head in names and head not in key[:2]:
            made_by[key] = head
            used.add(head)
    nodes = {r["id"]: dict(r) for r in s.execute(text("SELECT id, type, key, props FROM nodes WHERE id = ANY(:ids)"),
                                                 {"ids": sorted(used)}).mappings()}
    label = _labels(s, {i: names[i] for i in used}, nodes, sources)

    texts = {f"igneous-c{i}": t for i, t in s.execute(text("SELECT id, text FROM chunks WHERE id = ANY(:ids)"), {
        "ids": sorted({r["chunk"] for r in facts.values() if r["chunk"] is not None})})}
    texts.update(made)
    chunks, entities, pairs = {}, {}, defaultdict(dict)
    for key in sorted(facts):
        a, b, _t = key
        r = facts[key]
        path = f"{r['source']}:{r['item']}"
        chunks[r["source_id"]] = {"content": texts[r["source_id"]], "source_id": r["source_id"],
                                  "chunk_order_index": r["ord"], "file_path": path}
        intro = made_by.get(key)
        for i in (a, b) if intro is None else (a, b, intro):
            entities.setdefault(i, {"entity_name": label[i], "entity_type": nodes[i]["type"].lower(),
                                    "description": _about(nodes[i], sorted(roles[i])[:3]),
                                    "source_id": r["source_id"], "file_path": path})
        said = _says(r, label[a], label[b], label.get(intro), len(records[key]))
        pairs[tuple(sorted((a, b)))][key] = (said, r["source_id"], len(records[key]))

    relationships = []
    for (a, b), claims in sorted(pairs.items()):
        refs = sorted({ref for _said, ref, _n in claims.values()})
        if len(refs) == 1:
            source_id = refs[0]
        else:  # one chunk per relationship: a bundle of every record its facts cite, each with where it came from
            source_id = "igneous-evidence-" + hashlib.sha256("|".join(refs).encode()).hexdigest()[:20]
            chunks[source_id] = {"source_id": source_id, "chunk_order_index": 0,
                                 "file_path": ", ".join(chunks[ref]["file_path"] for ref in refs),
                                 "content": "\n\n".join(f"Source: {chunks[ref]['file_path']}\n{chunks[ref]['content']}"
                                                        for ref in refs)}
        relationships.append({"src_id": label[a], "tgt_id": label[b],
                              "weight": float(sum(n for _said, _ref, n in claims.values())),
                              "source_id": source_id, "file_path": chunks[source_id]["file_path"],
                              "description": " ".join(said for said, _ref, _n in claims.values()),
                              "keywords": ", ".join(sorted({KEYWORDS[t] for _a, _b, t in claims}))})
    return {"chunks": list(chunks.values()), "entities": list(entities.values()), "relationships": relationships}


def write(s: Session, out: Path, limit: int | None = None) -> dict:
    """Write `export` to `out` as JSON; returns how many chunks, entities and relationships it holds."""
    kg = export(s, limit)
    out.write_text(json.dumps(kg))
    return {k: len(v) for k, v in kg.items()}
