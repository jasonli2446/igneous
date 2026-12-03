"""The explorer's read API: one identity per person, nothing hidden and no service anywhere, bounds and 404s,
the empty state, where every edge came from, and no dead routes.

A small graph has the traps a real mailbox has: you and Sam each have two addresses merged into one person, a one-on-one
thread and a project are hidden, a bank mails you as a service, a link you rejected joins you and Bo, and your
organization is known from your resume and from your own mail at once. Node ids start at 1,000,000, so any integer in
that range anywhere in an answer is a node id, and every route is walked for the ids it returns.
"""
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from igneous.main import app

T0 = datetime.now(UTC) - timedelta(days=120)  # everything here is older than a month
NODE_IDS = range(1_000_000, 1_100_000)


class World(dict):
    __getattr__ = dict.__getitem__


def _node(s, type_, key, name, **props) -> int:
    return s.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES (:t, :k, :n, CAST(:p AS jsonb))
                             RETURNING id"""), {"t": type_, "k": key, "n": name, "p": json.dumps(props)}).scalar_one()


def _edge(s, a, b, type_, extractor="spine", item=None, confidence=None, when=None, **props) -> int:
    return s.execute(text("""
        INSERT INTO edges (src, dst, type, props, extractor, extractor_version, source_item_id, confidence,
                           valid_from, valid_to)
        VALUES (:a, :b, :t, CAST(:p AS jsonb), :x, '1', :i, :c, :w, :w) RETURNING id"""),
        {"a": a, "b": b, "t": type_, "x": extractor, "i": item, "c": confidence, "w": when,
         "p": json.dumps(props)}).scalar_one()


def _message(s, w, ref, sender, to, title, days, thread=None, hidden=False, project=None, source="gmail",
             meta=None) -> int:
    """A message `sender` sent to `to` (node ids) `days` after T0, in `thread` and part of `project`."""
    when = T0 + timedelta(days=days)
    item = s.execute(text("""
        INSERT INTO source_items (source, external_id, content_hash, title, body_text, occurred_at, raw_meta)
        VALUES (:s, :e, :e, :t, :b, :w, CAST(:m AS jsonb)) RETURNING id"""),
        {"s": source, "e": ref, "t": title, "b": f"{title}: notes about the robotics demo.", "w": when,
         "m": json.dumps(meta or {"from": [{"email": "x@x.test"}]})}).scalar_one()
    m = s.execute(text("""INSERT INTO nodes (type, key, name, props, source_item_id)
                          VALUES ('Message', :k, :n, CAST(:p AS jsonb), :i) RETURNING id"""),
                  {"k": f"{source}:{ref}", "n": title, "p": json.dumps({"hidden": hidden}), "i": item}).scalar_one()
    s.execute(text("INSERT INTO chunks (source_item_id, node_id, ord, text) VALUES (:i, :n, 0, :t)"),
              {"i": item, "n": m, "t": f"{title}: notes about the robotics demo."})
    _edge(s, sender, m, "SENT", item=item)
    for r in to:
        _edge(s, m, r, "RECEIVED", item=item)
    if thread:
        _edge(s, m, thread, "IN_THREAD", item=item)
    if project:
        _edge(s, m, project, "PART_OF", "threads", item=item)
    w.setdefault("items", []).append(item)
    return m


@pytest.fixture
def world(db):
    s = db
    s.execute(text("SELECT setval('nodes_id_seq', 1000000, false)"))
    w = World()
    w["me"] = _node(s, "Person", "me", "Me Myself", self=True)
    w["me_work"] = _node(s, "Person", "me@acme.test", "Me Myself")
    w["sam"] = _node(s, "Person", "sam@a.test", "Sam Lee")
    w["sam2"] = _node(s, "Person", "sam.lee@b.test", "Sam Lee")
    w["ana"] = _node(s, "Person", "ana@acme.test", "Ana Ames")
    w["bo"] = _node(s, "Person", "bo@acme.test", "Bo Brown")
    w["bank"] = _node(s, "Person", "alerts@bank.test", "Bank Alerts", kind="service")
    for alias, head in (("me_work", "me"), ("me", "me"), ("sam2", "sam"), ("sam", "sam")):
        s.execute(text("INSERT INTO canonical VALUES (:a, :h)"), {"a": w[alias], "h": w[head]})
    w["crew"] = _node(s, "Thread", "thread:crew", "Robotics crew", conversational=True, hidden=False)
    w["lunch"] = _node(s, "Thread", "thread:lunch", "Lunch", conversational=True, hidden=True)
    w["atlas"] = _node(s, "Project", "thread:atlas", "Atlas", derived="threads", kind="project")
    w["secret"] = _node(s, "Project", "thread:secret", "Secret plan", derived="threads", kind="project", hidden=True)
    w["acme"] = _node(s, "Organization", "acme.test", "Acme Robotics")
    w["standup"] = _node(s, "Event", "gcal:standup", "Standup")
    # You and Sam, one-on-one (a hidden thread: the relationship itself), from and to both of each one's addresses.
    for i in range(6):
        a, b = (w["me"], w["sam2"]) if i % 2 else (w["sam"], w["me_work"])
        _message(s, w, f"lunch{i}", a, [b], f"Lunch {i}", i * 7, thread=w["lunch"], project=w["atlas"])
    # The crew: four of you, everyone writes.
    people = [w["me"], w["sam2"], w["ana"], w["bo"]]
    for i, sender in enumerate(people * 2):
        _message(s, w, f"crew{i}", sender, [p for p in people if p != sender], f"Crew update {i}", 30 + i,
                 thread=w["crew"], project=w["secret"] if i == 0 else w["atlas"])
    # Ana, one-on-one, both ways; the bank, many times, never answered (hidden mail from a service).
    _message(s, w, "ana1", w["ana"], [w["me"]], "Acme plans", 40)
    _message(s, w, "ana2", w["me_work"], [w["ana"]], "Re: Acme plans", 41)
    for i in range(5):
        _message(s, w, f"bank{i}", w["bank"], [w["me"]], f"Your statement {i}", 10 + i, hidden=True)
    _message(s, w, "hidden-sam", w["sam2"], [w["me"]], "Newsletter forward", 3, hidden=True)
    # Projects: Atlas with Sam (by his other address) and Ana; the hidden one with Sam.
    _edge(s, w["sam2"], w["atlas"], "INVOLVED_IN", "threads", verdict="keep", items=6)
    _edge(s, w["sam"], w["atlas"], "INVOLVED_IN", "threads", verdict="keep", items=2)
    _edge(s, w["ana"], w["atlas"], "INVOLVED_IN", "threads", verdict="keep", verified_by="evidence", items=3)
    _edge(s, w["bank"], w["atlas"], "INVOLVED_IN", "threads", verdict="keep", items=1)
    _edge(s, w["sam"], w["secret"], "INVOLVED_IN", "threads", verdict="keep", items=1)
    # Where people work: Acme, for you from your resume and from your own mail; Ana and Bo by their addresses.
    _edge(s, w["me"], w["acme"], "WORKED_AT", "profile", title="Engineer")
    _edge(s, w["me_work"], w["acme"], "WORKED_AT", "organizations", why=["your address me@acme.test"])
    _edge(s, w["ana"], w["acme"], "WORKED_AT", "organizations", why=["wrote with you from ana@acme.test"])
    _edge(s, w["bo"], w["acme"], "WORKED_AT", "organizations", why=["wrote with you from bo@acme.test"])
    _edge(s, w["bank"], w["acme"], "WORKED_AT", "organizations")
    _edge(s, w["sam2"], w["standup"], "ATTENDED")
    _edge(s, w["me"], w["standup"], "ATTENDED")
    _edge(s, w["bank"], w["standup"], "ATTENDED")
    # Links between two people that a rule inferred: one you rejected (you and Bo), one still standing (Ana and Sam).
    w["intro"] = _edge(s, w["ana"], w["sam2"], "INTRODUCED", "relationship-history", confidence=0.8,
                       when=T0 + timedelta(days=45))
    s.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, reason, source)
                      VALUES ('Person:me', 'Person:bo@acme.test', 'INTRODUCED', 'relationship-history',
                              'override:1', 'drop', 'not how we met', 'user')"""))
    s.execute(text("UPDATE graph_version SET version = version + 1"))
    w["hidden"] = {w["lunch"], w["secret"], w["bank"]} | set(s.execute(text(
        "SELECT id FROM nodes WHERE props->>'hidden' = 'true'")).scalars())
    w["aliases"] = {w["me_work"], w["sam2"]}
    return w


