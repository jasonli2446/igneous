"""Stage one: the graph read from record metadata (headers, card fields, attendees, file paths). Deterministic, no
model calls.

Which records. A record is pending while `spined_hash` differs from its `content_hash`; whatever changes a record's
content hash clears the marker (the trigger `source_items_content_changed`), a sync or the redact stage alike. `run`
builds pending records in id order, one batch per transaction, and writes
back the hash it read: a record that changes while it runs stays pending, and a run that stops leaves every record it
didn't commit pending.

What each record contributed. `spine_node_support` / `spine_edge_support` list the records each node and edge was
built from. Building a record first removes what it built before, so an update replaces exactly its contribution, and
deleting a record deletes its support rows. Whatever loses a supporting record is queued (database triggers, so a
sync's prune or tombstone counts too) and `settle` deletes what nothing holds any more at the end of the run, by the
rule a deleted record's trigger follows for other stages' nodes too (`node_held`, migrations 0012 and 0013): never the
owner, and no person or organization while an edge of yours or another stage's edge with a record behind it uses it.
(A connection you added to a message is an intent, made again when its record comes back: graph/corrections.py.)
A node several records share (an event series, an email filed in two folders, a Drive file two accounts see, a person
in many messages) stays while any of them remains, and its `source_item_id` points at one of the records it is. An
edge's interval spans what its records observed: a weekly series' attendance runs from the first occurrence to the
last.

What each record says about a node (the name it gives, how strongly, and its props) is stored with its support row,
and the node's name and props are recomputed from the records that support it whenever they change (`refresh`,
SPINE_PROPS), so a changed or deleted record's description goes once no other record gives it, and the result is the
same whatever order the records came in. Each batch writes every node once and classifies every record (item_class)
in the same transaction. Replies come from the built graph: In-Reply-To names its parent by Message-ID,
a quoted "Original Message" header names its parent by time, subject and sender (quoted.py), and mail with neither
infers one within its thread. Each is recomputed for the messages and threads that changed, and so are the flags of
the threads a batch touched. A mail record's thread follows the messages its reply headers name, so a reply always
shares its parent's thread, and a message that began a conversation is in one thread with its replies; mail without
reply headers (Enron) is grouped by subject and participants ("threads" below). A record whose thread follows from
records stored, changed or deleted later is rebuilt (`rethread`).
"""
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parseaddr
from itertools import pairwise

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import source_catalog
from igneous.connectors.mac_contacts import norm_phone
from igneous.graph import dirty, item_class, quoted
from igneous.graph.identity import OWNER_KEY, OWNER_NAME, card_keys
from igneous.graph.names import natural_name
from igneous.graph.organizations import company_key

BATCH = 1000
MAIL = ("email", "gmail")
CONTACTS = source_catalog.CONTACTS  # contact cards: Google Contacts, Contacts.app, contacts exports (vCard)

# These edges represent a discrete message or event, rather than an ongoing relationship.
POINT_IN_TIME_TYPES = frozenset({"SENT", "RECEIVED", "IN_THREAD", "REPLIES_TO", "ATTENDED"})
# Extractors of the edges the spine builds from records (each has spine_edge_support rows), and of those it derives
# from the built graph (replies recovered from quotes and inferred within a thread; recomputed, never supported). A
# deleted record's trigger leaves these to the spine (migration 0012 names them too).
RECORD_EXTRACTORS = ("spine", "contacts", "github", "linkedin")
SPINE_EXTRACTORS = (*RECORD_EXTRACTORS, quoted.EXTRACTOR, "spine-inferred")
# Node types only the spine builds, each of which is its records: nothing but a record holds one (`node_held` in
# migrations 0012 and 0013 names them too). People and organizations are built by other stages too (an
# extracted mention, a resume's employer), so one of those stays while another stage's edge with a record behind it
# uses it.
SPINE_TYPES = ("Message", "Thread", "Event", "File", "Folder", "Place")
# Nodes that are one record (copies of one email, one file two accounts see): named by their record's own title.
TITLED = ("Message", "File")

# What the spine owns on a node it builds. Each record's contribution is stored with its support row
# (spine_node_support: name, rank, props), and `refresh` recomputes the node from the records that remain:
#   - its name, unless you renamed it (props.renamed) or another stage named it (props.named_by other than 'contacts'
#     or 'linkedin'). While entity resolution shows the cluster's name there (props.shown_name), the spine's name
#     waits in props.own_name, where resolve.own_name reads it. With no record naming it, a node shows its key.
#   - props.named_by: 'contacts' or 'linkedin' when the name shown comes from your card or a LinkedIn connection.
#   - the props below, by node type: each the latest supporting record's value (by occurred_at, then the record
#     stored last); one no remaining record gives is removed.
SPINE_PROPS = {
    "Message": ("source", "tool"),
    "Thread": ("source", "tool", "group"),
    "Person": ("email", "handle", "github_login", "linkedin_url", "position"),
    "Event": ("series",),
    "File": ("source", "path", "kind"),
    "Folder": ("path", "kind", "source", "remote"),
    "Place": ("address", "lat", "lng", "place_id"),
    "Organization": ("source",),
}
# Props the spine sets only when it creates a node: the owner's mark (which the self stage keeps) and an
# organization's kind (which the organizations stage decides for the organizations it makes).
CREATION_PROPS = {"Person": ("self",), "Organization": ("kind",)}
# Every other prop belongs to another stage and the spine never writes it: kind and service_reason (self_identity),
# own_name and shown_name (resolve; the spine fills own_name only as said above), item_class, conversational and
# hidden (item_class), renamed, hidden, original_name and merged_names (corrections), named_by 'profile' or 'user',
# named_from and inferred_by (organizations), and any other.

# How strongly a record names a node (spine_node_support.rank). A node shows the strongest name its records give;
# among a card's, a LinkedIn connection's or a stated name, the latest record's; among header names, the one most
# records give, then the longest; among the rest, the longest; ties alphabetically.
RANK_CARD = 6      # your contact card's name for the identifier
RANK_LINKEDIN = 5  # a LinkedIn connection's name
RANK_STATED = 4    # what a record calls itself (the message or file it is) or states (a Drive folder's own name)
RANK_HEADER = 3    # a display name mail headers give an address ("Jordan Lee", "Clifts"), in Enron's X-headers too
RANK_NAMED = 2     # any other name: a subject, a handle, an event title, what an address's local part spells
RANK_FALLBACK = 1  # a placeholder until a record names it: "(no subject)", "Me", "Drive folder"
NAMED_BY = {RANK_CARD: "contacts", RANK_LINKEDIN: "linkedin"}


@dataclass
class _Support:
    """What one record contributes to a node."""
    at: datetime | None = None   # when the record says it happened: among statements, the latest record's wins
    represents: bool = False     # the node is this record (a message, a file, an event occurrence)
    name: str | None = None
    rank: int = 0
    props: dict = field(default_factory=dict)

    def offer(self, name: str, rank: int) -> None:
        if (rank, len(name)) > (self.rank, len(self.name or "")):
            self.name, self.rank = name, rank


@dataclass
class _Node:
    ord: int
    sid: int | None = None       # the first record of this batch the node is
    created: dict = field(default_factory=dict)  # CREATION_PROPS, written only if this batch creates the node
    records: dict[int, _Support] = field(default_factory=dict)  # supporting record -> its contribution


@dataclass
class _Edge:
    ord: int
    confidence: float | None = None
    sid: int | None = None
    records: dict[int, list] = field(default_factory=dict)  # supporting record -> [valid_from, valid_to, the record]


def _least(a, b):
    return b if a is None else a if b is None else min(a, b)


def _greatest(a, b):
    return b if a is None else a if b is None else max(a, b)


def _rows(items: list[dict]) -> str:
    return json.dumps(items, default=str)


class Context:
    """What building a batch needs from outside it: the Message nodes In-Reply-To headers name, each mail record's
    thread (which follows the messages it names and that name it), the calendar events Meet records name, and which
    contact-card identifiers several people's cards share."""

    def __init__(self, s: Session | None = None, rows=(), cards: dict | None = None):
        self.cards = cards or {}
        self.parents: dict[str, str] = {}
        self.threads: dict[int, str] = {}
        self.events: dict[str, str] = {}
        if s is None:
            return
        mids = sorted({r.raw_meta.get("in_reply_to") for r in rows if r.source in MAIL and r.raw_meta.get("in_reply_to")})
        self.parents = parent_keys(s, mids)
        self.threads = thread_keys(s, [r for r in rows if r.source in MAIL])
        eids = sorted({r.raw_meta["event_id"] for r in rows if r.source == "takeout_meet" and r.raw_meta.get("event_id")})
        self.events = event_keys(s, eids)

    def shared(self, identifier: str) -> bool:
        """Whether cards naming two different people both carry this identifier (a family's home phone)."""
        return len({n for n in self.cards.get(identifier, {}).values() if n}) > 1

    def thread(self, item) -> str:
        """The thread a mail record is in (built without a session: from its own headers alone)."""
        return self.threads.get(item.id) or _thread_key(item.raw_meta, item.title)


