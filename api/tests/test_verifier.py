"""The verifier judges each claim as it is made, on its evidence: an introduction names its introducer, a
group chat or a class is judged with its own records, only the verdicts the model gave are stored, a changed prompt
judges again, and a link its record settles (a chat member, an attendee) needs no model. An unsure link is asked once
more of the strong model, and becomes a suggestion whose answer is a label. Whether two identities are one person is
the strong model's to judge, on what ties them."""
import json
import re
from datetime import UTC, datetime, timedelta

import life_threads
import pytest
from conftest import API
from fastapi.testclient import TestClient
from life_threads import at, trips  # noqa: F401
from pipeline_data import local_models  # noqa: F401
from sqlalchemy import text

from igneous import llm, pipeline
from igneous.graph import backbone, verify
from igneous.main import app

T0 = datetime(2025, 9, 1, tzinfo=UTC)


class Judge:
    """A model for the verifier: every edge it is asked about gets `answer(index, model)` ((verdict, confidence)),
    or the answers `numbers(n)` picks; every call is recorded as (system, prompt, model)."""

    def __init__(self, answer=lambda i, model: ("keep", 0.9), numbers=None):
        self.answer, self.numbers, self.calls = answer, numbers or (lambda n: range(n)), []

    def __call__(self, system, user, schema, model=None, **_options):
        self.calls.append((system, user, model))
        n = len(re.findall(r"^### Edge \d+$", user, re.M))
        return {"edges": [{"edge": i, "verdict": self.answer(i, model)[0], "confidence": self.answer(i, model)[1],
                           "reason": "as the records show"} for i in self.numbers(n)]}, {}


def item(s, source: str, ref: str, title: str, body: str, when: datetime) -> int:
    return s.execute(text("""INSERT INTO source_items (source, external_id, content_hash, title, body_text, occurred_at)
                             VALUES (:s, :e, :e, :t, :b, :w) RETURNING id"""),
                     {"s": source, "e": ref, "t": title, "b": body, "w": when}).scalar_one()


def node(s, type_: str, key: str, name: str, props: dict | None = None, source_item: int | None = None) -> int:
    return s.execute(text("""INSERT INTO nodes (type, key, name, props, source_item_id)
                             VALUES (:t, :k, :n, CAST(:p AS jsonb), :i) RETURNING id"""),
                     {"t": type_, "k": key, "n": name, "p": json.dumps(props or {}), "i": source_item}).scalar_one()


def edge(s, src: int, dst: int, type_: str, extractor: str = "spine", props: dict | None = None,
         source_item: int | None = None, when: datetime | None = None) -> int:
    return s.execute(text("""INSERT INTO edges (src, dst, type, props, extractor, extractor_version, source_item_id,
                                                valid_from)
                             VALUES (:a, :b, :t, CAST(:p AS jsonb), :x, '1', :i, :w) RETURNING id"""),
                     {"a": src, "b": dst, "t": type_, "p": json.dumps(props or {}), "x": extractor, "i": source_item,
                      "w": when}).scalar_one()


def mail(s, ref: str, sender: int, to: list[int], subject: str, body: str, when: datetime) -> tuple[int, int]:
    """A gmail record and its Message node, sent by `sender` to `to`, whose headers name each of them as the spine
    records it (spine_node_support)."""
    sid = item(s, "gmail", ref, subject, body, when)
    m = node(s, "Message", f"gmail:{ref}", subject, source_item=sid)
    edge(s, sender, m, "SENT", source_item=sid, when=when)
    for r in to:
        edge(s, m, r, "RECEIVED", source_item=sid, when=when)
    s.execute(text("""INSERT INTO spine_node_support (node_id, source_item_id, name, rank)
                      SELECT id, :sid, name, 3 FROM nodes WHERE id = ANY(:ids) ON CONFLICT DO NOTHING"""),
              {"sid": sid, "ids": [sender, *to]})
    return sid, m


def verdicts(s) -> dict[tuple[str, str], tuple[str, str, str]]:
    return {(a, b): (v, src, ev.split(":")[0]) for a, b, v, src, ev in s.execute(text(
        "SELECT src_key, dst_key, verdict, source, evidence FROM edge_verdicts ORDER BY 1, 2"))}


