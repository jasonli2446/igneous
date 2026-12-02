"""Calendar feeds: a calendar's private iCal link, read on every sync, read-only. Canvas's Calendar Feed is one (every
assignment, due date and course event, with no API token); so is a school timetable, or an Outlook or Apple calendar
you publish.

A feed is the calendar as it is now. Its events are stored as Google Calendar's are (connectors/ical.py `feed`): source
`gcal`, keyed `feed/<feed name>/<UID>` (each occurrence of a repeating event `<...>_<its original start>`), up to a
year ahead (an assignment due next month is a record now), each naming the feed (`product`: "Calendar feed", `feed`)
and keeping the event's own link (`url`: Canvas's link to the assignment). In the graph a feed's event is an Event like
any other, and a course code in its title ("Homework 3 [CSDS 395]") names the class it belongs to (graph/threads.py
name seeds). An event the feed no longer lists stays as it was last read: feeds drop past events.

The link is the key to the calendar (anyone with it reads it), so it is stored encrypted (connectors/secrets.py,
provider `calendar_feed`, under the feed's name) and never shown or logged. A sync is one GET, which answers 304 when
the feed is unchanged since the last one (its ETag in the cursor).
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from igneous.connectors import ical
from igneous.connectors.base import Checkpoint, SourceItem

PROVIDER = "calendar_feed"
AHEAD = timedelta(days=365)  # how far ahead a repeating event's occurrences are read
MAX_BYTES = 20 * 2**20
NAME = re.compile(r"^[\w][\w .'&()-]{0,59}$")  # what a feed may be called: its records are keyed by it


class FeedError(RuntimeError):
    """A feed that can't be read; the message says what to do about it."""


def link(url: str) -> str:
    """The https link a feed is read from: webcal:// links (what Canvas and Apple hand out) read as https. Raises
    FeedError for anything that isn't a web link."""
    url = url.strip()
    if url.lower().startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        raise FeedError("That isn't a calendar feed link: paste the https:// or webcal:// address the calendar gives.")
    return url


def feed_name(name: str) -> str:
    """A feed's name as its records are keyed by it. Raises FeedError for an empty one, or one with a slash."""
    name = " ".join(name.split())
    if not NAME.match(name):
        raise FeedError("Name the feed in a few words (letters, digits, spaces), such as Canvas.")
    return name


class FeedClient:
    """GET only: a feed is never written to."""

    def __init__(self, opener=urlopen):
        self.opener = opener

    def get(self, url: str, etag: str | None = None) -> tuple[bytes | None, str | None]:
        """(the feed, its ETag), or (None, etag) when it is unchanged since `etag`."""
        headers = {"Accept": "text/calendar, */*;q=0.5", "User-Agent": "igneous-readonly"}
        if etag:
            headers["If-None-Match"] = etag
        try:
            with self.opener(Request(url, headers=headers, method="GET"), timeout=30) as response:
                data = response.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise FeedError(f"The feed is larger than {MAX_BYTES // 2**20} MB, more than a calendar holds.")
                return data, response.headers.get("ETag")
        except HTTPError as e:
            try:
                if e.code == 304:
                    return None, etag
                if e.code in (401, 403, 404, 410):
                    raise FeedError("The feed link no longer works (the calendar answered "
                                    f"{e.code}): copy the link again and save it under the same name.") from e
                raise FeedError(f"The calendar answered {e.code}; sync again later.") from e
            finally:
                e.close()  # an error response holds its connection until it is closed
        except URLError as e:
            raise FeedError(f"Couldn't reach the calendar ({e.reason}); sync again later.") from e


class CalendarFeedConnector:
    name = PROVIDER

    def __init__(self, url: str, feed: str, client: FeedClient | None = None, now=lambda: datetime.now(UTC)):
        self.url, self.feed, self.client, self.now = url, feed, client or FeedClient(), now

    def sync(self, cursor: dict) -> Iterator[SourceItem | Checkpoint]:
        data, etag = self.client.get(self.url, cursor.get("etag"))
        if data is None:
            return
        cal = ical.read(data, self.feed)
        if cal is None:
            raise FeedError("The link didn't return a calendar: check that it is the calendar's feed (iCal) link.")
        yield from ical.feed(cal, self.feed, self.now() + AHEAD)
        yield Checkpoint({"etag": etag} if etag else {})
