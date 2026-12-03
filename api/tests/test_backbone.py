"""The backbone: your organizations, each once, with the roles you had there, and the threads of your life under the
org (or the role) they belong to."""
import json
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from pipeline_data import card, put, rows
from sqlalchemy import text

from igneous import llm, pipeline
from igneous.graph import backbone, profile, summary, traversal
from igneous.main import app


def me(s, name: str = "Mo Self") -> int:
    return s.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES ('Person', 'me', :n, '{"self": true}')
                             RETURNING id"""), {"n": name}).scalar_one()


def linkedin(s, positions=(), education=()) -> None:
    """Your LinkedIn export's profile item, as connectors/linkedin.py stores it: positions (org, title, start, end,
    and optionally the description you wrote) and schools (school, degree, start, end)."""
    positions = [(*p, "")[:5] for p in positions]
    put(s, "linkedin", "profile", "LinkedIn profile: Mo Self", {
        "kind": "profile", "person_name": "Mo Self",
        "positions": [{"org": o, "title": t, "description": d, "location": "", "start": a or None, "end": b or None}
                      for o, t, a, b, d in positions],
        "profile": {
            "is_about_owner": True, "person_name": "Mo Self", "projects": [],
            "experience": [{"org": o, "title": t, "start": a, "end": b, "domain_hint": ""} for o, t, a, b, _d in positions],
            "education": [{"school": o, "degree": d, "start": a, "end": b} for o, d, a, b in education]}},
        None, "LinkedIn profile of Mo Self")


def resume(s, when: datetime, experience=(), projects=(), education=()) -> None:
    """A resume in your documents folder, with the reading the model gave it earlier."""
    body = "Mo Self\nResume\n" + " ".join(e["title"] for e in experience) + "\n" + "experience " * 60
    put(s, "fs", f"docs/resume-{when:%Y}.pdf", f"Mo_Self_Resume_{when:%Y}.pdf", {"path": f"docs/resume-{when:%Y}.pdf"},
        when, body)
    llm.cache_store(profile.cache_key(body), {
        "is_about_owner": True, "person_name": "Mo Self",
        "education": [{"degree": "", "start": "", "end": "", "domain_hint": "", **e} for e in education],
        "experience": [{"start": "", "end": "", "domain_hint": "", "parent": "", "project": "", **e} for e in experience],
        "projects": [{"description": "", **p} for p in projects]})


def thread(s, name: str, start: str, end: str, kind: str = "thread") -> int:
    """A life thread the threads stage found, as it writes one."""
    return s.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES ('Project', :k, :n, CAST(:p AS jsonb))
                             RETURNING id"""),
                     {"k": f"thread:{name.lower().replace(' ', '-')}", "n": name, "p": json.dumps({
                         "derived": "threads", "kind": kind, "records": 12,
                         "start": f"{start}T12:00:00+00:00", "end": f"{end}T12:00:00+00:00"})}).scalar_one()


def parents(s) -> dict[str, str]:
    """Each Project's parent Project, by name."""
    return dict(rows(s, """SELECT c.name, p.name FROM edges e JOIN nodes c ON c.id = e.src AND c.type = 'Project'
                           JOIN nodes p ON p.id = e.dst AND p.type = 'Project' WHERE e.type = 'PART_OF'"""))


