"""Your corrections to derived Projects and the facts you or an agent added, stored as intents and applied last.

Every derived stage rebuilds its own rows on each run, so a correction can't live on the rows it corrects. It lives
in `overrides`, keyed by natural keys (`Type:key`, e.g. `Project:thread:4f2a...`), never by node or edge ids, which
change on every rebuild:

  rename  node_keys=[project]          value=the new name
  hide    node_keys=[project]          the Project stays in the database, flagged props.hidden; views skip it
  merge   node_keys=[keep, fold]       every link of fold moves to keep (marked props.merged_from) and fold goes; a
                                        thread folded into a thread is the kept thread's facet in the registry, so
                                        the threads stage builds its records into the kept one. data.node: fold as
                                        it was, for undo
  unlink  node_keys=[b, a]             a pair rejection (graph/corrections.py): your 'drop' verdicts on the pair, and
                                        exact copies of the links it removed, for undo; or, with data.user_link, a
                                        link you or an agent added and you took out again (value=its type), holding
                                        the facts it took out, for undo
  link    node_keys=[src, dst]         value=the edge type: a fact (graph/facts.py). data.props are its edge's props,
                                        data.by who stated it ('user', the default, or 'agent:<name>'), data.nodes
                                        the new things it names (natural key -> {type, name, kind})

The edges with extractor 'user' or 'agent:<name>' are exactly what these facts say: one for each, made by whoever
stated it, and no other. A new thing a fact names (key 'added:...') exists while a fact defines it.

A correction stays keyed as it was recorded. What it names is resolved as the graph is now (graph/derived.py): a
Project you folded away is the one it went into, and an organization known by a key another organization has now is
that organization, with the backbone thread keyed by it (`rekeyed`), so a name you gave an organization's thread stays
when the organization takes another key.

`apply` is a pure function of these rows. It completes undos first (an undo marks its row `undone_at`; apply reverses
the correction and forgets the row), puts every Project back to its derived state (its props.original_name, neither
renamed nor hidden), and applies every correction again. A Project can be folded into another by your merge, or by a
rebuild that finds the two are one thing (graph/derived.py `merges`): a name you gave it then names the one it went
into (the latest name you gave any of them), unless you named that one yourself or it went in as a part (a class's
project), while a hide follows only your merges, so a rebuild never hides a Project because something you hid turned
out to be part of it. It runs as the pipeline's last step and, when no rebuild is running, right after each correction
(graph/corrections.py). It bumps nothing: whoever publishes bumps the version.
"""
import json
from dataclasses import dataclass, field
from typing import NamedTuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous.graph.derived import OTHERS, added_sql, follow

ADDED = "added:"  # the key of a new thing a fact named: 'added:<its name, normalized>' (graph/facts.py)


class Link(NamedTuple):
    """A fact's connection: its ends' natural keys, its edge type and props, and who stated it."""
    src: str
    dst: str
    type: str
    props: dict
    by: str = "user"


@dataclass
class Plan:
    renames: dict[str, str] = field(default_factory=dict)         # project key -> name
    hidden: set[str] = field(default_factory=set)
    merges: dict[str, str] = field(default_factory=dict)          # folded key -> surviving key
    links: list[Link] = field(default_factory=list)
    nodes: dict[str, dict] = field(default_factory=dict)          # a new thing's key -> {type, name, kind, by}


def by(row: dict) -> str:
    """Who stated the fact an override 'link' records: 'user', or 'agent:<name>'."""
    return (row.get("data") or {}).get("by") or "user"


