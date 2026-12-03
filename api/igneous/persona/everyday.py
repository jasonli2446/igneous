"""Everything between the storylines: family and friends, the apartment, the climbing club, the bank, deliveries
and newsletters, where Mira's phone saw her each day, what she searched, watched and browsed, and the odd question
to ChatGPT or Gemini. Most of it belongs to no thread, which is what makes the threads stand out.
"""
from datetime import date, timedelta

from igneous.persona import work
from igneous.persona.cast import (
    FALL_2024,
    FALL_2025,
    FIRST_DAY,
    ICELAND,
    LAKESHORE,
    LAST_DAY,
    LISBON,
    ME,
    MOVE_OUT,
    TERMS,
    THEO_LEAVES,
    at,
    days,
    finals,
    midterms,
    p,
    term,
)
from igneous.persona.life import Life, PageVisit, Prompt, Task, TaskList, turns

BANK = ("Lakeshore Credit Union", "alerts@lakeshorecu.example.com")
PARCEL = ("QuickParcel", "updates@quickparcel.example.com")
TRANSIT = ("Port Avalon Transit", "alerts@pat.example.org")
PHONE = ("Lumen Mobile", "billing@lumenmobile.example.com")
WATERSHED = ("The Watershed Weekly", "newsletter@watershedweekly.example.org")
GYM = ("Boulder Barn", "news@boulderbarn.example.com")
DEALS = ("Atlantica Air", "deals@atlantica-air.example.com")
CAREERS = ("Lakeshore Career Center", f"careers@{LAKESHORE}")
CLUB = ("Lakeshore Climbing Club", f"climbing-club@{LAKESHORE}")

HOLIDAYS = [(date(2024, 11, 27), date(2024, 12, 1)), (date(2024, 12, 20), date(2025, 1, 5)),
            (date(2025, 11, 26), date(2025, 11, 30)), (date(2025, 12, 19), date(2026, 1, 4))]


def away(day: date) -> str | None:
    """Where Mira is when not in Port Avalon: a trip, or her parents' for the holidays."""
    if LISBON[0] < day <= LISBON[1]:
        return "lisbon"
    if ICELAND[0] < day <= ICELAND[1]:
        return "iceland"
    if any(a <= day <= b for a, b in HOLIDAYS):
        return "parents"
    return None


def d(y: int, m: int, day: int) -> date:
    return date(y, m, day)


# ---- people ----

FAMILY = [
    (d(2024, 8, 25), "mom", "Moving in", "Mija, did the move go okay? Send a picture of the new apartment. Dad says "
     "the bike rack is in the garage if you want it.", "All moved in! Dana already put plants everywhere. I'll get "
     "the bike rack at Thanksgiving."),
    (d(2024, 9, 22), "mom", "Abuela's birthday", "Don't forget Abuela turns 80 on Saturday. Call her in the morning, "
     "she goes to mass at 11.", "I'll call at 9. Should I send flowers?"),
    (d(2024, 10, 20), "dad", "Car registration", "Your car registration renews in November. I sent the form to the "
     "house; I'll mail it to you with the insurance card.", "Thanks Dad. I'll do it online if that's easier."),
    (d(2024, 11, 18), "mom", "Thanksgiving", "Are you coming Wednesday or Thursday? Nico gets in Wednesday night.",
     "Wednesday afternoon, the 3:10 train. Can someone pick me up?"),
    (d(2024, 12, 6), "mom", "Proud of you", "Dad told me about the Northwind job! Your first real engineering job. "
     "We're so proud.", "Thank you Mom! It's part-time to start but they build boats that test lake water, it's "
     "perfect."),
    (d(2025, 1, 26), "dad", "First week at work", "How was the first week at Northwind?", "Great! My mentor Priya "
     "is so smart and I already shipped a small fix."),
    (d(2025, 3, 3), "mom", "Lisbon", "Send me the name of the guesthouse in Lisbon so I can stop worrying.",
     "Casa Lumen Guesthouse, Rua do Vale 14. I'll text when we land."),
    (d(2025, 4, 27), "nico", "Your app", "Saw Tidepool on the Port Avalon forum. My little sister, the civic hacker.",
     "Haha thank you. It only texted 12 people so far."),
    (d(2025, 5, 18), "mom", "Summer", "Are you coming home before the internship starts?", "Just for a long weekend, "
     "May 23-26."),
    (d(2025, 7, 20), "dad", "Wedding Saturday", "Cousin Lucas's wedding is Saturday the 26th in Riverton. You're "
     "coming Friday night?", "Yes, I took Friday off. See you then."),
    (d(2025, 9, 7), "mom", "Senior year", "Last first day of school! How are your classes?", "Distributed systems "
     "is hard but fun. I'm in a group with Jordan and Alex."),
    (d(2025, 11, 12), "nico", "Thanksgiving pickup", "I can pick you up from the train Wednesday. 3:10 again?",
     "3:10, yes. Thank you!"),
    (d(2026, 1, 18), "mom", "Last semester", "Last semester! What's the capstone about?", "A live map of the harbor "
     "shuttle. Adeyemi is our advisor again."),
    (d(2026, 3, 9), "mom", "!!!", "Dad said you have news?", "Northwind offered me a full-time job starting in July! "
     "I'm accepting it."),
    (d(2026, 4, 21), "dad", "Graduation tickets", "How many tickets do we get for graduation? Abuela wants to come.",
     "Six! Abuela, you, Mom, Nico, Tía Rosa and one spare."),
    (d(2026, 5, 17), "mom", "Yesterday", "I'm still crying. Our graduate! The photos are in the shared album.",
     "Thank you for coming, all of you. Best day."),
    (d(2026, 6, 3), "mom", "Iceland", "Be careful driving in Iceland. Do they drive on the right?", "On the right, "
     "and Theo is a very careful driver. I'll send pictures."),
    (d(2026, 7, 12), "dad", "New apartment", "How's the new place on Pier Rd?", "Tiny but I can walk to work. "
     "Come see it in August."),
    (d(2026, 9, 20), "mom", "Visit", "Can we visit October 10? Dad wants to see the boats.", "Yes! I'll ask Jonah "
     "if we can see a Heron up close."),
]


def family(life: Life) -> None:
    rng = life.rng("family")
    for day, who, subject, body, reply in FAMILY:
        sender = p(who)
        cc = [p("dad")] if who == "mom" and rng.random() < 0.3 else []
        t = at(day, f"{rng.randint(8, 21):02d}:{rng.randint(0, 59):02d}")
        sign = {"mom": "Love, Mom", "dad": "Dad", "nico": "N"}[who]
        life.thread(subject, [(t, sender, [ME], f"{body}\n\n{sign}", cc),
                              (t + timedelta(hours=rng.randint(1, 20)), ME, [sender], reply + "\n\nMira", cc)])


