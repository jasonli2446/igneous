"""The thread registry keeps a found thread found: a failed or missing judgment never rejects a candidate, a
thread named without the model is judged once its records may be read, the model budget goes only to what is new,
merged threads keep every record, and a thread whose row or org is gone leaves the graph. Seeds and resume terms
match whole names, never part of a word or a generic word. Without the model a thread is named by the months it is
shown with (a class by its term, which mail weeks later doesn't move), and a friend's first name makes none."""
from datetime import datetime, timedelta

import life_threads
import pytest
from life_threads import ME, at, life, trips  # noqa: F401
from pipeline_data import local_models, put  # noqa: F401
from sqlalchemy import text

from igneous import llm, pipeline
from igneous.graph import derived_invariants, threads


def project(s, name: str) -> int | None:
    return s.execute(text("SELECT id FROM nodes WHERE type = 'Project' AND name = :n"), {"n": name}).scalar()


def thread_names(s) -> list[str]:
    return sorted(s.execute(text("""SELECT name FROM nodes WHERE type = 'Project'
                                    AND props->>'derived' = 'threads'""")).scalars())


def records(s, nid: int) -> set[int]:
    return set(s.execute(text("""SELECT n.source_item_id FROM edges e JOIN nodes n ON n.id = e.src
                                 WHERE e.dst = :p AND e.type = 'PART_OF' AND n.source_item_id IS NOT NULL"""),
                         {"p": nid}).scalars())


def test_the_people_on_a_threads_shared_files_took_part_but_not_someone_who_may_only_read_them(db):
    """Owning, editing, commenting on or sharing one of a thread's Drive files is direct evidence of taking part, by
    the strongest role on any of them; reading one isn't, and neither you nor a service is a participant."""
    def person(key: str, props: str = "{}") -> int:
        return db.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES ('Person', :k, :k, CAST(:p AS jsonb))
                                  RETURNING id"""), {"k": key, "p": props}).scalar_one()

    def drive_file(ref: str, people: list[tuple[str, str]]) -> int:
        meta = {"people": [{"email": e, "name": "", "role": r} for e, r in people]}
        put(db, "drive", f"me@x.test/{ref}", ref, meta)
        return db.execute(text("SELECT id FROM source_items WHERE external_id = :e"), {"e": f"me@x.test/{ref}"}).scalar()

    rafael, dana, hannah, ana, bot = (person(k) for k in ("rafael@x.test", "dana@x.test", "hannah@x.test",
                                                          "ana@x.test", "alerts@x.test"))
    person("me", '{"self": true}')
    db.execute(text("UPDATE nodes SET props = '{\"kind\": \"service\"}' WHERE id = :b"), {"b": bot})
    spec = drive_file("spec", [("rafael@x.test", "commenter"), ("dana@x.test", "modified"), ("ana@x.test", "reader"),
                               ("me", "writer"), ("alerts@x.test", "writer")])
    notes = drive_file("notes", [("rafael@x.test", "owner"), ("hannah@x.test", "shared")])
    assert threads._participants(db, [spec, notes]) == {  # each cites the files it is on, newest first
        rafael: ("owns its shared files", [notes, spec]), dana: ("edits its shared files", [spec]),
        hannah: ("shared its files with you", [notes])}
    assert ana not in threads._participants(db, [spec])


@pytest.mark.usefixtures("life")
def test_a_trips_travellers_cite_the_days_of_its_group_chat_they_wrote_in(db):
    """Who went on a trip comes from its group chat, so each traveller's link cites that chat's days, the ones they
    wrote in, and is settled by them without a model."""
    pipeline.run(db)
    rows = db.execute(text("""
        SELECT p.name, e.props->>'why', array_agg(DISTINCT si.source), bool_and(si.title LIKE 'Road crew%'),
               (SELECT ev.props->>'verified_by' FROM edges ev WHERE ev.id = e.id)
        FROM edges e JOIN nodes p ON p.id = e.src JOIN nodes t ON t.id = e.dst
        JOIN edge_evidence x ON x.edge_id = e.id JOIN source_items si ON si.id = x.source_item_id
        WHERE t.name = 'Portland trip' AND e.type = 'INVOLVED_IN'
        GROUP BY p.name, e.id, e.props->>'why' ORDER BY p.name""")).all()
    assert [r[0] for r in rows] == ["Ana Ames", "Bo Berg"]
    assert all(why.startswith("in the group chat where it was planned") and sources == ["imessage"] and chat_only
               and checked == "evidence" for _name, why, sources, chat_only, checked in rows)


@pytest.mark.usefixtures("life")
def test_an_agent_reads_who_settled_a_travellers_link_and_what_each_of_a_trips_conversations_is(db):
    """Through the MCP tools: a traveller's link is settled by its own records (the trip's group chat), which it cites;
    the trip's sources are those of its records, mail and chat among them; each conversation is named for what it
    is."""
    import asyncio
    import json

    from igneous import mcp_server

    def call(tool: str, **args) -> dict:
        result = asyncio.run(mcp_server.server.call_tool(tool, args))
        assert not result.is_error, result.content[0].text
        return json.loads(result.content[0].text)

    pipeline.run(db)
    trip = project(db, "Portland trip")
    ana = db.execute(text("SELECT id FROM nodes WHERE key = 'ana@pals.test'")).scalar_one()
    (link,) = [x for x in call("why_connected", a=ana, b=trip)["direct_links"] if x["type"] == "INVOLVED_IN"]
    assert (link["checked"], link["checked_by"]) == ("keep", "its own records")
    assert link["reason"].startswith("in the group chat where it was planned")
    assert link["evidence"] and {r["source"] for r in link["evidence"]} == {"imessage"}
    opened = call("open_node", node_id=trip)
    assert {"gmail", "imessage", "gcal", "drive"} <= set(opened["activity"]["sources"])
    kinds = {n["name"]: n["type"] for n in opened["contains"] if n["category"] == "Groups"}
    assert kinds.get("Road crew") == "Group chat" and kinds.get("Portland hotel options") == "Email thread"


@pytest.mark.usefixtures("trips")
def test_a_failed_judgment_writes_no_row_and_the_candidate_is_judged_on_a_later_run(db, monkeypatch):
    def down(system, user, schema, **options):
        if "defining_terms" in schema["properties"]:
            raise RuntimeError("the model is down")
        return life_threads.model(system, user, schema, **options)

    monkeypatch.setattr(llm, "structured", down)
    pipeline.run(db)
    assert db.execute(text("SELECT count(*) FROM thread_registry")).scalar() == 0
    assert thread_names(db) == []
    monkeypatch.setattr(llm, "structured", life_threads.model)
    pipeline.run(db)
    assert thread_names(db) == ["Lisbon trip", "Portland trip"]


@pytest.mark.usefixtures("trips")
def test_a_thread_named_without_the_model_is_judged_once_its_records_may_be_read_unless_you_named_it(db, monkeypatch):
    from fastapi.testclient import TestClient

    from igneous.main import app

    monkeypatch.setattr(llm.settings, "llm_sources", "")  # nothing opted in: named by its term and month
    pipeline.run(db)
    named = {n.split(" · ")[0]: project(db, n) for n in thread_names(db)}
    assert sorted(named) == ["Lisbon", "Portland"] and all(" · " in n for n in thread_names(db))
    TestClient(app).post(f"/graph/entity/{named['Lisbon']}/rename", json={"name": "Winter getaway"})
    monkeypatch.setattr(llm.settings, "llm_sources", life_threads.SOURCES)
    pipeline.run(db)
    assert thread_names(db) == ["Portland trip", "Winter getaway"]
    assert (project(db, "Portland trip"), project(db, "Winter getaway")) == (named["Portland"], named["Lisbon"])
    assert db.execute(text("SELECT name, judged FROM thread_registry ORDER BY name")).all() == [
        ("Lisbon · Dec 2025", False), ("Portland trip", True)]


@pytest.mark.usefixtures("trips")
def test_the_judgment_budget_goes_only_to_new_candidates(db, monkeypatch):
    """With room for one judgment per run, the first run judges one trip and leaves the other waiting (no row); the
    next run spends nothing on the known trip, and judges the other."""
    monkeypatch.setattr(threads, "JUDGE_BUDGET", 1)
    pipeline.run(db)
    assert thread_names(db) == ["Portland trip"]
    assert db.execute(text("SELECT name FROM thread_registry")).scalars().all() == ["Portland trip"]
    pipeline.run(db)
    assert thread_names(db) == ["Lisbon trip", "Portland trip"]


@pytest.mark.usefixtures("trips")
def test_two_threads_found_to_be_one_keep_every_record_on_later_runs(db):
    """A thread found twice (the trip, and its group chat with the photos shared weeks later, under two keys) is
    merged: the chat's row becomes a facet of the trip and finds its own records by its own terms and window, so the
    trip holds both on every later run, with the other name as one alias."""
    for i in range(3):
        life_threads._mail(db, f"photos{i}", "cy@pals.test", [ME, "fay@pals.test"], f"Wanderers photo album {i}",
                           at(258 + i), "more pictures from our wanderings")
    db.execute(text("""
        INSERT INTO thread_registry (key, name, kind, terms, span_start, span_end, status, origin, judged) VALUES
            ('thread:lisbon', 'Lisbon trip', 'trip', '{Lisbon}', :a, :b, 'active', 'burst', true),
            ('thread:wanderers', 'lisbon-trip', 'trip', '{Wanderers}', :c, :d, 'active', 'burst', true)
    """), {"a": at(185), "b": at(207), "c": at(193), "d": at(260)})
    db.commit()
    lisbon, wanderers = (set(db.execute(text(f"""SELECT id FROM source_items
                                                   WHERE title ILIKE '%{t}%' OR body_text ILIKE '%{t}%'""")).scalars())
                         for t in ("lisbon", "wanderers"))
    pipeline.run(db)
    trip = project(db, "Lisbon trip")
    assert project(db, "lisbon-trip") is None and records(db, trip) == lisbon | wanderers
    for _ in range(2):
        pipeline.run(db)
        assert project(db, "Lisbon trip") == trip and records(db, trip) == lisbon | wanderers
        assert db.execute(text("SELECT props->'aliases' FROM nodes WHERE id = :t"), {"t": trip}).scalar() \
            == ["lisbon-trip"]
    assert db.execute(text("SELECT status, merged_into FROM thread_registry WHERE key = 'thread:wanderers'")
                         ).one() == ("merged", "thread:lisbon")


@pytest.mark.usefixtures("trips")
def test_a_name_you_gave_a_thread_names_the_thread_it_is_found_to_be(db):
    """A thread you renamed while it stood on its own is found to be the same as another: your name names the one it
    went into, which lists that rename so it can be undone there, and a name you give that one itself wins."""
    from fastapi.testclient import TestClient

    from igneous.main import app

    db.execute(text("""
        INSERT INTO thread_registry (key, name, kind, terms, span_start, span_end, status, origin, judged) VALUES
            ('thread:lisbon', 'Lisbon trip', 'trip', '{Lisbon}', :a, :b, 'active', 'burst', true),
            ('thread:wanderers', 'lisbon-trip', 'trip', '{Wanderers}', :c, :d, 'active', 'burst', true)
    """), {"a": at(185), "b": at(207), "c": at(193), "d": at(260)})
    db.execute(text("INSERT INTO overrides (op, node_keys, value) VALUES ('rename', '{Project:thread:wanderers}', "
                    "'Winter getaway') RETURNING id"))
    db.commit()
    pipeline.run(db)
    trip = project(db, "Winter getaway")
    assert trip is not None and project(db, "lisbon-trip") is None
    client = TestClient(app)
    [shown] = client.get(f"/graph/entity/{trip}").json()["corrections"]
    assert (shown["op"], shown["value"]) == ("rename", "Winter getaway")
    client.post(f"/graph/entity/{trip}/rename", json={"name": "Lisbon with Cy"})
    assert project(db, "Lisbon with Cy") == trip
    assert [c["value"] for c in client.get(f"/graph/entity/{trip}").json()["corrections"]] == ["Lisbon with Cy"]


def rejecting(term: str):
    """The synthetic life's model, except that it judges the candidate sharing `term` not a thread."""
    def model(system, user, schema, **options):
        out, usage = life_threads.model(system, user, schema, **options)
        if "defining_terms" in schema["properties"] and user.startswith(f"Shared terms: {term}"):
            out = {**out, "keep": False}
        return out, usage
    return model