def plan(rows: list[dict], moved: dict[str, str] | None = None) -> Plan:
    """Resolve active override rows into what to do. Pure, so it is testable without a database.
    Every key is first taken as what it is now (`moved`: graph/derived.py `rekeyed`). Later renames win; merge chains
    collapse (C into B into A -> C into A); an override aimed at a project that was folded away follows it to the
    survivor."""
    p = Plan()
    moved = moved or {}

    def survivor(k: str) -> str:
        while k in p.merges:
            k = p.merges[k]
        return k

    for r in sorted(rows, key=lambda r: r["id"]):
        keys = [follow(moved, k) for k in r["node_keys"]]
        if r["op"] == "rename" and r.get("value"):
            p.renames[keys[0]] = r["value"]
        elif r["op"] == "hide":
            p.hidden.add(keys[0])
        elif r["op"] == "merge" and len(keys) == 2:
            keep, fold = survivor(keys[0]), survivor(keys[1])
            if keep != fold:  # a merge that would close a cycle (or merge a project into itself) is a no-op
                p.merges[fold] = keep
                p.merges = {f: (keep if k == fold else k) for f, k in p.merges.items()}  # keep chains one deep
        elif r["op"] == "link" and len(keys) == 2 and r.get("value"):
            data = r.get("data") or {}
            p.links.append(Link(keys[0], keys[1], r["value"], data.get("props") or {}, by(r)))
            for key, new in sorted((data.get("nodes") or {}).items()):
                p.nodes.setdefault(key, {**new, "by": by(r)})  # as the oldest fact that names it says

    p.renames = {survivor(k): v for k, v in p.renames.items()}
    p.hidden = {survivor(k) for k in p.hidden}
    return p


def load(s: Session, undone: bool = False) -> list[dict]:
    """The active corrections, oldest first (with `undone`, also the undone ones waiting to be completed)."""
    return [dict(r) for r in s.execute(text(f"""
        SELECT id, op, node_keys, value, data, created_at, undone_at FROM overrides
        {'' if undone else 'WHERE undone_at IS NULL'} ORDER BY id""")).mappings()]


def add(s: Session, op: str, node_keys: list[str], value: str | None = None, data: dict | None = None,
        id_: int | None = None) -> int:
    """Record one correction and return its id: `id_` when given and free (a correction taken out and put back keeps
    the id it was undone by), else a new one."""
    params = {"op": op, "k": node_keys, "v": value, "d": json.dumps(data) if data is not None else None}
    if id_ is not None and s.execute(text("""
            INSERT INTO overrides (id, op, node_keys, value, data) VALUES (:i, :op, :k, :v, CAST(:d AS jsonb))
            ON CONFLICT (id) DO NOTHING RETURNING id"""), {**params, "i": id_}).scalar() is not None:
        return id_
    return s.execute(text("""
        INSERT INTO overrides (op, node_keys, value, data) VALUES (:op, :k, :v, CAST(:d AS jsonb)) RETURNING id
    """), params).scalar_one()


def _ids(s: Session, keys) -> dict[str, int]:
    rows = s.execute(text("SELECT type || ':' || key, id FROM nodes WHERE type || ':' || key = ANY(:k)"),
                     {"k": sorted(set(keys))}).all()
    return {k: i for k, i in rows}


def apply(s: Session) -> dict:
    """Complete every undo, then replay every correction. Idempotent."""
    from igneous.graph.derived import merges, rekeyed

    undone = [r for r in load(s, undone=True) if r["undone_at"] is not None]
    for r in undone:
        _reverse(s, r)
    if undone:
        s.execute(text("DELETE FROM overrides WHERE id = ANY(:ids)"), {"ids": [r["id"] for r in undone]})
    rows = load(s)  # with what the undos gave back (a link you added, then took out)
    p = plan(rows, rekeyed(s))
    _registry(s, p)
    folded = merges(s)
    named = given_names(rows, merges(s, parts=False))
    return {"undone": len(undone), "added": _nodes(s, p, folded), "merged": _merge(s, p, folded),
            "projects": _projects(s, p, named), "links": _links(s, p, folded)}


