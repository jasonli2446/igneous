"""What you talk about with someone: the topics of your conversations with one person, recent first
(`GET /graph/node/{id}/topics`, the MCP tool `topics`).

The records are the person's conversations with you: messages whose class is conversation (graph/item_class.py) that
one of their identities (graph/identity.py) and one of yours both sent or received, the newest RECORDS of them (every
conversation of theirs while no source says who you are). Each record is the mean of its chunks' stored embeddings
(rag/embed.py: nothing is embedded again), as a unit vector, less a centre that takes out what it shares with
records about anything else. A chat day's centre is the mean of its conversation's days among these records (every day
of a chat names the same speakers, at the same kind of times) once the conversation has CONVERSATION_DAYS of them.
Any other record's, and a short conversation's, is its source's: the mean of SAMPLE of the source's records, each a
unit vector, drawn across the whole source (an email's "Subject:" line, a chat day's timestamps).

Records are clustered by average-linkage agglomeration on cosine similarity, until no two clusters are SIMILAR alike:
- the life threads (graph/threads.py) say what is one thing: the records in one thread (the message is part of it, or
  its group chat is and the message is from the thread's time, THREAD_MARGIN_DAYS either side) start as one cluster,
  and records of two different threads never join;
- two records of one group conversation (a group chat, a thread of three or more people) at most BOND_DAYS apart are
  GROUP_BOND more alike: a discussion that runs over a few days stays one, and a chat's other subjects stay apart.
A cluster of MIN_RECORDS or more is a topic. It is linked to its thread when at least THREAD_SHARE of its records are
the thread's and you haven't rejected the pair (graph/visibility.py).

A record weighs what it weighs in closeness (graph/traversal.py `relationships`): 1 now, halving every
HALF_LIFE_DAYS, split among the others on it. A topic with a record in the last LATELY_DAYS is "lately", ranked by
those records' weight; the rest are "earlier", ranked by all of theirs.

Names: with hosted models on, a person's topics with records in opted-in sources (llm.allowed_sources) are named a
page at a time: the first LIMIT of each section, then the next LIMIT, as far as a request shows. One cheap-model call
names a page's topics together, each from short excerpts of its opted-in records alone and the words that set them
apart from the rest of the person's opted-in conversations (its distinctive terms, below), under the rule every prompt
follows (igneous/llm.py): the prompt carries no other text and names no node. Named side by side, each name says what
sets its topic apart from the others, so two topics about one kind of thing (dinners you cook together) are named for
what each is about, never alike in other words; a name another topic already has is never given twice. A page is the
same whatever a request shows, so a topic's name doesn't depend on how many are shown. Names are cached by their exact
prompt in llm_cache. Otherwise, and whenever a call fails, a topic is named by its distinctive terms: the words and
phrases its records use far more than the person's other records do.

The clusters are kept per (person, graph version) (graph/dirty.py); weights, the lately split and names are worked out
per request.
"""
import hashlib
import logging
import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import source_catalog, when
from igneous.config import settings
from igneous.graph import dirty, identity
from igneous.graph.traversal import HALF_LIFE_DAYS, label, names, rejected
from igneous.graph.visibility import group_conversation, visible

log = logging.getLogger(__name__)

RECORDS = 2000          # the newest conversations clustered per person
SAMPLE = 2000           # records per source that make its centre
SIMILAR = 0.3           # clusters at least this alike (mean cosine of centred records) merge
GROUP_BOND = 0.15       # added to the likeness of two records of one group conversation BOND_DAYS apart or less
BOND_DAYS = 3
CONVERSATION_DAYS = 8   # a chat's days among a person's records that make it its own centre
THREAD_MARGIN_DAYS = 7  # around a thread's span, a day of a chat about it that is the thread's
MIN_RECORDS = 2         # records that make a topic
THREAD_SHARE = 0.5      # of a topic's records in a thread, for the topic to be linked to it
LATELY_DAYS = HALF_LIFE_DAYS
LIMIT = 6               # topics per section, by default
ITEMS = 5               # record cards per topic, and per page of a topic's records (`topic_items`)
ITEM_IDS = 20           # record ids per topic an MCP answer gives, the newest
TERMS = 3               # terms in a name made from them
EXCERPTS = 8            # records a topic's part of a naming prompt quotes
EXCERPT_CHARS = 220
PROMPT_VERSION = "v3"

SYSTEM = (
    "You name the topics of someone's conversations with a person they know. For each topic you get short excerpts "
    "of the messages about it, newest first, and the words that set it apart from their other conversations with that "
    "person. Name every topic, 2 to 6 words, the way they would say it: 'the Lisbon trip', 'rent and the landlord', "
    "'CS 401 homework'. Each name says what sets its topic apart from the others, from the most telling of its words "
    "(a dish, a place, a thing), never only what kind of talk it is: 'cooking dinner together' would fit every dinner "
    "they cook, 'the soup recipe' fits one. No two topics share a name, or the same name in other words. Use only what "
    "the excerpts say. No dates, no quotation marks. Answer for every topic, by its number.")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["names"], "properties": {"names": {
    "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["topic", "name"],
                               "properties": {"topic": {"type": "integer"}, "name": {"type": "string"}}}}}}

