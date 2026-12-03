"""The LightRAG export carries the graph's facts between people, organizations and projects, each citing a record a
model may read, and LightRAG's own loader and retrieval take it as it is."""
import asyncio
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from sqlalchemy import text

from igneous import llm, providers
from igneous.interop.lightrag import export, write


@pytest.fixture
def s(db, monkeypatch):
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    monkeypatch.setattr(llm.settings, "local_sources_model_enabled", False)

    def forbidden(*_a, **_kw):
        raise AssertionError("export must not call a model")

    monkeypatch.setattr(llm, "chat", forbidden)
    monkeypatch.setattr(providers, "chat", forbidden)
    return db


def node(s, kind, name, *, key=None, props=None, item=None):
    return s.execute(text("""
        INSERT INTO nodes (type,key,name,props,source_item_id) VALUES (:t,:k,:n,CAST(:p AS jsonb),:i) RETURNING id
    """), {"t": kind, "k": key or name, "n": name, "p": json.dumps(props or {}), "i": item}).scalar_one()


def record(s, body, *, source="gmail", external="record", chunks=None, year=2025, title=None, item_class=None):
    """A record, the Message node it is, and its chunks (the body as one, unless `chunks` says otherwise)."""
    sid = s.execute(text("""
        INSERT INTO source_items (source,external_id,content_hash,title,body_text,occurred_at,item_class)
        VALUES (:s,:e,:e,:t,:b,:at,:c) RETURNING id
    """), {"s": source, "e": external, "t": title or external, "b": body, "at": datetime(year, 1, 1, tzinfo=UTC),
           "c": item_class}).scalar_one()
    mid = node(s, "Message", external, key=f"{source}:{external}", item=sid)
    for i, content in enumerate([body] if chunks is None else chunks):
        s.execute(text("INSERT INTO chunks (source_item_id,node_id,ord,text) VALUES (:s,:n,:i,:c)"),
                  {"s": sid, "n": mid, "i": i, "c": content})
    return sid, mid


def edge(s, a, b, kind, *, item=None, evidence=(), props=None, span=None, extractor="fixture", spine=()):
    eid = s.execute(text("""
        INSERT INTO edges (src,dst,type,extractor,source_item_id,props,span_start,span_end)
        VALUES (:a,:b,:t,:x,:i,CAST(:p AS jsonb),:start,:end) RETURNING id
    """), {"a": a, "b": b, "t": kind, "x": extractor, "i": item, "p": json.dumps(props or {}),
           "start": span[0] if span else None, "end": span[1] if span else None}).scalar_one()
    for sid in evidence:
        s.execute(text("INSERT INTO edge_evidence (edge_id,source_item_id,kind,detail) VALUES (:e,:s,'fixture','{}')"),
                  {"e": eid, "s": sid})
    for sid in spine:
        s.execute(text("INSERT INTO spine_edge_support (edge_id,source_item_id) VALUES (:e,:s)"), {"e": eid, "s": sid})
    return eid


def derived_graph(s):
    sid, message = record(s, "Sam Lee worked on Widget Tracker at Example University. "
                          "Pat Example introduced Sam Lee to Alex Example. We decided to release Friday; Sam will ship it.")
    sam = node(s, "Person", "Sam Lee")
    pat = node(s, "Person", "Pat Example")
    alex = node(s, "Person", "Alex Example")
    project = node(s, "Project", "Widget Tracker")
    org = node(s, "Organization", "Example University")
    group = node(s, "Thread", "Widget group")
    promise = node(s, "Commitment", "Ship Widget Tracker", item=sid)  # a claim's node keeps the record it came from
    decision = node(s, "Decision", "Release Friday", item=sid)
    edge(s, pat, message, "SENT", item=sid, extractor="spine")
    edge(s, sam, project, "INVOLVED_IN", evidence=[sid])
    edge(s, group, project, "PART_OF", item=sid)  # a group conversation and a record in the project are evidence
    edge(s, message, project, "PART_OF", item=sid)
    edge(s, project, org, "PART_OF", evidence=[sid])
    edge(s, sam, org, "WORKED_AT", item=sid)
    edge(s, sam, alex, "INTRODUCED", item=sid, props={"introducer": pat})
    edge(s, message, promise, "HAS_COMMITMENT", item=sid)
    edge(s, message, decision, "HAS_DECISION", item=sid)
    return sid, sam, project, org