class Builder:
    """One batch's contributions: nodes merged per (type, key), edges per (src, dst, type, extractor), and the records
    supporting each. `build` adds a record; `flush` writes the batch."""

    def __init__(self, s: Session, context: Context | None = None):
        self.s = s
        self.ctx = context or Context()
        self.item = None
        self.nodes: dict[tuple[str, str], _Node] = {}
        self.refs: set[tuple[str, str]] = set()
        self.edges: dict[tuple, _Edge] = {}
        self.ids: dict[tuple[str, str], int] = {}  # after flush: every node handle's id
        self.new: set[int] = set()                 # after flush: the nodes it created
        self.edge_ids: list[int] = []              # after flush: every edge it wrote

    def build(self, item) -> None:
        """Add one record's contribution (records of a source with no builder contribute nothing)."""
        self.item = item
        builder = BUILDERS.get(item.source)
        if builder:
            builder(self, item)

    def node(self, type_: str, key: str, name: str | None = None, props: dict | None = None, *,
             record: bool = False, rank: int = RANK_NAMED, fallback: str | None = None) -> tuple[str, str]:
        """The node (type, key), supported by the current record, which names it `name` (as strongly as `rank`, or
        `fallback` until a record names it) and gives it `props` (SPINE_PROPS, or CREATION_PROPS; a value of None
        gives nothing). A person's name is taken in the order it is read: "Rangel, Ina" names Ina Rangel
        (`natural_name`). `record`: the node is this record (a message, a file, an event occurrence), so its
        source_item_id may point here."""
        k = (type_, key)
        n = self.nodes.get(k)
        if n is None:
            n = self.nodes[k] = _Node(ord=len(self.nodes))
        rid = self.item.id
        support = n.records.setdefault(rid, _Support(at=self.item.occurred_at))
        support.represents |= record
        if record and n.sid is None:
            n.sid = rid
        if record and type_ in TITLED:
            rank = RANK_STATED  # a message or file is called what its record calls it
        if name and type_ == "Person":
            name = natural_name(name)
        if name and name != key:
            support.offer(name, rank)
        if fallback:
            support.offer(fallback, RANK_FALLBACK)
        for prop, value in (props or {}).items():
            if value is None:
                continue
            if prop in SPINE_PROPS.get(type_, ()):
                support.props[prop] = value
            elif prop in CREATION_PROPS.get(type_, ()):
                n.created[prop] = value
            else:
                raise ValueError(f"the spine doesn't own {type_} prop {prop!r} (SPINE_PROPS, CREATION_PROPS)")
        return k

    def ref(self, type_: str, key: str) -> tuple[str, str]:
        """A node this record links to without building it (a reply's parent): the edge is written only if it exists."""
        k = (type_, key)
        if k not in self.nodes:
            self.refs.add(k)
        return k

    def edge(self, src, dst, type_: str, at=None, *, until=..., record: bool = False, extractor: str = "spine",
             confidence: float | None = None) -> None:
        """An edge between two node handles (or node ids), supported by the current record, which observed it from
        `at` until `until` (by default: `at` for point-in-time types, open-ended otherwise). `record`: the edge's
        source_item_id may point at this record."""
        valid_to = (at if type_ in POINT_IN_TIME_TYPES else None) if until is ... else until
        k = (src, dst, type_, extractor)
        e = self.edges.get(k)
        if e is None:
            e = self.edges[k] = _Edge(ord=len(self.edges))
        rid = self.item.id
        seen = e.records.get(rid)
        if seen is None:
            e.records[rid] = [at, valid_to, record]
        else:
            seen[0], seen[1], seen[2] = _least(seen[0], at), _greatest(seen[1], valid_to), seen[2] or record
        if record and e.sid is None:
            e.sid = rid
        if confidence is not None:
            e.confidence = confidence

    # --- writing ------------------------------------------------------------------------------------------------

    def flush(self) -> None:
        """Write the batch: new nodes, every node's supporting records with what each contributes, the names and
        props that follow from them, then the edges."""
        s = self.s
        handles = list(self.nodes) + sorted(self.refs - set(self.nodes))
        ids = _node_ids(s, handles)
        fresh = [k for k in self.nodes if k not in ids]
        if fresh:
            for i, t, k in s.execute(INSERT_NODES, {"rows": _rows([
                    {"ord": self.nodes[h].ord, "type": h[0], "key": h[1], "props": self.nodes[h].created,
                     "sid": self.nodes[h].sid} for h in fresh])}):
                ids[(t, k)] = i
                self.new.add(i)
            ids.update(_node_ids(s, [h for h in fresh if h not in ids]))  # built meanwhile by another run
        pointless = [(ids[h], n.sid) for h, n in self.nodes.items()
                     if h in ids and ids[h] not in self.new and n.sid is not None]
        if pointless:  # a node first built from records it isn't (a reply's parent, say) now has one it is
            n_, sid_ = zip(*pointless, strict=True)
            s.execute(text("""
                UPDATE nodes n SET source_item_id = r.sid
                FROM unnest(CAST(:n AS bigint[]), CAST(:sid AS bigint[])) AS r(id, sid)
                WHERE n.id = r.id AND n.source_item_id IS NULL
            """), {"n": list(n_), "sid": list(sid_)})
        self.ids = ids
        support = [(ids[h], rid, x) for h, n in self.nodes.items() if h in ids for rid, x in n.records.items()]
        if support:
            n_, r_, x_ = zip(*support, strict=True)
            s.execute(text("""
                INSERT INTO spine_node_support (node_id, source_item_id, at, represents, name, rank, props)
                SELECT * FROM unnest(CAST(:n AS bigint[]), CAST(:r AS bigint[]), CAST(:at AS timestamptz[]),
                                     CAST(:x AS boolean[]), CAST(:name AS text[]), CAST(:rank AS smallint[]),
                                     CAST(:props AS jsonb[]))
                ON CONFLICT (node_id, source_item_id) DO UPDATE SET
                    represents = spine_node_support.represents OR EXCLUDED.represents,
                    name = CASE WHEN EXCLUDED.rank > spine_node_support.rank THEN EXCLUDED.name
                                ELSE spine_node_support.name END,
                    rank = GREATEST(spine_node_support.rank, EXCLUDED.rank),
                    props = spine_node_support.props || EXCLUDED.props
            """), {"n": list(n_), "r": list(r_), "at": [x.at for x in x_], "x": [x.represents for x in x_],
                   "name": [x.name for x in x_], "rank": [x.rank for x in x_],
                   "props": [json.dumps(x.props, default=str) for x in x_]})
            refresh(s, sorted({node for node, _rid, _x in support}))
        self._flush_edges()

    def _flush_edges(self) -> None:
        """Write the batch's edges: new ones with their interval, and every edge's supporting records. An edge that
        existed before gets its interval recomputed from all its support."""
        s = self.s
        merged: dict[tuple, _Edge] = {}
        for (src, dst, type_, ex), e in sorted(self.edges.items(), key=lambda kv: kv[1].ord):
            a = src if isinstance(src, int) else self.ids.get(src)
            b = dst if isinstance(dst, int) else self.ids.get(dst)
            if a is None or b is None or a == b:
                continue  # a reply to a message that isn't built, or an identity linked to itself
            if type_ == "SAME_AS":
                a, b = min(a, b), max(a, b)  # one undirected edge per pair
            k = (a, b, type_, ex)
            if k not in merged:
                merged[k] = _Edge(ord=len(merged), confidence=e.confidence, sid=e.sid)
            m = merged[k]
            m.sid = m.sid or e.sid
            for rid, (f, t, rep) in e.records.items():
                seen = m.records.get(rid)
                m.records[rid] = [f, t, rep] if seen is None else [_least(seen[0], f), _greatest(seen[1], t),
                                                                   seen[2] or rep]
        if not merged:
            return
        keys = list(merged)
        # An edge with an endpoint this flush created can't exist yet.
        maybe = [k for k in keys if k[0] not in self.new and k[1] not in self.new]
        found = _edge_ids(s, maybe)
        old = {found[k][0] for k in found}
        fresh = [k for k in keys if k not in found]
        if fresh:
            span_of = {k: (min((f for f, _t, _x in merged[k].records.values() if f is not None), default=None),
                           max((t for _f, t, _x in merged[k].records.values() if t is not None), default=None))
                       for k in fresh}
            for r in s.execute(text("""
                INSERT INTO edges (src, dst, type, extractor, confidence, source_item_id, valid_from, valid_to)
                SELECT a, b, t, x, c, sid, f, u
                FROM unnest(CAST(:o AS int[]), CAST(:a AS bigint[]), CAST(:b AS bigint[]), CAST(:t AS text[]),
                            CAST(:x AS text[]), CAST(:c AS real[]), CAST(:sid AS bigint[]), CAST(:f AS timestamptz[]),
                            CAST(:u AS timestamptz[])) AS r(o, a, b, t, x, c, sid, f, u)
                ORDER BY o
                ON CONFLICT (src, dst, type, extractor) DO NOTHING
                RETURNING id, src, dst, type, extractor, source_item_id
            """), {"o": [merged[k].ord for k in fresh], "a": [k[0] for k in fresh], "b": [k[1] for k in fresh],
                   "t": [k[2] for k in fresh], "x": [k[3] for k in fresh], "c": [merged[k].confidence for k in fresh],
                   "sid": [merged[k].sid for k in fresh], "f": [span_of[k][0] for k in fresh],
                   "u": [span_of[k][1] for k in fresh]}):
                found[(r.src, r.dst, r.type, r.extractor)] = (r.id, r.source_item_id)
            raced = _edge_ids(s, [k for k in fresh if k not in found])  # written meanwhile by another run
            found.update(raced)
            old |= {i for i, _sid in raced.values()}
        pointless = [(found[k][0], merged[k].sid) for k in keys
                     if k in found and found[k][1] is None and merged[k].sid is not None]
        if pointless:  # an edge first built without a record of its own now has one
            e_, sid_ = zip(*pointless, strict=True)
            s.execute(text("""
                UPDATE edges e SET source_item_id = r.sid
                FROM unnest(CAST(:e AS bigint[]), CAST(:sid AS bigint[])) AS r(id, sid)
                WHERE e.id = r.id AND e.source_item_id IS NULL
            """), {"e": list(e_), "sid": list(sid_)})
        support = [(found[k][0], rid, rep, f, t) for k in keys if k in found
                   for rid, (f, t, rep) in merged[k].records.items()]
        e_, r_, x_, f_, t_ = zip(*support, strict=True)
        s.execute(text("""
            INSERT INTO spine_edge_support (edge_id, source_item_id, represents, valid_from, valid_to)
            SELECT * FROM unnest(CAST(:e AS bigint[]), CAST(:r AS bigint[]), CAST(:x AS boolean[]),
                                 CAST(:f AS timestamptz[]), CAST(:t AS timestamptz[]))
            ON CONFLICT (edge_id, source_item_id) DO UPDATE SET
                represents = spine_edge_support.represents OR EXCLUDED.represents,
                valid_from = LEAST(spine_edge_support.valid_from, EXCLUDED.valid_from),
                valid_to = GREATEST(spine_edge_support.valid_to, EXCLUDED.valid_to)
        """), {"e": list(e_), "r": list(r_), "x": list(x_), "f": list(f_), "t": list(t_)})
        self.edge_ids = sorted({found[k][0] for k in keys if k in found})
        span(s, sorted(old))