# Words that say nothing about a topic: function words, greetings and sign-offs, chat filler, mail plumbing, days and
# months. A phrase never starts or ends with one, nor spans one.
STOPWORDS = frozenset("""
a about above after again against ago all almost also although always am among an and another any anybody anyone
anything anyway are aren't around as at away back be because been before being below between both but by can can't
cannot could couldn't did didn't do does doesn't doing don't done down during each either else enough even ever every
everyone everything few for from further get gets getting go goes going gone got gotten had hadn't has hasn't have
haven't having he he'd he'll he's her here here's hers herself him himself his how how's however i i'd i'll i'm i've
if in into is isn't it it'd it'll it's its itself just know knew let let's like likely made make makes many may maybe
me might mine more most much must mustn't my myself need needs never next no nor not nothing now of off often oh ok
okay on once one ones only onto or other others otherwise our ours ourselves out over own per perhaps please put quite
rather re really right said same say says see seen seem seems she she'd she'll she's should shouldn't since so some
somebody someone something sometimes soon still such sure take takes than that that's the their theirs them
themselves then there there's these they they'd they'll they're they've thing things think this those though thought
through thus till to too toward towards try under unless until up upon us use used using very via want wants was
wasn't way ways we we'd we'll we're we've well were weren't what what's whatever when when's where where's whether
which while who who's whoever whom whose why why's will with within without won't would wouldn't yes yet you you'd
you'll you're you've your yours yourself yourselves
hi hey hello dear thanks thank thx regards best cheers sincerely love xoxo lol haha hahaha yeah yep yup nope omg wow
cool great good nice fine sorry sounds awesome amazing totally definitely probably actually also already literally
wait anyway btw fyi asap pls plz
sent wrote original message forwarded subject fw fwd cc bcc attached attachment attachments email emails mail
pm am today tomorrow yesterday tonight finally min mins minute minutes hour hours sec secs second seconds stuff whole
came come comes coming went gone gives give gave given look looks looked looking call called calls tell told ask
asked asks feel felt leave left keep kept start started find found show showed mean meant hear heard talk talked
check checked guess bring brought hope hoping glad happy sent sending send lot lots bit little big
monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thur thurs fri sat sun
january february march april may june july august september october november december jan feb mar apr jun jul aug
sep sept oct nov dec
""".split())
WORD = re.compile(r"[^\W\d_](?:[^\W\d_]|['\u2019-](?=[^\W\d_]))*")  # letters, an apostrophe or hyphen inside
TOKEN = re.compile(r"\w(?:\w|['\u2019-](?=\w))*")  # a word or a number
# A phrase never spans punctuation: , . ; : ! ? brackets, quotes, slashes, bullets, dashes, an ellipsis.
PUNCTUATION = re.compile(r"[,.;:!?()\[\]{}\"\u201c\u201d/|\u2022\u00b7\u2013\u2014\u2026]+|\s-\s")
CHAT_LINE = re.compile(r"^\[\d{1,2}:\d{2}\]\s+[^:\n]{1,80}:\s*", re.M)  # "[14:39] Sam Lee: " opens a chat line
SUBJECT_PREFIX = re.compile(r"^\s*((re|fwd?|aw|sv)\s*:\s*)+", re.I)


# ---------------------------------------------------------------------------------------------------------------
# The records, and their clusters (kept per person and graph version).
# ---------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Record:
    id: int                   # source_items.id
    source: str
    at: datetime
    split: float              # 1 / the others on it: a message in a group of five counts a quarter
    group: int | None         # the group conversation it is in
    thread: int | None        # the life thread it belongs to
    grams: tuple[tuple[str, ...], ...]  # its distinct terms (1 to 3 words), lowercase
    forms: tuple[tuple[tuple[str, ...], str], ...]  # how it writes those it shows how to write (`grams`)
    excerpt: str              # its own text, short, for a naming prompt


@dataclass(frozen=True)
class Cluster:
    members: tuple[int, ...]  # indexes into Clustered.records, nearest the cluster's centre first
    thread: int | None        # the thread it is linked to


@dataclass(frozen=True)
class Clustered:
    person: int
    records: tuple[Record, ...]
    clusters: tuple[Cluster, ...]


