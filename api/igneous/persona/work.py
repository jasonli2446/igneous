"""The job: Northwind Robotics, a small Port Avalon company whose Heron boats sample lake water on their own.

Ruth Adeyemi introduces Mira to Owen Brandt in November 2024; she starts part-time in January 2025 (Tuesdays and
Thursdays at the office), works full-time through summer 2025, when the Heron field trials run on Lake Avalon, goes
back to part-time in the fall, accepts a full-time offer in March 2026 and starts it in July. Colleagues write to
her school address and talk in the team's chat space, where she is an external member; standups and 1:1s are on
Meet. Once she has a Northwind account (July 2026), work moves there, out of these exports.
"""
from datetime import date, timedelta

from igneous.persona.cast import (
    FULL_TIME_START,
    JOB_START,
    ME,
    SUMMER_END,
    SUMMER_START,
    TERMS,
    at,
    days,
    p,
)
from igneous.persona.life import Life, Talk, Task, TaskList

PAYSTUB = ("Paystub", "statements@paystub.example.com")
LAST_CHAT_DAY = date(2026, 5, 29)  # her last part-time day: from July 6 she works from a Northwind account

COMPONENTS = ["the telemetry parser", "the buoy dashboard", "the mission planner", "Wavelink ingest",
              "the alert rules", "the battery model", "the OTA updater", "the sample-log exporter"]
# Part-time afternoons, on the weekdays her classes leave free each semester.
PART_TIME = [(date(2025, 1, 21), date(2025, 5, 9), (1, 3)), (date(2025, 8, 25), date(2025, 12, 12), (0, 4)),
             (date(2026, 1, 12), LAST_CHAT_DAY, (0, 4))]


def d(y: int, m: int, day: int) -> date:
    return date(y, m, day)


SAMPLES = 214  # water samples in the June 2025 field trials, as the wrap-up and the trial log both count them


def shares(rng, total: int, n: int, lo: int, hi: int) -> list[int]:
    """`n` counts between `lo` and `hi` that add up to `total`: random, then evened out one at a time."""
    out = [rng.randint(lo, hi) for _ in range(n)]
    while sum(out) != total:
        i = rng.randrange(n)
        step = 1 if sum(out) < total else -1
        if lo <= out[i] + step <= hi:
            out[i] += step
    return out


# Weekdays she doesn't work: the Fourth of July, her cousin's wedding (her mail to Lucia of May 13), Labor Day.
DAYS_OFF = {date(2025, 7, 4), date(2025, 7, 25), date(2026, 9, 7)}


def shift(day: date) -> str | None:
    """Whether Mira works that day: "full" (summer 2025, and from July 2026), "part" (an afternoon) or None."""
    if day.weekday() >= 5 or day < JOB_START or day in DAYS_OFF:
        return None
    if SUMMER_START <= day <= SUMMER_END or day >= FULL_TIME_START:
        return "full"
    on_break = not any(t.teaching(day) for t in TERMS) and day.month not in (5,)
    for start, end, weekdays in PART_TIME:
        if start <= day <= end and day.weekday() in weekdays and not on_break:
            return "part"
    return None


