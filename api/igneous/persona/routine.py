"""The volume of an ordinary life: weekly lecture notes, the short mail that keeps a class or a job running, a
question to ChatGPT now and then, Sunday video calls home, a friend's messages and the class's group chat. None of it
is a story, and all of it is what the stories stand out from: a term that shows up everywhere all the time is
background, not a thread. Like every chat in the persona, each line of it is said once (life.Talk), on a day it can be.
"""
from datetime import date, timedelta

from igneous.persona import work
from igneous.persona.cast import (
    COURSES,
    FALL_2024,
    FALL_2025,
    FIRST_DAY,
    ICELAND,
    LAST_DAY,
    LISBON,
    ME,
    MOVE_OUT,
    TERMS,
    THEO_LEAVES,
    at,
    days,
    p,
    term,
)
from igneous.persona.life import Life, turns

# ---- ChatGPT, now and then: each question once ----

# (when it comes up: "school" in term time, "work" while employed, "finals" in a term's last three weeks, "after
# finals" in the three weeks after one, "labs" in a term with a lab course, "chicago" in Theo's first summer there,
# "any"), title, question, answer
ASKS = [
    ("school", "Big-O of nested loops", "Is a loop over i and an inner loop from i to n O(n^2) or O(n log n)?",
     "O(n^2): the inner loop runs n - i times, and the sum over i is n(n+1)/2."),
    ("school", "Proof by induction help", "How do I set up a strong induction proof that every integer above 1 is a "
     "product of primes?", "Base case 2. Assume it holds for every k < n. Either n is prime, or n = ab with both "
     "factors smaller than n, and each of those is a product of primes by the hypothesis."),
    ("school", "Citing a dataset in APA", "How do I cite a city government dataset in APA style?",
     "Author (the agency), year, title in italics, [Data set], publisher if different, and the URL: City of Port "
     "Avalon. (2024). Beach sampling results [Data set]. https://..."),
    ("finals", "Study plan for finals week", "I have three finals in four days. How should I split my studying?",
     "Start with the exam whose material you know least, interleave subjects in 50-minute blocks, do practice exams "
     "under time, and sleep: memory consolidates overnight."),
    ("school", "Explaining a confidence interval", "What does a 95% confidence interval actually mean?",
     "If you repeated the sampling many times, 95% of the intervals built this way would contain the true value. "
     "It is a statement about the method, not a 95% chance for this one interval."),
    ("school", "Git rebase vs merge for a team project", "Should our class project team rebase or merge?",
     "Merge for shared branches, rebase your own feature branch before opening a pull request; never rebase "
     "commits someone else has pulled."),
    ("school", "Office hours question", "How do I ask a TA for help without sounding like I want the answer?",
     "Show what you tried, the exact error or wrong output, and your current hypothesis; ask whether your "
     "hypothesis is on the right track."),
    ("labs", "Writing a lab report discussion", "What goes in the discussion section of a lab report?",
     "What the results mean, how they compare with expectations and the literature, sources of error and how "
     "big they could be, and what you'd change next time."),
    ("work", "Protobuf field numbers", "Can I reuse a protobuf field number after deleting a field?",
     "No: mark it reserved, so old messages that still carry it are never misread as the new field."),
    ("work", "MQTT QoS levels", "What's the difference between MQTT QoS 1 and QoS 2 for sensor telemetry?",
     "QoS 1 delivers at least once (duplicates possible, so make processing idempotent); QoS 2 exactly once, at "
     "twice the handshakes. For telemetry, QoS 1 plus deduplication by sequence number is the usual choice."),
    ("work", "Postgres time-series indexes", "Best index for queries by sensor id and time range in Postgres?",
     "A composite B-tree on (sensor_id, time), or BRIN on time if rows arrive in time order and tables are huge; "
     "partition by month once tables reach hundreds of millions of rows."),
    ("work", "Writing a design doc", "Outline for a one-page design doc at a small company?",
     "Problem, goals and non-goals, the proposal, alternatives considered, risks, rollout and how you'll know it "
     "worked."),
    ("work", "Go context cancellation", "How do I stop a Go worker goroutine cleanly on shutdown?",
     "Pass a context.Context, select on ctx.Done() in the loop, and have the caller cancel and then wait on a "
     "WaitGroup."),
    ("work", "Debugging flaky tests", "A test fails 1 in 50 runs in CI. Where do I start?",
     "Look for time, ordering and shared state: real clocks, map iteration order, parallel tests touching the same "
     "row, unflushed buffers. Run it 500 times locally with -count and a fixed seed."),
    ("work", "Asking for feedback from a mentor", "How do I ask my mentor for honest feedback?",
     "Ask about one specific thing (a design review, how you ran a meeting) and what one change would help most; "
     "then act on it and tell them you did."),
    ("work", "Battery state of charge estimation", "Simple way to estimate battery state of charge on a small robot?",
     "Coulomb counting corrected by the voltage curve when the battery rests; temperature shifts the curve, so "
     "calibrate per cell chemistry."),
    ("any", "Meal prep for a busy week", "Five cheap lunches I can prep on Sunday?",
     "Black bean and rice bowls, lentil soup, chicken and roasted vegetable trays, pasta salad with chickpeas, "
     "and egg fried rice."),
    ("any", "Stretching after climbing", "Good stretches after a bouldering session?",
     "Forearm flexor and extensor stretches, shoulder sleeper stretch, hip flexor lunge, and a few minutes of easy "
     "pulling and pushing to cool down."),
    ("any", "Reply to a group email politely", "How do I decline a group dinner invitation without being rude?",
     "Thank them, say you can't make it this time, and suggest another plan if you mean it."),
    ("any", "Plant care", "Why are my basil leaves turning yellow?", "Usually too much water or too little light; "
     "let the top of the soil dry between waterings and move it to the sunniest window."),
    ("any", "Spanish phrasing", "How do I say 'I'm proud of you' warmly in Spanish to my grandmother?",
     "\"Estoy muy orgullosa de ti, abuela\", or \"Te quiero mucho y estoy orgullosa de ti\"."),
    ("after finals", "Sleep schedule", "How do I fix my sleep schedule after finals?", "Pick a fixed wake time, get morning "
     "light, no naps for a week, and move bedtime earlier by 15 minutes a night."),
    ("chicago", "Budget for a weekend trip", "How much should I budget for a weekend in Chicago staying with a friend?",
     "Train fare, about $40 a day for food, a museum or two, and transit: roughly $150-200 if the couch is free."),
    ("school", "Binary search complexity", "Why is binary search O(log n)?",
     "Each comparison halves the range that can still hold the target, so after k steps n/2^k items are left: about "
     "log2 n steps reach one."),
    ("school", "Heapify in linear time", "Is building a heap from n items O(n log n) or O(n)?",
     "O(n) with bottom-up heapify: most nodes sit near the leaves and sift down only a step or two; the sum of the "
     "heights is linear."),
    ("school", "Hash table worst case", "Why is a hash table lookup O(1) on average but O(n) in the worst case?",
     "With a good hash and a load factor kept low, each bucket holds a constant number of items on average; if every "
     "key lands in one bucket, a lookup scans them all."),
    ("school", "Process vs thread", "What's the difference between a process and a thread?",
     "A process has its own address space; threads share their process's memory and files, so they are cheaper to "
     "switch between and easier to break with races."),
    ("school", "P-values in plain words", "What does a p-value of 0.03 mean?",
     "If the null hypothesis were true, data at least this extreme would turn up 3% of the time. It is not the "
     "chance that the null is true."),
    ("school", "Note-taking for lectures", "What's a good way to take notes in a fast lecture?",
     "Write questions, not transcripts: one line per idea, leave a margin for what confused you, and rewrite the "
     "page within a day."),
    ("school", "Reading a paper fast", "How do I read a research paper quickly for a seminar?",
     "Abstract, figures, conclusion first; then the introduction's last paragraph for the claim; read the method "
     "only where you doubt a result."),
    ("work", "Dead letter queues", "What is a dead letter queue for?",
     "A place for messages that keep failing, so one bad message stops blocking the rest and someone can look at "
     "it later."),
    ("work", "Idempotency", "What makes an operation idempotent, and why does it matter for retries?",
     "Doing it twice has the same effect as once, usually by keying it on a request or message id. Then a retry "
     "after a timeout can't double-charge or double-alert."),
    ("work", "Commit messages", "How do I write a good commit message?",
     "A short imperative subject (what the commit does), a blank line, then why: the problem and what you chose, "
     "not a list of files."),
    ("work", "Benchmarking Go", "How do I benchmark a Go function properly?",
     "Write a BenchmarkX(b *testing.B) that loops b.N times, run go test -bench with -benchmem, and compare runs "
     "with benchstat rather than eyeballing one."),
    ("work", "Versioning an API", "How should we version a small internal HTTP API?",
     "Add fields freely, never change or remove one; when you must break it, serve /v2 beside /v1 and move clients "
     "over one at a time."),
    ("work", "Reading a stack trace", "How do I read a long Python stack trace?",
     "From the bottom: the exception and its message, then up to the last frame in your own code; the frames above "
     "that are usually libraries doing what you asked."),
    ("work", "Time zones in databases", "Should I store timestamps in UTC?",
     "Yes: store UTC (timestamptz in Postgres), convert to local time only to display, and keep the user's zone "
     "separately if you need their wall clock."),
    ("any", "Stain removal", "How do I get a coffee stain out of a white shirt?",
     "Rinse it from the back with cold water, dab dish soap in, let it sit ten minutes, then wash cold. Skip the "
     "dryer until it's gone."),
    ("any", "Fitted sheets", "How do I fold a fitted sheet?",
     "Tuck the corners into each other in pairs, lay it flat as a rectangle with the elastic edges inside, then "
     "fold it in thirds."),
    ("any", "Starting to run", "How do I start running without hurting myself?",
     "Run-walk three times a week (one minute running, two walking), add a little each week, and keep every run "
     "easy enough to talk through."),
    ("any", "Dinner for friends", "Easy dinner for six friends on a student budget?",
     "A big pot of chili or curry with rice, a salad, and something to bake; ask each friend to bring a drink or "
     "dessert."),
    ("any", "Keeping basil alive", "How do I keep store-bought basil alive?",
     "Repot it into a bigger pot, split the crowded stems, give it the sunniest window, and pinch the tops so it "
     "branches instead of flowering."),
    ("any", "Gift for a roommate", "Cheap thoughtful gift ideas for my roommate who loves plants?",
     "A cutting from your own plant in a thrifted pot, a hand-drawn plant care calendar, a mister, or seeds for "
     "something she hasn't grown yet."),
    ("any", "Phone call with grandma", "Topics to talk about on a weekly call with my grandmother?",
     "Ask her to teach you one recipe a week, ask about her childhood, share one small thing from your week, and "
     "end with when you'll call next."),
    ("any", "Bike flat tire", "How do I fix a flat bike tire?",
     "Take the wheel off, lever the tire off one side, find the hole (pump it up and listen), patch or swap the "
     "tube, and check the tire for the thorn before refitting."),
]