@pytest.fixture
def client(world):
    return TestClient(app)


def node_ids(body) -> list[int]:
    """Every node id anywhere in a JSON answer (ints in NODE_IDS), in order."""
    out = []

    def walk(v):
        if isinstance(v, bool):
            return
        if isinstance(v, int) and v in NODE_IDS:
            out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(body)
    return out


def read_routes(w):
    """(path, params) for every read route, over the people, groups, projects and pairs the graph has."""
    on_screen = [w.me, w.sam, w.ana, w.crew, w.atlas, w.acme]
    routes = [("/graph/view", {}), ("/graph/view", {"seed": w.me_work}), ("/graph/view", {"seed": w.sam2}),
              ("/graph/view", {"seed": w.ana, "per": 20}), ("/graph/view", {"seed": w.atlas})]
    for node in (w.sam, w.sam2, w.ana, w.bo, w.crew, w.atlas, w.acme, w.standup, w.me_work, w.secret, w.lunch):
        routes.append(("/graph/expand", {"seed": w.me, "node": node, "visible": on_screen}))
        routes.append(("/graph/expand", {"seed": w.sam2, "node": node, "visible": [w.sam]}))
    for a, b in ((w.me_work, w.sam2), (w.me, w.ana), (w.ana, w.sam2), (w.sam, w.atlas), (w.me, w.bo),
                 (w.sam2, w.acme), (w.bo, w.standup)):
        routes.append(("/graph/explain", {"a": a, "b": b}))
    for q in ("sam", "lee", "me", "ana", "acme", "robotics", "lunch", "secret", "bank", "alerts", "standup", "atlas"):
        routes.append(("/graph/find", {"q": q}))
        routes.append(("/graph/find", {"q": q, "seed": w.sam2}))
    for node in (w.me, w.me_work, w.sam2, w.ana, w.crew, w.atlas, w.acme, w.standup):
        routes += [(f"/graph/node/{node}", {}), (f"/graph/node/{node}/summary", {}),
                   (f"/graph/node/{node}/sources", {}), ("/timeline", {"a": node})]
    routes += [(f"/graph/node/{person}/topics", {}) for person in (w.sam2, w.ana, w.bo)]
    routes += [("/timeline", {"a": w.me_work, "b": w.sam2}), ("/graph/entity/" + str(w.atlas), {}),
               ("/commitments", {"status": "all"}), ("/ask/suggestions", {}), ("/graph/suggestions", {}),
               ("/experts", {"q": "robotics demo", "mode": "lexical"}), ("/graph/version", {})]
    return routes


def test_every_read_route_answers_heads_only_and_never_hidden_nodes_or_services(world, client):
    w = world
    for path, params in read_routes(w):
        r = client.get(path, params=params)
        assert r.status_code == 200, (path, params, r.text)
        body = r.json()
        asked = {params.get("seed"), params.get("node"), params.get("a"), params.get("b")}
        if path.startswith("/graph/node/") and path.count("/") == 3:
            asked.add(int(path.rsplit("/", 1)[1]))
        ids = node_ids(body)
        assert not w.aliases & set(ids), (path, params, "another address of a person, not the person")
        # A hidden node or a service may come back only as the very node the request named.
        leaked = (w.hidden - asked) & set(ids)
        assert not leaked, (path, params, "hidden or service", leaked)
        for listing in (body.get("nodes"), body.get("results"), body.get("highlights"), body.get("people")) \
                if isinstance(body, dict) else ():
            if listing:
                listed = [x["id"] for x in listing]
                assert len(listed) == len(set(listed)), (path, params, "someone twice")


def test_topics_answer_heads_only_and_never_hidden_nodes_or_services(db, world, client):
    """Once the records have vectors to cluster, what you talk about with Sam, Ana and Bo names only heads (a topic's
    thread, its group chats), never a hidden node or a service, and pages through its records the same way."""
    from igneous.config import settings

    w = world
    for chunk, said in db.execute(text("SELECT id, text FROM chunks")).all():
        vector = [0.0] * 384
        vector[100], vector[{"Lunch": 1, "Crew": 2, "Acme": 3, "Re:": 3}.get(said.split()[0], 4 + chunk % 50)] = 0.6, 0.8
        db.execute(text("UPDATE chunks SET embedding = CAST(:v AS vector), embedding_model = :m WHERE id = :i"),
                   {"v": str(vector), "m": settings.embedding_model, "i": chunk})
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    found = 0
    for person in (w.sam2, w.ana, w.bo):
        body = client.get(f"/graph/node/{person}/topics").json()
        topics = body["lately"] + body["earlier"]
        found += len(topics)
        ids = set(node_ids(body))
        for topic in topics:
            page = client.get(f"/graph/node/{person}/topics/{topic['key']}/items", params={"limit": 50})
            assert page.status_code == 200 and len(page.json()["items"]) == topic["records"], page.text
            ids |= set(node_ids(page.json()))
        assert not w.aliases & ids, (person, "another address of a person, not the person")
        assert not (w.hidden - {person}) & ids, (person, "hidden or service")
    assert found >= 2  # Sam and the crew's days are topics to check, not an empty answer


def test_a_person_is_opened_and_shown_as_their_identity_head(world, client):
    w = world
    assert client.get(f"/graph/node/{w.sam2}").json()["id"] == w.sam
    assert client.get("/graph/view", params={"seed": w.me_work}).json()["seed"] == w.me
    why = client.get("/graph/explain", params={"a": w.me_work, "b": w.sam2}).json()
    assert (why["a"]["id"], why["b"]["id"]) == (w.me, w.sam)
    # The crew's eight messages and six one-on-one, from and to both addresses of each: one relationship.
    assert why["messages"] == 14
    # The one-on-one thread is the relationship, not a node to open: named, but no id.
    assert [(c["thread"], c["thread_id"], c["messages"]) for c in why["conversations"]] == [
        ("Robotics crew", w.crew, 8), ("Lunch", None, 6)]
    entity = client.get(f"/graph/entity/{w.atlas}").json()
    assert [(p["id"], p["items"]) for p in entity["people"] if p["name"] == "Sam Lee"] == [(w.sam, 8)]