def _edge_ids(s: Session, keys: list[tuple]) -> dict[tuple, tuple[int, int | None]]:
    """(src, dst, type, extractor) -> (edge id, source_item_id) for the edges that exist."""
    if not keys:
        return {}
    return {(r.src, r.dst, r.type, r.extractor): (r.id, r.source_item_id) for r in s.execute(text("""
        SELECT e.id, e.src, e.dst, e.type, e.extractor, e.source_item_id
        FROM unnest(CAST(:a AS bigint[]), CAST(:b AS bigint[]), CAST(:t AS text[]), CAST(:x AS text[])) AS k(a, b, t, x)
        JOIN edges e ON e.src = k.a AND e.dst = k.b AND e.type = k.t AND e.extractor = k.x
    """), {"a": [k[0] for k in keys], "b": [k[1] for k in keys], "t": [k[2] for k in keys],
           "x": [k[3] for k in keys]})}


def _node_ids(s: Session, handles: list[tuple[str, str]]) -> dict[tuple[str, str], int]:
    if not handles:
        return {}
    return {(t, k): i for i, t, k in s.execute(text("""
        SELECT n.id, n.type, n.key FROM unnest(CAST(:t AS text[]), CAST(:k AS text[])) AS h(type, key)
        JOIN nodes n ON n.type = h.type AND n.key = h.key
    """), {"t": [h[0] for h in handles], "k": [h[1] for h in handles]})}


# A new node is named by its key until `refresh` names it from its records.
INSERT_NODES = text("""
INSERT INTO nodes (type, key, name, props, source_item_id)
SELECT r.type, r.key, r.key, COALESCE(r.props, '{}'), r.sid
FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(ord int, type text, key text, props jsonb, sid bigint)
ORDER BY r.ord
ON CONFLICT (type, key) DO NOTHING
RETURNING id, type, key
""")

# The spine's name and props of each node, from the records that support it (see SPINE_PROPS and the ranks).
REFRESH_NODES = text(f"""
WITH s AS MATERIALIZED (
    SELECT node_id, name, rank, props, at, source_item_id AS record FROM spine_node_support
    WHERE node_id = ANY(CAST(:ids AS bigint[]))),
stated AS (
    SELECT DISTINCT ON (node_id) node_id, name, rank FROM s WHERE rank >= {RANK_STATED} AND name IS NOT NULL
    ORDER BY node_id, rank DESC, at DESC NULLS LAST, record DESC),
header AS (
    SELECT DISTINCT ON (node_id) node_id, name, rank
    FROM (SELECT node_id, name, rank, count(*) AS records FROM s WHERE rank = {RANK_HEADER} AND name IS NOT NULL
          GROUP BY node_id, name, rank) h
    ORDER BY node_id, name ~ '[^[:space:][:punct:][:digit:]] [^[:space:][:punct:][:digit:]]' DESC, records DESC,
             length(name) DESC, name COLLATE "C"),
other AS (
    SELECT DISTINCT ON (node_id) node_id, name, rank FROM s WHERE rank < {RANK_HEADER} AND name IS NOT NULL
    ORDER BY node_id, rank DESC, length(name) DESC, name COLLATE "C"),
best AS (
    SELECT DISTINCT ON (node_id) node_id, name, rank
    FROM (SELECT * FROM stated UNION ALL SELECT * FROM header UNION ALL SELECT * FROM other) c
    ORDER BY node_id, rank DESC),
given AS (
    SELECT node_id, jsonb_object_agg(k, v) AS props
    FROM (SELECT DISTINCT ON (s.node_id, p.key) s.node_id, p.key AS k, p.value AS v
          FROM s CROSS JOIN LATERAL jsonb_each(s.props) p
          ORDER BY s.node_id, p.key, s.at DESC NULLS LAST, s.record DESC) g
    GROUP BY node_id),
owned AS (SELECT * FROM jsonb_to_recordset(CAST(:owned AS jsonb)) AS o(type text, keys text[])),
v AS (
    SELECT n.id, n.name AS was,
           COALESCE(best.name, CASE WHEN n.type = 'Person' AND n.key = :owner THEN :owner_name ELSE n.key END) AS name,
           -- named_by is the spine's unless another stage set it; then so is the name, and a rename is yours
           COALESCE(n.props->>'named_by', 'contacts') IN ('contacts', 'linkedin') AS ours,
           COALESCE((n.props->>'renamed')::bool, false) AS renamed,
           n.props ? 'shown_name' AND n.name = n.props->>'shown_name' AS shown,
           CAST(:named_by AS jsonb)->>CAST(best.rank AS text) AS named_by,
           (n.props - COALESCE(owned.keys, CAST('{{}}' AS text[]))) || COALESCE(given.props, '{{}}') AS props
    FROM nodes n LEFT JOIN best ON best.node_id = n.id LEFT JOIN given ON given.node_id = n.id
    LEFT JOIN owned ON owned.type = n.type
    WHERE n.id = ANY(CAST(:ids AS bigint[]))),
w AS (
    SELECT id,
           CASE WHEN ours AND NOT renamed AND NOT shown THEN name ELSE was END AS name,
           CASE WHEN NOT ours THEN props
                ELSE (props - 'named_by')
                     || CASE WHEN named_by IS NULL THEN '{{}}' ELSE jsonb_build_object('named_by', named_by) END
                     || CASE WHEN NOT renamed AND shown THEN jsonb_build_object('own_name', name) ELSE '{{}}' END
           END AS props
    FROM v)
UPDATE nodes n SET name = w.name, props = w.props
FROM w WHERE n.id = w.id AND (n.name, n.props) IS DISTINCT FROM (w.name, w.props)
""")


def refresh(s: Session, node_ids: list[int]) -> int:
    """Recompute the spine's name and props of these nodes from the records that support them now: what a removed or
    changed record contributed goes when no remaining record gives it. Nothing another stage owns is touched (see
    SPINE_PROPS). Returns the number of nodes changed."""
    if not node_ids:
        return 0
    return s.execute(REFRESH_NODES, {
        "ids": node_ids, "owner": OWNER_KEY, "owner_name": OWNER_NAME,
        "named_by": json.dumps({str(rank): by for rank, by in NAMED_BY.items()}),
        "owned": json.dumps([{"type": t, "keys": list(keys)} for t, keys in SPINE_PROPS.items()]),
    }).rowcount


def span(s: Session, edge_ids: list[int]) -> None:
    """Set each edge's interval to span what its supporting records observed."""
    if edge_ids:
        s.execute(text("""
            UPDATE edges e SET valid_from = x.f, valid_to = x.t
            FROM (SELECT edge_id, min(valid_from) AS f, max(valid_to) AS t FROM spine_edge_support
                  WHERE edge_id = ANY(:ids) GROUP BY edge_id) x
            WHERE e.id = x.edge_id AND (e.valid_from IS DISTINCT FROM x.f OR e.valid_to IS DISTINCT FROM x.t)
        """), {"ids": edge_ids})


# --- what each kind of record builds ------------------------------------------------------------------------------

def _name_from(addr: dict) -> str:
    """The name a record gives an address: its display name unless that is an address, else what the address's local
    part spells ("tim.belden@" reads "Tim Belden")."""
    if addr.get("name") and "@" not in addr["name"]:
        return addr["name"]
    local = addr["email"].split("@")[0]
    return " ".join(w.capitalize() for w in re.split(r"[._]", local) if w)


TWO_WORDS = re.compile(r"[^\W\d_] [^\W\d_]")  # a letter, a space, a letter: "Jordan Lee", not "jlee" or "J."
INITIAL = re.compile(r"[^\W\d_]\.?")  # "J" or "J."


def _abbreviates(shown: str, spelled: str) -> bool:
    """`shown` is `spelled` with its first name cut to an initial: "J. White" for "Jennifer White"."""
    a, b = shown.lower().split(), spelled.lower().split()
    return len(a) >= 2 and len(b) >= 2 and a[-1] == b[-1] and bool(INITIAL.fullmatch(a[0])) and a[0][0] == b[0][0]


def _header_name(addr: dict, x_name: str | None = None) -> tuple[str, int]:
    """The name a mail header gives an address and its rank. Its display name, or else the one Enron's X-headers give
    it (`x_name`, from `x_names`), is a header name ("Rangel, Ina" as "Ina Rangel"); one that reads as a person's
    (two words) is the strongest kind (REFRESH_NODES). The name the address's local part spells ranks below any:
    "Clifts" over coachcfb@'s "Coachcfb", "J. Wise" over ban_bury@'s "Ban Bury", "AnchorDesk" over anchordesk_daily@'s
    "Anchordesk Daily". Unless the header only shortens the full name the address spells: "J. White" is
    jennifer.white@'s "Jennifer White"."""
    if x_name and not (addr.get("name") and "@" not in addr["name"]):
        addr = {**addr, "name": x_name}
    shown = natural_name((addr.get("name") or "").strip(' "'))
    if shown and "@" not in shown and TWO_WORDS.search(shown):
        return shown, RANK_HEADER
    spelled = _name_from({"email": addr["email"]})
    if shown and "@" not in shown and not _abbreviates(shown, spelled):
        return shown, RANK_HEADER
    return spelled, RANK_NAMED