def chatgpt(life: Life) -> None:
    """A question to ChatGPT now and then, each one asked once: about school in term time, about work once she has a
    job, about anything any time."""
    rng = life.rng("chatgpt-routine")
    when = {"any": lambda day: True, "school": lambda day: term(day) is not None,
            "work": lambda day: work.JOB_START <= day <= LAST_DAY,
            "finals": lambda day: term(day) is not None and (term(day).end - day).days < 21,
            "after finals": lambda day: any(timedelta(0) < day - t.end <= timedelta(days=21) for t in TERMS),
            "labs": lambda day: term(day) in (FALL_2024, FALL_2025),
            "chicago": lambda day: THEO_LEAVES <= day <= date(2025, 9, 30)}
    asked: set[str] = set()
    for day in days(FIRST_DAY, LAST_DAY):
        if rng.random() > 0.06:
            continue
        pool = [a for a in ASKS if a[1] not in asked and when[a[0]](day)]
        if not pool:
            continue
        _kind, title, question, answer = rng.choice(pool)
        asked.add(title)
        t = at(day, f"{rng.randint(8, 23):02d}:{rng.randint(0, 59):02d}")
        conversation = [(t, question), (t + timedelta(seconds=rng.randint(15, 40)), answer)]
        if rng.random() < 0.35:
            conversation += [(t + timedelta(minutes=rng.randint(2, 9)), rng.choice(
                ["Thanks! Can you make that shorter?", "Can you give an example?", "What would you do first?"])),
                (t + timedelta(minutes=rng.randint(10, 12)), rng.choice(
                    ["Sure: start with the smallest version that works, then check it against one real case.",
                     "Here's a short version: " + answer.split(". ")[0] + ".",
                     "First, write down what you already know and the one thing you need to decide."]))]
        life.ask(title, conversation)