def test_a_person_lists_their_other_identities_by_key_for_not_the_same_person(world, client, db):
    w = world
    assert client.get(f"/graph/node/{w.sam2}").json()["identities"] == [
        {"key": "sam.lee@b.test", "name": "Sam Lee", "own": False, "joins": []}]
    assert client.get(f"/graph/node/{w.me}").json()["identities"] == [
        {"key": "me@acme.test", "name": "Me Myself", "own": False, "joins": []}]
    assert client.get(f"/graph/node/{w.atlas}").json()["identities"] == []
    # An address your own identity signals join to you (your sent mail: graph/self_identity.py) is yours, whatever
    # else says so: it is marked, and offers no "not the same person".
    _edge(db, w.me_work, w.me, "SAME_AS", "self", signals=["gmail_sent"],
          why="the address your sent Gmail went out from")
    (mine,) = client.get(f"/graph/node/{w.me}").json()["identities"]
    assert (mine["key"], mine["own"]) == ("me@acme.test", True)
    assert [(j["with"], j["extractor"], j["why"], j["stated"]) for j in mine["joins"]] == [
        ("me", "self", "the address your sent Gmail went out from", True)]
    assert client.get(f"/graph/node/{w.sam}").json()["identities"][0]["own"] is False


def test_an_identity_says_why_it_is_the_person_with_the_records_its_link_cites(world, client, db):
    """Why is sam.lee@b.test Sam Lee? The link that joined them, what its match rests on, and the records it cites:
    on the person's panel, by key, and as the Why view's answer for the two identities, each end the identity itself.
    Only one node asked twice is a 422."""
    w = world
    link = _edge(db, w.sam, w.sam2, "SAME_AS", "er", confidence=0.7, why="the same name and 1 correspondent in common")
    cited = w["items"][:2]
    for item in cited:
        db.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :i, 'correspondent')"),
                   {"e": link, "i": item})
    (other,) = client.get(f"/graph/node/{w.sam}").json()["identities"]
    (join,) = other["joins"]
    assert (other["key"], join["with"], join["extractor"], join["why"]) == (
        "sam.lee@b.test", "sam@a.test", "er", "the same name and 1 correspondent in common")
    assert join["how"].startswith("Matched automatically") and not join["stated"]
    assert sorted(c["id"] for c in join["evidence"]) == sorted(cited)
    why = client.get("/graph/explain", params={"a": w.sam, "b": w.sam2}).json()
    assert why["same_person"] is True and why["path"] is None and why["messages"] == 0
    (direct,) = why["direct"]
    assert (direct["id"], direct["src"], direct["dst"], direct["src_key"], direct["dst_key"]) == (
        link, w.sam, w.sam2, "sam@a.test", "sam.lee@b.test")
    assert sorted(c["id"] for c in direct["evidence"]) == sorted(cited)
    assert client.get("/graph/explain", params={"a": w.sam, "b": w.sam}).status_code == 422


def test_a_suggestion_names_each_end_as_the_explorer_shows_it(world, client, db):
    """An unsure link from another address of a person is asked about the person; one about a hidden project or a
    service isn't asked at all."""
    w = world
    for a, b, kind, extractor in (("Person:ana@acme.test", "Person:sam.lee@b.test", "INTRODUCED", "relationship-history"),
                                  ("Person:sam@a.test", "Project:thread:secret", "INVOLVED_IN", "threads"),
                                  ("Person:alerts@bank.test", "Project:thread:atlas", "INVOLVED_IN", "threads")):
        db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, reason,
                                                      confidence, source)
                           VALUES (:a, :b, :t, :x, 'e1', 'unsure', 'the records don''t say', 0.5, 'model')"""),
                   {"a": a, "b": b, "t": kind, "x": extractor})
    answer = client.get("/graph/suggestions").json()
    assert [(x["edge"], x["src"], x["src_name"], x["dst"], x["dst_name"]) for x in answer["suggestions"]] == [
        (w.intro, w.ana, "Ana Ames", w.sam, "Sam Lee")]
    assert answer["total"] == 1 and "total" not in answer["suggestions"][0]
    # A page of them says how many there are in all.
    for person in (w.ana, w.bo):
        db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, reason,
                                                      confidence, source)
                           SELECT a.type || ':' || a.key, b.type || ':' || b.key, e.type, e.extractor, 'e2', 'unsure',
                                  'the records don''t say', 0.4, 'model'
                           FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
                           WHERE e.src = :p AND e.type = 'WORKED_AT'"""), {"p": person})
    page = client.get("/graph/suggestions", params={"limit": 1}).json()
    assert len(page["suggestions"]) == 1 and page["total"] == 3
    assert len(client.get("/graph/suggestions").json()["suggestions"]) == 3


def test_the_opening_view_shows_your_org_once_and_never_a_pair_you_rejected(world, client):
    w = world
    g = client.get("/graph/view").json()
    assert g["seed"] == w.me and g["empty"] is False
    ids = [n["id"] for n in g["nodes"]]
    # Acme is yours twice over (your resume, your own mail): one node, first in the ring.
    assert ids.count(w.acme) == 1 and ids[1] == w.acme
    assert {w.sam, w.ana, w.crew} <= set(ids)
    # You rejected the link between you and Bo: no spoke and no tie joins the two of you.
    assert all({e["src"], e["dst"]} != {w.me, w.bo} for e in g["edges"])
    expanded = client.get("/graph/expand", params={"seed": w.me, "node": w.crew, "visible": ids}).json()
    assert all({e["src"], e["dst"]} != {w.me, w.bo} for e in expanded["edges"])


def test_the_first_ring_weighs_your_organizations_by_how_much_they_are_your_life_now(world, client, db):
    """Acme, where you work now, leads the ring at full strength, and so does a school you left last month; a cafe you
    left two years ago fades from the day you left, like everything else, and comes after all of it."""
    w = world
    cafe = _node(db, "Organization", "org:old-cafe", "Old Cafe")
    school = _node(db, "Organization", "uni.test", "State University", kind="school")
    now = datetime.now(UTC)
    for org, props, start, end in (
            (cafe, {"roles": [{"title": "Barista", "start": "2022-09", "end": "2024-08"}]}, 1400, 800),
            (school, {"school": True, "roles": [{"title": "BS", "start": "2022", "end": "2026", "school": True}]}, 1400,
             30)):
        db.execute(text("""INSERT INTO edges (src, dst, type, props, extractor, valid_from, valid_to)
                           VALUES (:me, :o, 'WORKED_AT', CAST(:p AS jsonb), 'profile', :a, :b)"""),
                   {"me": w.me, "o": org, "p": json.dumps(props), "a": now - timedelta(days=start),
                    "b": now - timedelta(days=end)})
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    ring = client.get("/graph/view").json()["nodes"][1:]
    strength = {n["id"]: n["strength"] for n in ring}
    assert [n["id"] for n in ring[:2]] == [w.acme, school] and strength[w.acme] == 1.0 and strength[school] > 0.7
    assert cafe not in strength or (strength[cafe] < 0.01 and ring[-1]["id"] == cafe)