RECORDS_SQL = f"""
WITH theirs AS (
    SELECT e.dst AS m FROM edges e WHERE e.src = ANY(CAST(:ids AS bigint[])) AND e.type = 'SENT'
    UNION SELECT e.src FROM edges e WHERE e.dst = ANY(CAST(:ids AS bigint[])) AND e.type = 'RECEIVED'),
shared AS MATERIALIZED (
    SELECT n.id AS node, si.id, si.source, si.occurred_at, si.title, left(si.body_text, 4000) AS body
    FROM theirs JOIN nodes n ON n.id = theirs.m AND n.type = 'Message'
    JOIN source_items si ON si.id = n.source_item_id
    WHERE si.occurred_at IS NOT NULL
      AND COALESCE(n.props->>'item_class', si.item_class, 'conversation') = 'conversation'
      AND (cardinality(CAST(:mine AS bigint[])) = 0
           OR EXISTS (SELECT 1 FROM edges y WHERE y.dst = n.id AND y.type = 'SENT'
                                              AND y.src = ANY(CAST(:mine AS bigint[])))
           OR EXISTS (SELECT 1 FROM edges y WHERE y.src = n.id AND y.type = 'RECEIVED'
                                              AND y.dst = ANY(CAST(:mine AS bigint[]))))
      AND EXISTS (SELECT 1 FROM chunks c WHERE c.source_item_id = si.id AND c.embedding_model = :model)
    ORDER BY si.occurred_at DESC, si.id DESC LIMIT :cap)
SELECT sh.id, sh.source, sh.occurred_at, sh.title, sh.body,
       (SELECT CAST(avg(c.embedding) AS real[]) FROM chunks c
        WHERE c.source_item_id = sh.id AND c.embedding_model = :model) AS vector,
       (SELECT count(DISTINCT COALESCE(k.canonical_id, p.id)) FROM (
            SELECT e.src AS id FROM edges e WHERE e.dst = sh.node AND e.type = 'SENT'
            UNION SELECT e.dst FROM edges e WHERE e.src = sh.node AND e.type = 'RECEIVED') p
        LEFT JOIN canonical k ON k.node_id = p.id) AS people,
       (SELECT min(g.id) FROM edges it JOIN nodes g ON g.id = it.dst AND {group_conversation('g')}
        WHERE it.src = sh.node AND it.type = 'IN_THREAD') AS grp,
       (SELECT min(it.dst) FROM edges it WHERE it.src = sh.node AND it.type = 'IN_THREAD') AS conversation,
       (SELECT array_agg(DISTINCT t.id ORDER BY t.id) FROM (
            SELECT pe.dst AS id, pe.props, false AS by_chat FROM edges pe WHERE pe.src = sh.node AND pe.type = 'PART_OF'
            UNION ALL
            SELECT pe.dst, pe.props, true FROM edges it JOIN edges pe ON pe.src = it.dst AND pe.type = 'PART_OF'
            WHERE it.src = sh.node AND it.type = 'IN_THREAD') part
        JOIN nodes t ON t.id = part.id AND t.type = 'Project' AND t.props->>'derived' = 'threads' AND {visible('t')}
         AND (t.props->>'umbrella') IS DISTINCT FROM 'true'
        WHERE (part.props->>'verdict') IS DISTINCT FROM 'drop'
          -- A chat about a thread is the thread's only in the thread's time: its other days are about other things.
          AND (NOT part.by_chat OR NOT (t.props ? 'start' AND t.props ? 'end')
               OR sh.occurred_at BETWEEN CAST(t.props->>'start' AS timestamptz) - make_interval(days => :margin)
                                     AND CAST(t.props->>'end' AS timestamptz) + make_interval(days => :margin))
       ) AS threads
FROM shared sh
"""

# The sampled records' vectors, each the mean of its chunks'. md5 order draws them across the whole source, every
# time the same: a chat's day items, keyed chat by chat, would otherwise all come from its first few chats.
CENTRE_SQL = """
SELECT CAST(avg(c.embedding) AS real[]) FROM (
    SELECT id FROM source_items WHERE source = :source ORDER BY md5(external_id), id LIMIT :n) si
JOIN chunks c ON c.source_item_id = si.id AND c.embedding_model = :model
GROUP BY si.id
"""


def _kind(source: str) -> str:
    stored = source_catalog.BY_VALUE.get(source)
    return stored.kind if stored else ""


def own_text(source: str, title: str | None, body: str | None) -> tuple[str, str]:
    """What a record itself says, as (heading, text): a mail's subject and its text above any quoted reply, a chat
    day's lines without their times and speakers (no heading: its title is the chat and the day), anything else's
    title and text."""
    from igneous.rag.chunking import strip_quoted

    body = body or ""
    kind = _kind(source)
    if kind == "chat":
        return "", CHAT_LINE.sub("", body).strip()
    if kind == "mail":
        return SUBJECT_PREFIX.sub("", title or "").strip(), strip_quoted(body)
    return (title or "").strip(), body.strip()


def excerpt(source: str, heading: str, body: str) -> str:
    """A record's own text on one short line: a chat day's lines joined by ' / ', anything else's heading, then its
    text."""
    lines = [" ".join(line.split()) for line in body.splitlines()]
    lines = [line for line in lines if line]
    joined = (" / " if _kind(source) == "chat" else " ").join(lines)
    if heading:
        joined = f"{heading}: {joined}" if joined else heading
    return joined if len(joined) <= EXCERPT_CHARS else joined[:EXCERPT_CHARS - 1].rstrip() + "…"


