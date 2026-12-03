"""Hosted model calls, their result cache, and the one rule for what a hosted model may read.

Every hosted call follows the same policy: a prompt carries text only from records in opted-in sources
(`allowed_sources`), names only of people and things that appear in such records under a name grounded in them
(`nameable`, `visible_nodes`), and counts for everything else. A tool result in an agent's conversation
(`agent_turn`) is part of its prompt and follows the same rule (igneous/disclosure.py). A cached model result may be
reused whatever the policy says now: it discloses nothing new.
"""
import json
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import islice

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import source_catalog
from igneous.config import settings
from igneous.graph.derived import added_sql
from igneous.graph.identity import members_sql as identity_members
from igneous.providers import (
    LLMDisabled,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
    TurnResult,
    chat,
    service,
    tool_turn,
    unavailable,
)

__all__ = ["LLMDisabled", "ProviderError", "ProviderTimeout", "ProviderUnavailable", "TurnResult", "agent_turn", "allowed_sources",
           "cache_lookup", "cache_lookup_many", "cache_store", "cache_store_many", "complete", "concurrently",
           "model_status", "nameable", "require_whole_corpus", "structured", "unavailable", "visible_nodes"]

LOCAL_SOURCES = source_catalog.LOCAL_TEXT  # also need IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED


def structured(system: str, user: str, schema: dict, max_tokens: int = 4000, effort: str = "low",
               model: str | None = None, timeout: float | None = None, retries: int | None = None) -> tuple[dict, dict]:
    """One schema-constrained chat call (on `model`, else IGNEOUS_LLM_MODEL) returning parsed JSON and usage; `timeout`
    and `retries` bound it for a caller with a time budget (providers.py). Raises the providers' errors: LLMDisabled,
    ProviderUnavailable, or ProviderError, which also covers an answer that isn't the JSON object the schema asks
    for."""
    options = {k: v for k, v in (("timeout", timeout), ("retries", retries)) if v is not None}
    result = chat([
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ], schema, max_tokens=max_tokens, effort=effort, model=model, **options)
    try:
        parsed = json.loads(result.text)
    except json.JSONDecodeError as e:
        raise ProviderError(f"the model's answer is not JSON: {e}") from e
    if not isinstance(parsed, dict):
        raise ProviderError("the model's answer is not a JSON object")
    return parsed, result.usage


def complete(messages: list[dict], max_tokens: int = 2000, effort: str = "low", model: str | None = None) -> str:
    """One free-text chat call (on `model`, else IGNEOUS_LLM_MODEL) for a caller that drives the conversation itself,
    such as another engine answering from an export of the graph. `messages` are {role, content} with an optional
    system message; their content follows the same rule as every prompt. Raises the providers' errors."""
    return chat(messages, max_tokens=max_tokens, effort=effort, model=model).text


def agent_turn(system: str, history: list[dict], tools: list[dict], max_tokens: int = 16000, effort: str = "medium",
               model: str | None = None, timeout: float | None = None, retries: int | None = None) -> TurnResult:
    """One turn of an agent's conversation with tools (on `model`, else IGNEOUS_LLM_MODEL): the model answers `history`
    with text, tool calls or both. Every tool is strict (its calls match its schema) and whether to call one is the
    model's choice (tool_choice auto).

    `history` is append-only: the caller appends the turn's `content` unchanged, then one user message with a result
    for each tool call, and never edits an earlier message (the model's thinking is tied to the conversation it was
    made in). Everything in it follows the rule above: the user's question, and tool results that went through
    igneous/disclosure.py. `timeout` and `retries` bound the turn for a caller with a time budget (providers.py). Raises
    the providers' errors; a turn cut off at max_tokens, or declined, comes back with that stop_reason."""
    options = {k: v for k, v in (("timeout", timeout), ("retries", retries)) if v is not None}
    return tool_turn(system, history, tools, max_tokens=max_tokens, effort=effort, model=model, **options)


