"""Every word the page sets around the figures (the figures carry their own labels and callouts). Typst markup:
*bold*, _italic_. Kept to the word budget in STORY.md; `python content.py` prints the counts."""

KICKER = "IGNEOUS"
TITLE = "A map of your life that shows its work"
TEAM = "Aadhav Bharadwaj · Joseph Falkenburg · Tara Girisaballa · Jason Li · Jessica Van Horne"
COURSE = "CSDS 395 Senior Project · Case Western Reserve University"
MENTOR = ""
OMIT_B = False  # True prints §4 without stand-in B (the Why panel) if it can't be captured

# What the AI model adds, measured by the teammate with the model key (HANDOFF.md, "With the AI model"). A value left
# None prints its sentence as a STAND-IN with blanks. MODEL_OMIT = True leaves these sentences out: a last resort,
# since the poster then shows nothing the model does.
MODEL = {
    "c_name": "Iceland Ring Road trip",      # §1: the name the model gives the Iceland chapter
    "judged": 919,      # §4: links the AI checker judged in the student's build (model on)
    "kept": 810,        # §4: of those, kept
    "dropped": 96,     # §4: dropped
    "to_check": 13,    # §4: left unsure, for you to check
    "key_result": "on the answer key it finds 13 of 14 chapters (2 twice) and places 11 of 12",  # §4: the answer-key result with the model on, e.g. "the answer key still finds 0 errors"
    "e_instance": "names Scott Neal and Tom Martin and the time, citing the reply",  # §6: what Ask's answer to the drawn question did, e.g. "names both, citing the reply"
    "e_full": 61,      # §6: answerable questions (of 70) whose answer cites the right email, Igneous
    "e_base": 52,      # §6: the same with meaning search alone
    "e_declined": 12,  # §6: unanswerable questions (of 12) Ask declined
}
MODEL_OMIT = False
QR_LABEL = "Code, docs and how to run it"
QR_URL = "github.com/jasonli2446/igneous"

LEAD_HEAD = "Your records already map your life"
LEAD_BODY = (
    "Email, chats, calendars and files each hold part of a life, and none knows the others. Igneous reads them all, "
    "read-only, from 16 sources into one *knowledge graph* on your own computer: dots for people, chapters and "
    "records; lines for how they relate.")
LEAD_QUESTION = (
    "*Our question:* can it be built with nothing configured, while each link says how it is known, cites the "
    "records behind it where it has them, and stays open to correction?")
LEAD_WHY = (
    "*Why now:* assistants are adding \u201cpersonal context\u201d inside one company's apps. This map spans all "
    "your apps and stays yours.")

HERO_HEAD = "One graph of a life, every line marked by how it is known"

S1_HEAD = "A chapter is a name your records keep using"
S1_BODY = (
    "Trips, classes, jobs and projects (the app's Projects) are found from names alone: a burst across record "
    "types, a recurring course code, or a project on your LinkedIn.")
S1_MODEL = "With an AI model, chapters get names too: the Iceland trip is \u201c{c_name}\u201d."
S1_RESULT = "*Against the answer key:* all 14 found, none twice · 12 of 12 placed · 0 errors in who took part."

S2_HEAD = "Two addresses never merge on a name alone"
S2_BODY = (
    "In your mail every namesake writes to you, so a shared name scores only 0.40: two addresses need a second, "
    "independent clue to pass 0.5.")
S2_KEY = "*Precision:* share of merges that are right. *Recall:* share of true pairs found. Lines: 95% intervals."

S3_HEAD = "Same records, same graph, however they arrive"
S3_BODY = (
    "Each node and link stores the records behind it, and one database rule decides what a deleted record takes. "
    "Inferred links publish together, in one transaction.")
S3_CHECKS = [
    ("One mailbox at a time = all at once", "6 Enron mailboxes"),
    ("A mailbox deleted = never added", "6 Enron mailboxes"),
    ("Killed mid-run, resumed = uninterrupted", "120,139 emails"),
    ("Two builds from scratch = identical", "synthetic student"),
    ("33 consistency checks: 0 violations", "120,139 emails"),
]

S4_HEAD = "Rules propose; records and AI check; you decide"
S4_BODY = (
    "In the synthetic student's build, records settled 26 \u201ctook part\u201d links with no model.")
S4_MODEL = (
    "With an AI model, the checker judged {judged} others: {kept} kept, {dropped} dropped, {to_check} left for you; "
    "{key_result}. Your corrections become its examples.")

S5_HEAD = "One rule decides what any AI may read"
S5_RULE = (
    "A hosted model or an AI assistant gets *text* only from sources you opt in, *names* only where those records "
    "give them, and of everything else only its *shape*: counts, dates, types.")
S5_BODY = "52 tests plant private records that must never come through."

S6_HEAD = "Graph links bring the answering email to the model"
S6_BODY = (
    "The graph adds each hit's replies, its thread and the same two people's emails within 14 days. An answer must "
    "cite what it read, or it is withheld.")
S6_RESULT = "*Overall:* the right email reaches the model for 64 of 70 questions, against 56 for meaning search alone."
S6_MODEL = (
    "*With an AI model:* its answer here {e_instance}. Over the 70, answers cite the right email for {e_full} "
    "({e_base} with meaning search alone); it declines {e_declined} of the 12 with no answer.")

FOOT = [
    ("How we measured",
     "A synthetic student, generated with an answer key and imported through the real importers. Public Enron mail: "
     "82 questions written by an AI model (70 answered word for word by an email, 12 with no answer); 228 identity "
     "pairs labelled by two AI models; 120,139 emails for scale. No real personal data appears here."),
    ("Prior work",
     "Thymeflow (CIKM 2016) built a local knowledge base from email, calendar and contacts. Igneous adds inferred "
     "chapters, record-level retraction, an AI checker and access for AI assistants."),
    ("Who built what",
     "Tara Girisaballa: foundation, evaluation · Jason Li: initial architecture, connectors, threads · Joseph Falkenburg: graph construction · "
     "Aadhav Bharadwaj: retrieval · Jessica Van Horne: explorer, Ask. A 17-stage pipeline, 15 tools for AI "
     "assistants; Python, PostgreSQL + pgvector, Next.js; 134 merged pull requests; 1,001 tests."),
]


def words(s: str) -> int:
    """Tokens with a letter or digit in them (a separator such as "·" or "=" is not a word)."""
    return sum(any(c.isalnum() for c in t) for t in s.replace("*", "").replace("_", "").split())


if __name__ == "__main__":
    g = {k: v for k, v in globals().items() if k.isupper()}
    total = 0
    for k, v in g.items():
        n = sum(words(a) + words(b) for a, b in v) if isinstance(v, list) else words(v)
        total += n
        print(f"{k:14s} {n:4d}")
    print(f"{'TOTAL':14s} {total:4d}")
