"""The migration chain, and the schema check every entry point runs before touching data."""
import click
import pytest
from conftest import API, TEST_DB
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from igneous import db as dbm
from igneous.config import settings


def _schema(url: str) -> dict:
    """Every column, index and constraint in the public schema, comparable across databases."""
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            return {
                "columns": c.execute(text("""
                    SELECT table_name, column_name, data_type, column_default, is_nullable
                    FROM information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2""")).all(),
                "indexes": c.execute(text("""
                    SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1""")).all(),
                "constraints": c.execute(text("""
                    SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint
                    WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2""")).all(),
            }
    finally:
        engine.dispose()


def test_the_chain_has_one_head():
    assert len(dbm._script().get_heads()) == 1


def test_downgrading_to_base_and_upgrading_again_gives_the_fresh_schema(test_db, monkeypatch):
    from alembic import command
    from alembic.config import Config

    name = f"{TEST_DB}_roundtrip"
    url = make_url(settings.database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    monkeypatch.setattr(settings, "database_url", url)  # migrations/env.py connects to settings.database_url
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        command.upgrade(config, "head")
        fresh = _schema(url)
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        assert _schema(url) == fresh
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_organizations_keyed_by_company_name_converge_on_one_node_each(test_db, monkeypatch):
    """Migration 0009: company:<slug> (contact cards) and name:<slug> (model mentions) become org:<slug>, merging into
    an org: node that already exists; changes pending in the old shared flag carry over to entity resolution."""
    from alembic import command
    from alembic.config import Config

    name = f"{TEST_DB}_orgkeys"
    url = make_url(settings.database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    monkeypatch.setattr(settings, "database_url", url)  # migrations/env.py connects to settings.database_url
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        command.upgrade(config, "0008")
        engine = create_engine(url)
        with engine.begin() as c:
            ids = dict(c.execute(text("""
                INSERT INTO nodes (type, key, name) VALUES ('Person', 'sam@x.test', 'Sam'), ('Message', 'm1', 'Hi'),
                    ('Organization', 'company:acme-inc', 'Acme Inc'), ('Organization', 'name:acme-inc', 'Acme, Inc.'),
                    ('Organization', 'org:globex', 'Globex'), ('Organization', 'company:globex', 'Globex')
                RETURNING key, id""")).all())
            c.execute(text("""
                INSERT INTO edges (src, dst, type, extractor) VALUES
                    (:sam, :acme_card, 'WORKED_AT', 'organizations'), (:m1, :acme_mention, 'MENTIONS', 'llm-extract'),
                    (:sam, :globex_card, 'WORKED_AT', 'organizations')"""),
                      {"sam": ids["sam@x.test"], "m1": ids["m1"], "acme_card": ids["company:acme-inc"],
                       "acme_mention": ids["name:acme-inc"], "globex_card": ids["company:globex"]})
            c.execute(text("INSERT INTO dirty_rebuild VALUES (true)"))
        command.upgrade(config, "head")
        with engine.connect() as c:
            orgs = c.execute(text("SELECT key FROM nodes WHERE type = 'Organization' ORDER BY key")).scalars().all()
            links = c.execute(text("""SELECT a.key, e.type, b.key FROM edges e JOIN nodes a ON a.id = e.src
                                      JOIN nodes b ON b.id = e.dst ORDER BY 1, 2, 3""")).all()
            pending = c.execute(text("SELECT stage FROM pipeline_changes")).scalars().all()
        engine.dispose()
        assert orgs == ["org:acme-inc", "org:globex"]
        assert [tuple(r) for r in links] == [("m1", "MENTIONS", "org:acme-inc"), ("sam@x.test", "WORKED_AT", "org:acme-inc"),
                                             ("sam@x.test", "WORKED_AT", "org:globex")]
        assert pending == ["resolve"]
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_corrections_become_intents_and_dropped_links_one_row_each(test_db, monkeypatch):
    """The corrections migration on a database written by the code before it: what the verifier dropped is one row
    per natural key (stale and orphaned rows go), an unlink in the older format is your rejection of the pair, the
    links you added are intents, a thread named without the model is unjudged, and a candidate a failed model call
    rejected is judged again. Downgrading and upgrading again keeps it all."""
    from alembic import command
    from alembic.config import Config

    revision = next(r for r in dbm._script().walk_revisions() if (r.doc or "").startswith("Corrections as intents"))
    name = f"{TEST_DB}_intents"
    url = make_url(settings.database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    monkeypatch.setattr(settings, "database_url", url)  # migrations/env.py connects to settings.database_url
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        command.upgrade(config, revision.down_revision)
        engine = create_engine(url)
        with engine.begin() as c:
            ids = dict(c.execute(text("""
                INSERT INTO nodes (type, key, name) VALUES ('Person', 'pat@x.test', 'Pat'),
                    ('Project', 'thread:a', 'Atlas'), ('Project', 'thread:b', 'Kiosk'), ('Project', 'project:c', 'Cy')
                RETURNING key, id""")).all())
            pat, a, b = (ids[k] for k in ("pat@x.test", "thread:a", "thread:b"))
            c.execute(text("""
                INSERT INTO edges_dropped (id, src, dst, type, extractor) VALUES
                    (90, :pat, :a, 'INVOLVED_IN', 'threads'), (91, :pat, :a, 'INVOLVED_IN', 'threads'),
                    (92, :pat, :a, 'INVOLVED_IN', 'threads'), (93, :pat, :b, 'RELATED_TO', 'threads'),
                    (94, :pat, 999999, 'INVOLVED_IN', 'threads')"""), {"pat": pat, "a": a, "b": b})
            c.execute(text("""
                INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, confidence, source)
                VALUES ('Person:pat@x.test', 'Project:thread:a', 'INVOLVED_IN', 'threads', 'd', 'drop', 0.9, 'model')"""))
            c.execute(text("""INSERT INTO overrides (op, node_keys) VALUES
                              ('unlink', ARRAY['Project:project:c', 'Person:pat@x.test'])"""))
            c.execute(text("""
                INSERT INTO edges (src, dst, type, extractor, props) VALUES
                    (:a, :b, 'PART_OF', 'user', '{}'), (:pat, :b, 'RELATED_TO', 'user', '{"why": "you added this"}')
            """), {"a": a, "b": b, "pat": pat})
            c.execute(text("""
                INSERT INTO thread_registry (key, name, kind, terms, status, origin) VALUES
                    ('thread:p', 'Portland · Aug 2025', 'thread', '{Portland}', 'active', 'burst'),
                    ('thread:q', 'Quiz · May 2025', 'thread', '{Quiz}', 'rejected', 'burst'),
                    ('thread:r', 'Rent', 'chore', '{Rent}', 'rejected', 'burst')"""))
        for _ in range(2):  # the upgrade, then a downgrade and the upgrade again
            command.upgrade(config, revision.revision)
            with engine.connect() as c:
                dropped = c.execute(text("SELECT id, src_key, dst_key FROM edges_dropped")).all()
                rejection = c.execute(text("""SELECT src_key, dst_key, type, extractor, verdict, source
                                              FROM edge_verdicts WHERE source = 'user'""")).all()
                unlink = c.execute(text("SELECT data FROM overrides WHERE op = 'unlink'")).scalar_one()
                links = c.execute(text("SELECT node_keys, value FROM overrides WHERE op = 'link'")).all()
                parents = c.execute(text("SELECT child_key, parent_key, origin FROM thread_parents")).all()
                registry = c.execute(text("SELECT key, status, judged FROM thread_registry ORDER BY key")).all()
            assert [tuple(r) for r in dropped] == [(92, "Person:pat@x.test", "Project:thread:a")]
            assert [tuple(r) for r in rejection] == [
                ("Person:pat@x.test", "Project:project:c", "INVOLVED_IN", "entities", "drop", "user")]
            assert unlink["pair_correction"] and unlink["verdicts"][0]["previous"] is None
            assert [tuple(r) for r in links] == [(["Person:pat@x.test", "Project:thread:b"], "RELATED_TO")]
            assert [tuple(r) for r in parents] == [("thread:a", "thread:b", "user")]
            assert [tuple(r) for r in registry] == [("thread:p", "active", False), ("thread:r", "rejected", True)]
            command.downgrade(config, revision.down_revision)
        engine.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_every_fact_becomes_one_override_row_and_an_agents_fact_holds_what_it_names(test_db, monkeypatch):
    """The facts migration on a database written by the code before it: a project you put under another becomes an
    override 'link' (and so does one a connection you took out holds), thread_parents goes, and an agent's fact holds
    a person as yours does. Downgrading puts the hierarchy back and drops the agents' facts; upgrading again gives the
    same rows."""
    from alembic import command
    from alembic.config import Config

    revision = next(r for r in dbm._script().walk_revisions() if (r.doc or "").startswith("Every fact you or an agent"))
    name = f"{TEST_DB}_facts"
    url = make_url(settings.database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    monkeypatch.setattr(settings, "database_url", url)  # migrations/env.py connects to settings.database_url
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        command.upgrade(config, revision.down_revision)
        engine = create_engine(url)
        with engine.begin() as c:
            ids = dict(c.execute(text("""
                INSERT INTO nodes (type, key, name) VALUES ('Person', 'pat@x.test', 'Pat'),
                    ('Organization', 'org:acme', 'Acme'), ('Project', 'thread:a', 'Atlas')
                RETURNING key, id""")).all())
            c.execute(text("""INSERT INTO thread_parents (child_key, parent_key, origin)
                              VALUES ('thread:a', 'thread:b', 'user')"""))
            c.execute(text("""INSERT INTO overrides (op, node_keys, value, data) VALUES ('unlink',
                ARRAY['Project:thread:a', 'Project:thread:c'], 'PART_OF',
                '{"user_link": true, "links": [], "parents": [["thread:c", "thread:a", "user"]]}')"""))
            c.execute(text("""INSERT INTO edges (src, dst, type, extractor, props)
                              VALUES (:p, :o, 'WORKED_AT', 'agent:helper', '{"why": "Pat said so"}')"""),
                      {"p": ids["pat@x.test"], "o": ids["org:acme"]})
        held = "SELECT node_held(:p, NULL)"
        for _ in range(2):  # the upgrade, then a downgrade and the upgrade again
            command.upgrade(config, revision.revision)
            with engine.connect() as c:
                links = c.execute(text("SELECT node_keys, value, data FROM overrides WHERE op = 'link'")).all()
                unlink = c.execute(text("SELECT data FROM overrides WHERE op = 'unlink'")).scalar_one()
                tables = c.execute(text("SELECT to_regclass('thread_parents')")).scalar()
                pat = c.execute(text(held), {"p": ids["pat@x.test"]}).scalar()
            assert [(r[0], r[1], r[2]["by"]) for r in links] == [(["Project:thread:a", "Project:thread:b"], "PART_OF",
                                                                  "user")]
            assert "parents" not in unlink and unlink["links"] == [
                {"op": "link", "node_keys": ["Project:thread:c", "Project:thread:a"], "value": "PART_OF",
                 "data": {"props": {"why": "you said so"}, "by": "user"}}]
            assert tables is None and pat is True
            command.downgrade(config, revision.down_revision)
            with engine.connect() as c:
                parents = c.execute(text("SELECT child_key, parent_key, origin FROM thread_parents")).all()
                agents = c.execute(text("SELECT count(*) FROM edges WHERE extractor LIKE 'agent:%'")).scalar()
                pat = c.execute(text(held), {"p": ids["pat@x.test"]}).scalar()
                remaining = c.execute(text("SELECT count(*) FROM overrides WHERE op = 'link'")).scalar()
            assert [tuple(r) for r in parents] == [("thread:a", "thread:b", "user")]
            assert (agents, pat, remaining) == (0, False, 0)
            with engine.begin() as c:  # an agent's fact, as this code would have it, for the upgrade again
                c.execute(text("""INSERT INTO edges (src, dst, type, extractor, props)
                                  VALUES (:p, :o, 'WORKED_AT', 'agent:helper', '{"why": "Pat said so"}')"""),
                          {"p": ids["pat@x.test"], "o": ids["org:acme"]})
        engine.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_reply_links_cite_their_reply_and_an_identity_link_holds_no_identity(test_db, monkeypatch):
    """Migration 0023 on a database the code before it wrote: a reply a quoted header names lists both copies of the
    reply it was read from and points at one; a reply inferred within its thread becomes the replies stage's, citing
    its reply, and the verdict and the correction that name it follow; an identity link holds neither identity.
    Downgrading puts each back as that code had it, with nothing queued for the spine to delete; upgrading again gives
    the same rows."""
    from alembic import command
    from alembic.config import Config

    revision = next(r for r in dbm._script().walk_revisions() if (r.doc or "").startswith("Every link cites"))
    name = f"{TEST_DB}_cites"
    url = make_url(settings.database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    monkeypatch.setattr(settings, "database_url", url)  # migrations/env.py connects to settings.database_url
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        command.upgrade(config, revision.down_revision)
        engine = create_engine(url)
        with engine.begin() as c:
            items = dict(c.execute(text("""
                INSERT INTO source_items (source, external_id, content_hash, title, occurred_at) VALUES
                    ('email', 'box/inbox/1', 'h1', 'Plans', '2001-08-20 15:20Z'),
                    ('email', 'box/inbox/2', 'h2', 'RE: Plans', '2001-08-20 18:20Z'),
                    ('email', 'box/all_documents/2', 'h2', 'RE: Plans', '2001-08-20 18:20Z'),
                    ('email', 'box/inbox/3', 'h3', 'Re: Plans', '2001-08-20 19:20Z')
                RETURNING external_id, id""")).all())
            ids = dict(c.execute(text("""
                INSERT INTO nodes (type, key, name, source_item_id) VALUES
                    ('Message', 'fp-1', 'Plans', :i1), ('Message', 'fp-2', 'RE: Plans', :i2),
                    ('Message', 'fp-3', 'Re: Plans', :i3), ('Person', 'ann@x.test', 'Ann', NULL),
                    ('Person', 'ann@y.test', 'Ann', NULL)
                RETURNING key, id"""), {"i1": items["box/inbox/1"], "i2": items["box/inbox/2"],
                                        "i3": items["box/inbox/3"]}).all())
            c.execute(text("""INSERT INTO spine_node_support (node_id, source_item_id, represents)
                              VALUES (:m1, :i1, true), (:m2, :i2, true), (:m2, :d2, true), (:m3, :i3, true)"""),
                      {"m1": ids["fp-1"], "m2": ids["fp-2"], "m3": ids["fp-3"], "i1": items["box/inbox/1"],
                       "i2": items["box/inbox/2"], "d2": items["box/all_documents/2"], "i3": items["box/inbox/3"]})
            c.execute(text("""INSERT INTO edges (src, dst, type, extractor) VALUES
                                  (:m2, :m1, 'REPLIES_TO', 'spine-quoted'), (:m3, :m2, 'REPLIES_TO', 'spine-inferred')"""),
                      {"m1": ids["fp-1"], "m2": ids["fp-2"], "m3": ids["fp-3"]})
            same = c.execute(text("""INSERT INTO edges (src, dst, type, extractor) VALUES (:a, :b, 'SAME_AS', 'er')
                                     RETURNING id"""), {"a": ids["ann@x.test"], "b": ids["ann@y.test"]}).scalar_one()
            c.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :i, 'name')"),
                      {"e": same, "i": items["box/inbox/1"]})
            c.execute(text("""INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, source)
                              VALUES ('Message:fp-3', 'Message:fp-2', 'REPLIES_TO', 'spine-inferred', 'user', 'drop',
                                      'user')"""))
            c.execute(text("""INSERT INTO overrides (op, node_keys, value, data) VALUES ('unlink',
                ARRAY['Message:fp-2', 'Message:fp-3'], 'REPLIES_TO',
                '{"edges": [{"extractor": "spine-inferred"}], "verdicts": [{"extractor": "spine-inferred"}]}')"""))
        quoted = """SELECT array_agg(si.external_id ORDER BY si.external_id), min(own.external_id) FROM edges e
                    JOIN spine_edge_support y ON y.edge_id = e.id JOIN source_items si ON si.id = y.source_item_id
                    LEFT JOIN source_items own ON own.id = e.source_item_id WHERE e.extractor = 'spine-quoted'"""
        inferred = """SELECT e.extractor, array_agg(si.external_id) FILTER (WHERE si.id IS NOT NULL) FROM edges e
                      LEFT JOIN edge_evidence ev ON ev.edge_id = e.id LEFT JOIN source_items si ON si.id = ev.source_item_id
                      WHERE e.type = 'REPLIES_TO' AND e.extractor <> 'spine-quoted' GROUP BY e.extractor"""
        named = """SELECT (SELECT extractor FROM edge_verdicts), (SELECT data->'edges'->0->>'extractor' FROM overrides),
                          (SELECT data->'verdicts'->0->>'extractor' FROM overrides)"""
        for _ in range(2):  # the upgrade, then a downgrade and the upgrade again
            command.upgrade(config, revision.revision)
            with engine.connect() as c:
                assert c.execute(text(quoted)).one() == (["box/all_documents/2", "box/inbox/2"], "box/inbox/2")
                assert c.execute(text(inferred)).all() == [("replies", ["box/inbox/3"])]
                assert c.execute(text(named)).one() == ("replies", "replies", "replies")
                assert c.execute(text("SELECT node_held(:n, NULL)"), {"n": ids["ann@y.test"]}).scalar() is False
            command.downgrade(config, revision.down_revision)
            with engine.connect() as c:
                assert c.execute(text(quoted)).one() == (None, None)
                assert c.execute(text("SELECT count(*) FROM spine_gc_edges")).scalar() == 0
                assert c.execute(text(inferred)).all() == [("spine-inferred", None)]
                assert c.execute(text(named)).one() == ("spine-inferred", "spine-inferred", "spine-inferred")
                assert c.execute(text("SELECT count(*) FROM edge_evidence")).scalar() == 0
            with engine.begin() as c:  # a link of entity resolution citing a record holds an identity before 0023
                c.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :i, 'name')"),
                          {"e": same, "i": items["box/inbox/1"]})
                assert c.execute(text("SELECT node_held(:n, NULL)"), {"n": ids["ann@y.test"]}).scalar() is True
        engine.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_a_class_folded_into_a_resume_project_stands_on_its_own_again(test_db, monkeypatch):
    """Migration 0024 on a registry the code before it wrote, with the model on: a class that thread resolution folded
    into a project your resume lists is active again, for the next rebuild to resolve. A class's part, a fold you made,
    a thread no course code defines and a room number stay as they were, and downgrading changes nothing."""
    from alembic import command
    from alembic.config import Config

    revision = next(r for r in dbm._script().walk_revisions() if (r.doc or "").startswith("A class folded into"))
    name = f"{TEST_DB}_classes"
    url = make_url(settings.database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    monkeypatch.setattr(settings, "database_url", url)  # migrations/env.py connects to settings.database_url
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        command.upgrade(config, revision.down_revision)
        engine = create_engine(url)
        with engine.begin() as c:
            c.execute(text("""
                INSERT INTO thread_registry (key, name, terms, status, origin, pinned, merged_into, merged_by) VALUES
                    ('profile:store', 'Raft-based sharded key-value store', '{"Raft-based sharded key-value store"}',
                     'active', 'profile', true, NULL, NULL),
                    ('thread:cs341', 'CS 341 Operating Systems', '{"CS 341","Operating Systems"}', 'merged', 'name',
                     false, 'profile:store', NULL),
                    ('thread:cs452', 'CS 452', '{"CS 452"}', 'merged', 'name', false, 'profile:store', 'user'),
                    ('thread:raft', 'Raft labs', '{Raft}', 'merged', 'burst', false, 'profile:store', NULL),
                    ('thread:room', 'Room 101', '{"Room 101"}', 'merged', 'burst', false, 'profile:store', NULL),
                    ('thread:demo', 'Demo Day', '{"Demo Day"}', 'merged', 'burst', false, 'thread:cs341', 'part')"""))
        rows = "SELECT key, status, merged_into, merged_by FROM thread_registry ORDER BY key"
        after = [("profile:store", "active", None, None), ("thread:cs341", "active", None, None),
                 ("thread:cs452", "merged", "profile:store", "user"), ("thread:demo", "merged", "thread:cs341", "part"),
                 ("thread:raft", "merged", "profile:store", None), ("thread:room", "merged", "profile:store", None)]
        for _ in range(2):  # the upgrade, then a downgrade and the upgrade again
            command.upgrade(config, revision.revision)
            with engine.connect() as c:
                assert [tuple(r) for r in c.execute(text(rows))] == after
            command.downgrade(config, revision.down_revision)
            with engine.connect() as c:
                assert [tuple(r) for r in c.execute(text(rows))] == after
        engine.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_schema_status_is_none_at_head(test_db):
    assert dbm.schema_status() is None


def test_schema_status_names_a_database_behind_or_ahead_of_the_code(db):
    script = dbm._script()
    head = script.get_heads()[0]
    previous = script.get_revision(head).down_revision
    connection = db.connection()
    db.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": previous})
    behind = dbm.schema_status(bind=connection)
    assert f"is at migration {previous}, the code needs {head}" in behind and "alembic upgrade head" in behind
    db.execute(text("UPDATE alembic_version SET version_num = 'f00d'"))
    assert "is at migration f00d, which this code doesn't have" in dbm.schema_status(bind=connection)


def test_schema_status_names_a_database_without_a_schema(db):
    connection = db.connection()
    db.execute(text("ALTER TABLE alembic_version RENAME TO alembic_version_elsewhere"))
    assert "has no schema yet" in dbm.schema_status(bind=connection)


def test_schema_status_names_an_unreachable_server(monkeypatch):
    monkeypatch.setattr(dbm, "engine", create_engine("postgresql+psycopg://igneous:igneous@127.0.0.1:1/nowhere"))
    problem = dbm.schema_status()
    assert problem.startswith("cannot reach database nowhere at 127.0.0.1:1") and "IGNEOUS_DATABASE_URL" in problem


def test_schema_status_names_two_migration_heads(monkeypatch):
    class TwoHeads:
        def get_heads(self):
            return ["0009b", "0009a"]

    monkeypatch.setattr(dbm, "_script", TwoHeads)
    assert dbm.schema_status() == ("the code has 2 migration heads (0009a, 0009b): merge them with "
                                   "`cd api && uv run alembic merge heads`")


PROBLEM = "database igneous is at migration 0001, the code needs 0002: run `cd api && uv run alembic upgrade head`"


def test_the_api_refuses_to_start_on_a_wrong_schema(monkeypatch):
    from fastapi.testclient import TestClient

    from igneous import main

    monkeypatch.setattr(main, "schema_status", lambda: PROBLEM)
    with pytest.raises(RuntimeError, match="the code needs 0002"), TestClient(main.app):
        pass


def test_the_cli_refuses_database_commands_on_a_wrong_schema(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from igneous import cli

    monkeypatch.setattr(dbm, "schema_status", lambda: PROBLEM)
    refused = CliRunner().invoke(cli.app, ["pipeline", "--stage", "spine"])
    assert refused.exit_code == 2 and "the code needs 0002" in refused.output
    # Commands that never open the database still run, and every command's help reads without one.
    assert CliRunner().invoke(cli.app, ["synthetic-corpus", str(tmp_path / "corpus")]).exit_code == 0
    for command in (["sync", "--help"], ["pipeline", "--help"], ["import", "takeout", "--help"], ["--help"]):
        shown = CliRunner().invoke(cli.app, command)
        assert shown.exit_code == 0 and "Usage" in click.unstyle(shown.output), command


def test_the_mcp_server_refuses_to_start_on_a_wrong_schema(monkeypatch, capsys):
    from igneous import mcp_server

    monkeypatch.setattr(dbm, "schema_status", lambda: PROBLEM)
    with pytest.raises(SystemExit) as stopped:
        mcp_server.main()
    assert stopped.value.code == 2 and "the code needs 0002" in capsys.readouterr().err
