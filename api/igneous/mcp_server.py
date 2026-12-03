"""MCP server: the graph as tools for Claude Code, Claude Desktop and Cursor, over stdio.

    uv run igneous mcp           # what a client starts; `igneous mcp install` registers it with Claude Code

The tools call the readers the explorer and the HTTP API call (graph/traversal.py, graph/find.py, graph/summary.py,
graph/person_topics.py, items.py, timeline.py, graph/history.py, rag/), each through a read-only database session.
What a tool returns reaches the model its client runs, an outbound path for the user's records like a hosted model's
prompt, so every answer goes through igneous/disclosure.py: text only from the sources opted in to hosted models
(IGNEOUS_LLM_SOURCES), names only of the people and things those records name, and counts of the rest (`withheld`).
With nothing opted in, the default, the tools return the graph's structure and counts only.

`ask` and `research` are the tools that call a hosted model (Claude, on Bedrock or the Claude API, which costs
money). `ask` answers from
opted-in records as Ask does and, like every model call, keeps the model's reading of the question in the model cache.
`research` runs the research agent (igneous/agent/), which reads the graph through these same tools, so everything its
model reads went through disclosure.py too; it stores the run, its trace and the briefing, to answer the same question
again while the graph stays as it is.

The graph is the user's: an agent writes to it only when they turn writes on (IGNEOUS_MCP_WRITE, or `igneous mcp
--write`). Then two more tools are served, `remember` and `link`, the only ones with a writable session: each adds one
fact (graph/facts.py) about what the user shares with the client (or about the user), tagged 'agent:<the client's
name>' as the client named itself when it connected. The explorer shows it with that origin, and the user takes it out
in one click; nothing is ever written to a source. Without writes on, they don't exist.

Arguments are checked against each tool's schema before any database work. A tool given the id of nothing, or asked
for something it can't do, fails with a message (the result's `isError`): the one error shape.
"""
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from operator import itemgetter
from typing import TYPE_CHECKING, Annotated, Literal

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import source_catalog, when
from igneous.config import settings
from igneous.db import SessionLocal, read_only_session
from igneous.graph import identity

if TYPE_CHECKING:
    from igneous.disclosure import Disclosure

# The model client, search and embedding stacks load on first use, not at import: an MCP client connects only once the
# server answers `initialize`, and a slow start makes the first tool call race the connection.

server = MCPServer(
    "igneous",
    log_level="WARNING",  # stderr is the client's log of this server: problems only
    instructions=(
        "A personal knowledge graph of the user's life, built from their email, texts, calendar, Drive, GitHub, files "
        "and AI chats: people (one node per human, all addresses folded in), group chats, and life threads (trips, "
        "classes, jobs, projects) under the organizations and schools on their resume. Start with `me` for the big "
        "picture; `find` turns a name into a node_id; `open_node` shows what something is made of; `why_connected` "
        "explains a link with the records behind it; `sources` and `read_item` read those records; `correspondents` "
        "ranks someone's relationships; `topics` says what the user talks about with someone, lately and earlier; "
        "`timeline` gives dated activity; `commitments` gives cited promises. Answer "
        "questions about structure (who went, who's on it, what's under it) with these, usually in 2-4 calls. Use "
        "`search` or `ask` only for what was said, and `research` for a cited briefing that needs many reads. Cite "
        "node_ids and item_ids. A result's `withheld` counts the records and names the user hasn't opted in to share "
        "with you: never guess at them. Everything is read-only, unless the user turned on writes: then `remember` "
        "and `link` add a fact the user told you or that you found (shown to them with your name, and undone in one "
        "click); `find` first, so a fact joins what the graph already has."
    ),
)

NodeId = Annotated[int, Field(ge=1, description="a node_id another tool returned")]
ItemId = Annotated[int, Field(ge=1, description="an item_id another tool returned")]
NO_OWNER = ("No owner: no source says which person is the user (several people's mailboxes, or none of the user's own "
            "accounts connected). Use `find` to start from someone.")
# What you wrote and talked about, not what you browsed: page visits and search history only on request.
CONTENT_SOURCES = frozenset(source_catalog.CONTENT)
ACTIVITY = ("messages", "first", "last", "recent", "people", "total_people", "sources")


@contextmanager
def _reading() -> Iterator[tuple[Session, "Disclosure"]]:
    """A read-only session and the rule for this answer; an id of nothing is the tool's error."""
    from igneous.disclosure import Disclosure  # loads the model client: on the first call, not at start

    with read_only_session() as s:
        try:
            yield s, Disclosure(s)
        except identity.NotFound as e:
            raise ToolError(f"no node {e.node_id}") from e


def _day(value: date | datetime | str | None) -> str | None:
    """A date as the tools give it: the day an instant was in the user's zone (igneous/when.py); a date, or a record's
    date already given as one (a date-only value: items.date_only), as it is."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return when.day(value)
    return value.isoformat() if isinstance(value, date) else str(value)[:10]


def _when(value: date | datetime | str | None) -> str | None:
    """An instant as the tools give it: ISO 8601 in the user's zone, with its offset; a date-only record's date as
    that date."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return when.local(value).isoformat()
    return value.isoformat() if isinstance(value, date) else str(value)