def apartment(life: Life) -> None:
    greg, dana = p("greg"), p("dana")
    personal = ("Dana Kimura", "dana.kimura@inbox.example.net")
    life.thread("Heater in unit 2", [
        (at(d(2024, 11, 4), "08:20"), ME, [greg], "Hi Greg,\n\nThe heater in unit 2 at 418 Linden stopped working "
         "last night. Could someone look at it this week?\n\nMira Castellanos", [dana]),
        (at(d(2024, 11, 4), "11:05"), greg, [ME], "Hi Mira, a technician will come Wednesday between 10 and 2. Leave "
         "the thermostat on.\n\nGreg Ferris, Linden Properties", [dana]),
        (at(d(2024, 11, 6), "15:30"), dana, [greg, ME], "Fixed, thank you Greg!"),
    ])
    life.thread("Lease renewal, 418 Linden Ave unit 2", [
        (at(d(2025, 4, 2), "10:00"), greg, [ME, personal], "Hi Mira and Dana,\n\nYour lease ends July 31. I can "
         "renew it for another year at $1,480 a month (up from $1,420). Let me know by May 1.\n\nGreg"),
        (at(d(2025, 4, 3), "19:12"), personal, [greg, ME], "Hi Greg, we'd like to renew. Can we sign before "
         "finals?\n\nDana"),
        (at(d(2025, 4, 4), "09:00"), greg, [personal, ME], "Of course, I'll send the papers this week."),
    ])
    life.thread("Move-out, 418 Linden Ave unit 2", [
        (at(d(2026, 5, 26), "09:40"), personal, [greg, ME], "Hi Greg,\n\nWe'll move out on July 31 as the lease says. "
         "When can we do the walkthrough?\n\nDana"),
        (at(d(2026, 5, 26), "14:15"), greg, [personal, ME], "July 31 at 10am works. Thanks for being great "
         "tenants.\n\nGreg"),
    ])
    life.thread("Porto next spring?", [
        (at(d(2025, 9, 15), "21:00"), personal, [ME, p("sofia")], "Following up on the chat: Porto over spring break "
         "2026? I looked at flights already."),
        (at(d(2025, 9, 15), "21:40"), p("sofia"), [personal, ME], "I can't, it's my thesis semester. Next year!"),
    ])
    life.doc("Personal/apartment/lease-renewal-2025-notes.md", at(d(2025, 4, 10), "20:00"),
             "# Lease renewal 2025\n\n418 Linden Ave unit 2, Aug 1 2025 - Jul 31 2026, $1,480/month, split 50/50 "
             "with Dana. Signed April 9.\n")
    life.doc("Personal/apartment/move-out-checklist.md", at(d(2026, 7, 28), "21:00"),
             "# Move-out checklist\n\n- patch nail holes\n- clean oven\n- return keys to Greg July 31, 10am\n- "
             "forward mail to 8 Pier Rd, Pier Lofts #4\n")


# When a line can be said: each takes the day.
def anytime(_day: date) -> bool:
    return True


def in_term(day: date) -> bool:
    return term(day) is not None


def school_day(day: date) -> bool:
    return day.weekday() < 5 and term(day) is not None


def months(*which: int):
    return lambda day: day.month in which


def field_season(day: date) -> bool:  # Dana samples the lake and its creeks from April to November
    return 4 <= day.month <= 11


def settled_in(day: date) -> bool:  # a school day two weeks or more into a term, when its groups have formed
    return school_day(day) and (day - term(day).start).days >= 14


# The words of a shared apartment's small talk. A line of three words or more is said once (life.Talk), so what
# recurs (groceries, dinner, the plants) comes back with something new to say. Each line comes with the replies that
# fit it, and only when it can be said: in term time, in its season, by whoever it is about.
STORES = ["the co-op", "the market", "the corner store", "the bodega on Linden", "the big grocery store",
          "the Asian grocery", "the grocery store by campus"]
GROCERY_ASKS = {"at {}, need anything?": anytime, "I'm at {} right now, list?": anytime,
                "{} run, anything for you?": anytime, "stopping at {} on the way home, need anything?": anytime,
                "heading to {} in 10, need anything?": anytime, "going to {} after class, want anything?": school_day}
GROCERIES = ["eggs", "oat milk", "limes", "rice", "cilantro", "tortillas", "coffee", "bread", "spinach", "onions",
             "garlic", "lemons", "yogurt", "tofu", "black beans", "bananas", "apples", "cheddar", "pasta",
             "tomatoes", "avocados", "chicken thighs", "frozen dumplings", "hot sauce"]
GOT_IT = ["got it", "on it", "👍", "ok!", "will do", "noted", "sure"]
DISHES = ["arroz con pollo", "black bean soup", "veggie curry", "pozole", "shakshuka", "a frittata", "fried rice",
          "lentil stew", "tacos", "pad thai", "mac and cheese", "chili", "dumplings", "pupusas", "pesto pasta",
          "ramen", "enchiladas", "a stir fry", "risotto", "empanadas", "tamales", "gumbo", "paella", "chicken soup"]
DISH_ASKS = ["I'm making {}, want some?", "{} tonight, there's extra", "making {} for dinner, you in?"]
YES = ["always", "yes please", "obviously", "yes!!", "omg yes", "🙏", "in", "please"]
OH = ["oh no", "nooo", "😬", "ugh", "🥲"]
NICE = ["yay", "nice!!", "love that", "ooh", "🎉", "!!!", "amazing"]
GREEN = [*NICE, "🌱"]
# The plants: each line once, none contradicting another whatever their order, in its season.
PLANT_NEWS = {"the pothos has a new leaf": (GREEN, anytime),
              "the monstera has a new leaf, it's huge": (GREEN, anytime),
              "the snake plant needs a bigger pot": (["there's one in the closet", "I'll get one saturday"], anytime),
              "the fern looks thirsty, did anyone water it?": (["oops, on it", "watering it now"], anytime),
              "the basil on the balcony got aphids": (OH, months(6, 7, 8, 9)),
              "the mint is taking over the balcony": (["mojitos?", "let it"], months(6, 7, 8, 9)),
              "the peace lily is flowering": (GREEN, anytime),
              "the spider plant has babies, want one for your desk?": (["yes please", "obviously"], anytime),
              "the cactus is flowering!!": (GREEN, months(4, 5, 6)),
              "turned the rosemary, it was leaning toward the window": (["👍", "good call"], anytime),
              "the tomato seedlings are up": (GREEN, months(4, 5)),
              "the cilantro bolted again": (OH, months(6, 7, 8)),
              "first tomato from the balcony!!": (GREEN, months(7, 8, 9)),
              "brought the basil in, it's getting cold": (["good call", "👍"], months(10, 11)),
              "the monstera is touching the ceiling": (["we need a taller apartment", "lol"], anytime),
              "the pothos is taking over the bookshelf": (["let it", "lol"], anytime),
              "the peace lily is drooping again": (["watering it now", "oops, my turn"], anytime),
              "repotted the snake plant, it looks so happy": (GREEN, anytime),
              "the fern is shedding everywhere": (["ugh", "it's so dramatic"], months(12, 1, 2)),
              "the herbs on the windowsill made it through winter": (GREEN, months(3, 4))}
