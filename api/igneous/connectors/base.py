"""Connector contract and the sync runner that makes every connector resumable and idempotent.

A connector yields SourceItems with Checkpoints between them, and for what was deleted Tombstones, a CompletedWindow
for a part it listed completely from a date on, or a final CompletedScan. A connector that keeps one item per
conversation per day yields DaysRead for a part it read again into the days of your zone. `run_sync` is the storage
boundary: it stores each item without NUL characters and with every credential in its title, its text and the text in
its metadata redacted (`redact.py`), then upserts it, skipping it when its content hash is unchanged.
"""
import hashlib
import json
import time
from bisect import bisect_left
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous.connectors import redact as rules
from igneous.connectors.redact import redact, redact_moving


@dataclass
class SourceItem:
    """One record. `raw_meta["boundaries"]`, when a parser recorded them, are offsets into `body_text` (pages,
    sections, slides, sheets); `raw_meta["redactions"]` counts the credentials removed from the item's text."""
    source: str
    external_id: str
    title: str | None
    body_text: str | None
    occurred_at: datetime | None = None
    mime: str | None = None
    raw_meta: dict = field(default_factory=dict)

    @property
    def content_hash(self) -> str:
        """What the upsert and rebuild markers compare: title, text, metadata, date and MIME type.

        A zoned date is hashed in UTC, so two representations of the same instant compare equal.
        """
        h = hashlib.sha256()
        h.update((self.title or "").encode())
        h.update((self.body_text or "").encode())
        h.update(json.dumps(self.raw_meta, sort_keys=True, default=str).encode())
        when = self.occurred_at
        if when is not None and when.tzinfo is not None:
            when = when.astimezone(UTC)
        h.update(json.dumps([when.isoformat() if when is not None else None, self.mime]).encode())
        return h.hexdigest()


def _without_nul(value, positions: list[int] | None = None):
    """`value` without NUL characters, which Postgres text can't hold (some PDFs and Office files extract with
    them), in strings at any depth. With `positions` (offsets into a string), also where each lands."""
    if isinstance(value, str):
        if "\x00" not in value:
            return value if positions is None else (value, positions)
        nuls = [i for i, c in enumerate(value) if c == "\x00"]
        clean = value.replace("\x00", "")
        return clean if positions is None else (clean, [p - bisect_left(nuls, p) for p in positions])
    if isinstance(value, dict):
        return {_without_nul(k): _without_nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_nul(v) for v in value]
    return value if positions is None else (value, positions)


# raw_meta keys whose values identify or locate something (ids and keys, paths, addresses and handles, hashes,
# labels, dates, offsets): the graph joins on them and the reader opens them, so redaction never rewrites them, at
# any depth. Everything else in raw_meta is text, and redacted like the title and body.
STRUCTURAL = frozenset({
    "account", "path", "folders", "drive_id", "parents", "url", "web_view_link", "repo_url",
    "gmail_thread_id", "message_id", "in_reply_to", "references", "fingerprint", "labels",
    "series_key", "event_key", "event_id", "calendar_id", "start", "end", "modified_time",
    "chat", "participants", "senders", "session", "session_id", "tool", "day", "zone", "kind", "product", "group",
    "repo", "repo_path", "cwd", "branches", "number", "sha", "author", "login",
    "email", "emails", "phones", "key", "place_id",
    "parser", "original_mime", "parse_status", "size", "redactions", "boundaries_redacted",
})


def _redact_meta(value, key: str | None = None) -> tuple[object, int]:
    """`value` with every credential in its text redacted, except under STRUCTURAL keys (a list's items count as
    under its key), and how many were removed."""
    if key in STRUCTURAL:
        return value, 0
    if isinstance(value, str):
        out, found = redact(value)
        return out, sum(found.values())
    if isinstance(value, dict):
        pairs = [(k, *_redact_meta(v, k)) for k, v in value.items()]
        return {k: v for k, v, _ in pairs}, sum(n for _, _, n in pairs)
    if isinstance(value, list):
        pairs = [_redact_meta(v, key) for v in value]
        return [v for v, _ in pairs], sum(n for _, n in pairs)
    return value, 0