# Who checked a link, as `why_connected` says it.
CHECKED_BY = {"evidence": "its own records", "model": "the AI checker", "user": "you"}


def _facts(s: Session, ids: list[int]) -> dict[int, dict]:
    """What each node is beyond its name: its type (a conversation by what it is: traversal.conversation), its
    section (`category`), the dates a thread spans, how many records it holds, and the organization it stands for when
    it is an organization's own thread (`stands_for`: the organization's own records, which the explorer draws as the
    organization, graph/backbone.py)."""
    from igneous.graph.traversal import category, conversation

    out = {}
    for r in s.execute(text("""
            SELECT id, type, props, props->>'kind' AS kind, props->>'start' AS start, props->>'end' AS end,
                   props->>'records' AS records, props->>'org' AS org FROM nodes WHERE id = ANY(:i)"""),
                       {"i": ids}).mappings():
        f = {"type": conversation(r["props"] or {}) if r["type"] == "Thread" else r["type"],
             "category": category(r["type"], r["kind"])}
        if r["start"]:
            f["from"], f["to"] = _day(r["start"]), _day(r["end"])
        if r["records"]:
            f["records"] = int(r["records"])
        if r["type"] == "Project" and r["org"]:
            f["stands_for"] = int(r["org"])
        out[r["id"]] = f
    return out


def _standing(d: "Disclosure", rows: list[dict]) -> list[dict]:
    """`rows`, each that stands for an organization naming it as {node_id, name}: the name only where it may be
    disclosed, counted otherwise."""
    named = d.names(r["stands_for"] for r in rows if "stands_for" in r)
    for r in rows:
        if "stands_for" in r:
            org = r["stands_for"]
            if org not in named:
                d.withhold_node(org, "Organization")
            r["stands_for"] = {"node_id": org, "name": named.get(org)}
    return rows


def _briefs(s: Session, d: "Disclosure", ids: list[int]) -> list[dict]:
    """The nodes among `ids` that may be named, each with what it is (`_facts`), in order; the rest counted."""
    ids = list(dict.fromkeys(ids))
    facts = _facts(s, ids)
    return _standing(d, d.nodes({"node_id": i, **facts[i]} for i in ids if i in facts))


def _history(s: Session, d: "Disclosure", me: int) -> list[dict]:
    """Where you worked and studied, newest first (graph/profile.py `history`): each role your resume or LinkedIn
    lists, with its own dates, and each link you stated yourself. A title is record text, shared only from an
    opted-in record (the one that lists the role), or when you stated the link yourself."""
    from igneous.graph.profile import history

    held = history(s, me)
    listed = sorted({h["source_item_id"] for h in held if h["source_item_id"] is not None})
    sources = dict(s.execute(text("SELECT id, source FROM source_items WHERE id = ANY(:i)"),
                             {"i": listed}).all()) if listed else {}
    named = d.names(h["org"] for h in held)
    for org in {h["org"] for h in held} - set(named):
        d.withhold_node(org, "Organization")
    return [{"node_id": h["org"], "name": named[h["org"]], "school": h["school"],
             "title": h["title"] if h["stated"] or d.readable(sources.get(h["source_item_id"])) else None,
             "from": h["start"], "to": h["end"] or "present"} for h in held if h["org"] in named]


@server.tool()
def me() -> dict:
    """The big picture: who the user is, where they work and study, and the most meaningful parts of their life now
    (their sustained projects, trips and classes, their closest people, recency-weighted): the view the explorer opens
    on. Start here."""
    from igneous.graph.traversal import view

    with _reading() as (s, d):
        head = identity.self_id(s)
        if head is None:
            raise ToolError(NO_OWNER)
        g = view(s, head)
        return d.report({"node_id": head, "name": d.name(head), "history": _history(s, d, head),
                         "closest": _briefs(s, d, [n["id"] for n in g["nodes"] if n["id"] != head])})


def _identities(s: Session, d: "Disclosure", person: int) -> list[dict]:
    """The other identities folded into a person, by id (an address, a number or a profile is never shown: its key is
    record text), each with what joined it (`joined_by`, the rules or sources of its identity links) and the records
    those links cite that may be read (`cites`, item ids: `why_connected` with the person shows them; the rest are
    counted)."""
    from igneous.graph.traversal import identity_links

    joins = identity_links(s, person, named={})
    return [{"node_id": i, "joined_by": sorted({j["extractor"] for j in links}),
             "cites": sorted({c["id"] for c in d.records([c for j in links for c in j["evidence"]])})}
            for i, links in sorted(joins.items()) if i != person]


