"""The spine: which records it builds, what each record contributed, what goes when a record changes or goes, the
replies and threads it reads (and the replies the derived stage infers where no record names one), and an incremental
build equal to a build at once."""
import json
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from igneous.connectors.base import SourceItem, store
from igneous.db import SessionLocal
from igneous.graph import invariants, quoted, replies, spine
from igneous.rag import chunking

T0 = datetime(2025, 1, 6, 9, tzinfo=UTC)


def put(s, source, external_id, meta, title="x", when=T0, body="body"):
    """Write a record exactly as a connector's sync does (connectors/base.py `store`)."""
    store(s, SourceItem(source=source, external_id=external_id, title=title, body_text=body, occurred_at=when,
                        raw_meta=meta))
    return s.execute(text("SELECT id FROM source_items WHERE source = :s AND external_id = :e"),
                     {"s": source, "e": external_id}).scalar_one()


def mail(s, n, frm, to, title="Plans", when=None, body="body", **meta):
    """An Enron-style message: no reply headers; `n` names the record and, unless given, the fingerprint."""
    meta = {"from": [{"email": frm}], "to": [{"email": t} for t in to], "fingerprint": f"fp-{n}", **meta}
    return put(s, "email", f"box/inbox/{n}", meta, title, when or T0 + timedelta(hours=n), body)


def gone(s, source, external_id):
    s.execute(text("DELETE FROM source_items WHERE source = :s AND external_id = :e"), {"s": source, "e": external_id})


def keys(s, type_):
    return set(s.execute(text("SELECT key FROM nodes WHERE type = :t"), {"t": type_}).scalars())


def edges(s, type_):
    return set(s.execute(text("""
        SELECT a.key, b.key FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst WHERE e.type = :t
    """), {"t": type_}).all())


def legal(s):
    from igneous.graph import resolve

    resolve.refresh_canonical(s)
    assert [v.as_dict() for v in invariants.check_graph(s)] == []


# --- which records ----------------------------------------------------------------------------------------------------

def test_syncs_that_commit_out_of_order_are_both_built(committed_db):
    """A sync that started first but commits last is still built: nothing depends on when a transaction began."""
    with SessionLocal() as slow, SessionLocal() as fast:
        mail(slow, 1, "a@x.test", ["b@x.test"], "From the slow sync")       # its transaction stays open
        time.sleep(0.05)
        mail(fast, 2, "c@x.test", ["b@x.test"], "From the fast sync")
        fast.commit()
        assert spine.run(committed_db) == 1 and chunking.run(committed_db) == 1
        slow.commit()
    assert spine.run(committed_db) == 1 and chunking.run(committed_db) == 1
    assert keys(committed_db, "Message") == {"fp-1", "fp-2"}
    assert committed_db.execute(text("SELECT count(DISTINCT source_item_id) FROM chunks")).scalar() == 2


def test_a_change_made_while_the_spine_reads_a_record_is_built_too(committed_db, monkeypatch):
    rid = mail(committed_db, 1, "a@x.test", ["b@x.test"], "Draft", fingerprint="fp")
    committed_db.commit()
    build = spine.BUILDERS["email"]

    def edited_meanwhile(b, item):
        if item.title == "Draft":  # a sync rewrites the record after the spine read it, before it is marked
            with SessionLocal() as sync:
                mail(sync, 1, "a@x.test", ["b@x.test"], "Final version", fingerprint="fp")
                sync.commit()
        build(b, item)

    monkeypatch.setitem(spine.BUILDERS, "email", edited_meanwhile)
    assert spine.run(committed_db) == 2   # built twice: what it read, then what changed
    assert committed_db.execute(text("SELECT name FROM nodes WHERE key = 'fp'")).scalar() == "Final version"
    assert committed_db.execute(text("SELECT spined_hash = content_hash FROM source_items WHERE id = :i"),
                                {"i": rid}).scalar()


def test_a_run_that_stops_leaves_every_record_it_did_not_commit_pending(db, monkeypatch):
    monkeypatch.setattr(spine, "BATCH", 5)
    for n in range(12):  # one sync: every record has the same updated_at
        mail(db, n, f"p{n}@x.test", ["me@x.test"], f"Note {n}")
    build = spine.BUILDERS["email"]

    def crash(b, item):
        if item.title == "Note 7":
            raise RuntimeError("the process stopped")
        build(b, item)

    monkeypatch.setitem(spine.BUILDERS, "email", crash)
    with pytest.raises(RuntimeError):
        spine.run(db)
    db.rollback()
    assert len(keys(db, "Message")) == 5   # the first batch committed
    monkeypatch.setitem(spine.BUILDERS, "email", build)
    assert spine.run(db) == 7
    assert len(keys(db, "Message")) == 12


def test_classes_are_committed_with_their_nodes(db, monkeypatch):
    """A batch's messages are classified in the transaction that builds them, so no reader sees one unclassified."""
    monkeypatch.setattr(spine, "BATCH", 2)
    mail(db, 1, "news@shop.test", ["me@x.test"], "Sale", body="unsubscribe here")
    mail(db, 2, "ann@x.test", ["me@x.test"], "Lunch")
    mail(db, 3, "bo@x.test", ["me@x.test"], "Later")
    build = spine.BUILDERS["email"]

    def crash(b, item):
        if item.title == "Later":
            raise RuntimeError("the process stopped")
        build(b, item)

    monkeypatch.setitem(spine.BUILDERS, "email", crash)
    with pytest.raises(RuntimeError):
        spine.run(db)
    db.rollback()
    assert db.execute(text("SELECT props->>'item_class', props->>'hidden' FROM nodes WHERE key = 'fp-1'")).one() \
        == ("marketing", "true")


def test_records_are_read_once(db, monkeypatch):
    put(db, "fs", "home/notes.txt", {"path": "home/notes.txt"}, "notes.txt")   # not communication: no class
    mail(db, 1, "a@x.test", ["b@x.test"])
    assert spine.run(db) == 2
    read = []
    monkeypatch.setattr(spine, "_process", lambda s, rows, cards: read.extend(rows))
    assert spine.run(db) == 0 and read == []


def test_every_stored_source_has_a_builder_or_builds_nothing_on_purpose():
    from igneous.source_catalog import CATALOG

    assert {s.value for s in CATALOG} == set(spine.BUILDERS)


# --- what each record contributed ------------------------------------------------------------------------------------

def occurrence(s, n, attendees, title="Design review", series="uid-series@google.com"):
    meta = {"event_key": f"gcal:{series}", "series_key": f"acct/cal/{series}", "recurring": True,
            "attendees": [{"email": a, "response": "accepted"} for a in attendees]}
    return put(s, "gcal", f"acct/cal/{series}_{n}", meta, title, T0 + timedelta(days=7 * n))


def attended(s):
    return {(p, f.date().isoformat(), t.date().isoformat()) for p, f, t in s.execute(text("""
        SELECT p.key, e.valid_from, e.valid_to FROM edges e JOIN nodes p ON p.id = e.src WHERE e.type = 'ATTENDED'
    """))}


def test_a_series_spans_its_occurrences_and_outlives_a_cancelled_one(db):
    first = occurrence(db, 1, ["ann@x.test", "bo@x.test"])
    occurrence(db, 2, ["ann@x.test", "bo@x.test"])
    occurrence(db, 3, ["ann@x.test"])
    spine.run(db)
    assert keys(db, "Event") == {"gcal:uid-series@google.com"}
    assert attended(db) == {("ann@x.test", "2025-01-13", "2025-01-27"), ("bo@x.test", "2025-01-13", "2025-01-20")}
    gone(db, "gcal", "acct/cal/uid-series@google.com_1")   # the first occurrence is cancelled
    spine.run(db)
    assert keys(db, "Event") == {"gcal:uid-series@google.com"}
    assert attended(db) == {("ann@x.test", "2025-01-20", "2025-01-27"), ("bo@x.test", "2025-01-20", "2025-01-20")}
    event = db.execute(text("SELECT source_item_id FROM nodes WHERE type = 'Event'")).scalar()
    assert event not in (first, None)
    gone(db, "gcal", "acct/cal/uid-series@google.com_2")
    spine.run(db)
    assert attended(db) == {("ann@x.test", "2025-01-27", "2025-01-27")}
    assert keys(db, "Person") == {"ann@x.test"}   # bo attended nothing that remains
    gone(db, "gcal", "acct/cal/uid-series@google.com_3")
    spine.run(db)
    assert keys(db, "Event") == set() and keys(db, "Person") == set()
    legal(db)