SITES = ["the creek", "the north beach", "the marsh", "the outfall", "the boardwalk", "the river mouth", "the harbor"]
RESULTS = {"came back clean": NICE, "were a little high": OH, "were way over": OH, "came back normal": NICE}
# Why someone is home late: who can say it ("me", "dana" or "either") and when.
REASONS = {"lab ran over": ("either", school_day), "study group": ("either", settled_in),
           "office hours": ("either", school_day), "group project meeting": ("me", settled_in),
           "library till close": ("either", school_day), "a review session": ("me", lambda day: finals(day)),
           "a career fair": ("me", lambda day: school_day(day) and day.month in (2, 9, 10)),
           "a seminar talk": ("dana", school_day), "the printer queue was a disaster": ("me", school_day),
           "work thing": ("me", lambda day: work.shift(day) is not None),
           "climbing after work": ("me", lambda day: day.weekday() == 1 and work.shift(day) is not None),
           "the bus is late again": ("either", anytime), "a club meeting": ("either", school_day),
           "dinner with Sofia": ("either", anytime),
           "field day ran long": ("dana", lambda day: day.weekday() < 5 and field_season(day))}
LATE_ASKS = ["home late tonight, {}", "won't be home till 10, {}"]
LATE_OK = ["ok!", "👍", "noted", "see you later", "I'll leave the light on", "save you some dinner?"]
SHOWS = ["something with boats", "the one about the lighthouse keeper", "a documentary", "the heist one",
         "anything funny", "a horror movie, I dare you", "an old musical", "the cooking competition",
         "a nature documentary", "the one with the talking dog", "a mystery", "the sequel we said we'd never watch",
         "a romcom", "the animated one", "the courtroom drama"]
CHORES = {"trash goes out tonight, your turn": ["on it", "ugh fine", "👍"],
          "can you grab toilet paper on the way home": ["on it", "will do", "👍"],
          "the smoke alarm is chirping again": ["I'll get a battery", "ugh"],
          "dishwasher is clean if you want to unload": ["on it", "👍"],
          "I mopped, don't walk in the kitchen": ["lol ok", "thank you!"],
          "recycling is tomorrow morning": ["👍", "noted"],
          "who left the stove on": ["oops, my bad", "not me!!"],
          "the bathroom fan is making that noise again": ["ugh", "I'll tell Greg"],
          "can we deep clean saturday": ["yes, after brunch", "deal"],
          "I bought a new shower curtain": ["thank you!", "finally"],
          "we're out of dish soap": ["I'll grab some", "on my list"],
          "the fridge door was open all afternoon": ["oops, my bad", "not me!!"],
          "your laundry is in the dryer": ["thank you!", "oops, getting it"],
          "can you move your bike out of the hall": ["sorry! moving it", "on it"],
          "the sink is clogged again": ["ugh, I'll get the plunger", "I'll tell Greg"],
          "I defrosted the freezer": ["thank you!!", "hero"],
          "we need lightbulbs for the hallway": ["I'll grab some", "on my list"],
          "the mailbox key is on the hook": ["👍", "got it"],
          "someone keeps parking in our spot": ["ugh", "leave a note?"],
          "I fixed the wobbly table": ["hero", "thank you!!"],
          "the bathroom window won't close": ["I'll tell Greg", "ugh"],
          "we're out of coffee filters": ["I'll grab some", "emergency"],
          "I took out the compost": ["thank you!", "🙏"],
          "paid the internet bill, you owe me $30": ["sending now", "on it"],
          "the radiator is clanking again": ["ugh", "it does that"]}
PARCELS = ["it's a lamp", "it's books", "it's my new hiking boots", "it's a rug", "it's my sister's birthday present",
           "it's plant pots", "it's a printer", "it's yarn, don't judge", "it's a kettle", "it's my lab goggles",
           "it's a frame for the poster", "it's a desk chair", "it's a rain jacket", "it's seeds", "it's a tent"]
SIGN = ["sure", "will do", "👍", "ok!", "got it", "I'll be home"]
# Plans for the weekend (made Wednesday to Friday): the replies, when, and whether only housemates make them.
OUTINGS = {"farmers market saturday morning?": (YES, months(5, 6, 7, 8, 9, 10), False),
           "brunch sunday? the place with the waffles": (YES, anytime, False),
           "want to walk the pier after dinner?": (YES, months(5, 6, 7, 8, 9), True),
           "beach day if it stays warm?": (YES, months(6, 7, 8), False),
           "thrift store run saturday?": (YES, anytime, False),
           "game night at Sofia's friday": (YES, anytime, False),
           "should we have people over saturday?": (YES, anytime, True),
           "bike ride to the lighthouse sunday?": (YES, months(4, 5, 6, 7, 8, 9, 10), False),
           "pottery class has two spots saturday": (YES, anytime, False),
           "let's make dumplings sunday": (YES, anytime, True),
           "hike at the bluffs saturday?": (YES, months(4, 5, 6, 7, 8, 9, 10, 11), False),
           "night market is back this weekend": (YES, months(5, 6, 7, 8, 9), False),
           "museum is free on sunday": (YES, anytime, False),
           "picnic in the park saturday?": (YES, months(5, 6, 7, 8, 9), False),
           "let's finally hang the shelves this weekend": (["yes, I'll find the drill", "deal"], anytime, True),
           "karaoke friday? the union has a night": (YES, in_term, False)}
# School: who says it, the replies, when.
STUDY = {"I have a midterm tomorrow, wish me luck": ("either", ["good luck!!", "you got this", "🍀"], midterms),
         "pulling a late one at the library": ("either", ["bring snacks", "🫡", "good luck"], in_term),
         "my lab report is due at midnight": ("me", ["you got this", "🫡"],
                                              lambda day: term(day) in (FALL_2024, FALL_2025)),
         "finished my problem set!!": ("me", NICE, in_term),
         "I think I bombed that quiz": ("either", ["I'm sure it was fine", "🫂"], in_term),
         "final exam is at 8am, why": ("either", ["who schedules that", "😭", "good luck!!"], finals),
         "my group finally met": ("me", ["finally", "🎉"], in_term),
         "office hours were packed today": ("me", ["everyone's stressed", "rip"], school_day),
         "I got an A on the paper!!": ("either", NICE, in_term),
         "reading for three classes tonight": ("me", ["🫂", "tea?"], in_term),
         "my professor cancelled class 🙌": ("either", ["free afternoon!", "🙌"], school_day),
         "presentation went fine!": ("either", NICE, in_term),
         "statistics is melting my brain": ("me", ["you'll get it", "🫂"], lambda day: term(day) == FALL_2024),
         "writing my essay in the kitchen if you need me": ("me", ["I'll be quiet", "👍"], in_term),
         "exam room changed last minute": ("either", ["ugh", "classic"], lambda day: midterms(day) or finals(day))}
