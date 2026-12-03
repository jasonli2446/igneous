"""Dated activity of one node, or the dated history between two, as metadata (`GET /timeline`, MCP `timeline`).

An entry is one counterpart in one record: every link between the node and that counterpart which the record gives,
so a chat day you both wrote in and read is one entry with its SENT and RECEIVED links, not two. Two nodes' history is
the links between them and the records both are on: the mail one sent the other, a chat day both took part in, an event
both attended, a message filed under a project; an entry for such a record also gives the second node's links to it.
Its `interval` gives each date as it was written (igneous/when.py): the day of a date-only record (a LinkedIn connection,
an all-day event) as that date, which reads the same in every zone; a role your resume or LinkedIn states, at the
precision it states ("2025-01"); any other as the instant.

Each end is taken as why_connected takes it (graph/traversal.py `as_drawn`): a person is all of their identities, and
an organization that stands for a thread (graph/backbone.py) is that thread too. A counterpart is shown the way the
explorer shows nodes: as its identity head, under the name the explorer gives it (a message by its subject, a group chat
by its members), never hidden and never a service; an introduction's link names who made it (`introducer`), the same
way. A link you or the verifier rejected is no part of it. Beyond those names the answer carries no record text: no
body, external id, metadata or quoted span, only which record each entry came from. The MCP server passes it through
igneous/disclosure.py like every tool result.
"""
from collections.abc import Mapping
from datetime import UTC, date, datetime, time

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous.graph import identity
from igneous.graph.visibility import shown
from igneous.when import answered, date_only_sql, stated_first, stated_last

# The nodes that are records: what two nodes can both be on.
RECORDS = ("Message", "Event", "File")
# One counterpart in one record, read one way: the links an entry groups share all of these.
ENTRY = ("other", "source_item_id", "valid_from", "valid_to", "extractor", "extractor_version", "model", "confidence",
         "span_start", "span_end")


def _links(ids: list[int], types: list[str], outgoing: list[bool], by: dict[int, dict] | None = None) -> list[dict]:
    """Links as an entry lists them: each one's id, kind and direction from the end it belongs to, and for an
    introduction (INTRODUCED, which joins two people someone introduced to each other, whichever way it points) who
    introduced them (`by`: {edge id: {id, name}})."""
    return [{"id": i, "type": t, "direction": "outgoing" if out else "incoming",
             **({"introducer": by[i]} if by and i in by else {})}
            for i, t, out in zip(ids, types, outgoing, strict=True)]


def _stated(props: list[dict | None]) -> tuple[str, str | None] | None:
    """The span links state as their document wrote it (graph/profile.py: each role your resume or LinkedIn lists, its
    start and end at the precision written, when.stated): (the first role's start, the last role's end, or None while
    one goes on), as the link's own dates span them; None for links that state none."""
    roles = [r for p in props if p for r in p.get("roles") or [] if isinstance(r, dict)]
    starts = [r["start"] for r in roles if r.get("start")]
    if not starts:
        return None
    ended = [r.get("end") for r in roles]
    return (min(starts, key=lambda v: stated_first(v) or date.min),
            None if not all(ended) else max(ended, key=lambda v: stated_last(v) or date.max))


def _dated(at: datetime | None, date_only: bool) -> datetime | str | None:
    """A link's date as an answer carries it: one a date-only record gives it (stored as UTC midnight of its date) as
    that date, which reads the same in every zone; any other as the instant."""
    return answered(at, date_only and at is not None and at.astimezone(UTC).time() == time())


def _interval(row: Mapping) -> dict:
    """When an entry's links held, each end as it was written: a date a document states, at its precision (a role
    "2025-01"); a date-only record's date ("2022-07-30"); else the instant. A link dated at one end only is a point in
    time; a role you still hold has no end (`to` is None)."""
    if (stated := _stated(row["props"])) is not None:
        return {"from": stated[0], "to": stated[1]}
    at = answered(row["occurred_at"], row["date_only"])
    start, end = _dated(row["valid_from"], row["date_only"]), _dated(row["valid_to"], row["date_only"])
    return {"from": start or at or end, "to": end or at or start}


def _entry(row: Mapping, others: list[dict] | None, by: dict[int, dict]) -> dict:
    """One counterpart in one record: the links to it, their dates (`_interval`), and the record they came from."""
    entry = {
        "links": _links(row["ids"], row["types"], row["outgoing"], by),
        "counterpart": {"id": row["other"], "type": row["other_type"], "name": row["other_name"]},
        "interval": _interval(row),
        "provenance": {
            "extractor": row["extractor"],
            "extractor_version": row["extractor_version"],
            "model": row["model"],
            "confidence": row["confidence"],
            "evidence": {
                "source_item_id": row["source_item_id"],
                "source": row["source"],
                "occurred_at": answered(row["occurred_at"], row["date_only"]),
                "span": {"start": row["span_start"], "end": row["span_end"]}
                if row["span_start"] is not None else None,
            },
        },
    }
    if others:
        entry["b_links"] = others
    return entry