def grams(own: str, skip: frozenset[str]) -> tuple[tuple[tuple[str, ...], ...], dict[tuple[str, ...], str | None]]:
    """The distinct terms of a text, lowercase: 1 to 3 adjacent words (of three letters or more, or a two-letter
    acronym) with no stopword, number or name in `skip` among them, and course codes ("CS 401"). With each, how the
    text writes it: in lowercase when it ever does, as written when it capitalizes it where a phrase doesn't start
    (a name: "Boulder Barn", "Lisbon"), else None (only ever at the start of a phrase, which says nothing)."""
    from igneous.graph.threads import course_codes

    found: dict[tuple[str, ...], str | None] = {}
    for line in own.splitlines():
        for code in course_codes(line):
            found.setdefault((code.lower(),), code)
        for part in PUNCTUATION.split(line):
            _phrases(part, skip, found)
    return tuple(sorted(found)), found


def _phrases(part: str, skip: frozenset[str], found: dict[tuple[str, ...], str | None]) -> None:
    """Add to `found` the terms of a stretch of text with no punctuation in it (see `grams`)."""
    run: list[tuple[int, str]] = []  # (position in the stretch, word)
    for position, token in enumerate([*TOKEN.findall(part), ""]):
        word = token.replace("\u2019", "'")
        if word.lower().endswith("'s"):
            word = word[:-2]
        low = word.lower()
        short = len(low) < 3 and not (len(word) == 2 and word.isupper())
        if short or not WORD.fullmatch(word) or low in STOPWORDS or low in skip:
            run = []
            continue
        run.append((position, word))
        for n in (1, 2, 3):
            if len(run) < n:
                continue
            words = run[-n:]
            gram = tuple(w.lower() for _, w in words)
            written = " ".join(w for _, w in words)
            if written == written.lower():
                found[gram] = written
            elif found.get(gram) is None and any(
                    (at > 0 and w != w.lower()) or (len(w) > 1 and w.isupper()) for at, w in words):
                found[gram] = written
            else:
                found.setdefault(gram, None)


def _centre(s: Session, source: str) -> np.ndarray | None:
    """A source's centre: the mean of SAMPLE of its records' unit vectors (CENTRE_SQL), kept per graph version."""
    def compute():
        rows = s.execute(text(CENTRE_SQL), {"source": source, "n": SAMPLE,
                                            "model": settings.embedding_model}).scalars().all()
        if not rows:
            return None
        sample = np.asarray(rows, dtype=np.float64)
        norms = np.linalg.norm(sample, axis=1, keepdims=True)
        return np.divide(sample, norms, out=np.zeros_like(sample), where=norms > 0).mean(axis=0)
    return dirty.cached(s, ("person-topics-centre", source, settings.embedding_model), compute)


def agglomerate(sim: np.ndarray, labels: list[int | None], threshold: float = SIMILAR) -> list[list[int]]:
    """Average-linkage clusters of the items `sim` compares (a symmetric matrix of likeness), merged while two clusters
    are at least `threshold` alike on average. Items with one label start as one cluster, and items with different
    labels never join. Ties go to the lowest index: the same input gives the same clusters."""
    n = len(sim)
    sim = np.array(sim, dtype=np.float64)
    lab = np.array([-1 if x is None else x for x in labels])
    sim[(lab[:, None] >= 0) & (lab[None, :] >= 0) & (lab[:, None] != lab[None, :])] = -np.inf
    np.fill_diagonal(sim, -np.inf)
    size = np.ones(n)
    alive = np.ones(n, dtype=bool)
    members = {i: [i] for i in range(n)}

    def merge(a: int, b: int) -> None:
        # Lance-Williams for the average: a cluster's likeness to another is the size-weighted mean of its parts'.
        # -inf (two threads) stays -inf, so a cluster holding a thread's records never takes another thread's.
        row = (size[a] * sim[a] + size[b] * sim[b]) / (size[a] + size[b])
        sim[a], sim[:, a] = row, row
        sim[a, a] = -np.inf
        sim[b], sim[:, b] = -np.inf, -np.inf
        size[a] += size[b]
        alive[b] = False
        members[a] += members.pop(b)
        if lab[a] < 0:
            lab[a] = lab[b]

    first: dict[int, int] = {}
    for i in range(n):
        if lab[i] >= 0:
            if lab[i] in first:
                merge(first[lab[i]], i)
            else:
                first[lab[i]] = i
    if n > 1:
        best = np.argmax(sim, axis=1)
        value = sim[np.arange(n), best]
        value[~alive] = -np.inf
        while True:
            i = int(np.argmax(value))
            if not value[i] >= threshold:
                break
            a, b = sorted((i, int(best[i])))
            merge(a, b)
            value[b] = -np.inf
            # The merged row is new. Any other row's likeness to it is an average of its likeness to the two parts,
            # never above the larger: only rows whose best was one of them need a look.
            for k in [a, *np.nonzero(alive & ((best == a) | (best == b)))[0]]:
                best[k] = int(np.argmax(sim[k]))
                value[k] = sim[k, best[k]]
    return sorted((sorted(m) for m in members.values()), key=lambda m: (-len(m), m[0]))