def concurrently[T](calls: Iterable[Callable[[], T]]) -> Iterator[T | Exception]:
    """Make hosted calls IGNEOUS_LLM_WORKERS at a time, and yield what each returns, or the exception it raises, in
    the order given. Each runs on a worker thread, so it only calls the model: the caller reads what its prompt needs
    before, and stores each answer as it is yielded, on its own thread (a database session belongs to one thread).
    Calls start as earlier ones are taken, a few ahead; leaving the loop starts no more, and closing it (the loop's
    end does) cancels those not yet under way."""
    calls = iter(calls)
    workers = settings.llm_workers
    if workers <= 1:
        for call in calls:
            try:
                result: T | Exception = call()
            except Exception as e:  # the caller decides what a failed call means
                result = e
            yield result
        return
    pool = ThreadPoolExecutor(workers, thread_name_prefix="llm")
    try:
        ahead = deque(pool.submit(call) for call in islice(calls, 2 * workers))
        while ahead:
            future = ahead.popleft()
            try:
                result = future.result()
            except Exception as e:
                result = e
            ahead.extend(pool.submit(call) for call in islice(calls, 1))
            yield result
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def cache_lookup(key: str) -> dict | None:
    """The model result stored under `key` (llm_cache), or None."""
    return cache_lookup_many([key]).get(key)


def cache_lookup_many(keys: Iterable[str]) -> dict[str, dict]:
    """The model results stored under any of `keys` (llm_cache), by key."""
    from igneous.db import SessionLocal

    keys = sorted(set(keys))
    if not keys:
        return {}
    with SessionLocal() as cs:
        return dict(cs.execute(text("SELECT cache_key, response FROM llm_cache WHERE cache_key = ANY(:k)"),
                               {"k": keys}).all())


def cache_store(key: str, value: dict, replace: bool = False) -> None:
    """Store a model result under `key` in a transaction of its own, committed now: a paid result outlives the
    caller's rollback or a killed run, and never waits for the caller's transaction. `replace` overwrites an older
    entry; otherwise the first stored result stays."""
    cache_store_many({key: value}, replace=replace)


def cache_store_many(values: dict[str, dict], replace: bool = False) -> None:
    """Store model results, each under its key, as `cache_store` stores one: in one transaction of their own."""
    from igneous.db import SessionLocal

    if not values:
        return
    conflict = "DO UPDATE SET response = EXCLUDED.response, created_at = now()" if replace else "DO NOTHING"
    with SessionLocal() as cs:
        cs.execute(text(f"INSERT INTO llm_cache (cache_key, response) VALUES (:k, CAST(:r AS jsonb)) "
                        f"ON CONFLICT (cache_key) {conflict}"),
                   [{"k": k, "r": json.dumps(values[k])} for k in sorted(values)])
        cs.commit()


def allowed_sources(value: str | None = None) -> frozenset[str]:
    """Stored source values whose records may reach a hosted model: the ids in IGNEOUS_LLM_SOURCES.

    `takeout` (the Sources page id) stands for every Takeout product. Local files and Apple Notes also need
    IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true. Empty, the default, allows nothing."""
    out: set[str] = set()
    for source in (value if value is not None else settings.llm_sources).split(","):
        source = source.strip()
        if source == "takeout":
            out.update(source_catalog.of_connector("takeout"))
        elif source:
            out.add(source)
    if not settings.local_sources_model_enabled:
        out.difference_update(LOCAL_SOURCES)
    return frozenset(out)


def visible_nodes(s: Session, ids, sources: frozenset[str] | None = None) -> set[int]:
    """The nodes among `ids` a prompt may name (`nameable`)."""
    return set(nameable(s, ids, sources))


