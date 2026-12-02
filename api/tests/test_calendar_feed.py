"""Calendar feeds (#131): a calendar's iCal link, saved encrypted under a name, read on every sync as Google Calendar
records keyed by the feed (Canvas's assignments and course events, with no API token), shown on the Sources page,
and a course code in an event's title seeding its class. Synthetic data only."""
import io
from datetime import UTC, datetime
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from typer.testing import CliRunner

from igneous import sources
from igneous.cli import app as cli
from igneous.connectors import calendar_feed, secrets
from igneous.connectors.base import run_sync
from igneous.connectors.calendar_feed import CalendarFeedConnector, FeedClient, FeedError
from igneous.items import open_target
from igneous.main import app

NOW = datetime(2025, 9, 1, tzinfo=UTC)
LINK = "https://canvas.example.edu/feeds/calendars/user_" + "s" * 40 + ".ics"
# As Canvas writes its feed: an assignment due at a time, one due on a day, and a weekly class meeting, each with its
# link back to Canvas.
CANVAS = ("\r\n".join([
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Instructure//Canvas//EN", "X-WR-CALNAME:Mira Castellanos Calendar",
    "BEGIN:VEVENT", "UID:event-assignment-901", "DTSTAMP:20250901T120000Z", "DTSTART:20250912T035900Z",
    "DTEND:20250912T035900Z", "SUMMARY:Homework 3 [CSDS 395]", "DESCRIPTION:Submit the design review.",
    "URL;VALUE=URI:https://canvas.example.edu/courses/12/assignments/901", "END:VEVENT",
    "BEGIN:VEVENT", "UID:event-assignment-902", "DTSTAMP:20250901T120000Z", "DTSTART;VALUE=DATE:20250920",
    "DTEND;VALUE=DATE:20250921", "SUMMARY:Reading quiz [CSDS 395]",
    "URL;VALUE=URI:https://canvas.example.edu/courses/12/assignments/902", "END:VEVENT",
    "BEGIN:VEVENT", "UID:event-calendar-event-77", "DTSTAMP:20250901T120000Z", "DTSTART:20250903T140000Z",
    "DTEND:20250903T151500Z", "RRULE:FREQ=WEEKLY;COUNT=3", "SUMMARY:CSDS 395 Lecture", "LOCATION:Olin 314",
    "END:VEVENT",
    "END:VCALENDAR"]) + "\r\n").encode()


class Response(io.BytesIO):
    """A feed as urlopen returns it, with its ETag."""

    def __init__(self, data: bytes):
        super().__init__(data)
        self.headers = {"ETag": '"v1"'}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def opener(*answers):
    """A urlopen that answers each GET in turn: a feed (bytes), or an HTTP status (an int)."""
    asked = []

    def open_(request, timeout):
        asked.append({"url": request.full_url, "method": request.get_method(),
                      "etag": request.get_header("If-none-match")})
        answer = answers[len(asked) - 1]
        if isinstance(answer, int):
            raise HTTPError(request.full_url, answer, "status", {}, io.BytesIO(b""))
        return Response(answer)
    open_.asked = asked
    return open_


def connector(*answers) -> CalendarFeedConnector:
    return CalendarFeedConnector(LINK, "Canvas", FeedClient(opener(*answers)), now=lambda: NOW)


def test_a_feed_is_read_as_calendar_records_keyed_by_the_feed():
    items = [i for i in connector(CANVAS).sync({}) if hasattr(i, "external_id")]
    assert [(i.external_id, i.title, i.occurred_at) for i in items] == [
        ("feed/Canvas/event-calendar-event-77_20250903T140000Z", "CSDS 395 Lecture", datetime(2025, 9, 3, 14, tzinfo=UTC)),
        ("feed/Canvas/event-calendar-event-77_20250910T140000Z", "CSDS 395 Lecture", datetime(2025, 9, 10, 14, tzinfo=UTC)),
        ("feed/Canvas/event-assignment-901", "Homework 3 [CSDS 395]", datetime(2025, 9, 12, 3, 59, tzinfo=UTC)),
        ("feed/Canvas/event-calendar-event-77_20250917T140000Z", "CSDS 395 Lecture", datetime(2025, 9, 17, 14, tzinfo=UTC)),
        ("feed/Canvas/event-assignment-902", "Reading quiz [CSDS 395]", datetime(2025, 9, 20, tzinfo=UTC))]
    homework = items[2]
    assert homework.source == "gcal" and homework.body_text == "Submit the design review."
    assert {k: homework.raw_meta[k] for k in ("product", "feed", "url", "event_key", "series_key")} == {
        "product": "Calendar feed", "feed": "Canvas", "url": "https://canvas.example.edu/courses/12/assignments/901",
        "event_key": "gcal:event-assignment-901", "series_key": "feed/Canvas/event-assignment-901"}
    assert items[4].raw_meta["date_only"] is True and items[0].raw_meta["recurring"] is True
    assert open_target("gcal", homework.external_id, homework.raw_meta) == {
        "open_url": "https://canvas.example.edu/courses/12/assignments/901", "open_label": "Open in Canvas",
        "local_path": None}