def assert_contract(kg):
    refs = {c["source_id"] for c in kg["chunks"]}
    names = {e["entity_name"] for e in kg["entities"]}
    assert len(refs) == len(kg["chunks"]) and len(names) == len(kg["entities"])
    assert all(e["source_id"] in refs for e in kg["entities"])
    assert all(r["source_id"] in refs and r["src_id"] in names and r["tgt_id"] in names
               and r["src_id"] != r["tgt_id"] for r in kg["relationships"])
    pairs = [tuple(sorted((r["src_id"], r["tgt_id"]))) for r in kg["relationships"]]
    assert len(set(pairs)) == len(pairs)


def said(kg) -> str:
    return " ".join(r["description"] for r in kg["relationships"])


def test_exports_projects_hierarchy_and_history_with_evidence(s, tmp_path):
    sid, *_ = derived_graph(s)
    before = s.execute(text("SELECT count(*) FROM chunks")).scalar()
    kg = export(s)
    assert_contract(kg)
    assert {e["entity_type"] for e in kg["entities"]} == {"person", "project", "organization", "commitment", "decision"}
    assert len(kg["relationships"]) == 6
    for fact in ("Sam Lee took part in Widget Tracker.", "Widget Tracker is part of Example University.",
                 "Sam Lee worked at Example University.", "Sam Lee was introduced to Alex Example by Pat Example.",
                 "Pat Example wrote of the commitment Ship Widget Tracker.",
                 "Pat Example wrote of the decision Release Friday."):
        assert fact in said(kg)
    # Records are evidence: neither the message nor the group conversation is an entity.
    assert "Widget group" not in json.dumps(kg) and not any(e["entity_name"] == "record" for e in kg["entities"])
    assert {c["file_path"] for c in kg["chunks"]} == {f"gmail:{sid}"}
    assert "email archive" not in json.dumps(kg) and "email(s)" not in json.dumps(kg)
    assert export(s) == kg  # deterministic ordering, no cache writes
    out = tmp_path / "kg.json"
    assert write(s, out) == {k: len(v) for k, v in kg.items()}
    assert json.loads(out.read_text()) == kg
    assert s.execute(text("SELECT count(*) FROM chunks")).scalar() == before


def test_private_hidden_dropped_and_unsupported_links_are_not_exported(s):
    from igneous.graph import verify

    sid, sam, project, org = derived_graph(s)
    private, _ = record(s, "PRIVATEMARKER body", source="imessage", external="private")
    secret = node(s, "Project", "PRIVATEMARKER project")
    hidden = node(s, "Project", "Hidden project", props={"hidden": True})
    dropped = node(s, "Project", "Dropped project")
    archived = node(s, "Project", "Archived project")
    unsupported = node(s, "Project", "Unsupported project")
    bot = node(s, "Person", "Weekly Digest", props={"kind": "service"})
    edge(s, sam, secret, "INVOLVED_IN", item=private)
    edge(s, sam, hidden, "INVOLVED_IN", item=sid)
    edge(s, sam, dropped, "INVOLVED_IN", item=sid, props={"verdict": "drop"})
    edge(s, sam, archived, "INVOLVED_IN", item=sid, extractor="threads")
    edge(s, bot, project, "INVOLVED_IN", item=sid)
    edge(s, sam, unsupported, "INVOLVED_IN")
    # The verifier drops a link by moving it out of `edges`.
    s.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, source)
                      VALUES ('Person:Sam Lee', 'Project:Archived project', 'INVOLVED_IN', 'threads', 'x', 'drop',
                              'model')"""))
    verify.apply_verdicts(s)
    # More evidence, and free-text props, must not leak content from another source.
    edge(s, project, org, "RELATED_TO", item=private, props={"reason": "PRIVATEMARKER reason"})
    mixed = node(s, "Project", "Mixed project")
    edge(s, sam, mixed, "INVOLVED_IN", item=private, evidence=[sid], props={"reason": "PRIVATEMARKER reason"})
    blob = json.dumps(export(s))
    for marker in ("PRIVATEMARKER", "Hidden project", "Dropped project", "Archived project", "Unsupported project",
                   "Weekly Digest", "imessage"):
        assert marker not in blob
    assert "Sam Lee took part in Mixed project" in blob


def test_a_pair_you_rejected_is_left_out_whatever_links_it(s):
    sid, _ = record(s, "Sam Lee is on the Acme Corp team.")
    sam, acme = node(s, "Person", "Sam Lee"), node(s, "Organization", "Acme Corp")
    edge(s, sam, acme, "WORKED_AT", item=sid, extractor="organizations")
    edge(s, sam, acme, "MEMBER_OF", item=sid, extractor="linkedin", spine=[sid])
    assert "Sam Lee is a member of Acme Corp" in said(export(s))
    s.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, source)
                      VALUES ('Person:Sam Lee', 'Organization:Acme Corp', 'WORKED_AT', 'organizations', 'user', 'drop',
                              'user')"""))
    assert export(s)["relationships"] == []


