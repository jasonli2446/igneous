-- consistency figure: one record's neighbourhood and what the deletion rule would take with it, read-only.
-- Run: psql -X -At -v xid='<external_id>' -f consistency.sql  (with PGOPTIONS='-c default_transaction_read_only=on')
-- "Without R" applies the rule's own definitions (migrations 0012 and 0020) with R as the record leaving:
--   a node stays while node_held(n, R): it is the owner, a record other than R supports it (spine_node_support), or
--   (not a message/thread/event/file/folder/place) an edge with a record other than R behind it touches it;
--   an edge stays while edge_backed(e, e.source_item_id, R): its own record is another one, it has evidence from
--   another record, or a record other than R supports it (spine_edge_support); and while both its ends stay.
\set ON_ERROR_STOP on
WITH rec AS (
  SELECT id, source, external_id, title, occurred_at, raw_meta FROM source_items
  WHERE source = 'email' AND external_id = :'xid'
), touched_e AS (                 -- every edge the record supports, is the record of, or is cited by
  SELECT e.id FROM edges e, rec WHERE e.source_item_id = rec.id
  UNION SELECT y.edge_id FROM spine_edge_support y, rec WHERE y.source_item_id = rec.id
  UNION SELECT v.edge_id FROM edge_evidence v, rec WHERE v.source_item_id = rec.id
), touched_n AS (                 -- every node it supports or is, and the ends of those edges
  SELECT x.node_id AS id FROM spine_node_support x, rec WHERE x.source_item_id = rec.id
  UNION SELECT n.id FROM nodes n, rec WHERE n.source_item_id = rec.id
  UNION SELECT e.src FROM edges e WHERE e.id IN (SELECT id FROM touched_e)
  UNION SELECT e.dst FROM edges e WHERE e.id IN (SELECT id FROM touched_e)
), ctx_e AS (                     -- context: the other links between those nodes (none of them cites the record)
  SELECT e.id FROM edges e
  WHERE e.src IN (SELECT id FROM touched_n) AND e.dst IN (SELECT id FROM touched_n)
    AND e.type <> 'SAME_AS' AND e.id NOT IN (SELECT id FROM touched_e)
), node_rows AS (
  SELECT n.id, n.type, n.key, n.name, n.source_item_id AS own_record,
         (SELECT c.canonical_id FROM canonical c WHERE c.node_id = n.id) AS identity_head,
         (SELECT count(*) FROM spine_node_support x WHERE x.node_id = n.id) AS support_records,
         (SELECT count(*) FROM spine_node_support x, rec WHERE x.node_id = n.id AND x.source_item_id <> rec.id)
           AS support_records_other,
         (SELECT json_object_agg(src, k) FROM (
             SELECT si.source AS src, count(*) AS k FROM spine_node_support x
             JOIN source_items si ON si.id = x.source_item_id, rec
             WHERE x.node_id = n.id AND x.source_item_id <> rec.id GROUP BY si.source) z) AS other_by_source,
         (SELECT count(DISTINCT r) FROM (   -- records behind the links that touch it (what holds a chapter)
             SELECT e.source_item_id AS r FROM edges e WHERE (e.src = n.id OR e.dst = n.id)
             UNION SELECT v.source_item_id FROM edge_evidence v JOIN edges e ON e.id = v.edge_id
               WHERE (e.src = n.id OR e.dst = n.id)
             UNION SELECT y.source_item_id FROM spine_edge_support y JOIN edges e ON e.id = y.edge_id
               WHERE (e.src = n.id OR e.dst = n.id)) z, rec WHERE z.r IS NOT NULL AND z.r <> rec.id)
           AS link_records_other,
         (SELECT count(DISTINCT x.source_item_id) FROM canonical c1 JOIN canonical c2 ON c2.canonical_id = c1.canonical_id
            JOIN spine_node_support x ON x.node_id = c2.node_id, rec
            WHERE c1.node_id = n.id AND x.source_item_id <> rec.id) AS identity_records_other,
         node_held(n.id, (SELECT id FROM rec)) AS held_without
  FROM nodes n WHERE n.id IN (SELECT id FROM touched_n)
), edge_rows AS (
  SELECT e.id, e.type, e.extractor, e.src, e.dst, e.source_item_id AS own_record, e.confidence, e.props,
         e.id IN (SELECT id FROM touched_e) AS touches_record,
         (SELECT count(*) FROM spine_edge_support y WHERE y.edge_id = e.id) AS support_records,
         (SELECT count(*) FROM spine_edge_support y, rec WHERE y.edge_id = e.id AND y.source_item_id <> rec.id)
           AS support_records_other,
         (SELECT count(*) FROM edge_evidence v WHERE v.edge_id = e.id) AS evidence_rows,
         (SELECT count(*) FROM edge_evidence v, rec WHERE v.edge_id = e.id
            AND v.source_item_id IS DISTINCT FROM rec.id) AS evidence_rows_other,
         (SELECT json_agg(json_build_object('record', v.source_item_id, 'kind', v.kind, 'source', si.source,
                                            'title', si.title, 'date', si.occurred_at::date) ORDER BY si.occurred_at)
            FROM edge_evidence v LEFT JOIN source_items si ON si.id = v.source_item_id WHERE v.edge_id = e.id)
           AS evidence,
         edge_backed(e.id, e.source_item_id, (SELECT id FROM rec)) AS backed_without
  FROM edges e WHERE e.id IN (SELECT id FROM touched_e UNION SELECT id FROM ctx_e)
)
SELECT json_build_object(
  'database', current_database(),
  'read_at', now(),
  'read_only', current_setting('default_transaction_read_only'),
  'records_total', (SELECT count(*) FROM source_items),
  'graph_version', (SELECT version FROM graph_version),
  'gc_queues_empty', (SELECT count(*) FROM spine_gc_nodes) + (SELECT count(*) FROM spine_gc_edges) = 0,
  'record', (SELECT json_build_object('id', id, 'source', source, 'external_id', external_id, 'title', title,
                                      'occurred_at', occurred_at, 'from', raw_meta->'from', 'to', raw_meta->'to',
                                      'cc', raw_meta->'cc') FROM rec),
  'nodes', (SELECT json_agg(row_to_json(node_rows) ORDER BY id) FROM node_rows),
  'edges', (SELECT json_agg(row_to_json(edge_rows) ORDER BY id) FROM edge_rows)
);