@pytest.mark.usefixtures("trips")
def test_a_thread_judged_not_one_gives_back_what_was_found_to_be_the_same_thing(db, monkeypatch):
    """Two threads under one name are one without the model: the trip, named without it by its term and months, and
    its group chat with the photos shared weeks later, which a model once named the same. Once the model may read the
    trip it says it is no thread, and the chat stands on its own again with its own records."""
    for i in range(3):
        life_threads._mail(db, f"photos{i}", "cy@pals.test", [ME, "fay@pals.test"], f"Wanderers photo album {i}",
                           at(258 + i), "more pictures from our wanderings")
    db.execute(text("""
        INSERT INTO thread_registry (key, name, kind, terms, span_start, span_end, status, origin, judged) VALUES
            ('thread:lisbon', 'Lisbon', 'thread', '{Lisbon}', :a, :b, 'active', 'burst', false),
            ('thread:wanderers', 'Lisbon · Dec 2025', 'trip', '{Wanderers}', :c, :d, 'active', 'burst', true)
    """), {"a": at(185), "b": at(207), "c": at(193), "d": at(260)})
    db.commit()
    monkeypatch.setattr(llm.settings, "llm_sources", "")
    pipeline.run(db)
    assert db.execute(text("SELECT merged_into FROM thread_registry WHERE key = 'thread:wanderers'")).scalar() \
        == "thread:lisbon"
    monkeypatch.setattr(llm.settings, "llm_sources", life_threads.SOURCES)
    monkeypatch.setattr(llm, "structured", rejecting("Lisbon"))
    pipeline.run(db)
    assert db.execute(text("""SELECT key, status, merged_into FROM thread_registry WHERE key IN
                              ('thread:lisbon', 'thread:wanderers') ORDER BY key""")).all() == [
        ("thread:lisbon", "rejected", None), ("thread:wanderers", "active", None)]
    wanderers = db.execute(text("SELECT id FROM nodes WHERE key = 'thread:wanderers'")).scalar_one()
    assert len(records(db, wanderers)) == 9  # its chat's six days and the three photo mails