def test_an_internship_then_a_full_time_job_at_one_company(db):
    """LinkedIn lists the internship and the job; a resume written during the internship calls it ongoing. One link to
    the company holds both roles, each with its dates (the internship ends when LinkedIn, written later, says), and
    the company shows once, with a thread for each role. Each project sits under the role it happened in; one from
    before either stays under the company."""
    me_id = me(db)
    linkedin(db, positions=[("Acme Robotics", "Software Engineer", "2025-01", ""),
                            ("Acme Robotics", "Software Engineering Intern", "2024-06", "2024-08")])
    resume(db, datetime(2024, 7, 15, tzinfo=UTC),
           experience=[{"org": "Acme Robotics", "title": "Software Engineering Intern", "start": "2024-06",
                        "end": "present"}],
           projects=[{"name": n, "org": "Acme Robotics"} for n in ("Atlas", "Kiosk", "Hiring Day")])
    db.commit()
    profile.run(db, log=None)
    link = db.execute(text("""SELECT o.id, e.props, e.valid_from, e.valid_to FROM edges e JOIN nodes o ON o.id = e.dst
                              WHERE e.src = :me AND e.type = 'WORKED_AT'"""), {"me": me_id}).one()
    roles = [{k: r[k] for k in ("title", "start", "end", "via")} for r in link.props["roles"]]
    assert roles == [
        {"title": "Software Engineer", "start": "2025-01", "end": None, "via": "your LinkedIn"},
        {"title": "Software Engineering Intern", "start": "2024-06", "end": "2024-08", "via": "your resume"}]
    assert link.props["title"] == "Software Engineer" and link.valid_to is None
    assert link.valid_from == datetime(2024, 6, 1, tzinfo=UTC)

    thread(db, "Atlas", "2024-06-10", "2024-08-20")
    thread(db, "Kiosk", "2025-03-01", "2025-05-01")
    thread(db, "Hiring Day", "2024-03-01", "2024-04-10")
    backbone.run(db, log=None)
    assert parents(db) == {"Software Engineering Intern": "Acme Robotics", "Software Engineer": "Acme Robotics",
                           "Atlas": "Software Engineering Intern", "Kiosk": "Software Engineer",
                           "Hiring Day": "Acme Robotics"}
    why = dict(rows(db, """SELECT c.name, e.props->>'why' FROM edges e JOIN nodes c ON c.id = e.src
                           WHERE e.type = 'PART_OF' AND c.name IN ('Atlas', 'Software Engineering Intern')"""))
    assert why == {"Software Engineering Intern": "your resume: Software Engineering Intern at Acme Robotics, "
                                                  "Jun 2024 - Aug 2024",
                   "Atlas": "your resume lists it under Acme Robotics, while you were Software Engineering Intern "
                            "there (Jun 2024 - Aug 2024)"}
    # What the Why panel opens for a placement your resume states: the resume.
    assert rows(db, """SELECT DISTINCT si.title FROM edges e JOIN nodes c ON c.id = e.src
                       JOIN source_items si ON si.id = e.source_item_id
                       WHERE e.type = 'PART_OF' AND c.name IN ('Atlas', 'Kiosk', 'Hiring Day')""") == [
        ("Mo_Self_Resume_2024.pdf",)]
    # The explorer: the company once among your orgs, opening to its roles, each with when you held it.
    assert [o for o, _school, _until in traversal.your_orgs(db, [me_id])] == [link.id]
    opened = rows(db, "SELECT name FROM nodes WHERE id = ANY(:i)", i=traversal.children(db, link.id, "Organization"))
    assert {n for (n,) in opened} >= {"Software Engineering Intern", "Software Engineer", "Hiring Day"}
    intern = db.execute(text("SELECT id FROM nodes WHERE name = 'Software Engineering Intern'")).scalar_one()
    shown = TestClient(app).get(f"/graph/entity/{intern}").json()
    assert {k: shown[k] for k in ("kind", "start", "end", "role_of")} == {
        "kind": "role", "start": "2024-06", "end": "2024-08", "role_of": "Acme Robotics"}
    # Its summary without the model says what it is: a role, where and when, not "a project".
    assert summary.fallback(summary.gather(db, intern)).startswith(
        "Software Engineering Intern is your role at Acme Robotics, Jun 2024 to Aug 2024.")


