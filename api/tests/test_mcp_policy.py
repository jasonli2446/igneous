"""What the MCP server hands its client follows the rule every hosted model prompt follows (igneous/disclosure.py):
text only from opted-in sources, names only of what those records name, counts for the rest. Every tool is called on
every node and record of a graph that mixes an opted-in source (gmail) with one that never is (imessage, which alone
names Pat Private), through the protocol, as a client calls it."""
import asyncio
import json
import os
import stat
import subprocess
import sys

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from mcp_agents import as_agent, facts_recorded, writes  # noqa: F401
from mixed_sources import PRIVATE, T0, _edge, _item, _named, _node, build, chat_only_name, every_call, wipe
from pipeline_data import local_models  # noqa: F401
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from igneous import llm, mcp_client, mcp_server
from igneous.config import settings
from igneous.db import SessionLocal, read_only_session


@pytest.fixture
def graph(test_db, monkeypatch):
    def no_model(*_args, **_kwargs):
        raise AssertionError("no tool but ask calls a model")

    monkeypatch.setattr(settings, "llm_sources", "gmail")
    monkeypatch.setattr(llm, "chat", no_model)
    monkeypatch.setattr(llm, "structured", no_model)  # search's filters too: only the rules and a cached reading
    yield build()
    wipe()


def call(tool: str, **args) -> dict:
    result = asyncio.run(mcp_server.server.call_tool(tool, args))
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)


def said(tool: str, **args) -> str:
    """Everything a call hands the client, an answer or an error."""
    try:
        return asyncio.run(mcp_server.server.call_tool(tool, args)).content[0].text
    except ToolError as e:
        return str(e)


def failure(tool: str, **args) -> str:
    """The message of a call that must fail (the client gets it as an `isError` result)."""
    with pytest.raises(ToolError) as e:
        asyncio.run(mcp_server.server.call_tool(tool, args))
    return str(e.value)


def test_no_tool_discloses_text_or_names_outside_the_opt_in(graph):
    for tool, args in every_call(graph):
        answer = said(tool, **args)
        assert not [marker for marker in PRIVATE if marker in answer], (tool, args, answer)


@pytest.mark.parametrize("by", ["user", "agent:helper"])
def test_a_fact_you_or_an_agent_add_never_names_its_ends(graph, by):
    """Pat and Pat's trip, known only from texts, linked to opted-in mail by you or an agent: every tool still
    withholds them."""
    g = graph
    with SessionLocal() as s:
        _edge(s, g["pat"], g["items"]["g0"], "RELATED_TO", by)
        _edge(s, g["items"]["g1"], g["pat_only"], "RELATED_TO", by)
        s.commit()
    assert call("find", name="Pat")["results"] == []
    assert call("why_connected", a=g["pat"], b=g["items"]["g0"])["a"]["name"] is None
    for tool, args in every_call(g):
        answer = said(tool, **args)
        assert not [marker for marker in PRIVATE if marker in answer], (tool, args, answer)


@pytest.mark.usefixtures("writes")
def test_the_write_tools_name_only_what_the_opt_in_shares(graph, monkeypatch):
    """`remember` and `link` (served with writes on): a fact about what the client may not name is refused, and an
    answer names its ends only as any answer does."""
    g = graph
    hidden = as_agent("remember", subject=g["pat"], relation="INVOLVED_IN", object=g["atlas"], note="Pat went")
    assert "isn't shared with you" in hidden["error"] and facts_recorded() == []
    linked = as_agent("link", a=g["sam"], b=g["atlas"], why="Sam leads the Atlas demo")
    assert (linked["from"]["name"], linked["to"]["name"], linked["by"]) == ("Sam Shared", "Atlas", "agent:claude-code")
    new = as_agent("remember", agent="Cursor", subject=g["me"], relation="INVOLVED_IN",
                   object={"name": "Board games", "kind": "hobby"}, note="the user plays on Fridays")
    assert new["by"] == "agent:Cursor" and new["to"]["new"] and "name" not in new["to"]
    answers = [json.dumps(a) for a in (hidden, linked, new)]
    # What the facts brought in is named only as any name is: here, by no record the client may read.
    found = as_agent("find", name="Board games")
    assert found["results"] == [] and found["withheld"]["nodes"] == {"Project": 1}
    answers += [json.dumps(as_agent(t, **a)) for t, a in (("open_node", {"node_id": g["me"]}),
                                                         ("why_connected", {"a": g["me"], "b": new["to"]["node_id"]}),
                                                         ("why_connected", {"a": g["sam"], "b": g["atlas"]}))]
    assert not [m for a in answers for m in PRIVATE if m in a]
    # With nothing opted in, only the user and new things can be stated about, and nothing is named.
    monkeypatch.setattr(settings, "llm_sources", "")
    assert "isn't shared with you" in as_agent("link", a=g["sam"], b=g["atlas"], why="again")["error"]
    owner = as_agent("remember", subject=g["me"], relation="RELATED_TO", object={"name": "Climbing"}, note="it's hers")
    assert owner["from"] == {"node_id": g["me"], "type": "Person", "name": None}
    assert owner["withheld"]["nodes"] == {"Person": 1}
    assert [(k, t, by) for k, t, by in facts_recorded()] == [
        (["Person:email:sam@shared.test", "Project:thread:atlas"], "RELATED_TO", "agent:claude-code"),
        (["Person:me", "Project:added:board games"], "INVOLVED_IN", "agent:Cursor"),
        (["Person:me", "Project:added:climbing"], "RELATED_TO", "agent:claude-code")]