@pytest.fixture
def intros(db, monkeypatch):
    """Ida writes to Bo and Cy together (then to Bo and Di): two introductions she made, in opted-in mail."""
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    me = node(db, "Person", "me", "Mo Self", {"self": True})
    ida, bo, cy, di = (node(db, "Person", f"{n.lower()}@x.test", f"{n} {last}")
                       for n, last in (("Ida", "Kim"), ("Bo", "Berg"), ("Cy", "Cole"), ("Di", "Diaz")))
    for ref, other in (("intro-cy", cy), ("intro-di", di)):
        sid, _m = mail(db, ref, ida, [bo, other, me], "You two should meet", "Bo, meet my friend. You both climb.",
                       T0)
        edge(db, bo, other, "INTRODUCED", "relationship-history", {"introducer": ida, "derived": True},
             source_item=sid, when=T0)
    return {"ida": ida, "bo": bo, "cy": cy, "di": di}


def test_an_introduction_is_judged_as_one_naming_its_introducer(db, intros, monkeypatch):
    judge = Judge()
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    [(system, prompt, _model)] = judge.calls
    assert "A and B were introduced to each other by the introducer" in system
    assert "A = Person 'Bo Berg'; B = Person 'Cy Cole'; introducer = 'Ida Kim'" in prompt


def test_a_verdict_is_judged_again_when_the_prompt_changes_and_never_otherwise(db, intros, monkeypatch):
    judge = Judge()
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    verify.run(db, log=None)
    assert len(judge.calls) == 1
    claim = ("INTRODUCED", "relationship-history")
    monkeypatch.setitem(verify.CLAIMS, claim, verify.CLAIMS[claim] + " (they had never written to each other)")
    verify.run(db, log=None)
    assert len(judge.calls) == 2


def test_only_the_verdicts_the_model_gave_are_stored_and_an_answer_that_misnumbers_its_edges_is_discarded(
        db, intros, monkeypatch):
    def asked(call) -> list[str]:
        return re.findall(r"B = Person '(\w+)", call[1])

    judge = Judge(numbers=lambda n: [0])  # answers the first edge of the batch only
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    assert asked(judge.calls[0]) == ["Cy", "Di"] and list(verdicts(db)) == [("Person:bo@x.test", "Person:cy@x.test")]
    judge.numbers = lambda n: [5]  # an edge the batch doesn't have
    verify.run(db, log=None)
    assert asked(judge.calls[1]) == ["Di"] and len(verdicts(db)) == 1
    judge.numbers = lambda n: [0]
    verify.run(db, log=None)
    assert asked(judge.calls[2]) == ["Di"] and len(verdicts(db)) == 2


def test_an_unsure_link_is_asked_once_of_the_strong_model_and_your_answer_to_it_is_a_label(db, intros, monkeypatch):
    judge = Judge(answer=lambda i, model: ("unsure", 0.5))
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    assert [m is None for _s, _p, m in judge.calls] == [False, True]  # the cheap model, then the strong one
    verify.run(db, log=None)
    assert len(judge.calls) == 2  # once per evidence change
    client = TestClient(app)
    suggested = client.get("/graph/suggestions").json()["suggestions"]
    assert {(s["src_name"], s["dst_name"]) for s in suggested} == {("Bo Berg", "Cy Cole"), ("Bo Berg", "Di Diaz")}
    answer = client.post("/graph/edge/confirm", json={"edge": suggested[0]["edge"]}).json()
    assert answer["applied"] == "now"
    assert len(client.get("/graph/suggestions").json()["suggestions"]) == 1
    assert ("keep", "user", "user") in verdicts(db).values()
    # New evidence for the other link: asked again, cheap model first.
    other = suggested[1]["edge"]
    sid = item(db, "gmail", "intro-di-2", "Climbing Saturday?", "Bo and Di, still on for Saturday?", T0)
    db.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :s, 'follow-up')"),
               {"e": other, "s": sid})
    verify.run(db, log=None)
    assert [m is None for _s, _p, m in judge.calls[2:]] == [False, True]