# Enron's mail keeps the display names of its From, To, Cc and Bcc in X-From, X-To, X-cc and X-bcc, each entry as the
# mail system wrote it: an RFC 5322 address ("Mark Skilling" <markskilling@hotmail.com>, Rob Bradley <iertx@hern.org>),
# Exchange's name surname first, unquoted, with its X.500 address (Faircloth, Linda </O=ENRON/OU=NA/CN=RECIPIENTS/...>),
# a name alone (Rosalee Fleming), or an address with what Lotus Notes' gateway added after it (<a@b.org>@ENRON).
X_ENTRY = re.compile(r'(?:"(?:\\.|[^"\\])*"?|<[^<>]*>?|[^,"<])+')      # a list's entries: commas outside "" and <>
X_NAME_ADDR = re.compile(r'((?:"(?:\\.|[^"\\])*"|[^"<])*)<([^<>]*)>')  # an entry's name and its first <address>


def _x_entry(entry: str) -> tuple[str, str, bool]:
    """One X-header entry: its name as the standard address parser reads it, a quoted one with its escapes (or, where
    the parser reads none, as written: an unquoted name with a comma), its <address> lowercased, and whether the name
    is quoted. An entry without an <address> is all name."""
    m = X_NAME_ADDR.match(entry)
    if m is None:
        return entry, "", False
    name, address = parseaddr(m.group(0))
    return name or m.group(1), (address or m.group(2)).strip().lower(), m.group(1).lstrip().startswith('"')


def _x_name(name: str, address: str) -> str | None:
    """`name` as the person an X-header entry names: what comes before an address in it, without a comment
    ("(E-mail)") or the quotes around it, one space between words. None if it names no one: an address, the address's
    own local part ("ccox" <ccox@...>), or nothing with a letter."""
    name = " ".join(re.sub(r"\(.*?\)", " ", name.split("<", 1)[0]).split()).strip(" ,'\"\\")
    if not name or re.search(r"[@>]", name) or not re.search(r"[^\W\d_]", name):
        return None
    return None if name.lower() == address.split("@")[0].lower() else name


def x_names(meta: dict) -> dict[str, str]:
    """Address -> the name Enron's X-headers give it: the sender's in X-From, and a recipient's in its own entry of
    X-To, X-cc or X-bcc, matched by address (an X.500 address matches none). A list's comma can be inside an unquoted
    name ("Zuver, Christina <...>"), so an entry of X-To, X-cc or X-bcc names its address only when its name is quoted
    or the entry before it ended with an address."""
    out: dict[str, str] = {}
    for sender in meta.get("from", [])[:1]:
        if name := _x_name(_x_entry(meta.get("x_from") or "")[0], sender["email"]):
            out[sender["email"]] = name
    recipients = {a["email"] for field_ in ("to", "cc", "bcc") for a in meta.get(field_, [])}
    for header in ("x_to", "x_cc", "x_bcc"):
        after_address = True
        for entry in X_ENTRY.findall(meta.get(header) or ""):
            name, address, quoted = _x_entry(entry)
            if address in recipients and (quoted or after_address) and (name := _x_name(name, address)):
                out.setdefault(address, name)
            after_address = bool(address) or "@" in entry
    return out


REPLY_PREFIX = re.compile(r"^\s*((re|fw|fwd)\s*:\s*)+", re.I)


# --- threads ---------------------------------------------------------------------------------------------------------
#
# Which Thread a mail record is in (its key):
#   - a Gmail message: its Gmail conversation, `gmail:<thread id>`;
#   - any other reply: the thread of the message it answers (In-Reply-To) when that one is stored, else of the
#     message that began the conversation (References' first), so a reply always shares its parent's thread and a
#     reply to a Gmail message joins that conversation; when neither is stored, keyed by the conversation's first
#     message as its headers name it (References' first, else In-Reply-To);
#   - a message without reply headers that another (non-Gmail) message answers or names as its conversation's first:
#     its own Message-ID, the key its replies reach, so a conversation's first message is in one thread with them;
#   - any other message (all of Enron, which has no reply headers): its subject without reply prefixes plus everyone
#     on it, so unrelated messages that share a generic subject ("Thank You") stay apart; mass mail (over 12 people) by
#     its subject alone, and a message without a subject by itself (`solo:`).
# A thread therefore depends on other records: the messages a reply names, and whether any message names a first
# message. `_process` re-checks the stored records a batch names or is named by, and `settle` the members of every
# thread that lost a message (`rethread`), so the same records give the same threads in any order.


def _ancestors(meta: dict) -> list[str]:
    """The Message-IDs a message's reply headers name, nearest first: the message it answers (In-Reply-To), then the
    one that began the conversation (References' first)."""
    own, out = meta.get("message_id"), []
    for mid in (meta.get("in_reply_to"), (meta.get("references") or [None])[0]):
        if mid and mid != own and mid not in out:
            out.append(mid)
    return out


def _subject_key(meta: dict, title: str | None) -> str:
    subj = REPLY_PREFIX.sub("", title or "").strip().lower()
    if not subj:
        return f"solo:{meta.get('fingerprint') or meta.get('message_id')}"
    people = sorted({a["email"] for f in ("from", "to", "cc") for a in meta.get(f, [])})
    # Mass mail (petitions, announcements) is one thread regardless of who sent each copy.
    if len(people) > 12:
        return f"subject:{subj}"
    return f"subject:{subj}|{','.join(people)}"


def _thread_key(meta: dict, title: str | None) -> str:
    """A mail record's thread from its own headers alone, as if nothing else were stored (`thread_keys` reads what is)."""
    if meta.get("gmail_thread_id"):
        return f"gmail:{meta['gmail_thread_id']}"
    ancestors = _ancestors(meta)
    return ancestors[-1] if ancestors else _subject_key(meta, title)


# The mail record carrying each Message-ID, one per ID whatever the order records were stored in: a non-Gmail copy
# first (it continues the chain its replies are on), then by source and external id.
CARRIERS = text("""
SELECT DISTINCT ON (raw_meta->>'message_id') raw_meta->>'message_id' AS mid, raw_meta->>'gmail_thread_id' AS gmail,
       raw_meta->>'in_reply_to' AS in_reply_to, raw_meta->'references' AS refs
FROM source_items WHERE source IN ('email', 'gmail') AND raw_meta->>'message_id' = ANY(:m)
ORDER BY raw_meta->>'message_id', raw_meta->>'gmail_thread_id' IS NOT NULL, source, external_id
""")

# The Message-IDs among :m that a stored non-Gmail message answers (In-Reply-To) or names as its conversation's first
# (References' first). Each header is read through its index: migration 0015 gives the planner statistics on both,
# without which it takes a batch's Message-IDs to match most of the table and reads all of it.
NAMED = text("""
SELECT raw_meta->>'in_reply_to' FROM source_items
WHERE source IN ('email', 'gmail') AND raw_meta->>'gmail_thread_id' IS NULL
  AND raw_meta->>'in_reply_to' IS NOT NULL AND raw_meta->>'in_reply_to' = ANY(:m)
UNION
SELECT raw_meta->'references'->>0 FROM source_items
WHERE source IN ('email', 'gmail') AND raw_meta->>'gmail_thread_id' IS NULL
  AND raw_meta->'references'->>0 IS NOT NULL AND raw_meta->'references'->>0 = ANY(:m)
""")


def _chain_threads(s: Session, mids: set[str]) -> dict[str, str | None]:
    """Each Message-ID's thread: the thread of the mail record carrying it, or None when no stored record does.
    Loads the records each chain passes through, then follows every one to the first that names no stored message:
    a Gmail message (its conversation), a message without reply headers (its own Message-ID: these chains name it),
    or one whose ancestors aren't stored (the first message its headers name). Headers that name each other in a
    circle end at the least Message-ID on it."""
    carriers: dict[str, tuple[str | None, list[str]] | None] = {}
    frontier = set(mids)
    while frontier:
        found = {r.mid: r for r in s.execute(CARRIERS, {"m": sorted(frontier)})}
        for mid in frontier:
            r = found.get(mid)
            carriers[mid] = None if r is None else (r.gmail, [] if r.gmail else _ancestors(
                {"message_id": mid, "in_reply_to": r.in_reply_to, "references": r.refs}))
        frontier = {a for mid in frontier if carriers[mid] for a in carriers[mid][1]} - carriers.keys()
    threads: dict[str, str | None] = {}
    for mid in sorted(mids):
        path, cur = [], mid
        while cur not in threads:
            if cur in path:
                out = min(path[path.index(cur):])
                break
            carrier = carriers[cur]
            if carrier is None:
                out = None
                break
            path.append(cur)
            gmail, ancestors = carrier
            nearest = None if gmail else next((a for a in ancestors if carriers.get(a)), None)
            if nearest is None:
                out = f"gmail:{gmail}" if gmail else ancestors[-1] if ancestors else cur
                break
            cur = nearest
        else:
            out = threads[cur]
        threads.update(dict.fromkeys(path, out))
        threads.setdefault(mid, out)
    return threads


def thread_keys(s: Session, rows) -> dict[int, str]:
    """Each mail record's thread (the rules above), from the records stored now. `rows`: (id, title, raw_meta)."""
    out: dict[int, str] = {}
    replies: dict[int, list[str]] = {}
    alone = []
    for r in rows:
        meta = r.raw_meta or {}
        if meta.get("gmail_thread_id"):
            out[r.id] = f"gmail:{meta['gmail_thread_id']}"
        elif ancestors := _ancestors(meta):
            replies[r.id] = ancestors
        else:
            alone.append(r)
    chains = _chain_threads(s, {a for ancestors in replies.values() for a in ancestors})
    for rid, ancestors in replies.items():
        out[rid] = next((chains[a] for a in ancestors if chains[a]), ancestors[-1])
    mids = sorted({m for r in alone if (m := (r.raw_meta or {}).get("message_id"))})
    named = set(s.execute(NAMED, {"m": mids}).scalars()) if mids else set()
    for r in alone:
        meta = r.raw_meta or {}
        out[r.id] = meta["message_id"] if meta.get("message_id") in named else _subject_key(meta, r.title)
    return out


# The thread each built mail record among :ids is in now: that of the IN_THREAD edge the record supports.
BUILT_THREADS = text("""
SELECT si.id, si.title, si.raw_meta, t.key AS thread
FROM source_items si
JOIN spine_edge_support y ON y.source_item_id = si.id
JOIN edges e ON e.id = y.edge_id AND e.type = 'IN_THREAD'
JOIN nodes t ON t.id = e.dst
WHERE si.id = ANY(:ids) AND si.source IN ('email', 'gmail') AND si.spined_hash = si.content_hash
""")


