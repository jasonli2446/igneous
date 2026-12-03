"""What an answer handed to an outside model may carry: the MCP server's tool results, and the research agent's.

A tool's result reaches the model its client runs, an outbound path for the user's records like a hosted model's
prompt, so it follows the rule every prompt follows (igneous/llm.py):

- text (a record's title, body, excerpt, snippet, a quoted span, a model's claim read from it) only from records in
  the sources opted in to hosted models (`llm.allowed_sources`);
- a node's name only when a prompt may name it (`llm.nameable`), under the name that rule gives; a node's key (an
  address, a handle, a path) never;
- a count for everything else: how many records (by source) and how many nodes (by type) an answer left out, never
  which. Each is counted once, by its id, however many parts of the answer it would have been in (a message in a
  conversation and among the latest shared records, a group chat under two topics).

Ids, types, categories, dates and counts are the graph's structure, not text, and pass. A phone number inside an
opted-in record is that record's text and passes as it is; no contact's name is put in its place, since the name may
come from a source that isn't opted in. Callers pass `named={}` to the readers they share with the explorer for that
reason.
"""
from collections import Counter
from collections.abc import Callable, Iterable
from operator import itemgetter

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import llm


class Disclosure:
    """The rule for one answer, which also counts what the answer leaves out (`report`)."""

    def __init__(self, s: Session, sources: frozenset[str] | None = None):
        self.s = s
        self.sources = llm.allowed_sources() if sources is None else frozenset(sources)
        self._names: dict[int, str | None] = {}
        self._records: dict[int, str] = {}  # each record left out: its source
        self._nodes: dict[int, str] = {}  # each node left out: its type
        self._links: set[int] = set()  # each link left out

    def readable(self, source: str | None) -> bool:
        """Whether text from a record of `source` may be disclosed."""
        return source is not None and source in self.sources

    def names(self, ids: Iterable[int | None]) -> dict[int, str]:
        """{node: the name it may be disclosed under}, for the nodes among `ids` that may be named."""
        wanted = {int(i) for i in ids if i is not None}
        todo = [i for i in wanted if i not in self._names]
        if todo:
            named = llm.nameable(self.s, todo, self.sources) if self.sources else {}
            self._names.update({i: named.get(i) for i in todo})
        return {i: name for i in wanted if (name := self._names[i]) is not None}

    def name(self, node_id: int | None) -> str | None:
        """The name `node_id` may be disclosed under, or None."""
        return self.names([node_id]).get(node_id) if node_id is not None else None

    def withhold_record(self, record_id: int, source: str | None) -> None:
        """Count a record (a source_items id) of `source` an answer leaves out."""
        self._records.setdefault(int(record_id), source or "unknown")

    def withhold_records(self, ids: Iterable[int]) -> None:
        """Count the records `ids` an answer leaves out, each by the source it came from."""
        todo = sorted({int(i) for i in ids} - self._records.keys())
        if todo:
            self._records.update(self.s.execute(text("SELECT id, source FROM source_items WHERE id = ANY(:i)"),
                                                {"i": todo}).all())

    def withhold_node(self, node_id: int, node_type: str | None) -> None:
        """Count a node of `node_type` an answer leaves out."""
        self._nodes.setdefault(int(node_id), node_type or "node")

    def withhold_link(self, edge_id: int) -> None:
        """Count a link an answer leaves out (one with an end it may not name)."""
        self._links.add(int(edge_id))

    def records(self, rows: Iterable[dict],
                record: Callable[[dict], tuple[int, str | None]] = itemgetter("id", "source")) -> list[dict]:
        """The rows (records, or anything read from one record) whose record may be read; the rest's records counted.
        `record(row)` is the id and source of the record a row is, or was read from."""
        kept = []
        for row in rows:
            record_id, source = record(row)
            if self.readable(source):
                kept.append(row)
            else:
                self.withhold_record(record_id, source)
        return kept

    def nodes(self, rows: Iterable[dict], key: str = "node_id", kind: str = "type") -> list[dict]:
        """The rows whose node (`key`) may be named, each with `name` set to that name; the rest counted by `kind`."""
        rows = list(rows)
        named = self.names(row[key] for row in rows)
        kept = []
        for row in rows:
            if (name := named.get(row[key])) is None:
                self.withhold_node(row[key], row.get(kind))
            else:
                kept.append({**row, "name": name})
        return kept

    def report(self, answer: dict) -> dict:
        """`answer`, with `withheld` saying how many records (by source) and nodes (by type, a link as "link") it left
        out, if any."""
        withheld = {}
        if self._records:
            withheld["records"] = dict(sorted(Counter(self._records.values()).items()))
        nodes = Counter(self._nodes.values()) + Counter({"link": len(self._links)})
        if nodes:
            withheld["nodes"] = dict(sorted(nodes.items()))
        if withheld:
            withheld["why"] = ("Only records in the sources opted in to hosted models (IGNEOUS_LLM_SOURCES) and the "
                               "people and things they name are shared with this client; these count the rest, each "
                               "once.")
            answer["withheld"] = withheld
        return answer