# ---- lecture notes ----

TOPICS = {
    "CS 341": ["processes and fork", "scheduling: MLFQ", "virtual memory and paging", "TLBs", "locks and condition "
               "variables", "semaphores", "deadlock", "file systems: inodes", "journaling"],
    "CS 375": ["linear regression", "regularization", "decision trees", "ensembles and boosting", "evaluation and "
               "leakage", "neural networks", "backpropagation", "fairness"],
    "CS 362": ["relational algebra", "SQL joins", "B+ trees", "hash indexes", "query optimization",
               "transactions", "recovery and ARIES"],
    "CS 452": ["RPC and failure", "MapReduce", "Raft elections", "Raft log replication", "linearizability",
               "sharding", "two-phase commit", "Spanner and TrueTime"],
    "CS 481": ["requirements and user stories", "design reviews", "testing in production", "accessibility",
               "demo preparation"],
}


def lecture_notes(life: Life) -> None:
    rng = life.rng("lecture-notes")
    for c in COURSES:
        topics = TOPICS.get(c.code)
        if not topics:
            continue
        weeks = [day for day in days(c.term.start + timedelta(days=6), c.term.end - timedelta(days=5), "R")]
        chosen = sorted(rng.sample(weeks, min(5, len(topics), len(weeks))))
        for n, (day, topic) in enumerate(zip(chosen, topics, strict=False), 1):
            life.doc(f"School/{c.term.name}/{c.code} {c.title}/notes/week-{n:02d}.md",
                     at(day, f"{rng.randint(16, 22):02d}:{rng.randint(0, 59):02d}"),
                     f"# {c.code} lecture notes: {topic}\n\n"
                     + "\n".join(f"- {line}" for line in rng.sample(NOTE_LINES, 3)) + "\n")