def test_a_second_thread_named_for_the_org_hands_its_children_up_with_the_records_they_cite(db):
    """Two threads are named for Acme Robotics: the busier is its thread, and what sits under the other moves up to it,
    citing what its link there cited."""
    me(db)
    linkedin(db, positions=[("Acme Robotics", "Software Engineer", "2025-01", "")])
    db.commit()
    profile.run(db, log=None)
    kept = thread(db, "Acme Robotics", "2025-01-10", "2025-06-01")
    other = db.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES ('Project', 'thread:acme-2',
                               'Acme Robotics', '{"derived": "threads", "kind": "thread", "records": 3}')
                               RETURNING id""")).scalar_one()
    kiosk = thread(db, "Kiosk", "2025-03-01", "2025-05-01")
    record = db.execute(text("""INSERT INTO source_items (source, external_id, content_hash, title)
                                VALUES ('email', 'box/kiosk', 'h', 'Kiosk plan') RETURNING id""")).scalar_one()
    under = db.execute(text("""INSERT INTO edges (src, dst, type, extractor, props) VALUES (:c, :o, 'PART_OF',
                               'hierarchy', '{"why": "part of it"}') RETURNING id"""), {"c": kiosk, "o": other})
    db.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :r, 'pair')"),
               {"e": under.scalar_one(), "r": record})
    backbone.run(db, log=None)
    assert rows(db, """SELECT ev.source_item_id FROM edges e JOIN edge_evidence ev ON ev.edge_id = e.id
                       WHERE e.src = :c AND e.dst = :t AND e.extractor = 'backbone'""", c=kiosk, t=kept) == [(record,)]


def test_a_name_your_organization_goes_by_is_never_an_umbrella_over_its_threads(db, monkeypatch):
    """With the model on, the umbrella check asks whether a word several threads share names an organization they sit
    under, and the cheap model said yes to "Northwind" (#338), over Northwind's hiring and the field trials. Northwind
    Robotics is on your backbone already, holding its threads: "Northwind", the word the backbone knows a thread named
    for it by, is that org, never a second one above its threads. A word no org of yours goes by still can be one."""
    from igneous.graph import threads
    from igneous.graph.derived import Writer

    me_id = me(db)
    org = db.execute(text("""INSERT INTO nodes (type, key, name) VALUES ('Organization', 'org:northwind-robotics',
                             'Northwind Robotics') RETURNING id""")).scalar_one()
    db.execute(text("INSERT INTO edges (src, dst, type, extractor) VALUES (:me, :o, 'WORKED_AT', 'profile')"),
               {"me": me_id, "o": org})
    for name in ("Hiring", "Field trials"):
        tid = thread(db, name, "2025-01-05", "2025-08-20")
        for month in range(1, 9):
            record = db.execute(text("""
                INSERT INTO source_items (source, external_id, content_hash, title, body_text, occurred_at)
                VALUES ('gmail', :e, :e, 'notes for the month', 'the Northwind sync, then the Maker Guild booth', :at)
                RETURNING id"""), {"e": f"{name}/{month}", "at": datetime(2025, month, 10, tzinfo=UTC)}).scalar_one()
            message = db.execute(text("""INSERT INTO nodes (type, key, name, source_item_id)
                                         VALUES ('Message', :k, 'notes', :r) RETURNING id"""),
                                 {"k": f"fp-{name}-{month}", "r": record}).scalar_one()
            db.execute(text("INSERT INTO edges (src, dst, type, extractor) VALUES (:m, :t, 'PART_OF', 'threads')"),
                       {"m": message, "t": tid})
    monkeypatch.setattr(llm, "structured", lambda *_a, **_k: ({"umbrella": True, "confidence": 0.85}, {}))
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail")
    threads.umbrellas(db, Writer(db, threads.EXTRACTOR, threads.VERSION))
    assert rows(db, "SELECT name FROM nodes WHERE type = 'Project' AND (props->>'umbrella')::bool") == [("Maker Guild",)]


def roles_at(s, me_id: int) -> dict[str, list[tuple]]:
    """Your organizations by key, each with its roles (title, start, end, via) as its one WORKED_AT link holds them."""
    return {key: [(r["title"], r["start"], r["end"], r["via"]) for r in props["roles"]]
            for key, props in rows(s, """SELECT o.key, e.props FROM edges e JOIN nodes o ON o.id = e.dst
                                         WHERE e.src = :me AND e.type = 'WORKED_AT' AND e.extractor = 'profile'""",
                                   me=me_id)}


def test_one_organization_spelled_two_ways_keeps_every_role_and_one_degree_spelled_two_ways_is_one(db):
    """Your resume calls your employer Northwind, at northwind.test, whose people's LinkedIn says Northwind Robotics;
    your LinkedIn calls it Northwind Robotics. One organization, keyed as its people's company and named as your newest
    document names it, holding the internship from the resume and the job from LinkedIn. Your degree at State
    University is spelled two ways by the two documents, at the same dates: one degree. A lab your resume gives the
    university's domain is the university's: its job joins the degree there, and the university keeps its name."""
    me_id = me(db)
    put(db, "linkedin", "connection/kai", "Kai Lee", {"kind": "connection", "name": "Kai Lee", "email": "kai@northwind.test",
                                                      "company": "Northwind Robotics", "url": "https://linkedin.com/in/kai"})
    put(db, "linkedin", "connection/cy", "Cy Cole", {"kind": "connection", "name": "Cy Cole", "email": "cy@state.test",
                                                     "company": "State University", "url": "https://linkedin.com/in/cy"})
    linkedin(db, positions=[("Northwind Robotics", "Software Engineer", "2025-01", "")],
             education=[("State University", "Bachelor of Science - BS, Computer Science", "2020-09", "2024-05")])
    resume(db, datetime(2024, 9, 1, tzinfo=UTC),
           experience=[{"org": "Northwind", "title": "Software Engineering Intern", "start": "2024-06",
                        "end": "2024-08", "domain_hint": "northwind.test"},
                       {"org": "Robotics Lab", "title": "Research Assistant", "start": "2023-01", "end": "2023-06",
                        "domain_hint": "state.test"}],
           education=[{"school": "State University", "degree": "B.S. Computer Science", "start": "2020-09",
                       "end": "2024-05"}])
    db.commit()
    profile.run(db, log=None)
    assert roles_at(db, me_id) == {
        "org:northwind-robotics": [("Software Engineer", "2025-01", None, "your LinkedIn"),
                                   ("Software Engineering Intern", "2024-06", "2024-08", "your resume")],
        "org:state-university": [("Research Assistant", "2023-01", "2023-06", "your resume"),
                                 ("B.S. Computer Science", "2020-09", "2024-05", "your resume")]}
    assert dict(rows(db, "SELECT key, name FROM nodes WHERE type = 'Organization'")) == {
        "org:northwind-robotics": "Northwind", "org:state-university": "State University"}


def test_a_degree_your_resume_dates_only_by_graduation_is_the_one_your_linkedin_dates(db):
    """With the model on, your resume is read too. Read as the model read the student's (#338), it gives your degree
    only the month you graduate and spells it its own way; LinkedIn says when you started and finished. One degree,
    starting when LinkedIn says, so the school has no role threads and its class sits right under it."""
    me_id = me(db)
    linkedin(db, education=[("Lakeshore University", "Bachelor of Science - BS, Computer Science", "2022", "2026")])
    resume(db, datetime(2026, 2, 12, tzinfo=UTC), education=[
        {"school": "Lakeshore University", "degree": "B.S. Computer Science, minor in Environmental Science",
         "start": "", "end": "2026-05", "domain_hint": "lakeshore.example.edu"}])
    db.commit()
    profile.run(db, log=None)
    assert roles_at(db, me_id) == {"org:lakeshore-university": [
        ("B.S. Computer Science, minor in Environmental Science", "2022", "2026-05", "your resume")]}
    thread(db, "CS 341", "2024-08-26", "2024-12-13", kind="class")
    backbone.run(db, log=None)
    assert parents(db) == {"CS 341": "Lakeshore University"}


def test_a_newer_resume_wins_on_dates_and_an_older_one_adds_what_it_left_out(db):
    """Two versions of your resume: the newer one says when your job started and that it ended, and leaves out a
    summer job the older one lists. The job reads as the newer version says; the summer job stays, from the older."""
    me_id = me(db)
    resume(db, datetime(2024, 1, 15, tzinfo=UTC), experience=[
        {"org": "Acme", "title": "Software Developer", "start": "2023-06", "end": "", "domain_hint": "acme.test"},
        {"org": "Lakeside Camp", "title": "Counselor", "start": "2021-06", "end": "2021-08"}])
    resume(db, datetime(2025, 3, 1, tzinfo=UTC), experience=[
        {"org": "Acme", "title": "Software Developer", "start": "2023-07", "end": "2025-02", "domain_hint": "acme.test"}])
    db.commit()
    profile.run(db, log=None)
    assert roles_at(db, me_id) == {
        "org:acme": [("Software Developer", "2023-07", "2025-02", "your resume")],
        "org:lakeside-camp": [("Counselor", "2021-06", "2021-08", "your resume")]}
    newer, older = (r[0] for r in rows(db, "SELECT id FROM source_items WHERE source = 'fs' ORDER BY occurred_at DESC"))
    cited = dict(rows(db, """SELECT o.key, e.props->'roles'->0->>'source_item_id' FROM edges e JOIN nodes o ON o.id = e.dst
                             WHERE e.type = 'WORKED_AT' AND e.extractor = 'profile'"""))
    assert cited == {"org:acme": str(newer), "org:lakeside-camp": str(older)}


def test_a_resume_is_found_by_its_headings_whatever_its_file_is_called(db):
    """A resume saved as "Mo Self.pdf" is laid out like one (Experience and Education headings, each on its own line)
    and is read; a letter that only mentions experience and education in passing isn't a candidate."""
    me_id = me(db)
    when = datetime(2025, 5, 1, tzinfo=UTC)
    body = ("Mo Self\nmo@self.test\n\nExperience\nSoftware Developer, Acme, 2023 - present\n\nEducation\n"
            "B.S. Computer Science, State University\n" + "Built telemetry tools. " * 40)
    put(db, "fs", "docs/mo.pdf", "Mo Self.pdf", {"path": "docs/mo.pdf"}, when, body)
    put(db, "fs", "docs/letter.pdf", "Letter to Ana.pdf", {"path": "docs/letter.pdf"}, when,
        "Dear Ana,\nYour experience and education make you a great fit. " * 20)
    llm.cache_store(profile.cache_key(body), {
        "is_about_owner": True, "person_name": "Mo Self", "projects": [], "education": [],
        "experience": [{"org": "Acme", "title": "Software Developer", "start": "2023-01", "end": "", "domain_hint": "",
                        "parent": "", "project": ""}]})
    db.commit()
    assert [d.title for d in profile.documents(db)] == ["Mo Self.pdf"]
    profile.run(db, log=None)
    assert roles_at(db, me_id) == {"org:acme": [("Software Developer", "2023-01", None, "your resume")]}


def test_your_profile_lists_each_role_where_it_comes_from_your_projects_and_what_it_is_read_from(db):
    """GET /graph/you, for your own panel: each role newest first under its organization, with its dates, where it
    comes from and the record that lists it, the role's own thread where the org has several roles; the projects your
    resume names; and the records it is read from. 404 while no source says who you are."""
    client = TestClient(app)
    assert client.get("/graph/you").status_code == 404
    me(db)
    linkedin(db, positions=[("Northwind Robotics", "Software Engineer", "2025-01", "", "Telemetry for the boats.")])
    resume(db, datetime(2024, 9, 1, tzinfo=UTC),
           experience=[{"org": "Northwind Robotics", "title": "Software Engineering Intern", "start": "2024-06",
                        "end": "2024-08"}],
           projects=[{"name": "Tidepool", "org": "Northwind Robotics"}])
    db.commit()
    profile.run(db, log=None)
    (key,) = rows(db, "SELECT key FROM thread_registry WHERE origin = 'profile'")[0]
    db.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES ('Project', :k, 'Tidepool',
                       '{"derived": "threads", "kind": "project", "start": "2024-07-01T12:00:00+00:00"}')"""),
               {"k": key})  # the thread the threads stage builds from the pinned row, once records name it
    backbone.run(db, log=None)
    got = client.get("/graph/you").json()
    resume_id, linkedin_id = (rows(db, f"SELECT id FROM source_items WHERE source = '{x}'")[0][0] for x in ("fs", "linkedin"))
    org = rows(db, "SELECT id FROM nodes WHERE type = 'Organization'")[0][0]
    threads = dict(rows(db, "SELECT props->>'title', id FROM nodes WHERE type = 'Project' AND props->>'kind' = 'role'"))
    assert [(h["org"], h["title"], h["start"], h["end"], h["via"], h["source"], h["thread"], h["description"])
            for h in got["history"]] == [
        ({"id": org, "name": "Northwind Robotics"}, "Software Engineer", "2025-01", None, "your LinkedIn",
         linkedin_id, threads["Software Engineer"], "Telemetry for the boats."),
        ({"id": org, "name": "Northwind Robotics"}, "Software Engineering Intern", "2024-06", "2024-08",
         "your resume", resume_id, threads["Software Engineering Intern"], None)]
    assert [p["name"] for p in got["projects"]] == ["Tidepool"]
    assert {d["id"] for d in got["documents"]} == {resume_id, linkedin_id}


def test_your_name_for_a_role_stays_when_its_organization_takes_its_peoples_name(db):
    """Your resume lists two roles at ACME, at acme.test: org:acme, a thread per role, and you rename the internship's.
    Then Ana's card says acme.test is Acme Robotics: the organization is org:acme-robotics, and so are its roles'
    threads (backbone:org:acme-robotics/...), the internship's still by your name."""
    me(db)
    resume(db, datetime(2025, 9, 1, tzinfo=UTC), experience=[
        {"org": "ACME", "title": "Software Engineer", "start": "2025-01", "domain_hint": "acme.test"},
        {"org": "ACME", "title": "Software Engineering Intern", "start": "2024-06", "end": "2024-08",
         "domain_hint": "acme.test"}])
    db.commit()
    stages = ["profile", "organizations", "backbone"]
    pipeline.run(db, stages)
    intern = db.execute(text("SELECT id FROM nodes WHERE key = 'backbone:org:acme/software-engineering-intern'")).scalar()
    renamed = TestClient(app).post(f"/graph/entity/{intern}/rename", json={"name": "My internship"}).json()
    assert renamed["applied"] == "now"
    card(db, "acct/people/1", "Ana Ames", emails=["ana@acme.test"], orgs=["Acme Robotics"])
    db.commit()
    pipeline.run(db, stages)
    assert dict(rows(db, "SELECT key, name FROM nodes WHERE key LIKE 'backbone:%' ORDER BY key")) == {
        "backbone:org:acme-robotics": "ACME", "backbone:org:acme-robotics/software-engineer": "Software Engineer",
        "backbone:org:acme-robotics/software-engineering-intern": "My internship"}


def test_overlapping_roles_leave_a_thread_both_hold_under_the_org(db):
    """At State University: a degree, a TA job and a research job that overlap it in spring. A class goes under the
    degree whatever job overlaps it; work goes under the one job whose dates hold it, and work both jobs hold stays
    under the university."""
    me(db)
    linkedin(db, positions=[("State University", "Teaching Assistant", "2023-09", "2024-05"),
                            ("State University", "Research Assistant", "2024-01", "2024-08")],
             education=[("State University", "BS Computer Science", "2021-09", "2025-05")])
    resume(db, datetime(2024, 9, 1, tzinfo=UTC), experience=[],
           projects=[{"name": n, "org": "State University"} for n in ("Grading", "Robot Lab", "Survey")])
    db.commit()
    profile.run(db, log=None)
    thread(db, "CS 401", "2023-10-01", "2023-12-10", kind="class")
    thread(db, "Grading", "2023-10-01", "2023-12-01", kind="TA job")
    thread(db, "Robot Lab", "2024-02-01", "2024-04-01", kind="research")
    thread(db, "Survey", "2024-06-01", "2024-07-15", kind="research")
    backbone.run(db, log=None)
    assert parents(db) == {
        "BS Computer Science": "State University", "Teaching Assistant": "State University",
        "Research Assistant": "State University",
        "CS 401": "BS Computer Science", "Grading": "Teaching Assistant", "Survey": "Research Assistant",
        "Robot Lab": "State University"}


ME = "mo@self.test"
T0 = datetime(2024, 9, 2, 15, tzinfo=UTC)


def found(s, name: str, term: str, sender: str, subjects: list[str], start: int, kind: str = "thread",
          key: str | None = None, named_from: str = "records", body: str = "{subject}. See you then.") -> int:
    """A thread the threads stage found, with its records: mail from `sender` with these subjects (and `body`), a week
    apart from day `start`. Without the model a thread's kind is 'thread' and its name is its term and months."""
    from pipeline_data import mail

    refs = [f"{term}-{i}" for i in range(len(subjects))]
    for ref, subject, i in zip(refs, subjects, range(len(subjects)), strict=True):
        mail(s, ref, sender, [ME], subject, T0 + timedelta(days=start + 7 * i), body=body.format(subject=subject))
    s.commit()
    from igneous.graph import spine
    spine.run(s)
    tid = s.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES ('Project', :k, :n, CAST(:p AS jsonb))
                            RETURNING id"""), {"k": key or f"thread:{term.lower()}", "n": name, "p": json.dumps({
                                "derived": "threads", "kind": kind, "terms": [term], "records": len(refs),
                                "named_from": named_from, "start": (T0 + timedelta(days=start)).isoformat(),
                                "end": (T0 + timedelta(days=start + 7 * len(refs))).isoformat()})}).scalar_one()
    s.execute(text("""INSERT INTO edges (src, dst, type, extractor, confidence)
                      SELECT n.id, :t, 'PART_OF', 'threads', 0.6 FROM nodes n JOIN source_items si ON si.id = n.source_item_id
                      WHERE n.type = 'Message' AND si.external_id = ANY(:r)"""), {"t": tid, "r": refs})
    return tid


def test_only_what_an_org_holds_goes_under_it_by_its_domain(db):
    """Mo studied at State University and works at Acme Robotics, and wrote with people at both domains. A class, and
    the capstone most of whose mail names it, go under the school; a trip and a side project with classmates, and a
    project with them the model calls a project, don't. At Acme: the hiring thread named for it, all of whose mail is
    with acme.test, is Acme's own thread (no other is made), and the work project the LinkedIn description of the job
    names and work the model judged work go under it; a thread whose kind no one knows doesn't."""
    me(db)
    linkedin(db, positions=[("Acme Robotics", "Engineer", "2025-01", "", "Built Atlas, the fleet dashboard.")],
             education=[("State University", "BS", "2021-09", "2025-05")])
    db.commit()
    profile.run(db, log=None)
    db.execute(text("""UPDATE nodes SET props = props || jsonb_build_object('domains', jsonb_build_array(
                           CASE name WHEN 'State University' THEN 'state.edu' ELSE 'acme.test' END))
                       WHERE type = 'Organization'"""))
    found(db, "CS 401 · Sep-Oct 2024", "CS 401", "cy@state.edu", ["CS 401 homework 1", "CS 401 homework 2",
                                                                  "CS 401 midterm"], 0)
    found(db, "Harborline · Nov 2024", "Harborline", "cy@state.edu", ["Harborline team (CS 481)", "CS 481: Harborline demo",
                                                                      "Harborline repo"], 60)
    found(db, "Lisbon · Mar 2025", "Lisbon", "cy@state.edu", ["Lisbon flights", "Lisbon hostel", "Lisbon!"], 180)
    found(db, "Spring break trip", "Sintra", "cy@state.edu", ["Sintra day trip", "Sintra tickets", "Sintra photos"],
          185, kind="trip")
    found(db, "Tidepool", "Tidepool", "cy@state.edu", ["Tidepool alerts", "Tidepool sensors", "Tidepool launch"], 200,
          kind="project", key="profile:tidepool", named_from="profile")
    found(db, "Hackathon app", "Kestrel", "cy@state.edu", ["Kestrel app", "Kestrel demo", "Kestrel bugs"], 210,
          kind="project")
    found(db, "Acme · Dec 2024", "Acme", "jo@acme.test", ["Acme interview", "Acme offer", "Acme start date"], 90)
    found(db, "Atlas · Feb 2025", "Atlas", "jo@acme.test", ["Atlas review", "Atlas bugs", "Atlas launch"], 160)
    found(db, "Quarterly · Mar 2025", "Quarterly", "jo@acme.test", ["Quarterly plan", "Quarterly numbers",
                                                                     "Quarterly review"], 190)
    found(db, "Beacon rollout", "Beacon", "jo@acme.test", ["Beacon rollout", "Beacon fixes", "Beacon done"], 220,
          kind="work project")
    backbone.run(db, log=None)
    assert parents(db) == {"CS 401 · Sep-Oct 2024": "State University", "Harborline · Nov 2024": "State University",
                           "Atlas · Feb 2025": "Acme · Dec 2024", "Beacon rollout": "Acme · Dec 2024"}
    assert rows(db, """SELECT p.name, o.name, p.props->>'org_why' FROM nodes p JOIN nodes o ON o.id = (p.props->>'org')::bigint
                       WHERE p.type = 'Project' ORDER BY 2""") == [
        ("Acme · Dec 2024", "Acme Robotics", "named for the organization; 100% of its conversations involve acme.test"),
        ("State University", "State University", "organization on your resume")]
    why = dict(rows(db, """SELECT c.name, e.props->>'why' FROM edges e JOIN nodes c ON c.id = e.src
                           WHERE e.type = 'PART_OF' AND e.extractor = 'backbone'"""))
    assert why["Harborline · Nov 2024"] == "most of its records name CS 481; 100% of its conversations involve state.edu"
    assert why["Atlas · Feb 2025"] == "what you wrote about your Engineer role (since Jan 2025) names Atlas"
    assert why["Beacon rollout"] == "a work project; 100% of its conversations involve acme.test"
    # "This is wrong" on the hiring under Acme, said while Acme had a thread of its own: it isn't Acme's.
    db.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, verdict, source, evidence)
                       SELECT 'Project:' || c.key, 'Project:backbone:' || o.key, 'PART_OF', 'backbone', 'drop', 'user', ''
                       FROM nodes c, nodes o WHERE c.name = 'Acme · Dec 2024' AND o.name = 'Acme Robotics'
                         AND o.type = 'Organization'"""))
    backbone.run(db, log=None)
    assert "Acme · Dec 2024" not in parents(db)
    assert parents(db)["Beacon rollout"] == "Acme Robotics"  # the thread made for Acme


def test_why_shows_a_placement_by_its_own_link_and_this_is_wrong_keeps_it_out(db, monkeypatch):
    """The explorer draws a class the backbone placed under State University as linked to the university, which
    stands for its own thread. Why shows the placement itself (its reason and its records), drawn between the two;
    "This is wrong" on it takes it out, and the next build doesn't place the class there again."""
    me(db)
    linkedin(db, education=[("State University", "BS", "2021-09", "2025-05")])
    db.commit()
    profile.run(db, log=None)
    db.execute(text("""UPDATE nodes SET props = props || '{"domains": ["state.edu"]}' WHERE type = 'Organization'"""))
    found(db, "CS 401 · Sep-Oct 2024", "CS 401", "cy@state.edu", ["CS 401 homework 1", "CS 401 homework 2",
                                                                  "CS 401 midterm"], 0)
    backbone.run(db, log=None)
    school = db.execute(text("SELECT id FROM nodes WHERE type = 'Organization'")).scalar_one()
    course = db.execute(text("SELECT id FROM nodes WHERE name = 'CS 401 · Sep-Oct 2024'")).scalar_one()
    client = TestClient(app)
    why = client.get("/graph/explain", params={"a": school, "b": course}).json()
    (link,) = why["direct"]
    assert (link["src"], link["dst"], link["src_name"], link["dst_name"]) == (
        course, school, "CS 401 · Sep-Oct 2024", "State University")
    assert link["why"] == "most of its records name CS 401; 100% of its conversations involve state.edu"
    assert sorted(card["title"] for card in link["evidence"]) == ["CS 401 homework 1", "CS 401 homework 2",
                                                                  "CS 401 midterm"]
    assert not link["stated"] and why["path"] is None
    # What it is part of, to an MCP client too, is the university, not its thread.
    monkeypatch.setattr(llm.settings, "llm_sources", "gmail,linkedin")  # what names them: the client may see them
    assert [p["node_id"] for p in mcp_call("open_node", node_id=course)["part_of"]] == [school]
    wrong = client.post("/graph/edge/wrong", json={"edge": link["id"]}).json()
    # The pair it reports is the one drawn (the university and the class), no longer linked; so is the correction the
    # Why panel lists.
    assert [(p["a"], p["b"], p["still_linked"]) for p in wrong["pairs"]] == [(*sorted((school, course)), False)]
    after = client.get("/graph/explain", params={"a": school, "b": course}).json()
    assert after["direct"] == []
    assert [(c["src"], c["dst"], c["src_name"], c["dst_name"]) for c in after["corrections"]] == [
        (course, school, "CS 401 · Sep-Oct 2024", "State University")]
    backbone.run(db, log=None)  # the next build: the class is still one, and still mostly the school's mail
    assert "CS 401 · Sep-Oct 2024" not in parents(db)
    # An organization and its own thread are one thing drawn: asking why they are connected is asking about one.
    thread = db.execute(text("SELECT (props->>'thread')::bigint FROM nodes WHERE id = :o"), {"o": school}).scalar()
    assert client.get("/graph/explain", params={"a": school, "b": thread}).status_code == 422
    # Undone, the placement is back: its link to the university's thread joins the pair drawn again.
    back = client.delete(f"/overrides/{wrong['override_id']}").json()
    assert [(p["a"], p["b"], p["still_linked"]) for p in back["pairs"]] == [(*sorted((school, course)), True)]