def _skip_words(s: Session, ids: list[int]) -> frozenset[str]:
    """The words of the names of `ids` (a person's and your identities): a chat's speakers and a mail's greeting are
    no topic."""
    rows = s.execute(text("SELECT name FROM nodes WHERE id = ANY(CAST(:ids AS bigint[]))"), {"ids": ids}).scalars()
    return frozenset(w.lower() for name in rows for w in WORD.findall(name or ""))


def cluster(s: Session, head: int) -> Clustered:
    """The person's conversations with you, clustered (see the module docstring). `head` is a Person's identity
    head."""
    ids = identity.members(s, head)
    owner = identity.self_id(s)
    mine = identity.members(s, owner) if owner is not None and owner != head else []
    rows = s.execute(text(RECORDS_SQL), {"ids": ids, "mine": mine, "cap": RECORDS, "margin": THREAD_MARGIN_DAYS,
                                         "model": settings.embedding_model}).mappings().all()
    rows = sorted((r for r in rows if r["vector"]), key=lambda r: (r["occurred_at"], r["id"]))
    if not rows:
        return Clustered(head, (), ())
    vectors = np.asarray([r["vector"] for r in rows], dtype=np.float64)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    # A chat day less its conversation's mean, once the conversation has enough days; anything else less its source's.
    days_in = Counter(r["conversation"] for r in rows if _kind(r["source"]) == "chat" and r["conversation"] is not None)
    own = {c for c, n in days_in.items() if n >= CONVERSATION_DAYS}
    by_conversation = [i for i, r in enumerate(rows) if _kind(r["source"]) == "chat" and r["conversation"] in own]
    centres = vectors.copy()
    for conversation in sorted(own):
        at = [i for i in by_conversation if rows[i]["conversation"] == conversation]
        centres[at] = vectors[at].mean(axis=0)
    rest = sorted(set(range(len(rows))) - set(by_conversation))
    for source in sorted({rows[i]["source"] for i in rest}):
        centre = _centre(s, source)
        at = [i for i in rest if rows[i]["source"] == source]
        centres[at] = centre if centre is not None else 0
    vectors -= centres
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    vectors = np.divide(vectors, norms, out=np.zeros_like(vectors), where=norms > 0)
    sim = vectors @ vectors.T
    groups = np.asarray([r["grp"] if r["grp"] is not None else -1 for r in rows])
    days = np.asarray([r["occurred_at"].timestamp() / 86400 for r in rows])
    sim += GROUP_BOND * ((groups[:, None] == groups[None, :]) & (groups[:, None] >= 0)
                         & (np.abs(days[:, None] - days[None, :]) <= BOND_DAYS))
    # A record in two threads counts for the one more of this person's records are in.
    count = Counter(t for r in rows for t in r["threads"] or [])
    threads = [min(r["threads"], key=lambda t: (-count[t], t)) if r["threads"] else None for r in rows]

    skip = _skip_words(s, ids + mine)
    records = []
    for r, thread in zip(rows, threads, strict=True):
        heading, body = own_text(r["source"], r["title"], r["body"])
        found, forms = grams(f"{heading}\n{body}", skip)
        records.append(Record(r["id"], r["source"], r["occurred_at"], 1.0 / max(1, (r["people"] or 2) - 1),
                              r["grp"], thread, found, tuple(sorted((g, w) for g, w in forms.items() if w)),
                              excerpt(r["source"], heading, body)))
    clusters = []
    for members in agglomerate(sim, threads, SIMILAR):
        if len(members) < MIN_RECORDS:
            continue
        centre = vectors[members].mean(axis=0)
        nearest = sorted(members, key=lambda i: (-float(vectors[i] @ centre), -rows[i]["occurred_at"].timestamp(),
                                                 rows[i]["id"]))
        thread = next((threads[i] for i in members if threads[i] is not None), None)
        if thread is not None and sum(threads[i] == thread for i in members) < THREAD_SHARE * len(members):
            thread = None
        clusters.append(Cluster(tuple(nearest), thread))
    return Clustered(head, tuple(records), tuple(clusters))


def clustered(s: Session, head: int) -> Clustered:
    """`cluster`, kept per graph version."""
    return dirty.cached(s, ("person-topics", head), lambda: cluster(s, head))


# ---------------------------------------------------------------------------------------------------------------
# Names.
# ---------------------------------------------------------------------------------------------------------------

def terms(records: tuple[Record, ...], members: list[int], pool: list[int], k: int = TERMS) -> list[str]:
    """The terms that set `members` apart from the rest of `pool` (indexes into `records`), most distinctive first:
    each scored by the share of the members that use it times how rare it is in the pool. A longer phrase stands for
    its words when nearly as many members use it, and no two terms share a word."""
    if not members:
        return []
    df_pool = Counter(g for i in pool for g in records[i].grams)
    df = Counter(g for i in members for g in records[i].grams)
    floor = 2 if len(members) >= 2 and any(n >= 2 for n in df.values()) else 1
    candidates = {g: n for g, n in df.items() if n >= floor}
    for g, n in list(candidates.items()):
        for size in range(1, len(g)):
            for start in range(len(g) - size + 1):
                part = g[start:start + size]
                if part in candidates and n >= 0.8 * candidates[part]:
                    candidates[part] = 0  # the phrase says it better
    candidates = {g: n for g, n in candidates.items() if n}
    ranked = sorted(candidates, key=lambda g: (-(candidates[g] / len(members)) * math.log(1 + len(pool) / df_pool[g]),
                                               -len(g), g))
    picked: list[tuple[str, ...]] = []
    for g in ranked:
        if not any(set(g) & set(p) for p in picked):
            picked.append(g)
        if len(picked) == k:
            break
    return [_spelling(records, members, g) for g in picked]