def test_a_name_only_a_record_outside_the_opt_in_gave_stays_withheld(graph):
    """Ella, named only by a calendar invite (Calendar not opted in), in opted-in mail by address alone."""
    with SessionLocal() as s:
        ella = _node(s, "Person", "ella@x.test", "Ella Novak")
        _named(s, ella, _item(s, "gcal", "cal/1", "Reading group", "Weekly reading group.", T0), "Ella Novak")
        mail = _item(s, "gmail", "m-ella", "Notes", "Notes from today, as promised.", T0)
        _edge(s, _node(s, "Message", "gmail:m-ella", "Notes", item=mail), ella, "RECEIVED", item=mail)
        _named(s, ella, mail, "Ella")
        s.commit()
    found = call("find", name="Ella")
    assert found["results"] == [] and found["withheld"]["nodes"] == {"Person": 1}
    assert "Ella Novak" not in said("open_node", node_id=ella)


def test_a_name_only_google_chat_gave_stays_withheld(committed_db, tmp_path, monkeypatch):
    """Ella, named only by a Google Chat space (Takeout not opted in), in opted-in mail by her address alone: no tool
    names her until Takeout is opted in."""
    monkeypatch.setattr(settings, "llm_sources", "gmail")
    try:
        ella = chat_only_name(committed_db, tmp_path)
        committed_db.commit()
        found = call("find", name="Ella")
        assert found["results"] == [] and found["withheld"]["nodes"] == {"Person": 1}
        assert "Ella Novak" not in said("open_node", node_id=ella)
        monkeypatch.setattr(settings, "llm_sources", "gmail,takeout")
        assert [r["name"] for r in call("find", name="Ella")["results"]] == ["Ella Novak"]
    finally:
        wipe()


def test_what_is_opted_in_is_shared_and_the_rest_is_counted(graph):
    g = graph
    assert {r["name"] for r in call("find", name="Sam")["results"]} == {"Sam Shared"}
    assert call("find", name="Pat")["results"] == []
    assert call("find", name="Pat")["withheld"]["nodes"] == {"Person": 1, "Project": 1}  # Pat and "Pat trip"
    gmail = call("sources", node_id=g["atlas"], limit=50)
    assert {i["source"] for i in gmail["items"]} == {"gmail"} and gmail["withheld"]["records"] == {"imessage": 4}
    text_ = call("read_item", item_id=gmail["items"][0]["item_id"])["text"]
    assert text_.startswith("Atlas status from the Robotics Lab")
    with SessionLocal() as s:
        texted = s.execute(text("SELECT source_item_id FROM nodes WHERE id = :i"), {"i": g["items"]["i0"]}).scalar()
    private = call("read_item", item_id=texted)
    assert "text" not in private and private["withheld"]["records"] == {"imessage": 1}
    pair = call("why_connected", a=g["me"], b=g["pat"])
    assert pair["b"]["name"] is None and pair["conversations"] == [] and pair["shared"] == []
    assert call("why_connected", a=g["me"], b=g["sam"])["b"]["name"] == "Sam Shared"


def test_a_record_says_who_it_is_from_only_where_it_may_be_read(graph):
    """`sources`, `search` and `why_connected` give each record they show the sender its own header names (`from`):
    part of the record's text, so a record outside the opt-in, here a text whose header names Pat Private, is
    counted and its sender with it."""
    g = graph
    with SessionLocal() as s:
        for ref, sender in (("g7", {"name": "Sam Shared", "email": "sam@shared.test"}),
                            ("g6", {"name": "", "email": "sam@shared.test"}),
                            ("i7", {"name": "Pat Private", "email": "PRIVATEMARKER@x.test"})):
            s.execute(text("UPDATE source_items SET raw_meta = CAST(:m AS jsonb) WHERE id = :i"),
                      {"m": json.dumps({"from": [sender]}), "i": _source_item(s, g["items"][ref])})
        s.commit()
    senders = {r["title"]: r["from"] for r in call("sources", node_id=g["platform"], limit=50)["items"]}
    assert senders["Robotics Lab: Atlas update 7"] == "Sam Shared"
    assert senders["Robotics Lab: Atlas update 6"] == "sam@shared.test"  # a header without a name gives its address
    assert senders["Robotics Lab: Atlas update 5"] is None  # a header that names no one
    shared = call("why_connected", a=g["me"], b=g["sam"])["shared"]
    assert {r["title"]: r["from"] for r in shared}["Robotics Lab: Atlas update 7"] == "Sam Shared"
    found = call("search", query="Atlas status", k=20)["results"]
    assert {r["item_id"]: r["from"] for r in found}[_source_item_id(g["items"]["g7"])] == "Sam Shared"
    for tool, args in every_call(g):
        if tool in ("sources", "search", "why_connected"):
            answer = said(tool, **args)
            assert not [marker for marker in PRIVATE if marker in answer], (tool, args, answer)