def hiring(life: Life) -> None:
    ruth, owen, lucia = p("adeyemi"), p("owen"), p("lucia")
    life.thread("Introduction: Mira Castellanos, meet Owen Brandt (Northwind Robotics)", [
        (at(d(2024, 11, 6), "16:05"), ruth, [ME, owen],
         "Owen, Mira,\n\nI'd like to introduce you two.\n\nOwen: Mira is a junior in computer science with an "
         "environmental science minor and one of my advisees. This fall she's been digging into the city's beach "
         "sampling data for a paper on algal blooms, on her own initiative.\n\nMira: Owen was my student about ten "
         "years ago and co-founded Northwind Robotics, which builds autonomous boats that sample lake water. He told "
         "me last week they're looking for a part-time software intern.\n\nI think you should talk. I'll let you "
         "take it from here.\n\nRuth", (), "intro.owen"),
    ], quote=False)
    life.thread("Coffee next week?", [
        (at(d(2024, 11, 7), "09:12"), owen, [ME],
         "Hi Mira,\n\nThanks to Ruth for connecting us (moving her to bcc). Would you like to get coffee next week? "
         "Harbor Street Coffee, Wednesday at 4?\n\nOwen"),
        (at(d(2024, 11, 7), "11:48"), ME, [owen],
         "Hi Owen,\n\nWednesday at 4 at Harbor Street Coffee works. Looking forward to it!\n\nMira"),
        (at(d(2024, 11, 14), "08:30"), owen, [ME],
         "Great talking yesterday. As promised, here's the role: part-time on the telemetry team, about 15 hours a "
         "week during the semester, full-time next summer. Interested?\n\nOwen"),
        (at(d(2024, 11, 14), "12:05"), ME, [owen], "Very interested! What are the next steps?\n\nMira"),
        (at(d(2024, 11, 14), "13:20"), owen, [ME],
         "A 90-minute technical interview with me and Priya Raman, our senior engineer. I'll send an invite for "
         "early December.\n\nOwen"),
    ])
    life.ask("Preparing for a robotics startup interview", [
        (at(d(2024, 11, 30), "21:05"), "I have a 90-minute technical interview at Northwind Robotics on Tuesday, a "
         "small company that builds autonomous boats that sample lake water. The role is part-time on their "
         "telemetry team. What should I prepare?"),
        (at(d(2024, 11, 30), "21:06"), "Expect a practical exercise (parsing or cleaning sensor data, a small "
         "service), questions about a project you built, and how you debug. Review how telemetry flows (devices, a "
         "message broker such as MQTT, parsing, storage, dashboards), have one story about a bug you tracked down, "
         "and prepare questions: how they test on the water, and what a good first month looks like."),
        (at(d(2024, 11, 30), "21:15"), "What questions should I ask them at the end?"),
        (at(d(2024, 11, 30), "21:16"), "What a typical week looks like for the part-time role, how code reaches "
         "the boats, what broke last field season, and who you would work with most."),
    ], tag="northwind.prep")
    life.doc("Career/northwind-interview-prep.md", at(d(2024, 12, 1), "17:30"),
             "# Northwind Robotics interview prep (Tue Dec 3, 2pm, Owen Brandt + Priya Raman)\n\n- Northwind builds "
             "Heron, an autonomous boat that samples lake water; buoys report every 10 min\n- Telemetry: MQTT -> "
             "parser -> database -> dashboard\n- My story: the shell pipe bug from CS 341 P1\n- Project: the beach "
             "data paper for ENVS 210\n- Ask: how code reaches the boats, what broke last season, first month\n")
    interview = life.event("Interview: Mira Castellanos / Northwind", at(d(2024, 12, 3), "14:00"), 90,
                           location="Google Meet", attendees=(owen, p("priya")), organizer=owen,
                           tag="northwind.interview")
    life.mail(at(d(2024, 11, 20), "10:02"), owen, [ME], "Invitation: Interview: Mira Castellanos / Northwind @ "
              "Tue Dec 3, 2024 2pm - 3:30pm (EST) (mcastellanos@lakeshore.example.edu)",
              "Owen Brandt has invited you to an event.\n\nInterview: Mira Castellanos / Northwind\nTuesday Dec 3, "
              "2024 2pm - 3:30pm (Eastern Time - New York)\nJoining info: Google Meet\nGuests: Owen Brandt "
              "(organizer), Priya Raman, mcastellanos@lakeshore.example.edu\n\nInvitation from Google Calendar",
              calendar=ics_request(interview))
    life.meet(interview.start, 88, event=interview)
    offer = life.thread("Northwind: part-time offer", [
        (at(d(2024, 12, 5), "17:40"), owen, [ME],
         "Hi Mira,\n\nPriya and I loved the interview, especially how you debugged the parser exercise out loud. "
         "We'd like to offer you the part-time software engineering internship: 15 hours a week from January, "
         "$28/hour, full-time over the summer. I'll get you the written offer by Thursday.\n\nOwen", (),
         "offer.promise"),
        (at(d(2024, 12, 5), "19:02"), ME, [owen],
         "Owen, thank you! I'm thrilled. I'll look out for the letter.\n\nMira"),
        (at(d(2024, 12, 12), "11:15"), lucia, [ME],
         "Hi Mira,\n\nAs Owen mentioned, here is your offer letter for the part-time software engineering "
         "internship (attached): $28/hour, about 15 hours a week, starting Tuesday, January 21, 2025. Sign it "
         "through the link by December 20.\n\nWelcome!\nLucia Moretti\nPeople & Operations, Northwind Robotics",
         (owen,), "offer.letter"),
        (at(d(2024, 12, 12), "15:30"), ME, [lucia], "Hi Lucia,\n\nSigned and returned. See you January 21!\n\nMira",
         (owen,)),
    ])
    _ = offer
    life.doc("Work/Northwind/Northwind offer letter 2024.pdf", at(d(2024, 12, 12), "15:20"), [
        ["Northwind Robotics", "22 Pier Rd, Port Avalon", "", "December 12, 2024", "", "Dear Mira Castellanos,", "",
         "We are pleased to offer you the position of Software Engineering Intern (part-time) at Northwind",
         "Robotics, starting Tuesday, January 21, 2025. You will work about 15 hours a week during the academic",
         "semester and full-time from June 2 to August 15, 2025, at $28.00 per hour, reporting to Priya Raman.", "",
         "Sincerely,", "Owen Brandt, Co-founder & CTO"]], tag="doc.offer-2024")


def onboarding(life: Life) -> None:
    lucia, priya, owen = p("lucia"), p("priya"), p("owen")
    life.thread("Your first day at Northwind", [
        (at(d(2025, 1, 16), "14:00"), lucia, [ME],
         "Hi Mira,\n\nYour first day is Tuesday, January 21. Come to 22 Pier Rd at 1pm; I'll have your badge and "
         "laptop ready. Priya will be your mentor. Bring an ID for the payroll forms.\n\nLucia"),
        (at(d(2025, 1, 16), "16:45"), ME, [lucia], "Perfect, see you at 1 on Tuesday!\n\nMira"),
    ])
    life.thread("Hello from your mentor", [
        (at(d(2025, 1, 20), "09:10"), priya, [ME],
         "Hi Mira,\n\nI'm Priya, I'll be your mentor. Tomorrow we'll set up your environment and I'll walk you "
         "through Wavelink, our telemetry pipeline: buoys and Heron boats publish over MQTT, Wavelink parses and "
         "stores readings, and the dashboard shows them. Your first project: the parser for the new sensor "
         "packets.\n\nI added you to the team's chat space.\n\nPriya"),
        (at(d(2025, 1, 20), "10:02"), ME, [priya], "Hi Priya, sounds great. See you tomorrow!\n\nMira"),
    ])
    life.chat("northwind", at(JOB_START, "13:40"), [
        (owen, "Everyone, please welcome Mira to Northwind! She's joining the telemetry team part-time, Tuesdays and "
               "Thursdays."),
        (priya, "welcome Mira!! 🎉"), (p("jonah"), "welcome! come see the boats sometime"),
        (ME, "thank you all, so happy to be here")], tag="northwind.welcome")
    life.doc("Work/Northwind/onboarding-notes.md", at(d(2025, 1, 23), "18:10"),
             "# Northwind onboarding notes\n\n- Wavelink: MQTT -> parser -> Postgres/Timescale -> dashboard\n"
             "- Buoys report every 10 min; Heron boats every 2 s while on a mission\n- Deploys: Tuesdays after "
             "standup\n- My first project: parser for the v3 sensor packets (protobuf)\n- Mentor: Priya; field "
             "questions: Jonah; firmware: Alex Chen\n")
    life.doc("Work/Northwind/wavelink-parser-design.md", at(d(2025, 2, 20), "17:40"),
             "# Wavelink v3 packet parser\n\nProtobuf with a oneof per sensor; unknown fields kept and logged.\n"
             "Backwards compatible with v2 packets for the old buoys.\nShipped behind a flag on 2025-03-04; "
             "Priya reviewed.\n")
    _ = owen