def test_introducer_name_must_itself_be_visible_in_opted_in_records(s):
    sid, _ = record(s, "Sam Lee, meet Other Person.", external="intro")
    sam, other = node(s, "Person", "Sam Lee"), node(s, "Person", "Other Person")
    private, _ = record(s, "PRIVATEMARKER", source="imessage", external="private")
    hidden_intro = node(s, "Person", "PRIVATEMARKER introducer", item=private)
    edge(s, sam, other, "INTRODUCED", item=sid, props={"introducer": hidden_intro})
    kg = export(s)
    assert "PRIVATEMARKER" not in json.dumps(kg)
    assert said(kg) == "Sam Lee was introduced to Other Person."


def test_an_introducer_is_named_as_their_identity_head(s):
    sid, _ = record(s, "Pat Example here: Sam Lee, meet Alex Example.", external="intro")
    sam, alex = node(s, "Person", "Sam Lee"), node(s, "Person", "Alex Example")
    head, alias = node(s, "Person", "Pat Example"), node(s, "Person", "pat", key="pat@other.test")
    s.execute(text("INSERT INTO canonical VALUES (:h, :h), (:a, :h)"), {"h": head, "a": alias})
    edge(s, head, sam, "SENT", item=sid, extractor="spine")
    edge(s, sam, alex, "INTRODUCED", item=sid, props={"introducer": alias})
    assert said(export(s)) == "Sam Lee was introduced to Alex Example by Pat Example."


def test_limit_uses_newest_eligible_records_and_rejects_invalid_limits(s):
    a = node(s, "Person", "Sam Lee")
    items = {}
    for year, source in ((2024, "gmail"), (2025, "gmail"), (2026, "imessage")):
        b = node(s, "Project", f"Widget Tracker {year}")
        items[year], _ = record(s, f"Sam Lee's plans for Widget Tracker {year}", external=str(year), source=source,
                                year=year)
        edge(s, a, b, "INVOLVED_IN", item=items[year])
    kg = export(s, limit=1)
    assert [c["file_path"] for c in kg["chunks"]] == [f"gmail:{items[2025]}"]
    assert said(kg) == "Sam Lee took part in Widget Tracker 2025."
    for invalid in (0, -1):
        with pytest.raises(ValueError, match="at least 1"):
            export(s, invalid)


