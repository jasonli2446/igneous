"""Days are counted in your zone (igneous/when.py): a conversation is the day it was where you are and shows local
times, changing the zone moves stored days without duplicates, a date-only value is its own date in every zone, and
the database counts days in your zone. Synthetic data only."""
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_local_sources import chat_db, text_message
from test_takeout import CHAT_GROUP, build_zip

from igneous import pipeline, when
from igneous.config import Settings, settings
from igneous.connectors import takeout
from igneous.connectors.ai_chats import AIChatConnector
from igneous.connectors.base import SourceItem, first_day_elsewhere, run_sync
from igneous.connectors.imessage import MessagesConnector
from igneous.main import app

LA = "America/Los_Angeles"  # UTC-8 in January
# A conversation from 17:00 to 01:00 UTC: 09:00 to 17:00 on one day in Los Angeles, across two days in UTC.
EVENING = [(datetime(2025, 1, 14, 17, 0, tzinfo=UTC), "lunch plans?"),
           (datetime(2025, 1, 14, 23, 30, tzinfo=UTC), "the usual place"),
           (datetime(2025, 1, 15, 1, 0, tzinfo=UTC), "see you there")]


@pytest.fixture
def los_angeles(monkeypatch):
    monkeypatch.setattr(settings, "timezone", LA)


def days(db, source: str) -> list[tuple[str, str]]:
    """The stored day items of `source`: (external id, the zone it was keyed in)."""
    return [tuple(r) for r in db.execute(text("""
        SELECT external_id, COALESCE(raw_meta->>'zone', 'UTC') FROM source_items WHERE source = :s ORDER BY 1
    """), {"s": source})]


# ---- the zone ----

def test_the_zone_is_the_setting_else_this_computers(monkeypatch):
    monkeypatch.setattr(settings, "timezone", LA)
    assert when.name() == LA
    monkeypatch.setattr(settings, "timezone", "")
    try:
        for tz, zone in (("Europe/Lisbon", "Europe/Lisbon"), ("Etc/UTC", "UTC"), ("Not/AZone", None)):
            when._machine.cache_clear()
            monkeypatch.setenv("TZ", tz)
            assert when.name() == (zone or when.name()), tz  # UTC under any of its names; an unknown TZ is passed over
            assert when.valid(when.name())
    finally:
        when._machine.cache_clear()
    with pytest.raises(ValueError, match="America/Los_Angeles"):
        Settings(timezone="Mars/Olympus")


def test_a_day_and_a_clock_time_are_your_zones(los_angeles):
    at = datetime(2025, 1, 15, 1, 0, tzinfo=UTC)
    assert (when.day(at), when.clock(at)) == ("2025-01-14", "17:00")
    # The day the clocks spring forward is 23 hours long, and the day they fall back 25.
    assert [end - start for start, end in (when.day_span("2025-03-09"), when.day_span("2025-11-02"))] == [
        timedelta(hours=23), timedelta(hours=25)]
    # A date-only value (UTC midnight of its date) is its own date in every zone; an instant is the day it was here.
    midnight = datetime(2025, 6, 2, tzinfo=UTC)
    assert (when.record_day(midnight, date_only=True), when.record_day(midnight)) == ("2025-06-02", "2025-06-01")
    assert (when.answered(midnight, date_only=True), when.answered(midnight)) == ("2025-06-02", midnight)


def test_the_database_counts_days_in_your_zone(test_db, los_angeles):
    """A date Postgres casts from a time is yours, and so is a time given without a zone (a filter's "January 14")."""
    from igneous import db as database

    engine = database._engine(settings.database_url)
    try:
        with engine.connect() as c:
            assert c.execute(text("SELECT CAST(TIMESTAMPTZ '2025-01-15 01:00Z' AS date)")).scalar() == date(2025, 1, 14)
            assert c.execute(text("SELECT CAST(TIMESTAMP '2025-01-14 00:00' AS timestamptz)")).scalar() == datetime(
                2025, 1, 14, 8, tzinfo=UTC)
    finally:
        engine.dispose()


