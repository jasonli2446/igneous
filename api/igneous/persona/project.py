"""The side project: Tidepool, open-source beach water-quality alerts for Lake Avalon, built with Rafael.

The idea comes from the ENVS 210 field day (October 2024); Mira and Rafael start it in February 2025 in a git
checkout in her documents folder. Priya introduces her to Hannah Brooks, who runs the city's beach sampling, in
September 2025; the city pilots Tidepool's alerts in the 2026 beach season. Its code host mails notifications for
issues and pull requests; most of the talk is in a direct chat with Rafael.
"""
from datetime import date, timedelta

from igneous.persona.cast import ME, at, days, p, term
from igneous.persona.life import Life, Task, TaskList, turns

FORGE = ("Forge", "notifications@code.example.org")
REMOTE = "https://code.example.org/mira-c/tidepool.git"
ROOT = "Projects/tidepool"


def d(y: int, m: int, day: int) -> date:
    return date(y, m, day)


def mail(life: Life) -> None:
    rafael, priya, hannah = p("rafael"), p("priya"), p("hannah")
    life.thread("Tidepool: want to build a beach alert app?", [
        (at(d(2025, 2, 8), "11:30"), ME, [rafael],
         "Hey Rafael,\n\nRemember the field-day idea? The city's beach buoys post readings every 30 minutes, but "
         "the advisory page lags a day. I want to build Tidepool: a small open-source app that polls the readings "
         "and texts swimmers when a beach crosses the E. coli threshold. Want to build it with me?\n\nMira"),
        (at(d(2025, 2, 8), "13:02"), rafael, [ME],
         "Absolutely. I'll take the data import if you take the alert rules. Repo tonight?"),
        (at(d(2025, 2, 8), "13:15"), ME, [rafael], "Repo tonight. code.example.org/mira-c/tidepool"),
    ], tag="tidepool.start")
    life.thread("Tidepool CSV importer", [
        (at(d(2025, 3, 21), "17:10"), ME, [rafael],
         "Rafael, the city also publishes the historical samples as one big CSV. Could you add an importer so we "
         "can backfill 2019-2024?"),
        (at(d(2025, 3, 21), "18:40"), rafael, [ME],
         "Sure. I'll finish the CSV importer this weekend, with a dry-run flag so we can check the counts first.",
         (), "tidepool.promise"),
        (at(d(2025, 3, 24), "09:05"), rafael, [ME],
         "Pushed the CSV importer last night: 5,812 historical samples backfilled, dry run matched the city's "
         "totals. PR #9 is merged.", (), "tidepool.confirmed"),
        (at(d(2025, 3, 24), "10:30"), ME, [rafael], "Amazing, thank you! Charts look so much better with history."),
    ])
    life.thread("Introduction: Hannah Brooks (Port Avalon Parks) and Mira Castellanos", [
        (at(d(2025, 9, 18), "11:00"), priya, [ME, hannah],
         "Hannah, Mira,\n\nHannah: Mira works with us part-time and built Tidepool, an open-source app that turns "
         "your beach sampling readings into alerts for swimmers. Mira: Hannah coordinates the city's beach water "
         "quality program and was asking about faster advisories at our last meeting.\n\nI think you should talk!"
         "\n\nPriya", (), "intro.hannah"),
    ], quote=False)
    life.thread("Tidepool and the city's sampling data", [
        (at(d(2025, 9, 22), "14:20"), ME, [hannah],
         "Hi Hannah,\n\nThanks to Priya for connecting us. Tidepool currently scrapes the public advisory page. "
         "Could we use the raw 2025 sampling data instead, so alerts go out as soon as a lab result is posted?\n\n"
         "Mira"),
        (at(d(2025, 9, 23), "09:15"), hannah, [ME],
         "Hi Mira,\n\nHappy to help. I'll send you the 2025 beach sampling export by the end of the month, and we "
         "can talk about a direct feed for next season.\n\nHannah Brooks\nBeach Water Quality Coordinator, City of "
         "Port Avalon", (), "hannah.promise"),
        (at(d(2025, 9, 30), "16:45"), hannah, [ME],
         "Hi Mira,\n\nAs promised, here's the 2025 beach sampling export (attached): 1,204 E. coli samples from six "
         "beaches, May 19 to September 5. Avalon North had the most exceedances (23).\n\nHannah", (),
         "hannah.data"),
        (at(d(2025, 9, 30), "18:02"), ME, [hannah], "Thank you, Hannah! I'll show you what Tidepool does with it at "
         "Civic Hack Night on November 6."),
    ])
    life.thread("Tidepool pilot for the 2026 beach season", [
        (at(d(2026, 4, 28), "10:10"), hannah, [ME, rafael],
         "Mira, Rafael,\n\nThe department approved a Tidepool pilot for the 2026 beach season: we'll post lab "
         "results to your feed the same afternoon and link Tidepool from the advisory page, May 18 to September 7."
         "\n\nHannah"),
        (at(d(2026, 4, 28), "11:00"), ME, [hannah, rafael], "Wonderful news! We'll have SMS alerts ready by May 15."),
        (at(d(2026, 9, 14), "15:00"), hannah, [ME, rafael],
         "Pilot results: Tidepool sent 312 alerts to 1,480 subscribers this season, on average 19 hours before the "
         "old advisory page updated. We'd like to keep it next year.\n\nHannah", (), "tidepool.pilot"),
        (at(d(2026, 9, 14), "17:30"), rafael, [hannah, ME], "That's incredible. Thank you for trusting us with it!"),
    ])
    hack = life.event("Port Avalon Civic Hack Night: Tidepool demo", at(d(2025, 11, 6), "18:30"), 150,
                      location="Port Avalon Public Library", attendees=(rafael, hannah), tag="tidepool.demo")
    _ = hack