def field_trials(life: Life) -> None:
    """Summer 2025: the Heron field trials on Lake Avalon, the burst a work thread is found by."""
    jonah, priya, owen, alex = p("jonah"), p("priya"), p("owen"), p("nwchen")
    life.thread("Heron field trials: schedule", [
        (at(d(2025, 5, 28), "15:20"), jonah, [ME, priya, alex],
         "Team,\n\nHeron field trials start Monday June 9 at the Avalon North Beach launch. Three weeks of "
         "missions, Mon/Wed/Fri, launch at 7am. Mira: you're on the telemetry laptop; bring the dashboard on the "
         "big screen.\n\nJonah", (), "heron.schedule"),
        (at(d(2025, 5, 28), "16:02"), ME, [jonah, priya, alex], "Got it, I'll have the dashboard ready. Do we have "
         "shore power at the launch?"),
        (at(d(2025, 5, 28), "16:30"), jonah, [ME, priya, alex], "Generator only. Bring the spare battery pack."),
    ])
    life.thread("Heron trial 4: depth readings drifting", [
        (at(d(2025, 6, 18), "13:05"), ME, [priya, alex],
         "Priya, Alex,\n\nOn today's Heron mission the depth readings drifted by up to 40 cm over the run while "
         "the GPS track was steady. Plot attached. Is that the sensor warming up?\n\nMira", (), "heron.drift"),
        (at(d(2025, 6, 18), "14:40"), alex, [ME, priya],
         "Probably the pressure sensor's temperature drift. Firmware 2.3 compensates; Heron 2 is still on 2.1. "
         "I'll flash it tonight."),
        (at(d(2025, 6, 18), "15:12"), priya, [ME, alex],
         "And Mira: let's filter it anyway. A small Kalman filter on depth would hide the jitter too. Want to "
         "take it?"),
        (at(d(2025, 6, 18), "15:30"), ME, [priya, alex], "Yes! I'll have a draft by Friday's mission."),
    ])
    life.thread("Heron field trials: wrap-up", [
        (at(d(2025, 7, 3), "17:00"), jonah, [ME, priya, alex, owen],
         f"Field trials done: 9 missions, {SAMPLES} water samples, zero lost boats. The Kalman filter Mira wrote cut "
         "depth noise by 70%. Debrief Monday at 10.\n\nJonah", (), "heron.wrapup"),
        (at(d(2025, 7, 3), "17:22"), owen, [jonah, ME, priya, alex], "Great work, everyone. Pizza at the debrief."),
    ])
    trial_days = [x for x in days(d(2025, 6, 9), d(2025, 6, 27), "MWF")]
    rng = life.rng("heron")
    # Each mission's morning in the team's chat: the launch, what Mira saw on the telemetry laptop, the battery.
    seen = ["telemetry looks good", "dashboard is live on the big screen", "packets every 2s, all green",
            "GPS lock in 20 seconds, streaming", "first sample logged at 7:12", "depth and temperature both streaming",
            "battery model says 6 hours of mission", "all nine sensors reporting", "link is solid even at the far buoy"]
    battery = rng.sample(range(86, 100), len(trial_days))
    for i, day in enumerate(trial_days):
        life.visit("beach", at(day, "06:45"), rng.randint(200, 280))
        life.chat("northwind", at(day, "07:05"), [
            (jonah, f"Heron in the water, mission {i + 1}"), (ME, seen[i % len(seen)]),
            (alex, f"battery at {battery[i]}%")], gap=(1, 4))
    samples = shares(rng, SAMPLES, len(trial_days), 18, 30)  # the wrap-up's 214 water samples, mission by mission
    log = "\n".join(f"- {day:%a %b %d}: mission {i + 1}, {n} samples, wind {rng.randint(3, 14)} kt"
                    + (", depth drift (sensor fw 2.1)" if i == 4 else "")
                    for i, (day, n) in enumerate(zip(trial_days, samples, strict=True)))
    life.doc("Work/Northwind/heron-field-trial-log.md", at(d(2025, 7, 3), "18:30"),
             "# Heron field trials, Lake Avalon, June 2025\n\n" + log + f"\n\nTotal: {SAMPLES} samples. Kalman filter "
                                                                         "on depth from mission 6.\n",
             tag="doc.heron-log")
    life.doc("Work/Northwind/depth-kalman.py", at(d(2025, 6, 20), "22:10"),
             '"""Heron depth smoothing: a 1-D Kalman filter over pressure-sensor depth readings."""\n\n\n'
             "def smooth(readings, q=0.002, r=0.04):\n    x, p = readings[0], 1.0\n    out = []\n"
             "    for z in readings:\n        p += q\n        k = p / (p + r)\n        x += k * (z - x)\n"
             "        p *= 1 - k\n        out.append(x)\n    return out\n")
    life.event("Heron field trials", at(d(2025, 6, 9), "07:00"), 240, location="Avalon North Beach launch",
               attendees=(jonah, priya, alex), organizer=jonah,
               rrule="FREQ=WEEKLY;BYDAY=MO,WE,FR;UNTIL=20250627T235900Z", tag="heron.trials")
    life.mail(at(d(2025, 6, 2), "08:00"), jonah, [ME], "Invitation: Heron field trials @ Weekly on Monday, "
              "Wednesday, Friday from 7am to 11am (EDT) (mcastellanos@lakeshore.example.edu)",
              "Jonah Feld has invited you to an event.\n\nHeron field trials\nWeekly on Monday, Wednesday, Friday "
              "from 7am to 11am, June 9 - June 27, 2025\nWhere: Avalon North Beach launch\n\nInvitation from Google "
              "Calendar")
    ask = life.ask("Kalman filter for noisy depth sensor", tag="heron.ai", turns=[
        (at(d(2025, 6, 18), "20:40"), "I'm smoothing depth readings from a pressure sensor on a small autonomous "
         "boat (the Heron). Readings jitter by a few cm and drift slowly as the sensor warms. Is a 1D Kalman filter "
         "a good fit?"),
        (at(d(2025, 6, 18), "20:41"), "Yes for the jitter: a constant-position 1-D Kalman filter with process noise "
         "q and measurement noise r smooths it with no lag tuning beyond the ratio q/r. Slow drift is a bias, not "
         "noise: compensate it (temperature model, or a reference reading at the surface) or add the bias as a "
         "second state."),
        (at(d(2025, 6, 18), "20:55"), "Typical starting values for q and r if readings are in meters at 2 Hz?"),
        (at(d(2025, 6, 18), "20:56"), "Start with r near the sensor's variance (e.g. 0.04 for 20 cm noise) and q "
         "around 0.001-0.005; raise q if the filter lags real depth changes."),
    ])
    _ = ask