# ---- day items in your zone ----

def evening_chat(tmp_path: Path) -> Path:
    chat = chat_db(tmp_path / "chat.db")
    for rowid, (at, body) in enumerate(EVENING, 1):
        text_message(chat, rowid, at, body)
    return chat


def test_a_conversation_is_one_item_on_its_local_day_with_local_times(tmp_path, los_angeles):
    (item,) = [i for i in MessagesConnector(evening_chat(tmp_path)).sync({}) if isinstance(i, SourceItem)]
    assert (item.external_id, item.title, item.raw_meta["day"], item.raw_meta["zone"]) == (
        "+15555550100/2025-01-14", "+15555550100 — 2025-01-14", "2025-01-14", LA)
    assert item.body_text.splitlines() == ["[09:00] +15555550100: lunch plans?",
                                           "[15:30] +15555550100: the usual place",
                                           "[17:00] +15555550100: see you there"]
    assert item.occurred_at == EVENING[0][0]


def test_changing_the_zone_moves_stored_messages_days_without_duplicates(db, tmp_path, monkeypatch):
    chat = evening_chat(tmp_path)

    def sync() -> dict:
        return run_sync(db, MessagesConnector(chat, first_day_elsewhere=first_day_elsewhere(db, "imessage")))

    sync()  # in UTC, the zone the tests count in: two days
    assert days(db, "imessage") == [("+15555550100/2025-01-14", "UTC"), ("+15555550100/2025-01-15", "UTC")]
    monkeypatch.setattr(settings, "timezone", LA)
    moved = sync()  # read again from the oldest day stored in another zone
    assert days(db, "imessage") == [("+15555550100/2025-01-14", LA)]
    assert (moved["updated"], moved["deleted"]) == (1, 1)
    body = db.execute(text("SELECT body_text FROM source_items WHERE source = 'imessage'")).scalar()
    assert all(said in body for _, said in EVENING)
    again = sync()  # nothing new, and nothing is ever deleted in the zone the days are in
    assert (again["inserted"], again["updated"], again["deleted"]) == (0, 0, 0)


def ai_session(root: Path) -> None:
    project = root / "-Users-x-repo"
    project.mkdir(parents=True)
    project.joinpath("s1.jsonl").write_text("\n".join(json.dumps(
        {"type": "user", "sessionId": "s1", "timestamp": at.isoformat(), "message": {"content": said}})
        for at, said in EVENING))


def test_an_ai_session_is_read_again_into_the_days_of_a_new_zone(db, tmp_path, monkeypatch):
    ai_session(tmp_path / "claude")
    connector = AIChatConnector(claude_root=str(tmp_path / "claude"), codex_root=str(tmp_path / "none"))
    run_sync(db, connector)
    assert days(db, "ai_chats") == [("claude_code/s1/2025-01-14", "UTC"), ("claude_code/s1/2025-01-15", "UTC")]
    monkeypatch.setattr(settings, "timezone", LA)
    assert run_sync(db, connector)["deleted"] == 1  # the session file is unchanged: the zone is what moved
    assert days(db, "ai_chats") == [("claude_code/s1/2025-01-14", LA)]
    body = db.execute(text("SELECT body_text FROM source_items WHERE source = 'ai_chats'")).scalar()
    assert body.splitlines() == ["[09:00] me: lunch plans?", "[15:30] me: the usual place", "[17:00] me: see you there"]
    assert run_sync(db, connector) == {"inserted": 0, "updated": 0, "unchanged": 0, "deleted": 0, "redactions": 0}


NARROW = chr(0x202F)  # the narrow no-break space Google Chat writes before AM and PM