@server.tool()
def find(name: Annotated[str, Field(min_length=1, max_length=200, description="a name, or part of one")]) -> dict:
    """A name to graph nodes, best match first: people (every address and number they use, each other one listed in
    `identities` with what joined it and the records it rests on), projects, trips, classes, organizations,
    conversations (group chats, email threads), events, places and files, ranked by how well the name matches and how
    close each is to the user. `context` says what each is in a line: how many messages a person shares with the user,
    what a conversation is and how many take part. A person's `detail` tells them apart from a namesake: where they
    work or study, else the kind of identity they are (a LinkedIn profile, a phone number)."""
    from igneous.graph.find import IDENTITY_KINDS
    from igneous.graph.find import find as find_nodes

    with _reading() as (s, d):
        hits = {h["id"]: h for h in find_nodes(s, name, None, limit=20)}
        facts = _facts(s, list(hits))
        named = d.nodes({"node_id": i, "type": f["type"], "category": h["category"], "context": h["context"],
                         **({"stands_for": f["stands_for"]} if "stands_for" in f else {})}
                        for i, h in hits.items() if (f := facts.get(i)))[:12]
        # Where a person works or studies, by the name it may be disclosed under (else counted); a domain read from
        # an address is part of a key, and never leaves.
        orgs = d.names(hits[r["node_id"]]["org"] for r in named)
        for r in named:
            hit = hits[r["node_id"]]
            if hit["org"] is not None:
                r["detail"] = orgs.get(hit["org"])
                if r["detail"] is None:
                    d.withhold_node(hit["org"], "Organization")
            elif hit["type"] == "Person":
                r["detail"] = hit["detail"] if hit["detail"] in IDENTITY_KINDS else None
            if hit["type"] == "Person" and (others := _identities(s, d, r["node_id"])):
                r["identities"] = others
        return d.report({"results": _standing(d, named)})


@server.tool()
def open_node(node_id: NodeId) -> dict:
    """What a node is made of, the way the explorer opens it (`contains`): an organization's projects and people; a
    project's or trip's people, group chats and documents; a group chat's members; a folder's files; a person's closest
    people, group chats and projects. When it has fewer than three things of its own, `nearby` adds its nearest
    connections for context: linked to it, not part of it. Also what it is part of (`part_of`), and its activity
    (message counts and dates). A project that `stands_for` an organization is that organization's own records (how
    the user was hired there, say), which the explorer shows as the organization; the organization names it as its
    `own_thread`."""
    from igneous.graph.summary import gather
    from igneous.graph.traversal import expand, parents

    with _reading() as (s, d):
        n = identity.node(s, node_id)
        opened = [x for x in expand(s, identity.self_id(s), n["id"], [], k=8)["nodes"] if x["id"] != n["id"]]
        stats = gather(s, n["id"])["stats"]
        answer = {"node_id": n["id"], "name": d.name(n["id"]),
                  **_standing(d, [_facts(s, [n["id"]]).get(n["id"], {})])[0]}
        if n["type"] == "Organization" and (own := (n["props"] or {}).get("thread")):
            # The thread it stands for: its own records, where the explorer opens it.
            thread = next(iter(_briefs(s, d, [int(own)])), {"node_id": int(own), "name": None})
            answer["own_thread"] = {k: v for k, v in thread.items() if k != "stands_for"}
        return d.report({**answer, "activity": {k: stats[k] for k in ACTIVITY if stats.get(k) not in (None, [])},
                         "part_of": _briefs(s, d, parents(s, n["id"])),
                         "contains": _briefs(s, d, [x["id"] for x in opened if not x.get("nearby")]),
                         "nearby": _briefs(s, d, [x["id"] for x in opened if x.get("nearby")])})


def _senders(s: Session, ids: list[int]) -> dict[int, str]:
    """Who each of the records `ids` is from, as its own header says (items.sender): part of the record's text, so
    shown only with a record that may be read."""
    from igneous.items import sender

    if not ids:
        return {}
    rows = s.execute(text("SELECT id, raw_meta FROM source_items WHERE id = ANY(:i)"), {"i": sorted(set(ids))}).all()
    return {i: who for i, meta in rows if (who := sender(meta))}


def _records(d: "Disclosure", cards: list[dict]) -> list[dict]:
    """Item cards as a tool shows them: each whose record may be read, with who it is from (`from`, when its header
    says) and its snippet; the rest counted."""
    kept = d.records(cards)
    senders = _senders(d.s, [c["id"] for c in kept])
    return [{"item_id": c["id"], "source": c["source"], "title": c.get("title"), "date": _day(c.get("date")),
             "from": senders.get(c["id"]), "snippet": c.get("snippet")} for c in kept]


def _introducer(d: "Disclosure", node_id: int, named: dict[int, str], key: str = "node_id") -> dict:
    """Who introduced two people, by name when it may be named; else by id alone (the name counted). `key` names the
    id as the answer names its other nodes' ids."""
    if node_id in named:
        return {key: node_id, "name": named[node_id]}
    d.withhold_node(node_id, "Person")
    return {key: node_id}