def test_an_update_replaces_exactly_what_the_record_built(db):
    occurrence(db, 1, ["ann@x.test", "bo@x.test"], series="offsite")
    put(db, "gcontacts", "acct/people/1", {"emails": ["jo@x.test"], "phones": ["614 555 0100", "614 555 0199"]},
        "Jo Park")
    put(db, "drive", "acct/f1", {"drive_id": "f1", "path": "drive/f1", "parents": ["old"],
                                 "parent_names": {"old": "Archive"}}, "plan.pdf")
    spine.run(db)
    assert len(edges(db, "SAME_AS")) == 2   # one card: its address and its two numbers
    occurrence(db, 1, ["ann@x.test"], series="offsite")                                   # bo removed
    put(db, "gcontacts", "acct/people/1", {"emails": ["jo@x.test"], "phones": ["614 555 0100"]}, "Jo Park")
    put(db, "drive", "acct/f1", {"drive_id": "f1", "path": "drive/f1", "parents": ["new"],
                                 "parent_names": {"new": "Current"}}, "plan.pdf")        # moved
    spine.run(db)
    assert attended(db) == {("ann@x.test", "2025-01-13", "2025-01-13")}
    assert keys(db, "Person") == {"ann@x.test", "jo@x.test", "+16145550100"}
    assert len(edges(db, "SAME_AS")) == 1
    assert edges(db, "CONTAINS") == {("drive:drive/new", "drive:f1")}
    assert keys(db, "Folder") == {"drive:drive/new"}
    assert db.execute(text("SELECT name FROM nodes WHERE type = 'Folder'")).scalar() == "Current"
    legal(db)


def test_a_shared_node_stays_while_any_record_supports_it(db):
    # One email filed in two folders (one fingerprint); a person in two messages; a Drive file two accounts see.
    a = mail(db, 1, "ann@x.test", ["bo@x.test"], "Budget", fingerprint="fp-budget")
    b = put(db, "email", "box/sent/1", {"from": [{"email": "ann@x.test"}], "to": [{"email": "bo@x.test"}],
                                       "fingerprint": "fp-budget"}, "Budget", T0 + timedelta(hours=1))
    mail(db, 2, "ann@x.test", ["cy@x.test"], "Lunch")
    for account in ("a@x.test", "b@x.test"):
        put(db, "drive", f"{account}/f1", {"drive_id": "f1", "path": "drive/f1", "parents": []}, "plan.pdf")
    spine.run(db)
    chunking.run(db)
    assert db.execute(text("SELECT source_item_id FROM nodes WHERE key = 'fp-budget'")).scalar() == a
    gone(db, "email", "box/inbox/1")
    gone(db, "drive", "a@x.test/f1")
    spine.run(db)
    assert {"fp-budget", "fp-2"} == keys(db, "Message") and keys(db, "File") == {"drive:f1"}
    assert ("ann@x.test", "fp-budget") in edges(db, "SENT") and ("fp-budget", "bo@x.test") in edges(db, "RECEIVED")
    # The message is read from its other copy now, and that copy is chunked in its place.
    assert db.execute(text("SELECT source_item_id FROM nodes WHERE key = 'fp-budget'")).scalar() == b
    assert chunking.run(db) == 2
    assert db.execute(text("SELECT count(*) FROM chunks WHERE source_item_id = :b"), {"b": b}).scalar() == 1
    gone(db, "email", "box/inbox/2")
    spine.run(db)
    assert keys(db, "Person") == {"ann@x.test", "bo@x.test"}   # cy was only in the lunch message
    legal(db)


def test_garbage_collection_keeps_the_owner_user_facts_and_other_stages_rows(db):
    put(db, "imessage", "c1/2025-01-06", {"chat": "c1", "participants": ["+16145550100"], "senders": ["me"]}, "Pat")
    mail(db, 1, "ann@x.test", ["bo@x.test", "cy@x.test"], "Kickoff")
    put(db, "linkedin", "connection/kim", {"kind": "connection", "name": "Kim Wu", "company": "Globex",
                                           "url": "https://www.linkedin.com/in/kim"}, "Kim Wu")
    signature = put(db, "fs", "notes/globex.txt", {"path": "notes/globex.txt"}, "globex.txt")  # builds a file only
    spine.run(db)
    ids = dict(db.execute(text("SELECT key, id FROM nodes")).all())
    project = db.execute(text("INSERT INTO nodes (type, key, name) VALUES ('Project', 'project:kickoff', 'Kickoff') "
                              "RETURNING id")).scalar_one()
    worked_at = db.execute(text("""
        INSERT INTO edges (src, dst, type, extractor) VALUES
            (:ann, :p, 'INVOLVED_IN', 'user'), (:m, :p, 'PART_OF', 'entities'),
            (:bo, :org, 'WORKED_AT', 'organizations'), (:cy, :org, 'WORKED_AT', 'organizations'),
            (:cy, :bo, 'SAME_AS', 'er')
        RETURNING id, src"""), {"ann": ids["ann@x.test"], "bo": ids["bo@x.test"], "cy": ids["cy@x.test"],
                                "m": ids["fp-1"], "p": project, "org": ids["org:globex"]}).all()
    db.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :s, 'signature')"),
               {"e": next(e.id for e in worked_at if e.src == ids["bo@x.test"]), "s": signature})
    for source, external_id in (("imessage", "c1/2025-01-06"), ("email", "box/inbox/1"),
                                ("linkedin", "connection/kim")):
        gone(db, source, external_id)
    spine.run(db)
    left = keys(db, "Person") | keys(db, "Organization") | keys(db, "Project") | keys(db, "Message")
    # The owner stays, Ann has a fact you stated, and another stage's edge with a record behind it still uses Bo and
    # Globex. Cy's link (an inference with no record behind it) holds nothing. A message is its record: it goes with
    # it, and so does what another stage derived from it (PART_OF).
    assert left == {"me", "ann@x.test", "bo@x.test", "org:globex", "project:kickoff"}
    assert keys(db, "Thread") == set() and edges(db, "PART_OF") == set()
    db.execute(text("DELETE FROM edges WHERE extractor = 'organizations'"))   # that stage rebuilt without them
    spine.run(db)
    assert keys(db, "Person") | keys(db, "Organization") == {"me", "ann@x.test"}


def test_a_removed_linkedin_connection_takes_only_what_it_contributed(db):
    mail(db, 1, "sam@acme.test", ["me@x.test"], "Hello")
    put(db, "linkedin", "connection/sam-lee", {"kind": "connection", "name": "Sam Lee", "email": "sam@acme.test",
                                               "url": "https://www.linkedin.com/in/sam-lee", "company": "Globex"},
        "Sam Lee")
    spine.run(db)
    assert edges(db, "MEMBER_OF") == {("sam@acme.test", "org:globex")}   # keyed by the company, not acme.test
    assert ("linkedin:sam-lee", "sam@acme.test") in edges(db, "SAME_AS") | {
        (b, a) for a, b in edges(db, "SAME_AS")}
    gone(db, "linkedin", "connection/sam-lee")
    spine.run(db)
    assert keys(db, "Person") == {"sam@acme.test", "me@x.test"} and keys(db, "Organization") == set()
    assert edges(db, "SAME_AS") == set() and edges(db, "SENT") == {("sam@acme.test", "fp-1")}
    legal(db)


def test_names_and_props_from_every_record_of_a_batch_are_kept(db):
    """A later record's name and props for a node built earlier in the same batch are not dropped."""
    mail(db, 1, "jane@acme.test", ["me@x.test"], "Hello")   # names her "Jane" from her address first
    put(db, "linkedin", "connection/jane-roe", {"kind": "connection", "name": "Jane Roe", "email": "jane@acme.test",
                                                "url": "https://www.linkedin.com/in/jane-roe", "position": "CTO"},
        "Jane Roe")
    spine.run(db)
    name, props = db.execute(text("SELECT name, props FROM nodes WHERE key = 'jane@acme.test'")).one()
    assert name == "Jane Roe" and props["position"] == "CTO" and props["named_by"] == "linkedin"


def test_a_shared_identifier_on_two_peoples_cards_belongs_to_neither(db):
    home = {"phones": ["(614) 555-0100"]}
    put(db, "gcontacts", "acct/people/1", {"emails": ["ann@x.test"], **home}, "Ann Lee")
    put(db, "gcontacts", "acct/people/2", {"emails": ["bo@x.test"], **home}, "Bo Lee")
    spine.run(db)
    assert edges(db, "SAME_AS") == set()   # the home phone joins neither card's identities
    assert db.execute(text("SELECT name, props->>'named_by' FROM nodes WHERE key = '+16145550100'")).one() \
        == ("+16145550100", None)
    gone(db, "gcontacts", "acct/people/2")   # now only Ann's card carries it
    spine.run(db)
    assert db.execute(text("SELECT name, props->>'named_by' FROM nodes WHERE key = '+16145550100'")).one() \
        == ("Ann Lee", "contacts")
    assert len(edges(db, "SAME_AS")) == 1
    put(db, "gcontacts", "acct/people/3", {"emails": ["cy@x.test"], **home}, "Cy Lee")   # and now Cy's too
    spine.run(db)
    assert edges(db, "SAME_AS") == set()
    assert db.execute(text("SELECT props->>'named_by' FROM nodes WHERE key = '+16145550100'")).scalar() is None
    legal(db)