def test_a_class_is_judged_against_its_school_with_its_own_records(db, monkeypatch):
    """A class you took while at a school, run without the school's email (the professor writes from a personal
    address): the link to the school carries the class's records from your dates there, and the verifier reads them."""
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    me = node(db, "Person", "me", "Mo Self", {"self": True})
    school = node(db, "Organization", "state.edu", "State University", {"named_by": "profile"})
    db.execute(text("""INSERT INTO edges (src, dst, type, props, extractor, valid_from, valid_to)
                       VALUES (:m, :o, 'WORKED_AT', '{"school": true}', 'profile', :a, :b)"""),
               {"m": me, "o": school, "a": datetime(2023, 9, 1, tzinfo=UTC), "b": datetime(2027, 5, 1, tzinfo=UTC)})
    prof = node(db, "Person", "kim.prof@mail.test", "Ida Kim")
    cls = node(db, "Project", "thread:cs401", "CS 401", {"derived": "threads", "kind": "class", "records": 3,
                                                         "start": T0.isoformat(),
                                                         "end": (T0 + timedelta(days=90)).isoformat()})
    for i in range(3):
        sid, m = mail(db, f"hw{i}", prof, [me], f"CS 401 homework {i + 1}",
                      f"Homework {i + 1} for CS 401 at State University is posted.", T0 + timedelta(days=30 * i))
        edge(db, m, cls, "PART_OF", "threads", source_item=sid)
    backbone.run(db, log=None)
    link = db.execute(text("""SELECT e.id, count(ev.id) FROM edges e JOIN nodes o ON o.id = e.dst
                              LEFT JOIN edge_evidence ev ON ev.edge_id = e.id
                              WHERE e.src = :c AND e.extractor = 'backbone' AND o.name = 'State University'
                              GROUP BY e.id"""), {"c": cls}).one()
    assert link[1] == 3
    judge = Judge()
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    [prompt] = [p for system, p, _m in judge.calls if "was done at or for this organization or school" in system]
    assert "A = Project 'CS 401'; B = Project 'State University'" in prompt and "CS 401 homework 3" in prompt
    assert verdicts(db)[("Project:thread:cs401", "Project:backbone:state.edu")][:2] == ("keep", "model")


@pytest.mark.usefixtures("trips")
def test_a_group_chat_about_a_thread_is_judged_as_one_with_its_own_records(db, monkeypatch):

    for d in range(3):
        life_threads._chat_day(db, "chat-plan", "Portland planning", ["+15550000001", "+15550000002"], at(50 + d),
                               f"Portland: who books the car? ({d})")
    db.commit()
    seen = []

    def model(system, user, schema, **options):
        seen.append((system, user))
        return life_threads.model(system, user, schema, **options)

    monkeypatch.setattr(llm, "structured", model)
    pipeline.run(db)
    asked = [(system, block) for system, user in seen for block in user.split("### Edge ")
             if "A = Thread 'Portland planning'" in block]
    assert len(asked) == 1
    system, block = asked[0]
    assert "this group chat or calendar series (A) is about this thread" in system
    assert block.count("[imessage, ") == 3 and "who books the car" in block


@pytest.mark.usefixtures("trips")
def test_a_record_that_only_shows_a_project_going_on_is_judged_as_its_evidence_after_every_other_link(db, monkeypatch):
    """A search during the trip is the trip's evidence, and one naming the friends' group chat while it is active is
    the chat's Project's: the verifier judges each under its own claim, after the links people see (who went, what is
    part of what), so a run that runs out of budget has spent it on those first."""
    from pipeline_data import put

    put(db, "takeout_activity", "activity/search/portland", "Search activity", {"product": "Search"}, at(64),
        "[21:02] Searched for portland food carts")
    put(db, "takeout_activity", "activity/search/crew", "Search activity", {"product": "Search"}, at(70),
        "[22:40] Searched for road crew playlist")
    db.commit()
    monkeypatch.setattr(llm.settings, "llm_sources", life_threads.SOURCES + ",takeout")
    systems = []

    def model(system, user, schema, **options):
        if "edges" in schema["properties"]:
            systems.append(system)
        return life_threads.model(system, user, schema, **options)

    monkeypatch.setattr(llm, "structured", model)
    monkeypatch.setattr(llm.settings, "llm_workers", 1)  # one call at a time: they are made in the order planned
    pipeline.run(db)
    claims = ["(A) shows that this thread of the person's life (B) happened",
              "this record (A) shows this project (B) going on"]
    asked = [i for i, system in enumerate(systems) if any(c in system for c in claims)]
    assert [any(c in systems[i] for i in asked) for c in claims] == [True, True]
    assert asked == list(range(len(systems) - len(asked), len(systems)))  # the last calls of the run
    assert verify.claim_of({"type": "RELATED_TO", "extractor": "threads", "src_type": "Person"}) == \
        ("RELATED_TO", "threads")  # a person who talked about it is no evidence


@pytest.mark.usefixtures("trips")
def test_a_link_its_record_settles_needs_no_model(db, monkeypatch):
    """Nothing opted in: the people in a trip's group chat took part in it, as the chat itself lists them."""
    monkeypatch.setattr(llm.settings, "llm_sources", "")
    pipeline.run(db)
    rows = db.execute(text("""
        SELECT a.key, e.props->>'verdict', e.props->>'verified_by' FROM edges e JOIN nodes a ON a.id = e.src
        JOIN nodes p ON p.id = e.dst WHERE e.type = 'INVOLVED_IN' AND p.name LIKE 'Portland%' ORDER BY 1""")).all()
    assert ("+15550000001", "keep", "evidence") in rows and ("+15550000002", "keep", "evidence") in rows