def _nodes(s: Session, p: Plan, folded: dict[str, str]) -> int:
    """The new things facts name, exactly: each exists while a fact defines it, under the name its oldest fact gave
    (a Project you renamed keeps yours, and your hide), and none that no fact defines any more (its facts undone or
    taken out). One you folded into another thing stays folded. Returns how many it wrote or deleted."""
    wanted = {k: d for k, d in p.nodes.items() if k not in folded}
    have = {r.natural: r for r in s.execute(text(f"""
        SELECT id, type || ':' || key AS natural, type, name, props FROM nodes WHERE key LIKE '{ADDED}%'"""))}
    stale = sorted(r.id for k, r in have.items() if k not in wanted)
    if stale:
        s.execute(text("DELETE FROM nodes WHERE id = ANY(:i)"), {"i": stale})
    written = len(stale)
    for natural, d in sorted(wanted.items()):
        type_, key = natural.split(":", 1)
        props = {"added_by": d["by"], "original_name": d["name"], **({"kind": d["kind"]} if d.get("kind") else {})}
        row = have.get(natural)
        if row is None:
            s.execute(text("INSERT INTO nodes (type, key, name, props) VALUES (:t, :k, :n, CAST(:p AS jsonb))"),
                      {"t": type_, "k": key, "n": d["name"], "p": json.dumps(props)})
            written += 1
            continue
        props |= {k: v for k, v in (row.props or {}).items() if k in OTHERS}
        name = row.name if row.type == "Project" else d["name"]  # a Project's name is _projects' to set
        if (name, props) != (row.name, row.props):
            s.execute(text("UPDATE nodes SET name = :n, props = CAST(:p AS jsonb) WHERE id = :i"),
                      {"i": row.id, "n": name, "p": json.dumps(props)})
            written += 1
    return written


def _registry(s: Session, p: Plan) -> None:
    """A thread you folded into a thread is the kept one's facet: the threads stage builds its records into the kept
    thread. A merge you undid gives the folded thread back its own life."""
    known = set(s.execute(text("SELECT key FROM thread_registry")).scalars())
    folds = {f.removeprefix("Project:"): k.removeprefix("Project:") for f, k in p.merges.items()
             if f.startswith("Project:") and k.startswith("Project:")}
    folds = {f: k for f, k in folds.items() if f in known and k in known}
    for fold, keep in sorted(folds.items()):
        s.execute(text("""
            UPDATE thread_registry SET status = 'merged', merged_into = :keep, merged_by = 'user', updated_at = now()
            WHERE key = :fold AND (status, merged_into, merged_by) IS DISTINCT FROM ('merged', :keep, 'user')
        """), {"fold": fold, "keep": keep})
    s.execute(text("""
        UPDATE thread_registry SET status = 'active', merged_into = NULL, merged_by = NULL, updated_at = now()
        WHERE merged_by = 'user' AND NOT (key = ANY(:folds))
    """), {"folds": sorted(folds)})


def _merge(s: Session, p: Plan, folded: dict[str, str]) -> int:
    """Fold every merged Project into the one it ends up in: all its links move there (both directions, any extractor,
    one copy per link), marked with where they came from, and its name joins the survivor's aliases."""
    ids = _ids(s, [*p.merges, *(follow(folded, k) for k in p.merges.values())])
    n = 0
    for fold, keep in sorted(p.merges.items()):
        a, b = ids.get(follow(folded, keep)), ids.get(fold)
        if a is None or b is None or a == b:
            continue
        fold_into(s, b, a, fold)
        n += 1
    return n


def fold_into(s: Session, fold: int, keep: int, fold_key: str, mark: bool = True) -> None:
    """Move every link of node `fold` to `keep` (a link `keep` already has stays as it is), add fold's names to
    keep's aliases, and delete fold. With `mark` (a merge you can undo), each moved link is marked
    props.merged_from {key: fold_key, end} unless an earlier merge already marked it."""
    params = {"f": fold, "k": keep, "fk": fold_key, "mark": mark}
    s.execute(text("DELETE FROM edges WHERE (src = :f AND dst = :k) OR (src = :k AND dst = :f)"), params)
    s.execute(text("""
        DELETE FROM edges e WHERE e.dst = :f AND EXISTS (
            SELECT 1 FROM edges x WHERE x.dst = :k AND x.src = e.src AND x.type = e.type AND x.extractor = e.extractor)
    """), params)
    s.execute(text("""
        DELETE FROM edges e WHERE e.src = :f AND EXISTS (
            SELECT 1 FROM edges x WHERE x.src = :k AND x.dst = e.dst AND x.type = e.type AND x.extractor = e.extractor)
    """), params)
    for end in ("dst", "src"):
        s.execute(text(f"""
            UPDATE edges SET {end} = :k, props = CASE WHEN NOT :mark OR props ? 'merged_from' THEN props
                ELSE props || jsonb_build_object('merged_from', jsonb_build_object('key', CAST(:fk AS text),
                                                                                    'end', '{end}')) END
            WHERE {end} = :f
        """), params)
    s.execute(text("""
        UPDATE nodes k SET props = k.props || jsonb_build_object('aliases', (
            SELECT COALESCE(jsonb_agg(DISTINCT a ORDER BY a), '[]'::jsonb) FROM (
                SELECT jsonb_array_elements_text(COALESCE(k.props->'aliases', '[]'::jsonb)) AS a
                UNION SELECT jsonb_array_elements_text(COALESCE(f.props->'aliases', '[]'::jsonb))
                UNION SELECT COALESCE(f.props->>'original_name', f.name)) names WHERE a <> k.name))
        FROM nodes f WHERE k.id = :k AND f.id = :f
    """), params)
    s.execute(text("DELETE FROM nodes WHERE id = :f"), params)