def _link(d: "Disclosure", e: dict) -> dict | None:
    """A link between two nodes, both of which may be named; else None (counted). `says` is what it says from `from` to
    `to` when its type alone would say it wrong ("studied at" for a degree, "was introduced to" for an introduction,
    whose `introducer` is who introduced them)."""
    a, b = e.get("from", e["src"]), e.get("to", e["dst"])
    by = (e.get("introducer") or {}).get("id")
    named = d.names([a, b, by])
    if a not in named or b not in named:
        d.withhold_link(e["id"])
        return None
    says = e.get("relation") if (a, b) == (e["src"], e["dst"]) else None  # a path may walk a link backwards
    return {"type": e["type"], "from": {"node_id": a, "name": named[a]}, "to": {"node_id": b, "name": named[b]},
            **({"says": says} if says else {}),
            **({"introducer": _introducer(d, by, named)} if by else {}),
            "made_by": e["extractor"], "origin": e.get("origin"), "stated": e.get("stated"), "how": e.get("how"),
            "checked": e.get("verdict"), "checked_by": CHECKED_BY.get(e.get("checked_by")), "reason": e.get("reason"),
            "evidence": _records(d, e.get("evidence") or [])}


@server.tool()
def why_connected(a: NodeId, b: NodeId) -> dict:
    """Why two nodes are linked: each direct link (what kind and what it says, the rule, AI check or person that made
    it, whether and by whom it was checked, its reason, the records behind it), every message they share and how many
    conversations hold them, the busiest of those conversations, the events they share, their latest shared records,
    and the corrections the user made to the pair. When they aren't directly linked, the shortest path between them.
    For a person and one of their `identities` (from `find`), or two of them: why they are one person, the identity
    links that join them (`same_person`), each with the records it cites."""
    from igneous.graph.traversal import explain

    with _reading() as (s, d):
        try:
            r = explain(s, a, b, named={})
        except ValueError as e:
            raise ToolError(str(e)) from e
        if r.get("same_person"):
            chain = r.get("direct") or r.get("path") or []
            links = [x for x in (_link(d, e) for e in chain) if x]
            return d.report({"a": {"node_id": a, "name": d.name(a)}, "b": {"node_id": b, "name": d.name(b)},
                             "same_person": True, "links": links if len(links) == len(chain) else []})
        conversations = []
        for c in r["conversations"]:  # a conversation is named by its own records and quoted from them
            if not d.readable(c["source"]):
                d.withhold_records(c["records"])
                continue
            conversations.append({"thread_id": c["thread_id"], "name": c["thread"], "messages": c["messages"],
                                  "people": c["people"], "first": _day(c["first"]), "last": _day(c["last"]),
                                  "source": c["source"], "excerpt": c["excerpt"]})
        events = [{"node_id": e["node_id"], "name": e["name"], "date": _day(e["at"])}
                  for e in d.nodes({"node_id": e["id"], "type": "Event", "at": e["at"]} for e in r["events"])]
        corrections = [{"from": {"node_id": c["src"], "name": d.name(c["src"])},
                        "to": {"node_id": c["dst"], "name": d.name(c["dst"])}, "rejected": _day(c["updated_at"]),
                        "override_id": c["override_id"]} for c in r["corrections"]]
        direct = [x for x in (_link(d, e) for e in r.get("direct") or []) if x]
        path = [x for x in (_link(d, e) for e in r.get("path") or []) if x]
        if r.get("path") and len(path) < len(r["path"]):
            path = []  # a path with a hop that can't be named would be a gap, not a route
        return d.report({"a": {"node_id": r["a"]["id"], "name": d.name(r["a"]["id"])},
                         "b": {"node_id": r["b"]["id"], "name": d.name(r["b"]["id"])},
                         "messages_shared": r["messages"], "conversations_shared": r["conversation_count"],
                         "conversations": conversations, "events": events,
                         "shared": _records(d, r.get("shared") or []),
                         "direct_links": direct, "path": path or None, "corrections": corrections})


@server.tool()
def timeline(node_id: NodeId, other_node_id: NodeId | None = None,
             limit: Annotated[int, Field(ge=1, le=200)] = 50) -> dict:
    """Dated activity for a node, or its history with `other_node_id`, newest first. Each entry is one counterpart in
    one record: every link between them (`links`: kind and direction), its dates, and the record it came from (an
    item_id for `read_item`), no record text; a chat day the user wrote in and read is one entry. With
    `other_node_id`: the links between the two, and the records both are on (a message one sent the other, a chat day
    both took part in, an event both attended), where `b_links` says how the other is on it. An introduction
    (INTRODUCED) joins two people who were introduced to each other, whichever its direction: its link's `introducer`
    is who introduced them. Merged identities count as one."""
    from igneous.timeline import timeline as dated

    with _reading() as (s, d):
        try:
            r = dated(s, a=node_id, b=other_node_id, limit=limit)
        except ValueError as e:
            raise ToolError(str(e)) from e
        named = d.names([e["counterpart"]["id"] for e in r["entries"]]
                        + [x["introducer"]["id"] for e in r["entries"] for x in e["links"] if x.get("introducer")])
        entries = []
        for e in r["entries"]:
            other = e["counterpart"]
            if other["id"] not in named:
                d.withhold_node(other["id"], other["type"])
                continue
            links = [{**x, "introducer": _introducer(d, x["introducer"]["id"], named, key="id")}
                     if x.get("introducer") else x for x in e["links"]]
            entries.append({**e, "links": links, "counterpart": {**other, "name": named[other["id"]]}})
        return d.report({**r, "a": {**r["a"], "name": d.name(r["a"]["id"])},
                         "b": {**r["b"], "name": d.name(r["b"]["id"])} if r["b"] else None, "entries": entries})