# The edges a record states: all but a fact you or an agent added (graph/facts.py: extractor 'user' or 'agent:<name>'),
# which is someone's word, not something any record says, so it never makes either of its ends appear in a record.
_STATED_BY_RECORDS = f"NOT {added_sql('e.extractor')}"
# The records a node appears in (the node's own record, the record of an edge a record states or of the node at its
# other end, such an edge's evidence), from allowed sources, as EXISTS clauses over `m`; `{match}` narrows the record
# `si`. An identity link's evidence is the records of its two identities (graph/resolve.py, graph/self_identity.py):
# a person appears in their own identities' records, never in another person's through a link that would join them.
_APPEARS = f"""(
    EXISTS (SELECT 1 FROM nodes x JOIN source_items si ON si.id = x.source_item_id
            WHERE x.id = m AND si.source = ANY(CAST(:src AS text[])) {{match}})
    OR EXISTS (SELECT 1 FROM edges e JOIN source_items si ON si.id = e.source_item_id
               WHERE e.src = m AND {_STATED_BY_RECORDS} AND si.source = ANY(CAST(:src AS text[])) {{match}})
    OR EXISTS (SELECT 1 FROM edges e JOIN source_items si ON si.id = e.source_item_id
               WHERE e.dst = m AND {_STATED_BY_RECORDS} AND si.source = ANY(CAST(:src AS text[])) {{match}})
    OR EXISTS (SELECT 1 FROM edges e JOIN nodes o ON o.id = e.dst JOIN source_items si ON si.id = o.source_item_id
               WHERE e.src = m AND {_STATED_BY_RECORDS} AND si.source = ANY(CAST(:src AS text[])) {{match}})
    OR EXISTS (SELECT 1 FROM edges e JOIN nodes o ON o.id = e.src JOIN source_items si ON si.id = o.source_item_id
               WHERE e.dst = m AND {_STATED_BY_RECORDS} AND si.source = ANY(CAST(:src AS text[])) {{match}})
    OR EXISTS (SELECT 1 FROM edges e JOIN edge_evidence ev ON ev.edge_id = e.id
               JOIN source_items si ON si.id = ev.source_item_id
               WHERE (e.src = m OR e.dst = m) AND {_STATED_BY_RECORDS} AND e.type <> 'SAME_AS'
                 AND si.source = ANY(CAST(:src AS text[])) {{match}}))"""
# ...whose text holds the name being checked (:name per row, lowercase).
_HOLDS = ("AND strpos(lower(coalesce(si.title, '') || ' ' || coalesce(si.body_text, '') || ' ' || "
          "CAST(si.raw_meta AS text)), {name}) > 0")


def _named_elsewhere(type_: str, props: dict, own_record_allowed: bool, given: bool) -> bool:
    """Whether a node's name came from outside the allowed records it appears in, so the name itself must be found
    there: a person's, unless an allowed record gave them exactly that name (`given`: a mail header, or a card or
    LinkedIn connection whose source is allowed; never a calendar invite or chat that isn't, your resume, or another
    identity's name shown for them); any organization's (contact cards, LinkedIn, your resume, a domain's signatures, a
    fact); a Project named by your resume, by you or by an agent (a fact brought it in: graph/facts.py); a chat or
    folder (named by its own source, which may not be allowed)."""
    if type_ == "Person":
        return not given
    if type_ == "Project":
        return bool(props.get("renamed")) or props.get("named_from") in ("profile", "you") or "added_by" in props
    if type_ == "Organization":
        return True
    return not own_record_allowed