def _source_item_id(node_id: int) -> int:
    with SessionLocal() as s:
        return _source_item(s, node_id)


def test_a_record_or_a_node_an_answer_leaves_out_twice_is_counted_once(graph):
    """Pat's eight texts are one chat. `why_connected` leaves the chat out (its eight records), and the latest five
    records you and Pat share, which are five of those texts again: eight records withheld, not thirteen. The lab only
    your local resume names is where you work (`me`'s history) and in your closest ring: one organization withheld."""
    g = graph
    with SessionLocal() as s:
        chat = _node(s, "Thread", "imessage-chat:pat", "Pat Private", {"source": "imessage"})
        for i in range(8):
            _edge(s, g["items"][f"i{i}"], chat, "IN_THREAD", item=_source_item(s, g["items"][f"i{i}"]))
        resume = s.execute(text("SELECT id FROM source_items WHERE source = 'fs'")).scalar_one()
        lab = _node(s, "Organization", "org:northwind", "Northwind Robotics", item=resume)
        _edge(s, g["me"], lab, "WORKED_AT", "profile", item=resume)
        s.commit()
    pair = call("why_connected", a=g["me"], b=g["pat"])
    assert (pair["messages_shared"], pair["conversations_shared"], pair["conversations"], pair["shared"]) == (
        8, 1, [], [])
    assert pair["withheld"]["records"] == {"imessage": 8}
    with read_only_session() as s:
        from igneous.graph.profile import history
        from igneous.graph.traversal import view

        assert [h["org"] for h in history(s, g["me"])] == [lab] and lab in [n["id"] for n in view(s, g["me"])["nodes"]]
    me = call("me")
    assert me["history"] == [] and me["withheld"]["nodes"]["Organization"] == 1
    assert not [m for m in (*PRIVATE, "Northwind") if m in json.dumps(pair) + json.dumps(me)]


def test_find_names_a_namesakes_organization_only_where_it_may(graph, monkeypatch):
    """Two Sam Shareds, both named by opted-in mail: one works at the Robotics Lab, which only a Drive document says,
    the other writes from other.test. The explorer tells them apart by both; `find` names the lab only while Drive is
    opted in, counts it otherwise, and never gives the other's domain, which is read from his address."""
    from igneous.graph.find import find

    g = graph
    with SessionLocal() as s:
        drive = s.execute(text("SELECT id FROM source_items WHERE source = 'drive'")).scalar_one()
        lab = _node(s, "Organization", "org:robotics-lab", "Robotics Lab")
        _edge(s, g["sam"], lab, "WORKED_AT", "organizations", item=drive)
        s.commit()
    with read_only_session() as s:
        assert {r["id"]: (r["detail"], r["org"]) for r in find(s, "Sam Shared")} == {
            g["sam"]: ("Robotics Lab", lab), g["sam2"]: ("other.test", None)}

    def details() -> tuple[dict, dict]:
        answer = call("find", name="Sam Shared")
        assert "other.test" not in json.dumps(answer)
        return {r["node_id"]: r["detail"] for r in answer["results"]}, answer.get("withheld", {}).get("nodes")

    monkeypatch.setattr(settings, "llm_sources", "gmail,drive")
    assert details() == ({g["sam"]: "Robotics Lab", g["sam2"]: None}, None)
    monkeypatch.setattr(settings, "llm_sources", "gmail")
    assert details() == ({g["sam"]: None, g["sam2"]: None}, {"Organization": 1})
    monkeypatch.setattr(settings, "llm_sources", "")
    assert details() == ({}, {"Person": 2})
    assert "Robotics Lab" not in said("find", name="Sam Shared")