def _count(redactions) -> int:
    """`raw_meta["redactions"]` as a number: stored as one, or (on some Local files and Notes items) as one per
    kind."""
    if isinstance(redactions, dict):
        return sum(v for v in redactions.values() if isinstance(v, int))
    return redactions if isinstance(redactions, int) else 0


def _store(item: SourceItem, offsets: list[int]) -> tuple[SourceItem, list[int]]:
    """`stored(item)`, and where each of `offsets` (positions in its text) lands in the stored text."""
    meta, meta_found = _redact_meta(_without_nul(item.raw_meta))
    bounds = meta.get("boundaries") if isinstance(meta.get("boundaries"), list) else []
    marks = [b[k] for b in bounds for k in ("start", "end")] + list(offsets)
    body, marks = _without_nul(item.body_text, marks)
    body, body_found, marks = redact_moving(body, marks)
    title, title_found = redact(_without_nul(item.title))
    found = sum(body_found.values()) + sum(title_found.values()) + meta_found
    if bounds:
        meta["boundaries"] = [{**b, "start": marks[2 * i], "end": marks[2 * i + 1]} for i, b in enumerate(bounds)]
    if found:
        meta["redactions"] = _count(meta.get("redactions")) + found
        if bounds:
            meta["boundaries_redacted"] = True  # the chunker trusts boundaries that moved with the redactions
    return replace(item, title=title, body_text=body, raw_meta=meta), marks[2 * len(bounds):]


def stored(item: SourceItem) -> SourceItem:
    """The item as it is stored: no NUL characters, and no credentials (`redact.VERSION` of the rules) in its title,
    its text or the text in its metadata; its boundaries move with the text. Removals are added to
    `raw_meta["redactions"]`."""
    return _store(item, [])[0]


@dataclass
class Checkpoint:
    """Yielded by a connector when everything before it is safe to skip on resume."""
    cursor: dict


# How often a long scan whose cursor is big to write (every file it has seen) checkpoints: by time, not by count, so
# the writes stay few however many items it holds.
CHECKPOINT_SECONDS = 30.0


class Every:
    """`due()` is true at most once per CHECKPOINT_SECONDS: when a long scan should yield its next Checkpoint."""

    def __init__(self):
        self.last = time.monotonic()

    def __call__(self) -> bool:
        if time.monotonic() - self.last < CHECKPOINT_SECONDS:
            return False
        self.last = time.monotonic()
        return True


@dataclass
class CompletedScan:
    """The last event of a sync that listed everything in its scopes. Only this event deletes items: the items of
    `source` inside `scopes` that the scan did not observe.

    A scope is an external id that covers itself and every id below it (`me@x.com` covers `me@x.com/...`), so a
    scan of one account, folder or mailbox reconciles only that part of the source. No scopes means the whole
    source. `kept` scopes are parts the scan could not list (a folder it may not read): their items stay.
    `external_ids` holds every id observed, including ids the connector chose not to store as items.
    """
    cursor: dict
    source: str
    external_ids: frozenset[str]
    scopes: tuple[str, ...] = ()
    kept: tuple[str, ...] = ()
    allow_empty_prune: bool = False


@dataclass
class CompletedWindow:
    """A listing of everything in one scope from `since` on, in the middle of a sync: the items of `source` in `scope`
    (an external id that covers itself and every id below it, as in a CompletedScan) that happened at `since` or later
    and that the listing did not observe are deleted. An empty listing deletes them all. A Google Calendar's first
    listing of a calendar, every event from a year back on, is one."""
    source: str
    scope: str
    since: datetime
    external_ids: frozenset[str]


@dataclass
class DaysRead:
    """Every record of one scope (a conversation, a chat session, a product's history) from `since` to `until` was
    read again into day items keyed by the days of `zone` (igneous/when.py), each recording it as raw_meta.zone. The
    stored day items of `source` in `scope` keyed in another zone (one recording none was keyed in UTC) that start in
    that span held those same records under that zone's days, so they are deleted. Items keyed in `zone` never are:
    reading a scope again in the same zone deletes nothing."""
    source: str
    scope: str
    since: datetime
    until: datetime
    zone: str