def test_unindexed_profile_evidence_gets_read_only_export_chunks(s, monkeypatch):
    """A link the spine read from a record search doesn't index (a LinkedIn connection) cites that record, chunked for
    the export alone."""
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail,linkedin")
    mail, _ = record(s, "Sam Lee is on the Acme Corp team.")
    profile = s.execute(text("""INSERT INTO source_items (source,external_id,content_hash,title,body_text)
                                VALUES ('linkedin','connection/sam-lee-7f','v1','Your LinkedIn',
                                        'Sam Lee: Engineer at Acme Corp') RETURNING id""")).scalar_one()
    a, b = node(s, "Person", "Sam Lee", item=mail), node(s, "Organization", "Acme Corp")
    edge(s, a, b, "MEMBER_OF", extractor="linkedin", spine=[profile])  # cited by what the spine read it from
    before = s.execute(text("SELECT count(*) FROM chunks")).scalar()
    kg = export(s)
    assert_contract(kg)
    assert [(c["file_path"], c["content"]) for c in kg["chunks"]] == [
        (f"linkedin:{profile}", "Your LinkedIn\nSam Lee: Engineer at Acme Corp")]  # as search would chunk it
    assert "sam-lee-7f" not in json.dumps(kg)  # a record's external id (a handle here) never leaves
    assert said(kg) == "Sam Lee is a member of Acme Corp."
    assert s.execute(text("SELECT count(*) FROM chunks")).scalar() == before


def test_span_uses_the_matching_chunk_instead_of_the_first(s):
    quote = "Sam will ship on Friday."
    body = "Sam Lee here.\n\n" + quote
    sid, message = record(s, body, chunks=["Sam Lee here.", quote])
    sam = node(s, "Person", "Sam Lee")
    promise = node(s, "Commitment", "Ship Friday", item=sid)
    edge(s, sam, message, "SENT", item=sid, extractor="spine")
    edge(s, message, promise, "HAS_COMMITMENT", item=sid, span=(body.index(quote), len(body)))
    kg = export(s)
    assert len(kg["chunks"]) == 1 and kg["chunks"][0]["content"] == quote
    assert kg["chunks"][0]["chunk_order_index"] == 1


def test_profile_citation_prefers_the_chunk_naming_the_employer(s):
    sid, _ = record(s, "Sam Lee's resume\n\nEngineer at Acme Corp", chunks=["Sam Lee's resume", "Engineer at Acme Corp"])
    a, b = node(s, "Person", "Sam Lee"), node(s, "Organization", "Acme Corp")
    edge(s, a, b, "WORKED_AT", item=sid)
    kg = export(s)
    assert kg["chunks"][0]["content"] == "Engineer at Acme Corp"


def test_a_stated_link_says_the_fact_and_cites_its_record_first(s):
    """Your LinkedIn says you studied there; your mail only that you were there. The fact reads as your profile states
    it and cites the profile, though the mail is newer; both records count."""
    profile, _ = record(s, "Mira Castellanos: BS, Computer Science, Example University", external="profile", year=2024)
    mail, _ = record(s, "Mira Castellanos at Example University: see you in class.", external="mail", year=2026)
    me = node(s, "Person", "Mira Castellanos", key="me", props={"self": True})
    org = node(s, "Organization", "Example University")
    edge(s, me, org, "WORKED_AT", item=profile, extractor="profile",
         props={"roles": [{"title": "BS, Computer Science", "school": True}]})
    edge(s, me, org, "WORKED_AT", item=mail, extractor="organizations", props={"school": True})
    kg = export(s)
    assert said(kg) == "Mira Castellanos studied at Example University (2 records)."
    assert [c["file_path"] for c in kg["chunks"]] == [f"gmail:{profile}"]


def test_empty_opt_in_and_local_source_switch(s, monkeypatch):
    derived_graph(s)
    monkeypatch.setattr(llm.settings, "llm_sources", "")
    assert export(s) == {"chunks": [], "entities": [], "relationships": []}
    monkeypatch.setattr(llm.settings, "llm_sources", "fs")
    sid, _ = record(s, "Sam Lee built Local Project", source="fs", external="resume.md")
    a, b = node(s, "Person", "Sam Lee", key="sam"), node(s, "Project", "Local Project")
    edge(s, a, b, "INVOLVED_IN", item=sid)
    assert not export(s)["chunks"]
    monkeypatch.setattr(llm.settings, "local_sources_model_enabled", True)
    assert export(s)["chunks"][0]["file_path"] == f"fs:{sid}"