def test_find_lists_a_persons_other_identities_and_why_connected_says_what_makes_them_one(graph):
    """Sam's two addresses are one person. `find` lists the other one with what joined it and the opted-in records its
    link cites, and `why_connected` from Sam to it shows that link with those records' text: the text it cites is
    counted, once."""
    g = graph
    with SessionLocal() as s:
        s.execute(text("INSERT INTO canonical VALUES (:a, :h), (:h, :h)"), {"a": g["sam2"], "h": g["sam"]})
        link = s.execute(text("SELECT id FROM edges WHERE type = 'SAME_AS' AND src = :a AND dst = :b"),
                         {"a": g["sam"], "b": g["sam2"]}).scalar_one()
        cited = dict(s.execute(text("SELECT external_id, id FROM source_items WHERE external_id IN ('g0', 'g-other', 'i0')")
                               ).all())
        for item in cited.values():
            s.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :i, 'name')"),
                      {"e": link, "i": item})
        s.commit()
    found = call("find", name="Sam Shared")
    (sam,) = [r for r in found["results"] if r["node_id"] == g["sam"]]
    assert sam["identities"] == [{"node_id": g["sam2"], "joined_by": ["er"],
                                  "cites": sorted((cited["g0"], cited["g-other"]))}]
    assert found["withheld"]["records"] == {"imessage": 1}
    why = call("why_connected", a=g["sam"], b=g["sam2"])
    assert why["same_person"] is True and [x["made_by"] for x in why["links"]] == ["er"]
    assert {r["item_id"] for r in why["links"][0]["evidence"]} == {cited["g0"], cited["g-other"]}
    assert why["withheld"]["records"] == {"imessage": 1}
    assert not any(marker in json.dumps(why) for marker in PRIVATE)


def test_an_introduction_names_its_introducer_only_as_any_name_is(graph):
    """Sam was introduced to you by Pat, whom only texts name: `why_connected` and `timeline` say who introduced you by
    id, and count the name; Sam's other address, introduced to you by Sam, names him."""
    g = graph
    with SessionLocal() as s:
        for a, by in ((g["sam"], g["pat"]), (g["sam2"], g["sam"])):
            s.execute(text("""INSERT INTO edges (src, dst, type, props, extractor, extractor_version, valid_from)
                              VALUES (:a, :me, 'INTRODUCED', jsonb_build_object('introducer', CAST(:by AS bigint)),
                                      'relationship-history', '1', :t)"""), {"a": a, "me": g["me"], "by": by, "t": T0})
        s.commit()
    for other, introducer in ((g["sam"], {"node_id": g["pat"]}),
                              (g["sam2"], {"node_id": g["sam"], "name": "Sam Shared"})):
        why = call("why_connected", a=g["me"], b=other)
        (link,) = [x for x in why["direct_links"] if x["type"] == "INTRODUCED"]
        assert (link["says"], link["introducer"]) == ("was introduced to", introducer)
        dated = call("timeline", node_id=g["me"], other_node_id=other)
        (e,) = [x for entry in dated["entries"] for x in entry["links"] if x["type"] == "INTRODUCED"]
        assert e["introducer"] == {"id": introducer["node_id"], **({"name": "Sam Shared"} if "name" in introducer else {})}
        if "name" not in introducer:
            assert why["withheld"]["nodes"]["Person"] >= 1 and dated["withheld"]["nodes"]["Person"] >= 1
        assert not [m for m in PRIVATE if m in json.dumps(why) + json.dumps(dated)]


def test_open_node_and_timeline_say_what_is_its_own_and_name_only_what_the_opt_in_shares(graph):
    """`open_node` lists a node's own contents apart from the neighbours it adds for context (`nearby`), never with
    what it is part of; a thread that is an organization's own records names the organization (`stands_for`) only
    where an opted-in record does, and the organization names its `own_thread`. A pair's `timeline` holds the records
    both are on, each with how the other is on it, and counts the ones outside the opt-in."""
    g = graph
    with SessionLocal() as s:
        # A group conversation filed under Atlas, whose mail is part of Atlas too.
        chat = _node(s, "Thread", "gmail-thread:atlas", "Robotics Lab: Atlas update", {"source": "gmail"})
        _edge(s, chat, g["atlas"], "PART_OF", "entities")
        for i in range(4):
            _edge(s, g["items"][f"g{i}"], chat, "IN_THREAD", item=_source_item(s, g["items"][f"g{i}"]))
        # The Robotics Lab, named by Sam's mail, stands for Atlas platform; a lab only Pat's texts name, for his trip.
        lab = _node(s, "Organization", "org:robotics-lab", "Robotics Lab", {"thread": g["platform"]})
        _edge(s, g["sam"], lab, "WORKED_AT", "organizations", item=_source_item(s, g["items"]["g4"]))
        hidden = _node(s, "Organization", "org:pat-private-lab", "Pat Private Lab", {"thread": g["pat_only"]})
        _edge(s, g["pat"], hidden, "WORKED_AT", "organizations", item=_source_item(s, g["items"]["i0"]))
        for thread, org in ((g["platform"], lab), (g["pat_only"], hidden)):
            s.execute(text("UPDATE nodes SET props = props || jsonb_build_object('org', :o) WHERE id = :t"),
                      {"o": org, "t": thread})
        s.commit()
    opened = call("open_node", node_id=chat)
    assert [p["node_id"] for p in opened["part_of"]] == [g["atlas"]]
    assert [x["node_id"] for x in opened["contains"]] == [g["sam"]]  # its one member; you are never one
    assert g["atlas"] not in [x["node_id"] for x in opened["contains"] + opened["nearby"]]
    platform = call("open_node", node_id=g["platform"])
    assert platform["stands_for"] == {"node_id": lab, "name": "Robotics Lab"}
    assert call("open_node", node_id=lab)["own_thread"] == {
        "node_id": g["platform"], "type": "Project", "category": "Projects", "from": "2025-01-15", "to": "2025-09-12",
        "name": "Atlas platform"}
    found = {r["node_id"]: r for r in call("find", name="Atlas")["results"]}
    assert found[g["platform"]]["stands_for"] == {"node_id": lab, "name": "Robotics Lab"}
    trip = call("open_node", node_id=g["pat_only"])
    assert trip["stands_for"] == {"node_id": hidden, "name": None} and trip["withheld"]["nodes"]["Organization"] == 1
    pair = call("timeline", node_id=g["me"], other_node_id=g["sam"])
    assert [e["counterpart"]["id"] for e in pair["entries"]] == [g["items"][f"g{i}"] for i in reversed(range(8))]
    assert all([x["type"] for x in e["links"]] == ["RECEIVED"] and [x["type"] for x in e["b_links"]] == [
        "SENT", "MENTIONS"] for e in pair["entries"])  # Sam sent each, and each mentions him
    texted = call("timeline", node_id=g["me"], other_node_id=g["pat"])
    assert texted["entries"] == [] and texted["withheld"]["nodes"] == {"Message": 8}
    for answer in (opened, platform, trip, pair, texted, call("open_node", node_id=hidden)):
        assert not [marker for marker in PRIVATE if marker in json.dumps(answer)]


