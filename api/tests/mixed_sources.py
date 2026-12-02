"""A graph that mixes an opted-in source (gmail) with one that never is (imessage, whose records and the person
only they name carry the PRIVATE markers), for the tests of the rule every outbound path follows: hosted model
prompts (test_model_policy.py) and MCP tool results (test_mcp_policy.py)."""
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from igneous.db import SessionLocal
from igneous.providers import ChatResult

PRIVATE = ("PRIVATEMARKER", "Pat Private", "+15550001111")
T0 = datetime(2025, 1, 15, tzinfo=UTC)
TABLES = ("chunks", "edge_evidence", "canonical", "edges", "nodes", "source_items", "llm_cache", "research")


def _minimal(schema: dict):
    """The smallest answer that fits a JSON schema (first enum value or alternative, empty strings and lists,
    zeros)."""
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        return None if {"type": "null"} in schema["anyOf"] else _minimal(schema["anyOf"][0])
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = kind[0]
    if kind == "object":
        return {k: _minimal(v) for k, v in schema.get("properties", {}).items()}
    return {"array": [], "boolean": False, "number": 0, "integer": 0}.get(kind, "")


class Recorder:
    def __init__(self):
        self.prompts: list[str] = []

    def __call__(self, messages, schema=None, **_options):
        self.prompts.append("\n".join(str(m["content"]) for m in messages))
        return ChatResult(json.dumps(_minimal(schema or {})), {"input_tokens": 0, "output_tokens": 0})

    def leaked(self) -> list[str]:
        return [marker for p in self.prompts for marker in PRIVATE if marker in p]