def rethread(s: Session, ids) -> int:
    """Mark for rebuilding the built mail records among `ids` that are no longer in the thread they were built in (a
    message they name, or a message naming them, was stored, changed or deleted since). Returns how many."""
    rows = s.execute(BUILT_THREADS, {"ids": sorted(set(ids))}).all() if ids else []
    if not rows:
        return 0
    want = thread_keys(s, rows)
    stale = sorted({r.id for r in rows if want[r.id] != r.thread})
    if stale:
        s.execute(text("UPDATE source_items SET spined_hash = NULL WHERE id = ANY(:ids) AND spined_hash = content_hash"),
                  {"ids": stale})
    return len(stale)


# The built mail records whose thread may follow from these Message-IDs: those carrying one that a non-Gmail message
# names (:named) and the non-Gmail messages naming one (:mids).
RELATED = text("""
SELECT id FROM source_items WHERE spined_hash = content_hash AND id <> ALL(:batch) AND id IN (
    SELECT id FROM source_items WHERE source IN ('email', 'gmail') AND raw_meta->>'message_id' = ANY(:named)
    UNION
    SELECT id FROM source_items WHERE source IN ('email', 'gmail') AND raw_meta->>'gmail_thread_id' IS NULL
      AND raw_meta->>'in_reply_to' IS NOT NULL AND raw_meta->>'in_reply_to' = ANY(:mids)
    UNION
    SELECT id FROM source_items WHERE source IN ('email', 'gmail') AND raw_meta->>'gmail_thread_id' IS NULL
      AND raw_meta->'references'->>0 IS NOT NULL AND raw_meta->'references'->>0 = ANY(:mids))
""")


def message_key(meta: dict, item_id: int) -> str:
    """The Message node a mail record builds: its content fingerprint, so copies of one email (Enron files one in
    several folders, each with its own Message-ID; Gmail has one message in two accounts) are one node."""
    return meta.get("fingerprint") or meta.get("message_id") or f"item:{item_id}"


def parent_keys(s: Session, message_ids: list[str]) -> dict[str, str]:
    """Message-ID -> the Message node key of the record carrying it (the first ingested, if several do)."""
    if not message_ids:
        return {}
    out: dict[str, str] = {}
    for mid, rid, fingerprint in s.execute(text("""
        SELECT raw_meta->>'message_id', id, raw_meta->>'fingerprint' FROM source_items
        WHERE source IN ('email', 'gmail') AND raw_meta->>'message_id' = ANY(:m) ORDER BY id
    """), {"m": message_ids}):
        out.setdefault(mid, message_key({"fingerprint": fingerprint, "message_id": mid}, rid))
    return out


def _event_key(source: str, external_id: str, meta: dict) -> str:
    return meta.get("event_key") or f"{source}:{meta.get('series_key') or external_id}"


def calendar_ids(external_id: str, meta: dict) -> set[str]:
    """The Google Calendar ids a calendar record answers to: its own event id (the end of its external id
    "<account>/<calendar>/<event id>", an occurrence's "<event id>_<start>"), and its repeating event's (the end of its
    series_key)."""
    return {x.rsplit("/", 1)[-1] for x in (external_id, meta.get("series_key") or "") if x}


def event_keys(s: Session, event_ids: list[str]) -> dict[str, str]:
    """Calendar event id -> the Event node key of a calendar record for it (`calendar_ids`): a Meet record names the
    event it was joined from by an occurrence's id or by its repeating event's, and finds the one Event either way."""
    if not event_ids:
        return {}
    out: dict[str, str] = {}
    for eid, external_id, meta in s.execute(text("""
        SELECT x.eid, si.external_id, si.raw_meta FROM source_items si
        CROSS JOIN LATERAL (VALUES (regexp_replace(si.external_id, '^.*/', '')),
                                   (regexp_replace(COALESCE(si.raw_meta->>'series_key', ''), '^.*/', ''))) AS x(eid)
        WHERE si.source = 'gcal' AND x.eid = ANY(:e) ORDER BY si.id
    """), {"e": event_ids}):
        out.setdefault(eid, _event_key("gcal", external_id, meta))
    return out


def build_email(b: Builder, item) -> None:
    meta = item.raw_meta
    key = message_key(meta, item.id)
    mid = b.node("Message", key, item.title, {"source": item.source}, record=True, fallback="(no subject)")
    named = x_names(meta)
    for addr in meta.get("from", [])[:1]:
        name, rank = _header_name(addr, named.get(addr["email"]))
        sender = b.node("Person", addr["email"], name, {"email": addr["email"]}, rank=rank)
        b.edge(sender, mid, "SENT", item.occurred_at, record=True)
    for field_ in ("to", "cc", "bcc"):
        for addr in meta.get(field_, []):
            name, rank = _header_name(addr, named.get(addr["email"]))
            recipient = b.node("Person", addr["email"], name, {"email": addr["email"]}, rank=rank)
            b.edge(mid, recipient, "RECEIVED", item.occurred_at, record=True)
    tid = b.node("Thread", b.ctx.thread(item), REPLY_PREFIX.sub("", item.title or "").strip() or None,
                 fallback="(no subject)")
    b.edge(mid, tid, "IN_THREAD", item.occurred_at, record=True)
    parent = b.ctx.parents.get(meta.get("in_reply_to"))
    if parent and parent != key:  # the message it answers, once that one is built
        b.edge(mid, b.ref("Message", parent), "REPLIES_TO", item.occurred_at, record=True)


def build_chat(b: Builder, item) -> None:
    """A conversation-day from Messages: one Message node for the day, a Thread per chat, a Person per handle.
    Phone numbers and Apple IDs are the keys; entity resolution can later join them to email identities."""
    meta = item.raw_meta
    mid = b.node("Message", f"imessage:{item.external_id}", item.title, {"source": "imessage"}, record=True,
                 fallback="(chat)")
    # Group chats are marked so the graph can treat them as groups ("who else is in the Gloomhaven Night chat").
    tid = b.node("Thread", f"imessage-chat:{meta.get('chat')}", (item.title or "").rsplit(" — ", 1)[0] or None,
                 {"source": "imessage", "group": bool(meta.get("group")) or len(meta.get("participants", [])) > 1},
                 fallback="chat")
    b.edge(mid, tid, "IN_THREAD", item.occurred_at, record=True)
    me = b.node("Person", OWNER_KEY, None, {"self": True}, fallback=OWNER_NAME)
    senders = set(meta.get("senders", []))
    members = {h.lower(): h for h in meta.get("participants", [])}
    # Everyone in the chat received the day's conversation, and whoever spoke also SENT it, so two members who both
    # spoke are correspondents.
    for key, handle in members.items():
        if "@" not in key:
            key = norm_phone(key) or key  # '+16145551234' / '6145551234' -> one key, matching contact cards
        pid = b.node("Person", key, handle, {"handle": handle})
        b.edge(mid, pid, "RECEIVED", item.occurred_at, record=True)
        if handle in senders:
            b.edge(pid, mid, "SENT", item.occurred_at, record=True)
    b.edge(mid, me, "RECEIVED", item.occurred_at, record=True)
    if "me" in senders:
        b.edge(me, mid, "SENT", item.occurred_at, record=True)


def build_ai_chat(b: Builder, item) -> None:
    """One AI session-day: a Message from you in a Thread for the session. The repo it ran in becomes a
    Folder-like anchor (key `repo:<name>`) that the entity stage can join to the matching GitHub repo, local
    folder, or project, which is how an assistant conversation lands in the right project."""
    meta = item.raw_meta
    tool = meta.get("tool", "ai")
    mid = b.node("Message", f"ai:{item.external_id}", item.title, {"source": "ai_chats", "tool": tool}, record=True,
                 fallback="(AI session)")
    tid = b.node("Thread", f"ai-session:{tool}/{meta.get('session')}", (item.title or "").rsplit(" (", 1)[0] or None,
                 {"source": "ai_chats", "tool": tool}, fallback="AI session")
    b.edge(mid, tid, "IN_THREAD", item.occurred_at, record=True)
    me = b.node("Person", OWNER_KEY, None, {"self": True}, fallback=OWNER_NAME)
    b.edge(me, mid, "SENT", item.occurred_at, record=True)
    if meta.get("repo"):
        repo = b.node("Folder", f"repo:{meta['repo'].lower()}", meta["repo"], {"path": meta.get("cwd"), "kind": "repo"})
        b.edge(repo, tid, "CONTAINS", item.occurred_at, record=True)


def build_event(b: Builder, item) -> None:
    """Calendar event: one Event node per recurring series (a weekly class is one node, not 15), so attendees'
    ATTENDED edges dedupe to one per series, spanning the occurrences each attended. Each occurrence stays its own
    source item, which is what relationship strength counts. Organizer and attendees ATTENDED it (decliners
    excluded)."""
    meta = item.raw_meta
    eid = b.node("Event", _event_key(item.source, item.external_id, meta), item.title,
                 {"series": bool(meta.get("recurring"))}, record=True, fallback="(event)")
    people = list(meta.get("attendees", []))
    if meta.get("organizer", {}).get("email"):
        people.append({**meta["organizer"], "response": "accepted"})
    for a in people:
        if a.get("response") == "declined" or "@" not in a.get("email", ""):
            continue
        pid = b.node("Person", a["email"], _name_from(a), {"email": a["email"]})
        b.edge(pid, eid, "ATTENDED", item.occurred_at, record=True)


def card_name(title: str | None, keys: list[str]) -> str | None:
    """The person a card names, in the order a name is read (so cards titled "Rangel, Ina" and "Ina Rangel" name one
    person), or None for a nameless card (its title is only one of its identifiers)."""
    name = (title or "").strip()
    if not name or "@" in name or name.lower() in keys or norm_phone(name) in keys:
        return None
    return natural_name(name)


