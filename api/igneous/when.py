"""When things happened, counted as you count days: in your zone (IGNEOUS_TIMEZONE, else this computer's).

A record that happened at an instant (a message, a chat turn, a page visit, a place visit) is stored as that instant,
and grouped and shown by the day and the time of day it was in your zone: a conversation from 5 pm to 1 am is one
evening, and "[17:05]" is five past five where you are. Sources that keep one record per conversation per day key it
by that day, and record the zone they keyed it in (`raw_meta.zone`; an item with none was keyed in UTC).

A date-only value (an all-day event, the day a LinkedIn connection was made) is stored as UTC midnight of its date
and marked `raw_meta.date_only`: it is that date in every zone, never the evening before.

A date a document states (a role on your resume or LinkedIn) is kept at the precision it was written, as ISO 8601: a
year ("2022"), a month ("2025-01") or a day ("2025-01-21") (`stated`). It is that span of days in every zone, and is
shown as precisely as it was written: a year is the year, never its January or its December.
"""
import os
import re
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from igneous.config import settings

# The names of UTC itself, which key the same days as UTC does.
_UTC = frozenset({"UTC", "Etc/UTC", "UCT", "Etc/UCT", "Universal", "Etc/Universal", "Zulu", "Etc/Zulu"})


def valid(zone: str) -> bool:
    """Whether `zone` is an IANA zone name this machine knows (America/Los_Angeles, Europe/Lisbon, UTC)."""
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


@cache
def _machine() -> str:
    """This computer's zone: TZ when it names one, else the zone /etc/localtime links to, else UTC."""
    tz = os.environ.get("TZ", "").removeprefix(":")
    if tz and valid(tz):
        return tz
    target = os.path.realpath("/etc/localtime")
    if "zoneinfo/" in target:
        found = target.split("zoneinfo/", 1)[1]
        if valid(found):
            return found
    return "UTC"


def name() -> str:
    """Your zone's name, as day items record it: UTC under any of its names."""
    zone = settings.timezone or _machine()
    return "UTC" if zone in _UTC else zone


def zone() -> ZoneInfo:
    return ZoneInfo(name())


def local(at: datetime) -> datetime:
    """`at` in your zone. A naive datetime is taken as UTC."""
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(zone())


def day(at: datetime) -> str:
    """The day `at` falls on in your zone: '2025-06-02'."""
    return local(at).date().isoformat()


def clock(at: datetime) -> str:
    """The time of day `at` shows in your zone: '17:05'."""
    return f"{local(at):%H:%M}"


def day_start(d: str | date, zone_name: str | None = None) -> datetime:
    """The instant a day starts in a zone (yours unless named), in UTC."""
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return datetime.combine(d, time(), ZoneInfo(zone_name or name())).astimezone(UTC)


def day_span(d: str | date, zone_name: str | None = None) -> tuple[datetime, datetime]:
    """The instants a day spans in a zone (yours unless named): from its midnight to the next day's, each in UTC. A
    day with a daylight-saving change is 23 or 25 hours long."""
    d = date.fromisoformat(d) if isinstance(d, str) else d
    return day_start(d, zone_name), day_start(d + timedelta(days=1), zone_name)


def answered(at: datetime | None, date_only: bool = False) -> datetime | str | None:
    """A record's date as an answer carries it: a date-only value as its date ('2025-06-02'), which reads the same in
    every zone; any other as the instant, which the reader shows in its own zone."""
    if at is None:
        return None
    return at.astimezone(UTC).date().isoformat() if date_only else at


def record_day(at: datetime | None, date_only: bool = False) -> str | None:
    """The day a record happened, as a model or an agent reads it: a date-only value's own date, any other the day it
    was in your zone."""
    if at is None:
        return None
    return at.astimezone(UTC).date().isoformat() if date_only else day(at)


def date_only_sql(alias: str) -> str:
    """SQL: the source item `alias` holds a date-only value (raw_meta.date_only)."""
    return f"COALESCE(({alias}.raw_meta->>'date_only')::boolean, false)"


# A date as a document states it: a year, then a month, then a day, each optional after the year.
_STATED = re.compile(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?")


def stated(value: str | None) -> str | None:
    """The date `value` starts with, at the precision it states ('2022', '2025-01' or '2025-01-21'); None when it
    states none ('present', '', a 13th month)."""
    m = _STATED.match((value or "").strip())
    if not m:
        return None
    year, month, day_ = m.groups()
    try:
        if day_:
            return date(int(year), int(month), int(day_)).isoformat()
        if month:
            return f"{year}-{int(month):02d}" if 1 <= int(month) <= 12 else None
    except ValueError:
        return None
    return year


def stated_first(value: str | None) -> date | None:
    """The first day a stated date covers: a year's January 1, a month's first day, a day itself."""
    v = stated(value)
    if v is None:
        return None
    return date.fromisoformat({4: f"{v}-01-01", 7: f"{v}-01"}.get(len(v), v))


def stated_last(value: str | None) -> date | None:
    """The last day a stated date covers: a year's December 31, a month's last day, a day itself."""
    v = stated(value)
    if v is None:
        return None
    if len(v) == 4:
        return date(int(v), 12, 31)
    if len(v) == 7:
        first = date.fromisoformat(f"{v}-01")
        return (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return date.fromisoformat(v)


def stated_month(value: str | None) -> str | None:
    """A stated date as a span of months shows it: its month ('Jan 2025', a day's included), or its year when that is
    all it states ('2022'); None for anything but a date with no time (an instant shows in your zone)."""
    if not _STATED.fullmatch((value or "").strip()) or (v := stated(value)) is None:
        return None
    return v if len(v) == 4 else stated_first(v).strftime("%b %Y")