def _source_item(s, node: int) -> int:
    return s.execute(text("SELECT source_item_id FROM nodes WHERE id = :n"), {"n": node}).scalar_one()


def test_with_nothing_opted_in_only_structure_and_counts_leave(graph, monkeypatch):
    monkeypatch.setattr(settings, "llm_sources", "")
    for tool, args in every_call(graph):
        answer = said(tool, **args)
        for name in ("Sam Shared", "Atlas", "Robotics", "Pat Private", "Me Myself", *PRIVATE):
            assert name not in answer, (tool, args, answer)


def test_no_tool_discloses_outside_the_opt_in_once_there_are_topics_to_find(graph, monkeypatch):
    """The sweep again, on conversations with vectors to cluster (person topics find their topics); an answer gives
    at most person_topics.ITEM_IDS record ids per topic, the newest, while `records` counts them all."""
    from mixed_sources import talk

    from igneous.graph import person_topics as pt

    g = talk(graph)
    for tool, args in every_call(g):
        answer = said(tool, **args)
        assert not [marker for marker in PRIVATE if marker in answer], (tool, args, answer)
    monkeypatch.setattr(pt, "ITEM_IDS", 2)
    answer = call("topics", person_node_id=g["sam"])
    topics = answer["lately"] + answer["earlier"]
    assert topics and all(len(t["item_ids"]) == 2 < t["records"] for t in topics)


def test_topics_share_what_the_opted_in_records_say_and_count_the_rest(graph, monkeypatch):
    """Sam's mail is opted in, his texts (Pat's number, folded into him) never: a topic shows only his mail's ids and is
    named from its words; the topic only texts hold (dinner) isn't shared at all; every text is counted."""
    from mixed_sources import talk

    from igneous.graph.person_topics import person_topics

    g = talk(graph)
    r = call("topics", person_node_id=g["pat"])
    assert not [marker for marker in PRIVATE if marker in json.dumps(r)]
    assert (r["node_id"], r["name"], r["lately"]) == (g["sam"], "Sam Shared", [])
    with SessionLocal() as s:
        mail = dict(s.execute(text("SELECT source_item_id, id FROM nodes WHERE key LIKE 'gmail:g_'")).all())
    atlas, platform = sorted(r["earlier"], key=lambda t: min(t["item_ids"]))
    assert [mail[i] for i in sorted(atlas["item_ids"])] == [g["items"][f"g{i}"] for i in range(4)]
    assert [mail[i] for i in sorted(platform["item_ids"])] == [g["items"][f"g{i}"] for i in range(4, 8)]
    assert atlas["records"] == platform["records"] == 8 and atlas["named_by"] == "terms"
    assert "Robotics Lab" in atlas["terms"] and atlas["name"] == " · ".join(atlas["terms"])
    assert platform["thread"] == {"node_id": g["platform"], "name": "Atlas platform"}
    assert atlas["thread"] is None  # you said Sam was never on Atlas
    assert r["withheld"]["records"] == {"imessage": 11}
    # A name the model gave from the mail alone is shared; the tool itself never asks for one.
    monkeypatch.setattr(settings, "llm_enabled", True)
    with SessionLocal() as s:
        person_topics(s, g["sam"], model=lambda system, user: {"names": [{"topic": 1, "name": "the Atlas demo"},
                                                                          {"topic": 2, "name": "the platform launch"}]})
        s.commit()
    assert {t["name"] for t in call("topics", person_node_id=g["sam"])["earlier"]} == {"the Atlas demo",
                                                                                       "the platform launch"}
    monkeypatch.setattr(settings, "llm_sources", "")
    nothing = call("topics", person_node_id=g["sam"])
    assert (nothing["name"], nothing["lately"], nothing["earlier"]) == (None, [], [])
    assert nothing["withheld"]["records"] == {"gmail": 8, "imessage": 11}