def test_a_nameless_card_names_nobody(db):
    put(db, "gcontacts", "acct/people/1", {"emails": ["jo@x.test", "jo@home.test"]}, "jo@x.test")
    spine.run(db)
    assert set(db.execute(text("SELECT name FROM nodes WHERE type = 'Person'")).scalars()) == {"jo@x.test",
                                                                                               "jo@home.test"}
    assert len(edges(db, "SAME_AS")) == 1   # still one person's two addresses


def described(s, key):
    return tuple(s.execute(text("SELECT name, props FROM nodes WHERE key = :k"), {"k": key}).one())


def test_a_shared_persons_name_and_props_follow_the_records_that_remain(db):
    """Jane's mail headers call her "Jane Dee" twice and "Jane Q Dee" once, your card calls her "Janet Dee", and a
    LinkedIn connection gives her name, profile and position. What a record gave goes with it once no other record
    gives it; what other stages set stays."""
    def note(n, name):
        put(db, "gmail", f"acct/{n}", {"from": [{"email": "jane@x.test", "name": name}],
                                       "to": [{"email": "me@x.test"}], "fingerprint": f"fp-{n}"},
            f"Note {n}", T0 + timedelta(hours=n))

    def connection(position):
        put(db, "linkedin", "connection/jane", {"kind": "connection", "name": "Jane Q. Dee", "email": "jane@x.test",
                                                "url": "https://www.linkedin.com/in/jane", "position": position},
            "Jane Q. Dee")

    for n, name in enumerate(("Jane Dee", "Jane Dee", "Jane Q Dee")):
        note(n, name)
    put(db, "gcontacts", "acct/people/1", {"emails": ["jane@x.test"]}, "Janet Dee")
    connection("CTO")
    spine.run(db)
    db.execute(text("""UPDATE nodes SET props = props || '{"kind": "service", "hidden": true}'
                       WHERE key = 'jane@x.test'"""))   # what other stages decide about her
    linkedin = {"linkedin_url": "https://www.linkedin.com/in/jane"}
    theirs = {"email": "jane@x.test", "kind": "service", "hidden": True}
    assert described(db, "jane@x.test") == ("Janet Dee", {**theirs, **linkedin, "position": "CTO",
                                                          "named_by": "contacts"})
    put(db, "gcontacts", "acct/people/1", {"emails": ["jane@x.test"]}, "Janet D. Dee")   # updates
    connection("CEO")
    spine.run(db)
    assert described(db, "jane@x.test") == ("Janet D. Dee", {**theirs, **linkedin, "position": "CEO",
                                                             "named_by": "contacts"})
    gone(db, "gcontacts", "acct/people/1")
    spine.run(db)
    assert described(db, "jane@x.test") == ("Jane Q. Dee", {**theirs, **linkedin, "position": "CEO",
                                                            "named_by": "linkedin"})
    gone(db, "linkedin", "connection/jane")
    spine.run(db)
    assert described(db, "jane@x.test") == ("Jane Dee", theirs)   # what most headers call her
    note(0, "Jane Q Dee")
    spine.run(db)
    assert described(db, "jane@x.test")[0] == "Jane Q Dee"
    gone(db, "gmail", "acct/0")
    gone(db, "gmail", "acct/2")
    spine.run(db)
    assert described(db, "jane@x.test") == ("Jane Dee", theirs)
    legal(db)


def test_a_series_is_named_and_described_by_the_occurrences_that_remain(db):
    """A weekly book club: one occurrence is renamed, the last one isn't recurring, and only the third names Ann."""
    def meeting(n, title, recurring=True, ann="Ann"):
        put(db, "gcal", f"acct/cal/club_{n}", {
            "event_key": "gcal:club", "series_key": "acct/cal/club", "recurring": recurring,
            "attendees": [{"email": "ann@x.test", "name": ann, "response": "accepted"}]}, title,
            T0 + timedelta(days=7 * n))

    for n in range(3):
        meeting(n, "Book club", ann="Ann Lee" if n == 2 else "")
    spine.run(db)
    assert described(db, "gcal:club") == ("Book club", {"series": True})
    assert described(db, "ann@x.test")[0] == "Ann Lee"
    meeting(1, "Book club: Middlemarch")
    meeting(3, "Book club (final)", recurring=False)
    spine.run(db)
    assert described(db, "gcal:club") == ("Book club: Middlemarch", {"series": False})
    gone(db, "gcal", "acct/cal/club_1")
    gone(db, "gcal", "acct/cal/club_3")
    gone(db, "gcal", "acct/cal/club_2")
    spine.run(db)
    assert described(db, "gcal:club") == ("Book club", {"series": True})
    assert described(db, "ann@x.test")[0] == "Ann"   # from her address, as the occurrence left names her
    legal(db)


def test_names_and_props_another_stage_owns_stay_its_own(db):
    """Your rename stands; a company your resume named keeps that name; while resolution shows a cluster's name on
    Sam, the name his records give him waits in own_name."""
    put(db, "linkedin", "connection/kim", {"kind": "connection", "name": "Kim Wu", "company": "Globex",
                                           "url": "https://www.linkedin.com/in/kim"}, "Kim Wu")
    mail(db, 1, "pat@x.test", ["sam@x.test"], "Hi", x_from="Pat Ames")
    spine.run(db)
    db.execute(text("""UPDATE nodes SET name = 'Patty', props = props || '{"renamed": true}' WHERE key = 'pat@x.test';
                       UPDATE nodes SET name = 'Globex Corporation', props = props || '{"named_by": "profile"}'
                           WHERE key = 'org:globex';
                       UPDATE nodes SET name = 'Samuel Ito',
                           props = props || '{"shown_name": "Samuel Ito", "own_name": "Sam"}'
                           WHERE key = 'sam@x.test'"""))
    put(db, "linkedin", "connection/kim", {"kind": "connection", "name": "Kim Wu", "company": "Globex",
                                           "url": "https://www.linkedin.com/in/kim-wu"}, "Kim Wu")
    put(db, "email", "box/inbox/1", {"from": [{"email": "pat@x.test"}], "to": [{"email": "sam@x.test",
                                                                                "name": "Sam Ito"}],
                                     "fingerprint": "fp-1", "x_from": "Patricia Ames"}, "Hi", T0 + timedelta(hours=1))
    spine.run(db)
    assert described(db, "pat@x.test") == ("Patty", {"email": "pat@x.test", "renamed": True})
    assert described(db, "org:globex") == ("Globex Corporation", {"kind": "employer", "source": "linkedin",
                                                                  "named_by": "profile"})
    assert described(db, "sam@x.test") == ("Samuel Ito", {"email": "sam@x.test", "shown_name": "Samuel Ito",
                                                           "own_name": "Sam Ito"})
    gone(db, "linkedin", "connection/kim")
    db.execute(text("""INSERT INTO edges (src, dst, type, extractor, source_item_id)
                       SELECT p.id, o.id, 'WORKED_AT', 'organizations', si.id FROM nodes p, nodes o, source_items si
                       WHERE p.key = 'pat@x.test' AND o.key = 'org:globex' AND si.external_id = 'box/inbox/1'"""))
    spine.run(db)   # the company stays for the stage that uses it, without what LinkedIn said about it
    assert described(db, "org:globex") == ("Globex Corporation", {"kind": "employer", "named_by": "profile"})