def routine(life: Life) -> None:
    """The work weeks: chat in the team space, Meet standups and 1:1s, the odd email, paystubs."""
    owen, priya, jonah, lucia, alex = p("owen"), p("priya"), p("jonah"), p("lucia"), p("nwchen")
    team = [ME, owen, priya, jonah, alex]
    life.space("northwind", "Northwind software", team)
    life.space("dm-priya", "", [ME, priya])
    rng, calls = life.rng("northwind"), life.rng("northwind-calls")  # the chat's stream; the Meet calls' own
    # A repeating event starts on its first day: the first Monday, Wednesday or Friday of the job.
    first_standup = days(JOB_START, JOB_START + timedelta(days=6), "MWF")[0]
    standup = life.event("Northwind standup (remote)", at(first_standup, "09:30"), 15, location="Google Meet",
                         attendees=(priya, owen, alex, jonah), organizer=priya,
                         rrule="FREQ=WEEKLY;BYDAY=MO,WE,FR;UNTIL=20260702T235900Z", tag="northwind.standup")
    one_on_one = life.event("Mira / Priya 1:1", at(d(2025, 1, 30), "16:00"), 30, location="Google Meet",
                            attendees=(priya,), organizer=priya, rrule="FREQ=WEEKLY;INTERVAL=2;BYDAY=TH")
    life.event("Northwind (in office)", at(JOB_START, "13:00"), 300, location="22 Pier Rd",
               rrule="FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20250530T235900Z")
    team_talk, mentor_talk = life.talk("northwind"), life.talk("dm-priya")
    for day, (hhmm, lines) in PRIYA_DAYS.items():
        life.chat("dm-priya", at(day, hhmm), lines)
    work = {"ticket": 212, "open": None, "next": None, "finished": []}  # where Mira's work stands (work_day)
    day = JOB_START
    while day <= d(2026, 10, 30):
        # Her first day is the welcome's, her last part-time day its goodbye's (return_offer).
        if shift(day) and day <= LAST_CHAT_DAY and day not in (JOB_START, LAST_CHAT_DAY):
            start = at(day, f"{rng.randint(9, 15):02d}:{rng.randint(0, 59):02d}")
            lines = TEAM_DAYS.get(day) or work_day(team_talk, team, day, work)
            if lines:
                life.chat("northwind", start, lines, gap=(2, 25))
            if rng.random() < 0.15 and day not in PRIYA_DAYS and (lines := mentor_day(mentor_talk, day)):
                life.chat("dm-priya", start + timedelta(hours=rng.randint(1, 3)), lines)
        if JOB_START <= day <= LAST_CHAT_DAY:
            if day.weekday() in (0, 2, 4) and (shift(day) or calls.random() < 0.5) and calls.random() < 0.55:
                life.meet(at(day, "09:30") + timedelta(minutes=calls.randint(0, 3)), calls.randint(9, 17),
                          event=standup)
            if day.weekday() == 3 and (day - d(2025, 1, 30)).days % 14 == 0:
                life.meet(at(day, "16:00"), calls.randint(24, 34), event=one_on_one)
            if day.weekday() == 4 and (day - d(2025, 1, 24)).days % 14 == 0:
                life.mail(at(day, "06:10"), PAYSTUB, [ME], f"Your Northwind Robotics paystub for {day:%B} {day.day}",
                          f"Your paystub for the pay period ending {day:%B} {day.day}, {day.year} is ready.\n\n"
                          "Sign in to Paystub to view it. This message was sent automatically.")
        day += timedelta(days=1)
    mail_beats = [
        (d(2025, 2, 4), priya, "Code review notes on the v3 parser",
         "Hi Mira,\n\nLeft comments on the parser PR. Mostly small; the one that matters: keep unknown fields "
         "instead of dropping them, so a newer buoy never loses data on an older Wavelink.\n\nPriya",
         "Thanks Priya, keeping them now and logging a counter for unknown fields."),
        (d(2025, 3, 11), jonah, "Buoy B-07 offline since Sunday",
         "Mira, B-07 stopped reporting Sunday night. Can you check if Wavelink got anything after 22:00? I'm "
         "deciding whether to send the boat out.\n\nJonah",
         "Last packet 21:58 Sunday, battery at 11%. Looks like it just ran down; the solar panel readings were "
         "flat all weekend."),
        (d(2025, 4, 15), owen, "Can you demo the dashboard Thursday?",
         "Mira, the city parks folks are visiting Thursday at 2. Could you demo the buoy dashboard? 10 minutes.\n\n"
         "Owen",
         "Of course. I'll show the live map and the E. coli overlay."),
        (d(2025, 5, 13), lucia, "Summer schedule",
         "Hi Mira,\n\nFor the summer (June 2 - August 15) you're full-time, 9 to 5:30, in the office. Let me know "
         "about any days off before May 30.\n\nLucia",
         "Thanks Lucia! I'll be out Friday July 25 for my cousin's wedding."),
        (d(2025, 8, 14), owen, "Thank you for a great summer",
         "Mira,\n\nThank you for a great summer: the depth filter, the trial dashboard, and the alert rules are all "
         "in production. We'd like you to keep going part-time this fall, on the days your classes leave free."
         "\n\nOwen",
         "Thank you, Owen! Yes, I'd love to keep going. My classes are Tuesday to Thursday this fall, so Mondays "
         "and Fridays?"),
        (d(2025, 10, 7), priya, "Wavelink alert rules: false alarms",
         "Mira, the low-oxygen alerts fired 14 times last week, all on B-03 at night. Can you look at it Thursday?\n\n"
         "Priya",
         "Found it: B-03's DO sensor reads low when the cleaning wiper runs. I'll suppress readings during the wiper "
         "cycle."),
        (d(2025, 12, 16), owen, "Holiday party",
         "Team holiday party Friday Dec 19, 6pm at the Avalon Public Market. Partners welcome.\n\nOwen",
         "I'll be there!"),
        (d(2026, 2, 10), alex, "OTA updater: rollback test",
         "Mira, can you run the rollback test on Heron 3 Thursday? I'll leave the test firmware on the bench.\n\n"
         "Alex", "Will do, I'll post results in the chat."),
    ]
    mail = life.rng("northwind-mail")
    for day, who, subject, body, reply in mail_beats:
        t = at(day, f"{mail.randint(8, 16):02d}:{mail.randint(0, 59):02d}")
        life.thread(subject, [(t, who, [ME], body), (t + timedelta(minutes=mail.randint(25, 170)), ME, [who], reply)])
    tasks = [Task("Set up Wavelink dev environment", at(d(2025, 1, 21), "13:30"), d(2025, 1, 23),
                  at(d(2025, 1, 23), "17:00")),
             Task("v3 packet parser PR", at(d(2025, 1, 23), "17:30"), d(2025, 2, 14), at(d(2025, 2, 13), "16:40")),
             Task("Dashboard demo for the city", at(d(2025, 4, 15), "12:00"), d(2025, 4, 17),
                  at(d(2025, 4, 17), "15:00")),
             Task("Heron depth Kalman filter", at(d(2025, 6, 18), "15:40"), d(2025, 6, 20),
                  at(d(2025, 6, 20), "22:15"), "q=0.002 r=0.04; test on mission 4 logs"),
             Task("Suppress DO readings during wiper cycle", at(d(2025, 10, 9), "14:00"), d(2025, 10, 16),
                  at(d(2025, 10, 14), "17:00")),
             Task("Sign full-time offer", at(d(2026, 3, 13), "10:00"), d(2026, 3, 20), at(d(2026, 3, 16), "09:30")),
             Task("Return school laptop, set up Northwind account", at(d(2026, 6, 25), "11:00"), d(2026, 7, 6),
                  at(d(2026, 7, 6), "10:00"))]
    life.task_lists.append(TaskList("Northwind", tasks, tag="tasks.northwind"))