@dataclass
class Tombstone:
    """An item a change feed reports removed. With `prefix`, every item in the scope `external_id` names (the id
    and everything below it, as in a CompletedScan)."""
    source: str
    external_id: str
    prefix: bool = False


class Connector(Protocol):
    name: str

    def sync(self, cursor: dict) -> Iterator[SourceItem | Checkpoint | CompletedScan | CompletedWindow | DaysRead
                                              | Tombstone]: ...


UPSERT = text("""
INSERT INTO source_items (source, external_id, content_hash, mime, title, body_text, raw_meta, occurred_at,
                          redaction_version)
VALUES (:source, :external_id, :content_hash, :mime, :title, :body_text, CAST(:raw_meta AS jsonb), :occurred_at,
        :redaction_version)
ON CONFLICT (source, external_id) DO UPDATE SET
    content_hash = EXCLUDED.content_hash, mime = EXCLUDED.mime, title = EXCLUDED.title,
    body_text = EXCLUDED.body_text, raw_meta = EXCLUDED.raw_meta, occurred_at = EXCLUDED.occurred_at,
    redaction_version = EXCLUDED.redaction_version, item_class = NULL, updated_at = now()
WHERE source_items.content_hash <> EXCLUDED.content_hash
RETURNING (xmax = 0) AS inserted
""")


def store(s: Session, item: SourceItem) -> tuple[str, SourceItem]:
    """Store one item as a connector read it: `stored(item)` (what is kept of it), upserted unless the content hash
    stored for it is the same. Returns "inserted", "updated" or "unchanged", and the item as stored."""
    item = stored(item)
    row = s.execute(UPSERT, {
        "source": item.source, "external_id": item.external_id, "content_hash": item.content_hash,
        "mime": item.mime, "title": item.title, "body_text": item.body_text,
        "raw_meta": json.dumps(item.raw_meta, default=str), "occurred_at": item.occurred_at,
        "redaction_version": rules.VERSION,
    }).first()
    return ("unchanged" if row is None else "inserted" if row.inserted else "updated"), item


def load_cursor(s: Session, connector: str, account: str) -> dict:
    row = s.execute(text("SELECT cursor FROM sync_state WHERE connector = :c AND account = :a"),
                    {"c": connector, "a": account}).first()
    return row[0] if row else {}


def save_cursor(s: Session, connector: str, account: str, cursor: dict) -> None:
    s.execute(text("""
        INSERT INTO sync_state (connector, account, cursor) VALUES (:c, :a, CAST(:cur AS jsonb))
        ON CONFLICT (connector, account) DO UPDATE SET cursor = EXCLUDED.cursor, updated_at = now()
    """), {"c": connector, "a": account, "cur": json.dumps(cursor)})


def _in_scopes(param: str) -> str:
    """SQL: external_id lies in one of the scopes bound to :param. A literal comparison, not LIKE: account names
    and paths may contain wildcard characters."""
    return (f"EXISTS (SELECT 1 FROM unnest(CAST(:{param} AS text[])) AS scope(id) WHERE external_id = scope.id "
            f"OR left(external_id, char_length(scope.id) + 1) = scope.id || '/')")


def _reconcile(s: Session, scan: CompletedScan) -> int:
    """Delete the items in a completed scan's scopes that it did not observe."""
    if not scan.external_ids and not scan.allow_empty_prune:
        return 0  # an empty listing is likelier a failure than a source that emptied
    where = ["source = :source",
             "NOT EXISTS (SELECT 1 FROM unnest(CAST(:observed AS text[])) AS seen(id) WHERE seen.id = external_id)"]
    if scan.scopes:
        where.append(_in_scopes("scopes"))
    if scan.kept:
        where.append(f"NOT {_in_scopes('kept')}")
    return s.execute(text(f"DELETE FROM source_items WHERE {' AND '.join(where)}"), {
        "source": scan.source, "observed": sorted(scan.external_ids), "scopes": list(scan.scopes),
        "kept": list(scan.kept)}).rowcount