def test_a_deleted_record_takes_what_other_stages_hung_off_it_alone(db):
    """Extraction's commitment and mention from one message go with it, as a derived edge goes once none of its
    evidence is left. One with evidence from another record, or beyond any record, stays; so do your corrections. One
    held beyond any record cites none once its record is gone, which check-graph says: no stage writes one."""
    first = mail(db, 1, "ann@x.test", ["bo@x.test"], "Plans")
    second = mail(db, 2, "bo@x.test", ["ann@x.test"], "Re: Plans")
    spine.run(db)
    ids = dict(db.execute(text("SELECT key, id FROM nodes")).all())
    ids |= dict(db.execute(text("""
        INSERT INTO nodes (type, key, name, source_item_id) VALUES
            ('Commitment', 'commitment:1', 'Send the deck', :m), ('Organization', 'acme.test', 'Acme', NULL),
            ('Project', 'project:plans', 'Plans', NULL)
        RETURNING key, id"""), {"m": first}).all())

    def edge(a, b, type_, extractor, sid, evidence=()):
        e = db.execute(text("INSERT INTO edges (src, dst, type, extractor, source_item_id) VALUES (:a, :b, :t, :x, :s) "
                            "RETURNING id"), {"a": ids[a], "b": ids[b], "t": type_, "x": extractor, "s": sid})
        e = e.scalar_one()
        for ev in evidence:
            db.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :s, 'test')"),
                       {"e": e, "s": ev})
        return e

    edge("fp-1", "commitment:1", "HAS_COMMITMENT", "relationship-history", first)
    edge("fp-1", "acme.test", "MENTIONS", "llm-extract", first)
    both = edge("ann@x.test", "acme.test", "WORKED_AT", "organizations", first, evidence=(first, second))
    only = edge("bo@x.test", "acme.test", "WORKED_AT", "organizations", None, evidence=(first,))
    beyond = edge("ann@x.test", "project:plans", "INVOLVED_IN", "entities", first, evidence=(first, None))
    yours = edge("bo@x.test", "project:plans", "INVOLVED_IN", "user", first)
    gone(db, "email", "box/inbox/1")
    assert keys(db, "Commitment") == set()
    assert {r.id: (r.source_item_id, r.evidence) for r in db.execute(text("""
        SELECT e.id, e.source_item_id, array_agg(ev.source_item_id ORDER BY ev.source_item_id) AS evidence
        FROM edges e LEFT JOIN edge_evidence ev ON ev.edge_id = e.id
        WHERE e.extractor <> ALL(:spine) GROUP BY e.id"""), {"spine": list(spine.RECORD_EXTRACTORS)})} == {
        both: (second, [second]), beyond: (None, [None]), yours: (None, [None])}
    assert only not in (both, beyond, yours)
    spine.run(db)
    from igneous.graph import resolve

    resolve.refresh_canonical(db)
    assert [(v.code, v.edge_id) for v in invariants.check_graph(db)] == [("link_cites_no_record", beyond)]


def test_what_extraction_made_from_a_record_goes_with_it_unless_something_else_holds_it(db):
    """Extraction reads two messages. What it made from the first alone goes when that record is deleted, at once:
    its claims, its mentions and topics, a person known only from its text (an inference linking it to someone holds
    nothing), and a topic only it was about (a co-occurrence holds nothing either). A topic the second message is
    about too stays, and so does an organization you linked someone to."""
    from types import SimpleNamespace

    from igneous.graph import extract

    body = "Jordan Lee from Acme will send the offsite budget by Friday. We chose the lake venue."
    first = mail(db, 1, "ann@x.test", ["bo@x.test"], "Offsite", body=body)
    second = mail(db, 2, "bo@x.test", ["ann@x.test"], "Re: Offsite", body="The budget looks fine.")
    mail(db, 3, "jordan@acme.test", ["ann@x.test"], "Hello")
    spine.run(db)
    ids = dict(db.execute(text("SELECT key, id FROM nodes")).all())

    def read(record, key, text_, out):
        item = SimpleNamespace(id=record, node_id=ids[key], occurred_at=T0)
        extract.store(db, item, text_, {"people": [], "organizations": [], "topics": [], "commitments": [],
                                        "decisions": [], **out})

    read(first, "fp-1", body, {
        "people": [{"name": "Jordan Lee", "quote": "Jordan Lee", "role": "sends the budget"}],
        "organizations": [{"name": "Acme", "quote": "Acme"}], "topics": ["Offsite budget", "Lake venue"],
        "commitments": [{"who": "Jordan Lee", "what": "send the offsite budget", "by_when": "Friday",
                         "quote": "will send the offsite budget by Friday"}],
        "decisions": [{"what": "the lake venue", "quote": "We chose the lake venue."}]})
    read(second, "fp-2", "The budget looks fine.", {"topics": ["Offsite budgets"]})   # the same topic
    ids |= dict(db.execute(text("SELECT key, id FROM nodes")).all())
    db.execute(text("""
        INSERT INTO edges (src, dst, type, extractor) VALUES
            (:mention, :jordan, 'SAME_AS', 'er'), (:lake, :budget, 'RELATED_TO', 'topic-normalization'),
            (:ann, :acme, 'WORKED_AT', 'user')
    """), {"mention": ids["name:jordan-lee"], "jordan": ids["jordan@acme.test"], "lake": ids["lake-venue"],
           "budget": ids["offsite-budget"], "ann": ids["ann@x.test"], "acme": ids["org:acme"]})
    assert set(db.execute(text("SELECT DISTINCT type FROM nodes")).scalars()) >= {"Commitment", "Decision", "Topic"}

    gone(db, "email", "box/inbox/1")
    assert keys(db, "Commitment") | keys(db, "Decision") == set()
    assert keys(db, "Topic") == {"offsite-budget"} and keys(db, "Organization") == {"org:acme"}
    assert "name:jordan-lee" not in keys(db, "Person") and "jordan@acme.test" in keys(db, "Person")
    assert edges(db, "MENTIONS") == set() and edges(db, "ABOUT") == {("fp-2", "offsite-budget")}
    spine.run(db)
    assert keys(db, "Message") == {"fp-2", "fp-3"}
    legal(db)


def test_one_rule_says_what_holds_a_node_and_which_edges_a_record_takes(db):
    """`node_held` (the database's rule, which the spine's garbage collection and a deleted record's trigger share)
    knows the spine's types: a message, thread, event, file, folder or place is its records, so another stage's edge
    holds it no more than an inference does, nor does yours (an intent, made again when the record comes back); a
    person is held by an edge with a record behind it, or by yours, but never by an identity link, whatever records it
    cites: each identity is kept by its own. Deleting a record leaves the spine's edges to its provenance and takes
    another stage's, an inferred reply's included."""
    record = mail(db, 1, "ann@x.test", ["bo@x.test"], "Plans")
    other = mail(db, 2, "bo@x.test", ["ann@x.test"], "Lunch")
    spine.run(db)
    for type_ in (*spine.SPINE_TYPES, "Person", "Topic"):
        node = db.execute(text("INSERT INTO nodes (type, key, name) VALUES (:t, 'k', 'k') RETURNING id"),
                          {"t": type_}).scalar_one()
        db.execute(text("""INSERT INTO edges (src, dst, type, extractor, source_item_id)
                           SELECT id, :n, 'RELATED_TO', 'entities', :r FROM nodes WHERE key = 'fp-2'"""),
                   {"n": node, "r": other})
        held = db.execute(text("SELECT node_held(:n, NULL)"), {"n": node}).scalar_one()
        assert held is (type_ not in spine.SPINE_TYPES), type_
        db.execute(text("INSERT INTO edges (src, dst, type, extractor) SELECT id, :n, 'RELATED_TO', 'user' "
                        "FROM nodes WHERE key = 'ann@x.test'"), {"n": node})
        assert db.execute(text("SELECT node_held(:n, NULL)"), {"n": node}).scalar_one() is (
            type_ not in spine.SPINE_TYPES), type_
        db.execute(text("DELETE FROM nodes WHERE id = :n"), {"n": node})
    a, b = db.execute(text("SELECT id FROM nodes WHERE key IN ('ann@x.test', 'bo@x.test') ORDER BY key")).scalars()
    alias = db.execute(text("INSERT INTO nodes (type, key, name) VALUES ('Person', 'ann@y.test', 'Ann') RETURNING id"))
    alias = alias.scalar_one()
    for extractor in ("er", "self"):
        link = db.execute(text("""INSERT INTO edges (src, dst, type, extractor) VALUES (:a, :b, 'SAME_AS', :x)
                                  RETURNING id"""), {"a": min(a, alias), "b": max(a, alias), "x": extractor})
        db.execute(text("INSERT INTO edge_evidence (edge_id, source_item_id, kind) VALUES (:e, :r, 'name')"),
                   {"e": link.scalar_one(), "r": other})
    assert db.execute(text("SELECT node_held(:n, NULL)"), {"n": alias}).scalar_one() is False
    db.execute(text("DELETE FROM nodes WHERE id = :n"), {"n": alias})
    for extractor in (*spine.RECORD_EXTRACTORS, "user", "entities", replies.EXTRACTOR):
        db.execute(text("""INSERT INTO edges (src, dst, type, extractor, source_item_id)
                           VALUES (:a, :b, 'INTRODUCED', :x, :r)"""), {"a": a, "b": b, "x": extractor, "r": record})
    gone(db, "email", "box/inbox/1")
    assert set(db.execute(text("SELECT extractor FROM edges WHERE type = 'INTRODUCED'")).scalars()) == {
        *spine.RECORD_EXTRACTORS, "user"}


