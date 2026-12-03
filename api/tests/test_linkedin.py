"""LinkedIn export importer. Synthetic CSVs only; DB tests run in the throwaway test database."""
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import text

from igneous.connectors import linkedin
from igneous.connectors.base import stored
from igneous.db import SessionLocal

TOKEN = "ghp_" + "Q" * 36
FILES = {
    "Profile.csv": 'First Name,Last Name,Headline,Summary,Industry,Geo Location,Birth Date\n'
                   'Pat,Example,Builder of things,"Wrote code, a lot.",Software,Nowhere,Jan 1\n',
    "Positions.csv": 'Company Name,Title,Description,Location,Started On,Finished On\n'
                     f'Acme Corp,Engineer,"Built the thing {TOKEN}",Ohio,Jun 2025,\n'
                     'Old Co,Intern,,,"Sep 2023","Dec 2023"\n',
    "Education.csv": 'School Name,Start Date,End Date,Notes,Degree Name,Activities\n'
                     'Example University,2023,2026,,BS Computer Science,\n',
    "Projects.csv": 'Title,Description,Url,Started On,Finished On\nWidget Tracker,Tracks widgets,http://x.test,Jan 2025,\n',
    "Skills.csv": "Name\nPython\nGo\n",
    "Connections.csv": 'Notes:\n"When exporting your connection data, you may notice that some emails are missing."\n\n'
                       "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
                       "Sam,Lee,https://www.linkedin.com/in/sam-lee-123,sam.lee@linkedin-test.example,Globex,Manager,03 Mar 2024\n"
                       "Kim,Wu,https://www.linkedin.com/in/kim-wu,,Globex,Analyst,10 Apr 2024\n"
                       ",,,,,,\n",
}


def write_zip(path: Path, files: dict = FILES, prefix: str = "") -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, content in files.items():
            zf.writestr(prefix + name, content)
    return path


@pytest.fixture
def zpath(tmp_path):
    return write_zip(tmp_path / "Basic_LinkedInDataExport.zip", prefix="export/")


def test_parse_profile_and_connections(zpath):
    items, report = linkedin.find_items([zpath])
    by_id = {i.external_id: i for i in items}
    assert set(by_id) == {"profile", "connection/sam-lee-123", "connection/kim-wu"}
    assert report["connections"] == 2 and report["positions"] == 2 and report["education"] == 1
    prof = by_id["profile"].raw_meta
    assert prof["profile"] == {
        "is_about_owner": True, "person_name": "Pat Example",
        "experience": [
            {"org": "Acme Corp", "title": "Engineer", "start": "2025-06", "end": "", "domain_hint": ""},
            {"org": "Old Co", "title": "Intern", "start": "2023-09", "end": "2023-12", "domain_hint": ""}],
        # LinkedIn gives education as years: they stay years, never January and December.
        "education": [{"school": "Example University", "degree": "BS Computer Science", "start": "2023",
                       "end": "2026"}],
        "projects": [{"name": "Widget Tracker", "description": "Tracks widgets", "org": ""}]}
    assert prof["skills"] == ["Python", "Go"]
    assert "Birth Date" not in str(prof) and "Nowhere" not in str(prof)
    stored_profile = stored(by_id["profile"])  # redacted as it is stored, like every source's items
    assert TOKEN not in stored_profile.body_text and TOKEN not in str(stored_profile.raw_meta)
    assert stored_profile.raw_meta["redactions"] == 2  # the body's and the position's description
    sam = by_id["connection/sam-lee-123"]
    assert sam.raw_meta["email"] == "sam.lee@linkedin-test.example" and sam.raw_meta["connected_on"] == "2024-03-03"
    assert sam.raw_meta["company"] == "Globex" and sam.title == "Sam Lee"
    assert by_id["connection/kim-wu"].raw_meta["email"] is None


def test_folder_connections_only_and_missing_columns(tmp_path):
    (tmp_path / "Connections.csv").write_text(FILES["Connections.csv"].replace("URL,", "Profile URL,"))
    items, report = linkedin.find_items([tmp_path])
    assert [i.external_id for i in items] == ["connection/sam-lee-123", "connection/kim-wu"]
    assert report["profile"] == 0
    (tmp_path / "Connections.csv").write_text("First Name,Last Name\nNo,Url\n")  # no URL, no date: hashed id
    items, _ = linkedin.find_items([tmp_path])
    assert len(items) == 1 and items[0].external_id.startswith("connection/h-")


def test_the_export_zips_are_closed_once_read(zpath, tmp_path, monkeypatch):
    opened = []

    class Recorded(zipfile.ZipFile):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            opened.append(self)

    monkeypatch.setattr(linkedin.zipfile, "ZipFile", Recorded)
    linkedin.preflight([zpath])
    linkedin.find_items([zpath])
    with pytest.raises(linkedin.LinkedInError):  # a later path that isn't an export closes the zips before it
        linkedin.preflight([zpath, tmp_path / "notes.txt"])
    assert len(opened) == 3 and all(zf.fp is None for zf in opened)


def test_preflight_rejects_empty(tmp_path):
    (tmp_path / "other.csv").write_text("a,b\n1,2\n")
    with pytest.raises(linkedin.LinkedInError):
        linkedin.preflight([tmp_path])