def chat_export(path: Path, said: list[tuple[datetime, str]]) -> Path:
    messages = [{"creator": {"name": "Sam Lee", "email": "sam@example.com", "user_type": "Human"},
                 "created_date": f"{at:%A, %B} {at.day}, {at:%Y at} {at:%I:%M:%S}{NARROW}{at:%p} UTC", "text": body,
                 "topic_id": "t", "message_id": f"m{n}"} for n, (at, body) in enumerate(said)]
    return build_zip(path, {"Google Chat/Groups/DM abc/messages.json": {"messages": messages},
                            "Google Chat/Groups/DM abc/group_info.json": CHAT_GROUP})


def test_an_export_imported_again_replaces_the_days_of_another_zone_and_never_those_of_its_own(db, tmp_path,
                                                                                              monkeypatch):
    export = chat_export(tmp_path / "takeout-20250201T000000Z-001.zip", EVENING)
    takeout.run_import(db, [export])
    assert days(db, "takeout_chat") == [("chat/dm-abc/2025-01-14", "UTC"), ("chat/dm-abc/2025-01-15", "UTC")]
    monkeypatch.setattr(settings, "timezone", LA)
    assert takeout.run_import(db, [export])["deleted"] == 1
    assert days(db, "takeout_chat") == [("chat/dm-abc/2025-01-14", LA)]
    body = db.execute(text("SELECT body_text FROM source_items WHERE source = 'takeout_chat'")).scalar()
    assert body.splitlines()[0].startswith("[09:00] Sam Lee: lunch plans?")
    # An export that holds another part of the history, in the same zone, adds its day and deletes none.
    later = chat_export(tmp_path / "takeout-20250301T000000Z-001.zip", [(datetime(2025, 1, 20, 18, tzinfo=UTC), "again?")])
    assert takeout.run_import(db, [later])["deleted"] == 0
    assert days(db, "takeout_chat") == [("chat/dm-abc/2025-01-14", LA), ("chat/dm-abc/2025-01-20", LA)]


def test_gemini_sessions_are_your_days(tmp_path, los_angeles):
    from igneous.connectors.ai_exports import days_read, gemini_conversations

    prompts = [{"header": "Gemini Apps", "title": f"Prompted {said}", "time": at.isoformat().replace("+00:00", "Z")}
               for at, said in EVENING]
    convs = gemini_conversations(prompts)
    assert [meta["session_id"] for meta, _ in convs] == ["gemini-2025-01-14"]
    (read,) = days_read("gemini", convs)
    assert (read.scope, read.since, read.until, read.zone) == ("gemini", EVENING[0][0], EVENING[-1][0], LA)


# ---- date-only values ----

ALL_DAY = "\r\n".join([
    "BEGIN:VCALENDAR", "PRODID:-//Google Inc//Google Calendar 70.9054//EN", "VERSION:2.0",
    "X-WR-CALNAME:me@example.com", "X-WR-TIMEZONE:America/Los_Angeles",
    "BEGIN:VEVENT", "DTSTART;VALUE=DATE:20250602", "DTEND;VALUE=DATE:20250603", "DTSTAMP:20250801T000000Z",
    "UID:retreat@google.com", "ATTENDEE;PARTSTAT=ACCEPTED;CN=Me:mailto:me@example.com", "SUMMARY:Team retreat",
    "END:VEVENT", "END:VCALENDAR", ""]).encode()