def test_a_record_redacted_again_is_built_and_chunked_again_without_the_secret(db):
    """A message stored before today's redaction rules, with a key in its subject, a header name and a quoted
    header, was built and chunked. The pipeline's first step redacts it, which changes its content hash, so the spine
    and the chunker read it again, and no copy of the key is left in the graph, its provenance or the chunks."""
    from igneous import pipeline
    from igneous.connectors.base import redact_stored

    key = "AKIAABCDEFGHIJKLMNOP"
    meta = {"from": [{"email": "ops@x.test", "name": f"Ops {key}"}], "to": [{"email": "ann@x.test"}],
            "fingerprint": "fp-keys"}
    body = (f"Rotate {key} today.\n-----Original Message-----\nFrom: Ann Ames\n"
            f"Sent: Monday, January 6, 2025 8:00 AM\nSubject: {key}\n\nold key")
    record = db.execute(text("""
        INSERT INTO source_items (source, external_id, content_hash, title, body_text, raw_meta, occurred_at)
        VALUES ('email', 'box/inbox/keys', 'stored-before-the-rules', :t, :b, CAST(:m AS jsonb), :w) RETURNING id
    """), {"t": f"Re: {key}", "b": body, "m": json.dumps(meta), "w": T0}).scalar_one()
    spine.run(db)
    chunking.run(db)
    places = {"source_items": "title || body_text || raw_meta::text", "nodes": "name || props::text",
              "edges": "props::text", "chunks": "text", "spine_node_support": "COALESCE(name, '') || props::text",
              "spine_quotes": "sender || subject"}

    def holding() -> set[str]:
        return {table for table, where in places.items()
                if db.execute(text(f"SELECT count(*) FROM {table} WHERE {where} LIKE :k"), {"k": f"%{key}%"}).scalar()}

    assert holding() == set(places) - {"edges"}
    assert redact_stored(db) == {"checked": 1, "redacted": 1}
    marks = db.execute(text("SELECT content_hash, spined_hash, chunked_hash FROM source_items WHERE id = :i"),
                       {"i": record}).one()
    assert marks.content_hash != "stored-before-the-rules" and marks.spined_hash is None and marks.chunked_hash is None
    # The new content hash alone makes both stages read it again: when the record was stamped doesn't matter.
    db.execute(text("UPDATE source_items SET updated_at = '2000-01-01' WHERE id = :i"), {"i": record})
    db.commit()
    results = pipeline.run(db, ["spine", "chunk"])
    assert results["spine"]["result"] == 1 and results["chunk"]["result"] == 1
    assert holding() == set()
    assert db.execute(text("SELECT name FROM nodes WHERE key = 'ops@x.test'")).scalar() == "Ops [REDACTED:aws_access_key]"
    legal(db)


# --- replies -----------------------------------------------------------------------------------------------------------

def gmail(s, n, frm, to, title, **meta):
    return put(s, "gmail", f"m{n}", {"from": [{"email": frm}], "to": [{"email": t} for t in to],
                                     "fingerprint": f"fp-{n}", "message_id": f"<{n}@x.test>",
                                     "gmail_thread_id": "t1", **meta}, title, T0 + timedelta(hours=n))


def test_in_reply_to_links_the_ingested_parent_whenever_it_arrives(db):
    gmail(db, 2, "bo@x.test", ["ann@x.test"], "Re: Plans", in_reply_to="<1@x.test>")
    gmail(db, 3, "ann@x.test", ["bo@x.test"], "Re: Plans", in_reply_to="<2@x.test>")
    spine.run(db)
    assert edges(db, "REPLIES_TO") == {("fp-3", "fp-2")}   # the first message isn't here yet: no placeholder
    gmail(db, 1, "ann@x.test", ["bo@x.test"], "Plans")
    spine.run(db)
    assert edges(db, "REPLIES_TO") == {("fp-3", "fp-2"), ("fp-2", "fp-1")}
    assert keys(db, "Message") == {"fp-1", "fp-2", "fp-3"}
    legal(db)


def quoting(s, n, when, quoted_sent="Mon 8/20/2001 10:20 AM"):
    body = (f"Sounds good.\n\n -----Original Message-----\nFrom: Rice, Ken \nSent: {quoted_sent} \n"
            "To: Skilling, Jeff \nSubject: RE: Astros tickets\n\nThanks for the tickets.")
    return mail(s, n, "jeff.skilling@x.test", ["ken.rice@x.test"], "RE: Astros tickets", when=when, body=body)


def ken(s, n, when):
    return put(s, "email", f"box/ken/{n}", {"from": [{"email": "ken.rice@x.test"}], "to": [{"email": "jeff@x.test"}],
                                           "fingerprint": f"ken-{n}", "x_from": "Rice, Ken"}, "Astros tickets", when)


def quoted_replies(s):
    return {(c, p) for c, p in s.execute(text("""
        SELECT a.key, b.key FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
        WHERE e.type = 'REPLIES_TO' AND e.extractor = :x"""), {"x": quoted.EXTRACTOR})}


def test_a_quote_links_the_one_message_it_names_and_is_replaced_when_that_changes(db):
    sent = datetime(2001, 8, 20, 15, 20, tzinfo=UTC)   # 10:20 AM in Houston (UTC-5)
    quoting(db, 1, sent + timedelta(hours=3))
    spine.run(db)
    assert quoted_replies(db) == set()                  # its parent isn't here yet
    ken(db, 1, sent)
    spine.run(db)
    assert quoted_replies(db) == {("fp-1", "ken-1")}    # linked when the parent arrives
    ken(db, 2, sent + timedelta(hours=2))               # 10:20 AM in Los Angeles: just as good a match
    spine.run(db)
    assert quoted_replies(db) == set()                  # two candidates: no link rather than a guess
    gone(db, "email", "box/ken/2")
    spine.run(db)
    assert quoted_replies(db) == {("fp-1", "ken-1")}
    legal(db)


def read_from(s, extractor: str) -> dict[str, tuple[str | None, list[str]]]:
    """Each reply link of `extractor`: {reply: (its own record, the records it lists as read from or cites)}, by
    external id."""
    return {r.reply: (r.own, sorted(r.records)) for r in s.execute(text("""
        SELECT a.key AS reply, own.external_id AS own,
               ARRAY(SELECT si.external_id FROM source_items si WHERE si.id IN (
                   SELECT y.source_item_id FROM spine_edge_support y WHERE y.edge_id = e.id
                   UNION SELECT ev.source_item_id FROM edge_evidence ev WHERE ev.edge_id = e.id)) AS records
        FROM edges e JOIN nodes a ON a.id = e.src LEFT JOIN source_items own ON own.id = e.source_item_id
        WHERE e.type = 'REPLIES_TO' AND e.extractor = :x"""), {"x": extractor})}


def test_a_quoted_reply_is_read_from_every_copy_of_the_reply_and_goes_with_the_last(db):
    """The quote is the reply's own text: its link points at the reply's record and lists every copy of it (one email
    filed in two folders), like a link a header gives. A copy deleted leaves it on the other; the last takes it."""
    sent = datetime(2001, 8, 20, 15, 20, tzinfo=UTC)
    ken(db, 1, sent)
    body = (" -----Original Message-----\nFrom: Rice, Ken \nSent: Mon 8/20/2001 10:20 AM \n"
            "Subject: RE: Astros tickets\n\nThanks for the tickets.")
    for folder in ("inbox", "all_documents"):
        put(db, "email", f"box/{folder}/1", {"from": [{"email": "jeff.skilling@x.test"}],
                                             "to": [{"email": "ken.rice@x.test"}], "fingerprint": "fp-1"},
            "RE: Astros tickets", sent + timedelta(hours=3), body)
    spine.run(db)
    own, records = read_from(db, quoted.EXTRACTOR)["fp-1"]
    assert own in records and records == ["box/all_documents/1", "box/inbox/1"]
    legal(db)
    gone(db, "email", "box/inbox/1")
    spine.run(db)
    assert read_from(db, quoted.EXTRACTOR) == {"fp-1": ("box/all_documents/1", ["box/all_documents/1"])}
    legal(db)
    gone(db, "email", "box/all_documents/1")
    spine.run(db)
    assert read_from(db, quoted.EXTRACTOR) == {}
    legal(db)


def built(s) -> None:
    """The spine, then the inferred replies (a derived stage, after it in the pipeline)."""
    spine.run(s)
    replies.run(s)