@pytest.fixture
def db(committed_db):
    """These tests commit through their own sessions (as an import does): start from an empty graph."""
    yield committed_db


def test_reimport_is_noop_and_graph(db, zpath):
    from igneous.graph import spine
    from igneous.graph.invariants import check_graph

    with SessionLocal() as s:
        first = linkedin.run_import(s, [zpath])
        assert first["inserted"] == 3 and first["unchanged"] == 0
    with SessionLocal() as s:
        second = linkedin.run_import(s, [zpath])
        assert second["inserted"] == 0 and second["updated"] == 0 and second["unchanged"] == 3
    with SessionLocal() as s:
        # an existing mail identity for Sam, named only by its address
        s.execute(text("""INSERT INTO nodes (type, key, name, props) VALUES
            ('Person', 'sam.lee@linkedin-test.example', 'sam.lee@linkedin-test.example', '{}')
            ON CONFLICT DO NOTHING"""))
        s.commit()
        spine.run(s)
        sam = s.execute(text("SELECT id, name, props FROM nodes WHERE type='Person' "
                             "AND key='sam.lee@linkedin-test.example'")).one()
        assert sam.name == "Sam Lee" and sam.props["named_by"] == "linkedin"
        same = s.execute(text("""SELECT count(*) FROM edges e JOIN nodes l ON l.id IN (e.src, e.dst)
                                 WHERE e.type='SAME_AS' AND e.extractor='linkedin' AND l.key='linkedin:sam-lee-123'
                                   AND :sam IN (e.src, e.dst)"""), {"sam": sam.id}).scalar()
        assert same == 1
        members = s.execute(text("""SELECT p.name, o.key, o.name FROM edges e JOIN nodes p ON p.id = e.src
                                    JOIN nodes o ON o.id = e.dst
                                    WHERE e.type='MEMBER_OF' AND e.extractor='linkedin' AND o.name = 'Globex'
                                    ORDER BY p.name""")).all()
        # The company is keyed by its own name, never by a connection's email domain.
        assert [(m[0], m[1]) for m in members] == [("Kim Wu", "org:globex"), ("Sam Lee", "org:globex")]
        # The profile is yours: it names the owner.
        assert s.execute(text("SELECT name, props->>'self' FROM nodes WHERE type='Person' AND key='me'")).one() \
            == ("Pat Example", "true")
        assert [v for v in check_graph(s) if v.details and v.details.get("edge_type") in ("MEMBER_OF", "SAME_AS")
                and v.edge_id in set(s.execute(text("SELECT id FROM edges WHERE extractor='linkedin'")).scalars())] == []
        n_edges = s.execute(text("SELECT count(*) FROM edges WHERE extractor='linkedin'")).scalar()
        # building the same records again adds nothing
        s.execute(text("UPDATE source_items SET spined_hash = NULL WHERE source = 'linkedin'"))
        s.commit()
        spine.run(s)
        assert s.execute(text("SELECT count(*) FROM edges WHERE extractor='linkedin'")).scalar() == n_edges


def test_content_change_updates(db, tmp_path, zpath):
    with SessionLocal() as s:
        linkedin.run_import(s, [zpath])
        changed = dict(FILES, **{"Skills.csv": "Name\nPython\nRust\n"})
        stats = linkedin.run_import(s, [write_zip(tmp_path / "b.zip", changed)])
        assert stats["updated"] == 1 and stats["unchanged"] == 2


def test_the_profile_stage_reads_linkedin_without_a_model(db, zpath, monkeypatch):
    """The export states positions, schools and projects outright: the backbone needs no model call."""
    from igneous import llm
    from igneous.graph import profile

    def no_model(*_args, **_kwargs):
        raise AssertionError("no model call for a LinkedIn profile")

    monkeypatch.setattr(llm, "chat", no_model)
    with SessionLocal() as s:
        linkedin.run_import(s, [zpath])
        s.execute(text("INSERT INTO nodes (type, key, name, props) VALUES "
                       "('Person', 'me', 'Pat Example', '{\"self\": true}')"))
        s.commit()
        try:
            stats = profile.run(s, log=None)
            assert stats["documents"] == 1 and stats["orgs"] == 2 and stats["schools"] == 1
            worked = dict(s.execute(text("""
                SELECT o.name, e.props->>'why' FROM edges e JOIN nodes o ON o.id = e.dst
                WHERE e.type = 'WORKED_AT' AND e.extractor = 'profile' ORDER BY 1""")).all())
            assert worked == {"Acme Corp": "your LinkedIn: Engineer", "Old Co": "your LinkedIn: Intern",
                              "Example University": "your LinkedIn: BS Computer Science"}
            assert s.execute(text("SELECT name FROM thread_registry WHERE origin = 'profile'")).scalars().all() \
                == ["Widget Tracker"]
        finally:
            s.execute(text("DELETE FROM edges WHERE extractor = 'profile'"))
            s.execute(text("DELETE FROM thread_registry WHERE origin = 'profile'"))
            s.execute(text("DELETE FROM nodes WHERE (type = 'Person' AND key = 'me') OR (type = 'Organization' "
                           "AND props->>'named_by' = 'profile')"))
            s.commit()