# What went wrong once, found and fixed the day it came up: (who noticed, what they saw, what Mira found, the fix).
INCIDENTS = [
    ("jonah", "anyone seeing B-05 report twice?", "yes, duplicate packets since 10:40, looking",
     "fixed: dedupe on sequence number. deploying"),
    ("priya", "B-03's battery reads 0% but it's reporting fine", "the parser reads the voltage nibble backwards",
     "fixed the bit order, it's 87%"),
    ("jonah", "B-08's timestamps are an hour off", "it's daylight saving, the buoy sends local time",
     "now we store UTC and convert in the dashboard"),
    ("nwchen", "the map shows B-11 in the parking lot", "that fix had two satellites",
     "dropping fixes with fewer than four satellites"),
    ("owen", "B-02 stopped reporting at noon", "the cell modem hung", "rebooted it over SMS, it's back"),
    ("priya", "ingest lag is 9 minutes this morning", "one partition is stuck on a bad packet",
     "malformed packets go to a dead letter topic now"),
    ("jonah", "boat 2's depth graph is flat", "the sensor cable came loose", "Alex reseated it, readings are back"),
    ("nwchen", "OTA update failed on boat 3", "the image was signed with the old key",
     "re-signed and pushed, boat 3 is on 2.4"),
    ("priya", "the dashboard is slow for the city folks", "the sample query scans every reading",
     "added an index on sensor and time, it's instant"),
    ("owen", "alerts fired twice for the same reading", "two workers took the same message",
     "alerts are idempotent by reading id now"),
    ("jonah", "B-09 says the water is 41 degrees", "it's Fahrenheit from the old firmware",
     "converting on ingest until Alex flashes it"),
    ("priya", "disk on the ingest box is at 92%", "the raw packet logs never rotate",
     "rotating daily now, kept for 30 days"),
]
FLAKY = ["it's a timezone thing, the test assumes UTC", "it depends on dict order", "two tests share a temp file",
         "it sleeps 100ms and hopes", "the mock clock never advances", "it races the cleanup thread",
         "the fixture reuses a port", "it reads the real config file"]