def _unmerge(s: Session, r: dict) -> None:
    """Undo a merge: the folded Project comes back as it was when you merged it (under the key it has now), with every
    link that moved from it (those marked merged_from); the next rebuild recomputes the rest."""
    from igneous.graph.derived import rekeyed

    recorded = r["node_keys"][1]
    fold_key = follow(rekeyed(s), recorded)
    snapshot = (r.get("data") or {}).get("node") or {}
    type_, key = fold_key.split(":", 1)
    s.execute(text("""
        INSERT INTO nodes (type, key, name, props) VALUES (:t, :k, :n, CAST(:p AS jsonb))
        ON CONFLICT (type, key) DO NOTHING
    """), {"t": type_, "k": key, "n": snapshot.get("name") or key,
           "p": json.dumps({k: v for k, v in (snapshot.get("props") or {}).items()
                            if k not in ("renamed", "hidden")})})
    fold = s.execute(text("SELECT id FROM nodes WHERE type = :t AND key = :k"), {"t": type_, "k": key}).scalar_one()
    for end in ("dst", "src"):
        s.execute(text(f"""
            UPDATE edges SET {end} = :f, props = props - 'merged_from'
            WHERE props->'merged_from'->>'key' = ANY(:fk) AND props->'merged_from'->>'end' = :end
        """), {"f": fold, "fk": sorted({recorded, fold_key}), "end": end})
    name = snapshot.get("props", {}).get("original_name") or snapshot.get("name")
    if name:
        s.execute(text("""
            UPDATE nodes SET props = props || jsonb_build_object('aliases', (
                SELECT COALESCE(jsonb_agg(a ORDER BY a), '[]'::jsonb)
                FROM jsonb_array_elements_text(props->'aliases') a WHERE a <> :n))
            WHERE type || ':' || key = ANY(:keys) AND props ? 'aliases'
        """), {"n": name, "keys": [r["node_keys"][0]]})


def _reverse(s: Session, r: dict) -> None:
    """Undo one correction on the graph as it is now. (A fact needs nothing here: with its row gone, its link goes
    too, `_links`, and so does a new thing only it named, `_nodes`.)"""
    from igneous.graph import corrections

    data = r.get("data") or {}
    if r["op"] == "unlink" and data.get("user_link"):
        for link in data.get("links", []):  # the facts it took out come back, each under its own id
            add(s, link["op"], link["node_keys"], link["value"], link["data"], link.get("id"))
    elif r["op"] == "unlink":
        corrections.restore(s, r)
    elif r["op"] == "merge" and len(r["node_keys"]) == 2:
        _unmerge(s, r)


def given_names(rows: list[dict], folded: dict[str, str]) -> dict[str, dict]:
    """Project key -> the rename of yours (its override row) that names it: the latest you gave the Project itself, else
    the latest you gave a Project folded into it (a merge of yours, or a rebuild that found the two are one thing:
    `derived.merges` without parts, since a class's project is not the class). A hide follows only your own merges
    (`plan`): a Project a rebuild folds into another never hides it."""
    own: dict[str, dict] = {}
    inherited: dict[str, dict] = {}
    for r in sorted(rows, key=lambda r: r["id"]):
        if r["op"] == "rename" and r.get("value"):
            key = r["node_keys"][0]
            end = follow(folded, key)
            (own if end == key else inherited)[end] = r
    return {**inherited, **own}