def test_a_split_you_made_teaches_the_identity_judge(db, monkeypatch):
    """"Not the same person" is your own SAME_AS verdict whatever proposed the pair (extractor 'user'): the identity
    judge sees it among your corrections when it judges another pair."""
    from igneous.graph import corrections

    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    me = node(db, "Person", "me", "Mo Self", {"self": True})
    sam_a, sam_b, pat_a, pat_b = (node(db, "Person", key, name) for key, name in (
        ("sam@a.test", "Sam Lee"), ("sam@b.test", "Sam Lee"), ("pat@a.test", "Pat Doe"), ("pat@b.test", "Pat Doe")))
    for i, person in enumerate((sam_a, sam_b, pat_a, pat_b)):
        mail(db, f"hello-{i}", person, [me], "Hello", "Good to hear from you.", T0 + timedelta(days=i))
    kim_a, kim_b = (node(db, "Person", key, "Kim Ro") for key in ("kim@a.test", "kim@b.test"))
    for i, person in enumerate((kim_a, kim_b)):
        mail(db, f"kim-{i}", person, [me], "Hi", "Hi again.", T0 + timedelta(days=10 + i))
    edge(db, sam_a, sam_b, "SAME_AS", "er")
    corrections.split(db, pat_a, pat_b)
    corrections.link(db, "Person:kim@a.test", "Person:kim@b.test", "SAME_AS",
                     {"why": "you said they are the same person"})  # "Same person as", as the inspector records it
    judge = Judge()
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    [prompt] = [user for system, user, _model in judge.calls if "the same human" in system]
    assert "- Pat Doe -> Pat Doe: drop (you said they are not the same person)" in prompt
    assert "- Kim Ro -> Kim Ro: keep (you said they are the same person)" in prompt
    assert "A: " in prompt and "sam@a.test" in prompt  # the pair being judged


def test_a_same_person_link_is_judged_by_the_strong_model_on_what_ties_the_two(db, monkeypatch):
    """Sam's work and home addresses: whether they are one person is the strong model's to judge (its drop keeps them
    apart through any others), from each one's mail and how it signs, and what the two have in common (a
    correspondent, a record the home address sent the work one, a subject), under instructions that drop the link
    only on records that show two people."""
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    me = node(db, "Person", "me", "Mo Self", {"self": True})
    work, home = (node(db, "Person", key, "Sam Lee") for key in ("sam@work.test", "sam.lee@home.test"))
    ana, bo = (node(db, "Person", f"{n.lower()}@x.test", f"{n} Ames") for n in ("Ana", "Bo"))
    mail(db, "w1", work, [ana, bo, me], "Budget review", "Numbers attached.\n\nSam Lee\nFinance, Work Co", T0)
    mail(db, "w2", ana, [work], "Re: Budget review", "Thanks, Sam.", T0 + timedelta(days=1))
    mail(db, "h1", home, [ana, work], "Budget review", "One more number from home.\nSam\n\n> Numbers attached.",
         T0 + timedelta(days=40))
    link = edge(db, work, home, "SAME_AS", "er")
    judge = Judge()
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    [(system, prompt, model)] = judge.calls
    assert model is None  # the strong model, from the start
    assert "Drop only when the records show two people" in system and "Be strict" not in system
    assert ("A: 'Sam Lee' (sam@work.test): 1 sent, 2 received, 2025-09 to 2025-10; writes with 2 people: Ana Ames "
            "(2), Bo Ames (1); subjects: Budget review (3); signs its mail \"...Numbers attached. Sam Lee Finance, "
            "Work Co\"\nB: 'Sam Lee' (sam.lee@home.test): 1 sent, 0 received, 2025-10; writes with 1 person: Ana Ames "
            "(1); subjects: Budget review; signs its mail \"...One more number from home. Sam\"\n"
            "In common: 1 correspondent (Ana Ames); 1 record both are on (A wrote to B on 0, B to A on 1); 1 subject "
            "(Budget review)") in prompt
    assert verdicts(db) == {("Person:sam@work.test", "Person:sam.lee@home.test"): ("keep", "model", "strong")}
    judge.answer = lambda i, model: ("drop", 0.9)
    mail(db, "h2", home, [bo], "Lunch", "Lunch Friday?", T0 + timedelta(days=41))  # new evidence: judged again
    verify.run(db, log=None)
    assert [m for _s, _p, m in judge.calls[1:]] == [None]
    assert verdicts(db)[("Person:sam@work.test", "Person:sam.lee@home.test")] == ("drop", "model", "strong")
    assert db.execute(text("SELECT count(*) FROM edges_dropped WHERE id = :e"), {"e": link}).scalar() == 1