def test_an_all_day_event_is_its_own_date_in_every_answer(db, tmp_path, los_angeles):
    export = build_zip(tmp_path / "takeout-20250801T000000Z-001.zip", {"Calendar/me@example.com.ics": ALL_DAY})
    takeout.run_import(db, [export])
    item = db.execute(text("SELECT id, occurred_at, raw_meta FROM source_items WHERE source = 'gcal'")).one()
    assert item.occurred_at == datetime(2025, 6, 2, tzinfo=UTC) and item.raw_meta["date_only"] is True
    pipeline.run(db, ["spine"])
    event = db.execute(text("SELECT id FROM nodes WHERE type = 'Event'")).scalar_one()
    client = TestClient(app)
    # In Los Angeles, UTC midnight is the evening before: every answer gives the event's own date instead.
    assert client.get(f"/graph/node/{event}").json()["source_item"]["occurred_at"] == "2025-06-02"
    assert client.get(f"/items/{item.id}").json()["occurred_at"] == "2025-06-02"
    assert [i["date"] for i in client.get(f"/graph/node/{event}/sources").json()["items"]] == ["2025-06-02"]
    # A timed record stays an instant.
    db.execute(text("UPDATE source_items SET raw_meta = raw_meta - 'date_only' WHERE id = :i"), {"i": item.id})
    assert client.get(f"/items/{item.id}").json()["occurred_at"].startswith("2025-06-0")


def test_a_linkedin_connection_day_is_date_only():
    from igneous.connectors.linkedin import day_dt

    assert day_dt("02 Jun 2025") == datetime(2025, 6, 2, tzinfo=UTC)


def test_a_date_a_document_states_keeps_its_precision():
    """A year, a month or a day, as a resume or LinkedIn states it: it covers every day it states, and reads as it was
    written, a year never as its January or December."""
    from igneous.connectors.linkedin import stated

    assert [stated(v) for v in ("2026", "May 2026", "05/2026", "09 Mar 2024", "", "Spring")] == [
        "2026", "2026-05", "2026-05", "2024-03-09", None, None]
    assert [when.stated(v) for v in ("2022", "2025-1", "2025-01-21", "present", "2025-13", "2025-02-30")] == [
        "2022", "2025-01", "2025-01-21", None, None, None]
    assert (when.stated_first("2022"), when.stated_last("2026")) == (date(2022, 1, 1), date(2026, 12, 31))
    assert (when.stated_first("2024-02"), when.stated_last("2024-02")) == (date(2024, 2, 1), date(2024, 2, 29))
    assert [when.stated_month(v) for v in ("2022", "2025-01", "2025-01-21", "2025-01-21T23:00:00-05:00", "Spring")] == [
        "2022", "Jan 2025", "Jan 2025", None, None]


def test_a_roles_dates_read_as_stated_in_every_zone(db, monkeypatch):
    """A role your LinkedIn gives as Jan 2025 to May 2026 reads so in New York, where the first of January at midnight
    UTC is still December 31; a degree it gives as years reads as years, and spans them whole."""
    from test_backbone import linkedin, me

    from igneous.graph import backbone, profile, summary

    monkeypatch.setattr(settings, "timezone", "America/New_York")
    mine = me(db)
    linkedin(db, positions=[("Acme Robotics", "Engineer", "2026-07", ""), ("Acme Robotics", "Intern", "2025-01", "2026-05")],
             education=[("State University", "Bachelor of Science - BS, Computer Science", "2022", "2026")])
    db.commit()
    profile.run(db, log=None)
    backbone.run(db, log=None)
    held = {h["title"]: (h["start"], h["end"]) for h in profile.history(db, mine)}
    assert held == {"Engineer": ("2026-07", None), "Intern": ("2025-01", "2026-05"),
                    "Bachelor of Science - BS, Computer Science": ("2022", "2026")}
    degree = db.execute(text("""SELECT valid_from, valid_to FROM edges e JOIN nodes o ON o.id = e.dst
                                WHERE e.src = :me AND o.name = 'State University'"""), {"me": mine}).one()
    assert (degree.valid_from.date(), degree.valid_to.date()) == (date(2022, 1, 1), date(2026, 12, 31))
    intern = db.execute(text("SELECT id FROM nodes WHERE type = 'Project' AND props->>'title' = 'Intern'")).scalar_one()
    assert summary.fallback(summary.gather(db, intern)).startswith(
        "Intern is your role at Acme Robotics, Jan 2025 to May 2026.")
    assert TestClient(app).get(f"/graph/entity/{intern}").json()["start"] == "2025-01"
