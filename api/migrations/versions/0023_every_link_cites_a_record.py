"""Every link cites the records it rests on.

- `node_held`: an identity link (SAME_AS) holds neither identity. Each identity is kept by its own records (or by a
  link of yours, or another stage's link with a record behind it), so a link entity resolution or the self stage made,
  which cites the records of both identities, never keeps an identity whose records went: it goes with it.
- A reply a quoted header names (extractor 'spine-quoted', graph/quoted.py) is read from the reply: it lists the
  reply's records in `spine_edge_support`, points at one of them and spans their times, as a link a header gives
  does.
- A reply inferred within its thread is the 'replies' stage's (graph/replies.py), a derived stage, not the spine's
  ('spine-inferred'): it cites the reply's records (`edge_evidence`), and a deleted record takes it as it takes any
  derived link, so `source_items_take_derived` no longer leaves it to the spine. Your corrections that name it (their
  verdicts, the links an undo brings back) name it by its new extractor.

The links of entity resolution and of the self stage cite their records from the next rebuild on (resolve scores
again: its links are of an older VERSION; the self stage makes its links every run).

Revision ID: 0023
Revises: 0022
"""
from alembic import op

revision = "0023"
down_revision = "0022"

RECORDS = "'Message', 'Thread', 'Event', 'File', 'Folder', 'Place'"  # node types that are their records
KEPT_BEFORE = "'spine', 'contacts', 'github', 'linkedin', 'spine-quoted', 'spine-inferred', 'user'"
KEPT = "'spine', 'contacts', 'github', 'linkedin', 'spine-quoted', 'user'"  # spine.RECORD_EXTRACTORS, and yours


def _node_held(identity_links_hold: bool) -> str:
    """node_held (migrations 0012, 0013 and 0020): with `identity_links_hold`, as 0020 made it (any link with a record
    behind it holds a node that isn't its records); without, as this one makes it (an identity link holds neither
    identity)."""
    but = "" if identity_links_hold else " AND e.type <> 'SAME_AS'"
    by = "(u.extractor = 'user' OR u.extractor LIKE 'agent:%')"
    return f"""
        CREATE OR REPLACE FUNCTION node_held(node bigint, leaving bigint) RETURNS boolean LANGUAGE sql STABLE AS $$
            SELECT (n.type = 'Person' AND n.key = 'me')
                OR EXISTS (SELECT 1 FROM spine_node_support x WHERE x.node_id = n.id
                           AND x.source_item_id IS DISTINCT FROM leaving)
                OR (n.type <> ALL (ARRAY[{RECORDS}]) AND (
                    EXISTS (SELECT 1 FROM edges u WHERE u.src = n.id AND {by})
                    OR EXISTS (SELECT 1 FROM edges u WHERE u.dst = n.id AND {by})
                    OR EXISTS (SELECT 1 FROM edges e WHERE e.src = n.id{but}
                               AND edge_backed(e.id, e.source_item_id, leaving))
                    OR EXISTS (SELECT 1 FROM edges e WHERE e.dst = n.id{but}
                               AND edge_backed(e.id, e.source_item_id, leaving))))
            FROM nodes n WHERE n.id = node
        $$;
    """


def _take_derived(kept: str) -> str:
    """source_items_take_derived (migration 0012), leaving the edges of the extractors `kept` to the spine and you."""
    return f"""
        CREATE OR REPLACE FUNCTION source_items_take_derived() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            hit bigint[];
            reached bigint[];
        BEGIN
            SELECT array_agg(e.id) INTO hit FROM edges e
            WHERE e.id IN (SELECT id FROM edges WHERE source_item_id = OLD.id
                           UNION SELECT edge_id FROM edge_evidence WHERE source_item_id = OLD.id)
              AND e.extractor <> ALL (ARRAY[{kept}]);
            DELETE FROM edge_evidence WHERE source_item_id = OLD.id;
            IF hit IS NOT NULL THEN
                WITH gone AS (
                    DELETE FROM edges e WHERE e.id = ANY (hit) AND NOT edge_backed(e.id, e.source_item_id, OLD.id)
                    RETURNING e.src, e.dst)
                SELECT array_agg(DISTINCT x) INTO reached FROM (SELECT src FROM gone UNION SELECT dst FROM gone) g(x);
                UPDATE edges e SET source_item_id = (SELECT min(ev.source_item_id) FROM edge_evidence ev
                                                     WHERE ev.edge_id = e.id)
                WHERE e.id = ANY (hit) AND e.source_item_id = OLD.id;
            END IF;
            DELETE FROM nodes n
            WHERE (n.source_item_id = OLD.id OR n.id = ANY (COALESCE(reached, '{{}}')))
              AND NOT EXISTS (SELECT 1 FROM spine_node_support x WHERE x.node_id = n.id)
              AND NOT EXISTS (SELECT 1 FROM spine_gc_nodes q WHERE q.node_id = n.id)
              AND NOT node_held(n.id, OLD.id);
            RETURN OLD;
        END $$;
    """