def test_aliases_fold_but_same_named_project_and_org_stay_distinct(s):
    sid, _ = record(s, "Sam Lee worked at the Lab and built its Lab project.")
    head = node(s, "Person", "Sam Lee", item=sid)
    alias = node(s, "Person", "samlee", key="github:samlee")
    s.execute(text("INSERT INTO canonical VALUES (:h, :h), (:a, :h)"), {"a": alias, "h": head})
    project = node(s, "Project", "Lab")
    org = node(s, "Organization", "Lab")
    edge(s, alias, project, "INVOLVED_IN", item=sid)
    edge(s, project, org, "PART_OF", item=sid)
    kg = export(s)
    assert_contract(kg)
    assert len(kg["entities"]) == 3
    assert sum(e["entity_name"] == "Sam Lee" for e in kg["entities"]) == 1
    assert {e["entity_name"] for e in kg["entities"] if e["entity_name"].startswith("Lab")} == {
        "Lab (project)", "Lab (organization)"}


def test_namesakes_are_told_apart_by_where_they_work(s, monkeypatch):
    """Two people named Alex Chen read as the MCP server's `find` tells them apart: by the organization each works at,
    under the name a prompt may use, or else the kind of identity they are; never by a domain read from an address."""
    sid, _ = record(s, "Alex Chen of Northwind Robotics and Alex Chen from class both work on Heron; Alex Chen too.")
    heron = node(s, "Project", "Heron")
    northwind = node(s, "Organization", "Northwind Robotics")
    at_work = node(s, "Person", "Alex Chen", key="alex@northwind.example.com")
    at_school = node(s, "Person", "Alex Chen", key="achen7@lakeshore.example.edu")
    on_linkedin = node(s, "Person", "Alex Chen", key="linkedin:alex-chen-a7c21e")
    edge(s, at_work, northwind, "WORKED_AT", item=sid, extractor="organizations")
    for person in (at_work, at_school, on_linkedin):
        edge(s, person, heron, "INVOLVED_IN", evidence=[sid])
    kg = export(s)
    assert_contract(kg)
    assert {e["entity_name"] for e in kg["entities"] if e["entity_type"] == "person"} == {
        "Alex Chen (Northwind Robotics)", "Alex Chen (LinkedIn profile)", f"Alex Chen (person, igneous:{at_school})"}
    assert "lakeshore.example.edu" not in json.dumps(kg)


def test_an_identity_link_folds_identities_and_is_no_fact(s):
    """The records an identity link cites (graph/resolve.py) make two identities one person; the link itself is no
    fact between them."""
    sid, _ = record(s, "Sam Lee here, from my other address: the Widget Tracker demo is Friday.")
    head = node(s, "Person", "Sam Lee", key="sam@x.test")
    alias = node(s, "Person", "Sam Lee", key="sam.lee@y.test")
    s.execute(text("INSERT INTO canonical VALUES (:h, :h), (:a, :h)"), {"h": head, "a": alias})
    edge(s, head, alias, "SAME_AS", evidence=[sid], extractor="er")
    project = node(s, "Project", "Widget Tracker")
    edge(s, alias, project, "INVOLVED_IN", evidence=[sid])
    kg = export(s)
    assert [e["entity_name"] for e in kg["entities"] if e["entity_type"] == "person"] == ["Sam Lee"]
    assert said(kg) == "Sam Lee took part in Widget Tracker."


def test_two_topics_the_same_messages_are_about_are_connected(s):
    sids = [record(s, f"Notes on price caps and FERC, part {i}.", external=f"note{i}")[0] for i in range(2)]
    caps, ferc = node(s, "Topic", "Price caps"), node(s, "Topic", "FERC")
    edge(s, caps, ferc, "RELATED_TO", evidence=sids, extractor="topic-normalization", props={"cooccurrences": 2})
    kg = export(s)
    assert said(kg) == "Price caps is connected to FERC (2 records)."
    assert {e["entity_type"] for e in kg["entities"]} == {"topic"}