RETRY = [("the telemetry parser", "drop the packet and count it, a bad packet never gets better"),
         ("the buoy dashboard", "show the last good value, greyed out, after one failed refresh"),
         ("the mission planner", "never retry silently, ask Jonah"),
         ("Wavelink ingest", "give up after 5 and raise an alert, otherwise a dead buoy floods the queue"),
         ("the alert rules", "retry once, then page whoever is on call"),
         ("the battery model", "fall back to the voltage curve"),
         ("the OTA updater", "retry 3 times with backoff, then roll back"),
         ("the sample-log exporter", "retry forever, it's a nightly job, but log each failure")]


def anytime(_day: date) -> bool:
    return True


def on_the_water(day: date) -> bool:  # the boats and buoys are out from May to October; the lake freezes in winter
    return 5 <= day.month <= 10


# Why a deploy freeze: what happens the next work day (a freeze is called Monday to Thursday).
DEPLOY_WHY = {"city demo tomorrow": anytime, "field day tomorrow": on_the_water, "I'm out tomorrow": anytime,
              "board meeting in the morning": anytime, "Jonah takes the boats out at 7": on_the_water}
# What her standups say she finished and starts: the city's daily summary email once it is hers (TEAM_DAYS).
WORK_STEPS = {"the export": anytime, "the battery model": anytime, "the alert rules": anytime,
              "the parser tests": anytime, "the dashboard filters": anytime, "the OTA rollback": anytime,
              "the buoy map": anytime, "the docs": anytime, "the ingest metrics": anytime,
              "the city's summary email": lambda day: day > d(2025, 6, 13)}
# The office's small talk, said by a colleague: Mira's replies, when.
EXTRAS = {"lunch at the market?": (["in", "yes!", "12:30?"], anytime),
          "coffee run, anyone?": (["me!", "oat latte please"], anytime),
          "the lake is flat today, good sampling weather": (["🌊", "nice"], on_the_water),
          "heads up, the office wifi restarts at 5": (["thanks", "👍"], anytime),
          "someone brought donuts to the kitchen": (["omw", "🍩"], anytime),
          "the parking lot is being repaved tomorrow": (["thanks", "noted"], anytime),
          "fire drill at 2, take your laptops": (["thanks", "noted"], anytime),
          "the new monitors came in": (["finally", "🙌"], anytime),
          "who took the good HDMI cable": (["not me", "check the conference room"], anytime),
          "pizza for the release, kitchen at 6": (["yes!", "🍕"], anytime),
          "the boat lift is making a noise again": (["ugh", "again?"], on_the_water),
          "Lucia says expense reports by friday": (["thanks", "noted"], lambda day: day.weekday() < 3),
          "a family of ducks moved onto the dock": (["😍", "pics"], lambda day: 5 <= day.month <= 8),
          "the coffee machine is fixed!": (["finally", "🙏"], anytime),
          "storm warning tonight, boats are in": (["thanks", "👍"], on_the_water),
          "the city folks are visiting at 3": (["thanks", "noted"], anytime)}
TEAM_EVERY = {"incident": 7, "flash": 10, "retry": 14, "samples": 7, "flaky": 14, "standup": 3}
# What the team said once, on its day.
TEAM_DAYS = {d(2025, 6, 13): [(p("owen"), "city wants daily summaries by email, who wants it?"), (ME, "I'll take it"),
                              (p("owen"), "thanks Mira, it's yours")]}