NOTE_LINES = ["the invariant is what the proof rests on: write it down first", "example on the board, copy it into "
              "the notebook", "edge case: empty input", "this will be on the midterm (he said so twice)",
              "read section 4 before Tuesday", "the tradeoff is latency vs throughput", "ask in office hours why the "
              "second case works", "draw the timeline before reasoning about it", "compare with last week's "
              "approach", "homework uses exactly this pattern"]


# ---- the mail that keeps things running ----

WORK_NOTES = [
    ("Notes from today's design review", "Notes from the design review are in the shared doc. Decisions: keep "
     "the ingest queue, add a dead-letter topic, revisit retention in a month."),
    ("Moving my shift to Monday", "Could I swap Thursday for Monday this week? I have a project demo Thursday "
     "afternoon."),
    ("Dashboard access for the city", "The parks team asked for read-only dashboard access. Can you set up two "
     "accounts?"),
    ("Retro: what went well", "Thanks for the retro today. My notes: deploys are calmer since the freeze rule, "
     "alerts still noisy at night."),
    ("Lunch and learn Friday", "I'll do a 20-minute lunch and learn on the depth filter Friday, if people are "
     "interested."),
    ("Spare parts order", "We need two more pressure sensors before the next field day. Can you add them to the "
     "order?"),
    ("PTO request", "I'd like to take Friday off for a family thing. My PRs are all merged."),
    ("Question about the battery model", "Do we have discharge curves for the new cells, or should I fit them from "
     "last month's logs?"),
]
# Most say which class only in passing, if at all: the people and the week make it clear to them.
CLASS_NOTES = [
    ("Homework question", "Quick question on the homework: does part (c) want the worst case or the average case?"),
    ("Missed class today", "I missed {code} today (doctor's appointment). Could you send me what I missed?"),
    ("Notes from Thursday", "Here are my notes from Thursday, the board photos are blurry, sorry."),
    ("Sunday?", "Can we meet Sunday at 4 in the library to split up the next part?"),
    ("Exam room", "Is the exam in the usual room or the big lecture hall?"),
    ("Practice problems", "Did you get the same answer for the third practice problem? I keep getting 42."),
]


def routine_mail(life: Life) -> None:
    rng = life.rng("routine-mail")
    colleagues = [p("priya"), p("owen"), p("jonah"), p("nwchen"), p("lucia")]
    for day in days(work.JOB_START, work.LAST_CHAT_DAY):
        if work.shift(day) and rng.random() < 0.12:
            subject, body = rng.choice(WORK_NOTES)
            them = rng.choice(colleagues)
            mine = rng.random() < 0.5
            sender, to = (ME, them) if mine else (them, ME)
            t = at(day, f"{rng.randint(9, 17):02d}:{rng.randint(0, 59):02d}")
            reply = rng.choice(["Sounds good, thanks!", "Done.", "Yes, no problem.", "Thanks for the heads up.",
                                "Added it, see the doc."])
            life.thread(subject, [(t, sender, [to], f"Hi {to.first},\n\n{body}\n\n{sender.first}"),
                                  (t + timedelta(minutes=rng.randint(20, 240)), to, [sender], reply)])
    for c in COURSES:
        mates = [p(k) for k in c.classmates]
        if not mates:
            continue
        for day in days(c.term.start + timedelta(days=10), c.term.end, "MTWRF"):
            if not c.term.teaching(day) or rng.random() > 0.022 * c.weight:
                continue
            subject, body = rng.choice(CLASS_NOTES)
            mate = rng.choice(mates)
            t = at(day, f"{rng.randint(9, 22):02d}:{rng.randint(0, 59):02d}")
            sender, to = (mate, ME) if rng.random() < 0.5 else (ME, mate)
            life.thread(subject.format(code=c.code), [
                (t, sender, [to], f"Hi {to.first},\n\n{body.format(code=c.code)}\n\n{sender.first}"),
                (t + timedelta(minutes=rng.randint(10, 300)), to, [sender],
                 rng.choice(["Sure!", "Sent.", "Yes, see you then.", "Good question, I think worst case.",
                             "The big lecture hall, per the announcement."]))])


# ---- home and friends ----

def family_calls(life: Life) -> None:
    """Sunday video calls home, on Meet, about every other week."""
    rng = life.rng("family-calls")
    for day in days(FIRST_DAY, LAST_DAY, "U"):
        if rng.random() < 0.55:
            life.meet(at(day, f"{rng.randint(17, 19)}:{rng.choice(['00', '15', '30'])}"), rng.randint(14, 55),
                      counterparts=(p("mom"),), call=True)


def anytime(_day: date) -> bool:
    return True


def in_term(day: date) -> bool:
    return term(day) is not None


def until(last: date):
    return lambda day: day <= last


def between(first: date, last: date):
    return lambda day: first <= day <= last


def school_day(day: date) -> bool:
    return day.weekday() < 5 and term(day) is not None