def _spelling(records: tuple[Record, ...], members: list[int], gram: tuple[str, ...]) -> str:
    """How the members write a term: as a name when they capitalize it and never write it in lowercase ("Boulder
    Barn"), else in lowercase."""
    written = Counter(form for i in members for g, form in records[i].forms if g == gram)
    if not written or any(form == form.lower() for form in written):
        return " ".join(gram)
    return max(written, key=lambda f: (written[f], f))


def name_from_terms(found: list[str]) -> str | None:
    return " · ".join(found) if found else None


def prompt(records: tuple[Record, ...], members: tuple[int, ...], sources: frozenset[str],
           pool: list[int] = ()) -> tuple[str, list[int]]:
    """A naming prompt's user message, from the EXCERPTS members nearest the cluster's centre whose source is in
    `sources`, newest first, and the words that set those members apart from the rest of `pool` (the person's records:
    `terms`, read from records in `sources` alone), and the records it quotes. ('', []) when none may be quoted."""
    quoted = [i for i in members if records[i].source in sources and records[i].excerpt][:EXCERPTS]
    quoted.sort(key=lambda i: (records[i].at, records[i].id), reverse=True)
    if not quoted:
        return "", []
    lines = [f"- {when.day(records[i].at)}: {records[i].excerpt}" for i in quoted]  # the day in your zone
    apart = terms(records, [i for i in members if records[i].source in sources],
                  [i for i in pool if records[i].source in sources]) if pool else []
    return ("Excerpts:\n" + "\n".join(lines)
            + (f"\nWhat sets it apart from their other conversations: {', '.join(apart)}" if apart else ""),
            [records[i].id for i in quoted])


def page_prompt(blocks: list[str]) -> str:
    """A naming prompt's user message for a page of topics: each topic's part (`prompt`), under its number."""
    return "\n\n".join(f"Topic {n}\n{block}" for n, block in enumerate(blocks, 1))


def cache_key(user: str) -> str:
    return f"person-topic:{PROMPT_VERSION}:" + hashlib.sha256(f"{SYSTEM}\n{user}".encode()).hexdigest()


def _model_names(system: str, user: str) -> dict:
    """The cheap model's answer to a page's naming prompt: {names: [{topic, name}]}. Raises the providers' errors."""
    from igneous.llm import structured

    return structured(system, user, SCHEMA, max_tokens=800, model=settings.llm_cheap_model)[0]


def clean_name(name: str) -> str:
    name = " ".join(str(name).split()).strip(" \"'\u201c\u201d\u2018\u2019.")
    return name[:80]


def name_pages(parts: list[list[str]], model: Callable[[str, str], dict] = _model_names,
               may_call: bool = True) -> list[list[str | None]]:
    """The names of each page of topics (`parts`: each topic's part of the prompt, `prompt`, page by page). A page's
    are given together, in one cheap-model call (IGNEOUS_LLM_WORKERS at a time), so that each says what sets its topic
    apart from the others, and cached by the exact prompt as they arrive. None for a topic the model left out, and for
    every topic of a page whose call fails or isn't made (the model is off, or no names are cached and `may_call` is
    False). Cache reads and writes happen on this thread."""
    from igneous.llm import LLMDisabled, cache_lookup, cache_store, concurrently

    users = [page_prompt(blocks) for blocks in parts]
    given: list[list[str] | None] = []
    for user in users:
        try:
            hit = cache_lookup(cache_key(user))
        except Exception as e:  # a cache we can't read is a name we don't have: never break the inspector
            log.info("topic names cache unreadable: %s", type(e).__name__)
            hit = None
        given.append(hit.get("names") if hit else None)
    todo = [k for k, names_ in enumerate(given) if names_ is None] if may_call else []
    for k, answer in zip(todo, concurrently((lambda u=users[k]: model(SYSTEM, u)) for k in todo), strict=True):
        if isinstance(answer, LLMDisabled):
            break  # off or not configured: every other call would fail the same way
        if isinstance(answer, Exception):  # unavailable, or no usable answer: the page's topics keep their terms
            log.info("topics not named: %s: %s", type(answer).__name__, str(answer)[:120])
            continue
        by_number = {a["topic"]: clean_name(a.get("name") or "") for a in answer.get("names") or []
                     if isinstance(a, dict) and isinstance(a.get("topic"), int)}
        names_ = [by_number.get(n, "") for n in range(1, len(parts[k]) + 1)]
        if any(names_):
            given[k] = names_
            try:
                cache_store(cache_key(users[k]), {"names": names_})
            except Exception as e:  # names we can't cache are still their names
                log.info("topic names not cached: %s", type(e).__name__)
    return [[(names_[n] if names_ and n < len(names_) else "") or None for n in range(len(blocks))]
            for blocks, names_ in zip(parts, given, strict=True)]