def notifications(life: Life) -> None:
    """The code host's mail: issues and pull requests on Tidepool."""
    rng = life.rng("forge")
    titles = ["Add Avalon South beach", "Alert fires twice for the same sample", "Map tiles blank on Safari",
              "Use the city's lab feed instead of scraping", "Backfill historical samples from CSV",
              "Unsubscribe link in SMS", "Show the last sample's age on the map", "Dark mode",
              "Rate-limit alerts to one per beach per day", "Spanish translations", "Docs: how to run locally",
              "Bump Python to 3.12", "Flaky test in test_alerts.py", "Add Lake Avalon wind data"]
    when = d(2025, 2, 12)
    n = 1
    while when <= d(2026, 10, 15):
        if not (d(2025, 6, 1) <= when <= d(2025, 8, 20)):
            title = titles[(n - 1) % len(titles)]
            kind = rng.choice(["Issue", "Pull request"])
            who = rng.choice(["rafael-o", "mira-c", "hbrooks-pa", "a-contributor"])
            life.mail(at(when, f"{rng.randint(8, 23):02d}:{rng.randint(0, 59):02d}"), FORGE, [ME],
                      f"[mira-c/tidepool] {kind} #{n}: {title}",
                      f"{who} opened {kind.lower()} #{n} in mira-c/tidepool:\n\n{title}\n\nReply to this email or "
                      f"view it on Forge: https://code.example.org/mira-c/tidepool/{'issues' if kind == 'Issue' else 'pull'}"
                      f"/{n}\n\nYou are receiving this because you own the repository.")
            n += 1
        when += timedelta(days=rng.randint(4, 15))


# Tidepool's everyday work between its own days, as its history has it (docs/roadmap.md, CHANGELOG.md, the Forge
# issues; what a release shipped is said on its day): each piece taken up by one of them, its PR reviewed by the other
# and merged into Tidepool, and some found later to have a bug and fixed. (the piece, who builds it, not before,
# whether a bug turns up in it)
PIECES = [("the beach map", "me", d(2025, 2, 10), True), ("the signup form", "rafael", d(2025, 2, 10), False),
          ("email alerts", "me", d(2025, 2, 17), True), ("the map legend", "rafael", d(2025, 3, 1), False),
          ("the unsubscribe link", "rafael", d(2025, 3, 20), False), ("the share button", "rafael", d(2025, 4, 1), True),
          ("the sample age badge", "me", d(2025, 8, 21), False), ("the Python 3.12 bump", "me", d(2025, 9, 2), False),
          ("dark mode", "rafael", d(2025, 10, 25), True), ("the contributor guide", "rafael", d(2025, 12, 1), False),
          ("the subscriber export", "me", d(2026, 1, 20), False), ("the admin page", "rafael", d(2026, 2, 16), True),
          ("the wind overlay", "rafael", d(2026, 6, 1), True), ("the rain overlay", "me", d(2026, 8, 1), False)]