def work_day(talk: Talk, team: list, day: date, work: dict) -> list | None:
    """What the team says on one of Mira's work days, or None: an exchange none of their days has said. `work` is
    where her work stands: her open ticket (taken up at a kickoff, then reviewed and merged on a later day, or merged
    before a deploy freeze), the last ticket number, what her last standup said she'd start next and what her
    standups said she finished."""
    me, owen, priya, jonah, alex = team
    by = {"owen": owen, "priya": priya, "jonah": jonah, "nwchen": alex}
    after: dict = {}  # situation -> how `work` changes if it is the one said

    def kickoff(_day):
        if work["open"]:
            return None
        n, comp = work["ticket"] + talk.rng.randint(1, 4), talk.rng.choice(COMPONENTS)
        after["kickoff"] = {"open": (n, comp, day), "ticket": n}
        return [(priya, f"morning! today: WL-{n}, {comp}"), (me, f"on WL-{n} now")]

    def incident(_day):
        left = [x for x in INCIDENTS if x[1] not in talk.said]
        if not left:
            return None
        noticed, what, found, fix = talk.rng.choice(left)
        return [(by[noticed], what), (me, found), (me, fix), (by[noticed], "thank you!")]

    def review(_day):
        if not work["open"] or work["open"][2] == day:
            return None
        n, comp, _ = work["open"]
        after["review"] = {"open": None}
        return [(me, f"PR for WL-{n} is up ({comp}), small one"), (priya, f"WL-{n} approved"), (me, "merged")]

    def flash(_day):
        hour = talk.rng.choice([10, 11, 1, 2, 3, 4])
        boat = talk.rng.randint(1, 4)
        said = talk.pick([f"flashing boat {boat} at {hour}, Wavelink will see a reboot"])
        return said and [(alex, said), (me, f"muting boat {boat}'s alerts till {hour}:30"), (alex, "👍")]

    def freeze(_day):
        if not work["open"] or day.weekday() > 3:
            return None
        n, _comp, _ = work["open"]
        said = talk.pick([f"deploy freeze after {t} today, {why}" for t in (3, 4, 5)
                          for why, when in DEPLOY_WHY.items() if when(day)])
        after["freeze"] = {"open": None}
        return said and [(owen, said), (me, f"getting WL-{n} in before then"), (priya, "reviewing now")]

    def retry(_day):
        left = [(c, a) for c, a in RETRY if f"question: should {c} retry forever or give up?" not in talk.said]
        if not left:
            return None
        c, answer = talk.rng.choice(left)
        return [(me, f"question: should {c} retry forever or give up?"), (priya, answer), (me, "makes sense")]

    def samples(_day):
        n = talk.rng.randint(12, 40)
        said = talk.pick([f"boat's back, {n} samples today"]) if on_the_water(day) else None
        return said and [(jonah, said), (me, f"all {n} in the dashboard"), (owen, "nice")]

    def flaky(_day):
        said = talk.pick(FLAKY)
        comp = work["open"][1] if work["open"] else talk.rng.choice(COMPONENTS)
        return said and [(priya, f"can someone look at the flaky test in {comp}?"), (me, said), (priya, "classic")]

    def standup(_day):  # finishes what the last one started, starts what she hasn't lately
        steps = [s for s, when in WORK_STEPS.items() if when(day)]
        done = work["next"] or talk.rng.choice(steps)
        start = talk.rng.choice([s for s in steps if s != done and s not in work["finished"][-5:]])
        after["standup"] = {"next": start, "finished": [*work["finished"], done]}
        return [(me, f"standup notes: finished {done}, starting on {start}"), (alex, "👍")]

    lines = talk.one(day, [kickoff, kickoff, incident, review, review, flash, freeze, retry, samples, flaky,
                           standup], TEAM_EVERY)
    work.update(after.get(talk.chosen, {}))
    if lines and talk.rng.random() < 0.33:
        said = talk.pick([line for line, (_replies, when) in EXTRAS.items() if when(day)])
        if said:
            lines = [*lines, (talk.rng.choice([priya, jonah, alex, owen]), said),
                     (me, talk.rng.choice(EXTRAS[said][0]))]
    return lines


# Mira's questions to her mentor, each with Priya's answer, and Priya's check-ins: each said once, when it can be.
ASK_PRIYA = [
    ("is it worth caching the dashboard queries?", "only the city's view, it's the one they refresh all day"),
    ("how do you decide when something needs a design doc?", "when two people would build it differently"),
    ("should the parser log every unknown field?", "count them, log the first of each kind"),
    ("how long should a PR be?", "short enough to review before lunch"),
    ("what do you read to get better at Go?", "the standard library, honestly"),
    ("do you write tests first?", "for parsers always, for UI never"),
    ("how do you say no to Owen?", "with a date for when you can say yes"),
    ("is it ok that I don't know Kubernetes?", "neither do I, we don't use it"),
    ("how do you estimate a ticket?", "guess, double it, then tell Jonah"),
    ("should I learn Rust for the firmware stuff?", "ask Alex, but I'd say C first"),
    ("what's the scariest bug you've shipped?", "a buoy that reported the lake as dry"),
    ("how do you keep up with all the alerts?", "I fix the noisy ones first"),
    ("is it weird to ask questions in the team chat?", "it's what it's for"),
    ("how do I get better at code review?", "review one PR a day, even ones not assigned to you"),
    ("how do you plan a field day?", "ask Jonah, then add an hour"),
    ("should we move the exporter to a cron job?", "yes, and alert when it doesn't run"),
    ("how do you write a good postmortem?", "what happened, minute by minute, and no names in the why"),
    ("when do I ask for help vs keep digging?", "after an hour stuck, always"),
    ("how do you prepare for a demo?", "practice it twice and record a backup video"),
    ("what makes a good ticket?", "what's wrong, how to see it, and what done looks like"),
]
FUNNY = {"what's the scariest bug you've shipped?", "how do you estimate a ticket?"}  # answers that get a laugh
FROM_PRIYA = {  # Priya's check-in: Mira's reply, when
    "how's the week going?": ("good! busy", anytime),
    "anything blocking you?": ("nope, all good", anytime),
    "want to pair on your next shift?": ("yes please", anytime),
    "I left comments on your doc": ("thank you, reading now", anytime),
    "reminder: our 1:1 moves to friday": ("noted", lambda day: day.weekday() < 3),
    "proud of how you ran standup": ("thank you!", anytime),
    "can you take the city's question about sampling hours?": ("on it", on_the_water),
    "lunch at the market thursday?": ("yes!", lambda day: day.weekday() < 3),
    "you should present the filter at lunch and learn": ("ok, signing up", lambda day: day > d(2025, 6, 20)),
    "nice catch in that review": ("thanks!", anytime),
    "your parser has had zero errors this month": ("🥹", lambda day: d(2025, 4, 1) <= day <= d(2025, 7, 31)),
    "Owen mentioned your dashboard in the board meeting": ("!!!", lambda day: day > d(2025, 4, 17)),
}
PRIYA_DAYS = {
    d(2025, 1, 23): ("17:40", [(p("priya"), "how was your first week?"),
                               (ME, "a lot, but good. the parser makes sense now")]),
    d(2025, 2, 13): ("16:20", [(ME, "parser PR is up, be gentle"), (p("priya"), "never")]),
    d(2025, 4, 17): ("15:10", [(p("priya"), "you did great in the city demo"), (ME, "thank you, I was nervous")]),
    d(2025, 5, 15): ("14:30", [(ME, "should I take the on-call rotation this summer?"),
                               (p("priya"), "shadow me for two weeks first, then yes")]),
    d(2025, 6, 20): ("13:05", [(p("priya"), "the filter looks great on mission 6"), (ME, "!!!")]),
    d(2025, 10, 9): ("16:45", [(ME, "the false alarms are the wiper, not the sensor"),
                               (p("priya"), "nice detective work")]),
    d(2026, 3, 9): ("16:10", [(p("priya"), "congrats on the offer!! so happy you're staying"),
                              (ME, "couldn't have done it without you")]),
}