@server.tool()
def commitments(node_id: NodeId, status: Literal["open", "resolved", "all"] = "open",
                limit: Annotated[int, Field(ge=1, le=200)] = 50) -> dict:
    """Promises the model found in a node's records (a person's sent and received messages, a project's or
    organization's records), newest first, each with who, what, by when, its status and the exact span it was read
    from. For a person, check `who`: a promise in a message they received may be someone else's. Never calls a model."""
    from igneous.graph.history import commitments as found

    with _reading() as (s, d):
        head = identity.node(s, node_id)["id"]
        claims = d.records(found(s, status=status, limit=limit, node_id=head),
                           record=lambda c: (c["evidence"]["source_item_id"], c["evidence"]["source"]))
        return d.report({"node_id": head, "commitments": [
            {**c, "evidence": {**c["evidence"], "occurred_at": _when(c["evidence"]["occurred_at"])}} for c in claims]})


@server.tool()
def sources(node_id: NodeId, limit: Annotated[int, Field(ge=1, le=50)] = 10,
            offset: Annotated[int, Field(ge=0, le=10_000)] = 0) -> dict:
    """The records a node is made of, newest first (a person's messages with the user and the events they attended, a
    project's emails, chats, files and events, a message's own record), with item_ids, who each is from (`from`: an
    email's sender, an event's organizer, as its header says; a chat day's text names each speaker) and a snippet.
    `read_item` reads one in full; `offset` pages on while `more` is true."""
    from igneous.items import sources_of

    with _reading() as (s, d):
        r = sources_of(s, node_id, limit, offset, named={})
        return d.report({"items": _records(d, r["items"]), "more": r["more"]})


@server.tool()
def read_item(item_id: ItemId, offset: Annotated[int, Field(ge=0)] = 0,
              max_chars: Annotated[int, Field(ge=200, le=50_000)] = 6000) -> dict:
    """One record in full: an email, a chat day, a file, an event, an AI conversation. Long records come in pages:
    `text` holds `max_chars` characters from `offset`, and `more` says whether there is more."""
    from igneous.items import read

    with _reading() as (s, d):
        r = read(s, item_id, named={})
        if r is None:
            raise ToolError(f"no item {item_id}")
        out = {"item_id": r["id"], "source": r["source"], "date": _when(r["occurred_at"])}
        if not d.readable(r["source"]):
            d.withhold_record(r["id"], r["source"])
            return d.report(out)
        body = r["text"] or ""
        return d.report({**out, "title": r["title"], "meta": r["meta"], "length": len(body),
                         "text": body[offset:offset + max_chars], "more": offset + max_chars < len(body)})


@server.tool()
def correspondents(person_node_id: NodeId, limit: Annotated[int, Field(ge=1, le=60)] = 20) -> dict:
    """Someone's real relationships, closest first: two-way, weighted toward recent contact, one-on-one and small-group
    talk counting most (a big group chat says little about any one member). Automated senders are left out."""
    from igneous.graph.traversal import relationships

    with _reading() as (s, d):
        head = identity.node(s, person_node_id)
        if head["type"] != "Person":
            raise ToolError(f"node {person_node_id} is a {head['type']}, not a person")
        ranked = [{"node_id": p, "type": "Person", "closeness": round(strength, 3), "messages": r["msgs"],
                   "weeks_in_touch": r["weeks"], "last": _day(r.get("last_at"))}
                  for p, strength, r in relationships(s, head["id"], limit)]
        return d.report({"node_id": head["id"], "name": d.name(head["id"]), "correspondents": d.nodes(ranked)})