STEPS = ["start", "review", "merged", "bug", "fix"]
WAIT = {"review": 2, "merged": 1, "bug": 10, "fix": 1}  # days after the step before
BEACHES = ["Avalon North", "Avalon South", "Lighthouse Beach", "Pier Beach", "Mill Creek Beach", "East Shore"]
BEACH_SAYS = {"{} crossed the threshold": ["ugh", "😬", "again?"], "{} is clean today": ["🌊", "nice", "🙌"],
              "{} has a new sample in": ["🌊", "nice"], "{} sample is late": ["ugh", "again?"]}
LONG_WEEKENDS = [d(2025, 5, 26), d(2025, 9, 1), d(2026, 5, 25), d(2026, 9, 7)]


def _anytime(_day: date) -> bool:
    return True


def _in_term(day: date) -> bool:
    return term(day) is not None


RAFAEL_LIFE = {  # Rafael's line: Mira's answer, when
    "did you do the reading for tomorrow?": ("half of it", lambda day: _in_term(day) and day.weekday() in (6, 0, 1, 2)),
    "lunch at the union?": ("12:30", lambda day: _in_term(day) and day.weekday() < 5),
    "are you watching the game": ("no I'm debugging lol", _anytime),
    "my landlord finally fixed the shower": ("a miracle", _anytime),
    "I'm adopting a cat, help me name her": ("Pixel", _anytime),
    "my sister got into nursing school": ("tell her congrats!!", lambda day: day.month in (3, 4)),
    "new ramen place on Front St, friday?": ("yes", lambda day: day.weekday() < 4),
    "I lost my keys again": ("the hook by your door", _anytime),
    "what are you doing for the long weekend": ("sleeping", lambda day: any(
        timedelta(0) < weekend - day <= timedelta(days=6) for weekend in LONG_WEEKENDS)),
    "I started running, it's awful": ("it gets better", _anytime),
    "my parents are visiting, any restaurant ideas": ("the tapas place on Harbor St", _anytime),
    "bought a used bike, it's orange": ("very you", _anytime),
    "the hackathon wants judges, want to do it with me?": ("yes, free pizza",
                                                           lambda day: d(2026, 1, 12) <= day <= d(2026, 2, 6)),
    "are we climbing this week": ("tuesday", lambda day: day.weekday() in (5, 6, 0)),
    "my neighbor's cat walked in again": ("keep her", _anytime),
    "I finally beat that game": ("the boss with the boat?", _anytime),
    "can I borrow your rice cooker": ("it's yours", _anytime),
    "the library is closing early today": ("noted", _in_term),
    "I need a haircut so bad": ("same", _anytime),
    "my roommate is learning trumpet": ("I'm so sorry", _anytime),
}
TIDEPOOL_EVERY = {"beach": 6, "friends": 5}