def _reconcile_window(s: Session, window: CompletedWindow) -> int:
    """Delete the items in a completed window's scope, from its start on, that it did not observe."""
    return s.execute(text(f"""
        DELETE FROM source_items WHERE source = :source AND occurred_at >= :since AND {_in_scopes('scopes')}
          AND NOT EXISTS (SELECT 1 FROM unnest(CAST(:observed AS text[])) AS seen(id) WHERE seen.id = external_id)
    """), {"source": window.source, "since": window.since, "scopes": [window.scope],
           "observed": sorted(window.external_ids)}).rowcount


def _reconcile_days(s: Session, read: DaysRead) -> int:
    """Delete the day items in a scope read again into the days of a zone that were keyed in another zone and start
    in the span read."""
    return s.execute(text(f"""
        DELETE FROM source_items WHERE source = :source AND {_in_scopes('scopes')}
          AND occurred_at BETWEEN :since AND :until AND COALESCE(raw_meta->>'zone', 'UTC') <> :zone
    """), {"source": read.source, "scopes": [read.scope], "since": read.since, "until": read.until,
           "zone": read.zone}).rowcount


def first_day_elsewhere(s: Session, source: str) -> Callable[[str], datetime | None]:
    """For a connector that keeps one item per conversation per day: when the oldest of `source`'s stored day items
    keyed in a zone other than the one given starts (the start of its day, in the zone it was keyed in), or None when
    every day is keyed in that zone. Reading again from there covers every such item (DaysRead)."""
    from igneous import when

    def first(zone: str) -> datetime | None:
        row = s.execute(text("""
            SELECT raw_meta->>'day' AS day, COALESCE(raw_meta->>'zone', 'UTC') AS zone, occurred_at FROM source_items
            WHERE source = :source AND raw_meta ? 'day' AND COALESCE(raw_meta->>'zone', 'UTC') <> :zone
            ORDER BY occurred_at NULLS LAST LIMIT 1
        """), {"source": source, "zone": zone}).first()
        if row is None:
            return None
        if row.day and when.valid(row.zone):
            return min(when.day_start(row.day, row.zone), row.occurred_at or datetime.max.replace(tzinfo=UTC))
        return row.occurred_at
    return first


def _delete(s: Session, tombstone: Tombstone) -> int:
    where = _in_scopes("scopes") if tombstone.prefix else "external_id = :external_id"
    return s.execute(text(f"DELETE FROM source_items WHERE source = :source AND {where}"), {
        "source": tombstone.source, "external_id": tombstone.external_id, "scopes": [tombstone.external_id]}).rowcount


def _deleted(s: Session, n: int) -> int:
    """Deleted items can't reach the spine, so the deletion is recorded for the stages that skip work while nothing
    changed (graph/dirty.py). The record joins the deleting transaction: no deletion commits without it."""
    if n:
        from igneous.graph import dirty
        dirty.mark_rebuild(s)
    return n


def run_sync(s: Session, connector: Connector, account: str = "default", limit: int | None = None) -> dict:
    """Upsert every item; delete only what a Tombstone names, what a CompletedWindow or CompletedScan did not
    observe, and the day items a DaysRead says were keyed in another zone.

    A Checkpoint commits what came before it and never implies a complete scan, so an exception, a stopped process
    or `limit` (which stops at the first checkpoint after that many items) can store additions and updates but never
    deletes an item the scan had not reached. `redactions` counts the credentials removed from the items read.
    """
    stats = {"inserted": 0, "updated": 0, "unchanged": 0, "deleted": 0, "redactions": 0}
    cursor = load_cursor(s, connector.name, account)
    seen = 0
    for obj in connector.sync(cursor):
        if isinstance(obj, CompletedScan):
            stats["deleted"] += _deleted(s, _reconcile(s, obj))
            save_cursor(s, connector.name, account, obj.cursor)
            s.commit()
            break
        if isinstance(obj, Tombstone):
            stats["deleted"] += _deleted(s, _delete(s, obj))
            continue
        if isinstance(obj, CompletedWindow):
            stats["deleted"] += _deleted(s, _reconcile_window(s, obj))
            continue
        if isinstance(obj, DaysRead):
            stats["deleted"] += _deleted(s, _reconcile_days(s, obj))
            continue
        if isinstance(obj, Checkpoint):
            save_cursor(s, connector.name, account, obj.cursor)
            s.commit()
            if limit is not None and seen >= limit:
                break
            continue
        outcome, item = store(s, obj)
        stats[outcome] += 1
        stats["redactions"] += _count(item.raw_meta.get("redactions"))
        seen += 1
    s.commit()
    return stats