# Theo's direct messages. Each line is said once, by whoever it belongs to, with the replies that fit it and only
# when it can be said: a class in term time, the lake in summer, his job once he has it. Dana is "your roommate"
# here: her first name in his chat, beside her mail and the trip's files in the same weeks, is a burst the threads
# stage makes a thread of when the model is off.
THEO_RECS = {  # a recommendation: who makes it ("theo", "me" or "either"), the replies, when
    "you have to watch the show about the lighthouse keepers": ("theo", ["adding it to the list", "ok ok, this weekend"],
                                                                anytime),
    "the new climbing movie is out, watch it": ("theo", ["already have tickets", "👀"], anytime),
    "that documentary about octopuses, watch it": ("theo", ["adding it to the list", "👀"], anytime),
    "new board game obsession, it's about trains": ("theo", ["bring it when you visit", "nerd"], anytime),
    "found a podcast about lakes, made me think of you": ("theo", ["send it!!", "😊"], anytime),
    "there's a new season of the baking show": ("me", ["no spoilers", "already watching"], anytime),
    "listening to that album you sent on repeat": ("me", ["told you", "😊"], anytime),
    "that mystery novel you lent me, finally finished it": ("theo", ["and??", "finally lol"], anytime),
    "the soundtrack from that game is my study music": ("me", ["good taste", "classic"], in_term),
    "the comedy special with the boat bit, so dumb, loved it": ("either", ["the boat bit!!", "😂"], anytime),
    "this playlist is perfect for long drives": ("theo", ["send it", "🚗"], anytime),
    "the climbing documentary with the free solo, wow": ("me", ["my palms are sweating", "never again"], anytime),
}
BEST_CLASS = {"Fall 2024": "operating systems, by far", "Spring 2025": "machine learning, by far",
              "Fall 2025": "distributed systems, by far", "Spring 2026": "the capstone, we're building a shuttle map"}
THEO_QUESTIONS = {  # Theo asks: Mira's answer, when
    "are you still climbing twice a week": ("when I can", anytime),
    "what are you cooking these days": ("lentils, always lentils", anytime),
    "how's your mom doing": ("good! busy", anytime),
    "what's the best class you're taking": (None, in_term),  # the term's (BEST_CLASS)
    "how's your roommate's plant empire": ("expanding", until(MOVE_OUT)),
    "did you finish that puzzle": ("one piece missing", anytime),
    "still drinking 4 coffees a day?": ("three now", anytime),
    "what are you reading right now": ("a shipwreck book", anytime),
    "how's your abuela": ("she says hi", anytime),
    "are you sleeping at all": ("define sleeping", in_term),
    "did the basil survive": ("barely", until(MOVE_OUT)),
    "how's the job hunt going": ("might stay at Northwind!", between(date(2026, 1, 5), date(2026, 3, 8))),
    "are you nervous about graduating": ("terrified", between(date(2026, 4, 15), date(2026, 5, 14))),
    "how's full-time life": ("I miss summers off", between(date(2026, 7, 20), LAST_DAY)),
}
THEO_NEWS = {  # Mira's news: the replies, when
    "my roommate made me watch a 3 hour movie": (["which one", "lol"], until(MOVE_OUT)),
    "I joined a pottery class, it's humbling": (["pics or it didn't happen", "lol"], anytime),
    "my bike got a flat on the way to class": (["noooo", "rip"], lambda day: day.weekday() < 5 and in_term(day)),
    "the lake was perfect for a swim today": (["jealous", "😎"], lambda day: 6 <= day.month <= 9),
    "Abuela taught me her empanada dough on video": (["save me some", "😍"], anytime),
    "I fell asleep in the library again": (["classic", "lol"], in_term),
    "I burned the rice, the whole kitchen smells": (["lol", "classic"], until(MOVE_OUT)),
    "my plants are taking over the windowsill": (["your roommate's influence", "lol"], until(MOVE_OUT)),
    "found a great used bookstore by the harbor": (["take me when I visit", "👀"], anytime),
    "led my first route at the barn, terrifying": (["huge!!", "proud"], anytime),
    "I cut my own bangs, don't ask": (["pics. now.", "😂"], anytime),
    "finished my last final ever": (["🎉🎉", "proud of you"], between(date(2026, 5, 4), date(2026, 5, 8))),
    "signed the lease on a studio by the harbor": (["pics!!", "fancy"], between(date(2026, 7, 12), date(2026, 7, 26))),
}
THEO_WORK = {  # Theo's news from Chicago: the replies, when
    "first pull request merged!": (["🎉", "proud of you"], between(THEO_LEAVES, date(2025, 8, 31))),
    "my manager wants a dashboard by friday": (["you'll crush it", "classic"], lambda day: day.weekday() < 3),
    "my team has a SQL puzzle every friday, I'm winning": (["nerd", "lol"], anytime),
    "my team does standups standing up, literally": (["lol", "as they should"],
                                                     between(THEO_LEAVES, date(2025, 9, 30))),
    "we have a ping pong table and nobody uses it": (["use it!", "lol"], anytime),
    "presented to the VP today, survived": (["proud of you", "🎉"], lambda day: day.weekday() < 5),
    "the data was wrong the whole time, not my fault": (["classic", "lol"], anytime),
    "learning dbt, send help": (["good luck lol", "🫡"], between(THEO_LEAVES, date(2025, 10, 31))),
    "got put on the forecasting project": (["ooh fancy", "🎉"], lambda day: day >= date(2025, 11, 1)),
    "my commute is a 12 minute walk, I'm spoiled": (["jealous", "lol"], between(THEO_LEAVES, date(2025, 9, 30))),
    "free lunch fridays at work, best perk": (["jealous", "lol"], anytime),
    "my desk faces the river, it's distracting": (["pics", "jealous"], between(THEO_LEAVES, date(2025, 9, 30))),
    "first Chicago winter, the wind is personal": (["come back to the barn", "😂"],
                                                   lambda day: day.month in (12, 1, 2) and day > THEO_LEAVES),
    "giving a talk at the data meetup next week": (["you'll be great", "🎉"], between(date(2026, 3, 1), LAST_DAY)),
    "got promoted!! analyst II": (["THEO!!", "🎉"], between(date(2026, 6, 15), date(2026, 7, 31))),
}
THEO_PLANS = {  # either asks: the replies, the weekdays it is asked on (0 = Monday)
    "what are you up to this weekend?": (["nothing, finally", "climbing saturday"], (3, 4)),
    "any big plans saturday?": (["laundry and sleep", "climbing!"], (3, 4)),
    "free for a call sunday?": (["yes! after 4", "yes!"], (3, 4, 5)),
    "doing anything fun tonight?": (["not really", "sleeping, finally"], (4, 5)),
    "how was your weekend?": (["too short", "good! slept a lot"], (6, 0)),
    "you around tomorrow for a call?": (["yes, after 6", "yes!"], (0, 1, 2, 3, 4, 5, 6)),
}
THEO_EVERY = {"recs": 14, "question": 10, "news": 10, "work": 10, "plans": 14}