def chat(life: Life) -> None:
    """Mira and Rafael's direct messages: Tidepool on its days (the poller, the alert rules, each release, the first
    alert, the city's data, the hack night, the pilot, the SMS launch, the season's results), its everyday work
    between them, and two friends' small talk, never the same twice."""
    rafael = p("rafael")
    life.space("dm-rafael", "", [ME, rafael])
    rng, talk = life.rng("dm-rafael"), life.talk("dm-rafael")
    dated = {
        d(2025, 2, 9): ("14:20", [(rafael, "pushed the poller, it checks the feed every 10 min"),
                                  (ME, "nice, alert rules next")]),
        d(2025, 2, 16): ("20:10", [(ME, "alert rules are in, 235 per 100 mL like the EPA"), (rafael, "👍")]),
        d(2025, 3, 23): ("22:15", [(rafael, "importer dry run matches the city's totals"), (ME, "!!!")]),
        d(2025, 4, 26): ("15:05", [(ME, "tagged v0.1, it's real"), (rafael, "🎉🎉")]),
        d(2025, 5, 28): ("12:40", [(ME, "Tidepool sent its first real alert today!! Avalon North"),
                                   (rafael, "🌊🚨")]),
        d(2025, 9, 23): ("10:05", [(ME, "Hannah wants a direct feed for Tidepool next season"),
                                   (rafael, "that's huge")]),
        d(2025, 9, 30): ("18:20", [(ME, "the city sent their 2025 sampling export"),
                                   (rafael, "1,204 samples, loading them tonight")]),
        d(2025, 10, 9): ("09:00", [(ME, "happy birthday!!"), (rafael, "thank you 🎂")]),
        d(2025, 10, 20): ("22:20", [(rafael, "v0.2 is out: the lab feed and the backfill"), (ME, "🚀")]),
        d(2025, 11, 6): ("21:40", [(rafael, "the demo went great, people kept signing up"),
                                   (ME, "best hack night")]),
        d(2025, 11, 20): ("19:15", [(rafael, "Tidepool has 300 subscribers"), (ME, "what!! from the hack night?"),
                                    (rafael, "yes")]),
        d(2026, 2, 12): ("18:45", [(ME, "how was your interview?"),
                                   (rafael, "good I think! second round next week")]),
        d(2026, 3, 6): ("13:30", [(rafael, "Cobalt Health made me an offer!!"), (ME, "RAFAEL!!!")]),
        d(2026, 4, 28): ("11:20", [(rafael, "a real pilot!!"), (ME, "SMS by May 15, no pressure")]),
        d(2026, 5, 5): ("20:30", [(rafael, "should Tidepool text at night?"), (ME, "no, queue them for 7am"),
                                  (rafael, "ok")]),
        d(2026, 5, 12): ("21:10", [(rafael, "Spanish translations are in, my mom checked every one"),
                                   (ME, "gracias, señora Ortiz")]),
        d(2026, 5, 14): ("22:05", [(ME, "Tidepool v0.3 SMS is live"), (rafael, "tested on my phone, works")]),
        d(2026, 9, 14): ("17:45", [(ME, "312 alerts this season!!"), (rafael, "and 19 hours ahead of the old page")]),
        d(2026, 10, 9): ("08:30", [(ME, "happy birthday Rafael!! drinks tonight?"), (rafael, "yes!!")]),
    }
    for day, (hhmm, lines) in dated.items():
        life.chat("dm-rafael", at(day, hhmm), lines)
    done: dict[str, tuple[int, date]] = {}  # piece -> (steps done, the day of the last)
    after: dict = {}

    def work(day):  # the next step of the earliest piece that can take one; two pieces at most under way
        under_way = sum(1 for n, _ in done.values() if 0 < n < 3)
        steps = []
        for piece, builder, first, buggy in PIECES:
            n, last = done.get(piece, (0, first))
            if n == 0 and day >= first and under_way < 2:
                steps.append((piece, builder, n))
            elif 0 < n < (5 if buggy else 3) and (day - last).days >= WAIT[STEPS[n]]:
                steps.append((piece, builder, n))
        if not steps:
            return None
        piece, builder, n = steps[0]  # the earliest piece first, as a release needs them
        me, them = (ME, rafael) if builder == "me" else (rafael, ME)
        after["work"] = (piece, (n + 1, day))
        return {"start": [(me, f"starting on {piece}"), (them, talk.rng.choice(["👍", "nice", "🙏"]))],
                "review": [(me, f"PR for {piece} is up"), (them, talk.rng.choice(["looking", "👀", "on it"]))],
                "merged": [(them, f"merged {piece} into Tidepool"), (me, talk.rng.choice(["🚀", "🙏", "finally"]))],
                "bug": [(them, f"found a bug in {piece}"), (me, talk.rng.choice(["ugh, looking", "on it", "👀"]))],
                "fix": [(me, f"pushed a fix for {piece}"), (them, talk.rng.choice(["thanks!", "🙏", "works now"]))],
                }[STEPS[n]]

    def beach(day):
        news = {say.format(b): replies for b in BEACHES for say, replies in BEACH_SAYS.items()}
        said = talk.pick(news) if 5 <= day.month <= 9 else None
        return said and turns(*talk.rng.sample([ME, rafael], 2), [said, talk.rng.choice(news[said])])

    def friends(day):
        said = talk.pick([line for line, (_answer, when) in RAFAEL_LIFE.items() if when(day)])
        return said and turns(rafael, ME, [said, RAFAEL_LIFE[said][0]])

    active = [day for day in days(d(2025, 2, 9), d(2026, 10, 25))
              if not (d(2025, 6, 1) <= day <= d(2025, 8, 20)) and rng.random() < 0.3]
    for day in active:
        if day not in dated:
            lines = talk.one(day, [work, work, beach, friends], TIDEPOOL_EVERY)
            if talk.chosen == "work":
                piece, state = after["work"]
                done[piece] = state
            if lines:
                life.chat("dm-rafael", at(day, f"{rng.randint(12, 21):02d}:{rng.randint(0, 59):02d}"), lines)