def mcp_call(tool: str, **args) -> dict:
    import asyncio

    from igneous import mcp_server

    result = asyncio.run(mcp_server.server.call_tool(tool, args))
    assert not result.is_error, result.content[0].text
    return json.loads(result.content[0].text)


def school_and_job(s) -> None:
    """Mo studied at State University (state.edu) and was a TA there, and works at Acme Robotics (acme.test) as an
    engineer and, from June, also as team lead; LinkedIn says what each job was about."""
    me(s)
    linkedin(s, positions=[("Acme Robotics", "Engineer", "2025-01", "", "Built Atlas, the fleet dashboard, all summer."),
                           ("Acme Robotics", "Team Lead", "2025-06", "", "Ran the Beacon rollout."),
                           ("State University", "Teaching Assistant", "2024-09", "2024-12", "")],
             education=[("State University", "BS", "2021-09", "2025-05")])
    s.commit()
    profile.run(s, log=None)
    s.execute(text("""UPDATE nodes SET props = props || jsonb_build_object('domains', jsonb_build_array(
                          CASE name WHEN 'State University' THEN 'state.edu' ELSE 'acme.test' END))
                      WHERE type = 'Organization'"""))


def test_the_kind_a_model_judged_says_what_a_thread_is_before_the_course_codes_in_its_mail(db):
    """A trip with a TA (whose signature names her course on every message) is still a trip; a thread named without
    the model whose mail names a course only in what it quotes and in signatures is no class; "has 300" is no course.
    A project the model calls a project is neither work nor a class; one it calls a TA job is work, under the TA job;
    a demo day the model calls an event, most of whose own mail names CS 481, is a class, under the degree."""
    school_and_job(db)
    signed = "{subject}. See you then.\n\nThanks,\nCy\nTeaching Assistant, CS 210"
    found(db, "Lake trip", "Lake", "cy@state.edu", ["Lake cabin", "Lake food", "Lake photos"], 10, kind="trip",
          body=signed)
    found(db, "Owl · Oct 2024", "Owl", "cy@state.edu", ["Owl notes", "Owl plan", "Owl ideas"], 20, body=(
        "{subject}: the tracker has 300 owls now.\n\nOn Monday, Cy wrote:\n> CS 210 lab moved\n\n--\nCy, CS 210 TA"))
    found(db, "Kestrel", "Kestrel", "cy@state.edu", ["Kestrel app", "Kestrel demo", "Kestrel bugs"], 30, kind="project")
    found(db, "Grading", "Grading", "cy@state.edu", ["Grading week 1", "Grading week 2", "Grading week 3"], 40,
          kind="teaching assistant")
    found(db, "Demo Day", "Demo Day", "cy@state.edu", ["Demo Day plan", "Demo Day booth", "Demo Day!"], 60, kind="event",
          body="{subject}: the CS 481 teams present at noon.")
    backbone.run(db, log=None)
    assert {c: p for c, p in parents(db).items() if c in ("Lake trip", "Owl · Oct 2024", "Kestrel", "Grading",
                                                           "Demo Day")} == {
        "Grading": "Teaching Assistant", "Demo Day": "BS"}