def theo_chat(life: Life) -> None:
    """Mira and Theo's direct messages: news on its day (birthdays, his job in Chicago, her graduation, her new place)
    and the rest of a friendship, never the same twice. Until July 2025 he is in town; then he is in Chicago."""
    theo = p("theo")
    life.space("dm-theo", "", [ME, theo])
    rng, talk = life.rng("dm-theo"), life.talk("dm-theo")
    dated = {
        date(2024, 9, 14): ("13:20", [(theo, "send me that pasta recipe again"),
                                      (ME, "it's the one with the chickpeas, sending")]),
        date(2025, 1, 12): ("21:40", [(theo, "watched that lake documentary you mentioned"),
                                      (ME, "the algae one? so good")]),
        date(2025, 2, 2): ("20:15", [(theo, "you two have to watch the space movie, the one with the docking scene"),
                                     (ME, "adding it to movie night")]),
        date(2025, 2, 20): ("09:15", [(ME, "happy birthday Theo!!"), (theo, "thank you!! 🎂")]),
        date(2025, 3, 3): ("12:40", [(ME, "watched the space movie, you were right"), (theo, "told you")]),
        date(2025, 4, 14): ("10:05", [(theo, "happy birthday Mira!!"), (ME, "thank youuu")]),
        date(2025, 5, 20): ("18:30", [(theo, "I got the Brightline job!! Chicago in July"),
                                      (ME, "THEO!! so proud of you")]),
        date(2025, 7, 14): ("21:10", [(ME, "how's Chicago?"), (theo, "hot. great. the lake is the wrong lake")]),
        date(2025, 7, 20): ("12:25", [(ME, "how's the new place?"),
                                      (theo, "tiny, but there's a view of the river")]),
        date(2025, 9, 8): ("20:45", [(theo, "how's senior year treating you"), (ME, "busy but good. how's work?"),
                                     (theo, "dashboards all day. great")]),
        date(2025, 10, 9): ("19:30", [(theo, "in town next weekend for my mom's birthday"),
                                      (ME, "climbing saturday then?"), (theo, "obviously")]),
        date(2025, 10, 15): ("13:50", [(theo, "work question: do you use protobuf at your job"),
                                       (ME, "every day lol"), (theo, "help me")]),
        date(2026, 2, 20): ("08:40", [(ME, "happy birthday from the lake, Theo!"),
                                      (theo, "miss you all, thank you!")]),
        date(2026, 4, 14): ("09:30", [(theo, "happy 22nd!! Chicago misses you"), (ME, "come visit!!")]),
        date(2026, 5, 16): ("20:15", [(theo, "congrats graduate!!"), (ME, "thank you!! wish you were here")]),
        date(2026, 8, 2): ("11:40", [(theo, "how's the new place on Pier Rd?"),
                                     (ME, "I can see the boats from my desk")]),
    }
    for day, (hhmm, lines) in dated.items():
        life.chat("dm-theo", at(day, hhmm), lines)
    who = {"theo": theo, "me": ME}

    def recs(day):
        said = talk.pick([line for line, (_by, _replies, when) in THEO_RECS.items() if when(day)])
        if not said:
            return None
        by, replies, _when = THEO_RECS[said]
        first = who.get(by) or talk.rng.choice([ME, theo])
        return turns(first, theo if first == ME else ME, [said, talk.rng.choice(replies)])

    def question(day):
        said = talk.pick([line for line, (_answer, when) in THEO_QUESTIONS.items() if when(day)])
        return said and turns(theo, ME, [said, THEO_QUESTIONS[said][0] or BEST_CLASS[term(day).name]])

    def news(day):
        said = talk.pick([line for line, (_replies, when) in THEO_NEWS.items() if when(day)])
        return said and turns(ME, theo, [said, talk.rng.choice(THEO_NEWS[said][0])])

    def work(day):
        said = talk.pick([line for line, (_replies, when) in THEO_WORK.items() if when(day)]) \
            if day >= THEO_LEAVES else None
        return said and turns(theo, ME, [said, talk.rng.choice(THEO_WORK[said][0])])

    def plans(day):
        said = talk.pick([line for line, (_replies, weekdays) in THEO_PLANS.items() if day.weekday() in weekdays])
        return said and turns(*talk.rng.sample([ME, theo], 2), [said, talk.rng.choice(THEO_PLANS[said][0])])

    trips = [*LISBON, *ICELAND]  # her trips: she sends pictures, not news
    for day in days(date(2024, 9, 1), LAST_DAY):
        away = trips[0] < day <= trips[1] or trips[2] < day <= trips[3]
        if rng.random() < 0.11 and day not in dated and not away:
            lines = talk.one(day, [recs, question, news, work, work, plans], THEO_EVERY)
            if lines:
                life.chat("dm-theo", at(day, f"{rng.randint(11, 22):02d}:{rng.randint(0, 59):02d}"), lines)