def test_a_pair_you_rejected_stays_out_under_another_address_and_after_a_merge(world, client, db):
    """You said Sam, by his other address, isn't in Atlas, and that Ana isn't in a thread since found to be Atlas: the
    explorer joins neither to Atlas, in the opening view or when Atlas is opened (the reading the derived stages
    write by, graph/derived.py)."""
    w = world
    db.execute(text("""INSERT INTO thread_registry (key, name, terms, status, merged_into) VALUES
                       ('thread:atlas', 'Atlas', '{Atlas}', 'active', NULL),
                       ('thread:atlas-v1', 'Atlas v1', '{Atlas}', 'merged', 'thread:atlas')"""))
    db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, source) VALUES
                       ('Person:sam.lee@b.test', 'Project:thread:atlas', 'INVOLVED_IN', 'threads', 'user', 'drop', 'user'),
                       ('Person:ana@acme.test', 'Project:thread:atlas-v1', 'INVOLVED_IN', 'threads', 'user', 'drop',
                        'user')"""))
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    out = {frozenset((w.sam, w.atlas)), frozenset((w.ana, w.atlas))}
    g = client.get("/graph/view").json()
    assert not out & {frozenset((e["src"], e["dst"])) for e in g["edges"]}
    opened = client.get("/graph/expand", params={"seed": w.me, "node": w.atlas, "visible": [w.me]}).json()
    assert not {w.sam, w.ana} & {n["id"] for n in opened["nodes"]}
    assert not out & {frozenset((e["src"], e["dst"])) for e in opened["edges"]}


def test_a_tie_goes_through_the_one_context_two_people_share(world, client, db):
    """Ana and Sam only ever write in the crew: the crew is how they know each other, so their line goes through it.
    Once they write to each other outside it, they are linked directly."""
    w = world

    def ties():
        g = client.get("/graph/view").json()
        return {(e["type"], frozenset((e["src"], e["dst"]))) for e in g["edges"]}
    before = ties()
    assert ("CORRESPONDS", frozenset((w.ana, w.sam))) not in before
    assert {("PART_OF", frozenset((w.ana, w.crew))), ("PART_OF", frozenset((w.sam, w.crew)))} <= before
    for i in range(4):
        a, b = (w.ana, w.sam2) if i % 2 else (w.sam, w.ana)
        _message(db, w, f"direct{i}", a, [b], f"Coffee {i}", 60 + i)
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    assert ("CORRESPONDS", frozenset((w.ana, w.sam))) in ties()


def test_opening_a_node_shows_at_least_a_few_connections(world, client, db):
    """A topic has no members of its own: it opens to what its records link to, a message standing for the group
    chat it is in."""
    w = world
    topic = _node(db, "Topic", "topic:robots", "Robots")
    for m in db.execute(text("""SELECT n.id FROM nodes n WHERE n.key IN ('gmail:crew1', 'gmail:crew2')""")).scalars():
        _edge(db, m, topic, "ABOUT", "llm-extract")
    got = client.get("/graph/expand", params={"seed": w.me, "node": topic, "visible": [w.me]}).json()
    ids = [n["id"] for n in got["nodes"]]
    assert len(ids) >= 3 and w.crew in ids and not set(ids) & (w.hidden | w.aliases | {w.me})
    assert all(n.get("nearby") for n in got["nodes"])  # a topic has nothing of its own: all of it is context


def test_a_node_opens_to_its_own_its_fill_ins_marked_and_never_to_what_it_is_part_of(world, client, db):
    """A group chat filed under Atlas, whose days are part of Atlas too, opens to its one member and fills in from its
    records, marked `nearby`, never with Atlas, however its records reach it. A folder opens to what it holds."""
    w = world
    chat = _node(db, "Thread", "thread:atlas-chat", "Atlas chat", conversational=True, hidden=False)
    _edge(db, chat, w.atlas, "PART_OF", "entities")
    for i in range(3):
        _message(db, w, f"atlas-chat{i}", w.ana, [w.me, w.bo], f"Atlas chat {i}", 60 + i, thread=chat, project=w.atlas)
    folder = _node(db, "Folder", "fs:atlas", "atlas")
    _edge(db, folder, w.atlas, "PART_OF", "entities")
    held = [_node(db, "Folder", "fs:atlas/notes", "notes"), _node(db, "File", "fs:atlas/plan.md", "plan.md"),
            _node(db, "File", "fs:atlas/demo.py", "demo.py")]
    for f in held:
        _edge(db, folder, f, "CONTAINS")
        _edge(db, f, w.atlas, "PART_OF", "threads")
    got = client.get("/graph/expand", params={"seed": w.me, "node": chat, "visible": []}).json()["nodes"]
    assert [n["id"] for n in got if not n.get("nearby")] == [w.ana]
    assert [n["id"] for n in got if n.get("nearby")] == [w.bo]  # who the chat's days went to
    opened = client.get("/graph/expand", params={"seed": w.me, "node": folder, "visible": []}).json()["nodes"]
    assert [n["id"] for n in opened] == held and not any(n.get("nearby") for n in opened)
    for node in (chat, folder, *held):
        nodes = client.get("/graph/expand", params={"seed": w.me, "node": node, "visible": []}).json()["nodes"]
        assert w.atlas not in [n["id"] for n in nodes], node


def test_every_edge_says_where_it_came_from(world, client, db):
    w = world
    _edge(db, w.me, w.atlas, "RELATED_TO", "user", why="my project")
    _edge(db, w.ana, w.atlas, "RELATED_TO", "agent:helper")
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    g = client.get("/graph/view").json()
    expanded = client.get("/graph/expand", params={"seed": w.me, "node": w.atlas, "visible": [w.me]}).json()
    for e in g["edges"] + expanded["edges"]:
        assert e["origin"] in ("stated", "derived", "user", "agent:helper"), e
        assert e["stated"] is (e["origin"] != "derived"), e
    spokes = [e for e in g["edges"] if e["src"] == w.me and e["type"] == "RELATED"]
    assert spokes and all(e["origin"] == "derived" and not e["stated"] for e in spokes)
    # A fact shows as itself, in place of the spoke: yours from the centre, an agent's when Atlas opens.
    assert [(e["type"], e["origin"]) for e in g["edges"] if {e["src"], e["dst"]} == {w.me, w.atlas}] == [
        ("RELATED_TO", "user")]
    assert w.ana in {n["id"] for n in expanded["nodes"]}
    assert [(e["type"], e["origin"]) for e in expanded["edges"] if {e["src"], e["dst"]} == {w.ana, w.atlas}] == [
        ("RELATED_TO", "agent:helper")]
    # Who is in the crew is read straight from who wrote there.
    ties = [e for e in g["edges"] if e["type"] == "PART_OF" and e["dst"] == w.crew]
    assert ties and all(e["origin"] == "stated" and e["stated"] for e in ties)
    links = client.get("/graph/explain", params={"a": w.me, "b": w.atlas}).json()["direct"]
    assert [(e["origin"], e["stated"], e["how"]) for e in links] == [("user", True, "You added this.")]
    inferred = client.get("/graph/explain", params={"a": w.ana, "b": w.atlas}).json()["direct"]
    by = {e["extractor"]: e for e in inferred}
    assert (by["agent:helper"]["origin"], by["agent:helper"]["stated"]) == ("agent:helper", True)
    assert by["agent:helper"]["how"] == "Added by helper."
    assert (by["threads"]["origin"], by["threads"]["stated"]) == ("derived", False)
    assert by["threads"]["how"] == "Suggested automatically from shared words and timing."  # its verdict: keep
    assert (by["threads"]["checked_by"], by["agent:helper"]["checked_by"]) == ("evidence", None)  # who checked it
    intro = client.get("/graph/explain", params={"a": w.ana, "b": w.sam}).json()["direct"]
    assert [(e["origin"], e["stated"]) for e in intro] == [("derived", False)]
    assert intro[0]["how"] == "Inferred from who wrote to whom, and when. Not checked yet."


def test_each_link_says_what_it_records(world, client, db):
    """An introduction names who introduced its two ends; a link to where someone worked or studied reads by what it
    records: a degree is studied, an address at a school's domain says only that you were there, a job is work."""
    w = world
    db.execute(text("UPDATE edges SET props = jsonb_build_object('introducer', CAST(:b AS bigint)) WHERE id = :e"),
               {"b": w.bo, "e": w.intro})
    uni = _node(db, "Organization", "uni.test", "State University", kind="school")
    _edge(db, w.me, uni, "WORKED_AT", "profile", school=True,
          roles=[{"title": "B.S. Computer Science", "start": "2022", "end": "2026", "school": True}])
    _edge(db, w.me_work, uni, "WORKED_AT", "organizations", why=["your address me@uni.test"], school=True)
    _edge(db, w.ana, uni, "WORKED_AT", "user")
    _edge(db, w.sam, uni, "WORKED_AT", "profile", roles=[{"title": "TA", "start": "2024"}, {"title": "B.S.",
                                                                                        "school": True}])
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    (intro,) = client.get("/graph/explain", params={"a": w.sam, "b": w.ana}).json()["direct"]
    assert (intro["relation"], intro["introducer"]) == ("was introduced to", {"id": w.bo, "name": "Bo Brown"})
    (dated,) = [x for e in client.get("/timeline", params={"a": w.sam, "b": w.ana}).json()["entries"]
                for x in e["links"] if x["type"] == "INTRODUCED"]
    assert dated["introducer"] == {"id": w.bo, "name": "Bo Brown"}
    said = lambda a, b: sorted((e["extractor"], e["relation"])  # noqa: E731
                               for e in client.get("/graph/explain", params={"a": a, "b": b}).json()["direct"])
    assert said(w.me, uni) == [("organizations", "was at"), ("profile", "studied at")]
    assert said(w.me, w.acme) == [("organizations", "worked at"), ("profile", "worked at")]
    assert said(w.ana, uni) == [("user", "worked or studied at")]
    assert said(w.sam, uni) == [("profile", "worked and studied at")]
    assert all(e["relation"] is None and e["introducer"] is None
               for e in client.get("/graph/explain", params={"a": w.ana, "b": w.atlas}).json()["direct"])