DANA_NEWS = {"my advisor liked my thesis outline": (NICE, lambda day: day.year == 2025),
             "field station had a snake today": (["nope", "😳"], months(5, 6, 7, 8, 9)),
             "I adopted another plant, sorry": (["we're out of windowsill", "lol"], lambda day: day < MOVE_OUT),
             "my sister is visiting next weekend": (["yay", "I'll clean the bathroom"], anytime),
             "the lab freezer died, we lost samples": (OH, anytime),
             "I'm presenting at lab meeting friday": (["you'll be great", "good luck!!"],
                                                      lambda day: day.weekday() < 3 and in_term(day)),
             "found a loon nest on the transect": (["!!!", "pics?"], months(5, 6, 7)),
             "my waders have a hole": (["oh no", "duct tape?"], field_season),
             "seminar speaker was amazing today": (["what about?", "nice!!"], school_day),
             "the van broke down at the marsh": (["oh no", "are you ok??"], field_season),
             "my map made it into the city report": (NICE, anytime),
             "I'm TAing the intro lab next semester": (NICE, lambda day: d(2025, 9, 1) <= day <= d(2025, 12, 1))}
# Once they live apart: the reply, and the days after the move it can be said on (from, until).
CATCH_UPS = {"how's work going?": ("busy but good", 14, 400), "coffee this weekend?": ("yes!", 7, 400),
             "saw your plants made it": ("barely, they hated the move", 3, 60),
             "I miss our kitchen": ("me too", 10, 400), "dinner at the market thursday?": ("yes please", 14, 400),
             "Greg says your mail still goes to Linden": ("oops, I'll forward it", 7, 90),
             "found your scarf in my boxes": ("I looked everywhere for it", 3, 60),
             "I walked past Linden today, felt weird": ("the end of an era", 14, 400),
             "how's the commute?": ("12 minutes", 7, 400),
             "do you still have my cast iron pan?": ("it's on my stove, sorry", 7, 120)}
# At most once in this many days, so the plants or the groceries never crowd out the rest.
HOME_EVERY = {"groceries": 5, "dinner": 4, "plants": 16, "samples": 12, "late": 5, "movie": 9, "chores": 5,
              "parcel": 12, "outing": 6, "study": 6, "news": 12}
APART_EVERY = {"catch_up": 10, "news": 20, "samples": 20, "outing": 20}


def roommate_chat(life: Life) -> None:
    """Mira and Dana's texts: what happened, on its day (moving in, the heater, the lease, birthdays, two job offers,
    graduation, moving out), and between those days the small talk of a shared apartment, never the same twice."""
    dana = p("dana")
    life.space("dm-dana", "", [ME, dana])
    rng, talk = life.rng("dm-dana"), life.talk("dm-dana")
    dated = {
        d(2024, 8, 19): ("16:10", [(dana, "keys are under the mat, I'm at the field station till 5"),
                                   (ME, "perfect, the movers come at 3")]),
        d(2024, 8, 24): ("11:20", [(ME, "where do you want the couch?"),
                                   (dana, "under the window, the plants get the corner")]),
        d(2024, 10, 4): ("21:05", [(dana, "waders are in my trunk for tomorrow"), (ME, "coffee at 7:20 then")]),
        d(2024, 11, 3): ("21:40", [(ME, "the heater just died, it's freezing in here"), (dana, "noooo"),
                                   (ME, "I'll email Greg first thing tomorrow")]),
        d(2024, 11, 4): ("11:30", [(ME, "landlord says the heater guy comes wednesday"), (dana, "finally")]),
        d(2024, 11, 6): ("15:40", [(dana, "heat's back!! the technician just left"), (ME, "🥲 thank you")]),
        d(2025, 3, 2): ("19:20", [(ME, "movie night? the space one Theo recommended"),
                                  (dana, "yes!! I'll make popcorn")]),
        d(2025, 4, 2): ("10:30", [(ME, "Greg wants $1,480 a month to renew"),
                                  (dana, "still cheaper than anything near campus"), (ME, "renew?"),
                                  (dana, "renew. I'll write him tomorrow")]),
        d(2025, 4, 9): ("18:10", [(dana, "signed the renewal, your turn"), (ME, "signed! one more year of basil")]),
        d(2025, 4, 14): ("08:05", [(dana, "happy birthday!! cake in the fridge, don't look"), (ME, "🥹")]),
        d(2025, 5, 6): ("16:40", [(ME, "poster session went great, a robotics company asked about our model"),
                                  (dana, "told you!!")]),
        d(2026, 3, 4): ("17:15", [(dana, "interview with Great Lakes Water Trust went well!"),
                                  (ME, "!!! tell me everything")]),
        d(2026, 3, 9): ("15:30", [(ME, "I got the full-time offer!!"), (dana, "!!!!! I knew it")]),
        d(2026, 3, 19): ("12:45", [(dana, "Great Lakes Water Trust offered me the field tech job!!"),
                                   (ME, "DANA. celebrating tonight")]),
        d(2026, 4, 14): ("07:50", [(dana, "happy 22nd!! dinner's on me tonight"), (ME, "🥹🥹")]),
        d(2026, 5, 16): ("19:30", [(dana, "we're graduates!!"), (ME, "best day, best people")]),
        d(2026, 7, 30): ("22:10", [(ME, "last night at Linden 😭"), (dana, "last arroz con pollo, I'm making it")]),
        d(2026, 7, 31): ("11:05", [(dana, "walkthrough done, Greg says we get the whole deposit back"), (ME, "🙌")]),
        d(2026, 8, 3): ("20:30", [(dana, "how's the studio?"), (ME, "tiny, but I can see the lake from bed")]),
    }
    for day, (hhmm, lines) in dated.items():
        life.chat("dm-dana", at(day, hhmm), lines)

    def either() -> list:
        return talk.rng.sample([ME, dana], 2)

    def by(first, who: str) -> bool:  # whether `first` may say a line `who` ("me", "dana", "either") says
        return who == "either" or (first == ME) == (who == "me")

    def rent(day):  # near a month's end: $1,420 a month, $1,480 from the renewal (August 2025); one message a month
        if day.day < 26 or day >= MOVE_OUT - timedelta(days=5):
            return None
        due = (day.replace(day=1) + timedelta(days=32)).replace(day=1)
        half = 740 if due >= d(2025, 8, 1) else 710
        said = talk.pick([[f"rent for {due:%B} is in, ${half}", f"paid my ${half} for {due:%B}",
                           f"{due:%B} rent sent, ${half}"][due.month % 3]])
        return said and turns(*either(), [said, talk.rng.choice(["same", "done!", "👍", "sent mine"])])

    def groceries(day):
        said = talk.pick([ask.format(store) for store in STORES for ask, when in GROCERY_ASKS.items() if when(day)])
        a, b, c = talk.rng.sample(GROCERIES, 3)
        return said and turns(*either(), [said, f"{a}, {b} and {c}", talk.rng.choice(GOT_IT)])

    def dinner(_day):
        said = talk.pick([ask.format(dish) for dish in DISHES for ask in DISH_ASKS])
        return said and turns(*either(), [said, talk.rng.choice(YES)])

    def plants(day):
        said = talk.pick([line for line, (_replies, when) in PLANT_NEWS.items() if when(day)])
        return said and turns(*either(), [said, talk.rng.choice(PLANT_NEWS[said][0])])

    def samples(day):
        results = {f"my water samples from {site} {what}": replies for site in SITES
                   for what, replies in RESULTS.items()}
        said = talk.pick(results) if field_season(day) else None
        return said and turns(dana, ME, [said, talk.rng.choice(results[said])])

    def late(day):
        first, second = either()
        said = talk.pick([ask.format(why) for why, (who, when) in REASONS.items() if by(first, who) and when(day)
                          for ask in LATE_ASKS])
        return said and turns(first, second, [said, talk.rng.choice(LATE_OK)])

    def movie(_day):
        said = talk.pick([f"movie night? {show}" for show in SHOWS])
        return said and turns(*either(), [said, talk.rng.choice(YES)])

    def chores(_day):
        said = talk.pick(CHORES)
        return said and turns(*either(), [said, talk.rng.choice(CHORES[said])])

    def parcel(_day):
        said = talk.pick([f"can you sign for my package? {what}" for what in PARCELS])
        return said and turns(*either(), [said, talk.rng.choice(SIGN)])

    def outing(day):
        home = day < MOVE_OUT
        said = talk.pick([line for line, (_replies, when, shared) in OUTINGS.items()
                          if when(day) and (home or not shared)]) if day.weekday() in (2, 3, 4) else None
        return said and turns(*either(), [said, talk.rng.choice(OUTINGS[said][0])])

    def study(day):
        first, second = either()
        said = talk.pick([line for line, (who, _replies, when) in STUDY.items() if by(first, who) and when(day)])
        return said and turns(first, second, [said, talk.rng.choice(STUDY[said][1])])

    def news(day):
        said = talk.pick([line for line, (_replies, when) in DANA_NEWS.items() if when(day)])
        return said and turns(dana, ME, [said, talk.rng.choice(DANA_NEWS[said][0])])

    def catch_up(day):
        since = (day - MOVE_OUT).days
        said = talk.pick([line for line, (_reply, first, last) in CATCH_UPS.items() if first <= since <= last])
        return said and turns(*either(), [said, CATCH_UPS[said][0]])

    home = [rent, groceries, groceries, dinner, dinner, plants, samples, late, movie, chores, chores, parcel, outing,
            study, news]
    apart = [catch_up, news, samples, outing]
    for day in days(FIRST_DAY, LAST_DAY):
        if day in dated or away(day) or rng.random() > (0.5 if day < MOVE_OUT else 0.25):
            continue
        lines = (talk.one(day, home, HOME_EVERY) if day < MOVE_OUT else talk.one(day, apart, APART_EVERY))
        if lines:
            life.chat("dm-dana", at(day, f"{rng.randint(9, 21):02d}:{rng.randint(0, 59):02d}"), lines)