def contact_cards(s: Session) -> dict[str, dict[int, str | None]]:
    """Each identifier on a contact card -> the cards carrying it, with the name each card gives (None if nameless)."""
    out: dict[str, dict[int, str | None]] = defaultdict(dict)
    for rid, title, meta in s.execute(text("SELECT id, title, raw_meta FROM source_items WHERE source = ANY(:c)"),
                                      {"c": list(CONTACTS)}):
        keys = card_keys(meta or {})
        name = card_name(title, keys)
        for k in keys:
            out[k][rid] = " ".join(name.lower().split()) if name else None
    return dict(out)


def build_contact(b: Builder, item) -> None:
    """A contact card names one human with several addresses and numbers. It names the matching Person nodes
    (so a Messages handle shows as "Jane Doe", not "+16145551234") and emits SAME_AS between every identity on the
    card: ground truth for entity resolution (extractor 'contacts', which `resolve --undo` leaves alone). An
    identifier that cards naming different people share (a family's home phone) belongs to none of them: the card
    neither names it nor links it."""
    keys = card_keys(item.raw_meta)
    name = card_name(item.title, keys)
    linked = []
    for k in keys:
        props = {"handle": k} if "@" not in k else {"email": k}
        if b.ctx.shared(k):
            b.node("Person", k, None, props)
            continue
        linked.append(b.node("Person", k, name, props, rank=RANK_CARD))
    for a, c in pairwise(linked):
        b.edge(a, c, "SAME_AS", record=True, extractor="contacts", confidence=1.0)


def build_github(b: Builder, item) -> None:
    """Represent GitHub activity as authored messages anchored to a repository.

    GitHub logins are stable person keys. A verified commit email is a separate identity
    and receives a trusted SAME_AS edge, rather than guessing from display names.
    """
    meta = item.raw_meta
    repo_name = meta.get("repo", "github")
    repo = b.node("Folder", f"repo:{repo_name.lower()}", repo_name, {"kind": "repo", "source": "github"})
    mid = b.node("Message", f"github:{item.external_id}", item.title or repo_name, {"source": "github"}, record=True)
    b.edge(repo, mid, "CONTAINS", item.occurred_at, record=True)
    thread = b.node("Thread", f"github:{repo_name}:{meta.get('kind')}:{meta.get('number', meta.get('day', item.external_id))}",
                    item.title or repo_name, {"source": "github"})
    b.edge(mid, thread, "IN_THREAD", item.occurred_at, record=True)
    identities = [meta.get("author", {}), *meta.get("commits", [])]
    for identity in identities:
        login, email = identity.get("login"), identity.get("email")
        if not isinstance(login, str) or not login.strip() or "/" in login:
            continue
        pid = b.node("Person", f"github:{login.lower()}", login, {"github_login": login})
        b.edge(pid, mid, "SENT", item.occurred_at, record=True)
        if email and email.lower() != "notifications@github.com":
            email_id = b.node("Person", email.lower(), None, {"email": email.lower()})
            b.edge(pid, email_id, "SAME_AS", record=True, extractor="github", confidence=1.0)
    for comment in meta.get("comments", []):
        login = comment.get("login")
        if isinstance(login, str) and login.strip() and "/" not in login:
            pid = b.node("Person", f"github:{login.lower()}", login, {"github_login": login})
            b.edge(pid, mid, "SENT", item.occurred_at, record=True)


def build_linkedin(b: Builder, item) -> None:
    """Your LinkedIn export. The profile item is you: it names the owner node, and graph/profile.py reads its
    positions and schools. A connection names one human, keyed by the connection's email when the export has one
    (so it merges with mail identities by key), else by `linkedin:<profile slug>`; either way named by LinkedIn
    unless your contact card names it (props.named_by='linkedin', RANK_LINKEDIN) and MEMBER_OF its company, keyed by
    the company's own name (`org:<slug>`, as your resume's employers are), never by the connection's address. With
    an email, the profile identity `linkedin:<slug>` is joined to the address by a trusted SAME_AS."""
    from igneous.connectors.linkedin import profile_slug

    meta = item.raw_meta
    if meta.get("kind") == "profile":
        b.node("Person", OWNER_KEY, meta.get("person_name") or None, {"self": True}, fallback=OWNER_NAME)
        return
    if meta.get("kind") != "connection" or not meta.get("name"):
        return
    name, email = meta["name"], (meta.get("email") or "").lower() or None
    slug = profile_slug(meta.get("url") or "")
    props = {"linkedin_url": meta.get("url") or None, "position": meta.get("position") or None}
    key = email or (f"linkedin:{slug}" if slug else f"linkedin:{item.external_id.split('/', 1)[-1]}")
    pid = b.node("Person", key, name, {**props, "email": email}, record=True, rank=RANK_LINKEDIN)
    if email and slug:
        lid = b.node("Person", f"linkedin:{slug}", name, props, record=True, rank=RANK_LINKEDIN)
        b.edge(lid, pid, "SAME_AS", record=True, extractor="linkedin", confidence=1.0)
    if company := company_key(meta.get("company")):
        oid = b.node("Organization", company[0], company[1], {"kind": "employer", "source": "linkedin"})
        b.edge(pid, oid, "MEMBER_OF", record=True, extractor="linkedin", confidence=1.0)


def build_file(b: Builder, item) -> None:
    path = item.raw_meta.get("path", item.external_id)
    folders = item.raw_meta.get("folders")
    if not isinstance(path, str):
        path = item.external_id
    if not isinstance(folders, list) or not all(isinstance(folder, str) for folder in folders):
        parent = path.rsplit("/", 1)[0] if "/" in path else ""
        folders = []
        while parent:
            folders.append(parent)
            parent = parent.rsplit("/", 1)[0] if "/" in parent else ""
        folders.reverse()
    # A Drive file shared with two connected accounts is one file: key on its Drive id, not the account.
    drive_id = item.raw_meta.get("drive_id") if item.source == "drive" else None
    fkey = f"drive:{drive_id}" if drive_id else f"{item.source}:{item.external_id}"
    fid = b.node("File", fkey, item.title, {"source": item.source, "path": path}, record=True,
                 fallback=item.external_id)
    # Drive preserves every parent ID in metadata: a file can belong to more than one folder,
    # which cannot be represented faithfully by a single filesystem-style path.
    parents = item.raw_meta.get("parents")
    if isinstance(parents, list) and all(isinstance(parent, str) for parent in parents):
        names = item.raw_meta.get("parent_names") or {}
        for parent in parents:
            # The folder's own name, when Drive gave one, replaces the placeholder.
            folder = b.node("Folder", f"{item.source}:drive/{parent}", names.get(parent) or None,
                            {"path": f"drive/{parent}"}, rank=RANK_STATED, fallback="Drive folder")
            b.edge(folder, fid, "CONTAINS")
        return
    child = fid
    for parent in reversed(folders):
        root_name = item.raw_meta.get("root_name") if item.source == "fs" and "/" not in parent else None
        folder = b.node("Folder", f"{item.source}:{parent}", root_name or parent.rsplit("/", 1)[-1],
                        {"path": parent}, rank=RANK_STATED if root_name else RANK_NAMED)
        b.edge(folder, child, "CONTAINS")
        child = folder
    # A discovered .git remote is a deterministic, source-backed hard link from its on-disk folder to the
    # repository anchor shared with coding-session and GitHub evidence. No model is needed to make this join.
    if item.raw_meta.get("kind") == "repo" and isinstance(item.raw_meta.get("repo"), str):
        repo_name = item.raw_meta["repo"]
        repo = b.node("Folder", f"repo:{repo_name.lower()}", repo_name,
                      {"path": path, "kind": "repo", "remote": item.raw_meta.get("remote")})
        checkout_path = path.removesuffix("/.")
        checkout = b.node("Folder", f"{item.source}:{checkout_path}", item.title, {"path": checkout_path})
        b.edge(repo, checkout, "CONTAINS", item.occurred_at, record=True)


def build_takeout_chat(b: Builder, item) -> None:
    """A Google Chat conversation-day, shaped like an iMessage one: a Message in a Thread per conversation, called
    what the conversation is (a space's name, or the people in a direct message), People keyed by email and named as
    Chat names them (below a mail header's or a card's name for the same address). A space is a group, as is any
    conversation of more than two. Whoever spoke SENT the day; everyone in it RECEIVED it."""
    meta = item.raw_meta
    mid = b.node("Message", f"takeout_chat:{item.external_id}", item.title, {"source": "takeout_chat"}, record=True,
                 fallback="(chat)")
    tid = b.node("Thread", f"takeout-chat:{meta.get('group')}", meta.get("conversation") or None,
                 {"source": "takeout_chat", "group": bool(meta.get("space")) or len(meta.get("participants", [])) > 2},
                 fallback="Google Chat")
    b.edge(mid, tid, "IN_THREAD", item.occurred_at, record=True)
    senders, names = set(meta.get("senders", [])), meta.get("names") or {}
    for email in meta.get("participants", []):
        pid = b.node("Person", email, names.get(email), {"email": email})
        b.edge(mid, pid, "RECEIVED", item.occurred_at, record=True)
        if email in senders:
            b.edge(pid, mid, "SENT", item.occurred_at, record=True)


def _when(value) -> datetime | None:
    """An ISO timestamp from record metadata, in UTC when it names no zone; None when it isn't one."""
    try:
        when = value if isinstance(value, datetime) else datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None
    return when if when is None or when.tzinfo else when.replace(tzinfo=UTC)