def nameable(s: Session, ids, sources: frozenset[str] | None = None) -> dict[int, str]:
    """The nodes among `ids` a prompt may name, each with the name it may use.

    A node qualifies when it appears in a record from an allowed source: its own record, the record of an edge a
    record states or of the node at that edge's other end, or that edge's evidence (a fact you or an agent added is
    someone's word, not a record's, so it never counts); for a person, any of their identities' records. Its name must be grounded in
    such records too: read from them (a calendar title, a term found in them; for a person, a name one of them gave
    them, such as a sender's display name) or given by a model that read only them (a judged thread). A name that
    came from elsewhere (`_named_elsewhere`: a person's from a calendar invite or chat whose source isn't allowed, a
    contact card's, your resume's) must itself appear in one of those records, in any identity's for a person;
    failing that, a Project you renamed is named as it was derived."""
    ids = sorted({int(i) for i in ids if i is not None})
    allowed = sorted(allowed_sources() if sources is None else sources)
    if not ids or not allowed:
        return {}
    rows = s.execute(text(f"""
        WITH c AS (SELECT n.*, EXISTS (SELECT 1 FROM (SELECT n.id AS m) q WHERE {_APPEARS.format(match='')}) AS direct
                   FROM nodes n WHERE n.id = ANY(CAST(:ids AS bigint[])))
        SELECT c.id, c.type, c.name, c.props, c.direct,
               COALESCE(own.source = ANY(CAST(:src AS text[])), false) AS own,
               EXISTS (SELECT 1 FROM spine_node_support x JOIN source_items si ON si.id = x.source_item_id
                       WHERE x.node_id = c.id AND x.name = c.name AND si.source = ANY(CAST(:src AS text[]))) AS given
        FROM c LEFT JOIN source_items own ON own.id = c.source_item_id
        WHERE c.direct OR (c.type = 'Person' AND EXISTS (
            SELECT 1 FROM ({identity_members('c.id')}) q(m) WHERE {_APPEARS.format(match='')}))
    """), {"ids": ids, "src": allowed}).all()
    out = {r.id: r.name for r in rows if r.direct and not _named_elsewhere(r.type, r.props or {}, r.own, r.given)}
    check = {r.id: r for r in rows if r.id not in out}
    if not check:
        return out
    # Names from elsewhere: kept where one of the records (any identity's, for a person) holds the name.
    candidates = [{"id": r.id, "name": r.name.lower()} for r in check.values()]
    candidates += [{"id": r.id, "name": (r.props or {})["original_name"].lower()} for r in check.values()
                   if r.type == "Project" and (r.props or {}).get("original_name")
                   and not _named_elsewhere("Project", {**r.props, "renamed": False}, r.own, r.given)]
    held = s.execute(text(f"""
        WITH c AS (SELECT * FROM jsonb_to_recordset(CAST(:c AS jsonb)) AS c(id bigint, name text)),
        ident AS (SELECT c.id, c.name, COALESCE((SELECT canonical_id FROM canonical WHERE node_id = c.id), c.id) AS head
                  FROM c),
        mem AS (SELECT id, name, head AS m FROM ident UNION SELECT id, name, id FROM ident
                UNION SELECT i.id, i.name, k.node_id FROM ident i JOIN canonical k ON k.canonical_id = i.head)
        SELECT DISTINCT id, name FROM mem WHERE {_APPEARS.format(match=_HOLDS.format(name='mem.name'))}
    """), {"c": json.dumps(candidates), "src": allowed}).all()
    for nid, name in held:
        r = check[nid]
        if name == r.name.lower():
            out[nid] = r.name
        elif nid not in out:
            out[nid] = r.props["original_name"]
    return out


def require_whole_corpus(s: Session) -> None:
    """For eval and demo tools that send records from the whole database: stop unless every source in it is
    opted in (IGNEOUS_LLM_SOURCES=email for the Enron demo database)."""
    present = set(s.execute(text("SELECT DISTINCT source FROM source_items")).scalars())
    missing = sorted(present - allowed_sources())
    if missing:
        raise SystemExit(f"This sends records from the whole database to the model. Opt in every source it holds "
                         f"(IGNEOUS_LLM_SOURCES); not opted in: {', '.join(missing)}")


def model_status() -> dict:
    """What the Sources page says about hosted model use."""
    hosted = service()
    return {"enabled": settings.llm_enabled, "configured": hosted is not None, "service": hosted,
            "sources": sorted(allowed_sources()), "local_sources": settings.local_sources_model_enabled}