def _projects(s: Session, p: Plan, names: dict[str, dict]) -> int:
    """Every Project back to its derived name, neither renamed nor hidden; then the names you gave (`given_names`) and
    your hides. A Project the backbone stage found to be the same as an organization's thread (props.same_as_org) is
    hidden too. Only rows that change are written."""
    renames = {k: r["value"] for k, r in names.items()}
    changed = []
    for nid, natural, name, props in s.execute(text(
            "SELECT id, type || ':' || key, name, props FROM nodes WHERE type = 'Project' ORDER BY id")):
        props = props or {}
        target = {k: v for k, v in props.items() if k not in ("renamed", "hidden")}
        new_name = props.get("original_name") or name
        if natural in renames:
            new_name, target["renamed"] = renames[natural], True
        if natural in p.hidden or props.get("same_as_org"):
            target["hidden"] = True
        if (new_name, target) != (name, props):
            changed.append({"i": nid, "n": new_name, "p": json.dumps(target)})
    if changed:
        s.execute(text("UPDATE nodes SET name = :n, props = CAST(:p AS jsonb) WHERE id = :i"), changed)
    return len(changed)


def stated_parents(s: Session) -> list[tuple[str, str]]:
    """The Projects you put under Projects, as natural keys, for the threads stage to build on (an agent's facts shape
    no stage: `_links` writes them last)."""
    return sorted({(x.src, x.dst) for x in plan(load(s)).links
                   if x.type == "PART_OF" and x.by == "user" and x.src.startswith("Project:")
                   and x.dst.startswith("Project:")})


def _links(s: Session, p: Plan, folded: dict[str, str]) -> int:
    """The connections facts state, exactly: an edge for each, made by whoever stated it (extractor 'user' or
    'agent:<name>'), on whatever each end is now (a Project you folded away: the one it went into; an organization
    known by another key now: that one), and none that no fact backs (one taken out, a 'same person' you took back).
    Identity clusters are rebuilt when a 'same person' link comes or goes."""
    ids = _ids(s, [follow(folded, k) for x in p.links for k in (x.src, x.dst)])
    wanted: dict[tuple[int, int, str, str], dict] = {}
    for x in p.links:
        a, b = ids.get(follow(folded, x.src)), ids.get(follow(folded, x.dst))
        if a is not None and b is not None and a != b:
            ends = tuple(sorted((a, b))) if x.type == "SAME_AS" else (a, b)
            wanted[(*ends, x.type, x.by)] = x.props
    stale = [r for r in s.execute(text(f"""
        SELECT id, src, dst, type, extractor FROM edges WHERE {added_sql('extractor')} ORDER BY id"""))
             if (r.src, r.dst, r.type, r.extractor) not in wanted]
    if stale:
        s.execute(text("DELETE FROM edges WHERE id = ANY(:i)"), {"i": [r.id for r in stale]})
    written, same_as = len(stale), any(r.type == "SAME_AS" for r in stale)
    for (a, b, type_, who), props in sorted(wanted.items()):
        new = s.execute(text("""
            INSERT INTO edges (src, dst, type, props, extractor, extractor_version, confidence)
            VALUES (:a, :b, :t, CAST(:p AS jsonb), :x, '1', 1.0)
            ON CONFLICT (src, dst, type, extractor) DO UPDATE SET props = EXCLUDED.props
                WHERE edges.props IS DISTINCT FROM EXCLUDED.props
            RETURNING (xmax = 0) AS inserted
        """), {"a": a, "b": b, "t": type_, "x": who, "p": json.dumps(props or {"why": "you added this"})}).scalar()
        if new is not None:
            written += 1
            same_as |= bool(new) and type_ == "SAME_AS"
    if same_as:
        from igneous.graph.resolve import refresh_canonical
        refresh_canonical(s)
    return written