def ai(life: Life) -> None:
    sessions = [
        (d(2025, 2, 9), "Polling a CSV feed for alerts", "I'm building Tidepool, a small Python app that polls a "
         "city's beach water-quality feed every 10 minutes and alerts subscribers when E. coli crosses 235 "
         "CFU/100 mL. How should I structure the polling so I never alert twice for one sample?",
         "Key each reading by (beach, sample time) and store the last one you processed per beach. On each poll, "
         "fetch, keep only readings newer than that, evaluate the threshold, enqueue alerts, then advance the "
         "watermark in the same transaction. Re-running a poll then changes nothing."),
        (d(2025, 2, 16), "Leaflet map of beaches", "For Tidepool, what's the simplest way to show six beaches on a "
         "map with a colored marker for each one's latest reading?",
         "Leaflet with OpenStreetMap tiles: one circleMarker per beach, colored green, amber or red by the latest "
         "reading, with a popup showing the value and the sample's age. Serve the readings as GeoJSON from one "
         "endpoint."),
        (d(2025, 4, 20), "Announcing an open-source project", "Write a short announcement for Tidepool v0.1, an "
         "open-source app that alerts swimmers when a Lake Avalon beach has high E. coli.",
         "Tidepool v0.1 is out: free text alerts when a Lake Avalon beach crosses the E. coli threshold, usually "
         "the same day the sample comes back instead of the next morning. It's open source (MIT), and the map "
         "shows every beach's latest reading and how old it is."),
        (d(2025, 10, 12), "Designing a data feed contract", "The city will give Tidepool a direct feed of lab "
         "results. What should the data contract cover?",
         "Fields and units (beach id, sample time, result, method), when results are posted and corrected, how "
         "a correction is marked, an id per sample, the feed's uptime expectations, and who to call when it "
         "breaks."),
        (d(2026, 5, 10), "SMS alerts on a budget", "Tidepool needs to text about 1,500 subscribers during a beach "
         "season. How do I keep SMS costs and spam complaints down?",
         "Send one alert per beach per day at most, only to people subscribed to that beach, never at night, "
         "with STOP handling and a short link instead of long text. Budget roughly a cent per message plus the "
         "number's monthly fee."),
    ]
    rng = life.rng("tidepool-ai")
    for day, title, q, a in sessions:
        t = at(day, f"{rng.randint(19, 23):02d}:{rng.randint(0, 59):02d}")
        life.ask(title, [(t, q), (t + timedelta(seconds=30), a)], tag="tidepool.ai" if day == d(2025, 2, 9) else None)