FOODS = ["pizza", "bagels", "cookies", "burritos", "sushi", "donuts", "tacos", "sandwiches", "cupcakes", "falafel"]
FOOD_PLACES = ["the Hollis atrium", "the union", "the Marsh lobby", "the 3rd floor lounge", "the library cafe"]
FOOD_WHY = ["career fair leftovers", "a club meeting ended early", "seminar leftovers", "info session leftovers",
            "alumni panel leftovers"]
ROOMS = ["3B", "2A", "4C", "1F", "2D", "3A", "4A", "2C"]
STUDY_ROOMS = ["study room {} is free if anyone needs it", "booked {} in Marrow till 9, join"]
BUILDINGS = ["Marrow", "Hollis", "the union", "Grove"]
CLASS_LIFE = {  # a line in the class's chat: its replies, when
    "who else is pulling an all-nighter": (["🙋", "me", "always"], in_term),
    "the 4th floor of Marrow is silent, come": (["omw", "save me a seat"], in_term),
    "does anyone have a calculator I can borrow": (["I do, come to Hollis", "the front desk lends them"],
                                                   school_day),
    "the wifi in Hollis is down again": (["ugh", "classic"], in_term),
    "someone left a charger in 110": (["mine!!", "not mine"], school_day),
    "who has the slides from today": (["they're on the course page", "I'll send them"], school_day),
    "the vending machine ate my dollar": (["rip", "classic"], in_term),
    "office hours are packed, go early": (["thanks!", "noted"], school_day),
    "fire drill in Hollis, bring your laptop": (["thanks!", "ugh"], school_day),
    "the elevator in Grove is broken again": (["ugh", "stairs it is"], in_term),
    "the coffee cart is back by the quad": (["finally", "omw"], school_day),
    "who's in the library right now": (["me, 2nd floor", "🙋"], in_term),
    "snow day rumors??": (["please", "🙏"], lambda day: in_term(day) and day.month in (12, 1, 2)),
    "the bus app is lying again": (["classic", "ugh"], in_term),
    "anyone else's lab running late": (["mine too", "always"], school_day),
    "free flu shots at the union today": (["thanks!", "omw"], lambda day: school_day(day) and day.month in (9, 10, 11)),
    "they moved the quiet floor to the 5th": (["noted", "why"], in_term),
    "lost my student ID, did anyone see a green lanyard": (["check the front desk", "will look"], in_term),
    "who's staying in Port Avalon over break?": (["me", "🙋", "home till the 10th"],
                                                 lambda day: day.month in (12, 1) and not in_term(day)),
    "anyone else bored at home already": (["yes", "😭", "me"], lambda day: day.month in (12, 1) and not in_term(day)),
    "summer check-in: where's everyone interning?": (["Northwind!", "a bank, don't laugh", "still looking"],
                                                     lambda day: day.month in (6, 7)),
}
CS26_EVENTS = ["the alumni panel", "the robotics demo", "the game night", "the trivia night", "the ACM talk",
               "the hack night", "the startup fair", "the women in computing lunch", "the open source sprint",
               "the resume workshop"]
CS26_RUN = ["omw", "running", "save me one", "too far", "🫡", "🏃"]
CS26_EVERY = {"food": 9, "printers": 20, "room": 7, "event": 10}