# ---------------------------------------------------------------------------------------------------------------
# The reader.
# ---------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Topic:
    cluster: Cluster
    newest: tuple[int, ...]   # its records, newest first (indexes into Clustered.records)


@dataclass(frozen=True)
class Topics:
    person: dict              # the Person (identity.node)
    clustered: Clustered
    lately: tuple[Topic, ...]   # ranked by the weight of their records since `since`
    earlier: tuple[Topic, ...]  # ranked by the weight of all their records
    since: datetime


def _person(s: Session, node_id: int) -> dict:
    """The Person `node_id` is (its identity head). Raises identity.NotFound, and ValueError for anything but a person
    other than you."""
    n = identity.node(s, node_id)
    if n["type"] != "Person":
        raise ValueError(f"Node {n['id']} is a {n['type']}: topics are what you talk about with a person.")
    if n["id"] == identity.self_id(s):
        raise ValueError("That's you: open someone else to see what the two of you talk about.")
    return n


def weight(r: Record, now: datetime) -> float:
    """What a record weighs in closeness: 1 now, halving every HALF_LIFE_DAYS, split among the others on it."""
    age = max(0.0, (now - r.at).total_seconds() / 86400)
    return r.split * 0.5 ** (age / HALF_LIFE_DAYS)


def rank(c: Clustered, now: datetime) -> tuple[tuple[Topic, ...], tuple[Topic, ...], datetime]:
    """The topics, lately and earlier, each ranked, and when lately starts (LATELY_DAYS before `now`)."""
    since = now - timedelta(days=LATELY_DAYS)
    lately, earlier = [], []
    for cl in c.clusters:
        newest = tuple(sorted(cl.members, key=lambda i: (c.records[i].at, c.records[i].id), reverse=True))
        last = c.records[newest[0]]
        tie = (-last.at.timestamp(), last.id)
        if last.at >= since:
            lately.append(((-sum(weight(c.records[i], now) for i in newest if c.records[i].at >= since), *tie),
                           Topic(cl, newest)))
        else:
            earlier.append(((-sum(weight(c.records[i], now) for i in newest), *tie), Topic(cl, newest)))
    return (tuple(t for _key, t in sorted(lately, key=lambda x: x[0])),
            tuple(t for _key, t in sorted(earlier, key=lambda x: x[0])), since)


def topics(s: Session, node_id: int, now: datetime | None = None) -> Topics:
    """A person's topics, ranked (see the module docstring). Raises identity.NotFound, and ValueError when the node is
    not a person or is you."""
    person = _person(s, node_id)
    c = clustered(s, person["id"])
    lately, earlier, since = rank(c, now or datetime.now(UTC))
    return Topics(person, c, lately, earlier, since)


def pages(c: Clustered, sections: tuple[tuple[Topic, ...], ...], sources: frozenset[str]) -> list[list[Topic]]:
    """The topics a model names together, page by page: page k holds the topics k*LIMIT to (k+1)*LIMIT - 1 of each
    ranked section, counting only those with a record a prompt may quote (one in `sources`), newest first. A page is
    the same whatever a request shows, so no topic's name depends on how many are shown."""
    quotable = [[t for t in ranked if any(c.records[i].source in sources and c.records[i].excerpt
                                          for i in t.cluster.members)] for ranked in sections]
    return [sorted((t for q in quotable for t in q[k:k + LIMIT]),
                   key=lambda t: (c.records[t.newest[0]].at, c.records[t.newest[0]].id), reverse=True)
            for k in range(0, max(map(len, quotable), default=0), LIMIT)]


def named_by_model(c: Clustered, sections: tuple[tuple[Topic, ...], ...], shown: list[Topic], sources: frozenset[str],
                   may_call: bool, model: Callable[[str, str], dict] = _model_names) -> dict[int, str]:
    """{index in `shown`: name} for the shown topics a model named: each page (`pages` of the ranked `sections`) up to
    the last a shown topic is on, named together (cached) or now (when `may_call`), each topic from excerpts of its
    records in `sources` only and the words that set them apart. A name an earlier topic of these pages has is never
    given again: that topic keeps its terms."""
    keys = {topic_key(c, t): i for i, t in enumerate(shown)}
    on = pages(c, sections, sources)
    on = on[:1 + max((k for k, page in enumerate(on) if any(topic_key(c, t) in keys for t in page)), default=-1)]
    pool = list(range(len(c.records)))
    blocks = [[prompt(c.records, t.cluster.members, sources, pool)[0] for t in page] for page in on]
    out: dict[int, str] = {}
    taken: set[str] = set()
    for page, names_ in zip(on, name_pages(blocks, model, may_call), strict=True):
        for t, name in zip(page, names_, strict=True):
            if name and name.lower() not in taken:
                taken.add(name.lower())
                if (i := keys.get(topic_key(c, t))) is not None:
                    out[i] = name
    return out


