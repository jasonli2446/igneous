"""Everything the poster's figures draw, read from the synthetic persona's database. No model call, no write.

Run from the repo's api/ folder, against a persona built on main (`make persona CLEAN=1`):

    IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_persona \
    IGNEOUS_TIMEZONE=America/New_York uv run python <this file> <out folder>

Writes data.json: Mira's records by lane (for the hero), the word "Lisbon" over two years and its burst as the threads
stage computes it, the trip's members, evidence and what was left out, its people and why, Dana's and the Alex Chens'
identities and what joins them, the map of her life (schools, employers, roles, threads, closest people), and counts
at each stage of the pipeline.
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

from igneous import when
from igneous.db import SessionLocal
from igneous.graph import threads

LANE = {"email": "Mail", "takeout_chat": "Chat", "gcal": "Calendar", "takeout_meet": "Calendar", "fs": "Files",
        "ai_chats": "AI chats", "takeout_tasks": "Tasks", "takeout_maps": "Places", "takeout_activity": "Searches",
        "takeout_chrome": "Browsing", "linkedin": "Profile", "vcard": "Contacts"}
TERM = "Lisbon"


def day(at) -> str | None:
    return when.day(at) if at else None


def main(out: Path) -> None:
    with SessionLocal() as s:
        trip = s.execute(text("""SELECT id, key, name, props FROM nodes WHERE type = 'Project'
                                  AND props->>'derived' = 'threads' AND props->'terms' ? :t
                                  ORDER BY id LIMIT 1"""), {"t": TERM}).mappings().one()
        members = set(s.execute(text("""
            SELECT n.source_item_id FROM edges e JOIN nodes n ON n.id = e.src
            WHERE e.dst = :t AND e.type = 'PART_OF' AND n.source_item_id IS NOT NULL"""),
            {"t": trip["id"]}).scalars())
        evidence = set(s.execute(text("""
            SELECT n.source_item_id FROM edges e JOIN nodes n ON n.id = e.src
            WHERE e.dst = :t AND e.type = 'RELATED_TO' AND e.props->>'role' = 'evidence'
              AND n.source_item_id IS NOT NULL"""), {"t": trip["id"]}).scalars())
        # Every record, as the hero draws it: a dot per record in its lane.
        rows = s.execute(text("""
            SELECT id, source, occurred_at, COALESCE(item_class, '') AS cls, coalesce(title, '') AS title,
                   (coalesce(title, '') || ' ' || coalesce(body_text, '')) ILIKE '%' || :t || '%' AS names_it
            FROM source_items ORDER BY occurred_at NULLS LAST, id"""), {"t": TERM}).mappings().all()
        items = threads._items(s)
        eligible = {it.id for it in items}  # what the threads stage reads: life sources, never notices or marketing
        term_items = threads._by_time([it for it in items if TERM in threads._terms(f"{it.title} {it.body}")])
        span_days = max(1.0, (term_items[-1].occurred_at - term_items[0].occurred_at).total_seconds() / 86400)
        background = len(term_items) / span_days * threads.BURST_DAYS
        bursts = [(term_items[lo], term_items[hi], term_items[lo:hi + 1]) for lo, hi in threads._bursts(term_items)]
        term_ids = {it.id for it in term_items}

        records, out_reason = [], Counter()
        for r in rows:
            if r["id"] in members:
                role = "member"
            elif r["id"] in evidence:
                role = "evidence"
            elif r["names_it"]:
                role = "names-out"
                reason = ("marketing" if r["cls"] == "marketing" else "undated" if not r["occurred_at"]
                          else "outside the trip")
                out_reason[(reason, r["source"])] += 1
            else:
                role = "other"
            records.append({"id": r["id"], "lane": LANE.get(r["source"], r["source"]), "source": r["source"],
                            "at": r["occurred_at"].isoformat() if r["occurred_at"] else None,
                            "day": day(r["occurred_at"]), "class": r["cls"], "role": role, "names": r["names_it"],
                            "term": r["id"] in term_ids, "eligible": r["id"] in eligible,
                            "title": r["title"][:90] if role in ("member", "evidence", "names-out") else None})

        # Who went, and why: the trip's INVOLVED_IN links with their reason and the records they cite.
        people = []
        for p in s.execute(text("""
                SELECT pn.name, e.props->>'why' AS why, e.props->>'verified_by' AS checked_by,
                       array_agg(DISTINCT si.source) FILTER (WHERE si.source IS NOT NULL) AS sources,
                       count(DISTINCT ev.source_item_id) AS cited
                FROM edges e JOIN nodes pn ON pn.id = e.src
                LEFT JOIN edge_evidence ev ON ev.edge_id = e.id LEFT JOIN source_items si ON si.id = ev.source_item_id
                WHERE e.dst = :t AND e.type = 'INVOLVED_IN' GROUP BY pn.name, e.id ORDER BY pn.name"""),
                {"t": trip["id"]}).mappings():
            people.append(dict(p))
        chat_members = s.execute(text("""
            SELECT DISTINCT COALESCE(h.name, pn.name) FROM nodes c JOIN edges it ON it.dst = c.id AND it.type = 'IN_THREAD'
            JOIN edges x ON x.src = it.src AND x.type = 'RECEIVED' JOIN nodes pn ON pn.id = x.dst
            LEFT JOIN canonical k ON k.node_id = pn.id LEFT JOIN nodes h ON h.id = k.canonical_id
            WHERE c.type = 'Thread' AND c.name = 'Lisbon spring break' ORDER BY 1""")).scalars().all()

        # Who wrote what in those months: each message Dana, Sofia, Rafael and Theo sent (from any of their identities),
        # in the trip or not, with its conversation. The poster's "who went" figure draws one row per person.
        activity = {}
        for name in ("Dana Kimura", "Sofia Lindgren", "Rafael Ortiz", "Theo Marsh"):
            activity[name] = [{"id": r["id"], "day": day(r["occurred_at"]), "source": r["source"],
                               "conversation": r["conversation"], "in_trip": r["id"] in members}
                              for r in s.execute(text("""
                SELECT DISTINCT si.id, si.source, si.occurred_at, th.name AS conversation
                FROM nodes p LEFT JOIN canonical c ON c.node_id = p.id
                JOIN edges sent ON sent.src = p.id AND sent.type = 'SENT'
                JOIN nodes m ON m.id = sent.dst JOIN source_items si ON si.id = m.source_item_id
                LEFT JOIN edges it ON it.src = m.id AND it.type = 'IN_THREAD' LEFT JOIN nodes th ON th.id = it.dst
                WHERE p.type = 'Person' AND COALESCE(c.canonical_id, p.id) IN (
                      SELECT COALESCE(c2.canonical_id, n2.id) FROM nodes n2 LEFT JOIN canonical c2 ON c2.node_id = n2.id
                      WHERE n2.type = 'Person' AND n2.name = :n)
                  AND si.occurred_at >= '2025-01-01' AND si.occurred_at < '2025-05-01'
                ORDER BY si.occurred_at"""), {"n": name}).mappings()]

        # Identities: Dana (one person, four identities) and the two Alex Chens.
        def identities(name: str) -> list[dict]:
            return [dict(r) for r in s.execute(text("""
                SELECT n.id, n.key, COALESCE(h.key, n.key) AS head FROM nodes n LEFT JOIN canonical c ON c.node_id = n.id
                LEFT JOIN nodes h ON h.id = c.canonical_id WHERE n.type = 'Person' AND n.name = :n ORDER BY n.key"""),
                {"n": name}).mappings()]

        def joins(name: str) -> list[dict]:
            return [dict(r) for r in s.execute(text("""
                SELECT a.key AS a, b.key AS b, e.extractor, e.confidence, e.props FROM edges e
                JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
                WHERE e.type = 'SAME_AS' AND a.name = :n AND b.name = :n ORDER BY a.key, b.key"""), {"n": name}).mappings()]

        # The map of her life: what sits under what (organizations, roles, threads), and her closest people.
        placed = [dict(r) for r in s.execute(text("""
            SELECT a.name AS child, a.props->>'kind' AS child_kind, b.name AS parent, b.type AS parent_type,
                   b.props->>'kind' AS parent_kind, e.extractor
            FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
            WHERE e.type = 'PART_OF' AND e.extractor IN ('backbone', 'profile', 'hierarchy')
              AND a.type = 'Project' ORDER BY b.name, a.name""")).mappings()]
        projects = [dict(r) for r in s.execute(text("""
            SELECT p.name, p.props->>'kind' AS kind, p.props->>'derived' AS derived, p.props->>'start' AS start,
                   p.props->>'end' AS end, (p.props->>'records')::int AS records, p.props->'sources' AS sources
            FROM nodes p WHERE p.type = 'Project' ORDER BY p.name""")).mappings()]
        orgs = s.execute(text("""SELECT DISTINCT o.name FROM edges e JOIN nodes o ON o.id = e.dst
                                 JOIN nodes me ON me.id = e.src AND COALESCE((me.props->>'self')::bool, false)
                                 WHERE e.type = 'WORKED_AT' AND e.extractor IN ('profile', 'linkedin')
                                 ORDER BY 1""")).scalars().all()

        counts = dict(s.execute(text("""
            SELECT 'records', count(*) FROM source_items
            UNION ALL SELECT 'kinds', count(DISTINCT source) FROM source_items
            UNION ALL SELECT 'chunks', count(*) FROM chunks
            UNION ALL SELECT 'nodes', count(*) FROM nodes
            UNION ALL SELECT 'links', count(*) FROM edges
            UNION ALL SELECT 'identities', count(*) FROM nodes WHERE type = 'Person' AND COALESCE(props->>'kind', '') <> 'service'
            UNION ALL SELECT 'people', count(DISTINCT COALESCE(c.canonical_id, n.id)) FROM nodes n
                LEFT JOIN canonical c ON c.node_id = n.id WHERE n.type = 'Person' AND COALESCE(n.props->>'kind', '') <> 'service'
            UNION ALL SELECT 'services', count(*) FROM nodes WHERE type = 'Person' AND props->>'kind' = 'service'
            UNION ALL SELECT 'threads', count(*) FROM nodes WHERE type = 'Project' AND props->>'derived' = 'threads'
                AND NOT COALESCE((props->>'umbrella')::bool, false)
            UNION ALL SELECT 'organizations', count(*) FROM nodes WHERE type = 'Organization'
            UNION ALL SELECT 'settled', count(*) FROM edges WHERE props->>'verified_by' = 'evidence'
        """)).all())
        counts["thread_eligible"] = len(items)

    gold = json.loads(Path("igneous/persona/gold/threads.json").read_text())
    gold_threads = gold if isinstance(gold, list) else gold.get("threads", [])
    data = {
        "gold": {"participants": sum(len(t.get("participants") or []) for t in gold_threads),
                 "not_participants": sum(len(t.get("not_participants") or []) for t in gold_threads)},
        "trip": {"name": trip["name"], "key": trip["key"], "start": day(datetime.fromisoformat(trip["props"]["start"])),
                 "end": day(datetime.fromisoformat(trip["props"]["end"])), "records": len(members),
                 "sources": dict(Counter(r["source"] for r in records if r["role"] == "member")),
                 "evidence": len(evidence), "chat_members": chat_members, "people": people,
                 "activity": activity},
        "term": {"term": TERM, "eligible_with_term": len(term_items), "first": day(term_items[0].occurred_at),
                 "last": day(term_items[-1].occurred_at), "span_days": round(span_days),
                 "background_per_window": round(background, 2), "window_days": threads.BURST_DAYS,
                 "bursts": [{"from": day(a.occurred_at), "to": day(b.occurred_at), "records": len(w),
                             "sources": dict(Counter(r.source for r in w))} for a, b, w in bursts],
                 "rules": {"min_items": threads.MIN_ITEMS, "min_sources": threads.MIN_SOURCES,
                           "burst_days": threads.BURST_DAYS, "max_df": threads.MAX_DF,
                           "background_floor": threads.BACKGROUND_FLOOR, "pad_days": threads.PAD.days},
                 "names_it": sum(1 for r in records if r["names"]),
                 "members_naming_it": sum(1 for r in records if r["names"] and r["role"] == "member"),
                 "left_out": [{"reason": k[0], "source": k[1], "records": v} for k, v in sorted(out_reason.items())]},
        "identities": {"dana": identities("Dana Kimura"), "dana_joins": joins("Dana Kimura"),
                       "alex": identities("Alex Chen"), "alex_joins": joins("Alex Chen")},
        "life": {"placed": placed, "projects": projects, "orgs": orgs},
        "counts": counts,
        "records": records,
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "data.json").write_text(json.dumps(data, indent=1, default=str))
    print(json.dumps({k: v for k, v in data.items() if k not in ("records", "life")}, indent=1, default=str)[:6000])


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "inputs"))