def class_of_2026(life: Life) -> None:
    """The CS class of 2026's group chat: free food, study rooms, the printers, the term's dates (internship interviews,
    registration, the hackathon, graduation), busy in term time, each thing said once."""
    me, rafael, leah, jordan, achen, sam, ella = (p(k) for k in ("me", "rafael", "leah", "jordan", "achen", "sam",
                                                                  "ella"))
    everyone = [me, rafael, leah, jordan, achen, sam, ella]
    life.space("cs26", "Lakeshore CS '26", everyone)
    rng, talk = life.rng("cs26"), life.talk("cs26")
    dated = {
        date(2024, 10, 8): ("12:20", [(leah, "anyone else's internship interview this week?"), (achen, "thursday, nervous"),
                                   (me, "you'll be great")]),
        date(2024, 11, 1): ("16:05", [(achen, "course registration opens monday at 7am"), (leah, "setting three alarms")]),
        date(2025, 2, 14): ("13:40", [(sam, "who's going to the hackathon"), (jordan, "me"),
                                   (me, "maybe, if I finish my lab")]),
        date(2025, 4, 4): ("17:25", [(jordan, "registration monday, who's taking distributed systems?"), (me, "me!"),
                                  (achen, "me too")]),
        date(2025, 9, 9): ("11:10", [(me, "lost a blue water bottle in Hollis 110"), (sam, "it's at the front desk")]),
        date(2025, 10, 30): ("10:50", [(jordan, "did the advising form change?"), (leah, "yes, it's online now")]),
        date(2025, 10, 31): ("15:30", [(ella, "spring registration opens monday at 7"), (rafael, "capstone, here we come")]),
        date(2026, 2, 3): ("09:40", [(leah, "reminder: apply to graduate by the 15th"), (me, "done!"),
                                  (jordan, "doing it now")]),
        date(2026, 4, 14): ("12:10", [(rafael, "the senior photo is friday at noon on the quad"), (ella, "what do we wear"),
                                   (leah, "blue")]),
        date(2026, 4, 20): ("08:30", [(leah, "graduation tickets came out"), (jordan, "six each!"),
                                   (me, "my abuela is so excited")]),
        date(2026, 5, 16): ("17:45", [(ella, "WE GRADUATED"), (sam, "class of 2026!!"), (me, "love you all")]),
    }
    for day, (hhmm, lines) in dated.items():
        life.chat("cs26", at(day, hhmm), lines)

    def food(day):
        said = talk.pick([f"free {food} in {place}, {why}" for food in FOODS for place in FOOD_PLACES
                          for why in FOOD_WHY])
        a, b, c = talk.rng.sample(everyone, 3)
        replies = CS26_RUN + (["😭 in class"] if day.weekday() < 5 else [])
        return said and [(a, said), (b, talk.rng.choice(replies)), (c, talk.rng.choice(replies))]

    def printers(_day):
        building = talk.rng.choice(BUILDINGS)
        said = talk.pick([f"the printers in {building} are down again", f"printer in {building} is out of toner"])
        a, b = talk.rng.sample(everyone, 2)
        other = talk.rng.choice([x for x in BUILDINGS if x != building])
        return said and [(a, said), (b, talk.rng.choice(["ugh", "classic", "😩", f"use the ones in {other}"]))]

    def room(_day):
        said = talk.pick([ask.format(r) for r in ROOMS for ask in STUDY_ROOMS])
        a, b = talk.rng.sample(everyone, 2)
        return said and [(a, said), (b, talk.rng.choice(["mine!", "omw", "🙏", "taking it"]))]

    def campus(day):
        said = talk.pick([line for line, (_replies, when) in CLASS_LIFE.items() if when(day)])
        a, b = talk.rng.sample(everyone, 2)
        return said and [(a, said), (b, talk.rng.choice(CLASS_LIFE[said][0]))]

    def event(_day):  # each event once, asked about or announced
        left = [e for e in CS26_EVENTS if f"{e} is tonight, come" not in talk.said
                and f"who's going to {e} tonight?" not in talk.said]
        if not left:
            return None
        e = talk.rng.choice(left)
        said = talk.rng.choice([f"{e} is tonight, come", f"who's going to {e} tonight?"])
        a, b, c = talk.rng.sample(everyone, 3)
        replies = ["me", "🙋", "maybe", "can't", "yes", "in"]
        return [(a, said), (b, talk.rng.choice(replies)), (c, talk.rng.choice(replies))]

    for day in days(date(2024, 8, 26), date(2026, 5, 20)):
        school = in_term(day)
        if day not in dated and rng.random() < (0.25 if school else 0.05):
            lines = talk.one(day, [food, food, printers, room, campus, campus, event] if school else [campus],
                             CS26_EVERY)
            if lines:
                life.chat("cs26", at(day, f"{rng.randint(9, 21):02d}:{rng.randint(0, 59):02d}"), lines)


def write(life: Life) -> None:
    chatgpt(life)
    lecture_notes(life)
    routine_mail(life)
    family_calls(life)
    theo_chat(life)
    class_of_2026(life)