@pytest.mark.usefixtures("trips")
def test_a_thread_judged_not_one_leaves_the_folders_that_joined_it_to_the_entities_stage(db, monkeypatch):
    """The threads stage alone judges a thread no thread: a folder that had joined it (the entities stage's registry row,
    which has no terms) is never made a thread of its own, which nothing could build; the entities stage places the
    folder again when it runs."""
    from igneous.graph import derived_invariants

    db.execute(text("""
        INSERT INTO thread_registry (key, name, kind, terms, span_start, span_end, status, origin, judged) VALUES
            ('thread:lisbon', 'Lisbon · Dec 2025', 'thread', '{Lisbon}', :a, :b, 'active', 'burst', false),
            ('project:lisbon:1', 'Lisbon', NULL, '{}', NULL, NULL, 'merged', 'entities', false)
    """), {"a": at(185), "b": at(207)})
    db.execute(text("UPDATE thread_registry SET merged_into = 'thread:lisbon' WHERE key = 'project:lisbon:1'"))
    db.commit()
    monkeypatch.setattr(llm, "structured", rejecting("Lisbon"))
    pipeline.run(db, ["threads"])
    assert db.execute(text("SELECT status FROM thread_registry WHERE key = 'thread:lisbon'")).scalar() == "rejected"
    assert db.execute(text("SELECT status FROM thread_registry WHERE key = 'project:lisbon:1'")).scalar() == "merged"
    assert "joined_row_unmerged" not in {v.code for v in derived_invariants.check(db)}
    pipeline.run(db)  # no folder is about the trip any more: its row goes
    assert db.execute(text("SELECT count(*) FROM thread_registry WHERE origin = 'entities'")).scalar() == 0


@pytest.mark.usefixtures("trips")
def test_a_thread_you_merged_another_into_is_kept_whatever_the_judge_says(db, monkeypatch):
    from fastapi.testclient import TestClient

    from igneous.main import app

    monkeypatch.setattr(llm.settings, "llm_sources", "")
    pipeline.run(db)
    named = {n.split(" · ")[0]: project(db, n) for n in thread_names(db)}
    lisbon = records(db, named["Lisbon"])
    TestClient(app).post(f"/graph/entity/{named['Portland']}/merge", json={"other": named["Lisbon"]})
    monkeypatch.setattr(llm.settings, "llm_sources", life_threads.SOURCES)
    monkeypatch.setattr(llm, "structured", rejecting("Portland"))
    pipeline.run(db)
    assert thread_names(db) == ["Portland trip"] and project(db, "Portland trip") == named["Portland"]
    assert lisbon <= records(db, named["Portland"])


@pytest.mark.usefixtures("life")
def test_a_thread_whose_resume_entry_or_org_is_gone_leaves_the_graph(db):
    """Your resume stops listing a project and a school: the project's pinned thread and the school's own thread go
    (the classes stay, no longer under it)."""
    pipeline.run(db)
    atlas = db.execute(text("SELECT key FROM nodes WHERE type = 'Project' AND key LIKE 'profile:%'")).scalars().all()
    school = db.execute(text("SELECT key FROM nodes WHERE type = 'Project' AND key LIKE 'backbone:%' "
                             "AND name = 'State University'")).scalars().all()
    assert len(atlas) == 1 and len(school) == 1
    profile = {"is_about_owner": True, "person_name": "Mo Self", "projects": [], "education": [],
               "experience": [{"org": "Acme Robotics", "title": "Software Intern", "start": "2025-06",
                               "end": "2025-08", "domain_hint": "", "parent": "", "project": ""}]}
    put(db, "linkedin", "profile", "LinkedIn profile: Mo Self", {"kind": "profile", "person_name": "Mo Self",
                                                                 "profile": profile}, None, "LinkedIn profile of Mo Self")
    db.commit()
    pipeline.run(db)
    gone = db.execute(text("SELECT key FROM nodes WHERE key = ANY(:k)"), {"k": atlas + school}).scalars().all()
    assert gone == [] and db.execute(text("SELECT count(*) FROM thread_registry WHERE origin = 'profile'")).scalar() == 0
    assert project(db, "CS 401") and project(db, "EE 221")