def test_ask_answers_from_opted_in_records_and_cites_ids_to_follow(graph, monkeypatch):
    def answer(_system, user, _schema, **_options):
        cited = int(user.split("[c", 1)[1].split("]", 1)[0])
        return {"answerable": True, "answer": "The demo is next.", "cited": [cited]}, {}

    monkeypatch.setattr(settings, "reranker_enabled", False)
    monkeypatch.setattr(llm, "structured", answer)
    monkeypatch.setattr(llm, "unavailable", lambda: None)  # the stub stands in for a model that is set up
    r = call("ask", question="What are the next steps for the Atlas demo?")
    assert r["answerable"] and r["citations"]
    for c in r["citations"]:
        assert c["source"] == "gmail" and c["item_id"] and c["node_id"] and c["chunk_id"]
    assert not [marker for marker in PRIVATE if marker in json.dumps(r)]


def test_research_shares_only_opted_in_records_and_names(graph, monkeypatch):
    """The research tool's agent calls every read tool on every node and record (scripted: no key); its briefing,
    written from what came back, carries nothing from outside the opt-in, and cites opted-in mail."""
    from scripted_model import ScriptedAgent, ScriptedWriter

    from igneous.agent import research

    calls = [(t, a) for t, a in every_call(graph) if not any(m in json.dumps(a) for m in PRIVATE)]
    turns = [calls[i:i + 30] for i in range(0, len(calls), 30)]
    monkeypatch.setattr(research, "BUDGET", research.Budget(turns=len(turns) + 1, tool_calls=len(calls),
                                                            seconds=3600, unproductive=len(turns) + 1))
    monkeypatch.setattr(llm, "unavailable", lambda: None)
    monkeypatch.setattr(llm, "tool_turn", ScriptedAgent(lambda t, _r: turns[t - 1] if t <= len(turns) else "done"))
    monkeypatch.setattr(llm, "structured", ScriptedWriter())
    answer = said("research", question="Brief me on Atlas and the people in it")
    briefing = json.loads(answer)
    assert briefing["sources"] and {s["source"] for s in briefing["sources"]} == {"gmail"}
    assert briefing["research"]["tool_calls"] == len(calls)
    assert not [marker for marker in PRIVATE if marker in answer]