def _renamed(old: str, new: str) -> str:
    """Every stored mention of the extractor `old` as `new`: links, the links the verifier dropped, verdicts, and the
    links and verdicts a correction keeps for its undo."""
    return f"""
        UPDATE edges SET extractor = '{new}' WHERE extractor = '{old}';
        UPDATE edges_dropped SET extractor = '{new}' WHERE extractor = '{old}';
        UPDATE edge_verdicts SET extractor = '{new}' WHERE extractor = '{old}';
        UPDATE overrides SET data = CAST(replace(CAST(data AS text), '"extractor": "{old}"', '"extractor": "{new}"')
                                         AS jsonb)
        WHERE strpos(CAST(data AS text), '"extractor": "{old}"') > 0;
    """


def upgrade():
    op.execute(_node_held(identity_links_hold=False))
    op.execute(_take_derived(KEPT))
    op.execute("""
        INSERT INTO spine_edge_support (edge_id, source_item_id, represents, valid_from, valid_to)
        SELECT e.id, ns.source_item_id, true, si.occurred_at, si.occurred_at FROM edges e
        JOIN spine_node_support ns ON ns.node_id = e.src AND ns.represents
        JOIN source_items si ON si.id = ns.source_item_id
        WHERE e.type = 'REPLIES_TO' AND e.extractor = 'spine-quoted'
        ON CONFLICT (edge_id, source_item_id) DO NOTHING;
        UPDATE edges e SET source_item_id = n.source_item_id FROM nodes n
        WHERE n.id = e.src AND e.type = 'REPLIES_TO' AND e.extractor = 'spine-quoted'
          AND e.source_item_id IS DISTINCT FROM n.source_item_id;
        UPDATE edges e SET valid_from = x.f, valid_to = x.t
        FROM (SELECT y.edge_id, min(y.valid_from) AS f, max(y.valid_to) AS t FROM spine_edge_support y
              JOIN edges r ON r.id = y.edge_id AND r.extractor = 'spine-quoted' GROUP BY y.edge_id) x
        WHERE e.id = x.edge_id AND (e.valid_from IS DISTINCT FROM x.f OR e.valid_to IS DISTINCT FROM x.t);
    """)
    op.execute(_renamed("spine-inferred", "replies"))
    op.execute("""
        UPDATE edges SET extractor_version = '1' WHERE extractor = 'replies';
        INSERT INTO edge_evidence (edge_id, source_item_id, kind, detail)
        SELECT e.id, ns.source_item_id, 'reply', '{}' FROM edges e
        JOIN spine_node_support ns ON ns.node_id = e.src AND ns.represents
        WHERE e.type = 'REPLIES_TO' AND e.extractor = 'replies'
        ORDER BY e.id, ns.source_item_id;
    """)


def downgrade():
    # The code before this cites no record on an identity link or an inferred reply, and none it reads on a quoted
    # one (whose support rows would queue it for the spine to delete: the queue is emptied of them too).
    op.execute("""
        DELETE FROM edge_evidence ev USING edges e
        WHERE ev.edge_id = e.id AND ((e.type = 'SAME_AS' AND e.extractor IN ('er', 'self')) OR e.extractor = 'replies');
        DELETE FROM spine_edge_support y USING edges e WHERE y.edge_id = e.id AND e.extractor = 'spine-quoted';
        DELETE FROM spine_gc_edges q USING edges e WHERE q.edge_id = e.id AND e.extractor = 'spine-quoted';
        UPDATE edges SET source_item_id = NULL WHERE type = 'REPLIES_TO' AND extractor = 'spine-quoted';
    """)
    op.execute(_renamed("replies", "spine-inferred"))
    op.execute(_take_derived(KEPT_BEFORE))
    op.execute(_node_held(identity_links_hold=True))