def test_the_why_view_counts_every_message_two_people_share(world, db):
    """Its count is the person panel's: every message, however many conversations hold them and however many it
    lists."""
    from igneous.graph import summary, traversal

    w = world
    why = traversal.explain(db, w.me, w.sam, limit=1)
    assert (why["messages"], why["conversation_count"], len(why["conversations"])) == (14, 2, 1)
    panel = {c["id"]: c["count"] for c in summary.gather(db, w.me)["connections"] if c["kind"] == "person"}
    assert panel[w.sam] == why["messages"]


def test_a_person_panel_says_where_they_stand_among_the_people_you_share_messages_with(world, db):
    """By the messages each shares with you, as their panels count them: Sam 14, Ana 10, Bo 8 (the bank is a service,
    and its mail hidden). The rank is a fact of the summary's own, never on your panel."""
    from igneous.graph import summary

    w = world
    assert summary.with_you(db) == {w.sam: 14, w.ana: 10, w.bo: 8}
    ana = summary.gather(db, w.ana)
    assert ana["stats"]["rank"] == {"place": 2, "of": 3}
    assert [c["count"] for c in ana["connections"] if c.get("you")] == [10]
    assert summary.gather(db, w.sam)["stats"]["rank"] == {"place": 1, "of": 3}
    assert "rank" not in summary.gather(db, w.me)["stats"]
    lines = summary.prompt_for(ana, frozenset({"gmail"}), [], {w.ana, w.me})[0].splitlines()
    assert "Rank by messages with you: 2nd of the 3 people you share messages with" in lines


def test_find_says_how_much_each_person_talks_with_you_whoever_the_centre_is(world, client):
    w = world
    mine = client.get("/graph/find", params={"q": "ana"}).json()["results"]
    from_sam = client.get("/graph/find", params={"q": "ana", "seed": w.sam2}).json()["results"]
    # The crew's eight messages and the two between you and Ana.
    assert [r["context"] for r in mine if r["id"] == w.ana] == ["10 messages with you"]
    # Centred on Sam, Ana still reads as what she shares with you: Sam's count (8) is never claimed as yours.
    assert [r["context"] for r in from_sam if r["id"] == w.ana] == ["10 messages with you"]
    you = client.get("/graph/find", params={"q": "me myself", "seed": w.sam2}).json()["results"]
    assert [r["context"] for r in you if r["id"] == w.me] == ["You"]
    assert [r["id"] for r in client.get("/graph/find", params={"q": "atl", "types": ["Project"]}).json()["results"]] \
        == [w.atlas]
    people = client.get("/graph/find", params={"q": "robotics", "types": ["Person", "Thread"]}).json()["results"]
    assert [(r["id"], r["type"]) for r in people] == [(w.crew, "Thread")]


@pytest.mark.parametrize(("path", "params"), [
    ("/graph/view", {"per": -20}), ("/graph/view", {"per": 0}), ("/graph/view", {"per": 21}),
    ("/graph/view", {"seed": 0}), ("/graph/expand", {"node": 0}), ("/graph/expand", {"node": 1, "k": 0}),
    ("/graph/expand", {"node": 1, "k": 21}), ("/graph/explain", {"a": 0, "b": 1}), ("/graph/find", {"q": ""}),
    ("/graph/find", {"q": "x" * 201}), ("/graph/find", {"q": "ab", "limit": 0}), ("/graph/find", {"q": "ab", "limit": 21}),
    ("/graph/find", {"q": "ab", "types": ["Message"]}), ("/graph/node/0", {}), ("/graph/node/0/summary", {}),
    ("/graph/node/1/sources", {"limit": 0}), ("/graph/node/1/sources", {"offset": -1}), ("/timeline", {"a": 0}),
    ("/graph/entity/0", {}), ("/items/0", {}),
])
def test_out_of_range_parameters_are_refused(client, path, params):
    assert client.get(path, params=params).status_code == 422