def test_what_you_wrote_about_a_role_puts_a_thread_under_that_role_before_anything_is_inferred(db):
    """Atlas falls in both Acme jobs' dates and most of its mail is with the university, where Mo had a TA job: the
    Engineer description names it, so it goes under Engineer, whose dates alone wouldn't tell. A trip called Summer in
    the same months isn't what "all summer" in the description names."""
    school_and_job(db)
    found(db, "Atlas · Jul 2025", "Atlas", "cy@state.edu", ["Atlas review", "Atlas bugs", "Atlas launch"], 300,
          kind="work project")
    found(db, "Summer", "Summer", "jo@acme.test", ["Summer plans", "Summer cabin", "Summer pics"], 310, kind="trip")
    backbone.run(db, log=None)
    assert parents(db).get("Atlas · Jul 2025") == "Engineer" and "Summer" not in parents(db)
    why = dict(rows(db, """SELECT c.name, e.props->>'why' FROM edges e JOIN nodes c ON c.id = e.src
                           WHERE e.type = 'PART_OF' AND e.extractor = 'backbone'"""))
    assert why["Atlas · Jul 2025"] == "what you wrote about your Engineer role (since Jan 2025) names Atlas"


def test_this_is_wrong_under_a_role_leaves_the_org_and_under_the_org_leaves_its_roles_too(db):
    """Beacon is placed under the Team Lead job (what Mo wrote about it names Beacon). "This is wrong" there: the next
    build puts it under Acme Robotics itself. "This is wrong" on that: it stays out of Acme and its roles."""
    school_and_job(db)
    beacon = found(db, "Beacon", "Beacon", "jo@acme.test", ["Beacon rollout", "Beacon fixes", "Beacon done"], 320,
                   kind="work project")
    client = TestClient(app)
    backbone.run(db, log=None)
    for expected in ("Team Lead", "Acme Robotics", None):
        assert parents(db).get("Beacon") == expected
        if expected:
            link = db.execute(text("""SELECT id FROM edges WHERE src = :t AND type = 'PART_OF' AND extractor = 'backbone'"""),
                              {"t": beacon}).scalar_one()
            assert client.post("/graph/edge/wrong", json={"edge": link}).json()["applied"] == "now"
            backbone.run(db, log=None)