def test_an_organizations_own_thread_is_the_organization(s):
    """What is under an organization hangs on the thread it stands for (graph/backbone.py), and whoever took part in
    that thread took part in the organization's: the export says both of the organization itself."""
    sid, _ = record(s, "Mira Castellanos took CS 341 at Example University. Kevin Osei grades the labs.")
    me = node(s, "Person", "Mira Castellanos", key="me", props={"self": True})
    org = node(s, "Organization", "Example University", key="org:example-university", props={"kind": "school"})
    own = node(s, "Project", "Example University", key="backbone:org:example-university",
               props={"org": org, "kind": "organization", "derived": "backbone"})
    s.execute(text("UPDATE nodes SET props = props || jsonb_build_object('thread', :t) WHERE id = :o"),
              {"t": own, "o": org})
    cls = node(s, "Project", "CS 341", props={"kind": "class", "start": "2024-08-26", "end": "2024-12-16"})
    kevin = node(s, "Person", "Kevin Osei")
    edge(s, cls, own, "PART_OF", evidence=[sid], extractor="backbone")
    edge(s, kevin, own, "INVOLVED_IN", evidence=[sid], extractor="threads")
    edge(s, me, org, "WORKED_AT", item=sid, props={"school": True}, extractor="organizations")
    kg = export(s)
    assert_contract(kg)
    assert {(e["entity_name"], e["entity_type"]) for e in kg["entities"]} == {
        ("Example University", "organization"), ("CS 341", "project"), ("Kevin Osei", "person"),
        ("Mira Castellanos", "person")}
    assert "CS 341 is part of Example University." in said(kg)
    assert "Kevin Osei took part in Example University." in said(kg)
    about = {e["entity_name"]: e["description"] for e in kg["entities"]}
    assert about["CS 341"] == "A project (class), 2024-08 to 2024-12."
    assert about["Example University"] == "An organization (school)."
    assert about["Mira Castellanos"] == "The person whose records these are."
    assert "Mira Castellanos was at Example University." in said(kg)


def test_a_project_is_named_as_a_prompt_may_name_it(s):
    """A name you gave a project that no opted-in record holds isn't sent: the export uses the name it was derived
    under (llm.nameable)."""
    sid, _ = record(s, "Sam Lee pushed the Widget Tracker release.")
    sam = node(s, "Person", "Sam Lee")
    project = node(s, "Project", "Codename Falcon", props={"renamed": True, "original_name": "Widget Tracker"})
    edge(s, sam, project, "INVOLVED_IN", evidence=[sid])
    kg = export(s)
    assert "Codename Falcon" not in json.dumps(kg)
    assert said(kg) == "Sam Lee took part in Widget Tracker."


def add_mentions(s, sam, org):
    mentioned, message = record(s, "Sam Lee mentioned Example University in an update on project planning.",
                                external="mention")
    edge(s, sam, message, "SENT", item=mentioned, extractor="spine")
    edge(s, message, org, "MENTIONS", item=mentioned, props={"role": "hosts the demo"})
    topic = node(s, "Topic", "Project planning")
    edge(s, message, topic, "ABOUT", item=mentioned)
    return mentioned, message


def test_multiple_facts_for_one_pair_keep_both_facts_and_their_evidence(s):
    sid, sam, _p, org = derived_graph(s)
    mentioned, _ = add_mentions(s, sam, org)
    kg = export(s)
    assert_contract(kg)
    rel = next(r for r in kg["relationships"] if {r["src_id"], r["tgt_id"]} == {"Sam Lee", "Example University"})
    assert "Sam Lee worked at Example University." in rel["description"]
    assert "Sam Lee mentioned Example University." in rel["description"]
    evidence = next(c for c in kg["chunks"] if c["source_id"] == rel["source_id"])
    assert f"Source: gmail:{sid}" in evidence["content"] and f"Source: gmail:{mentioned}" in evidence["content"]
    assert set(evidence["file_path"].split(", ")) == {f"gmail:{sid}", f"gmail:{mentioned}"}
    assert "Sam Lee wrote about Project planning." in said(kg)