def test_ask_without_the_model_fails_with_the_reason(graph, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise llm.LLMDisabled("no Bedrock key")

    monkeypatch.setattr(settings, "reranker_enabled", False)
    monkeypatch.setattr(llm, "structured", unavailable)
    assert "no model key" in failure("ask", question="Atlas next steps?")


def test_tools_read_through_sessions_that_refuse_writes(graph):
    with read_only_session() as s, pytest.raises(DBAPIError, match="read-only transaction"):
        s.execute(text("INSERT INTO llm_cache (cache_key, response) VALUES ('x', '{}')"))
    with read_only_session() as s:  # and stay read-only in the transaction after one ends
        s.rollback()
        with pytest.raises(DBAPIError, match="read-only transaction"):
            s.execute(text("DELETE FROM llm_cache"))


def test_a_read_only_session_joins_a_tests_transaction_without_changing_it(db):
    with read_only_session() as s:
        assert s.execute(text("SELECT current_setting('transaction_read_only')")).scalar() == "on"
    db.execute(text("INSERT INTO llm_cache (cache_key, response) VALUES ('after', '{}')"))


def test_me_lists_each_role_with_its_dates_and_its_title_only_from_an_opted_in_record(db, monkeypatch):
    """An internship, then the job, at one organization: one link holds both roles (graph/profile.py). `me` lists each,
    newest first, with its own dates as its document states them (a degree LinkedIn gives as years reads as years),
    and a role's title only when the record that lists it is opted in (the drive resume, not the local one); a link
    you stated has its own title and dates."""
    monkeypatch.setattr(settings, "llm_sources", "drive")

    def row(sql: str, **params) -> int:
        return db.execute(text(sql), params).scalar_one()
    me = row("""INSERT INTO nodes (type, key, name, props) VALUES ('Person', 'me', 'Mo Self', '{"self": true}')
                RETURNING id""")
    item = {source: row("""INSERT INTO source_items (source, external_id, content_hash, title, body_text)
                           VALUES (:s, :s, :s, 'Resume', 'Mo Self. Northwind Robotics, Acme Labs, State University.')
                           RETURNING id""", s=source) for source in ("drive", "fs")}
    org = {name: row("""INSERT INTO nodes (type, key, name, source_item_id) VALUES ('Organization', :k, :n, :i)
                        RETURNING id""", k=f"org:{name.lower().replace(' ', '-')}", n=name, i=item["drive"])
           for name in ("Northwind Robotics", "Acme Labs", "State University")}  # the opted-in resume names them
    roles = [{"title": "Software Engineer", "start": "2026-07", "end": None, "source_item_id": item["fs"]},
             {"title": "Software Engineering Intern", "start": "2025-01", "end": "2026-05",
              "source_item_id": item["drive"]}]
    degree = [{"title": "BS", "start": "2022", "end": "2026", "school": True, "source_item_id": item["drive"]}]
    db.execute(text("""INSERT INTO edges (src, dst, type, props, extractor, valid_from, source_item_id) VALUES
                       (:me, :o, 'WORKED_AT', CAST(:p AS jsonb), 'profile', '2025-01-01', :i),
                       (:me, :s, 'WORKED_AT', CAST(:q AS jsonb), 'profile', '2022-01-01', :i),
                       (:me, :a, 'WORKED_AT', '{"title": "Advisor"}', 'user', '2024-02-01', :i)"""),
               {"me": me, "o": org["Northwind Robotics"], "a": org["Acme Labs"], "s": org["State University"],
                "i": item["drive"], "p": json.dumps({"title": "Software Engineer", "roles": roles}),
                "q": json.dumps({"title": "BS", "school": True, "roles": degree})})
    assert [(h["name"], h["title"], h["from"], h["to"]) for h in call("me")["history"]] == [
        ("Northwind Robotics", None, "2026-07", "present"),
        ("Northwind Robotics", "Software Engineering Intern", "2025-01", "2026-05"),
        ("Acme Labs", "Advisor", "2024-02-01", "present"),
        ("State University", "BS", "2022", "2026")]


def test_unknown_ids_are_errors_not_empty_answers(graph):
    for tool, args in (("open_node", {"node_id": 99_999}), ("timeline", {"node_id": 99_999}),
                       ("why_connected", {"a": graph["me"], "b": 99_999}), ("sources", {"node_id": 99_999}),
                       ("commitments", {"node_id": 99_999}), ("correspondents", {"person_node_id": 99_999}),
                       ("read_item", {"item_id": 99_999}), ("search", {"query": "x", "person_node_id": 99_999}),
                       ("topics", {"person_node_id": 99_999})):
        assert "99999" in failure(tool, **args), tool
    assert "same node" in failure("why_connected", a=graph["me"], b=graph["me"])
    assert "not a person" in failure("correspondents", person_node_id=graph["atlas"])
    assert "with a person" in failure("topics", person_node_id=graph["atlas"])
    assert "That's you" in failure("topics", person_node_id=graph["me"])


@pytest.mark.parametrize(("tool", "args"), [
    ("open_node", {"node_id": 0}), ("open_node", {"node_id": -3}), ("find", {"name": ""}),
    ("find", {"name": "x" * 201}), ("search", {"query": "x", "k": 0}), ("search", {"query": "x", "k": 21}),
    ("sources", {"node_id": 1, "limit": 51}), ("sources", {"node_id": 1, "offset": -1}),
    ("read_item", {"item_id": 1, "max_chars": 10}), ("read_item", {"item_id": 0}),
    ("correspondents", {"person_node_id": 1, "limit": 61}), ("why_connected", {"a": 1}),
    ("topics", {"person_node_id": 0}), ("topics", {"person_node_id": 1, "limit": 21}),
    ("timeline", {"node_id": 1, "limit": 201}), ("commitments", {"node_id": 1, "status": "late"}),
    ("ask", {"question": ""}), ("open_node", {"node_id": "seven"}), ("research", {"question": ""}),
    ("research", {"question": "x" * 2001}),
])
def test_arguments_are_checked_before_any_database_work(monkeypatch, tool, args):
    def forbidden():
        raise AssertionError("invalid arguments must not reach the database")

    monkeypatch.setattr(mcp_server, "read_only_session", forbidden)
    with pytest.raises(ToolError):
        asyncio.run(mcp_server.server.call_tool(tool, args))


def test_check_calls_every_tool_through_the_protocol(graph):
    # You answered Sam once: he is your closest correspondent, the one `check` asks `topics` about.
    with SessionLocal() as s:
        item = _item(s, "gmail", "reply", "Re: Robotics Lab: Atlas update 0", "Thanks, Sam.", T0)
        reply = _node(s, "Message", "gmail:reply", "Re: Robotics Lab: Atlas update 0", item=item)
        _edge(s, graph["me"], reply, "SENT", item=item)
        _edge(s, reply, graph["sam"], "RECEIVED", item=item)
        s.commit()
    calls = mcp_client.check(target=mcp_server.server, query="Atlas")
    assert {c.tool for c in calls} == {t.name for t in asyncio.run(mcp_server.server.list_tools())} - mcp_client.PAID
    assert all(c.ok for c in calls), [(c.tool, c.note) for c in calls if not c.ok]


def test_check_calls_the_paid_tools_when_asked(graph, monkeypatch):
    from scripted_model import ScriptedAgent, ScriptedWriter

    writer = ScriptedWriter()

    def structured(system, user, schema, **options):
        if "answerable" in schema["properties"]:  # ask's
            return {"answerable": True, "answer": "Next steps.", "cited": [int(user.split("[c", 1)[1].split("]")[0])]}, {}
        return writer(system, user, schema, **options)

    monkeypatch.setattr(settings, "reranker_enabled", False)
    monkeypatch.setattr(llm, "unavailable", lambda: None)
    monkeypatch.setattr(llm, "structured", structured)
    monkeypatch.setattr(llm, "tool_turn", ScriptedAgent(
        lambda turn, _r: [("find", {"name": "Atlas"}), ("sources", {"node_id": graph["atlas"]})] if turn == 1 else "x"))
    calls = {c.tool: c for c in mcp_client.check(target=mcp_server.server, query="Atlas", paid=True)}
    assert set(calls) == {t.name for t in asyncio.run(mcp_server.server.list_tools())}
    assert calls["ask"].ok and calls["research"].ok, (calls["ask"].note, calls["research"].note)
    assert calls["research"].args == {"question": "Brief me on Atlas."} and writer.prompts


def test_check_starts_the_server_with_this_shells_settings(graph, monkeypatch):
    """`igneous mcp check` starts the server as a client does, with this process's environment: a setting only the
    shell holds (here the opt-in, as the run's database is) reaches the server it checks."""
    monkeypatch.setenv("IGNEOUS_LLM_SOURCES", "gmail")
    found = {c.tool: c for c in mcp_client.check(query="Atlas")}["find"]
    assert found.ok and {"Atlas", "Atlas platform"} <= {r["name"] for r in found.answer["results"]}
    monkeypatch.setenv("IGNEOUS_LLM_SOURCES", "")
    hidden = {c.tool: c for c in mcp_client.check(query="Atlas")}["find"]
    assert hidden.ok and hidden.answer["results"] == [] and hidden.answer["withheld"]["nodes"]


def test_install_registers_the_command_and_no_credential(tmp_path, monkeypatch):
    log = tmp_path / "claude.log"
    fake = tmp_path / "claude"
    fake.write_text(f"#!{sys.executable}\nimport sys\nopen({str(log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "secret-key-value")
    registered = mcp_client.install("igneous-demo", database="igneous_persona", sources="email,fs")
    remove, add = log.read_text().splitlines()
    assert remove == "mcp remove --scope user igneous-demo"
    assert add.startswith("mcp add --scope user igneous-demo -- ")
    assert add.endswith("mcp --database igneous_persona --sources email,fs") and add.endswith(" ".join(registered[1:]))
    assert "secret-key-value" not in add and "igneous:igneous" not in add and "AWS" not in add


def test_the_server_command_starts_and_lists_its_tools(test_db):
    """The registered command, run as a client runs it: a subprocess speaking the protocol on stdin and stdout."""
    exe, *args = mcp_client.command()
    server = subprocess.Popen([exe, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True)
    try:
        def send(message: dict) -> None:
            server.stdin.write(json.dumps(message) + "\n")
            server.stdin.flush()

        def reply(request_id: int) -> dict:
            while line := server.stdout.readline():
                if (message := json.loads(line)).get("id") == request_id:
                    return message
            raise AssertionError(f"the server ended without answering: {server.stderr.read()}")

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}})
        assert reply(1)["result"]["serverInfo"]["name"] == "igneous"
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = reply(2)["result"]["tools"]
        assert sorted(t["name"] for t in tools) == sorted(t.name for t in asyncio.run(mcp_server.server.list_tools()))
    finally:
        server.stdin.close()
        server.wait(timeout=30)
        server.stdout.close()
        server.stderr.close()


@pytest.mark.usefixtures("local_models")
def test_search_says_how_each_passage_was_found(graph):
    """A passage with the query's words is matched "lexical"; semantic search returns its nearest passages whatever the
    query and says so ("dense" alone), so a client can tell a passage about the query from one merely near it."""
    from igneous import pipeline

    with SessionLocal() as s:
        pipeline.run(s, ["embed"])
    hits = call("search", query="Atlas plans")["results"]
    assert hits and all(h["matched"] and set(h["matched"]) <= {"lexical", "dense"} for h in hits)
    assert any("lexical" in h["matched"] for h in hits)
    near = call("search", query="Zanzibar")["results"]
    assert near and all(h["matched"] == ["dense"] for h in near)