@server.tool()
def topics(person_node_id: NodeId, limit: Annotated[int, Field(ge=1, le=20)] = 6) -> dict:
    """What the user talks about with a person, recent first: the topics of their newest 2,000 conversations (every
    address of the person), `lately` (talked about in the last 90 days) and `earlier` (last talked about before that),
    ranked by recency-weighted volume as closeness is. Each has how many records and when, the group chats it happened
    in, the life thread it belongs to, and item_ids for `read_item`: the newest 20 of its records shared with you
    (`records` counts them all). A topic is named by the name the model gave it from records shared with you, else
    by its distinctive words. Never calls a model."""
    from igneous.graph import person_topics as pt
    from igneous.graph.traversal import rejected

    with _reading() as (s, d):
        try:
            found = pt.topics(s, person_node_id)
        except ValueError as e:
            raise ToolError(str(e)) from e
        c, head = found.clustered, found.person["id"]
        shared = {i for i, r in enumerate(c.records) if d.readable(r.source)}
        # A topic none of whose records may be read isn't shared at all: its records are counted, nothing else.
        sections: dict[str, list] = {"lately": [], "earlier": []}
        more = {"lately": 0, "earlier": 0}
        for section, ranked in (("lately", found.lately), ("earlier", found.earlier)):
            for topic in ranked:
                if shared.isdisjoint(topic.newest):
                    for i in topic.newest:
                        d.withhold_record(c.records[i].id, c.records[i].source)
                elif len(sections[section]) < limit:
                    sections[section].append(topic)
                else:
                    more[section] += 1
        shown = [*sections["lately"], *sections["earlier"]]
        # Names a model gave the page these topics are on, from shared records.
        by_model = pt.named_by_model(c, (found.lately, found.earlier), shown, d.sources, may_call=False)
        blocked = rejected(s)

        def view(t: int, topic) -> dict:
            mine = [i for i in topic.newest if i in shared]
            for i in topic.newest:
                if i not in shared:
                    d.withhold_record(c.records[i].id, c.records[i].source)
            words = pt.terms(c.records, mine, sorted(shared))
            nearest = next(i for i in topic.cluster.members if i in shared)
            thread = topic.cluster.thread
            thread = None if thread is None or frozenset({head, thread}) in blocked else \
                next(iter(d.nodes([{"node_id": thread, "type": "Project"}])), None)
            held = Counter(c.records[i].group for i in topic.newest if c.records[i].group is not None)
            groups = d.nodes({"node_id": g, "type": "Group chat", "records": n}
                             for g, n in sorted(held.items(), key=lambda x: (-x[1], x[0]))[:3])
            recs = [c.records[i] for i in topic.newest]
            return {"name": by_model.get(t) or pt.name_from_terms(words) or c.records[nearest].excerpt[:60],
                    "named_by": "model" if t in by_model else "terms", "terms": words,
                    "records": len(recs), "recent": sum(r.at >= found.since for r in recs),
                    "first": _day(recs[-1].at), "last": _day(recs[0].at), "sources": sorted({r.source for r in recs}),
                    "thread": {"node_id": thread["node_id"], "name": thread["name"]} if thread else None,
                    "group_chats": [{"node_id": g["node_id"], "name": g["name"], "records": g["records"]}
                                    for g in groups],
                    "item_ids": [c.records[i].id for i in mine[:pt.ITEM_IDS]]}

        views = [view(t, topic) for t, topic in enumerate(shown)]
        n = len(sections["lately"])
        return d.report({"node_id": head, "name": d.name(head), "since": _day(found.since), "lately": views[:n],
                         "earlier": views[n:], "more": more})


def _filters(d: "Disclosure", applied: dict) -> dict:
    """The filters a search or an answer used (constraints.describe), with people named only when they may be."""
    def who(p: dict | None) -> dict | None:
        return {"node_id": p["id"], "name": d.name(p["id"])} if p else None
    return {**applied, "person": who(applied.get("person")), "mentions": who(applied.get("mentions")),
            "since": _when(applied.get("since")), "until": _when(applied.get("until"))}


@server.tool()
def search(query: Annotated[str, Field(min_length=1, max_length=500)], person_node_id: NodeId | None = None,
           include_browsing: bool = False, k: Annotated[int, Field(ge=1, le=20)] = 8) -> dict:
    """Keyword + semantic search over the records the user shares with you (email, texts, calendar, files, GitHub,
    AI chats): passages best first, each with an item_id to cite, who its record is from (`from`, as its header says)
    and `matched`, how it was found: "lexical" when it has the query's words, "dense" when its meaning is near the
    query's. Semantic search always returns its nearest passages, so one matched only "dense" may not be about the
    query at all: read its excerpt before you cite it.
    Filters the query states in plain words apply ("from Dana", "in my calendar", "in May 2025"). `person_node_id`
    keeps records that person sent or received; browsing and search history are left out unless `include_browsing`."""
    from dataclasses import replace

    from igneous.rag.constraints import apply, describe
    from igneous.rag.search import Filters, hybrid

    with _reading() as (s, d):
        if person_node_id is not None:
            person_node_id = identity.node(s, person_node_id)["id"]
        shareable = d.sources if include_browsing else d.sources & CONTENT_SOURCES
        if not shareable:
            return d.report({"results": [], "note": "No source the user shares with you holds such records: nothing "
                                                    "is opted in (IGNEOUS_LLM_SOURCES)."})
        f = apply(s, query, Filters(person_id=person_node_id), model=False)  # search reads filters by its rules only
        within = shareable & set(f.sources) if f.sources else shareable
        if not within:
            return d.report({"results": [], "filters": _filters(d, describe(s, f)),
                             "note": "The query asks for sources the user doesn't share with you."})
        f = replace(f, sources=tuple(sorted(within)))
        hits = d.records(hybrid(s, query, f, k=k), record=itemgetter("source_item_id", "source"))
        senders = _senders(s, [h["source_item_id"] for h in hits])
        return d.report({"results": [{"item_id": h["source_item_id"], "chunk_id": h["chunk_id"], "node_id": h["node_id"],
                                      "source": h["source"], "title": h["title"],
                                      "date": when.record_day(h["occurred_at"], h["date_only"]),
                                      "from": senders.get(h["source_item_id"]), "matched": h["matched"],
                                      "excerpt": h["text"][:600]} for h in hits],
                         "filters": _filters(d, describe(s, f))})