def test_unknown_ids_answer_404(world, client):
    w = world
    missing = 1_099_999
    for path, params in [("/graph/view", {"seed": missing}), ("/graph/expand", {"node": missing}),
                         ("/graph/expand", {"node": w.sam, "seed": missing}),
                         ("/graph/explain", {"a": w.me, "b": missing}), (f"/graph/node/{missing}", {}),
                         (f"/graph/node/{missing}/summary", {}), (f"/graph/node/{missing}/sources", {}),
                         ("/timeline", {"a": missing}), ("/graph/find", {"q": "sam", "seed": missing}),
                         (f"/graph/entity/{missing}", {})]:
        r = client.get(path, params=params)
        assert r.status_code == 404, (path, params, r.status_code)
    assert client.get("/graph/explain", params={"a": w.sam2, "b": w.sam2}).status_code == 422  # one node


def test_an_empty_graph_answers_with_why(db):
    client = TestClient(app)
    assert client.get("/graph/view").json() == {"seed": None, "nodes": [], "edges": [], "empty": True,
                                                "reason": "nothing_built"}
    # The owner alone, before anything links to them: nobody to open on yet.
    me = _node(db, "Person", "me", "Me", self=True)
    assert client.get("/graph/view").json()["reason"] == "nothing_built"
    other = _node(db, "Person", "pat@x.test", "Pat")
    assert client.get("/graph/view").json() == {"seed": None, "nodes": [], "edges": [], "empty": True,
                                                "reason": "no_owner"}
    # A centre you ask for always opens, even with nothing around it.
    g = client.get("/graph/view", params={"seed": other}).json()
    assert g["seed"] == other and [n["id"] for n in g["nodes"]] == [other] and g["empty"] is False
    db.execute(text("DELETE FROM nodes WHERE id = :i"), {"i": me})
    assert client.get("/graph/view").json()["reason"] == "no_owner"


def test_a_node_carries_only_the_metadata_a_client_may_see(world, client, db):
    w = world
    secret = {"from": [{"email": "a@x.test"}], "path": "home/secret.txt", "access_token": "TOKEN", "headers": "H",
              "account": "me@x.test", "fingerprint": "fp", "labels": ["INBOX"]}
    m = _message(db, w, "meta1", w.ana, [w.me], "With metadata", 50, meta=secret)
    body = client.get(f"/graph/node/{m}").json()
    assert body["source_item"]["meta"] == {"from": [{"email": "a@x.test"}], "labels": ["INBOX"]}
    for leak in ("TOKEN", "secret.txt", "fingerprint", "raw_meta", '"H"', "account"):
        assert leak not in json.dumps(body), leak
    assert body["source_item"]["text"].startswith("With metadata")
    # The account only picks which Gmail account the original opens in.
    assert body["source_item"]["open_url"] == "https://mail.google.com/mail/?authuser=me@x.test#all/meta1"


def test_dead_routes_are_gone():
    paths = TestClient(app).app.openapi()["paths"]
    for dead in ("/stats", "/decisions", "/relationships/history", "/graph/search", "/graph/subgraph",
                 "/graph/people", "/graph/network", "/graph/node/{node_id}/evidence"):
        assert dead not in paths, dead
    for live in ("/graph/view", "/graph/expand", "/graph/explain", "/graph/find", "/graph/node/{node_id}",
                 "/graph/node/{node_id}/summary", "/graph/node/{node_id}/sources", "/graph/node/{node_id}/topics",
                 "/timeline"):
        assert live in paths, live


def test_names_are_labels_not_rewrites_of_ids_and_links(world, client, db):
    """A phone number reads as its contact in a label; ids, keys and links keep their digits."""
    w = world
    pat = _node(db, "Person", "+16145551234", "+16145551234")
    card = _node(db, "Person", "pat@x.test", "Pat Contact", named_by="contacts")
    db.execute(text("INSERT INTO canonical VALUES (:a, :h), (:h, :h)"), {"a": pat, "h": card})
    stranger = _node(db, "Person", "+19995550000", "+19995550000")
    ref = "18c0ffee12345678901234"
    m = _message(db, w, ref, pat, [w.me], "Call +16145551234 or +19995550000", 52, meta={"account": "me@x.test"})
    _edge(db, m, stranger, "RECEIVED")
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    assert client.get(f"/graph/node/{pat}").json()["name"] == "Pat Contact"
    assert client.get(f"/graph/node/{stranger}").json()["name"] == "···0000"
    assert client.get(f"/graph/node/{stranger}").json()["key"] == "+19995550000"
    card_ = next(c for c in client.get(f"/graph/node/{m}/sources").json()["items"] if c["id"] == w["items"][-1])
    assert card_["open_url"].endswith(f"#all/{ref}")  # a Gmail id with a digit run is a link, not a number
    assert card_["snippet"].startswith("Call Pat Contact or +19995550000")  # text names known numbers only


def test_the_timeline_names_counterparts_as_the_explorer_does(world, client, monkeypatch):
    """The local API names every counterpart (a message by its subject); what an outside model may see of it is the
    MCP tool's to decide (test_mcp_policy.py)."""
    from igneous import llm

    w = world
    monkeypatch.setattr(llm.settings, "llm_sources", "")
    entries = client.get("/timeline", params={"a": w.ana}).json()["entries"]
    assert {e["counterpart"]["name"] for e in entries if e["counterpart"]["type"] == "Message"} >= {"Acme plans"}
    people = [e["counterpart"] for e in entries if e["counterpart"]["type"] in ("Person", "Organization")]
    assert people and all(c["name"] for c in people)


def test_the_timeline_gives_each_date_as_it_was_written_west_of_utc(db, monkeypatch):
    """In Los Angeles, UTC midnight is the evening before. Tomás is a LinkedIn connection made on 2022-07-30, a
    date-only record: his link to his company reads that date, as its evidence does, through the API and the MCP tool.
    A role your LinkedIn states from January 2025 reads "2025-01", with no end while you hold it; his mail stays an
    instant; and the newest comes first, whichever each is."""
    import asyncio

    from pipeline_data import linkedin_profile, mail, put

    from igneous import llm, mcp_server, pipeline

    monkeypatch.setattr(llm.settings, "timezone", "America/Los_Angeles")
    monkeypatch.setattr(llm.settings, "llm_sources", "linkedin,gmail")  # what the MCP tool may name
    put(db, "linkedin", "connection/tomas-reyes", "Tomás Reyes", {
        "kind": "connection", "name": "Tomás Reyes", "company": "Harbor Street Coffee", "position": "Barista",
        "connected_on": "2022-07-30", "email": "tomas@harbor.test", "url": None, "date_only": True},
        datetime(2022, 7, 30, tzinfo=UTC), "Tomás Reyes, Barista at Harbor Street Coffee. Connected on 2022-07-30.")
    for i, (sender, to) in enumerate([("tomas@harbor.test", "sam@a.test"), ("sam@a.test", "tomas@harbor.test")]):
        mail(db, f"coffee{i}", sender, [to], "Coffee?", datetime(2023, 3, 4, 2 + i, tzinfo=UTC), thread="t-coffee")
    linkedin_profile(db, "Me Myself", [{"org": "Acme Robotics", "title": "Engineer", "start": "2025-01"}])
    db.commit()
    pipeline.run(db, ["spine", "self", "profile"])
    tomas, me, acme = (db.execute(text(sql)).scalar_one() for sql in (
        "SELECT id FROM nodes WHERE type = 'Person' AND name = 'Tomás Reyes'",
        "SELECT id FROM nodes WHERE COALESCE((props->>'self')::bool, false)",
        "SELECT id FROM nodes WHERE type = 'Organization' AND name = 'Acme Robotics'"))
    client = TestClient(app)
    entries = client.get("/timeline", params={"a": tomas}).json()["entries"]
    assert [[x["type"] for x in e["links"]] for e in entries] == [["RECEIVED"], ["SENT"], ["MEMBER_OF"]]  # newest first
    *mail_, member = (e["interval"] for e in entries)
    assert [(datetime.fromisoformat(m["from"]), datetime.fromisoformat(m["to"])) for m in mail_] == [
        (datetime(2023, 3, 4, h, tzinfo=UTC),) * 2 for h in (3, 2)]
    assert member == {"from": "2022-07-30", "to": "2022-07-30"} == {
        k: entries[-1]["provenance"]["evidence"]["occurred_at"] for k in ("from", "to")}
    told = json.loads(asyncio.run(mcp_server.server.call_tool("timeline", {"node_id": tomas})).content[0].text)
    assert [e["interval"]["from"][:10] for e in told["entries"]] == ["2023-03-04", "2023-03-04", "2022-07-30"]
    assert told["entries"][-1]["interval"] == member
    (role,) = client.get("/timeline", params={"a": me, "b": acme}).json()["entries"]
    assert role["interval"] == {"from": "2025-01", "to": None}