def repository(life: Life) -> None:
    """The git checkout: its code, docs and history, and a .git folder with the remote the files connector reads."""
    doc = life.doc
    doc(f"{ROOT}/.git/config", at(d(2025, 2, 8), "21:05"),
        "[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n\tbare = false\n\tlogallrefupdates = true\n"
        f'[remote "origin"]\n\turl = {REMOTE}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n'
        '[branch "main"]\n\tremote = origin\n\tmerge = refs/heads/main\n')
    doc(f"{ROOT}/.git/HEAD", at(d(2025, 2, 8), "21:05"), "ref: refs/heads/main\n")
    doc(f"{ROOT}/README.md", at(d(2025, 10, 20), "22:10"),
        "# Tidepool\n\nFree alerts when a Lake Avalon beach has high E. coli, usually the same day the sample comes "
        "back.\n\nTidepool polls the City of Port Avalon's beach sampling feed, keeps every beach's latest reading, "
        "and texts subscribers when a reading crosses 235 CFU/100 mL. A map shows each beach and how old its last "
        "sample is.\n\nBuilt by Mira Castellanos and Rafael Ortiz. MIT licensed.\n\n## Run it\n\n```\npip install "
        "-e .\ntidepool poll --once\n```\n", tag="doc.tidepool-readme")
    doc(f"{ROOT}/pyproject.toml", at(d(2025, 10, 20), "22:12"),
        '[project]\nname = "tidepool"\nversion = "0.2.0"\nrequires-python = ">=3.12"\ndependencies = ["httpx", '
        '"pydantic"]\n\n[project.scripts]\ntidepool = "tidepool.cli:main"\n')
    doc(f"{ROOT}/tidepool/__init__.py", at(d(2025, 2, 9), "23:40"), '"""Tidepool: beach water-quality alerts."""\n'
        '__version__ = "0.2.0"\n')
    doc(f"{ROOT}/tidepool/feeds.py", at(d(2025, 10, 18), "20:30"),
        '"""Readings from the city\'s lab feed (and, before October 2025, the advisory page)."""\nfrom dataclasses '
        "import dataclass\nfrom datetime import datetime\n\nTHRESHOLD = 235  # E. coli, CFU per 100 mL\n\n\n"
        "@dataclass(frozen=True)\nclass Reading:\n    beach: str\n    sampled_at: datetime\n    ecoli: float\n\n"
        "    @property\n    def unsafe(self) -> bool:\n        return self.ecoli >= THRESHOLD\n")
    doc(f"{ROOT}/tidepool/alerts.py", at(d(2025, 4, 18), "23:15"),
        '"""Alert rules: at most one alert per beach per day, never at night (queued for 7am)."""\nfrom datetime '
        "import time\n\nQUIET = (time(21, 0), time(7, 0))\n\n\ndef due(reading, last_alert_day):\n"
        "    return reading.unsafe and reading.sampled_at.date() != last_alert_day\n")
    doc(f"{ROOT}/tests/test_alerts.py", at(d(2025, 4, 18), "23:20"),
        "from datetime import date, datetime\n\nfrom tidepool.alerts import due\nfrom tidepool.feeds import Reading\n"
        "\n\ndef test_one_alert_per_beach_per_day():\n    r = Reading('avalon-north', datetime(2025, 7, 1, 9), 410)\n"
        "    assert due(r, None) and not due(r, date(2025, 7, 1))\n")
    doc(f"{ROOT}/docs/2025-02-11-design.md", at(d(2025, 2, 11), "22:00"),
        "# Tidepool design (Feb 2025)\n\nPoll the advisory page every 10 minutes; one watermark per beach; alerts "
        "go through a queue so a crash never sends twice. Later: the city's raw lab feed.\n")
    doc(f"{ROOT}/docs/roadmap.md", at(d(2026, 1, 25), "16:00"),
        "# Tidepool roadmap\n\n- [x] v0.1: polling, map, email alerts (April 2025)\n- [x] v0.2: city lab feed, "
        "historical backfill (October 2025)\n- [ ] v0.3: SMS alerts, Spanish (for the 2026 pilot)\n- [ ] wind "
        "and rain overlays\n")
    doc(f"{ROOT}/docs/city-pilot-2026.md", at(d(2026, 9, 15), "10:30"),
        "# City pilot, 2026 beach season\n\nMay 18 - September 7. 312 alerts to 1,480 subscribers, on average 19 "
        "hours before the advisory page. The city wants to keep it in 2027.\n", tag="doc.tidepool-pilot")
    doc(f"{ROOT}/CHANGELOG.md", at(d(2026, 5, 14), "21:00"),
        "# Changelog\n\n## 0.3.0 (2026-05-14)\nSMS alerts, Spanish translations, quiet hours.\n\n## 0.2.0 "
        "(2025-10-20)\nThe city's lab feed; historical backfill from CSV.\n\n## 0.1.0 (2025-04-26)\nFirst release: "
        "polling, map, email alerts.\n")
    life.task_lists.append(TaskList("Tidepool", [
        Task("Set up repo and CI", at(d(2025, 2, 8), "13:20"), d(2025, 2, 10), at(d(2025, 2, 9), "23:45")),
        Task("Alert rules + tests", at(d(2025, 2, 12), "10:00"), d(2025, 4, 18), at(d(2025, 4, 18), "23:30")),
        Task("Release v0.1", at(d(2025, 4, 19), "11:00"), d(2025, 4, 26), at(d(2025, 4, 26), "15:00")),
        Task("Switch to the city's lab feed", at(d(2025, 10, 1), "09:00"), d(2025, 10, 20),
             at(d(2025, 10, 20), "22:15")),
        Task("Demo at Civic Hack Night", at(d(2025, 10, 1), "09:05"), d(2025, 11, 6), at(d(2025, 11, 6), "21:00")),
        Task("SMS alerts for the pilot", at(d(2026, 4, 28), "11:10"), d(2026, 5, 15), at(d(2026, 5, 14), "21:05")),
    ], tag="tasks.tidepool"))
    rng = life.rng("tidepool-search")
    for day, query in [(d(2025, 2, 9), "leaflet circlemarker color by value"),
                       (d(2025, 4, 17), "epa beach action value e coli 235"),
                       (d(2026, 5, 9), "sms api stop keyword compliance")]:
        life.search(at(day, f"{rng.randint(10, 23):02d}:{rng.randint(0, 59):02d}"), "Search",
                    f"Searched for {query}", "https://www.google.com/search?q=" + query.replace(" ", "+"))


def write(life: Life) -> None:
    mail(life)
    notifications(life)
    chat(life)
    ai(life)
    repository(life)