@server.tool()
def ask(question: Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S")]) -> dict:
    """A cited answer to a question about what the records say, or `answerable: false`. Runs Ask server-side: search,
    graph expansion and a cite-or-abstain answer from the hosted model, over the sources the user opted in. Calls a
    paid model: prefer the graph tools and `search` for anything they can answer."""
    from igneous.llm import ProviderError
    from igneous.rag import qa

    with _reading() as (s, d):
        try:
            r = qa.answer(s, question)
        except ProviderError as e:  # off, not configured, unreachable, or no usable answer
            raise ToolError(f"ask is unavailable: {e}. The graph tools and `search` don't need the model.") from e
        cited = d.records(r["citations"], record=itemgetter("source_item_id", "source"))
        return d.report({"answerable": r["answerable"] and bool(cited), "answer": r["answer"],
                         "citations": [{"item_id": c["source_item_id"], "node_id": c["node_id"],
                                        "chunk_id": c["chunk_id"], "source": c["source"], "title": c["title"],
                                        "date": _day(c["occurred_at"])} for c in cited],
                         "filters": _filters(d, r.get("filters") or {})})


def _step(step: dict) -> str:
    """A research trace step in one line, for the client's progress display."""
    if step["kind"] == "tool":
        return f"{step['tool']}({', '.join(f'{k}={v!r}' for k, v in step['args'].items())}): {step['note']}"
    if step["kind"] == "turn":
        return f"turn {step['turn']}: {step['calls']} tool calls"
    if step["kind"] == "stop":
        return f"stopped: {step['reason']}"
    return f"briefing: {step.get('kept', 0)} statements citing {step.get('records_cited', 0)} records"


@server.tool()
def research(question: Annotated[str, Field(min_length=1, max_length=2000, pattern=r"\S",
                                            description="whom or what to brief on, or a question")],
             ctx: Context) -> dict:
    """A cited briefing on a person, project, organization or question: an agent reads the graph with these tools (at
    most 12 model turns, 30 tool calls and two minutes), then writes who is involved and the part each plays, what
    happened when, and what is still open, every statement citing records it read (`cites`: item_ids, listed in
    `sources`). The same question on an unchanged graph is answered from the last briefing. A briefing the model cut
    short says why in `incomplete`, and asking again starts over. Calls a paid model many times and takes a minute or
    two: prefer the graph tools for anything a few calls answer."""
    import anyio.from_thread

    from igneous.agent import research as agent
    from igneous.llm import ProviderError

    done = 0

    def progress(step: dict) -> None:  # best effort: a client that asked for progress sees each step
        nonlocal done
        done += 1
        try:
            anyio.from_thread.run(ctx.report_progress, done, None, _step(step))
        except Exception:
            pass

    try:
        r = agent.run(question, on_step=progress)
    except agent.NothingShared as e:
        raise ToolError(str(e)) from e
    except ProviderError as e:  # off, or no key
        raise ToolError(f"research is unavailable: {e}. The graph tools don't need the model.") from e
    if r["status"] == "running":
        raise ToolError(f"research on this question is still running (run {r['id']}); ask again in a minute")
    if r["status"] == "failed":
        raise ToolError(f"research failed: {r['error']}")
    usage = r["usage"] or {}
    return {"question": r["question"], "run_id": r["id"], "cached": r["cached"], **r["report"],
            "research": {k: usage.get(k) for k in ("turns", "tool_calls", "seconds", "stopped")},
            **({"incomplete": r["error"]} if r["status"] == "incomplete" else {})}


# ---------------------------------------------------------------------------------------------------------------
# Writes (IGNEOUS_MCP_WRITE): facts an agent adds for the user, each with the agent's name on it, each undone in one click.
# ---------------------------------------------------------------------------------------------------------------

class NewThing(BaseModel):
    """Something the graph doesn't have yet, which the fact brings in."""
    name: Annotated[str, Field(min_length=1, max_length=120, description="what the user calls it")]
    type: Literal["Project", "Organization"] = Field(
        "Project", description="Project: anything the user does or did (a project, hobby, trip, class, job, club); "
                               "Organization: a company, school, lab or group they were part of")
    kind: Annotated[str, Field(min_length=1, max_length=40)] | None = Field(
        None, description="a project's kind, which sets its section in the explorer: hobby, trip, class, job, project")


Thing = Annotated[int, Field(ge=1)] | NewThing
Why = Annotated[str, Field(min_length=1, max_length=500, description="why: what the user said, or the records (item_ids) "
                                                                     "it comes from")]
# What `remember` may state, from subject to object. Never "same person": two people become one only when the user
# says so in the explorer.
Relation = Literal["INVOLVED_IN", "PART_OF", "WORKED_AT", "MEMBER_OF", "RELATED_TO"]
WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def _client(ctx: Context) -> str:
    """The name the client gave itself when it connected, or 'unknown client'."""
    try:
        params = ctx.session.client_params
    except ValueError:  # called outside any client's request
        params = None
    return (params.client_info.name if params is not None else "") or "unknown client"


def _state(subject: "int | NewThing", relation: str, object_: "int | NewThing", note: str, ctx: Context) -> dict:
    """Add one fact as this client's agent, through a writable session, and answer by the rule every answer follows:
    what it joins by name only where the user shares it. A node the client may not name is refused: it can't have
    learned of it here (the user, whom it is talking to, is the one exception)."""
    from igneous.disclosure import Disclosure
    from igneous.graph import facts

    def end(x: "int | NewThing") -> "int | facts.New":
        return x if isinstance(x, int) else facts.New(x.type, x.name, x.kind)

    by = facts.agent(_client(ctx))
    with SessionLocal() as s:
        d = Disclosure(s)
        owner = identity.self_id(s)
        try:
            for x in (subject, object_):
                if not isinstance(x, int):
                    continue
                identity.node(s, x)  # the id of nothing is an error
                if x != owner and d.name(x) is None:
                    raise ToolError(f"node {x} isn't shared with you: state facts only about what the user shares "
                                    "with you, and about the user")
            r = facts.add(s, end(subject), relation, end(object_), note, by)
        except identity.NotFound as e:
            raise ToolError(f"no node {e.node_id}") from e
        except (LookupError, ValueError) as e:
            raise ToolError(str(e)) from e
        types = dict(s.execute(text("SELECT id, type FROM nodes WHERE id = ANY(:i)"),
                               {"i": [i for i in (r["src"], r["dst"]) if i is not None]}).all())

        def side(node_id: int | None) -> dict | None:
            if node_id is None:  # in the graph once the rebuild that is running publishes
                return None
            if node_id in r["nodes"]:
                return {"node_id": node_id, "type": types[node_id], "new": True}  # called what you called it
            name = d.name(node_id)
            if name is None:
                d.withhold_node(node_id, types[node_id])  # the user, when no record the client may read names them
            return {"node_id": node_id, "type": types[node_id], "name": name}

        answer = {"from": side(r["src"]), "relation": relation, "to": side(r["dst"]), "link_id": r["id"], "by": by,
                  "override_id": r["override_id"], "applied": r["applied"], "already": r["already"]}
        if r.get("note"):
            answer["note"] = r["note"]
        return d.report(answer)


def remember(subject: Thing, relation: Relation, object: Thing, note: Why, ctx: Context) -> dict:
    """Record a fact the user told you, or one you found in their records, so their graph keeps it: `subject relation
    object`. INVOLVED_IN: a person took part in a project (a trip, class, hobby, job). PART_OF: a record, group chat,
    event or project is part of a project, or a project was done at an organization. WORKED_AT / MEMBER_OF: a person
    worked or studied at, or belongs to, an organization. RELATED_TO: any two things are connected. Each side is a
    node_id (`find` it first, or `me` for the user), or something the graph doesn't have yet: {"name", "type":
    "Project" | "Organization", "kind"}. The fact is shown to the user as added by you, with your note, and they can
    take it out in one click; `override_id` undoes it."""
    return _state(subject, relation, object, note, ctx)


def link(a: Annotated[int, Field(ge=1)], b: Annotated[int, Field(ge=1)], why: Why, ctx: Context) -> dict:
    """Record that two things in the graph are connected (RELATED_TO), and why: two node_ids from `find`, `me` or
    another tool. For a specific relation (took part in, part of, worked at), or something new, use `remember`. Shown
    to the user as added by you, and undone in one click."""
    return _state(a, "RELATED_TO", b, why, ctx)


_writing: set[str] = set()  # the write tools being served


def serve_writes(on: bool) -> None:
    """Serve the write tools while writes are on (IGNEOUS_MCP_WRITE), and only then."""
    for tool in (remember, link):
        if on and tool.__name__ not in _writing:
            server.add_tool(tool, annotations=WRITES)
            _writing.add(tool.__name__)
        elif not on and tool.__name__ in _writing:
            server.remove_tool(tool.__name__)
            _writing.discard(tool.__name__)


serve_writes(settings.mcp_write)


def main(database: str | None = None, sources: str | None = None, write: bool | None = None) -> None:
    """Serve over stdio. `database` names another database on the configured server, `sources` replaces
    IGNEOUS_LLM_SOURCES and `write` IGNEOUS_MCP_WRITE, for this server only (`igneous mcp --database --sources
    --write`)."""
    import sys
    import threading

    from igneous import db

    if database:
        db.use_database(database)
    if sources is not None:
        settings.llm_sources = sources
    if write is not None:
        settings.mcp_write = write
    serve_writes(settings.mcp_write)
    if problem := db.schema_status():
        print(f"igneous mcp: {problem}", file=sys.stderr)  # stdout is the protocol channel
        raise SystemExit(2)
    # Rank every relationship once in the background, so the first `me` doesn't wait on it.
    threading.Thread(target=_warm, daemon=True).start()
    server.run("stdio")


def _warm() -> None:
    try:
        me()
    except Exception:  # best effort: the tool call itself reports any real error
        pass


if __name__ == "__main__":
    main()
