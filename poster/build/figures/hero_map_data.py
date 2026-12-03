"""Data for the hero map: the synthetic student's graph around its owner, read-only from igneous_persona_poster.

Every query runs through psql with default_transaction_read_only=on. `gather()` returns the values the figure draws,
each with the query it came from; hero_map.py writes them to build/data/hero_map.json."""
import json
import os
import subprocess

DB = "igneous_persona_poster"


def q(sql: str):
    """Rows of `sql` as a list of dicts (read-only session)."""
    env = dict(os.environ, PGPASSWORD="igneous", PGOPTIONS="-c default_transaction_read_only=on")
    wrapped = f"SELECT COALESCE(json_agg(t), '[]'::json) FROM ({sql}) t"
    out = subprocess.run(["psql", "-X", "-A", "-t", "-h", "localhost", "-U", "igneous", "-d", DB, "-v",
                          "ON_ERROR_STOP=1"], input=wrapped, env=env, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


Q = {
    "owner": "SELECT id, key, name FROM nodes WHERE type = 'Person' AND key = 'me'",
    # The organizations you studied or worked at: what the backbone stage places chapters under.
    "orgs": """SELECT DISTINCT o.id, o.key, o.name, o.props->>'kind' AS kind, (o.props->>'thread')::bigint AS thread
               FROM edges e JOIN nodes o ON o.id = e.dst
               WHERE e.src = (SELECT id FROM nodes WHERE type = 'Person' AND key = 'me') AND e.type = 'WORKED_AT'
               ORDER BY o.name""",
    "you_org_links": """SELECT e.id, o.name AS org, e.type, e.extractor, e.props->>'why' AS why, e.source_item_id,
                          (SELECT count(*) FROM edge_evidence ev WHERE ev.edge_id = e.id) AS evidence_rows
                        FROM edges e JOIN nodes o ON o.id = e.dst
                        WHERE e.src = (SELECT id FROM nodes WHERE type = 'Person' AND key = 'me')
                          AND e.type = 'WORKED_AT' ORDER BY o.name, e.extractor""",
    # Chapters (props.derived = 'threads') and the backbone's org threads and roles.
    "projects": """SELECT id, key, name, props->>'derived' AS derived, props->>'kind' AS kind,
                     (props->>'records')::int AS records, props->>'start' AS start, props->>'end' AS end_,
                     props->'sources' AS sources
                   FROM nodes WHERE type = 'Project' AND props->>'derived' IN ('threads', 'backbone') ORDER BY key""",
    "registry": """SELECT key, name, origin, anchor, span_start, span_end FROM thread_registry
                   WHERE status = 'active' ORDER BY key""",
    # Where Igneous placed each chapter: PART_OF between Projects, by the backbone (inferred) or your profile (read).
    "placements": """SELECT e.id, e.src, a.name AS child, e.dst, b.name AS parent, e.extractor, e.confidence,
                       e.props->>'why' AS why, e.source_item_id,
                       (SELECT count(*) FROM edge_evidence ev WHERE ev.edge_id = e.id) AS evidence_rows,
                       (SELECT count(*) FROM edge_evidence ev WHERE ev.edge_id = e.id
                          AND ev.source_item_id IS NOT NULL) AS evidence_records
                     FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
                     WHERE e.type = 'PART_OF' AND a.type = 'Project' AND b.type = 'Project'
                       AND e.extractor IN ('backbone', 'profile') ORDER BY b.name, a.name""",
    # Who took part in each chapter, and who is only mentioned in it.
    "people_links": """SELECT e.id, e.src, p.key AS person_key, p.name AS person, e.dst, c.name AS chapter, e.type,
                         e.extractor, e.props->>'role' AS role, COALESCE((e.props->>'direct')::bool, false) AS direct,
                         e.props->>'why' AS why, e.props->>'verdict' AS verdict,
                         e.props->>'verified_by' AS verified_by,
                         (SELECT count(*) FROM edge_evidence ev WHERE ev.edge_id = e.id
                            AND ev.source_item_id IS NOT NULL) AS evidence_records
                       FROM edges e JOIN nodes p ON p.id = e.src JOIN nodes c ON c.id = e.dst
                       WHERE p.type = 'Person' AND c.type = 'Project' AND c.props->>'derived' = 'threads'
                         AND e.type IN ('INVOLVED_IN', 'RELATED_TO') ORDER BY c.name, p.name""",
    "verdicts": """SELECT src_key, dst_key, type, extractor, evidence, verdict, confidence, reason, source
                   FROM edge_verdicts ORDER BY dst_key, src_key""",
    # The opened link and its records.
    "opened": """SELECT e.id, p.name AS person, p.key AS person_key, c.name AS chapter, c.key AS chapter_key, e.type,
                   e.extractor, e.confidence, e.props
                 FROM edges e JOIN nodes p ON p.id = e.src JOIN nodes c ON c.id = e.dst
                 WHERE p.type = 'Person' AND p.name = 'Dana Kimura' AND c.type = 'Project'
                   AND c.name LIKE 'Iceland %' AND e.type = 'INVOLVED_IN'""",
    "opened_records": """SELECT si.id, si.source, si.item_class, si.title,
                           to_char(si.occurred_at AT TIME ZONE 'America/New_York', 'YYYY-MM-DD') AS local_day,
                           ev.kind
                         FROM edge_evidence ev JOIN edges e ON e.id = ev.edge_id
                         JOIN nodes p ON p.id = e.src JOIN nodes c ON c.id = e.dst
                         JOIN source_items si ON si.id = ev.source_item_id
                         WHERE p.name = 'Dana Kimura' AND c.name LIKE 'Iceland %' AND e.type = 'INVOLVED_IN'
                         ORDER BY si.occurred_at DESC""",
    # The chapter's group chat: its days among the chapter's records, and on which of them Dana wrote.
    "iceland_chat_days": """SELECT si.id, si.title,
                              to_char(si.occurred_at AT TIME ZONE 'America/New_York', 'YYYY-MM-DD') AS local_day,
                              EXISTS (SELECT 1 FROM nodes m JOIN edges s ON s.dst = m.id AND s.type = 'SENT'
                                      JOIN nodes p ON p.id = s.src
                                      WHERE m.source_item_id = si.id AND p.name = 'Dana Kimura') AS dana_wrote
                            FROM edges e JOIN nodes c ON c.id = e.dst JOIN source_items si ON si.id = e.source_item_id
                            WHERE c.name LIKE 'Iceland %' AND c.type = 'Project' AND e.type = 'PART_OF'
                              AND e.extractor = 'threads' AND si.source = 'takeout_chat'
                            ORDER BY si.occurred_at""",
    "contrast": """SELECT e.id, p.name AS person, c.name AS chapter, e.type, e.props, si.source, si.title,
                     to_char(si.occurred_at AT TIME ZONE 'America/New_York', 'YYYY-MM-DD') AS local_day
                   FROM edges e JOIN nodes p ON p.id = e.src JOIN nodes c ON c.id = e.dst
                   LEFT JOIN edge_evidence ev ON ev.edge_id = e.id LEFT JOIN source_items si ON si.id = ev.source_item_id
                   WHERE p.type = 'Person' AND c.name LIKE 'Iceland %' AND e.type = 'RELATED_TO'
                     AND e.props->>'role' = 'mentioned' ORDER BY si.occurred_at""",
    # The dataset tag.
    "tag": """SELECT (SELECT count(*) FROM source_items) AS records,
                     (SELECT count(DISTINCT source) FROM source_items) AS record_types,
                     (SELECT count(*) FROM llm_cache) AS model_answers_cached,
                     (SELECT result->'verify'->'result' FROM jobs WHERE kind = 'pipeline'
                        ORDER BY started_at DESC LIMIT 1) AS verify_result,
                     (SELECT to_char(min(occurred_at), 'YYYY-MM') FROM source_items
                        WHERE occurred_at >= '2024-08-01') AS bulk_first_month,
                     (SELECT to_char(max(occurred_at), 'YYYY-MM') FROM source_items) AS last_month""",
}


def gather() -> dict:
    return {name: {"query": " ".join(sql.split()), "rows": q(sql)} for name, sql in Q.items()}


if __name__ == "__main__":
    print(json.dumps(gather(), indent=1, default=str)[:20000])