def test_inferred_replies_are_the_same_built_at_once_or_in_steps(db):
    """Within a thread, a "Re:" answers the latest earlier message from someone else, even one that answers another.
    Each cites the records of its reply, and none is the spine's."""
    mail(db, 1, "alice@x.test", ["bob@x.test"], "Budget")
    mail(db, 2, "bob@x.test", ["alice@x.test"], "Re: Budget")
    mail(db, 3, "alice@x.test", ["bob@x.test"], "Re: Budget")
    spine.run(db)
    assert edges(db, "REPLIES_TO") == set()
    replies.run(db)
    at_once = edges(db, "REPLIES_TO")
    assert read_from(db, replies.EXTRACTOR) == {"fp-2": (None, ["box/inbox/2"]), "fp-3": (None, ["box/inbox/3"])}
    db.execute(text("TRUNCATE source_items, nodes, edges, spine_gc_nodes, spine_gc_edges RESTART IDENTITY CASCADE"))
    mail(db, 1, "alice@x.test", ["bob@x.test"], "Budget")
    mail(db, 2, "bob@x.test", ["alice@x.test"], "Re: Budget")
    built(db)
    mail(db, 3, "alice@x.test", ["bob@x.test"], "Re: Budget")
    built(db)
    assert edges(db, "REPLIES_TO") == at_once == {("fp-2", "fp-1"), ("fp-3", "fp-2")}
    legal(db)
    gone(db, "email", "box/inbox/3")  # the reply's record takes the link it cites
    assert edges(db, "REPLIES_TO") == {("fp-2", "fp-1")}


def test_replies_sent_at_one_time_are_inferred_the_same_whichever_was_stored_first(db):
    """Bo and Cy answer Ann at the same minute, and Ann answers after both: which one she answers doesn't depend on
    which of the two was stored, and so built, first."""
    people = ("ann@x.test", "bo@x.test", "cy@x.test")
    said = {1: ("ann@x.test", "Budget", 0), 2: ("bo@x.test", "Re: Budget", 1), 3: ("cy@x.test", "Re: Budget", 1),
            4: ("ann@x.test", "Re: Budget", 2)}

    def stored(order):
        db.execute(text("TRUNCATE source_items, nodes, edges, spine_gc_nodes, spine_gc_edges RESTART IDENTITY CASCADE"))
        for n in order:
            sender, title, hours = said[n]
            mail(db, n, sender, [p for p in people if p != sender], title, T0 + timedelta(hours=hours))
        built(db)
        return edges(db, "REPLIES_TO")

    assert stored([1, 2, 3, 4]) == stored([1, 3, 2, 4]) == {("fp-2", "fp-1"), ("fp-3", "fp-1"), ("fp-4", "fp-3")}


# --- threads -----------------------------------------------------------------------------------------------------------

def said(s, n, frm, to, title, parent=None, references=None, source="email", **meta):
    """A message as a mail client writes it: its own Message-ID `<n@x.test>`, and a reply's In-Reply-To and
    References (its parent's References and the parent)."""
    headers = {}
    if parent is not None:
        headers = {"in_reply_to": f"<{parent}@x.test>",
                   "references": [f"<{m}@x.test>" for m in (references if references is not None else [parent])]}
    return put(s, source, f"box/{n}", {"from": [{"email": frm}], "to": [{"email": t} for t in to],
                                       "message_id": f"<{n}@x.test>", "fingerprint": f"fp-{n}", **headers, **meta},
               title, T0 + timedelta(hours=n))


def threads(s) -> dict[str, str]:
    """Each message -> its thread's key."""
    return dict(s.execute(text("""
        SELECT m.key, t.key FROM edges e JOIN nodes m ON m.id = e.src JOIN nodes t ON t.id = e.dst
        WHERE e.type = 'IN_THREAD'""")).all())


def test_a_reply_and_the_message_it_answers_are_one_thread(db):
    """The message that began a conversation has no reply headers and its reply names it. Both are one thread,
    keyed by the first message's Message-ID, so the reply's REPLIES_TO stays inside it."""
    said(db, 1, "mira@x.test", ["jo@x.test"], "Practice problems")
    said(db, 2, "jo@x.test", ["mira@x.test"], "Re: Practice problems", parent=1)
    spine.run(db)
    assert threads(db) == {"fp-1": "<1@x.test>", "fp-2": "<1@x.test>"}
    assert edges(db, "REPLIES_TO") == {("fp-2", "fp-1")}
    legal(db)


def test_a_conversation_is_one_thread_whichever_message_was_stored_first(db):
    """The first message stored before its replies moves to their thread when the first reply arrives; a reply stored
    before the message it answers is in that thread from the start. Built at once or in steps, in either order, the
    graph is the same."""
    conversation = [
        (1, "mira@x.test", ["jo@x.test"], "Practice problems", None, None),
        (2, "jo@x.test", ["mira@x.test"], "Re: Practice problems", 1, None),
        (3, "mira@x.test", ["jo@x.test"], "Re: Practice problems", 2, [1, 2]),
    ]

    def stored(steps):
        db.execute(text("TRUNCATE source_items, nodes, edges, spine_gc_nodes, spine_gc_edges RESTART IDENTITY CASCADE"))
        for step in steps:
            for n, frm, to, title, parent, refs in step:
                said(db, n, frm, to, title, parent, refs)
            spine.run(db)
        legal(db)
        return snapshot(db)

    at_once = stored([conversation])
    assert stored([[m] for m in conversation]) == stored([[m] for m in reversed(conversation)]) == at_once
    assert stored([conversation[1:], conversation[:1]]) == at_once
    assert threads(db) == dict.fromkeys(("fp-1", "fp-2", "fp-3"), "<1@x.test>")


def test_conversations_that_share_a_subject_and_people_stay_apart(db):
    """Two conversations titled "Exam room" between the same two people, on different days, are two threads; mail
    without reply headers (Enron) is still grouped by subject and people."""
    said(db, 1, "mira@x.test", ["ro@x.test"], "Exam room")
    said(db, 2, "ro@x.test", ["mira@x.test"], "Re: Exam room", parent=1)
    said(db, 30, "mira@x.test", ["ro@x.test"], "Exam room")
    said(db, 31, "ro@x.test", ["mira@x.test"], "Re: Exam room", parent=30)
    mail(db, 50, "ann@x.test", ["bo@x.test"], "Budget")
    mail(db, 51, "bo@x.test", ["ann@x.test"], "RE: Budget")
    spine.run(db)
    assert threads(db) == {"fp-1": "<1@x.test>", "fp-2": "<1@x.test>", "fp-30": "<30@x.test>",
                           "fp-31": "<30@x.test>", "fp-50": "subject:budget|ann@x.test,bo@x.test",
                           "fp-51": "subject:budget|ann@x.test,bo@x.test"}
    legal(db)


def test_a_chain_of_in_reply_to_alone_is_one_thread(db):
    """Some clients write In-Reply-To without References: each reply names only its parent. The chain is one thread
    however its messages arrive: here the middle one last."""
    said(db, 3, "ann@x.test", ["bo@x.test"], "Re: Plans", parent=2, references=[])
    said(db, 1, "ann@x.test", ["bo@x.test"], "Plans")
    spine.run(db)
    assert threads(db) == {"fp-3": "<2@x.test>", "fp-1": "subject:plans|ann@x.test,bo@x.test"}
    said(db, 2, "bo@x.test", ["ann@x.test"], "Re: Plans", parent=1, references=[])
    spine.run(db)
    assert threads(db) == dict.fromkeys(("fp-1", "fp-2", "fp-3"), "<1@x.test>")
    assert edges(db, "REPLIES_TO") == {("fp-2", "fp-1"), ("fp-3", "fp-2")}
    legal(db)


def test_when_its_replies_go_the_first_message_goes_back_to_its_subject_thread(db):
    """Deleting the replies leaves what a build of the first message alone gives; deleting the first message leaves
    its replies in the thread its headers name."""
    said(db, 1, "mira@x.test", ["jo@x.test"], "Practice problems")
    said(db, 2, "jo@x.test", ["mira@x.test"], "Re: Practice problems", parent=1)
    said(db, 3, "mira@x.test", ["jo@x.test"], "Re: Practice problems", parent=2, references=[1, 2])
    spine.run(db)
    gone(db, "email", "box/3")
    gone(db, "email", "box/2")
    spine.run(db)
    assert threads(db) == {"fp-1": "subject:practice problems|jo@x.test,mira@x.test"}
    legal(db)
    said(db, 2, "jo@x.test", ["mira@x.test"], "Re: Practice problems", parent=1)
    said(db, 3, "mira@x.test", ["jo@x.test"], "Re: Practice problems", parent=2, references=[1, 2])
    spine.run(db)
    gone(db, "email", "box/1")
    spine.run(db)
    assert threads(db) == {"fp-2": "<1@x.test>", "fp-3": "<1@x.test>"}
    assert edges(db, "REPLIES_TO") == {("fp-3", "fp-2")}
    legal(db)