WALLS = ["the cave", "the slab", "the overhang", "the prow", "the arete", "the comp wall"]
COLORS = ["purple", "orange", "teal", "black", "white", "pink", "yellow", "green", "blue", "red"]
HOLDS = ["heel hooks", "crimps", "slopers", "pinches", "one big dyno", "toe hooks", "mantles", "underclings"]
SESSION_ASKS = ["barn tonight at {}?", "climbing at {}?", "anyone at the barn at {}?", "{} at the barn, who's in?",
                "who's climbing tonight? I'll be there at {}", "heading to the barn at {}, come"]
RESTS = {"skin is gone, rest day": (["rest up", "😢"], anytime),
         "my forearms are fried, sitting tonight out": (["rest up", "😢"], anytime),
         "rolled my ankle on the slab, resting": (["feel better", "oh no"], anytime),
         "finger is taped, skipping tonight": (["feel better", "rest up"], anytime),
         "too many deadlines, next week": (["noooo", "next week then"], in_term),
         "shoulder is cranky, rest day": (["feel better", "rest up"], anytime),
         "sick, don't come near me": (["feel better", "😢"], anytime),
         "I have a lab till 9, go without me": (["noooo", "next time"], school_day)}
GYM_NEWS = {"anyone want to split a 10-punch pass": ["me!", "yes"],
            "the barn raised day passes to $22": ["ugh", "noooo", "rip"],
            "new chalk buckets by the cave": ["finally", "nice"],
            "yoga for climbers is back on sundays": ["👀", "I'm in"],
            "the barn is closed monday": ["noted", "👍"],
            "they replaced the slab mats finally": ["about time", "finally"],
            "route setting clinic next week, free": ["👀", "signing up"],
            "lost a brush by the cave, black handle": ["I'll look for it", "check the lost and found"],
            "the fan in the back works now": ["finally", "🙏"]}
CLIMB_YES = ["in", "yes", "omw", "maybe", "yes!!", "next time", "👍", "can't tonight"]
CLIMB_WOW = ["I'm scared", "😳", "on it", "say less", "trying it tonight", "nope", "👀"]
CLIMB_YAY = ["LET'S GO", "🎉", "huge", "!!!", "proud", "beast"]
CLIMB_EVERY = {"new_set": 14, "sent": 10, "rest": 21, "gym": 21}