def test_why_two_strangers_are_linked_goes_around_hubs_and_hidden_nodes(db, monkeypatch):
    """With nothing in common, two people are joined by the shortest route through nodes that may be shown, never
    through a hub (more links than PATH_FANOUT), however many of the route's edges reach it."""
    from igneous.graph import traversal

    monkeypatch.setattr(traversal, "PATH_FANOUT", 3)
    ann, bea = (_node(db, "Person", f"{n}@x.test", n.title()) for n in ("ann", "bea"))
    hub = _node(db, "Organization", "hub.test", "Hub Corp")
    for p in (ann, bea, *(_node(db, "Person", f"p{i}@x.test", f"Pat{i} Lee") for i in range(2))):
        _edge(db, p, hub, "WORKED_AT", "organizations")  # four links where three is the most a route passes
    secret = _node(db, "Project", "project:secret", "Secret", hidden=True)
    club = _node(db, "Project", "project:club", "Book club")
    for p in (ann, bea):
        _edge(db, p, secret, "INVOLVED_IN", "entities")
        _edge(db, p, club, "INVOLVED_IN", "entities")
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    why = traversal.explain(db, ann, bea)
    assert why["messages"] == 0 and why["direct"] == []
    assert [(hop["from"], hop["to"]) for hop in why["path"]] == [(ann, club), (club, bea)]


def _expanded(client, seed, node, visible) -> tuple[set[int], dict[frozenset, list[dict]]]:
    """What opening `node` adds (node ids) and draws ({pair: its lines}), with `visible` on screen."""
    got = client.get("/graph/expand", params={"seed": seed, "node": node, "visible": visible}).json()
    lines: dict[frozenset, list[dict]] = {}
    for e in got["edges"]:
        lines.setdefault(frozenset((e["src"], e["dst"])), []).append(e)
    return {n["id"] for n in got["nodes"]}, lines


def test_opening_a_project_links_its_people_already_on_screen_once(world, client):
    """Atlas's people are on screen already: opening Atlas adds neither, and links it to both, as its panel lists them.
    Opened from Sam, Atlas's line to Sam is the one Sam's opening drew: one line per pair, whichever end was opened."""
    w = world
    added, lines = _expanded(client, w.me, w.atlas, [w.me, w.sam, w.ana])
    assert not {w.sam, w.ana} & added
    assert [e["type"] for e in lines[frozenset((w.atlas, w.sam))]] == ["RELATED"]
    assert [e["type"] for e in lines[frozenset((w.atlas, w.ana))]] == ["RELATED"]
    added_by_sam, from_sam = _expanded(client, w.me, w.sam2, [w.me])
    assert w.atlas in added_by_sam
    assert [e["id"] for e in from_sam[frozenset((w.sam, w.atlas))]] == \
        [e["id"] for e in lines[frozenset((w.atlas, w.sam))]]
    # A member's part in a group is drawn once, as their part in it, never also as a generic line.
    added, crew = _expanded(client, w.me, w.crew, [w.me])
    assert {w.sam, w.ana, w.bo} <= added
    assert all([e["type"] for e in crew[frozenset((w.crew, p))]] == ["PART_OF"] for p in (w.sam, w.ana, w.bo))


def _project(db, key, name, records, days, **props) -> int:
    start = T0 + timedelta(days=10)
    return _node(db, "Project", key, name, records=records, start=start.isoformat(),
                 end=(start + timedelta(days=days)).isoformat(), **props)


def _stands_for(db, org, thread):
    """`org` stands for `thread` (graph/backbone.py), as the backbone writes it."""
    db.execute(text("UPDATE nodes SET props = props || jsonb_build_object('thread', CAST(:t AS bigint)) WHERE id = :o"),
               {"t": thread, "o": org})
    db.execute(text("UPDATE nodes SET props = props || jsonb_build_object('org', CAST(:o AS bigint)) WHERE id = :t"),
               {"t": thread, "o": org})


def test_opening_a_school_shows_every_class_it_holds_and_cuts_only_a_stray(world, client, db):
    """Nine classes of a term each are under the school: none is cut because its siblings are bigger. A thread of
    three records over a week is still cut for its size."""
    w = world
    school = _node(db, "Organization", "org:state-u", "State University")
    own = _node(db, "Project", "backbone:org:state-u", "State University", derived="backbone", kind="organization")
    _stands_for(db, school, own)
    classes = [_project(db, f"thread:c{n}", f"CS {300 + i} class", n, 100)
               for i, n in enumerate((77, 72, 65, 56, 55, 44, 36, 34, 19))]
    stray = _project(db, "thread:stray", "Stray", 3, 6)
    for c in [*classes, stray]:
        _edge(db, c, own, "PART_OF", "backbone")
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    added, lines = _expanded(client, w.me, school, [w.me])
    assert added == set(classes)
    assert all([e["type"] for e in lines[frozenset((c, school))]] == ["PART_OF"] for c in classes)
    # One of them on screen already: linked by its place under the school, never added again.
    added, lines = _expanded(client, w.me, school, [w.me, classes[-1]])
    assert added == set(classes[:-1])
    assert [e["type"] for e in lines[frozenset((classes[-1], school))]] == ["PART_OF"]