def test_a_correction_keeps_the_verdict_it_replaced_and_the_labels_score_each_stage(db, intros, monkeypatch):
    """"This is wrong" on one introduction the verifier kept and "This is right" on the other: each keeps the
    verifier's verdict as its prior, a second correction doesn't replace it, and the labels report the stage's precision
    and the verifier's (eval/labels_eval.py)."""
    from igneous.graph import corrections

    monkeypatch.syspath_prepend(str(API / "eval"))
    import labels_eval

    monkeypatch.setattr(llm, "structured", Judge())
    verify.run(db, log=None)
    verify.apply_verdicts(db)
    links = dict(db.execute(text("""SELECT b.key, e.id FROM edges e JOIN nodes b ON b.id = e.dst
                                    WHERE e.type = 'INTRODUCED' ORDER BY b.key""")).all())
    corrections.reject(db, links["cy@x.test"])
    corrections.confirm(db, links["di@x.test"])
    priors = {b: (v, pv, ps) for b, v, pv, ps in db.execute(text("""
        SELECT dst_key, verdict, prior_verdict, prior_source FROM edge_verdicts WHERE type = 'INTRODUCED'"""))}
    assert priors == {"Person:cy@x.test": ("drop", "keep", "model"), "Person:di@x.test": ("keep", "keep", "model")}
    verify.record_correction(db, "Person:bo@x.test", "Person:di@x.test", "INTRODUCED", "relationship-history", "keep")
    assert db.execute(text("""SELECT prior_source FROM edge_verdicts WHERE dst_key = 'Person:di@x.test'""")).scalar() \
        == "model"  # still the verifier's, not your earlier word
    out = labels_eval.score(db)
    assert out["claims"] == {"INTRODUCED/relationship-history": {
        "labels": 2, "right": 1, "wrong": 1, "precision": 0.5, "prior": {"keep": {"right": 1, "wrong": 1}}}}
    assert out["summary"] == {"labels": 2, "right": 1, "wrong": 1, "precision": 0.5,
                              "verifier": {"kept": 2, "kept_right": 1, "precision": 0.5}}