def timeline(s: Session, a: int, b: int | None = None, limit: int = 50) -> dict:
    """`a`'s dated activity, or its dated history with `b`, newest first and at most `limit` entries; `truncated`
    says whether there were more. Raises identity.NotFound, and ValueError when a and b are one (two identities of one
    person, or an organization and its own thread)."""
    from igneous.graph.traversal import as_drawn, introducers, label, names

    na = identity.node(s, a)
    nb = identity.node(s, b) if b is not None else None
    ids_a = as_drawn(s, na)[0]
    ids_b = as_drawn(s, nb)[0] if nb is not None else None
    if nb is not None and (na["id"] == nb["id"] or set(ids_a) & set(ids_b)):
        raise ValueError("Those are the same node: pick two different things.")
    rows = s.execute(text(f"""
        WITH mine AS MATERIALIZED (
            -- a's links, each with the node at its other end as its identity head
            SELECT e.*, e.src = ANY(:a) AS outgoing,
                   COALESCE(c.canonical_id, CASE WHEN e.src = ANY(:a) THEN e.dst ELSE e.src END) AS other
            FROM edges e
            LEFT JOIN canonical c ON c.node_id = CASE WHEN e.src = ANY(:a) THEN e.dst ELSE e.src END
            WHERE (e.src = ANY(:a) OR e.dst = ANY(:a)) AND NOT (e.src = ANY(:a) AND e.dst = ANY(:a))
              AND COALESCE(e.props->>'verdict', '') <> 'drop'),
        shared AS (
            -- with b: the records a is on that b is on too
            SELECT DISTINCT m.other AS record FROM mine m JOIN nodes r ON r.id = m.other AND r.type = ANY(:records)
            JOIN edges e ON e.src = m.other AND e.dst = ANY(:b) AND COALESCE(e.props->>'verdict', '') <> 'drop'
            WHERE CAST(:b AS bigint[]) IS NOT NULL
            UNION
            SELECT m.other FROM mine m JOIN nodes r ON r.id = m.other AND r.type = ANY(:records)
            JOIN edges e ON e.dst = m.other AND e.src = ANY(:b) AND COALESCE(e.props->>'verdict', '') <> 'drop'
            WHERE CAST(:b AS bigint[]) IS NOT NULL),
        entries AS (
            SELECT {", ".join(f"m.{c}" for c in ENTRY)}, array_agg(m.id ORDER BY m.id) AS ids,
                   array_agg(m.type ORDER BY m.id) AS types, array_agg(m.outgoing ORDER BY m.id) AS outgoing,
                   array_agg(m.props ORDER BY m.id) AS props
            FROM mine m
            WHERE CAST(:b AS bigint[]) IS NULL OR m.other = ANY(:b) OR m.other IN (SELECT record FROM shared)
            GROUP BY {", ".join(f"m.{c}" for c in ENTRY)})
        SELECT x.*, si.source, si.occurred_at, {date_only_sql('si')} AS date_only, other.type AS other_type,
               other.name AS other_name
        FROM entries x
        LEFT JOIN source_items si ON si.id = x.source_item_id
        JOIN nodes other ON other.id = x.other AND {shown('other')}
        WHERE x.other <> ALL(CAST(:a AS bigint[])) AND COALESCE(x.valid_from, x.valid_to, si.occurred_at) IS NOT NULL
        ORDER BY COALESCE(x.valid_from, x.valid_to, si.occurred_at) DESC, x.ids[1] DESC
        LIMIT :limit_plus_one
    """), {"a": ids_a, "b": ids_b, "records": list(RECORDS), "limit_plus_one": limit + 1}).mappings().all()
    page = rows[:limit]
    theirs: dict[int, list[dict]] = {}
    if nb is not None:
        # b's links to each record on the page that b is on (none for b itself: those links are the entry's own)
        for record, ids, types, outgoing in s.execute(text("""
                SELECT r, array_agg(id ORDER BY id), array_agg(type ORDER BY id), array_agg(outgoing ORDER BY id)
                FROM (SELECT e.src AS r, e.id, e.type, false AS outgoing FROM edges e
                      WHERE e.src = ANY(:records) AND e.dst = ANY(:b) AND COALESCE(e.props->>'verdict', '') <> 'drop'
                      UNION ALL
                      SELECT e.dst, e.id, e.type, true FROM edges e
                      WHERE e.dst = ANY(:records) AND e.src = ANY(:b) AND COALESCE(e.props->>'verdict', '') <> 'drop') x
                GROUP BY r"""), {"records": sorted({r["other"] for r in page if r["other"] not in ids_b}),
                                 "b": ids_b}).all():
            theirs[record] = _links(ids, types, outgoing)
    named = names(s)
    by = introducers(s, [{"id": i, "type": t, "props": p} for row in page
                         for i, t, p in zip(row["ids"], row["types"], row["props"], strict=True)], named)
    return {
        "mode": "relationship" if nb is not None else "activity",
        "a": {"id": na["id"], "type": na["type"]},
        "b": {"id": nb["id"], "type": nb["type"]} if nb is not None else None,
        "entries": [_entry({**row, "other_name": label(row["other_name"], row["other_type"], named)},
                           theirs.get(row["other"]), by) for row in page],
        "truncated": len(rows) > limit,
    }