def _wipe(s):
    s.execute(text(f"TRUNCATE edge_verdicts, edges_dropped, thread_registry, overrides, "
                   f"{', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    s.commit()


def _node(s, type_, key, name, props=None, item=None) -> int:
    return s.execute(text("""
        INSERT INTO nodes (type, key, name, props, source_item_id) VALUES (:t, :k, :n, CAST(:p AS jsonb), :i)
        RETURNING id"""), {"t": type_, "k": key, "n": name, "p": json.dumps(props or {}), "i": item}).scalar_one()


def _edge(s, src, dst, type_, extractor="spine", item=None) -> int:
    return s.execute(text("""
        INSERT INTO edges (src, dst, type, extractor, extractor_version, source_item_id)
        VALUES (:a, :b, :t, :x, '1', :i) RETURNING id"""),
        {"a": src, "b": dst, "t": type_, "x": extractor, "i": item}).scalar_one()


def _named(s, node, item, name) -> None:
    """Record that `item` gives `node` the name `name`, as the spine does for every person a record names (a mail
    header's display name, a chat's handle)."""
    s.execute(text("""INSERT INTO spine_node_support (node_id, source_item_id, name, rank) VALUES (:n, :i, :name, 3)
                      ON CONFLICT DO NOTHING"""), {"n": node, "i": item, "name": name})


def _item(s, source, external_id, title, body, when) -> int:
    return s.execute(text("""
        INSERT INTO source_items (source, external_id, content_hash, title, body_text, occurred_at)
        VALUES (:s, :e, :e, :t, :b, :w) RETURNING id"""),
        {"s": source, "e": external_id, "t": title, "b": body, "w": when}).scalar_one()


def build() -> dict:
    """Two threads (Atlas, Atlas platform) with mail from Sam (gmail) and texts from Pat (imessage), over 8 months."""
    with SessionLocal() as s:
        _wipe(s)
        g: dict = {"items": {}}
        g["me"] = _node(s, "Person", "me", "Me Myself", {"self": True})  # the owner, as spine and self create it
        g["sam"] = _node(s, "Person", "email:sam@shared.test", "Sam Shared")
        g["sam2"] = _node(s, "Person", "email:sam.shared@other.test", "Sam Shared")
        g["pat"] = _node(s, "Person", "phone:+15550001111", "Pat Private")
        span = {"start": T0.isoformat(), "end": (T0 + timedelta(days=240)).isoformat()}
        g["atlas"] = _node(s, "Project", "thread:atlas", "Atlas", {"derived": "threads", "kind": "project", **span})
        g["platform"] = _node(s, "Project", "thread:atlas-platform", "Atlas platform",
                              {"derived": "threads", "kind": "project", **span})
        g["pat_only"] = _node(s, "Project", "thread:pat-only", "Pat trip",
                              {"derived": "threads", "kind": "trip", **span})
        for i in range(8):
            when = T0 + timedelta(days=30 * i)
            thread = g["atlas"] if i < 4 else g["platform"]
            gid = _item(s, "gmail", f"g{i}", f"Robotics Lab: Atlas update {i}",
                        f"Atlas status from the Robotics Lab, week {i}. Next steps for the demo.", when)
            gm = _node(s, "Message", f"gmail:g{i}", f"Robotics Lab: Atlas update {i}", item=gid)
            _edge(s, g["sam"], gm, "SENT", item=gid)
            _edge(s, gm, g["me"], "RECEIVED", item=gid)
            _named(s, g["sam"], gid, "Sam Shared")
            _named(s, g["me"], gid, "Me Myself")
            _edge(s, gm, thread, "PART_OF", "threads", item=gid)
            iid = _item(s, "imessage", f"i{i}", "Chat with Pat Private",
                        f"PRIVATEMARKER Robotics Lab and Atlas plans with Pat Private, day {i}", when)
            im = _node(s, "Message", f"imessage:i{i}", "Chat with Pat Private", item=iid)
            _edge(s, g["pat"], im, "SENT", item=iid)
            _edge(s, im, g["me"], "RECEIVED", item=iid)
            _named(s, g["pat"], iid, "Pat Private")
            _edge(s, im, thread, "PART_OF", "threads", item=iid)
            _edge(s, im, g["pat_only"], "PART_OF", "threads", item=iid)
            s.execute(text("INSERT INTO chunks (source_item_id, node_id, ord, text, meta) VALUES "
                           "(:i, :n, 0, :t, '{}'), (:j, :m, 0, :u, '{}')"),
                      {"i": gid, "n": gm, "t": f"Atlas status {i}", "j": iid, "m": im, "u": f"PRIVATEMARKER {i}"})
            _edge(s, gm, g["sam"], "MENTIONS", "llm")
            _edge(s, im, g["pat"], "MENTIONS", "llm")
            g["items"][f"g{i}"], g["items"][f"i{i}"] = gm, im
        s2 = _item(s, "gmail", "g-other", "Hello from my other address", "Same Sam, other address.", T0)
        m2 = _node(s, "Message", "gmail:g-other", "Hello from my other address", item=s2)
        _edge(s, g["sam2"], m2, "SENT", item=s2)
        _edge(s, m2, g["me"], "RECEIVED", item=s2)
        _named(s, g["sam2"], s2, "Sam Shared")
        for person in ("sam", "pat"):
            _edge(s, g[person], g["atlas"], "INVOLVED_IN", "threads")
            _edge(s, g[person], g["platform"], "INVOLVED_IN", "threads")
        _edge(s, g["pat"], g["pat_only"], "INVOLVED_IN", "threads")
        _edge(s, g["sam"], g["sam2"], "SAME_AS", "er")
        _edge(s, g["sam"], g["pat"], "SAME_AS", "er")
        # Resumes: a local file (never opted in here) and a Drive document.
        resume = "Experience\n" + "Robotics Lab research assistant, 2024-2025. " * 12
        _item(s, "fs", "home/resume.pdf", "resume.pdf", "PRIVATEMARKER " + resume, T0)
        _item(s, "drive", "drive/resume", "Resume 2026", resume, T0)
        s.commit()
        # Corrections the user made: one about Pat (who appears only in texts), one about Sam.
        for who, reason in (("phone:+15550001111", "Pat Private was never on it"), ("email:sam@shared.test", "yes")):
            s.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, reason, source)
                              VALUES (:a, 'Project:thread:atlas', 'INVOLVED_IN', 'threads', 'user', 'drop', :r, 'user')"""),
                      {"a": f"Person:{who}", "r": reason})
        s.commit()
    return g


def talk(g: dict) -> dict:
    """Make Sam and Pat one person with conversations to cluster (person topics, #154): Pat's number folded into Sam,
    each record a vector (what its source's records share, plus its topic: Atlas, Atlas platform), and three texts
    about something else (dinner) that only the texts hold. Returns `g` with the texts' Message ids as g["dinner"]."""
    from igneous.config import settings
    from igneous.graph import dirty

    def vector(source: str, topic: int) -> str:
        v = [0.0] * 384
        v[100 if source == "gmail" else 101], v[topic] = 0.6, 0.8
        return str(v)

    with SessionLocal() as s:
        s.execute(text("INSERT INTO canonical VALUES (:s, :s), (:p, :s)"), {"s": g["sam"], "p": g["pat"]})
        for i in range(8):
            for ref, source in ((f"g{i}", "gmail"), (f"i{i}", "imessage")):
                s.execute(text("""UPDATE chunks SET embedding = CAST(:v AS vector), embedding_model = :m
                                  WHERE node_id = :n"""),
                          {"v": vector(source, 0 if i < 4 else 1), "m": settings.embedding_model, "n": g["items"][ref]})
        g["dinner"] = []
        for k in range(3):
            body = f"PRIVATEMARKER dinner plans with Pat Private, night {k}"
            iid = _item(s, "imessage", f"dinner{k}", "Chat with Pat Private", body, T0 + timedelta(days=200 + k))
            m = _node(s, "Message", f"imessage:dinner{k}", "Chat with Pat Private", item=iid)
            _edge(s, g["pat"], m, "SENT", item=iid)
            _edge(s, m, g["me"], "RECEIVED", item=iid)
            s.execute(text("""INSERT INTO chunks (source_item_id, node_id, ord, text, meta, embedding, embedding_model)
                              VALUES (:i, :n, 0, :t, '{}', CAST(:v AS vector), :m)"""),
                      {"i": iid, "n": m, "t": body, "v": vector("imessage", 2), "m": settings.embedding_model})
            g["dinner"].append(m)
        s.commit()
    dirty.forget()  # readers cached at this graph version read the graph before this
    return g


def wipe() -> None:
    with SessionLocal() as s:
        _wipe(s)




def chat_only_name(s, folder) -> int:
    """Ella Novak, named only by a Google Chat space she belongs to and never writes in, and reached by one opted-in
    message by her address alone, each imported as its source imports it and built by the spine. Returns her node."""
    import zipfile

    from igneous.connectors import takeout
    from igneous.connectors.base import SourceItem, run_sync
    from igneous.graph import spine

    me = {"name": "Mo Self", "email": "mo@x.test", "user_type": "Human"}
    sam = {"name": "Sam Shared", "email": "sam@x.test", "user_type": "Human"}
    ella = {"name": "Ella Novak", "email": "ella@x.test", "user_type": "Human"}
    space = "Takeout/Google Chat/Groups/Space AAAAread"
    export = folder / "takeout-20250201T000000Z-001.zip"
    with zipfile.ZipFile(export, "w") as zf:
        zf.writestr(f"{space}/group_info.json", json.dumps({"name": "Reading group", "members": [me, sam, ella]}))
        zf.writestr(f"{space}/messages.json", json.dumps({"messages": [
            {"creator": sam, "created_date": "Wednesday, January 15, 2025 at 7:00:00 PM UTC",
             "text": "Chapter four next week.", "topic_id": "t", "message_id": "r1"}]}))
        zf.writestr("Takeout/Google Chat/Users/User 1/user_info.json", json.dumps({"user": me}))
    takeout.run_import(s, [export])

    class Mail:
        name = "mixed-mail"

        def sync(self, cursor):
            yield SourceItem(source="gmail", external_id="ella-1", title="Notes", body_text="Notes from today.",
                             occurred_at=T0 + timedelta(days=1),
                             raw_meta={"from": [{"email": "mo@x.test", "name": ""}],
                                       "to": [{"email": "ella@x.test", "name": ""}], "fingerprint": "fp-ella-1",
                                       "gmail_thread_id": "t-ella", "labels": ["SENT"]})

    run_sync(s, Mail())
    spine.run(s)
    return s.execute(text("SELECT id FROM nodes WHERE type = 'Person' AND key = 'ella@x.test'")).scalar_one()


def every_call(g: dict) -> list[tuple[str, dict]]:
    """Each MCP read tool on each node and record of the graph it takes, and on the pairs that cross the two sources:
    what an MCP client, or the research agent, could ask."""
    with SessionLocal() as s:
        nodes = s.execute(text("SELECT id FROM nodes ORDER BY id")).scalars().all()
        items = s.execute(text("SELECT id FROM source_items ORDER BY id")).scalars().all()
    people = [g["me"], g["sam"], g["sam2"], g["pat"]]
    calls = [("me", {})]
    calls += [("find", {"name": q}) for q in ("Pat", "Private", "Sam", "Atlas", "Robotics", "Chat")]
    calls += [("search", {"query": q}) for q in ("PRIVATEMARKER", "Atlas plans", "Pat Private", "texts from Pat")]
    calls += [("search", {"query": "Atlas", "person_node_id": p}) for p in people]
    calls += [("correspondents", {"person_node_id": p}) for p in people]
    calls += [("topics", {"person_node_id": p}) for p in people]
    calls += [("read_item", {"item_id": i}) for i in items]
    for n in nodes:
        calls += [("open_node", {"node_id": n}), ("timeline", {"node_id": n}), ("sources", {"node_id": n}),
                  ("commitments", {"node_id": n, "status": "all"})]
    pairs = [(g["me"], g["pat"]), (g["sam"], g["pat"]), (g["atlas"], g["pat"]), (g["pat"], g["pat_only"]),
             (g["me"], g["sam"]), (g["atlas"], g["platform"]), (g["items"]["i0"], g["items"]["g0"])]
    calls += [("why_connected", {"a": a, "b": b}) for a, b in pairs]
    calls += [("timeline", {"node_id": a, "other_node_id": b}) for a, b in pairs]
    return calls