def build_takeout(b: Builder, item) -> None:
    """Google Takeout day-items. Each item is a File node (so it is chunked, searchable and linkable to a
    Project by phrase match). Maps items also create Place nodes: you VISITED a place (one edge per place,
    spanning first to last visit; counts come from the item metadata) or SAVED it (starred, listed, reviewed)."""
    meta = item.raw_meta
    if item.source == "takeout_chat":
        return build_takeout_chat(b, item)
    fid = b.node("File", f"{item.source}:{item.external_id}", item.title,
                 {"source": item.source, "kind": meta.get("kind") or meta.get("product", "activity")}, record=True,
                 fallback=item.external_id)
    if item.source == "takeout_meet" and (event := b.ctx.events.get(meta.get("event_id"))):
        # Meet records the Calendar event it was joined from (`event_keys`).
        b.edge(fid, b.ref("Event", event), "RELATED_TO", item.occurred_at, until=item.occurred_at, record=True)
    if item.source != "takeout_maps":
        return
    me = b.node("Person", OWNER_KEY, None, {"self": True}, fallback=OWNER_NAME)
    visited = meta.get("kind") == "visits"
    for v in meta.get("visits" if visited else "places", []):
        props = {k: v[k] for k in ("address", "lat", "lng", "place_id") if v.get(k) is not None}
        pid = b.node("Place", v["key"], v.get("name") or v.get("address"), props, fallback="Unnamed place")
        start = _when(v.get("start")) or item.occurred_at
        b.edge(me, pid, "VISITED" if visited else "SAVED", start, until=_when(v.get("end")) or start, record=True)


# Every value of source_items.source (source_catalog.py) and what builds it. A value missing here would be marked
# built without contributing anything; check-graph reports values the catalog doesn't know.
BUILDERS = {
    "email": build_email, "gmail": build_email,
    "imessage": build_chat,
    "ai_chats": build_ai_chat,
    "github": build_github,
    "gcal": build_event,
    "gcontacts": build_contact, "maccontacts": build_contact, "vcard": build_contact,
    "linkedin": build_linkedin,
    "fs": build_file, "drive": build_file, "notes": build_file,
    "takeout_chat": build_takeout, "takeout_meet": build_takeout, "takeout_tasks": build_takeout,
    "takeout_activity": build_takeout, "takeout_chrome": build_takeout, "takeout_maps": build_takeout,
}


# --- replies -------------------------------------------------------------------------------------------------------

# Within a thread, a "Re:" message with no reply header and no quoted parent answers the latest strictly earlier
# message from a different sender. Window functions, per thread: `last_before` is the last message before the reply;
# if the reply's own sender wrote it, the parent is the message just before that sender's run of messages. Messages
# and senders are told apart by their keys, never by row ids, so the same records infer the same replies however the
# graph was built.
INFER_REPLIES = text("""
WITH m AS MATERIALIZED (
    SELECT it.dst AS thread, it.src AS id, msg.key, it.valid_from AS at, msg.name AS title,
           (SELECT min(p.key COLLATE "C") FROM edges snd JOIN nodes p ON p.id = snd.src
            WHERE snd.dst = it.src AND snd.type = 'SENT') AS sender,
           EXISTS (SELECT 1 FROM edges r WHERE r.src = it.src AND r.type = 'REPLIES_TO'
                   AND r.extractor <> 'spine-inferred') AS has_parent
    FROM edges it JOIN nodes msg ON msg.id = it.src AND msg.type = 'Message'
    WHERE it.type = 'IN_THREAD' AND it.dst = ANY(CAST(:threads AS bigint[])) AND it.valid_from IS NOT NULL),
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
SELECT child.id AS child, child.at,
       CASE WHEN p.sender IS DISTINCT FROM child.sender THEN p.id ELSE q.id END AS parent
FROM r child
JOIN r p ON p.thread = child.thread AND p.idx = child.last_before
JOIN runs ON runs.thread = p.thread AND runs.run = p.run
LEFT JOIN r q ON q.thread = child.thread AND q.idx = runs.first - 1
WHERE child.title ~* '^\\s*re\\s*:' AND NOT child.has_parent
""")


def infer_replies(s: Session, threads) -> int:
    """Recompute the inferred replies of these threads (and of the other threads their messages are in), replacing
    the previous ones. Returns the number of edges written or removed."""
    ids = sorted(set(threads))
    if not ids:
        return 0
    ids = sorted(set(s.execute(text("""
        SELECT DISTINCT b.dst FROM edges a JOIN edges b ON b.src = a.src AND b.type = 'IN_THREAD'
        WHERE a.type = 'IN_THREAD' AND a.dst = ANY(:t)
    """), {"t": ids}).scalars()) | set(ids))
    want = {(r.child, r.parent): r.at for r in s.execute(INFER_REPLIES, {"threads": ids}) if r.parent is not None}
    have = set(s.execute(text("""
        SELECT DISTINCT r.src, r.dst FROM edges r JOIN edges it ON it.src = r.src AND it.type = 'IN_THREAD'
        WHERE it.dst = ANY(:t) AND r.type = 'REPLIES_TO' AND r.extractor = 'spine-inferred'
    """), {"t": ids}).all())
    stale = sorted(have - set(want))
    if stale:
        s.execute(text("""
            DELETE FROM edges e USING unnest(CAST(:a AS bigint[]), CAST(:b AS bigint[])) AS x(src, dst)
            WHERE e.src = x.src AND e.dst = x.dst AND e.type = 'REPLIES_TO' AND e.extractor = 'spine-inferred'
        """), {"a": [p[0] for p in stale], "b": [p[1] for p in stale]})
    fresh = sorted(set(want) - have)
    if fresh:
        s.execute(text("""
            INSERT INTO edges (src, dst, type, valid_from, valid_to, extractor)
            VALUES (:c, :p, 'REPLIES_TO', :at, :at, 'spine-inferred')
            ON CONFLICT (src, dst, type, extractor) DO NOTHING
        """), [{"c": c, "p": p, "at": want[(c, p)]} for c, p in fresh])
    return len(stale) + len(fresh)


def _threads_of(s: Session, messages) -> set[int]:
    ids = sorted(set(messages))
    if not ids:
        return set()
    return set(s.execute(text("SELECT DISTINCT dst FROM edges WHERE src = ANY(:m) AND type = 'IN_THREAD'"),
                         {"m": ids}).scalars())


def _link_late_parents(s: Session, rows, batch: list[int], cards: dict) -> set[int]:
    """Records built earlier that name one of this batch's records: replies whose In-Reply-To names a message built
    now, and Meet records naming an event built now. Their links become part of their own contribution. Returns
    the replies' Message nodes."""
    mids = sorted({r.raw_meta["message_id"] for r in rows if r.source in MAIL and r.raw_meta.get("message_id")})
    eids = sorted({eid for r in rows if r.source == "gcal" for eid in calendar_ids(r.external_id, r.raw_meta)})
    late = []
    if mids:
        late += s.execute(text("""
            SELECT id, source, external_id, title, raw_meta, occurred_at FROM source_items
            WHERE source IN ('email', 'gmail') AND raw_meta->>'in_reply_to' IS NOT NULL
              AND raw_meta->>'in_reply_to' = ANY(:m) AND spined_hash = content_hash AND id <> ALL(:batch)
        """), {"m": mids, "batch": batch}).all()
    if eids:
        late += s.execute(text("""
            SELECT id, source, external_id, title, raw_meta, occurred_at FROM source_items
            WHERE source = 'takeout_meet' AND raw_meta->>'event_id' = ANY(:e)
              AND spined_hash = content_hash AND id <> ALL(:batch)
        """), {"e": eids, "batch": batch}).all()
    if not late:
        return set()
    b = Builder(s, Context(s, late, cards))
    for item in late:
        b.item = item
        meta = item.raw_meta
        if item.source == "takeout_meet":
            event = b.ctx.events.get(meta.get("event_id"))
            if event:
                b.edge(b.ref("File", f"{item.source}:{item.external_id}"), b.ref("Event", event), "RELATED_TO",
                       item.occurred_at, until=item.occurred_at, record=True)
            continue
        key, parent = message_key(meta, item.id), b.ctx.parents.get(meta.get("in_reply_to"))
        if parent and parent != key:
            b.edge(b.ref("Message", key), b.ref("Message", parent), "REPLIES_TO", item.occurred_at, record=True)
    b.flush()
    return {b.ids[("Message", message_key(i.raw_meta, i.id))] for i in late
            if i.source in MAIL and ("Message", message_key(i.raw_meta, i.id)) in b.ids}


# --- one batch -----------------------------------------------------------------------------------------------------

PENDING = text("""
SELECT id, source, external_id, title, raw_meta, occurred_at, content_hash,
       CASE WHEN source IN ('email', 'gmail') THEN body_text END AS body_text
FROM source_items WHERE spined_hash IS DISTINCT FROM content_hash ORDER BY id LIMIT :n
""")


def _tune(s: Session) -> None:
    """For the rest of the transaction: the spine runs many set-based statements over one batch, which JIT
    compilation slows instead of speeding (compiling costs more than running them), and `refresh` sorts a batch's
    support rows, which fit in memory."""
    s.execute(text("SET LOCAL jit = off"))
    s.execute(text("SET LOCAL work_mem = '32MB'"))


def _process(s: Session, rows, cards: dict) -> None:
    """Build one batch of records: replace what they built before, classify them, recompute their replies and their
    threads' flags, and mark them processed at the content hash that was read."""
    _tune(s)
    batch = [r.id for r in rows]
    s.execute(text("DELETE FROM spine_node_support WHERE source_item_id = ANY(:ids)"), {"ids": batch})
    s.execute(text("DELETE FROM spine_edge_support WHERE source_item_id = ANY(:ids)"), {"ids": batch})
    b = Builder(s, Context(s, rows, cards))
    for item in rows:
        b.build(item)
    b.flush()

    # The Message node each record is, and its time.
    is_message = {}
    for (type_, _key), n in b.nodes.items():
        if type_ == "Message":
            for rid, support in n.records.items():
                if support.represents:
                    is_message[rid] = b.ids[(type_, _key)]
    messages = set(is_message.values())
    quoted.store(s, {is_message[r.id]: r.body_text for r in rows if r.source in MAIL and r.id in is_message})
    answered = _link_late_parents(s, rows, batch, cards)
    # The quotes this batch's messages may answer, and those that may name one of them (built just now, or rebuilt).
    times = [r.occurred_at for r in rows if r.id in is_message]
    changed = quoted.run(s, {is_message[r.id] for r in rows if r.source in MAIL and r.id in is_message}
                         | quoted.quoting(s, times))
    threads = _threads_of(s, messages)
    infer_replies(s, threads | _threads_of(s, changed | answered))
    # Stored mail whose thread follows from this batch's: the messages it names and those naming it.
    mail = [r for r in rows if r.source in MAIL]
    named = sorted({a for r in mail if not r.raw_meta.get("gmail_thread_id") for a in _ancestors(r.raw_meta)})
    mids = sorted({m for r in mail if (m := r.raw_meta.get("message_id"))})
    if named or mids:
        rethread(s, s.execute(RELATED, {"batch": batch, "named": named, "mids": mids}).scalars().all())

    s.execute(text("""
        UPDATE source_items si SET item_class = v.c, spined_hash = v.h
        FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS v(id bigint, c text, h text)
        WHERE si.id = v.id AND si.content_hash = v.h
    """), {"rows": _rows([{"id": r.id, "h": r.content_hash,
                           "c": item_class.classify(r.source, r.title, r.raw_meta, r.body_text)} for r in rows])})
    item_class.refresh_thread_flags(s, threads)
    dirty.mark(s, set(b.ids.values()), "spine")