def test_a_sync_reads_the_feed_again_unless_it_is_unchanged(db):
    feed = connector(CANVAS, 304)
    first = run_sync(db, feed, account="Canvas")
    assert first["inserted"] == 5
    assert run_sync(db, feed, account="Canvas")["inserted"] == 0
    asked = feed.client.opener.asked
    assert [(a["method"], a["etag"]) for a in asked] == [("GET", None), ("GET", '"v1"')]  # never anything but GET


@pytest.mark.parametrize(("answer", "words"), [
    (404, "no longer works"), (500, "answered 500"), (b"<html>Sign in</html>", "didn't return a calendar")])
def test_a_feed_that_cant_be_read_says_what_to_do(answer, words):
    with pytest.raises(FeedError, match=words):
        list(connector(answer).sync({}))


def test_a_link_and_a_name_are_checked_before_anything_is_saved():
    assert calendar_feed.link(" webcal://p.example.com/x.ics ") == "https://p.example.com/x.ics"
    for bad in ("http://p.example.com/x.ics", "ftp://x", "not a link", "javascript:alert(1)"):
        with pytest.raises(FeedError):
            calendar_feed.link(bad)
    assert calendar_feed.feed_name("  Canvas   fall ") == "Canvas fall"
    for bad in ("", "a/b", "x" * 61):
        with pytest.raises(FeedError):
            calendar_feed.feed_name(bad)


def test_the_sources_page_saves_a_feed_counts_its_events_and_forgets_it(db, monkeypatch):
    client = TestClient(app)
    row = next(r for r in client.get("/sources").json()["sources"] if r["id"] == "calendar_feed")
    assert (row["status"], row["can_sync"], row["message"]) == ("not_set_up", False,
                                                                "Paste a calendar's feed link to connect.")
    assert row["model"]["id"] == "gcal"
    assert client.post("/sources/calendar_feed/feeds", json={"name": "Canvas", "url": "ftp://x"}).status_code == 422
    saved = client.post("/sources/calendar_feed/feeds", json={"name": "Canvas", "url": LINK.replace("https", "webcal")})
    assert saved.json() == {"stored": True, "account": "Canvas"}
    assert secrets.load(db, "calendar_feed", "Canvas")[1] == LINK and LINK not in saved.text
    monkeypatch.setattr(calendar_feed, "FeedClient", lambda: FeedClient(opener(CANVAS)))
    [(name, make)] = sources.BY_ID["calendar_feed"]["build"](db, None, sources.SyncOptions())
    run_sync(db, make(), account=name)
    google = next(r for r in sources.describe(db) if r["id"] == "gcal")
    feeds = next(r for r in sources.describe(db) if r["id"] == "calendar_feed")
    assert (feeds["items"], feeds["status"], feeds["can_sync"]) == (5, "ready", True)
    assert [a["account"] for a in feeds["accounts"]] == ["Canvas"] and google["items"] == 0
    assert client.delete("/sources/calendar_feed/accounts/Canvas").json() == {"removed": "Canvas"}
    assert client.delete("/sources/calendar_feed/accounts/Canvas").status_code == 404
    assert db.execute(text("SELECT count(*) FROM source_items")).scalar() == 5  # what it synced stays


def test_igneous_connect_calendar_feed_reads_the_link_from_stdin(db):
    result = CliRunner().invoke(cli, ["connect", "calendar-feed", "Canvas"], input=LINK + "\n")
    assert result.exit_code == 0 and "saved the calendar feed Canvas" in result.output
    assert secrets.load(db, "calendar_feed", "Canvas")[1] == LINK
    assert CliRunner().invoke(cli, ["connect", "calendar-feed"], input=LINK).exit_code == 2  # no name
    assert CliRunner().invoke(cli, ["connect", "calendar-feed", "Canvas"], input="ftp://x").exit_code == 2
    assert CliRunner().invoke(cli, ["disconnect", "calendar-feed", "Canvas"]).exit_code == 0
    assert secrets.accounts(db, "calendar_feed") == []


def test_a_course_code_in_a_feeds_event_seeds_its_class(db):
    from igneous.graph import threads

    run_sync(db, connector(CANVAS), account="Canvas")
    db.commit()
    assert {"how": "course", "name": "CSDS 395", "term": "CSDS 395"} in threads.name_seeds(db)