def mentor_day(talk: Talk, day: date) -> list | None:
    """Mira and Priya, one-on-one: a question and its answer, or a check-in, never one said before; or None."""
    priya = p("priya")

    def question(_day):
        left = [(q, a) for q, a in ASK_PRIYA if q not in talk.said
                and (q != "how do you plan a field day?" or on_the_water(day))]
        if not left:
            return None
        q, a = talk.rng.choice(left)
        thanks = ["😂", "lol"] if q in FUNNY else ["thank you!", "makes sense", "ok!", "🙏"]
        return [(ME, q), (priya, a), (ME, talk.rng.choice(thanks))]

    def check_in(_day):
        said = talk.pick([line for line, (_reply, when) in FROM_PRIYA.items() if when(day)])
        return said and [(priya, said), (ME, FROM_PRIYA[said][0])]

    return talk.one(day, [question, question, check_in])


def return_offer(life: Life) -> None:
    owen, lucia = p("owen"), p("lucia")
    life.thread("Full-time offer", [
        (at(d(2026, 3, 9), "10:30"), owen, [ME],
         "Mira,\n\nWe'd like you to join Northwind full-time after graduation as a Software Engineer on the "
         "Wavelink team, at $96,000 a year. Lucia will send the letter today.\n\nOwen"),
        (at(d(2026, 3, 9), "15:05"), lucia, [ME],
         "Hi Mira,\n\nYour offer letter is attached: Software Engineer, $96,000 a year, starting Monday, July 6, "
         "2026, reporting to Priya Raman. Please reply by March 20.\n\nLucia", (owen,), "offer.fulltime"),
        (at(d(2026, 3, 16), "09:20"), ME, [lucia, owen],
         "Lucia, Owen,\n\nI'm delighted to accept. See you on July 6!\n\nMira"),
    ])
    life.doc("Work/Northwind/Northwind full-time offer 2026.pdf", at(d(2026, 3, 16), "09:10"), [
        ["Northwind Robotics", "22 Pier Rd, Port Avalon", "", "March 9, 2026", "", "Dear Mira Castellanos,", "",
         "We are delighted to offer you the position of Software Engineer at Northwind Robotics, starting",
         "Monday, July 6, 2026, at an annual salary of $96,000, reporting to Priya Raman.", "",
         "Sincerely,", "Lucia Moretti, People & Operations Manager"]])
    life.ask("Negotiating a return offer", [
        (at(d(2026, 3, 10), "21:15"), "I got a full-time return offer from the startup where I interned (software "
         "engineer, $96k, small robotics company). Is it reasonable to ask for more, and how?"),
        (at(d(2026, 3, 10), "21:16"), "It's reasonable to ask once, politely, with a reason: a competing offer, "
         "local market data for new-grad engineers, or the scope you already own. Ask for a specific number or for "
         "something easier for a startup to give (a signing bonus, equity, a review at six months)."),
    ])
    life.thread("Welcome back (full-time)", [
        (at(d(2026, 6, 29), "11:00"), lucia, [ME],
         "Hi Mira,\n\nWelcome back! On Monday July 6 your Northwind account (mira@northwind.example.com) will be "
         "ready; from then on please use it for work, including the chat space. Start at 9.\n\nLucia"),
        (at(d(2026, 6, 29), "12:14"), ME, [lucia], "Can't wait. See you Monday!\n\nMira"),
    ])
    life.say("northwind", at(LAST_CHAT_DAY, "17:40"), ME, "last part-time day! see you all July 6, from my "
                                                           "Northwind account")
    life.say("northwind", at(LAST_CHAT_DAY, "17:44"), p("priya"), "🎉 welcome to the team for real")


def ics_request(e) -> str:
    """A minimal text/calendar REQUEST, as an invitation carries it."""
    stamp = lambda t: t.strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
    attendees = "".join(f"ATTENDEE;CN={a.name};ROLE=REQ-PARTICIPANT:mailto:{a.email}\r\n" for a in e.attendees)
    return ("BEGIN:VCALENDAR\r\nPRODID:-//Google Inc//Google Calendar 70.9054//EN\r\nVERSION:2.0\r\nMETHOD:REQUEST\r\n"
            f"BEGIN:VEVENT\r\nDTSTART:{stamp(e.start)}\r\nDTEND:{stamp(e.end)}\r\nUID:{e.uid}@google.com\r\n"
            f"ORGANIZER;CN={e.organizer.name}:mailto:{e.organizer.email}\r\n{attendees}"
            f"ATTENDEE;CN={ME.name};PARTSTAT=NEEDS-ACTION:mailto:{ME.email}\r\nSUMMARY:{e.summary}\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n")


def write(life: Life) -> None:
    hiring(life)
    onboarding(life)
    field_trials(life)
    routine(life)
    return_offer(life)