def climbing(life: Life) -> None:
    """The climbing club: a chat with Sofia, Theo and Rafael, the club's list mail, and evenings at the gym. What
    happened is said on its day (the comps, the outdoor trips, Theo's last night before Chicago, his visit); the rest is
    the gym's small talk, never the same twice. After Theo moves, he climbs with them only on his visit."""
    sofia, theo, rafael = p("sofia"), p("theo"), p("rafael")
    life.space("climbing", "Lakeshore climbing", [ME, sofia, theo, rafael])
    rng, talk = life.rng("climbing"), life.talk("climbing")
    dated = {
        d(2024, 9, 3): ("12:40", [(sofia, "fall kickoff at the barn tonight, belay checks at 7"), (ME, "yes"),
                                  (theo, "I'll be there by 7:30")]),
        d(2024, 9, 21): ("15:10", [(sofia, "outdoor trip to the ledges in october?"), (theo, "if it's dry"),
                                   (ME, "yes please")]),
        d(2024, 10, 15): ("13:30", [(sofia, "club comp is Saturday, sign up by Thursday"), (rafael, "signed up"),
                                    (ME, "me too")]),
        d(2024, 10, 19): ("17:20", [(ME, "comp results are up, Sofia got second!!"), (theo, "SOFIA"),
                                    (rafael, "👑")]),
        d(2025, 3, 25): ("12:15", [(sofia, "spring comp in two weeks, who's in"), (rafael, "in"), (theo, "in"),
                                   (ME, "only if there's a slab round")]),
        d(2025, 7, 1): ("17:05", [(theo, "last session before Chicago, tonight?"), (ME, "wouldn't miss it"),
                                  (sofia, "bringing a cake to the barn")]),
        d(2025, 9, 16): ("13:05", [(theo, "Chicago gyms are so crowded, I miss the barn"), (sofia, "come back!!")]),
        d(2025, 10, 4): ("16:30", [(sofia, "ledges trip saturday the 11th, forecast is dry"), (rafael, "I'll drive"),
                                   (ME, "bringing the crash pad")]),
        d(2025, 10, 18): ("14:20", [(theo, "back at the barn for one day!!"), (ME, "THEO"),
                                    (sofia, "we'll be there at 2")]),
        d(2026, 4, 11): ("15:45", [(ME, "Sofia defended her thesis yesterday, climbing to celebrate?"),
                                   (rafael, "obviously"), (sofia, "first round is on me")]),
        d(2026, 5, 9): ("13:10", [(sofia, "last climb before graduation, saturday?"), (rafael, "yes"),
                                  (ME, "I'll bring the chalk bag Theo left here")]),
    }
    for day, (hhmm, lines) in dated.items():
        life.chat("climbing", at(day, hhmm), lines)

    def climbers(day) -> list:
        return [ME, sofia, rafael] + ([theo] if day < THEO_LEAVES else [])

    def session(day):
        said = talk.pick([ask.format(t) for t in ("6", "6:30", "7", "7:30", "8") for ask in SESSION_ASKS])
        a, b, c = talk.rng.sample(climbers(day), 3)
        return said and [(a, said), (b, talk.rng.choice(CLIMB_YES)), (c, talk.rng.choice(CLIMB_YES))]

    def new_set(day):
        said = talk.pick([f"new set on {wall}, there's {'an' if color[0] in 'aeiou' else 'a'} {color} V{grade} "
                          f"that's all {holds}" for wall in WALLS for color in COLORS for grade in range(2, 7)
                          for holds in HOLDS])
        a, b = talk.rng.sample(climbers(day), 2)
        return said and [(a, said), (b, talk.rng.choice(CLIMB_WOW))]

    def sent(day):
        said = talk.pick([f"finally sent the {color} V{grade}!!" for color in COLORS for grade in range(2, 7)])
        a, b = talk.rng.sample(climbers(day), 2)
        return said and [(a, said), (b, talk.rng.choice(CLIMB_YAY))]

    def rest(day):
        said = talk.pick([line for line, (_replies, when) in RESTS.items() if when(day)])
        a, b = talk.rng.sample(climbers(day), 2)
        return said and [(a, said), (b, talk.rng.choice(RESTS[said][0]))]

    def gym(day):
        said = talk.pick(GYM_NEWS)
        a, b = talk.rng.sample(climbers(day), 2)
        return said and [(a, said), (b, talk.rng.choice(GYM_NEWS[said]))]

    for day in days(FIRST_DAY, LAST_DAY, "TS"):
        if away(day) or rng.random() < 0.4:
            continue
        if rng.random() < 0.55 and day not in dated:
            lines = talk.one(day, [session, session, new_set, sent, rest, gym], CLIMB_EVERY)
            if lines:
                life.chat("climbing", at(day, f"{rng.randint(12, 18):02d}:{rng.randint(0, 59):02d}"), lines)
        life.visit("gym", at(day, "19:05" if day.weekday() == 1 else "14:10"), rng.randint(80, 140))
    month = d(2024, 9, 1)
    topics = ["Fall kickoff and belay checks", "Club comp this Saturday", "Outdoor trip sign-ups", "Dues for the "
              "semester", "Route-setting clinic", "End-of-semester social"]
    while month <= d(2026, 5, 1):
        if month.month not in (6, 7, 8, 1):
            t = at(month + timedelta(days=rng.randint(2, 20)), "12:00")
            life.mail(t, CLUB, [ME], f"[Climbing Club] {rng.choice(topics)}",
                      "Hi climbers,\n\nDetails in the club calendar. See you at Boulder Barn!\n\nLakeshore Climbing "
                      "Club officers\n\nTo unsubscribe from this list, reply with UNSUBSCRIBE.",
                      headers={"Precedence": "list", "List-Id": f"<climbing-club.{LAKESHORE}>"})
        month = (month.replace(day=1) + timedelta(days=32)).replace(day=1)


def friends(life: Life) -> None:
    theo, sofia = p("theo"), p("sofia")
    life.thread("Chicago this weekend?", [
        (at(d(2025, 7, 7), "20:10"), theo, [ME], "I started at Brightline! Come visit Chicago this weekend? The "
         "couch is yours."),
        (at(d(2025, 7, 7), "21:00"), ME, [theo], "Congrats!! I can't this weekend (field trial wrap-up), but August?"),
    ])
    life.thread("Sofia's thesis talk", [
        (at(d(2026, 4, 6), "11:00"), sofia, [ME, p("dana")], "My honors thesis defense is Friday at 3 in Marsh 108. "
         "Moral support welcome, pastries provided."),
        (at(d(2026, 4, 6), "11:30"), ME, [sofia, p("dana")], "We'll be in the front row!"),
    ])


# ---- the machines' mail ----

def notifications(life: Life) -> None:
    rng = life.rng("notifications")
    month = d(2024, 8, 1)
    while month <= LAST_DAY:
        life.mail(at(month + timedelta(days=4), "05:30"), BANK, [ME], f"Your {month:%B} statement is ready",
                  f"Your Lakeshore Credit Union statement for {month:%B %Y} is ready in online banking.\n\nThis is an "
                  "automated message.")
        life.mail(at(month + timedelta(days=11), "06:00"), PHONE, [ME], f"Your Lumen Mobile bill for {month:%B}",
                  f"Your bill of $35.00 for {month:%B %Y} will be paid automatically on the 20th.")
        month = (month + timedelta(days=32)).replace(day=1)
    things = ["climbing shoes", "a USB-C hub", "a rain shell", "textbooks", "plant pots", "a desk lamp", "hiking socks",
              "a power bank", "coffee beans", "a birthday gift for Mom", "an EU plug adapter", "a sleep mask"]
    for day in days(FIRST_DAY, LAST_DAY):
        if away(day) or rng.random() > 0.035:
            continue
        thing = rng.choice(things)
        number = f"QP{rng.randint(10**9, 10**10 - 1)}"
        life.mail(at(day, f"{rng.randint(9, 19):02d}:{rng.randint(0, 59):02d}"), PARCEL, [ME],
                  f"Your package is out for delivery ({number})",
                  f"Your package ({thing}) is out for delivery today.\nTracking number {number}.")
    for day in days(FIRST_DAY, LAST_DAY, "MTWRF"):
        if rng.random() < 0.012:
            life.mail(at(day, "06:45"), TRANSIT, [ME], "Service alert: Route 4 Harbor detour",
                      "Route 4 Harbor is detoured around Front St due to construction. Expect 5-10 minute delays.")