def test_an_unsure_verdict_under_an_organizations_earlier_key_is_suggested(db, monkeypatch):
    """The verifier's unsure verdict on a link, recorded while its organization had another key, is asked about the
    link as it is keyed now."""
    ana = node(db, "Person", "ana@acme.test", "Ana Ames")
    acme = node(db, "Organization", "acme.test", "Acme")
    link = edge(db, ana, acme, "WORKED_AT", "organizations", {"derived": True})
    db.execute(text("INSERT INTO organization_keys (key, org_key) VALUES ('acme-old.test', 'acme.test')"))
    db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, reason,
                                                  confidence, source)
                       VALUES ('Person:ana@acme.test', 'Organization:acme-old.test', 'WORKED_AT', 'organizations', 'e1',
                               'unsure', 'the records don''t say', 0.5, 'model')"""))
    answer = TestClient(app).get("/graph/suggestions").json()
    assert [(x["edge"], x["src_name"], x["dst_name"], x["reason"]) for x in answer["suggestions"]] == [
        (link, "Ana Ames", "Acme", "the records don't say")]


def test_identities_merged_by_score_are_split_only_by_a_confident_drop(db):
    a, b = (node(db, "Person", k, "Sam Lee") for k in ("sam@a.test", "sam@b.test"))
    edge(db, a, b, "SAME_AS", "er")
    from igneous.graph.resolve import refresh_canonical
    refresh_canonical(db)

    def drop(confidence: float) -> None:
        db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, confidence,
                                                      source)
                           VALUES ('Person:sam@a.test', 'Person:sam@b.test', 'SAME_AS', 'er', 'd', 'drop', :c, 'model')
                           ON CONFLICT (src_key, dst_key, type, extractor) DO UPDATE SET confidence = :c"""),
                   {"c": confidence})
        verify.apply_verdicts(db)

    drop(0.7)
    assert db.execute(text("SELECT count(*) FROM canonical")).scalar() == 2
    drop(0.9)
    assert db.execute(text("SELECT count(*) FROM canonical")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM edges_dropped WHERE type = 'SAME_AS'")).scalar() == 1


def test_a_dropped_link_you_keep_comes_back_citing_the_records_it_cited(db):
    """Entity resolution's links cite their records through evidence rows, with none of their own. The verifier drops
    two of Sam's, and "This is right" brings each back citing the records it cited, so no link stands in the graph
    citing none (`igneous check-graph`'s link_cites_no_record). One whose every cited record is gone stays dropped."""
    from igneous.graph.invariants import uncited_violations

    me = node(db, "Person", "me", "Mo Self", {"self": True})
    sam, home, school = (node(db, "Person", key, "Sam Lee")
                         for key in ("sam@work.test", "sam.lee@home.test", "slee@school.test"))
    records = {who: mail(db, f"m-{who}", who, [me], "Budget", "Numbers attached.", T0)[0] for who in (sam, home)}
    card = item(db, "vcard", "card/sam", "Sam Lee", "slee@school.test", T0)  # cited, then deleted
    links = {other: edge(db, sam, other, "SAME_AS", "er") for other in (home, school)}
    cites = [(links[home], records[sam], "src"), (links[home], records[home], "dst"), (links[school], card, "dst")]
    db.execute(text("""INSERT INTO edge_evidence (edge_id, source_item_id, kind, detail)
                       VALUES (:e, :i, 'name', jsonb_build_object('side', CAST(:side AS text)))"""),
               [{"e": e, "i": i, "side": side} for e, i, side in cites])
    for other in ("Person:sam.lee@home.test", "Person:slee@school.test"):
        db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, confidence,
                                                      source)
                           VALUES ('Person:sam@work.test', :b, 'SAME_AS', 'er', 'd', 'drop', 0.9, 'model')"""),
                   {"b": other})
    verify.apply_verdicts(db)
    assert db.execute(text("SELECT count(*) FROM edges WHERE type = 'SAME_AS'")).scalar() == 0
    db.execute(text("DELETE FROM source_items WHERE id = :i"), {"i": card})
    for other in ("Person:sam.lee@home.test", "Person:slee@school.test"):
        verify.record_correction(db, "Person:sam@work.test", other, "SAME_AS", "er", "keep")
    verify.apply_verdicts(db)
    assert db.execute(text("SELECT source_item_id, kind, detail->>'side' FROM edge_evidence WHERE edge_id = :e "
                           "ORDER BY 1"), {"e": links[home]}).all() == [(records[sam], "name", "src"),
                                                                        (records[home], "name", "dst")]
    assert db.execute(text("SELECT props ? 'cited' FROM edges WHERE id = :e"), {"e": links[home]}).scalar() is False
    assert db.execute(text("SELECT count(*) FROM edges WHERE id = :e"), {"e": links[school]}).scalar() == 0
    assert [v for v in uncited_violations(db) if v.edge_id in links.values()] == []


def _two_addresses(db) -> dict:
    """Sam's work and home addresses, each with mail of its own, joined by entity resolution's link citing one record
    naming each, as resolve writes it, and dropped by the model with confidence: {work, home, link, records}."""
    me = node(db, "Person", "me", "Mo Self", {"self": True})
    work, home = (node(db, "Person", key, "Sam Lee") for key in ("sam@work.test", "sam.lee@home.test"))
    records = {who: mail(db, f"m-{who}", who, [me], "Budget", "Numbers attached.\nSam", T0)[0] for who in (work, home)}
    link = edge(db, work, home, "SAME_AS", "er")
    db.execute(text("""INSERT INTO edge_evidence (edge_id, source_item_id, kind, detail)
                       VALUES (:e, :w, 'name', '{"side": "src"}'), (:e, :h, 'name', '{"side": "dst"}')"""),
               {"e": link, "w": records[work], "h": records[home]})
    from igneous.graph.resolve import refresh_canonical
    refresh_canonical(db)
    return {"work": work, "home": home, "link": link, "records": records}


def _stale_drop(db, evidence: str = "made under other instructions") -> None:
    db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, confidence,
                                                  reason, source)
                       VALUES ('Person:sam@work.test', 'Person:sam.lee@home.test', 'SAME_AS', 'er', :d, 'drop', 0.9,
                               'no recorded communication', 'model')
                       ON CONFLICT (src_key, dst_key, type, extractor) DO UPDATE SET evidence = EXCLUDED.evidence,
                           verdict = 'drop', confidence = 0.9, source = 'model'"""), {"d": evidence})


def _one_person(db, pair: dict) -> bool:
    return db.execute(text("""SELECT COALESCE((SELECT canonical_id FROM canonical WHERE node_id = :a), :a)
                                     = COALESCE((SELECT canonical_id FROM canonical WHERE node_id = :b), :b)"""),
                      {"a": pair["work"], "b": pair["home"]}).scalar()