def test_course_seeds_are_whole_course_codes_and_a_series_needs_its_key(db):
    def event(ref, title, day, key=None):
        put(db, "gcal", ref, title, {"attendees": [], "organizer": {"email": ME},
                                     **({"event_key": key} if key else {})}, at(day), title)

    for i in range(5):
        event(f"sync{i}", "Team sync June 2025", i)
        event(f"cs{i}", "CS 401 lecture", 7 * i, "gcal:cs401")
        put(db, "gmail", f"inv{i}", "Invoice 2025 for your plan", {"from": [{"email": "billing@shop.test"}],
                                                                  "to": [{"email": ME}]}, at(i), "invoice")
    for i, title in enumerate(("Dentist", "Haircut", "Oil change", "Library return")):  # one-off events, no series
        event(f"once{i}", title, 30 + i)
    for i in range(5):  # a room, a suite and an error code are numbered like a course, and are none
        event(f"room{i}", f"Standup in Room 101 ({i})", 40 + i)
        put(db, "gmail", f"lease{i}", "Suite 200 lease renewal", {"from": [{"email": "office@lease.test"}],
                                                                   "to": [{"email": ME}]}, at(40 + i), "lease")
        put(db, "gmail", f"err{i}", "HTTP 404 on the login page", {"from": [{"email": "ci@ops.test"}],
                                                                    "to": [{"email": ME}]}, at(40 + i), "error")
    db.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES ('Thread', 'chat:games', 'Board games',
                                                                          '{"group": true}')"""))
    db.commit()
    # Courses first: a class's project or group chat is part of it.
    assert [(sd["how"], sd["name"]) for sd in threads.name_seeds(db)] == [
        ("course", "CS 401"), ("chat", "Board games"), ("series", "CS 401 lecture")]
    assert threads.course_codes("Team sync JUNE 2025, cs401 and MATH 221") == ["CS 401", "MATH 221"]
    assert threads.course_codes("Room 101, Gate 210, suite 200, HTTP 404") == []
    assert threads.course_code("ROOM 101") is None and threads.course_code("ENVS 410") == "ENVS 410"


@pytest.mark.usefixtures("local_models")
def test_a_resume_project_is_found_by_its_name_never_by_a_word_used_for_other_things(db):
    """"Kestrel Mobile Suite" on your LinkedIn: its records name it, or "Kestrel" alone. Phone bills ("mobile") and
    hotel bookings ("suite") are not part of it."""
    profile = {"is_about_owner": True, "person_name": "Mo Self", "experience": [], "education": [],
               "projects": [{"name": "Kestrel Mobile Suite", "description": "an app", "org": ""}]}
    put(db, "linkedin", "profile", "LinkedIn profile: Mo Self", {"kind": "profile", "person_name": "Mo Self",
                                                                 "profile": profile}, None, "LinkedIn profile of Mo Self")
    mine = []
    for i in range(6):
        life_threads._mail(db, f"k{i}", ME, ["jo@acmerobotics.com"], f"Kestrel Mobile Suite release {i}", at(10 * i),
                           "the new Kestrel Mobile Suite build is out." if i < 4 else "Kestrel crashes on start.")
        mine.append(f"k{i}")
        life_threads._mail(db, f"bill{i}", "billing@phone.test", [ME], f"Your mobile phone bill {i}", at(10 * i + 1),
                           "your mobile plan statement")
    for i in range(9):
        life_threads._mail(db, f"hotel{i}", "stay@hotel.test", [ME], f"Suite booking {i}", at(7 * i + 2),
                           "your suite is confirmed")
    db.commit()
    pipeline.run(db)
    kestrel = project(db, "Kestrel Mobile Suite")
    assert db.execute(text("SELECT terms FROM thread_registry WHERE origin = 'profile'")).scalar() == [
        "Kestrel Mobile Suite", "Kestrel"]
    assert records(db, kestrel) == set(db.execute(text("SELECT id FROM source_items WHERE external_id = ANY(:e)"),
                                                  {"e": mine}).scalars())


def capstone(s) -> None:
    """The persona's CS 481 over a spring term, among a year of everyday mail: the professor's weekly mail names the
    course; its project is named "Harborline" (mail and a design doc that name the course too, and the team chat that
    doesn't) and its last event "Demo Day" (the same). A planning note names the course in the autumn."""
    life_threads._everyday(s)
    team = ["+15550000001", "+15550000002"]
    life_threads._mail(s, "plan", ME, ["prof.kim@state.edu"], "Spring courses", at(20),
                       "For spring I'm planning CS 481 and two electives.")
    for i in range(8):
        life_threads._mail(s, f"cs481-{i}", "prof.kim@state.edu", [ME], f"CS 481 week {i + 1}", at(100 + 10 * i),
                           "Readings for this week are posted.")
    for i in range(3):
        life_threads._mail(s, f"team{i}", "ana@pals.test", [ME, "bo@pals.test"], "CS 481 capstone team: Harborline",
                           at(104 + 5 * i), "Harborline, our CS 481 capstone: a live map of the harbor shuttle.")
    life_threads._doc(s, "fs", "school/cs481/harborline-design.md", "harborline-design.md", at(112),
                      "CS 481 capstone: Harborline design.")
    for d in range(4):
        life_threads._chat_day(s, "chat-harbor", "Harborline team", team, at(106 + 6 * d),
                               f"Harborline standup {d}: map matching done")
    for i in range(2):
        life_threads._mail(s, f"demo{i}", "prof.kim@state.edu", [ME], "CS 481 Demo Day", at(168 + 4 * i),
                           "CS 481 Demo Day is Friday, 1-5pm in the ballroom.")
    life_threads._doc(s, "fs", "school/cs481/demo-day-slides.md", "demo-day-slides.md", at(170),
                      "Demo Day slides for CS 481.")
    for d in range(3):
        life_threads._chat_day(s, "chat-harbor", "Harborline team", team, at(166 + 3 * d), f"Demo Day poster {d}")
    s.commit()


def course_thread(s) -> tuple[int, str]:
    (only,) = s.execute(text("""SELECT id, name FROM nodes WHERE type = 'Project' AND props->>'derived' = 'threads'
                                AND (name ILIKE '%481%' OR name ILIKE '%harborline%' OR name ILIKE '%demo day%')""")).all()
    return only


@pytest.mark.usefixtures("local_models")
def test_a_class_found_under_its_project_and_its_demo_day_is_one_thread(db):
    """With the model off: CS 481's code in the professor's mail seeds the class over its term, and the bursts of
    "Harborline" and "Demo Day", most of whose records name the course, are its parts: one thread holds them all."""
    capstone(db)
    pipeline.run(db)
    tid, name = course_thread(db)
    assert name.startswith("CS 481")
    held = records(db, tid)
    chats = set(db.execute(text("SELECT id FROM source_items WHERE source = 'imessage'")).scalars())
    assert chats <= held  # the team chat's days name only the project or the event
    plan = db.execute(text("SELECT id FROM source_items WHERE external_id = 'plan'")).scalar_one()
    assert plan not in held  # the autumn's planning note is outside the term
    parts = db.execute(text("""SELECT name, merged_by FROM thread_registry WHERE status = 'merged'
                               AND origin <> 'entities' ORDER BY name""")).all()
    assert [(n.split(" · ")[0], by) for n, by in parts] == [("Demo Day", "part"), ("Harborline", "part")]
    # Its folder and its team chat are about it: they join it, never a Project beside it.
    joined = db.execute(text("SELECT name FROM thread_registry WHERE origin = 'entities'")).scalars()
    assert set(joined) == {"Harborline team", "cs481"}
    assert db.execute(text("""SELECT count(*) FROM nodes WHERE type = 'Project'
                              AND props->>'derived' IN ('true', 'threads')""")).scalar() == 1
    before = (name, held)
    pipeline.run(db)
    assert (course_thread(db)[1], records(db, tid)) == before  # a second run changes nothing


@pytest.mark.usefixtures("local_models")
def test_a_class_found_as_two_threads_before_comes_together(db):
    """A registry from before the course was seeded holds the project and the event as threads of their own, and you
    named the project: they name one course in one term, so they are one thread, with no model. They are its parts,
    not the class: the name you gave the project doesn't name the class."""
    capstone(db)
    for key, term, a, b in (("thread:harborline", "Harborline", at(104), at(130)),
                            ("thread:demo-day", "Demo Day", at(166), at(172))):
        db.execute(text("""INSERT INTO thread_registry (key, name, kind, terms, span_start, span_end, status, origin,
                                                        judged)
                           VALUES (:k, :n, 'thread', ARRAY[CAST(:t AS text)], :a, :b, 'active', 'burst', false)"""),
                   {"k": key, "n": f"{term} · then", "t": term, "a": a, "b": b})
    db.execute(text("""INSERT INTO overrides (op, node_keys, value)
                       VALUES ('rename', '{Project:thread:harborline}', 'Harbor shuttle app')"""))
    db.commit()
    pipeline.run(db)
    tid, name = course_thread(db)
    assert name.startswith("CS 481")  # the class keeps the thread and its name; its project and its event fold in
    aliases = set(db.execute(text("SELECT jsonb_array_elements_text(props->'aliases') FROM nodes WHERE id = :t"),
                             {"t": tid}).scalars())
    # Each part is named, without the model, by its term and its own records' months, whatever an earlier run said.
    assert {"Harborline · Sep-Oct 2025", "Demo Day · Nov 2025"} <= aliases
    assert db.execute(text("""SELECT key, merged_by FROM thread_registry WHERE key IN ('thread:harborline',
                              'thread:demo-day') ORDER BY key""")).all() == [
        ("thread:demo-day", "part"), ("thread:harborline", "part")]


# The student's current resume as the model read it on 2026-12-03 (#338): its class projects, each with its course.
RESUME = ("Mo Self\nResume\nProjects\n"
          "Raft-based sharded key-value store (CS 452, Fall 2025), with two classmates.\n"
          "Harborline (CS 481 capstone): a live map of the harbor shuttle.\n" + "experience " * 60)
READING = {"is_about_owner": True, "person_name": "Mo Self", "experience": [], "education": [], "projects": [
    {"name": "Raft-based sharded key-value store", "description": "CS 452 course project, Fall 2025, with two "
     "classmates.", "org": "", "course": "CS 452"},
    {"name": "Harborline", "description": "CS 481 capstone: a live map of the harbor shuttle.", "org": "",
     "course": "CS 481"}]}


@pytest.mark.usefixtures("local_models")
def test_a_resume_the_model_reads_puts_its_class_projects_in_their_classes_and_takes_no_class(db, monkeypatch):
    """With the model on, the resume is read (here by a stand-in that answers as the model did for the student): it
    lists a key-value store built for CS 452 and Harborline, the CS 481 capstone. A word the project's name writes in
    lowercase ("based", which one other record holds: notes on inode-based file systems for CS 341) never stands for
    it, and the resume, which names a course for each project it lists, says nothing about which course a thread is.
    So CS 341 stays a class of its own, CS 481 holds Harborline as its part (one thread), and the store, with no CS 452
    class to hold it, stands on its own, taking no class."""
    capstone(db)
    for i in range(6):
        life_threads._mail(db, f"cs341-{i}", "prof.moss@state.edu", [ME], f"CS 341 week {i + 1}", at(5 + 7 * i),
                           "This week: file systems.")
    life_threads._doc(db, "fs", "school/cs341/fs-notes.md", "fs-notes.md", at(30),
                      "Compare FAT and inode-based file systems for CS 341.")
    life_threads._doc(db, "fs", "Career/Mo_Self_Resume.docx", "Mo_Self_Resume.docx", at(130), RESUME)
    db.commit()

    def model(system, user, schema, **options):
        if "is_about_owner" in schema["properties"]:
            return READING, {}
        return life_threads.model(system, user, schema, **options)

    monkeypatch.setattr(llm, "structured", model)
    monkeypatch.setattr(llm.settings, "llm_sources", life_threads.SOURCES)
    monkeypatch.setattr(llm.settings, "local_sources_model_enabled", True)
    pipeline.run(db)

    def state() -> tuple:
        rows = {r.name: r for r in db.execute(text("""SELECT name, status, merged_into, merged_by, anchor, anchor_name,
                                                      terms FROM thread_registry WHERE origin = 'profile'"""))}
        classes = dict(db.execute(text("""SELECT name, key FROM nodes WHERE type = 'Project'
                                          AND props->>'kind' = 'class'""")).all())
        return rows, classes, sorted(thread_names(db))

    rows, classes, names = state()
    assert set(classes) == {"CS 341", "CS 481"}
    notes = db.execute(text("SELECT id FROM source_items WHERE external_id = 'school/cs341/fs-notes.md'")).scalar_one()
    assert notes in records(db, project(db, "CS 341"))
    store, harborline = rows["Raft-based sharded key-value store"], rows["Harborline"]
    assert "based" not in [t.lower() for t in store.terms]
    assert (harborline.status, harborline.merged_into, harborline.merged_by) == ("merged", classes["CS 481"], "part")
    assert (harborline.anchor, harborline.anchor_name, store.anchor_name) == ("course", "CS 481", "CS 452")
    assert names == ["CS 341", "CS 481", "Raft-based sharded key-value store"]  # no Harborline beside its class
    aliases = db.execute(text("SELECT props->'aliases' FROM nodes WHERE id = :t"), {"t": project(db, "CS 481")}).scalar()
    assert "Harborline" in aliases
    resume = db.execute(text("SELECT id FROM source_items WHERE external_id = 'Career/Mo_Self_Resume.docx'")).scalar_one()
    assert records(db, project(db, "Raft-based sharded key-value store")) == {resume}
    pipeline.run(db)
    assert state() == (rows, classes, names)  # a second run changes nothing


# Two versions of a resume, each listing coursework by title, as the student's do (#349): one written while CS 341 was
# taught, one while CS 481 was, which also lists the capstone's project with its course.
OLD_RESUME = ("Mo Self\nResume\nEducation\nState University, B.S. Computer Science\n"
              "Coursework: Operating Systems (in progress), Data Structures\nProjects\n"
              "Campus bike dashboard: dock availability from the city's open data.\n" + "experience " * 60)
OLD_READING = {"is_about_owner": True, "person_name": "Mo Self", "experience": [], "education": [], "projects": [
    {"name": "Campus bike dashboard", "description": "dock availability from the city's open data", "org": "",
     "course": ""}]}
NEW_RESUME = ("Mo Self\nResume\nEducation\nState University, B.S. Computer Science\n"
              "Coursework: Operating Systems, Senior Capstone\nProjects\n"
              "Harborline (CS 481 capstone): a live map of the harbor shuttle.\n" + "experience " * 60)
NEW_READING = {"is_about_owner": True, "person_name": "Mo Self", "experience": [], "education": [], "projects": [
    {"name": "Harborline", "description": "CS 481 capstone: a live map of the harbor shuttle.", "org": "",
     "course": "CS 481"}]}
TITLES = {"CS 341": "Operating Systems", "CS 481": "Senior Capstone"}  # how the judge named the student's classes


@pytest.mark.usefixtures("local_models")
def test_a_resume_shows_you_took_a_class_and_is_no_part_of_it(db, monkeypatch):
    """With the model on, the judge gives each class its title as a defining term ("CS 341 Operating Systems"), as it
    did for the student, and a resume lists coursework by title. A resume written while a class was taught names its
    title, and the class's code too when it lists the class's project, but describes you: it is no record of the class,
    even through the project it lists for it, which the class holds as its part. The project of your resume that
    stands on its own still holds the resume that lists it."""
    capstone(db)
    for i in range(6):
        life_threads._mail(db, f"cs341-{i}", "prof.moss@state.edu", [ME], f"CS 341 week {i + 1}", at(5 + 7 * i),
                           "This week: file systems.")
    life_threads._doc(db, "fs", "school/cs341/fs-notes.md", "fs-notes.md", at(30), "Notes on CS 341 file systems.")
    life_threads._doc(db, "fs", "Career/Mo_Self_Resume_2025.pdf", "Mo_Self_Resume_2025.pdf", at(20), OLD_RESUME)
    life_threads._doc(db, "fs", "Career/Mo_Self_Resume.docx", "Mo_Self_Resume.docx", at(130), NEW_RESUME)
    db.commit()

    def model(system, user, schema, **options):
        props = schema["properties"]
        if "is_about_owner" in props:
            return (OLD_READING if "bike dashboard" in user else NEW_READING), {}
        out, usage = life_threads.model(system, user, schema, **options)
        if "defining_terms" in props and (title := TITLES.get(out["name"])):
            out = {**out, "name": f"{out['name']} {title}", "defining_terms": [*out["defining_terms"], title]}
        return out, usage

    monkeypatch.setattr(llm, "structured", model)
    monkeypatch.setattr(llm.settings, "llm_sources", life_threads.SOURCES)
    monkeypatch.setattr(llm.settings, "local_sources_model_enabled", True)
    pipeline.run(db)

    resumes = set(db.execute(text("SELECT id FROM source_items WHERE external_id LIKE 'Career/%'")).scalars())
    classes = dict(db.execute(text("""SELECT name, id FROM nodes WHERE type = 'Project'
                                      AND props->>'kind' = 'class'""")).all())
    assert set(classes) == {"CS 341 Operating Systems", "CS 481 Senior Capstone"}
    assert "Operating Systems" in db.execute(text("""SELECT terms FROM thread_registry
                                                     WHERE name = 'CS 341 Operating Systems'""")).scalar()
    for name, tid in classes.items():
        assert records(db, tid) and not records(db, tid) & resumes, name
    assert db.execute(text("SELECT merged_by FROM thread_registry WHERE name = 'Harborline'")).scalar() == "part"
    old = db.execute(text("SELECT id FROM source_items WHERE external_id = 'Career/Mo_Self_Resume_2025.pdf'")).scalar()
    assert records(db, project(db, "Campus bike dashboard")) == {old}


def shown(s) -> list[tuple]:
    """(id, key, name, start, end) of every thread, its dates as the explorer and the MCP server show them."""
    return [(r.id, r.key, r.name, datetime.fromisoformat(r.start), datetime.fromisoformat(r.end))
            for r in s.execute(text("""SELECT id, key, name, props->>'start' AS start, props->>'end' AS end FROM nodes
                                       WHERE type = 'Project' AND props->>'derived' = 'threads' ORDER BY key"""))]


@pytest.mark.usefixtures("local_models")
def test_mail_weeks_after_a_class_leaves_it_in_its_term(db):
    """With the model off: CS 401's lectures, a repeating event on your calendar, run from September 26 to December
    12. A grade question three weeks after the last one is about the class, one of its records; a reference request
    five weeks after names it too. Neither moves its term: the class is shown and named over its lectures, never into
    January."""
    life_threads._class(db, "CS 401", 115, "prof.kim@state.edu", "ta.lee@state.edu", "office hours are in the lab.")
    first, last = at(116, hour=2), at(115 + 1 + 7 * 11, hour=2)  # its first and last lecture
    life_threads._mail(db, "grade", ME, ["prof.kim@state.edu"], "CS 401 final grade", last + timedelta(days=20),
                       "Could you look at my CS 401 final project grade again?")
    life_threads._mail(db, "letter", ME, ["prof.kim@state.edu"], "CS 401 recommendation letter",
                       last + timedelta(days=35), "Would you write me a recommendation? I loved CS 401.")
    db.commit()
    pipeline.run(db)
    (tid, _key, name, start, end), = shown(db)
    assert (name, start, end) == ("CS 401 · Sep-Dec 2025", first, last)
    grade = db.execute(text("SELECT id FROM source_items WHERE external_id = 'grade'")).scalar_one()
    assert grade in records(db, tid)
    pipeline.run(db)
    assert shown(db) == [(tid, _key, name, start, end)]


@pytest.mark.usefixtures("local_models")
def test_a_name_without_the_model_says_the_months_shown_beside_it_and_every_year_it_spans(db):
    """Lisbon is first raised on November 20, its six busiest weeks are mail, an itinerary, chat and a flight from
    December 10, and its photos come on February 23. Without the model its name says the months of its records, the
    dates the explorer shows beside it, each year where its months are ("Lisbon · Nov 2025-Feb 2026"), never its
    busiest weeks alone or "Dec-Feb 2026". A name an earlier run gave it gives way, and its key, node and records
    stay."""
    phones = ["+15550000003", "+15550000004"]
    start = 191  # December 10, 2025
    for d in range(0, 60, 10):
        life_threads._mail(db, f"plans{d}", "cy@pals.test", [ME], "Lisbon plans", at(start + d),
                           "Lisbon: who books the hostel?")
    life_threads._doc(db, "drive", "drive/lisbon", "Lisbon itinerary", at(start + 25), "Lisbon day by day.")
    for d in (5, 15, 35, 45, 55):
        life_threads._chat_day(db, "chat-wander", "Wanderers", phones, at(start + d), "Lisbon countdown!")
    life_threads._event(db, "cal/lisbon-flight", "Flight to Lisbon", at(start + 52), ["cy@pals.test"])
    life_threads._mail(db, "first", "cy@pals.test", [ME], "Lisbon?", at(start - 20), "Lisbon this winter?")
    life_threads._mail(db, "photos", "cy@pals.test", [ME], "Lisbon photos", at(start + 75), "Lisbon photos are up.")
    db.commit()
    pipeline.run(db)
    (tid, key, name, first, last), = shown(db)
    assert (name, first, last) == ("Lisbon · Nov 2025-Feb 2026", at(start - 20), at(start + 75))
    busiest = db.execute(text("SELECT span_start, span_end, name FROM thread_registry WHERE key = :k"), {"k": key}).one()
    assert (busiest.span_start, busiest.span_end, busiest.name) == (at(start), at(start + 55), name)
    held = records(db, tid)
    db.execute(text("UPDATE thread_registry SET name = 'Lisbon · Dec-Feb 2026' WHERE key = :k"), {"k": key})
    db.execute(text("""UPDATE nodes SET name = 'Lisbon · Dec-Feb 2026',
                                      props = props || '{"original_name": "Lisbon · Dec-Feb 2026"}' WHERE id = :t"""),
               {"t": tid})
    db.commit()
    assert "thread_name_off_span" in {v.code for v in derived_invariants.check(db)}  # what check-graph reports
    pipeline.run(db)
    assert shown(db) == [(tid, key, name, first, last)] and records(db, tid) == held
    assert "thread_name_off_span" not in {v.code for v in derived_invariants.check(db)}
    assert [threads._fallback_name("Portland", at(a), at(b)) for a, b in ((70, 75), (60, 100), (200, 240))] == [
        "Portland · Aug 2025", "Portland · Aug-Sep 2025", "Portland · Dec 2025-Jan 2026"]


@pytest.mark.usefixtures("local_models")
def test_a_friends_first_name_makes_no_thread_without_the_model(db, monkeypatch):
    """Rafael Ortiz is in your contacts. His first name is in mail, a shared budget and the group chat within two
    weeks, a burst like a trip's. Without the model it makes no thread, nor does a row an earlier build made for it;
    with the model, the judge sees it and says what it is."""
    life_threads._everyday(db)
    put(db, "gcontacts", "acct/people/rafael", "Rafael Ortiz", {"emails": ["rafael@pals.test"], "phones": [],
                                                                "orgs": [], "account": "acct"})
    crew = ["+15550000001", "+15550000002"]
    for i, (who, body) in enumerate([("ana@pals.test", "Rafael is cooking friday, bring dessert."),
                                     (ME, "Rafael says seven works for everyone."),
                                     ("rafael@pals.test", "Rafael here: I paid for the tickets.")]):
        life_threads._mail(db, f"rafael{i}", who, [ME] if who != ME else ["bo@pals.test"], "friday", at(60 + 3 * i),
                           body)
    life_threads._doc(db, "drive", "drive/budget", "Weekend budget", at(64), "Rafael paid 120, the rest of us 80.")
    for d, body in ((63, "Rafael pays you two back"), (68, "ask Rafael about the car"), (72, "Rafael got the keys")):
        life_threads._chat_day(db, "chat-crew", "Crew", crew, at(d), body)
    db.commit()
    pipeline.run(db)
    assert "Rafael" in {c["terms"][0] for c in threads.candidates(db, threads._items(db))}  # a burst like a trip's
    assert [n for n in thread_names(db) if "Rafael" in n] == []
    assert db.execute(text("SELECT count(*) FROM thread_registry WHERE 'Rafael' = ANY(terms)")).scalar() == 0
    # A build before this rule made a thread of it: it waits for the judge too.
    db.execute(text("""INSERT INTO thread_registry (key, name, kind, terms, span_start, span_end, status, origin, judged)
                       VALUES ('thread:rafael', 'Rafael · Aug 2025', 'thread', '{Rafael}', :a, :b, 'active', 'burst',
                               false)"""), {"a": at(60), "b": at(72)})
    db.commit()
    pipeline.run(db)
    assert [n for n in thread_names(db) if "Rafael" in n] == []
    asked: list[str] = []

    def judge(system, user, schema, **options):
        asked.append(user)
        return life_threads.model(system, user, schema, **options)

    monkeypatch.setattr(llm, "structured", judge)
    monkeypatch.setattr(llm.settings, "llm_sources", life_threads.SOURCES)
    pipeline.run(db)
    assert any(user.startswith("Shared terms: Rafael") for user in asked)
    assert db.execute(text("SELECT judged FROM thread_registry WHERE key = 'thread:rafael'")).scalar() is True


def test_a_shared_course_code_within_one_term_is_one_thread():
    from datetime import timedelta

    from igneous.graph.resolve_threads import class_code, same_course

    def thread(i, start, days):
        return {"id": i, "a": at(start), "b": at(start) + timedelta(days=days)}

    codes = {1: {"CS 481"}, 2: {"CS 481"}, 3: {"CS 481"}, 4: {"CS 452"}}
    assert same_course(thread(1, 0, 40), thread(2, 50, 30), codes)["relation"] == "same"  # within NEAR_DAYS
    assert same_course(thread(1, 0, 40), thread(3, 300, 30), codes) is None  # the same code, another term
    assert same_course(thread(1, 0, 40), thread(4, 10, 30), codes) is None  # another course
    # The class is the thread one of whose own terms is the code most of its records name; its project is not.
    assert class_code({"id": 1, "terms": ["Senior Capstone", "CS 481"]}, codes) == "CS 481"
    assert class_code({"id": 2, "terms": ["Harborline"]}, codes) is None
    assert class_code({"id": 4, "terms": ["CS 481"]}, codes) is None  # named so, but its records name another


def _pair_threads(n: int) -> list[dict]:
    """`n` threads as the pair judge reads them (resolve_threads._threads), each with one record a model may read."""
    from datetime import timedelta

    return [{"id": i, "key": f"thread:{i}", "name": f"Thread {i}", "kind": "project", "items": {i}, "people": set(),
             "a": at(0), "b": at(0) + timedelta(days=20)} for i in range(1, n + 1)]


def _pair_model(answers: dict, asked: list):
    """A model answering every pair of a question with the relation `answers` gives its model (None: the strong one),
    noting each call's model and how many pairs it asked about."""
    import re

    def model(system, user, schema, **options):
        pairs = re.findall(r"^Pair (\d+): T\d+ and T\d+$", user, re.M)
        asked.append((options.get("model"), len(pairs)))
        relation = answers[options.get("model")]
        return {"pairs": [{"pair": int(j), "relation": relation, "label": "", "container": "", "shared_identity": "",
                           "confidence": 0.9, "reason": relation} for j in pairs]}, {}
    return model


def test_pairs_are_judged_eight_to_a_call_and_again_only_when_a_thread_or_the_instructions_change(db, monkeypatch):
    from datetime import timedelta

    from igneous.graph import resolve_threads as rt

    asked: list = []
    cheap = llm.settings.llm_cheap_model
    monkeypatch.setattr(llm, "structured", _pair_model({cheap: "related"}, asked))
    ts = _pair_threads(5)
    pairs = [(a, b) for i, a in enumerate(ts) for b in ts[i + 1:]]
    can_see = ({t["id"] for t in ts}, {t["id"]: t["name"] for t in ts})
    stats: dict = {}
    assert {v["relation"] for v in rt.judge(db, pairs, can_see, stats).values()} == {"related"}
    assert sorted(asked) == [(cheap, 2), (cheap, 8)] and stats["judged"] == 10  # the two calls run at once
    asked.clear()
    rt.judge(db, pairs, can_see)
    assert asked == []  # nothing changed: every verdict stands
    ts[0]["b"] += timedelta(days=40)  # thread 1 runs into another month: its four pairs are asked again
    rt.judge(db, pairs, can_see)
    assert asked == [(cheap, 4)]
    # New instructions make every verdict stale: REJUDGE_BUDGET calls a run judge again the strongest pairs first, and
    # the others keep theirs until a later run.
    asked.clear()
    monkeypatch.setattr(rt, "SYSTEM", rt.SYSTEM + " Be brief.")
    monkeypatch.setattr(rt, "REJUDGE_BUDGET", 1)
    stats = {}
    out = rt.judge(db, pairs, can_see, stats)
    assert asked == [(cheap, 8)] and stats["waiting"] == 2 and {v["relation"] for v in out.values()} == {"related"}
    asked.clear()
    rt.judge(db, pairs, can_see)
    assert asked == [(cheap, 2)]


def test_a_same_is_asked_again_of_the_strong_model_and_a_failed_call_leaves_its_pairs_as_they_were(db, monkeypatch):
    from igneous.graph import resolve_threads as rt
    from igneous.providers import LLMDisabled, ProviderUnavailable

    asked: list = []
    cheap = llm.settings.llm_cheap_model
    monkeypatch.setattr(llm, "structured", _pair_model({cheap: "same", None: "related"}, asked))
    ts = _pair_threads(3)
    pairs = [(ts[0], ts[1]), (ts[0], ts[2])]
    can_see = ({t["id"] for t in ts}, {t["id"]: t["name"] for t in ts})
    assert {v["relation"] for v in rt.judge(db, pairs, can_see).values()} == {"related"}  # the strong model's word
    assert asked == [(cheap, 2), (None, 2)]

    def down(error):
        def model(*_a, **_k):
            raise error
        return model

    ts[0]["kind"] = "trip"  # both verdicts are stale; the call fails, so they stand
    monkeypatch.setattr(llm, "structured", down(ProviderUnavailable("busy")))
    assert {v["relation"] for v in rt.judge(db, pairs, can_see).values()} == {"related"}
    third = [(ts[1], ts[2])]  # a pair never judged: not judged while calls fail, the rule without a model without one
    assert rt.judge(db, third, can_see)[(2, 3)] == rt.NOT_JUDGED
    ts[2]["name"] = ts[1]["name"]
    monkeypatch.setattr(llm, "structured", down(LLMDisabled("no key")))
    assert rt.judge(db, third, can_see)[(2, 3)]["relation"] == "same"  # one name, and no model


def test_a_calendar_series_is_seeded_with_every_occurrence(db):
    """Every occurrence of a repeating event is one of its records: a weekly club's series finds its 20 nights."""
    from igneous.graph import spine

    for week in range(20):
        put(db, "gcal", f"me/me/climb_{week}", "Climbing club", {
            "attendees": [], "organizer": {"email": ME}, "recurring": True, "series_key": "me/me/climb",
            "event_key": "gcal:climb@google.com"}, at(7 * week), "Climbing club at the gym.")
    for i in range(2):
        put(db, "gmail", f"climb-mail{i}", "Climbing club dues", {"from": [{"email": "club@climb.test"}],
                                                               "to": [{"email": ME}]}, at(3 + 30 * i), "Dues for climbing club.")
    db.commit()
    spine.run(db)
    items = {r.id: r for r in threads._items(db)}
    (seed,) = [sd for sd in threads.name_seeds(db) if sd["how"] == "series"]
    (found,) = threads._seed_candidates(db, [seed], items)
    assert dict(found["sources"]) == {"gcal": 20, "gmail": 2}


def test_a_repeating_event_counts_once_toward_a_terms_share_and_its_burst():
    """A standup named after the employer, 50 times over a year, is one mention of the employer: the hiring's burst
    (mail, chat and documents in one month) is still found, which 50 separate mentions would make background."""
    from datetime import timedelta
    from types import SimpleNamespace

    def item(i, source, title, when, unit=None):
        return SimpleNamespace(id=i, source=source, title=title, body="", occurred_at=when, node_id=None, unit=unit)

    t0 = at(0)
    items = [item(i, "takeout_activity", "Searched for weather", t0 + timedelta(days=i % 300)) for i in range(500)]
    items += [item(1000 + w, "gcal", "Northwind standup", t0 + timedelta(days=7 * w), unit=42) for w in range(50)]
    items += [item(2000 + i, source, f"Northwind {what}", t0 + timedelta(days=2 + i))
              for i, (source, what) in enumerate([("gmail", "offer"), ("gmail", "onboarding"), ("takeout_tasks", "first day"),
                                                   ("fs", "notes"), ("gmail", "badge"), ("fs", "plan")])]
    (found,) = [c for c in threads.burst_candidates(items, set()) if c["terms"][0] == "Northwind"]
    assert found["sources"]["gcal"] == 1 and len(found["items"]) == 7


def test_a_chat_days_title_is_its_conversations_name_not_something_said_that_day():
    """Messages and Google Chat title a day by its conversation; only what was said that day names a term. Eight days
    of a chat called "Climbing Crew" and three records that name it are three mentions, not a burst of eleven."""
    from datetime import timedelta
    from types import SimpleNamespace

    def item(i, source, title, body):
        return SimpleNamespace(id=i, source=source, title=title, body=body, occurred_at=at(0) + timedelta(days=i),
                               node_id=None, unit=None)

    days = [item(i, source, f"Climbing Crew — day {i}", "see you at the gym")
            for i, source in enumerate(["imessage", "takeout_chat"] * 4)]
    others = [item(10 + i, source, "Plans", "Climbing Crew booked the wall")
              for i, source in enumerate(["gmail", "fs", "gmail"])]
    rest = [item(100 + i, "takeout_activity", "Searched for weather", "") for i in range(1000)]
    assert "Climbing Crew" not in {c["terms"][0] for c in threads.burst_candidates(days + others + rest, set())}
    days[0].body = days[1].body = days[2].body = "Climbing Crew tonight?"  # said in the chat: it counts
    assert "Climbing Crew" in {c["terms"][0] for c in threads.burst_candidates(days + others + rest, set())}


@pytest.mark.usefixtures("local_models")
def test_a_trip_and_the_group_chat_named_for_it_are_one_thread_without_the_chat_after_it(db):
    """With the model off: the friends' chat "Lisbon spring break" (with the calendar's hold of that name) seeds a
    thread of its own, and the burst of "Lisbon" in the bookings, plans and itinerary finds the trip. They are one
    thread, the trip: it holds the chat's days from its weeks, never the "remember Lisbon?" six months on."""
    life_threads._everyday(db)
    crew, phones = ["ana@pals.test", "bo@pals.test"], ["+15550000001", "+15550000002"]
    life_threads._trip(db, "Lisbon", 60, crew, "chat-lisbon", "Lisbon spring break", "lisbon")
    life_threads._event(db, "cal/lisbon-break", "Lisbon spring break", at(79), crew)
    life_threads._chat_day(db, "chat-lisbon", "Lisbon spring break", phones, at(250), "remember Lisbon? best week")
    db.commit()
    pipeline.run(db)
    (name,) = [n for n in thread_names(db) if "lisbon" in n.lower()]
    assert name.startswith("Lisbon · ")
    held = records(db, project(db, name))
    chat = dict(db.execute(text("SELECT external_id, id FROM source_items WHERE source = 'imessage'")).all())
    later = chat.pop(f"chat-lisbon/{at(250):%Y-%m-%d}")
    assert set(chat.values()) <= held and later not in held
    # The chat's own thread is the trip's facet: found again on every run, folded into the trip.
    assert db.execute(text("SELECT status, merged_by FROM thread_registry WHERE anchor = 'chat'")).all() == [
        ("merged", None)]
    pipeline.run(db)
    assert [n for n in thread_names(db) if "lisbon" in n.lower()] == [name]  # a second run keeps it one


def test_a_chat_or_series_is_a_burst_of_a_word_of_its_name_only_in_its_weeks_and_with_its_people():
    """The rule `same_anchor` applies: the trip's chat and the trip are one thing; a year-long club chat a week's trip
    shares a word with is not, and neither is a chat of other people."""
    from igneous.graph.resolve_threads import same_anchor

    def burst(term, start, days, people):
        return {"name": f"{term} · ...", "terms": [term], "origin": "burst", "anchor": None, "anchor_name": None,
                "a": at(start), "b": at(start + days), "people": set(people), "dates": []}

    def anchored(name, dates, people, anchor="chat"):
        return {"name": f"{name} · ...", "terms": [name], "origin": "name", "anchor": anchor, "anchor_name": name,
                "a": at(min(dates)), "b": at(max(dates)), "people": set(people), "dates": [at(d) for d in dates]}

    trip = burst("Lisbon", 60, 25, [1, 2, 3])
    assert same_anchor(anchored("Lisbon spring break", [62, 66, 70, 74, 80, 250], [1, 2]), trip)["relation"] == "same"
    assert same_anchor(trip, anchored("Heron field trials", [61, 70], [1], anchor="series")) is None  # not its word
    club = anchored("Lisbon climbing", list(range(0, 360, 14)), [1, 2])  # every other week of the year
    assert same_anchor(club, trip) is None
    assert same_anchor(anchored("Lisbon spring break", [62, 66, 70], [7, 8]), trip) is None  # other people
    assert same_anchor(anchored("Lisbon spring break", [62, 66, 70], [1, 2]),
                       {**trip, "origin": "name", "anchor": "course"}) is None  # two named things: the judge's call