def newsletters(life: Life) -> None:
    rng = life.rng("newsletters")
    unsub = {"List-Unsubscribe": "<https://lists.example.org/unsubscribe>"}
    stories = ["Algal bloom season starts early on Lake Erie's western basin", "What a warmer winter means for lake "
               "ice", "How cities test beach water, and why results take a day", "Volunteer monitors find microplastics "
               "in every sample", "Phosphorus runoff: the farm bill fight", "Inside a buoy that measures lake "
               "oxygen", "Swimmers want faster beach advisories"]
    for day in days(FIRST_DAY, LAST_DAY, "U"):
        life.mail(at(day, "07:00"), WATERSHED, [ME], f"The Watershed Weekly: {rng.choice(stories)}",
                  f"This week: {rng.choice(stories)}. Also: events, jobs, and a reader photo of the week.\n\n"
                  "You're receiving this because you subscribed. Unsubscribe or manage your preferences.",
                  headers=unsub)
    month = d(2024, 9, 1)
    while month <= LAST_DAY:
        life.mail(at(month + timedelta(days=rng.randint(0, 10)), "10:00"), GYM, [ME], "Boulder Barn: new sets and "
                  "member events", "New problems on the cave wall, yoga for climbers on Sundays, and the member "
                  "social on the 20th.\n\nUnsubscribe from these emails.", headers=unsub)
        life.mail(at(month + timedelta(days=rng.randint(11, 25)), "09:00"), DEALS, [ME], "Fares from $99: this "
                  "month's deals from Port Avalon", "Fly to Boston, Chicago, Reykjavik and Lisbon for less. Book by "
                  "Sunday.\n\nUnsubscribe | Manage preferences", headers=unsub)
        month = (month + timedelta(days=32)).replace(day=1)
    for t in TERMS:
        for day in days(t.start, t.end, "M"):
            life.mail(at(day, "08:00"), CAREERS, [ME], "This week at the Career Center",
                      "Resume reviews, employer info sessions and the spring career fair.\n\nManage your email "
                      "preferences.", headers={"Precedence": "bulk"})


# ---- where, what she looked up ----

def places(life: Life) -> None:
    """A day's visits: home, campus on some evenings, the coffee shop and market on weekends, the office on work
    days, her parents' over the holidays (lectures, trips, the gym and field days are added where they happen)."""
    rng = life.rng("places")
    for day in days(FIRST_DAY, LAST_DAY):
        where = away(day)
        if where in ("lisbon", "iceland"):
            continue
        home = "pierlofts" if day >= d(2026, 7, 31) else "home"
        if where == "parents":
            life.visit("parents", at(day, "09:00"), 13 * 60)
            continue
        life.visit(home, at(day, "06:30"), rng.randint(60, 120))
        if shift := work.shift(day):
            life.visit("northwind", at(day, "12:50" if shift == "part" else "08:55"), 310 if shift == "part" else 500)
        if school_day(day) and rng.random() < 0.3:
            life.visit("library", at(day, f"{rng.randint(15, 18)}:{rng.randint(10, 50)}"), rng.randint(60, 180))
        if day.weekday() >= 5:
            if rng.random() < 0.5:
                life.visit("coffee", at(day, f"{rng.randint(9, 11)}:{rng.randint(10, 50)}"), rng.randint(40, 120))
            if day.weekday() == 5 and rng.random() < 0.6:
                life.visit("market", at(day, f"{rng.randint(11, 13)}:{rng.randint(10, 50)}"), rng.randint(30, 80))
            if day.month in (6, 7, 8) and rng.random() < 0.4:
                life.visit("beach", at(day, "14:20"), rng.randint(90, 200))
        life.visit(home, at(day, f"{rng.randint(19, 21)}:{rng.randint(10, 50)}"), rng.randint(300, 600))


SEARCHES = ["weather port avalon", "arroz con pollo recipe", "how long to boil eggs", "best climbing shoes for "
            "beginners", "port avalon farmers market hours", "harbor street coffee hours", "python dataclass default "
            "factory", "postgres index on jsonb field", "git undo last commit", "how to fold a fitted sheet",
            "cheap flights from port avalon", "lake avalon water temperature", "roth ira for first job",
            "abuela birthday gift ideas", "how to write a cover letter software engineer", "pier lofts port avalon",
            "boulder barn hours", "electric bike rental port avalon", "go generics tutorial", "mqtt qos 1 vs 2",
            "protobuf oneof backwards compatibility", "kalman filter tutorial", "commencement lakeshore university"]
VIDEOS = [("Watched Raft consensus explained in 12 minutes", "Systems Simplified"),
          ("Watched How to heel hook (bouldering technique)", "Crux Coaching"),
          ("Watched Lisbon in 4 days: a budget guide", "Wander Cheap"),
          ("Watched Driving Iceland's Ring Road in June", "North Roads"),
          ("Watched Kalman filters, intuitively", "Signal & Noise"),
          ("Watched Easy arroz con pollo", "Cocina con Lupe"),
          ("Watched Why lakes turn green", "Freshwater Explained")]
PAGES = [("Lakeshore Canvas", "https://canvas.lakeshore.example.edu/courses"),
         ("mira-c/tidepool", "https://code.example.org/mira-c/tidepool"),
         ("Wavelink dashboard", "https://dash.northwind.example.com/fleet"),
         ("Beach advisories | City of Port Avalon", "https://www.portavalon.example.org/beaches/advisories"),
         ("The Watershed Weekly", "https://watershedweekly.example.org/latest"),
         ("Boulder Barn schedule", "https://boulderbarn.example.com/schedule"),
         ("Port Avalon Transit trip planner", "https://pat.example.org/plan"),
         ("Lakeshore Library catalog", "https://library.lakeshore.example.edu/search")]


def browsing(life: Life) -> None:
    rng = life.rng("browsing")
    for day in days(FIRST_DAY, LAST_DAY):
        zone = away(day) if away(day) in ("lisbon", "iceland") else "home"
        if rng.random() < 0.22:
            q = rng.choice(SEARCHES)
            life.search(at(day, f"{rng.randint(8, 23):02d}:{rng.randint(0, 59):02d}", zone), "Search",
                        f"Searched for {q}", "https://www.google.com/search?q=" + q.replace(" ", "+"))
        if rng.random() < 0.08:
            title, channel = rng.choice(VIDEOS)
            life.search(at(day, f"{rng.randint(19, 23):02d}:{rng.randint(0, 59):02d}", zone), "YouTube", title,
                        "https://www.youtube.com/watch?v=" + life.unique("video", title)[:11], channel)
        if rng.random() < 0.18 and zone == "home":
            for _ in range(rng.randint(1, 4)):
                title, url = rng.choice(PAGES)
                life.pages.append(PageVisit(at(day, f"{rng.randint(8, 23):02d}:{rng.randint(0, 59):02d}"), title, url))
    life.bookmarks += [("School", "Lakeshore Canvas", "https://canvas.lakeshore.example.edu/"),
                       ("School", "Lakeshore Library", "https://library.lakeshore.example.edu/"),
                       ("Work", "Wavelink dashboard", "https://dash.northwind.example.com/fleet"),
                       ("Work", "Northwind wiki", "https://wiki.northwind.example.com/"),
                       ("Tidepool", "Repository", "https://code.example.org/mira-c/tidepool"),
                       ("Tidepool", "City beach advisories", "https://www.portavalon.example.org/beaches/advisories"),
                       ("", "Boulder Barn", "https://boulderbarn.example.com/")]