def test_a_same_person_link_dropped_under_other_instructions_is_judged_again_and_comes_back_when_kept(db, monkeypatch):
    """Entity resolution never proposes a pair the checker dropped again, so the checker judges such a dropped link
    again itself, as it judges a live one: when what its verdict was made on changed, within the run's budget, never
    when the drop is yours. Kept, the link comes back citing its records, and the two are one person again."""
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    pair = _two_addresses(db)
    _stale_drop(db)
    verify.apply_verdicts(db)
    assert not _one_person(db, pair) and db.execute(text("SELECT count(*) FROM edges_dropped")).scalar() == 1
    judge = Judge(answer=lambda i, model: ("keep", 0.9))
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None, budget=0)
    assert judge.calls == [] and not _one_person(db, pair)  # no call left this run: it waits
    stats = verify.run(db, log=None)
    [(system, prompt, model)] = judge.calls
    assert stats["dropped"] == 1 and model is None and "the same human" in system
    assert "A: 'Sam Lee' (sam@work.test)" in prompt and "B: 'Sam Lee' (sam.lee@home.test)" in prompt
    assert _one_person(db, pair) and db.execute(text("SELECT count(*) FROM edges_dropped")).scalar() == 0
    assert db.execute(text("SELECT source_item_id, detail->>'side' FROM edge_evidence WHERE edge_id = :e ORDER BY 1"),
                      {"e": pair["link"]}).all() == [(pair["records"][pair["work"]], "src"),
                                                     (pair["records"][pair["home"]], "dst")]
    verify.run(db, log=None)
    assert len(judge.calls) == 1  # judged on what it would be judged on now: never again until that changes
    # Dropped again under these instructions, it stays dropped: nothing it was judged on has changed.
    judge.answer = lambda i, model: ("drop", 0.9)
    monkeypatch.setitem(verify.CLAIMS, ("SAME_AS", "er"), verify.CLAIMS[("SAME_AS", "er")] + ", the very same human")
    verify.run(db, log=None)
    verify.run(db, log=None)
    assert len(judge.calls) == 2 and not _one_person(db, pair)
    # Your "not the same person" on it is never judged again.
    verify.record_correction(db, "Person:sam@work.test", "Person:sam.lee@home.test", "SAME_AS", "er", "drop")
    monkeypatch.setitem(verify.CLAIMS, ("SAME_AS", "er"), verify.CLAIMS[("SAME_AS", "er")] + ", truly")
    judge.answer = lambda i, model: ("keep", 0.9)
    verify.run(db, log=None)
    assert len(judge.calls) == 2 and not _one_person(db, pair)


def test_a_same_person_link_dropped_before_its_records_were_kept_comes_back_citing_each_identitys_name(db, monkeypatch):
    """A link the checker dropped before a dropped link kept the records it cited: kept when judged again, it comes back
    citing what its match reads, the record that names each identity (graph/resolve.py `naming_records`)."""
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    pair = _two_addresses(db)
    _stale_drop(db)
    verify.apply_verdicts(db)
    db.execute(text("UPDATE edges_dropped SET props = props - 'cited'"))  # as such a database holds it
    monkeypatch.setattr(llm, "structured", Judge(answer=lambda i, model: ("keep", 0.9)))
    verify.run(db, log=None)
    assert _one_person(db, pair)
    assert db.execute(text("SELECT source_item_id, kind, detail->>'side' FROM edge_evidence WHERE edge_id = :e "
                           "ORDER BY 1"), {"e": pair["link"]}).all() == [
        (pair["records"][pair["work"]], "name", "src"), (pair["records"][pair["home"]], "name", "dst")]