# Offsets into an item's text that the graph stores: the spans of model-derived edges (and of edges the verifier
# dropped, which keep their columns).
_SPANS = text("""
    SELECT 'edges' AS tab, id, span_start, span_end FROM edges WHERE source_item_id = :i AND span_start IS NOT NULL
    UNION ALL
    SELECT 'edges_dropped', id, span_start, span_end FROM edges_dropped WHERE source_item_id = :i AND span_start IS NOT NULL
""")


def redact_stored(s: Session, batch: int = 500) -> dict:
    """Bring items stored under an earlier version of the redaction rules (`redact.VERSION`) up to the current one:
    the pipeline's first step, so the spine and the chunks only ever read redacted text.

    Each item gets the transform `run_sync` gives new ones (`stored`). One whose title or text changes is rewritten
    with its content hash, the spans graph edges hold into its text move with it, and nodes named by its old title take
    the new one. Its new content hash makes the spine and the chunk stage read it again, as any change of content does
    (each stage reads a record whose hash differs from the one it last read): its chunks, and so their embeddings, are
    made again, and the spine records the change for the stages it concerns. Any other item only records the version
    and the hash of its stored content, so syncing it again reads as unchanged. With every item current, this is one
    index lookup.
    """
    checked = changed = 0
    after = 0
    while True:
        rows = s.execute(text("""
            SELECT id, source, external_id, title, body_text, mime, occurred_at, raw_meta FROM source_items
            WHERE redaction_version < :v AND id > :after ORDER BY id LIMIT :n
        """), {"v": rules.VERSION, "after": after, "n": batch}).all()
        if not rows:
            break
        current: dict[int, str] = {}  # id -> hash of the items whose stored content stays as it is
        for row in rows:
            old = SourceItem(row.source, row.external_id, row.title, row.body_text, row.occurred_at, row.mime,
                             row.raw_meta or {})
            new = stored(old)
            values = {"i": row.id, "v": rules.VERSION, "h": new.content_hash}
            if (new.title, new.body_text, new.raw_meta) == (old.title, old.body_text, old.raw_meta):
                current[row.id] = new.content_hash
                continue
            if new.body_text != old.body_text and (spans := s.execute(_SPANS, {"i": row.id}).all()):
                _, moved = _store(old, [p for span in spans for p in (span.span_start, span.span_end)])
                for k, span in enumerate(spans):
                    s.execute(text(f"UPDATE {span.tab} SET span_start = :a, span_end = :b WHERE id = :id"),
                              {"a": moved[2 * k], "b": moved[2 * k + 1], "id": span.id})
            if new.title != old.title and old.title:
                s.execute(text("UPDATE nodes SET name = :new WHERE source_item_id = :i AND name = :old"),
                          {"i": row.id, "new": new.title or "", "old": old.title})
            s.execute(text("""
                UPDATE source_items SET title = :t, body_text = :b, raw_meta = CAST(:m AS jsonb), content_hash = :h,
                       redaction_version = :v, item_class = NULL, updated_at = now()
                WHERE id = :i"""), {**values, "t": new.title, "b": new.body_text,
                                    "m": json.dumps(new.raw_meta, default=str)})
            changed += 1
        s.execute(text("""
            UPDATE source_items si SET redaction_version = :v, content_hash = u.h
            FROM unnest(CAST(:ids AS bigint[]), CAST(:hashes AS text[])) AS u(id, h) WHERE si.id = u.id
        """), {"v": rules.VERSION, "ids": list(current), "hashes": list(current.values())})
        checked += len(rows)
        after = rows[-1].id
        s.commit()
    return {"checked": checked, "redacted": changed}