def test_a_reply_to_a_gmail_message_joins_its_conversation(db):
    """Gmail's conversations are Gmail's own; another source's reply to a Gmail message is in that conversation."""
    said(db, 1, "mira@x.test", ["jo@x.test"], "Trip", source="gmail", gmail_thread_id="t1")
    said(db, 2, "jo@x.test", ["mira@x.test"], "Re: Trip", parent=1)
    spine.run(db)
    assert threads(db) == {"fp-1": "gmail:t1", "fp-2": "gmail:t1"}
    legal(db)


# --- incremental equals at once --------------------------------------------------------------------------------------

CORPUS = [
    ("email", "box/inbox/1", {"from": [{"email": "ann@x.test", "name": "Ann Lee"}], "to": [{"email": "bo@x.test"}],
                              "cc": [{"email": "cy@x.test"}], "fingerprint": "fp-1"}, "Budget", 1, "first"),
    ("email", "box/sent/1", {"from": [{"email": "ann@x.test"}], "to": [{"email": "bo@x.test"}],
                             "cc": [{"email": "cy@x.test"}], "fingerprint": "fp-1"}, "Budget", 1, "first"),
    ("email", "box/inbox/2", {"from": [{"email": "bo@x.test"}], "to": [{"email": "ann@x.test"}],
                              "cc": [{"email": "cy@x.test"}], "fingerprint": "fp-2"}, "Re: Budget", 2, "ok"),
    ("email", "box/inbox/3", {"from": [{"email": "ann@x.test"}], "to": [{"email": "bo@x.test"}],
                              "cc": [{"email": "cy@x.test"}], "fingerprint": "fp-3"}, "Re: Budget", 3,
     "Done.\n -----Original Message-----\nFrom: Bo, Bob \nSent: Mon 1/6/2025 6:00 AM \nSubject: Re: Budget\n\nok"),
    ("gmail", "g1", {"from": [{"email": "dee@x.test", "name": "Dee"}], "to": [{"email": "ann@x.test"}],
                     "message_id": "<g1@x.test>", "fingerprint": "fp-g1", "gmail_thread_id": "t1",
                     "in_reply_to": "<g0@x.test>"}, "Re: Trip", 4, "sure"),
    ("gmail", "g0", {"from": [{"email": "ann@x.test"}], "to": [{"email": "dee@x.test", "name": "Dee Dee Ray"}],
                     "message_id": "<g0@x.test>", "fingerprint": "fp-g0", "gmail_thread_id": "t1",
                     "labels": ["SENT"]}, "Trip", 3, "go?"),
    ("gcal", "acct/cal/s_1", {"event_key": "gcal:s", "recurring": True,
                              "attendees": [{"email": "ann@x.test", "response": "accepted"},
                                            {"email": "bo@x.test", "response": "declined"}]}, "Standup", 5, ""),
    ("gcal", "acct/cal/s_2", {"event_key": "gcal:s", "recurring": True,
                              "attendees": [{"email": "ann@x.test", "response": "accepted"},
                                            {"email": "bo@x.test", "response": "accepted"}]}, "Standup", 30, ""),
    ("gcontacts", "acct/people/1", {"emails": ["bo@x.test"], "phones": ["6145550100"]}, "Bob Bo", None, ""),
    ("linkedin", "connection/cy", {"kind": "connection", "name": "Cy Young", "email": "cy@x.test",
                                   "url": "https://www.linkedin.com/in/cy", "company": "Globex Inc"}, "Cy Young", None,
     ""),
    ("imessage", "c1/2025-01-07", {"chat": "c1", "participants": ["6145550100"], "senders": ["6145550100", "me"]},
     "Bob Bo", 24, "hi"),
    ("drive", "a@x.test/f1", {"drive_id": "f1", "path": "drive/f1", "parents": ["p"]}, "plan.pdf", 6, "plan"),
    ("drive", "b@x.test/f1", {"drive_id": "f1", "path": "drive/f1", "parents": ["p"],
                              "parent_names": {"p": "Plans"}}, "plan.pdf", 6, "plan"),
    # A reply ingested before the message it quotes (its sender's folder synced later).
    ("email", "box/inbox/9", {"from": [{"email": "ann@x.test"}], "to": [{"email": "dee@x.test"}],
                              "fingerprint": "fp-9"}, "RE: Lunch", 31,
     "Yes!\n -----Original Message-----\nFrom: Ray, Dee \nSent: Tue 1/7/2025 9:00 AM \nSubject: Lunch\n\nNoon?"),
    ("email", "box/dee/1", {"from": [{"email": "dee@x.test"}], "to": [{"email": "ann@x.test"}],
                            "fingerprint": "fp-8", "x_from": "Ray, Dee"}, "Lunch", 29, "Noon?"),
    # Mail with reply headers: a conversation's first message stored before its reply.
    ("email", "box/sent/20", {"from": [{"email": "ann@x.test"}], "to": [{"email": "eve@x.test"}],
                              "message_id": "<c1@x.test>", "fingerprint": "fp-c1"}, "Exam room", 40, "Which room?"),
    ("email", "box/inbox/21", {"from": [{"email": "eve@x.test"}], "to": [{"email": "ann@x.test"}],
                               "message_id": "<c2@x.test>", "in_reply_to": "<c1@x.test>",
                               "references": ["<c1@x.test>"], "fingerprint": "fp-c2"}, "Re: Exam room", 41, "B12."),
]


def snapshot(s) -> dict:
    return {
        "nodes": sorted(s.execute(text("SELECT type, key, name, props::text FROM nodes")).all()),
        "edges": sorted(s.execute(text("""
            SELECT a.key, b.key, e.type, e.extractor, e.valid_from, e.valid_to, e.confidence
            FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst""")).all()),
        "items": sorted(s.execute(text("SELECT external_id, item_class FROM source_items")).all()),
    }


def build(s, steps):
    s.execute(text("TRUNCATE source_items, nodes, edges, spine_gc_nodes, spine_gc_edges RESTART IDENTITY CASCADE"))
    for step in steps:
        for source, external_id, meta, title, hours, body in step:
            put(s, source, external_id, meta, title, None if hours is None else T0 + timedelta(hours=hours), body)
        spine.run(s)
    legal(s)
    return snapshot(s)


def test_an_incremental_build_equals_one_build_of_the_same_records(db, monkeypatch):
    at_once = build(db, [CORPUS])
    assert build(db, [CORPUS[:3], CORPUS[3:7], CORPUS[7:]]) == at_once
    assert build(db, [[r] for r in CORPUS]) == at_once
    # What an upgrade does: every record pending again with no support recorded, built in small batches.
    monkeypatch.setattr(spine, "BATCH", 2)  # the last reply and the message it quotes in different batches
    db.execute(text("TRUNCATE spine_node_support, spine_edge_support, spine_quotes"))
    db.execute(text("UPDATE source_items SET spined_hash = NULL"))
    spine.run(db)
    assert snapshot(db) == at_once
    # And what the corpus is meant to show is there: copies are one message, replies of every kind, a series.
    assert {(e[0], e[1], e[3]) for e in at_once["edges"] if e[2] == "REPLIES_TO"} == {
        ("fp-g1", "fp-g0", "spine"), ("fp-3", "fp-2", "spine-quoted"), ("fp-9", "fp-8", "spine-quoted"),
        ("fp-c2", "fp-c1", "spine")}
    replies.run(db)  # and the one no record names, inferred after the spine
    assert {(a, b) for a, b in edges(db, "REPLIES_TO")} - {(e[0], e[1]) for e in at_once["edges"]} == {
        ("fp-2", "fp-1")}
    assert {(e[0], e[1]) for e in at_once["edges"] if e[2] == "IN_THREAD" and e[0].startswith("fp-c")} == {
        ("fp-c1", "<c1@x.test>"), ("fp-c2", "<c1@x.test>")}
    assert sum(1 for n in at_once["nodes"] if n[0] == "Message") == 10


# --- upgrading a database built before provenance ------------------------------------------------------------------