def test_an_organizations_own_thread_is_the_organization_wherever_it_shows(world, client, db):
    """Acme stands for the thread of how you were hired there (graph/backbone.py). Opening Ana, who took part in it,
    links her to Acme and never draws the thread beside it; centred on her, the thread is Acme too. Acme's panel names
    the thread with its dates, and Acme's records include the thread's."""
    w = world
    hiring = _project(db, "thread:hiring", "Acme · Jan-Feb", 12, 40, derived="threads", kind="thread")
    _stands_for(db, w.acme, hiring)
    _edge(db, w.ana, hiring, "INVOLVED_IN", "threads", verdict="keep", items=4)
    offer = _message(db, w, "offer", w.ana, [w.me], "Your offer", 44, project=hiring)
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    added, lines = _expanded(client, w.me, w.ana, [w.me, w.acme])
    assert hiring not in added and w.acme not in added
    assert frozenset((w.ana, w.acme)) in lines
    added, _lines = _expanded(client, w.me, w.ana, [w.me])
    assert hiring not in added
    centred = [n["id"] for n in client.get("/graph/view", params={"seed": w.ana}).json()["nodes"]]
    assert hiring not in centred and w.acme in centred
    acme = client.get(f"/graph/node/{w.acme}").json()
    assert (acme["own_thread"]["id"], acme["own_thread"]["name"]) == (hiring, "Acme · Jan-Feb")
    assert acme["own_thread"]["start"] < acme["own_thread"]["end"]
    item = db.execute(text("SELECT source_item_id FROM nodes WHERE id = :m"), {"m": offer}).scalar()
    sources = client.get(f"/graph/node/{w.acme}/sources", params={"limit": 50}).json()["items"]
    assert item in {c["id"] for c in sources}
    # The thread the backbone makes for an organization with none of its own (named like it) isn't named again.
    school = _node(db, "Organization", "org:state-u", "State University")
    own = _node(db, "Project", "backbone:org:state-u", "State University", derived="backbone", kind="organization")
    _stands_for(db, school, own)
    assert client.get(f"/graph/node/{school}").json()["own_thread"] is None


def test_a_group_chat_and_the_project_made_of_it_are_one_node(world, client, db):
    """The entities stage made a project of the crew's chat, named like it, with the chat in it. With the chat on
    screen, opening Sam links him to the chat and adds no project; with neither on screen, the chat comes in, not the
    project; with only the project on screen, the chat is drawn as it."""
    w = world
    made = _node(db, "Project", "project:robotics crew:1", "Robotics crew", derived="entities")
    _edge(db, w.crew, made, "PART_OF", "entities")
    _edge(db, w.sam2, made, "INVOLVED_IN", "entities", verdict="keep", items=5)
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    added, lines = _expanded(client, w.me, w.sam, [w.me, w.crew])
    assert not {made, w.crew} & added
    assert [e["type"] for e in lines[frozenset((w.sam, w.crew))]] == ["PART_OF"]
    added, _lines = _expanded(client, w.me, w.sam, [w.me])
    assert made not in added and w.crew in added
    added, lines = _expanded(client, w.me, w.sam, [w.me, made])
    assert not {made, w.crew} & added and frozenset((w.sam, made)) in lines


def test_find_tells_namesakes_apart(world, client, db):
    """Four Pat Does: one writes to you from Acme, one is a LinkedIn profile at a bank, one has only a mail
    provider's address, one an address at a domain no organization holds. Each row says what it can tell."""
    w = world
    pat = _node(db, "Person", "pat@acme.test", "Pat Doe")
    _edge(db, pat, w.acme, "WORKED_AT", "organizations")
    _message(db, w, "pat1", pat, [w.me], "Hello from Pat", 50)
    _message(db, w, "pat2", w.me, [pat], "Re: Hello from Pat", 51)
    bank = _node(db, "Organization", "org:beta-bank", "Beta Bank")
    profile = _node(db, "Person", "linkedin:pat-doe-9", "Pat Doe", named_by="linkedin")
    _edge(db, profile, bank, "MEMBER_OF", "linkedin")
    mail = _node(db, "Person", "pat.doe@gmail.com", "Pat Doe")
    lab = _node(db, "Person", "pdoe@lab.example.org", "Pat Doe")
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    rows = client.get("/graph/find", params={"q": "Pat Doe", "types": ["Person"]}).json()["results"]
    by = {r["id"]: (r["detail"], r["context"], r["org"]) for r in rows}
    assert by[pat] == ("Acme Robotics", "2 messages with you", w.acme)
    assert by[profile] == ("Beta Bank", "LinkedIn profile", bank)
    assert (by[mail], by[lab]) == ((None, "Person", None), ("lab.example.org", "Person", None))
    you = client.get("/graph/find", params={"q": "me myself"}).json()["results"]
    assert [(r["detail"], r["context"], r["org"]) for r in you if r["id"] == w.me] == [(None, "You", None)]


def test_jump_to_the_graph_and_the_panel_say_what_a_conversation_is(world, client, db):
    """Jump to and the pickers say what each conversation is and how many people take part in it; the graph and the
    panel say what it is the same way, as the MCP tools do: an email thread, a group chat, a chat, an AI chat, a code
    discussion."""
    w = world
    kinds = {"Email thread": {}, "Group chat": {"source": "imessage", "group": True},
             "Chat": {"source": "takeout_chat", "group": False}, "AI chat": {"source": "ai_chats", "tool": "claude"},
             "Code discussion": {"source": "github"}}
    threads = {}
    for i, (said, props) in enumerate(kinds.items()):
        t = threads[said] = _node(db, "Thread", f"thread:talk{i}", f"Talk about kinds {i}", **props)
        source = props.get("source", "gmail")
        _message(db, w, f"talk{i}", w.ana, [w.me], f"Talk {i}", 60 + i, thread=t, source=source)
        _message(db, w, f"talk{i}-re", w.me, [w.ana], f"Re: Talk {i}", 61 + i, thread=t, source=source)
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    found = client.get("/graph/find", params={"q": "talk about kinds"}).json()["results"]
    assert {r["id"]: r["context"] for r in found} == {t: f"{said} · 2 people" for said, t in threads.items()}
    crew = client.get("/graph/find", params={"q": "robotics crew"}).json()["results"]
    assert [r["context"] for r in crew if r["id"] == w.crew] == ["Email thread · 4 people"]
    for said, t in threads.items():
        assert client.get(f"/graph/node/{t}").json()["conversation"] == said
        assert client.get("/graph/view", params={"seed": t}).json()["nodes"][0]["conversation"] == said
    drawn = {n["id"]: n.get("conversation") for n in client.get("/graph/view").json()["nodes"]}
    assert (drawn[w.crew], drawn[w.ana]) == ("Email thread", None)
    assert client.get(f"/graph/node/{w.ana}").json()["conversation"] is None


def test_a_message_you_got_reads_as_received_by_you(world, client, db):
    """A message runs to whoever got it (RECEIVED, from the message to the person): read from its source, the link says
    the message "was received by" you, never that it received you."""
    w = world
    club = _node(db, "Thread", "thread:club", "Book club", conversational=True, hidden=False)
    _message(db, w, "club1", w.ana, [w.me], "Book club: next title", 60, thread=club)
    db.execute(text("UPDATE graph_version SET version = version + 1"))
    path = client.get("/graph/explain", params={"a": w.me, "b": club}).json()["path"]
    got = [(e["src_name"], e["relation"], e["dst_name"]) for e in path if e["type"] == "RECEIVED"]
    assert got == [("Book club: next title", "was received by", "Me Myself")]