def test_what_a_message_says_counts_unless_it_is_marketing_or_a_notification(s):
    """A message the explorer hides (a lone or unanswered one) still says what it says; mail that is marketing or a
    notification says nothing of its sender's."""
    sam, org = node(s, "Person", "Sam Lee"), node(s, "Organization", "Example University")
    for external, cls in (("lone", None), ("promo", "marketing"), ("alert", "notification")):
        sid, message = record(s, f"Sam Lee on Example University ({external}).", external=external, item_class=cls)
        s.execute(text("""UPDATE nodes SET props = '{"hidden": true}' WHERE id = :m"""), {"m": message})
        edge(s, sam, message, "SENT", item=sid, extractor="spine")
        edge(s, message, org, "MENTIONS", item=sid)
    kg = export(s)
    assert said(kg) == "Sam Lee mentioned Example University."
    assert [c["content"] for c in kg["chunks"]] == ["Sam Lee on Example University (lone)."]


def test_demo_blocks_unexpected_hosted_calls_before_transmitting(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("lightrag_demo", Path(__file__).parents[1] / "eval/lightrag_demo.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    finalized = []

    class UnexpectedCaller:
        def __init__(self, **kwargs):
            self.model = kwargs["llm_model_func"]

        async def initialize_storages(self):
            pass

        async def ainsert_custom_kg(self, kg):
            await self.model("This must never reach the hosted provider")

        async def finalize_storages(self):
            finalized.append(True)

    fake = ModuleType("lightrag")
    fake.LightRAG, fake.QueryParam = UnexpectedCaller, SimpleNamespace
    utils = ModuleType("lightrag.utils")
    utils.EmbeddingFunc = lambda **_kw: object()
    monkeypatch.setitem(sys.modules, "lightrag", fake)
    monkeypatch.setitem(sys.modules, "lightrag.utils", utils)
    monkeypatch.setattr(demo, "model_complete", lambda *_a, **_kw: pytest.fail("the model was called"))
    kg_file = tmp_path / "kg.json"
    kg_file.write_text('{"chunks":[],"entities":[],"relationships":[]}')
    with pytest.raises(RuntimeError, match="hosted calls are disabled"):
        asyncio.run(demo.main(str(kg_file), None, load_only=True))
    assert finalized == [True]


def test_lightrag_load_and_graph_retrieval_without_hosted_calls(s, tmp_path):
    lightrag = pytest.importorskip("lightrag", reason="run with uv run --with lightrag-hku==1.5.7 pytest")
    import numpy as np
    from lightrag.utils import EmbeddingFunc

    from igneous.rag.embed import DIM, embed_texts

    sid, sam, _p, org = derived_graph(s)
    mentioned, _ = add_mentions(s, sam, org)
    kg = export(s)
    calls = []

    async def forbidden(*a, **kw):
        calls.append((a, kw))
        raise AssertionError("custom KG loading and explicit-keyword context retrieval need no LLM")

    async def embed(texts):
        return np.array(embed_texts(texts))

    async def check():
        rag = lightrag.LightRAG(working_dir=str(tmp_path), llm_model_func=forbidden,
                                embedding_func=EmbeddingFunc(embedding_dim=DIM, func=embed,
                                                             model_name=llm.settings.embedding_model))
        await rag.initialize_storages()
        try:
            await rag.ainsert_custom_kg(kg)
            assert calls == []
            saved = await rag.chunk_entity_relation_graph.get_edge("Sam Lee", "Example University")
            assert "mentioned" in saved["description"] and "worked at" in saved["description"]
            assert saved["source_id"] != "UNKNOWN"
            cited = await rag.text_chunks.get_by_id(saved["source_id"])
            assert f"gmail:{sid}" in cited["content"] and f"gmail:{mentioned}" in cited["content"]
            assert set(cited["file_path"].split(", ")) == {f"gmail:{sid}", f"gmail:{mentioned}"}  # kept whole
            for question, keywords, wanted in [
                ("Who worked on Widget Tracker?", ["Widget Tracker"], "Sam Lee took part in Widget Tracker"),
                ("What is under Example University?", ["Example University"],
                 "Widget Tracker is part of Example University"),
            ]:
                context = await rag.aquery(question, param=lightrag.QueryParam(
                    mode="hybrid", top_k=20, only_need_context=True, enable_rerank=False,
                    hl_keywords=["project", "organization", "membership"], ll_keywords=keywords))
                assert wanted in context
            assert calls == []
        finally:
            await rag.finalize_storages()

    asyncio.run(check())