def test_an_existing_database_records_support_once_and_sheds_what_nothing_supports(test_db, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from conftest import API, TEST_DB
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session

    from igneous.config import settings

    name = f"{TEST_DB}_upgrade"
    url = make_url(settings.database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    monkeypatch.setattr(settings, "database_url", url)  # migrations/env.py connects to settings.database_url
    engine = create_engine(url)
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        command.upgrade(config, "0008")
        with engine.begin() as c:  # what the watermark-era spine and chunk left behind
            for n, updated in ((1, "2025-01-01"), (2, "2025-03-01")):
                c.execute(text("""
                    INSERT INTO source_items (id, source, external_id, content_hash, title, body_text, raw_meta,
                                              occurred_at, updated_at)
                    VALUES (:n, 'email', :e, :e, 'Plans', 'body', CAST(:m AS jsonb), '2025-01-01', :u)
                """), {"n": n, "e": f"box/inbox/{n}", "u": updated, "m": json.dumps({
                    "from": [{"email": "ann@x.test"}], "to": [{"email": "bo@x.test"}], "fingerprint": f"fp-{n}",
                    **({"in_reply_to": "<lost@x.test>"} if n == 2 else {})})})
            c.execute(text("""
                INSERT INTO source_items (id, source, external_id, content_hash, title, raw_meta, updated_at)
                VALUES (3, 'linkedin', 'connection/cy', 'li', 'Cy Young', CAST(:m AS jsonb), '2025-01-01')
            """), {"m": json.dumps({"kind": "connection", "name": "Cy Young", "email": "cy@globex.test",
                                    "company": "Globex"})})
            c.execute(text("INSERT INTO pipeline_state (stage, watermark) VALUES ('spine', '2025-03-01'), "
                           "('chunk', '2025-02-01')"))
            c.execute(text("""
                INSERT INTO nodes (id, type, key, name, props, source_item_id) VALUES
                    (1, 'Message', 'fp-1', 'Plans', '{}', 1), (2, 'Message', 'fp-2', 'Plans', '{}', 2),
                    (3, 'Message', '<lost@x.test>', '(not ingested)', '{}', NULL),
                    (4, 'Person', 'ann@x.test', 'Ann', '{}', NULL),
                    (5, 'Person', 'cy@globex.test', 'Cy Young', '{}', 3),
                    (6, 'Organization', 'globex.test', 'Globex', '{"source": "linkedin"}', NULL)
            """))
            c.execute(text("""
                INSERT INTO edges (src, dst, type, extractor, source_item_id) VALUES
                    (4, 1, 'SENT', 'spine', 1), (2, 3, 'REPLIES_TO', 'spine', 2), (5, 6, 'MEMBER_OF', 'linkedin', 3)
            """))
            for table in ("source_items", "nodes"):
                c.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT max(id) FROM {table}))"))
        command.upgrade(config, "head")
        with engine.connect() as c:
            # Chunk keeps its progress; every record waits for the spine to record what it supports.
            assert c.execute(text("SELECT external_id, spined_hash, chunked_hash FROM source_items ORDER BY id")).all() \
                == [("box/inbox/1", None, "box/inbox/1"), ("box/inbox/2", None, None), ("connection/cy", None, "li")]
            assert c.execute(text("SELECT count(*) FROM nodes WHERE name = '(not ingested)'")).scalar() == 0
            assert c.execute(text("SELECT to_regclass('pipeline_state')")).scalar() is None
        with Session(engine) as s:
            assert spine.run(s) == 3
            assert keys(s, "Message") == {"fp-1", "fp-2"}
            assert keys(s, "Organization") == {"org:globex"}   # the address-keyed company had no record left
            assert edges(s, "MEMBER_OF") == {("cy@globex.test", "org:globex")}
            assert s.execute(text("SELECT count(*) FROM spine_gc_nodes")).scalar() == 0
            legal(s)
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_an_existing_database_threads_each_conversation_once_after_one_run(test_db, monkeypatch):
    """Migration 0015: a database built when a conversation's first message was keyed by its subject (and its replies
    by its Message-ID) rebuilds that conversation's records, and only those, into one thread on the next run."""
    from alembic import command
    from alembic.config import Config
    from conftest import API, TEST_DB
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session

    from igneous.config import settings

    def by_own_headers(s, rows):  # the spine as it was
        out = {}
        for r in rows:
            meta = r.raw_meta
            out[r.id] = (f"gmail:{meta['gmail_thread_id']}" if meta.get("gmail_thread_id")
                         else (meta.get("references") or [None])[0] or meta.get("in_reply_to")
                         or spine._subject_key(meta, r.title))
        return out

    name = f"{TEST_DB}_threads"
    url = make_url(settings.database_url).set(database=name).render_as_string(hide_password=False)
    admin = create_engine(make_url(settings.database_url).set(database="postgres"), isolation_level="AUTOCOMMIT")
    config = Config(str(API / "alembic.ini"))
    config.set_main_option("script_location", str(API / "migrations"))
    monkeypatch.setattr(settings, "database_url", url)  # migrations/env.py connects to settings.database_url
    engine = create_engine(url)
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        command.upgrade(config, "0014")
        with Session(engine) as s:
            current = spine.thread_keys
            monkeypatch.setattr(spine, "thread_keys", by_own_headers)
            said(s, 1, "mira@x.test", ["jo@x.test"], "Practice problems")
            said(s, 2, "jo@x.test", ["mira@x.test"], "Re: Practice problems", parent=1)
            said(s, 3, "jo@x.test", ["mira@x.test"], "Trip", source="gmail", gmail_thread_id="t1")
            mail(s, 4, "ann@x.test", ["bo@x.test"], "Budget")
            assert spine.run(s) == 4
            assert threads(s)["fp-1"] != threads(s)["fp-2"]
            monkeypatch.setattr(spine, "thread_keys", current)
        command.upgrade(config, "0015")
        with Session(engine) as s:
            assert s.execute(text("SELECT external_id FROM source_items WHERE spined_hash IS NULL ORDER BY id")) \
                .scalars().all() == ["box/1", "box/2"]
            assert spine.run(s) == 2
            assert threads(s) == {"fp-1": "<1@x.test>", "fp-2": "<1@x.test>", "fp-3": "gmail:t1",
                                  "fp-4": "subject:budget|ann@x.test,bo@x.test"}
            legal(s)
            assert spine.run(s) == 0
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.mark.parametrize("source,meta", [
    ("email", {"fingerprint": "fp-date", "from": [{"email": "ann@x.test"}],
               "to": [{"email": "bo@x.test"}]}),
    ("gcal", {"event_key": "gcal:date", "attendees": [{"email": "ann@x.test"}]}),
])
def test_a_date_only_sync_reaches_the_graph_and_search_on_rebuild(db, source, meta):
    from igneous import pipeline

    item = SourceItem(source, "date", "Plans", "Unchanged body", T0, raw_meta=meta)
    assert store(db, item)[0] == "inserted"
    pipeline.run(db, ["spine", "chunk"])
    # The unchanged mail text keeps its vector; calendar text contains the date and must be embedded again.
    db.execute(text("UPDATE chunks SET embedding = CAST(:v AS vector), embedding_model = :m"),
               {"v": str([0.5] * 384), "m": "BAAI/bge-small-en-v1.5"})
    old_chunk = db.execute(text("SELECT id, text FROM chunks")).one()
    changed = replace(item, occurred_at=T0 + timedelta(hours=8))
    assert store(db, changed)[0] == "updated"
    pending = db.execute(text("SELECT spined_hash, chunked_hash FROM source_items")).one()
    assert pending == (None, None)
    result = pipeline.run(db, ["spine", "chunk"])
    assert result["spine"]["result"] == result["chunk"]["result"] == 1
    assert set(db.execute(text("SELECT at FROM spine_node_support")).scalars()) == {changed.occurred_at}
    assert set(db.execute(text("SELECT valid_from FROM edges WHERE source_item_id IS NOT NULL")).scalars()) == {
        changed.occurred_at}
    chunk = db.execute(text("SELECT id, text, meta, embedding IS NOT NULL AS embedded FROM chunks")).one()
    assert chunk.meta["occurred_at"] == changed.occurred_at.isoformat()
    if source == "email":
        assert (chunk.id, chunk.text, chunk.embedded) == (old_chunk.id, old_chunk.text, True)
    else:
        assert str(changed.occurred_at) in chunk.text and str(T0) not in chunk.text
        assert not chunk.embedded
    assert spine.run(db) == chunking.run(db) == 0
    legal(db)


def test_a_date_changed_while_the_spine_reads_it_stays_pending(committed_db, monkeypatch):
    item = SourceItem("email", "date", "Plans", "Unchanged body", T0,
                      raw_meta={"fingerprint": "fp-date", "from": [{"email": "ann@x.test"}]})
    store(committed_db, item)
    committed_db.commit()
    changed = replace(item, occurred_at=T0 + timedelta(hours=8))
    build = spine.BUILDERS["email"]

    def rescheduled_meanwhile(b, record):
        if record.occurred_at == T0:
            with SessionLocal() as sync:
                store(sync, changed)
                sync.commit()
        build(b, record)

    monkeypatch.setitem(spine.BUILDERS, "email", rescheduled_meanwhile)
    assert spine.run(committed_db) == 2
    assert set(committed_db.execute(text("SELECT valid_from FROM edges WHERE source_item_id IS NOT NULL"))
               .scalars()) == {changed.occurred_at}