def test_a_dropped_link_to_a_profile_no_opted_in_record_holds_is_judged_as_it_was_live(db, monkeypatch):
    """Only mail is opted in. Dana's LinkedIn profile appears in no opted-in record, so a prompt may name it only as one
    of Dana's identities, which it no longer is once the checker drops the link. The dropped link is named and
    described as the graph would be with it, as it was judged while live: judged again under other instructions, its
    profile by kind and never by its slug, and back when kept."""
    from igneous.graph.resolve import refresh_canonical
    from igneous.graph.spine import RANK_LINKEDIN

    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    me = node(db, "Person", "me", "Mo Self", {"self": True})
    dana = node(db, "Person", "dana@school.test", "Dana Kimura")
    profile = node(db, "Person", "linkedin:dana-kimura-wq41", "Dana Kimura", {"named_by": "linkedin"})
    sent, _m = mail(db, "d1", dana, [me], "Lisbon", "See you in Lisbon.\nDana Kimura", T0)
    card = item(db, "linkedin", "connections/dana", "Dana Kimura", "Dana Kimura, Lakeshore University", T0)
    db.execute(text("""INSERT INTO spine_node_support (node_id, source_item_id, name, rank)
                       VALUES (:n, :i, 'Dana Kimura', :r)"""), {"n": profile, "i": card, "r": RANK_LINKEDIN})
    link = edge(db, dana, profile, "SAME_AS", "er")
    db.execute(text("""INSERT INTO edge_evidence (edge_id, source_item_id, kind, detail)
                       VALUES (:e, :d, 'name', '{"side": "src"}'), (:e, :p, 'name', '{"side": "dst"}')"""),
               {"e": link, "d": sent, "p": card})
    refresh_canonical(db)
    db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, confidence,
                                                  source)
                       VALUES ('Person:dana@school.test', 'Person:linkedin:dana-kimura-wq41', 'SAME_AS', 'er',
                               'made under other instructions', 'drop', 0.95, 'model')"""))
    verify.apply_verdicts(db)
    assert db.execute(text("SELECT count(*) FROM canonical")).scalar() == 0
    judge = Judge()
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    [(_system, prompt, model)] = judge.calls
    assert model is None and "B: 'Dana Kimura' (a LinkedIn profile): no records shared with you" in prompt
    assert "wq41" not in prompt
    assert db.execute(text("SELECT count(*) FROM edges WHERE id = :e"), {"e": link}).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM canonical")).scalar() == 2


def test_a_link_is_judged_on_what_it_rests_on_and_a_one_off_event_as_a_record(db, monkeypatch):
    """Dana is linked to her school because she writes from its domain: the judge reads the reason the stage gave, the
    address included (an opted-in record carries it), and the school's domain, so a chat about climbing that she
    writes from her school address isn't read as nothing about the school. A project is placed under the internship
    your resume says was spent on it: the judge reads the resume from the role to the project it names further on. A
    one-off event during a trip is judged as one of the trip's records, not as a chat or series about it, and a
    record about a class is the class's whoever it is from."""
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    me = node(db, "Person", "me", "Mo Self", {"self": True})
    dana = node(db, "Person", "dkimura@lakeshore.test", "Dana Kimura")
    sid, _m = mail(db, "c1", dana, [me], "Lakeshore climbing", "Bouldering at six?", T0)
    named, _m = mail(db, "u1", me, [dana], "Room change", "Lakeshore University moved the seminar.", T0)
    school = node(db, "Organization", "lakeshore.test", "Lakeshore University",
                  {"kind": "school", "domains": ["lakeshore.test"]}, named)
    edge(db, dana, school, "WORKED_AT", "organizations", {"why": ["wrote with you from dkimura@lakeshore.test"]},
         source_item=sid)
    resume = item(db, "gmail", "r1", "Resume", "Northwind Robotics - Software Engineering Intern, Jan 2025 - present. "
                  "Part-time during the school year, full-time in summer 2025, on the telemetry pipeline that carries "
                  "every reading off the Heron sampling boats. " + "Earlier work. " * 40, T0)
    role = node(db, "Project", "backbone:northwind/intern", "Software Engineering Intern", {"kind": "role"}, resume)
    heron = node(db, "Project", "thread:heron", "Heron field trials", {"kind": "project", "terms": ["Heron"]}, resume)
    edge(db, heron, role, "PART_OF", "backbone",
         {"why": "what you wrote about your Software Engineering Intern role (Jan 2025 - present) names Heron"},
         source_item=resume)
    judge = Judge()
    monkeypatch.setattr(llm, "structured", judge)
    verify.run(db, log=None)
    [member] = [prompt for system, prompt, _model in judge.calls if "was a member of this organization" in system]
    assert "B = Organization 'Lakeshore University' (school; its addresses are at lakeshore.test)" in member
    assert "Proposed because: wrote with you from dkimura@lakeshore.test" in member
    [placed] = [prompt for system, prompt, _model in judge.calls if "was done in this role" in system]
    assert "Proposed because: what you wrote about your Software Engineering Intern role" in placed
    assert "Software Engineering Intern, Jan 2025" in placed and "Heron sampling boats" in placed
    one_off = {"type": "PART_OF", "extractor": "threads", "src_type": "Event", "src_series": False}
    assert verify.claim_of(one_off) == ("PART_OF", "threads")
    assert verify.claim_of({**one_off, "src_series": True}) == ("PART_OF", "threads", "group")
    assert "whoever it is from" in verify.system(("PART_OF", "threads"))