def topic_key(c: Clustered, topic: Topic) -> str:
    """A topic's key in an answer: the same records, the same key."""
    ids = ",".join(str(i) for i in sorted(c.records[i].id for i in topic.newest))
    return hashlib.sha1(ids.encode()).hexdigest()[:12]


def person_topics(s: Session, node_id: int, limit: int = LIMIT, named: dict[str, str] | None = None,
                  model: Callable[[str, str], dict] = _model_names, now: datetime | None = None) -> dict:
    """What you talk about with a person: {person, since, lately, earlier, more, records}. `lately` and `earlier` hold
    up to `limit` topics each: {key, name, named_by ('model' or 'terms'), terms, records, recent, first, last,
    sources, thread ({id, name}, or None), conversations (the group conversations it happened in), items (the newest
    ITEMS record cards; `topic_items` pages through the rest)}; `more` counts the topics left out of each, and
    `records` the conversations clustered. A phone number reads as its contact (`named`, traversal.names by default).
    `model(system, user) -> dict`, the model's answer to a page's naming prompt, is injectable for tests. Raises
    identity.NotFound, and ValueError when the node is not a person or is you."""
    from igneous.items import cards as cards_of
    from igneous.llm import allowed_sources

    found = topics(s, node_id, now)
    c, person = found.clustered, found.person
    named = names(s) if named is None else named
    shown = [*found.lately[:limit], *found.earlier[:limit]]
    by_model = named_by_model(c, (found.lately, found.earlier), shown, allowed_sources(), settings.llm_enabled, model)

    blocked = rejected(s)
    threads = sorted({t.cluster.thread for t in shown if t.cluster.thread is not None})
    thread_names = dict(s.execute(text("SELECT id, name FROM nodes WHERE id = ANY(CAST(:ids AS bigint[]))"),
                                  {"ids": threads}).all()) if threads else {}
    cards = cards_of(s, {c.records[i].id for t in shown for i in t.newest[:ITEMS]}, named)
    group_ids = sorted({c.records[i].group for t in shown for i in t.newest if c.records[i].group is not None})
    groups = {r.id: label(r.name, "Thread", named) for r in s.execute(text(
        "SELECT id, name FROM nodes WHERE id = ANY(CAST(:ids AS bigint[]))"), {"ids": group_ids})} if group_ids else {}
    pool = list(range(len(c.records)))

    def view(t: int, topic: Topic) -> dict:
        recs = [c.records[i] for i in topic.newest]
        words = terms(c.records, list(topic.newest), pool)
        name = by_model.get(t) or name_from_terms(words) or c.records[topic.cluster.members[0]].excerpt[:60]
        thread = topic.cluster.thread
        held = Counter(r.group for r in recs if r.group in groups)
        return {"key": topic_key(c, topic), "name": name or "Untitled",
                "named_by": "model" if t in by_model else "terms", "terms": words,
                "records": len(recs), "recent": sum(r.at >= found.since for r in recs),
                "first": recs[-1].at.isoformat(), "last": recs[0].at.isoformat(),
                "sources": sorted({r.source for r in recs}),
                "thread": {"id": thread, "name": label(thread_names.get(thread), "Project", named)}
                if thread is not None and frozenset({person["id"], thread}) not in blocked else None,
                "conversations": [{"id": g, "name": groups[g], "records": n}
                                  for g, n in sorted(held.items(), key=lambda x: (-x[1], x[0]))[:3]],
                "items": [cards[r.id] for r in recs[:ITEMS] if r.id in cards]}

    views = [view(t, topic) for t, topic in enumerate(shown)]
    n = min(limit, len(found.lately))
    return {"person": {"id": person["id"], "name": label(person["name"], "Person", named)},
            "since": found.since.isoformat(), "lately": views[:n], "earlier": views[n:],
            "more": {"lately": max(0, len(found.lately) - limit), "earlier": max(0, len(found.earlier) - limit)},
            "records": len(c.records)}


class TopicGone(LookupError):
    """No topic of the person has this key now."""


def topic_items(s: Session, node_id: int, key: str, offset: int = 0, limit: int = ITEMS,
                named: dict[str, str] | None = None) -> dict:
    """A topic's records as cards, newest first (`person_topics` gives its first ITEMS): {items, more}, `limit` of
    them from `offset`. Raises identity.NotFound, ValueError when the node is not a person or is you, and TopicGone
    for a key none of the person's topics has now (the graph changed since)."""
    from igneous.items import cards as cards_of

    found = topics(s, node_id)
    c = found.clustered
    topic = next((t for t in (*found.lately, *found.earlier) if topic_key(c, t) == key), None)
    if topic is None:
        raise TopicGone("That topic isn't there any more: the graph has changed since. Open the person again.")
    ids = [c.records[i].id for i in topic.newest]
    page = ids[offset:offset + limit]
    cards = cards_of(s, page, names(s) if named is None else named)
    return {"items": [cards[i] for i in page if i in cards], "more": offset + limit < len(ids)}