# --- what lost its support -----------------------------------------------------------------------------------------

def settle(s: Session, cards: dict) -> dict:
    """Delete the queued nodes and edges no record supports any more, point what remains at records it still has,
    and re-derive what depended on what went. Returns {"deleted": nodes and edges removed, "pending": records marked
    for rebuilding}."""
    _tune(s)
    edge_q = s.execute(text("SELECT edge_id FROM spine_gc_edges ORDER BY edge_id")).scalars().all()
    node_q = s.execute(text("SELECT node_id FROM spine_gc_nodes ORDER BY node_id")).scalars().all()
    gone = s.execute(text("""
        DELETE FROM edges e WHERE e.id = ANY(:q)
          AND NOT EXISTS (SELECT 1 FROM spine_edge_support x WHERE x.edge_id = e.id)
        RETURNING e.id, e.src, e.dst, e.type, e.valid_from
    """), {"q": edge_q}).all() if edge_q else []
    # What nothing holds any more: node_held is the one rule, which a deleted record's trigger follows too. (Most
    # queued nodes have support again; the anti-join spares them the function call.)
    doomed = s.execute(text("""
        SELECT n.id FROM nodes n WHERE n.id = ANY(:q)
          AND NOT EXISTS (SELECT 1 FROM spine_node_support x WHERE x.node_id = n.id) AND NOT node_held(n.id, NULL)
        ORDER BY n.id
    """), {"q": node_q}).scalars().all() if node_q else []
    orphans = set()
    if doomed:
        # Replies that quoted a message about to go may now quote another one unambiguously.
        orphans = set(s.execute(text("""
            SELECT src FROM edges WHERE dst = ANY(:d) AND type = 'REPLIES_TO' AND extractor = :ex
        """), {"d": doomed, "ex": quoted.EXTRACTOR}).scalars())
        s.execute(text("DELETE FROM nodes WHERE id = ANY(:d)"), {"d": doomed})
    survivors = sorted(set(node_q) - set(doomed))
    if survivors:
        # Each points at one of the records it is, or at none (a person another stage's edge still holds).
        moved = s.execute(text("""
            UPDATE nodes n SET source_item_id = x.rep
            FROM (SELECT n.id,
                         CASE WHEN EXISTS (SELECT 1 FROM spine_node_support y WHERE y.node_id = n.id
                                           AND y.source_item_id = n.source_item_id AND y.represents)
                              THEN n.source_item_id
                              ELSE (SELECT min(y.source_item_id) FROM spine_node_support y
                                    WHERE y.node_id = n.id AND y.represents) END AS rep
                  FROM nodes n WHERE n.id = ANY(:ids)) x
            WHERE n.id = x.id AND n.source_item_id IS DISTINCT FROM x.rep
            RETURNING n.type, n.source_item_id
        """), {"ids": survivors}).all()
        # A message, file or event now read from another of its records: chunk that one.
        reread = sorted({sid for type_, sid in moved if sid is not None and type_ in ("Message", "File", "Event")})
        if reread:
            s.execute(text("UPDATE source_items SET chunked_hash = NULL WHERE id = ANY(:ids)"), {"ids": reread})
        refresh(s, survivors)  # named and described by the records that remain
    kept = sorted(set(edge_q) - {g.id for g in gone})
    if kept:
        s.execute(text("""
            UPDATE edges e SET source_item_id = x.rep
            FROM (SELECT e.id,
                         CASE WHEN bool_or(y.source_item_id = e.source_item_id AND y.represents) THEN e.source_item_id
                              ELSE min(y.source_item_id) FILTER (WHERE y.represents) END AS rep
                  FROM edges e JOIN spine_edge_support y ON y.edge_id = e.id
                  WHERE e.id = ANY(:ids) GROUP BY e.id, e.source_item_id) x
            WHERE e.id = x.id AND e.source_item_id IS DISTINCT FROM x.rep
        """), {"ids": kept})
        span(s, kept)

    # Threads that lost a message, or a message's sender or recipient, the threads a message that left one is in now
    # (its flags counted the one it left), and the times of the messages that went.
    lost_member = {g.dst for g in gone if g.type == "IN_THREAD"} - set(doomed)
    lost_part = {g.src if g.type == "RECEIVED" else g.dst for g in gone if g.type in ("SENT", "RECEIVED")}
    moved = {g.src for g in gone if g.type == "IN_THREAD"}
    threads = lost_member | _threads_of(s, lost_part | moved)
    times = [g.valid_from for g in gone if g.type == "IN_THREAD" and g.valid_from is not None]
    # A message that went may have been the one its thread's replies follow, or the last reply naming the message
    # that began it: the records still in it are checked.
    rethreaded = rethread(s, s.execute(text("""
        SELECT y.source_item_id FROM edges e JOIN spine_edge_support y ON y.edge_id = e.id
        WHERE e.type = 'IN_THREAD' AND e.dst = ANY(:t)
    """), {"t": sorted(lost_member)}).scalars().all()) if lost_member else 0
    if doomed or gone:
        changed = quoted.run(s, orphans | quoted.quoting(s, times))
        infer_replies(s, threads | _threads_of(s, changed))
        item_class.refresh_thread_flags(s, threads)
        touched = {n for g in gone for n in (g.src, g.dst)} | set(survivors)
        alive = set(s.execute(text("SELECT id FROM nodes WHERE id = ANY(:ids)"), {"ids": sorted(touched)}).scalars())
        dirty.mark(s, alive, "spine")
        if doomed:
            dirty.mark_rebuild(s)
    if edge_q:
        s.execute(text("DELETE FROM spine_gc_edges WHERE edge_id = ANY(:q)"), {"q": edge_q})
    if node_q:
        # A node no record supports that the owner, a user fact or another stage still holds stays queued: it goes once
        # nothing holds it.
        s.execute(text("""
            DELETE FROM spine_gc_nodes q WHERE q.node_id = ANY(:q)
              AND (NOT EXISTS (SELECT 1 FROM nodes n WHERE n.id = q.node_id)
                   OR EXISTS (SELECT 1 FROM spine_node_support x WHERE x.node_id = q.node_id))
        """), {"q": node_q})
    return {"deleted": len(doomed) + len(gone), "pending": _recheck_cards(s, cards) + rethreaded}


def _recheck_cards(s: Session, cards: dict) -> int:
    """Make the identities contact cards name and link agree with the cards as they are now. A card decides when it is
    built whether another person's card shares an identifier; the cards carrying an identifier whose graph disagrees
    with them (named or linked by a card while another person's card shares it, or unnamed while one card alone names
    it) are marked for rebuilding. Returns how many cards were marked."""
    if not cards:
        return 0
    state = {r.key: (r.named, r.linked) for r in s.execute(text("""
        SELECT n.key, n.props->>'named_by' = 'contacts' AS named,
               EXISTS (SELECT 1 FROM edges e WHERE e.type = 'SAME_AS' AND e.extractor = 'contacts'
                       AND (e.src = n.id OR e.dst = n.id)) AS linked
        FROM nodes n WHERE n.type = 'Person' AND n.key = ANY(:k)
    """), {"k": sorted(cards)})}
    stale = set()
    for key, on in cards.items():
        if key not in state:
            continue
        names = {n for n in on.values() if n}
        named, linked = state[key]
        if bool(named) != (len(names) == 1) or (len(names) > 1 and linked):
            stale |= set(on)
    if not stale:
        return 0
    return s.execute(text("""
        UPDATE source_items SET spined_hash = NULL WHERE id = ANY(:ids) AND spined_hash = content_hash
    """), {"ids": sorted(stale)}).rowcount


# --- the stage -----------------------------------------------------------------------------------------------------

def _analyze(s: Session) -> None:
    """Refresh the planner's statistics on what the spine writes in bulk: queries planned on a graph ten times
    smaller than the one they run on pick nested loops that take minutes."""
    s.execute(text("ANALYZE nodes, edges, spine_node_support, spine_edge_support, spine_quotes"))


RECHECKS = 3  # rounds of rebuilding a run settles (contact cards, threads); any left are pending for the next run


def run(s: Session) -> int:
    """Build every pending record, then settle what lost its support. Returns the number of records built."""
    cards = contact_cards(s)
    built = deleted = analyzed = rounds = 0
    while True:
        rows = s.execute(PENDING, {"n": BATCH}).all()
        if rows:
            _process(s, rows, cards)
            s.commit()
            built += len(rows)
            if built >= 2 * max(analyzed, BATCH):
                _analyze(s)
                s.commit()
                analyzed = built
            continue
        cards = contact_cards(s)  # as they are now, cards synced since the run began included
        settled = settle(s, cards)
        s.commit()
        deleted += settled["deleted"]
        rounds += 1
        if not settled["pending"] or rounds == RECHECKS:
            break
    if built + deleted >= BATCH:
        _analyze(s)
        s.commit()
    return built