ASIDES = [
    (d(2024, 9, 8), "Arroz con pollo for six", "Give me an arroz con pollo recipe for six people that I can make in "
     "one big pan.", "Brown 8 seasoned thighs, set aside. Soften onion, pepper and garlic with sofrito, toast 3 cups "
     "of rice with a spoon of tomato paste and sazón, add 4 1/2 cups of stock and the chicken, cover and cook 25 "
     "minutes on low. Peas and olives at the end."),
    (d(2024, 10, 13), "Budget for a student apartment", "I pay $710 rent and, since I quit my cafe job, have about $600 "
     "a month from savings and my parents for everything else. How should I budget it?", "Start from fixed costs "
     "(phone, transit), then set weekly caps for groceries and fun, and keep a small cushion for surprises until you "
     "have income again."),
    (d(2025, 1, 5), "Gift ideas for a mom who gardens", "Birthday gift ideas under $50 for my mom, who gardens and "
     "likes to cook.", "A Japanese hori-hori garden knife, a set of heirloom seeds she can't find locally, a "
     "herb-drying rack, or a cookbook organized by what's in season."),
    (d(2025, 8, 30), "Roth IRA basics", "I'm 21 with a part-time job. Should I open a Roth IRA?", "Probably yes, if "
     "you have earned income and a cushion: you pay tax now at a low rate, and qualified withdrawals in retirement "
     "are tax-free. Contributions (not earnings) can come out anytime, which makes it a flexible start."),
    (d(2025, 12, 28), "Writing a reference request", "How do I ask a professor for a reference for a full-time "
     "job?", "Ask early and specifically: name the role and deadline, remind them which course or project you "
     "did with them, attach your resume, and make it easy to say no."),
    (d(2026, 2, 22), "Practicing for a technical interview", "Give me three medium system design questions about "
     "telemetry pipelines to practice.", "1. Design ingestion for 10,000 buoys reporting every minute, with late and "
     "duplicate packets. 2. Design alerting that never fires twice for one reading. 3. Design storage that keeps a "
     "year of per-second data queryable by sensor and time."),
    (d(2026, 5, 4), "Graduation thank-you notes", "Help me write a short thank-you note to my advisor Ruth Adeyemi "
     "for four years of advice and the introduction that got me my job.", "Dear Professor Adeyemi, thank you for "
     "four years of advice, for pushing me toward problems I cared about, and for the introduction to Owen that "
     "became my first job. I hope to pay it forward. With gratitude, Mira."),
    (d(2026, 7, 26), "Moving checklist", "Checklist for moving out of a shared apartment and into a studio.",
     "Notify the landlord in writing, photograph the unit, schedule the walkthrough, forward mail, transfer "
     "utilities and internet, update your address with your bank and employer, and pack a first-night box."),
    (d(2026, 9, 27), "Explaining my job to my parents", "How do I explain what a telemetry pipeline is to my "
     "parents?", "Say the boats and buoys send tiny postcards every few seconds (where they are, how deep, how warm "
     "the water is); the pipeline is the post office that reads every postcard, files it, and rings a bell when "
     "one says something's wrong."),
]

GEMINI = [
    (d(2026, 1, 15), "Summarize the main points of a capstone project rubric with categories: design, process, "
     "demo, and report.", "<p>The rubric weighs four things: a sound <b>design</b> with tradeoffs, a visible "
     "<b>process</b> (planning, reviews, testing), a working <b>demo</b>, and a clear <b>report</b>.</p>"),
    (d(2026, 2, 5), "What should I bring to a hackathon-style demo day?", "<p>Your laptop and charger, a backup "
     "video of the demo, a one-page handout, and a story about who it's for.</p>"),
    (d(2026, 3, 18), "Iceland in June: how many hours of daylight?", "<p>Almost all of them: around 21 hours, and "
     "it never gets fully dark.</p>"),
    (d(2026, 6, 20), "Ideas for a housewarming in a tiny studio", "<p>Keep it to snacks and a short guest list, open "
     "the windows, and ask everyone to bring one thing for the walls.</p>"),
    (d(2026, 8, 14), "What is a good first-year budget for a $96,000 salary in a small Great Lakes city?",
     "<p>After taxes and retirement, roughly $5,000 a month: about $1,500 housing, $600 food, $300 transport, "
     "$500 savings and the rest for everything else.</p>"),
]


def asides(life: Life) -> None:
    rng = life.rng("asides")
    for day, title, q, a in ASIDES:
        t = at(day, f"{rng.randint(10, 23):02d}:{rng.randint(0, 59):02d}")
        life.ask(title, [(t, q), (t + timedelta(seconds=25), a)])
    for day, q, a in GEMINI:
        life.prompts.append(Prompt(at(day, f"{rng.randint(10, 22):02d}:{rng.randint(0, 59):02d}"), q, a))


def personal_docs(life: Life) -> None:
    life.doc("Personal/recipes/arroz-con-pollo.md", at(d(2024, 9, 8), "18:00"),
             "# Arroz con pollo (for 6)\n\n8 thighs, sofrito, 3 cups rice, 4 1/2 cups stock, sazón, peas, olives. "
             "25 min covered on low. Abuela adds a splash of beer.\n")
    life.doc("Personal/budget-2025.xlsx", at(d(2025, 1, 12), "16:00"), {"2025": [
        ["Month", "Income", "Rent", "Groceries", "Phone", "Fun", "Saved"],
        ["January", 1210, 710, 210, 35, 90, 165],
        ["February", 1680, 710, 230, 35, 120, 585],
        ["March", 1690, 710, 180, 35, 410, 355]]})
    life.doc("Personal/graduation-thank-you-list.md", at(d(2026, 5, 18), "20:30"),
             "# Thank-you notes\n\n- Professor Adeyemi (advisor, the Northwind intro)\n- Professor Kowalski "
             "(reference)\n- Priya (mentor)\n- Hannah Brooks (Tidepool pilot)\n- Mom, Dad, Nico, Abuela\n")
    life.doc("Climbing/training-plan.md", at(d(2025, 10, 2), "21:00"),
             "# Climbing plan, fall 2025\n\nTue: limit bouldering at Boulder Barn. Sat: volume + hangboard 3x10s.\n"
             "Goal: send the purple V4 on the cave wall before the club comp.\n")
    life.task_lists.append(TaskList("My Tasks", [
        Task("Renew car registration", at(d(2024, 10, 21), "09:00"), d(2024, 11, 15), at(d(2024, 11, 2), "11:00")),
        Task("Call Abuela", at(d(2024, 9, 22), "20:00"), d(2024, 9, 28), at(d(2024, 9, 28), "09:05")),
        Task("Sign lease renewal", at(d(2025, 4, 4), "09:30"), d(2025, 5, 1), at(d(2025, 4, 9), "18:00")),
        Task("Apply to graduate", at(d(2026, 2, 2), "08:00"), d(2026, 2, 15), at(d(2026, 2, 6), "14:00")),
        Task("Thank-you notes", at(d(2026, 5, 18), "20:35"), d(2026, 5, 31), at(d(2026, 5, 29), "19:00")),
        Task("Move to Pier Lofts", at(d(2026, 6, 25), "10:00"), d(2026, 7, 31), at(d(2026, 7, 31), "18:00")),
    ], tag="tasks.my-tasks"))


def write(life: Life) -> None:
    family(life)
    apartment(life)
    roommate_chat(life)
    climbing(life)
    friends(life)
    notifications(life)
    newsletters(life)
    places(life)
    browsing(life)
    asides(life)
    personal_docs(life)
