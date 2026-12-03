"""Verify every derived relationship against its evidence, instead of trusting the rule that proposed it.

Rule stages (threads, entities, organizations, resolve, history) are candidate generators: cheap, inclusive,
allowed to be wrong. This stage reads each derived edge's actual evidence and asks the model one question per
edge: does this evidence show the relationship? The answer is {verdict: keep | drop | unsure, confidence,
reason}. Nothing here is a rule about a particular kind of mistake; the same check catches a club mailing that
made someone "part of" a game, two different people merged by name, or a project filed under the wrong org. The judge
reads what the link rests on with its records: the reason its stage gave for it ("wrote with you from
dana@school.edu", "what you wrote about your intern role names Heron") and, for an organization, the domains its people
write from, since a record's own text seldom shows it (a climbing chat Dana writes from her school address), and each
record from the part that names the link's ends.

Verdicts are stored in `edge_verdicts`, keyed by the edge's natural identity ('Type:key' of both ends, edge type,
extractor) so they survive stages that rebuild their edges every run, and by a digest of exactly what the judge read
(its instructions with the claim, the edge's description and its evidence), so an edge is judged again when its
evidence or the prompt changes and never otherwise. They are read as the graph is keyed now (`_verdicts`): a verdict
on a link to an organization by a key another organization has now is that organization's link's (graph/derived.py
`rekeyed`), and of two verdicts on one link, yours wins. Edges of one claim go to the model BATCH to a call,
IGNEOUS_LLM_WORKERS calls at a time, the links people see first, within BUDGET calls a run. Each batch is stored the
moment the model answers, in a transaction of its own, so a rebuild that fails later loses its graph write but never a
paid judgment. Only the verdicts the model returned are stored; an edge it left out is asked again next run. The cheap
model judges every claim but one, and its 'unsure' is asked once more of the strong model, once per evidence change.
Whether two identities are one person is the strong model's to judge from the start (`_judge`): its drop keeps them
apart through any others (graph/resolve.py), and the cheap model misjudges it both ways.

"Same person?" is judged on what ties two identities, not on how alike they look: one person's addresses (work and
personal, old and new, an alias seen once on a mailing) differ in correspondents, subjects and amount of mail, and
seldom share a record. The judge reads each identity on its own (its mail, when, with whom, about what) and then what
the two have in common (the people both write with, the records both are on and which way they went, the subjects both
have), and drops the link only when the records show two people.

Some links need no model: a person in a thread's own group chat, at its events, or working on its shared files took
part in it (the record lists them), so those links (props.direct) get a settled 'keep' (source 'evidence') whether or
not a model may read anything. The user's corrections are verdicts too (source 'user'; graph/corrections.py): never judged again, and the
model sees the user's most similar past corrections of the same claim as examples, so a kind of mistake corrected once
is judged differently afterwards. Like a rejection (graph/derived.py), a link you confirmed holds for the Project its
end was folded into since (a folder's Project that joined the thread it is about, a merge).

`apply_verdicts` puts them on the graph: no derived link joins a pair you rejected (graph/derived.py), a link the
verifier dropped moves to `edges_dropped` (one row per natural key, deleted with its verdict) with the records it cites,
which come back with it once its verdict no longer drops it, and every other verdict rides on its link (props.verdict,
reason, confidence, verified_by), where the explorer reads it. A dropped link is judged again as a live one is, when
what its verdict was made on changed (the instructions or its records): every stage proposes its links again on each
build but entity resolution, which keeps two identities the checker said are two people apart, so the checker reads
those dropped links itself (HELD_BACK), named and described as the graph would be with them (`_joined`).

The judge reads only what may reach a model (igneous/llm.py): evidence from opted-in sources, only edges whose two
ends a prompt may name, an identity's key (an address, a number, a profile) only when a record from an opted-in
source carries it, else what kind of key it is, a mail domain only where such a record carries an address, and in a
reason an organization's name only where a prompt may name it. An edge it may see no evidence for is left as it is.
"""
import hashlib
import json
import re
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import when
from igneous.config import settings
from igneous.graph.derived import inferred

# Relationships derived by heuristics, and what each claims, phrased for the judge. A third key part names a variant
# by the kind of node A is.
CLAIMS = {
    ("PART_OF", "threads"): "this record (A) is about this trip, class, job or project (B): B is its subject or one of "
                            "them (planning it, a dinner or a booking during it, work on it, news or a question about "
                            "it), whoever it is from. A record that names B only in passing, about something else, is "
                            "NOT",
    ("PART_OF", "threads", "group"): "this group chat or calendar series (A) is about this thread of the person's life "
                                     "(B): it was where the thread was planned or held, not just a chat or event "
                                     "that mentioned it once",
    ("INVOLVED_IN", "threads"): "this person took part in this thread (went on the trip, took the class, worked on "
                                "the project). Asking about it, hearing about it afterwards, or planning a different "
                                "one (another year) is NOT taking part",
    ("RELATED_TO", "threads"): "this person is connected to this thread (talked about it, helped, was told about it)",
    ("RELATED_TO", "threads", "evidence"): "this record (A) shows that this thread of the person's life (B) happened: "
                                           "it is about the thread itself while it was going on, like a booking, a "
                                           "confirmation, a ticket or a notice for it, a search or a page about it, or a "
                                           "visit to a place in it. A record that only shares a word with it is NOT",
    ("PART_OF", "entities"): "the item belongs to this project",
    ("INVOLVED_IN", "entities"): "this person works on or takes part in this project",
    ("RELATED_TO", "entities", "evidence"): "this record (A) shows this project (B) going on: it is about the project "
                                            "itself, like a notice or a confirmation for it, or a search or a page "
                                            "about it. A record that only shares a word with it is NOT",
    ("WORKED_AT", "organizations"): "this person worked at / was a member of this organization (at a school: studied, "
                                    "taught or worked there)",
    ("SAME_AS", "er"): "these two identities (addresses, numbers or profiles) are the same human",
    ("INTRODUCED", "relationship-history"): "A and B were introduced to each other by the introducer named with the "
                                            "edge: the introducer wrote to both of them together, and A and B had not "
                                            "talked before",
    ("PART_OF", "hierarchy"): "this project / thread is part of (or run under) this larger program or organization",
    ("PART_OF", "backbone"): "this thread (a class, project or job) was done at or for this organization or school",
    ("PART_OF", "backbone", "role"): "this thread (a class, project or piece of work) was done in this role (B: a "
                                     "position or degree the person held at an organization, as their resume or "
                                     "LinkedIn lists it), not merely at the same time as it",
    ("RELATED_TO", "thread-resolution"): "these two threads are related as stated (e.g. interviews for, same client as)",
}
MAX_EVIDENCE = 6
SNIPPET = 280
BATCH = 12          # edges judged per model call (same claim)
BUDGET = 400        # model calls per run (cheap and strong); the rest wait for the next run
EXAMPLES = 4        # your past corrections shown as examples per call
PEOPLE = 5          # correspondents named for each identity of a same-person pair, and for the two in common
SUBJECTS = 4        # subjects named likewise
MAILING = 10        # recipients beyond which a record is a mailing: it says little about who reads an address on it
SIGNED = 160        # characters of the end of an identity's own words in its latest mail: how it signs

# How the judge decides a claim: a link the records don't show is wrong...
STRICT = ("For each edge decide from the evidence alone: keep (the records show it), drop (they don't: e.g. only a "
          "passing mention, a mass mailing, a coincidence of names), or unsure. Give a confidence 0-1 and one short "
          "reason a person would understand, naming the records ('3 emails with them planning the trip', 'only on a "
          "40-person club newsletter'). Be strict: a relationship the records don't show is a drop.")
# ...except that one person's two addresses seldom show it, so "not the same person" needs records that show two.
SAME_PERSON = ("For each edge decide from the evidence alone, knowing that one person's addresses rarely look alike: "
               "a work and a personal address, an old and a new one, or an alias seen once on a mailing differ in "
               "correspondents, subjects, dates and amount of mail, and seldom share a message. Such differences, and "
               "records too thin to show much, are never a reason to drop. Keep when their names can be one person's "
               "(the same name, a nickname or short form in any language, an initial for a name) and something ties "
               "them: correspondents or subjects in common, mail between the two, one answering mail that went to the "
               "other, the same signature, or the same name at one organization. Drop only when the records show two "
               "people: names that can't be one person's (different first names that aren't forms of one name, "
               "different middle initials or generational suffixes), the two signing their own mail as different "
               "people (other names, roles or places), two addresses each busy over the same months with circles that "
               "never meet, or one of them a shared or role mailbox rather than a person. Otherwise answer unsure. "
               "Give a confidence 0-1 and one short reason a person would understand, naming what decided it ('the "
               "same name at one company, 3 correspondents in common', 'different middle initials').")


def claim_of(edge: dict) -> tuple:
    """The claim an edge makes: (type, extractor), or its variant for the kind of node at A: a group chat or calendar
    series about a thread (a one-off event is a record of it like any other), or a record that only shows a Project
    going on (its evidence: a notice, a search, a place; every RELATED_TO the entities stage writes, and the threads
    stage's from anything but a person); or at B: a role, for a thread the backbone placed under one."""
    kind = (edge["type"], edge["extractor"])
    if kind == ("PART_OF", "threads") and (edge["src_type"] == "Thread"
                                           or (edge["src_type"] == "Event" and edge.get("src_series"))):
        return (*kind, "group")
    if kind == ("RELATED_TO", "entities") or (kind == ("RELATED_TO", "threads") and edge["src_type"] != "Person"):
        return (*kind, "evidence")
    if kind == ("PART_OF", "backbone") and edge.get("dst_kind") == "role":
        return (*kind, "role")
    return kind


def system(claim: tuple) -> str:
    """The judge's instructions for one claim."""
    return ("You check relationships in someone's personal knowledge graph against the records that support them. "
            f"Claim for every edge below: A -> B means {CLAIMS[claim]}. "
            f"{SAME_PERSON if claim[0] == 'SAME_AS' else STRICT} When an edge says more records are in sources not "
            "shared with you and the records shown don't settle it, answer unsure. Answer for every edge, by its "
            "number.")


SCHEMA = {"type": "object", "additionalProperties": False, "required": ["edges"], "properties": {"edges": {
    "type": "array", "items": {"type": "object", "additionalProperties": False,
                               "required": ["edge", "verdict", "confidence", "reason"],
                               "properties": {"edge": {"type": "integer"},
                                              "verdict": {"enum": ["keep", "drop", "unsure"]},
                                              "confidence": {"type": "number"},
                                              "reason": {"type": "string"}}}}}}


def _edges(s: Session) -> list[dict]:
    """Derived edges with their natural keys and evidence item ids, in a stable order."""
    claims = sorted({f"{c[0]}|{c[1]}" for c in CLAIMS})
    rows = s.execute(text("""
        SELECT e.id, e.type, e.extractor, e.props, a.id AS src_id, b.id AS dst_id,
               a.type || ':' || a.key AS src_key, a.name AS src_name,
               a.type AS src_type, COALESCE((a.props->>'series')::boolean, false) AS src_series,
               b.type || ':' || b.key AS dst_key, b.name AS dst_name, b.type AS dst_type, b.props->>'kind' AS dst_kind,
               a.props->'terms' AS src_terms, b.props->'terms' AS dst_terms, b.props->'domains' AS dst_domains,
               (SELECT array_agg(x ORDER BY x) FROM (
                   SELECT DISTINCT ev.source_item_id AS x FROM edge_evidence ev WHERE ev.edge_id = e.id
                   UNION SELECT e.source_item_id WHERE e.source_item_id IS NOT NULL) q) AS items
        FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
        WHERE e.type || '|' || e.extractor = ANY(:claims)
        ORDER BY e.type, e.extractor, src_key, dst_key
    """), {"claims": claims}).mappings().all()
    return [dict(r) for r in rows]


# The claims whose stage keeps a pair the checker dropped apart and never proposes their link again: entity resolution
# holds two identities the checker confidently said are two people apart (graph/resolve.py `rejected`). Nothing brings
# such a link back before the judge, so the checker judges its dropped links again itself (`_dropped`). Every other
# stage proposes its links again on every build, and a dropped one is judged as a live one.
HELD_BACK = (("SAME_AS", "er"),)


def _dropped(s: Session) -> list[dict]:
    """The links of a HELD_BACK claim the checker dropped, between nodes that are still there and with no live link in
    their place, as `_edges` gives a live link (`dropped` marks them): their records are those they cited when dropped
    that remain."""
    rows = s.execute(text("""
        SELECT d.id, d.type, d.extractor, d.props - 'verdict' - 'reason' - 'cited' AS props, a.id AS src_id,
               b.id AS dst_id, d.src_key, a.name AS src_name, a.type AS src_type,
               COALESCE((a.props->>'series')::boolean, false) AS src_series, d.dst_key, b.name AS dst_name,
               b.type AS dst_type, b.props->>'kind' AS dst_kind, a.props->'terms' AS src_terms,
               b.props->'terms' AS dst_terms, b.props->'domains' AS dst_domains,
               (SELECT array_agg(x ORDER BY x) FROM (
                   SELECT c.source_item_id AS x
                   FROM jsonb_to_recordset(COALESCE(d.props->'cited', '[]')) AS c(source_item_id bigint)
                   JOIN source_items si ON si.id = c.source_item_id
                   UNION SELECT si.id FROM source_items si WHERE si.id = d.source_item_id) q) AS items
        FROM edges_dropped d
        JOIN nodes a ON a.type || ':' || a.key = d.src_key JOIN nodes b ON b.type || ':' || b.key = d.dst_key
        WHERE d.type || '|' || d.extractor = ANY(:claims)
          AND NOT EXISTS (SELECT 1 FROM edges e WHERE e.type = d.type AND e.extractor = d.extractor
                          AND ((e.src = a.id AND e.dst = b.id) OR (e.src = b.id AND e.dst = a.id)))
        ORDER BY d.type, d.extractor, d.src_key, d.dst_key
    """), {"claims": [f"{t}|{x}" for t, x in HELD_BACK]}).mappings().all()
    return [{**r, "dropped": True} for r in rows]


@contextmanager
def _joined(s: Session, a: int, b: int):
    """The graph as it would be with a same-person link between `a` and `b`: their identity clusters one (`canonical`),
    inside a savepoint undone on leaving. A dropped link is named (llm.nameable reads a person's records through their
    identities) and described in it as it was while live, so it is judged as a live one is, and what it is judged on
    holds once it is back."""
    nested = s.begin_nested()
    try:
        s.execute(text("""
            WITH h AS (SELECT COALESCE((SELECT canonical_id FROM canonical WHERE node_id = :a), :a) AS a,
                              COALESCE((SELECT canonical_id FROM canonical WHERE node_id = :b), :b) AS b),
            m AS (SELECT c.node_id FROM canonical c, h WHERE c.canonical_id IN (h.a, h.b)
                  UNION SELECT a FROM h UNION SELECT b FROM h)
            INSERT INTO canonical (node_id, canonical_id) SELECT m.node_id, h.a FROM m, h
            ON CONFLICT (node_id) DO UPDATE SET canonical_id = EXCLUDED.canonical_id
        """), {"a": a, "b": b})
        yield
    finally:
        nested.rollback()


_REPLY = re.compile(r"^\s*((re|fwd?|aw|sv)\s*:\s*)+", re.I)
# Where a message's own words end: a quoted reply or forward, or a disclaimer.
_QUOTED = re.compile(r"^\s*(>|from:|-{2,}\s*(original|forwarded)|-{5,}|_{5,}|\*{5,})|wrote:\s*$", re.I | re.M)


def _subject(title: str) -> str:
    """A record's subject without its reply and forward prefixes, so a thread's messages read as one subject."""
    return re.sub(r"\s+", " ", _REPLY.sub("", title)).strip()


def _signed(body: str) -> str:
    """The end of a message's own words, where its writer signs: what comes before any quoted reply, forward or
    disclaimer, its last SIGNED characters."""
    end = _QUOTED.search(body)
    return re.sub(r"\s+", " ", body[:end.start()] if end else body).strip()[-SIGNED:]


def _records(s: Session, nid: int, sources: frozenset[str]) -> dict:
    """What one identity's opted-in records show of it: each record it sent, received or attended (role, when, subject,
    recipients), how its latest mail ends (`_signed`), and the people it exchanged them with (the recipients of what it
    sent, the sender of what it received, the others at its events), each as their identity head with how many
    records they share. A service is no correspondent."""
    rows = s.execute(text("""
        SELECT r.m, r.role, si.occurred_at, coalesce(si.title, '') AS title,
               (SELECT count(*) FROM edges x WHERE x.src = r.m AND x.type = 'RECEIVED') AS recipients
        FROM (SELECT dst AS m, 'sent' AS role FROM edges WHERE src = :i AND type = 'SENT'
              UNION SELECT src, 'received' FROM edges WHERE dst = :i AND type = 'RECEIVED'
              UNION SELECT dst, 'attended' FROM edges WHERE src = :i AND type = 'ATTENDED') r
        JOIN nodes mn ON mn.id = r.m JOIN source_items si ON si.id = mn.source_item_id
        WHERE si.source = ANY(CAST(:src AS text[]))
        ORDER BY r.m, r.role
    """), {"i": nid, "src": sorted(sources)}).mappings().all()
    by_role = {role: [r["m"] for r in rows if r["role"] == role] for role in ("sent", "received", "attended")}
    peers = dict(s.execute(text("""
        WITH p AS (SELECT dst AS p, src AS m FROM edges WHERE src = ANY(CAST(:sent AS bigint[])) AND type = 'RECEIVED'
                   UNION SELECT src, dst FROM edges WHERE dst = ANY(CAST(:received AS bigint[])) AND type = 'SENT'
                   UNION SELECT src, dst FROM edges WHERE dst = ANY(CAST(:attended AS bigint[])) AND type = 'ATTENDED')
        SELECT COALESCE(c.canonical_id, p.p), count(DISTINCT p.m) FROM p JOIN nodes pn ON pn.id = p.p
        LEFT JOIN canonical c ON c.node_id = p.p
        WHERE pn.type = 'Person' AND p.p <> :i AND COALESCE(pn.props->>'kind', '') <> 'service'
        GROUP BY 1
    """), {"i": nid, **by_role}).all()) if rows else {}
    bodies = s.execute(text("""
        SELECT si.body_text FROM nodes m JOIN source_items si ON si.id = m.source_item_id
        WHERE m.id = ANY(CAST(:sent AS bigint[])) AND coalesce(si.body_text, '') <> ''
        ORDER BY si.occurred_at DESC NULLS LAST, si.id DESC LIMIT 3
    """), {"sent": by_role["sent"]}).scalars().all() if by_role["sent"] else []
    return {"records": [dict(r) for r in rows], "peers": peers, "signed": [end for end in map(_signed, bodies) if end]}


def _signs(ends: list[str], name: str) -> str:
    """How an identity signs: the first of its latest mail's ends that names it (a word of its name), since mail it
    sends with someone else's words (a forward, an assistant's note for another) shows nothing of who it is."""
    words = [w for w in re.findall(r"[a-z]+", name.lower()) if len(w) > 2]
    return next((end for end in ends if any(re.search(rf"\b{w}\b", end.lower()) for w in words)), "")


def _identifier(s: Session, nid: int | None, key: str, sources: frozenset[str]) -> str:
    """An identity's key (an address, a number, a profile) as a prompt may give it: itself when a record from an
    opted-in source carries it (the records the spine built the identity `nid` from), else only what kind of key it
    is, with an address's domain when an opted-in record carries an address there."""
    src = sorted(sources)
    carried = nid is not None and s.execute(text("""
        SELECT EXISTS (SELECT 1 FROM spine_node_support x JOIN source_items si ON si.id = x.source_item_id
                       WHERE x.node_id = :n AND si.source = ANY(CAST(:src AS text[])))"""),
                                            {"n": nid, "src": src}).scalar()
    if carried:
        return key
    if "@" in key:
        domain = key.rsplit("@", 1)[1]
        return f"an address at {domain}" if _domain_shown(s, domain, sources) else "an email address"
    kinds = {"linkedin": "a LinkedIn profile", "github": "a GitHub account", "name": "a name found in a record's text"}
    if ":" in key and key.split(":", 1)[0] in kinds:
        return kinds[key.split(":", 1)[0]]
    return "a phone number" if re.fullmatch(r"\+?\d[\d\s().-]{5,}", key) else "a chat handle"


def _domain_shown(s: Session, domain: str, sources: frozenset[str]) -> bool:
    """Whether a prompt may give a mail domain: a record from an opted-in source carries an address there."""
    return s.execute(text("""
        SELECT EXISTS (SELECT 1 FROM nodes p JOIN spine_node_support x ON x.node_id = p.id
                       JOIN source_items si ON si.id = x.source_item_id
                       WHERE p.type = 'Person' AND right(p.key, length(:at)) = :at
                         AND si.source = ANY(CAST(:src AS text[])))"""),
                     {"at": "@" + domain.lower(), "src": sorted(sources)}).scalar()


_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_NUMBER = re.compile(r"\+\d[\d ().-]{6,}\d")
_DOMAIN = re.compile(r"(?<![\w@.-])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?![\w.-])", re.I)


def _disclosed(s: Session, reason: str, sources: frozenset[str]) -> str:
    """A stage's reason ("wrote with you from dana@school.test", "two-way mail with 5 people at acme.test", "a class you
    took while at State University") as a prompt may give it: each address or phone number in it as an identity's key
    (`_identifier`: itself when an opted-in record carries it, else its kind), each mail domain only where an opted-in
    record carries an address there, and an organization's name only where a prompt may name it (llm.nameable)."""
    from igneous.llm import nameable

    def key(m: re.Match) -> str:
        found = m.group(0).lower()
        nid = s.execute(text("SELECT id FROM nodes WHERE type = 'Person' AND key = :k"), {"k": found}).scalar()
        return _identifier(s, nid, found, sources)

    def domain(m: re.Match) -> str:
        found = m.group(0).lower()
        mail = s.execute(text("SELECT EXISTS (SELECT 1 FROM nodes WHERE type = 'Person' AND key LIKE :at)"),
                         {"at": "%@" + found}).scalar()  # a domain holds no LIKE wildcard (`_DOMAIN`)
        return m.group(0) if not mail or _domain_shown(s, found, sources) else "an email domain"

    out = _DOMAIN.sub(domain, _NUMBER.sub(key, _ADDRESS.sub(key, reason)))
    orgs = s.execute(text("""SELECT id, name FROM nodes WHERE type = 'Organization' AND length(name) >= 3
                             AND strpos(lower(:r), lower(name)) > 0"""), {"r": out}).all()
    shown = nameable(s, [o.id for o in orgs], sources) if orgs else {}
    hidden = sorted({o.name for o in orgs if o.id not in shown}, key=len, reverse=True)
    if hidden:  # in one pass, so a name inside one a prompt may give ("Lakeshore" in "Lakeshore University") stays
        kept = [m.span() for o in orgs if o.id in shown
                for m in re.finditer(rf"(?<!\w){re.escape(o.name)}(?!\w)", out, re.I)]
        out = re.sub(r"(?<!\w)(?:" + "|".join(map(re.escape, hidden)) + r")(?!\w)",
                     lambda m: m.group(0) if any(a <= m.start() and m.end() <= b for a, b in kept)
                     else "an organization", out, flags=re.I)
    return out


def _count(n: int, thing: str) -> str:
    return f"{n} {thing}" if n == 1 else f"{n} {thing}s"


def _side(s: Session, nid: int, info: dict, names: dict[int, str], apart: set[int], sources: frozenset[str]) -> str:
    """One identity of a same-person pair on its own: its name, its key as a prompt may give it, how much of its mail
    the judge can see and when, who it writes with most, about what, and how it signs. Only names a prompt may use
    (llm.nameable), and a contact card is said to name it only when the card is in an opted-in source."""
    from igneous.graph.spine import RANK_CARD

    key, card, unseen = s.execute(text("""
        SELECT n.key,
               COALESCE(n.props->>'named_by', '') = 'contacts' AND EXISTS (
                   SELECT 1 FROM spine_node_support x JOIN source_items si ON si.id = x.source_item_id
                   WHERE x.node_id = n.id AND x.rank = :card AND x.name = n.name
                     AND si.source = ANY(CAST(:src AS text[]))),
               EXISTS (SELECT 1 FROM spine_node_support x JOIN source_items si ON si.id = x.source_item_id
                       WHERE x.node_id = n.id AND NOT (si.source = ANY(CAST(:src AS text[]))))
        FROM nodes n WHERE n.id = :n"""), {"n": nid, "card": RANK_CARD, "src": sorted(sources)}).one()
    head = (f"'{names.get(nid, '(not shared)')}'{' named by your contact card' if card else ''} "
            f"({_identifier(s, nid, key, sources)}): ")
    elsewhere = "; more of its records are in sources not shared with you" if unseen else ""
    records = info["records"]
    if not records:
        return head + "no records shared with you" + elsewhere
    received = [r for r in records if r["role"] == "received"]
    mailings = sum(r["recipients"] > MAILING for r in received)
    attended = sum(r["role"] == "attended" for r in records)
    months = sorted(when.day(r["occurred_at"])[:7] for r in records if r["occurred_at"])
    many = "all" if mailings == len(received) else str(mailings)
    parts = [f"{sum(r['role'] == 'sent' for r in records)} sent",
             f"{len(received)} received" + (f" ({many} to over {MAILING} people)" if mailings else "")]
    parts += [_count(attended, "event")] if attended else []
    parts += [months[0] + (f" to {months[-1]}" if months[-1] != months[0] else "")] if months else []
    peers = sorted(((p, c) for p, c in info["peers"].items() if p not in apart), key=lambda pc: (-pc[1], pc[0]))
    named = [f"{names[p]} ({c})" for p, c in peers if p in names][:PEOPLE]
    subjects: dict[str, list[float]] = {}  # the most frequent first, then the latest
    for r in records:
        if subject := _subject(r["title"]):
            subjects.setdefault(subject, []).append(r["occurred_at"].timestamp() if r["occurred_at"] else 0.0)
    top = sorted(subjects, key=lambda t: (-len(subjects[t]), -max(subjects[t]), t))[:SUBJECTS]
    return (head + ", ".join(parts) + f"; writes with {'1 person' if len(peers) == 1 else f'{len(peers)} people'}"
            + (f"{':' if len(peers) <= PEOPLE else ', most often'} {', '.join(named)}" if named else "")
            + ("; subjects: " + "; ".join(t[:60] + (f" ({len(subjects[t])})" if len(subjects[t]) > 1 else "")
                                          for t in top) if top else "")
            + (f"; signs its mail \"...{signs}\"" if (signs := _signs(info["signed"], names.get(nid, ""))) else "")
            + elsewhere)


def _describe_identity(s: Session, edge: dict, sources: frozenset[str]) -> str:
    """A same-person pair as the judge reads it: each identity on its own (`_side`), then what ties the two: the
    people both write with (never you, whom everyone in your mail shares, nor the pair's own identities), the records
    both are on and which way they went between the two, the mail one answered that went to the other, and the
    subjects both have. Two addresses of one human seldom share a record, so these are counted, never required."""
    from igneous.graph import identity
    from igneous.llm import nameable

    a, b = edge["src_id"], edge["dst_id"]
    apart = {a, b, *identity.heads(s, [a, b]).values(), identity.self_id(s)} - {None}
    ia, ib = _records(s, a, sources), _records(s, b, sources)

    def ranked(peers, count) -> list[int]:
        return sorted((p for p in peers if p not in apart), key=lambda p: (-count(p), p))

    common = ranked(ia["peers"].keys() & ib["peers"].keys(), lambda p: min(ia["peers"][p], ib["peers"][p]))
    names = nameable(s, [a, b, *ranked(ia["peers"], ia["peers"].get)[:2 * PEOPLE],
                         *ranked(ib["peers"], ib["peers"].get)[:2 * PEOPLE], *common[:2 * PEOPLE]], sources)
    shown = [names[p] for p in common if p in names][:PEOPLE]
    roles = [{role: {r["m"] for r in info["records"] if r["role"] == role} for role in ("sent", "received")}
             for info in (ia, ib)]
    together = {r["m"] for r in ia["records"]} & {r["m"] for r in ib["records"]}
    a_to_b, b_to_a = (len(roles[0]["sent"] & roles[1]["received"]), len(roles[1]["sent"] & roles[0]["received"]))
    # One answering mail that went to the other and not to itself: one person replying from their other address.
    answered = [s.execute(text("""
        SELECT count(DISTINCT src) FROM edges WHERE type = 'REPLIES_TO' AND src = ANY(CAST(:sent AS bigint[]))
          AND dst = ANY(CAST(:other AS bigint[]))"""), {"sent": sorted(mine["sent"]),
                                                       "other": sorted(theirs["received"] - mine["received"])}).scalar()
                if mine["sent"] and theirs["received"] else 0 for mine, theirs in ((roles[0], roles[1]),
                                                                                    (roles[1], roles[0]))]
    subjects = [{_subject(r["title"]).lower(): _subject(r["title"]) for r in info["records"]} for info in (ia, ib)]
    both = sorted(subjects[0].keys() & subjects[1].keys() - {""})
    ties = [_count(len(common), "correspondent") + (f" ({', '.join(shown)})" if shown else ""),
            _count(len(together), "record") + " both are on"
            + (f" (A wrote to B on {a_to_b}, B to A on {b_to_a})" if a_to_b or b_to_a else ""),
            *([f"A answered {_count(answered[0], 'message')} that went to B, B answered {answered[1]} that went to A"]
              if any(answered) else []),
            _count(len(both), "subject") + (f" ({'; '.join(subjects[0][t][:60] for t in both[:SUBJECTS])})"
                                             if both else "")]
    return (f"A: {_side(s, a, ia, names, apart, sources)}\nB: {_side(s, b, ib, names, apart, sources)}\n"
            f"In common: {'; '.join(ties)}")


def _evidence(s: Session, edge: dict, sources: frozenset[str]) -> tuple[list[dict], bool]:
    """What the judge reads, and whether records it may not see also exist. Item evidence when the edge has it;
    otherwise the items that connect both ends (shared messages/events for people, or the thread's items the
    person appears in). Only items from opted-in sources are shown."""
    ids = [i for i in (edge["items"] or []) if i]
    if not ids and edge["dst_type"] == "Project":
        # A membership with no recorded evidence: the project's own items this person is on (not anything they
        # share with its members elsewhere, which is how an unrelated work meeting got read as evidence).
        ids = list(s.execute(text("""
            WITH a AS (SELECT :a AS id UNION SELECT node_id FROM canonical WHERE canonical_id = :a)
            SELECT DISTINCT n.source_item_id FROM edges pe JOIN nodes n ON n.id = pe.src
            JOIN edges x ON (x.dst = n.id AND x.type IN ('SENT', 'ATTENDED') AND x.src IN (SELECT id FROM a))
                         OR (x.src = n.id AND x.type = 'RECEIVED' AND x.dst IN (SELECT id FROM a))
            WHERE pe.dst = :b AND pe.type = 'PART_OF' AND n.source_item_id IS NOT NULL
            ORDER BY n.source_item_id DESC LIMIT 40
        """), {"a": edge["src_id"], "b": edge["dst_id"]}).scalars())
    if not ids:
        ids = list(s.execute(text("""
            WITH a AS (SELECT :a AS id UNION SELECT node_id FROM canonical WHERE canonical_id = :a),
            b AS (SELECT :b AS id UNION SELECT node_id FROM canonical WHERE canonical_id = :b),
            ia AS (SELECT dst AS m FROM edges WHERE src IN (SELECT id FROM a) AND type IN ('SENT', 'ATTENDED')
                   UNION SELECT src FROM edges WHERE dst IN (SELECT id FROM a) AND type = 'RECEIVED'),
            ib AS (SELECT dst AS m FROM edges WHERE src IN (SELECT id FROM b) AND type IN ('SENT', 'ATTENDED')
                   UNION SELECT src FROM edges WHERE dst IN (SELECT id FROM b) AND type = 'RECEIVED'
                   UNION SELECT src FROM edges WHERE dst IN (SELECT id FROM b) AND type = 'PART_OF')
            SELECT DISTINCT n.source_item_id FROM ia JOIN ib USING (m) JOIN nodes n ON n.id = ia.m
            WHERE n.source_item_id IS NOT NULL ORDER BY n.source_item_id DESC LIMIT 40
        """), {"a": edge["src_id"], "b": edge["dst_id"]}).scalars())
    if not ids:
        return [], False
    rows = s.execute(text(f"""
        SELECT si.id, si.source, si.occurred_at, {when.date_only_sql('si')} AS date_only,
               coalesce(si.title, '') AS title, left(coalesce(si.body_text, ''), 1200) AS body,
               (SELECT count(*) FROM jsonb_array_elements(COALESCE(si.raw_meta->'to', '[]') || COALESCE(si.raw_meta->'cc', '[]'))) AS recipients,
               EXISTS (SELECT 1 FROM source_items o WHERE o.id = ANY(:ids)
                       AND NOT (o.source = ANY(CAST(:src AS text[])))) AS unseen
        FROM source_items si WHERE si.id = ANY(:ids) AND si.source = ANY(CAST(:src AS text[]))
        ORDER BY si.occurred_at DESC NULLS LAST, si.id DESC LIMIT :n
    """), {"ids": ids, "src": sorted(sources), "n": MAX_EVIDENCE}).mappings().all()
    # No row from an opted-in source means every one of these records is unseen.
    return [dict(r) for r in rows], (rows[0]["unseen"] if rows else True)


def _snippet(item: dict, terms: list[str], near: list[str] = ()) -> str:
    """The part of the item that mentions the claim, not just its first lines: around the first of `terms` it names
    (else of `near`, the other end's names and terms), and around both when both fit (a resume's role and the project
    it names further on)."""
    body = re.sub(r"\s+", " ", item["body"])
    low = body.lower()
    at, other = (next((i for t in ts if t and (i := low.find(t.lower())) >= 0), None) for ts in (terms, near))
    if at is None:
        at, other = other, None
    if at is None:
        return body[:SNIPPET]
    mid = (at + other) // 2 if other is not None and abs(other - at) < SNIPPET * 3 // 4 else at
    return body[max(0, mid - SNIPPET // 2): mid + SNIPPET // 2]


def _examples(s: Session, claim: tuple, batch: list[dict], sources: frozenset[str], k: int = EXAMPLES) -> list[str]:
    """Your own corrections of this claim, the most similar to the batch first (about the same thing or person, then
    the most recent), as lines a prompt may show: both ends named (llm.nameable), with the reason you gave. They are
    your verdicts on links of the claim's own extractor, those you made whatever made the link (extractor 'user':
    "not the same person" is one, graph/corrections.py `split`), and the links of its kind you added yourself (a fact,
    "same person as"), each a 'keep'."""
    from igneous.llm import nameable

    verdicts, keyed = verdicts_now(s)
    rows = [dict(r) for r in s.execute(text(f"""
        SELECT * FROM (
            SELECT v.src_key, v.dst_key, v.verdict, v.reason, a.id AS a, b.id AS b, v.updated_at AS at FROM {verdicts} v
            JOIN nodes a ON a.type || ':' || a.key = v.src_key JOIN nodes b ON b.type || ':' || b.key = v.dst_key
            WHERE v.source = 'user' AND v.type = :t AND v.extractor IN (:x, 'user')
            UNION ALL
            SELECT o.node_keys[1], o.node_keys[2], 'keep', COALESCE(o.data->'props'->>'why', 'you added it'), a.id,
                   b.id, o.created_at FROM overrides o
            JOIN nodes a ON a.type || ':' || a.key = o.node_keys[1] JOIN nodes b ON b.type || ':' || b.key = o.node_keys[2]
            WHERE o.op = 'link' AND o.value = :t AND o.undone_at IS NULL AND COALESCE(o.data->>'by', 'user') = 'user'
        ) yours ORDER BY at DESC, src_key, dst_key LIMIT :n
    """), {"t": claim[0], "x": claim[1], "n": k * 10, **keyed}).mappings()]
    near = {e["dst_key"] for e in batch} | {e["src_key"] for e in batch}
    rows.sort(key=lambda r: (r["dst_key"] not in near and r["src_key"] not in near))
    names = nameable(s, [r["a"] for r in rows] + [r["b"] for r in rows], sources)
    return [f"  - {names[r['a']]} -> {names[r['b']]}: {r['verdict']}" + (f" ({r['reason']})" if r.get("reason") else "")
            for r in rows if r["a"] in names and r["b"] in names][:k]


def _grounds(s: Session, edge: dict, sources: frozenset[str]) -> dict:
    """What a link rests on, as a prompt may give it (`_disclosed`): the reason its stage gave for it (props.why: "wrote
    with you from dana@school.test", "what you wrote about your intern role names Heron") and, for an organization at
    B, the domains its people write from."""
    why = (edge.get("props") or {}).get("why")
    why = "; ".join(why) if isinstance(why, list) else why
    domains = edge.get("dst_domains") if edge["dst_type"] == "Organization" else None
    return {"why": _disclosed(s, why, sources) if why else "",
            "domains": [d for d in domains or [] if _domain_shown(s, d, sources)]}


def _describe(edge: dict, evidence: list[dict], unseen: bool = False, names: dict[int, str] | None = None,
              grounds: dict | None = None) -> str:
    """One edge as the judge reads it: both ends by the names a prompt may use (`names`, llm.nameable; any other is
    not shared), the introducer of an introduction, what it rests on (`_grounds`), and its evidence, each record from
    the part that names its ends."""
    names, grounds = names or {}, grounds or {}
    src, dst = names.get(edge["src_id"], "(not shared)"), names.get(edge["dst_id"], "(not shared)")
    terms = [[name, *(edge.get(f"{end}_terms") or [])] for name, end in ((dst, "dst"), (src, "src"))]
    lines = [f"  - [{e['source']}, {when.record_day(e['occurred_at'], e.get('date_only', False))}"
             f"{f', {e['recipients']} recipients' if e['recipients'] else ''}] "
             f"{e['title'][:100]} :: {_snippet(e, *terms)}" for e in evidence if e.get("occurred_at")]
    about = [edge.get("dst_kind")] + ([f"its addresses are at {', '.join(grounds['domains'])}"]
                                      if grounds.get("domains") else [])
    head = (f"A = {edge['src_type']} '{src}'; B = {edge['dst_type']} '{dst}'"
            + (f" ({'; '.join(a for a in about if a)})" if any(about) else ""))
    introducer = (edge.get("props") or {}).get("introducer")
    if edge["type"] == "INTRODUCED" and introducer is not None:
        head += f"; introducer = '{names.get(int(introducer), '(not shared)')}'"
    if grounds.get("why"):
        head += f"\nProposed because: {grounds['why']}"
    body = "\n".join(lines) or "  (no evidence items)"
    if unseen:
        body += "\n  (more records about them are in sources not shared with you)"
    return f"{head}\nEvidence:\n{body}"


def digest(claim: tuple, desc: str) -> str:
    """What a verdict was made on: the judge's instructions for the claim and the edge as described."""
    return hashlib.sha256((system(claim) + "\n" + desc).encode()).hexdigest()


def _prompt(s: Session, claim: tuple, batch: list[tuple[dict, str, str]], sources: frozenset[str]) -> str:
    """A batch of edges of one claim as the judge reads them, after your corrections of the claim most like them."""
    examples = _examples(s, claim, [e for e, _d, _g in batch], sources)
    ex = ("The person has corrected these before (follow the same judgment):\n" + "\n".join(examples) + "\n\n"
          if examples else "")
    return ex + "\n\n".join(f"### Edge {i}\n{desc}" for i, (_e, desc, _d) in enumerate(batch))


def _answers(out: dict, n: int) -> dict[int, dict]:
    """The verdicts in the model's answer to a batch of `n` edges, by number, for every edge it answered: none at all
    when it numbers an edge outside the batch, or one twice (its verdicts can't be matched to their edges)."""
    answers = out.get("edges") or []
    numbers = [a.get("edge") for a in answers]
    if len(set(numbers)) != len(numbers) or any(not isinstance(i, int) or not 0 <= i < n for i in numbers):
        return {}
    return {a["edge"]: a for a in answers if a.get("verdict") in ("keep", "drop", "unsure")}


def _judged(s: Session, planned: list[tuple], sources: frozenset[str]):
    """Each planned call ((claim, batch, model): None for the strong model) with its verdicts (`_answers`), in order,
    IGNEOUS_LLM_WORKERS calls at a time. A failed call answers nothing, and its edges are asked again next run; once
    the model can't be used at all (off, or no key), no more calls are made."""
    from igneous.llm import LLMDisabled, concurrently, structured

    def ask(claim: tuple, batch: list, model: str | None):
        prompt = _prompt(s, claim, batch, sources)  # read here, on the caller's thread
        return lambda: structured(system(claim), prompt, SCHEMA, max_tokens=400 + 160 * len(batch), model=model)[0]

    for call, out in zip(planned, concurrently(ask(*call) for call in planned), strict=True):
        if isinstance(out, LLMDisabled):
            return
        yield call, {} if isinstance(out, Exception) else _answers(out, len(call[1]))


def _batches(edges: list) -> list[list]:
    return [edges[i:i + BATCH] for i in range(0, len(edges), BATCH)]


def _judge(claim: tuple) -> str | None:
    """The model that judges a claim first: the cheap one, except for whether two identities are one person, which
    the strong model (None) judges from the start. Its drop keeps the two apart through any others (graph/resolve.py
    `rejected`), and the cheap model both drops one person's addresses for looking unalike and keeps two people
    whose middle initials differ."""
    return None if claim[0] == "SAME_AS" else settings.llm_cheap_model


UPSERT_VERDICT = text("""
    INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, confidence, reason, source)
    VALUES (:a, :b, :t, :x, :d, :v, :c, :r, :src)
    ON CONFLICT (src_key, dst_key, type, extractor) DO UPDATE SET evidence = EXCLUDED.evidence,
        verdict = EXCLUDED.verdict, confidence = EXCLUDED.confidence, reason = EXCLUDED.reason,
        source = EXCLUDED.source, updated_at = now()
    WHERE edge_verdicts.source <> 'user'
""")


FORGET_VERDICT = text("""DELETE FROM edge_verdicts WHERE src_key = :a AND dst_key = :b AND type = :t
                          AND extractor = :x AND source = 'evidence'""")


def _store(rows: list[dict], forget: list[dict] = ()) -> None:
    """Store verdicts now, in a transaction of its own (like llm.cache_store), never in the rebuild's: a paid judgment
    outlives a rebuild that fails or is killed later. `forget`: settled verdicts whose direct evidence is gone. Rows
    are written in natural-key order, the order a correction writes its verdicts in (`record_correction`), so the two
    never deadlock."""
    from igneous.db import SessionLocal

    writes = sorted([(_order(r), UPSERT_VERDICT, {"src": "model", **r}) for r in rows]
                    + [(_order(f), FORGET_VERDICT, f) for f in forget], key=lambda w: w[0])
    with SessionLocal() as vs:
        for _key, statement, params in writes:
            vs.execute(statement, params)
        vs.commit()


def verdicts_now(s: Session) -> tuple[str, dict]:
    """`edge_verdicts` as the graph is keyed now, for a FROM clause, with its parameters: a verdict recorded under a
    key that stands for another now (an organization's earlier key, graph/derived.py `rekeyed`) is that key's."""
    from igneous.graph.derived import rekeyed

    return _verdicts(rekeyed(s))


def _verdicts(moved: dict[str, str]) -> tuple[str, dict]:
    """`edge_verdicts` as the graph is keyed now, for a FROM clause, with its parameters: a verdict recorded under a
    key that stands for another now (`moved`, graph/derived.py rekeyed) is that key's, and of two verdicts on one link
    yours wins, then the latest."""
    if not moved:
        return "edge_verdicts", {}
    return """(SELECT DISTINCT ON (src_key, dst_key, type, extractor) * FROM (
                   SELECT COALESCE(ma.new, v.src_key) AS src_key, COALESCE(mb.new, v.dst_key) AS dst_key, v.type,
                          v.extractor, v.evidence, v.verdict, v.confidence, v.reason, v.source, v.updated_at
                   FROM edge_verdicts v
                   LEFT JOIN unnest(CAST(:moved_old AS text[]), CAST(:moved_new AS text[])) AS ma(old, new)
                     ON ma.old = v.src_key
                   LEFT JOIN unnest(CAST(:moved_old AS text[]), CAST(:moved_new AS text[])) AS mb(old, new)
                     ON mb.old = v.dst_key) keyed
               ORDER BY src_key, dst_key, type, extractor, source = 'user' DESC, updated_at DESC)""", {
        "moved_old": sorted(moved), "moved_new": [moved[k] for k in sorted(moved)]}


def _order(row: dict) -> tuple[str, str, str, str]:
    return (row["a"], row["b"], row["t"], row["x"])


def _key(edge: dict) -> tuple[str, str, str, str]:
    return (edge["src_key"], edge["dst_key"], edge["type"], edge["extractor"])


def _row(edge: dict, d: str, verdict: dict) -> dict:
    return {"a": edge["src_key"], "b": edge["dst_key"], "t": edge["type"], "x": edge["extractor"], "d": d,
            "v": verdict["verdict"], "c": verdict.get("confidence"), "r": (verdict.get("reason") or "")[:300]}


def run(s: Session, log=print, budget: int = BUDGET, progress=None) -> dict:
    """Settle the links with direct evidence, judge every other derived edge, and every dropped link of a claim whose
    stage holds it back (HELD_BACK), that has no verdict for what it would be judged on now (storing each batch as it
    arrives), then apply every verdict in the caller's transaction. `progress(count, total)` follows the model
    calls."""
    from igneous.llm import allowed_sources, nameable

    stats = {"judged": 0, "keep": 0, "drop": 0, "unsure": 0, "cached": 0, "calls": 0, "strong": 0, "not_shared": 0,
             "settled": 0, "dropped": 0}
    verdicts, keyed = verdicts_now(s)
    known = {(r[0], r[1], r[2], r[3]): (r[4], r[5], r[6]) for r in s.execute(text(
        f"SELECT src_key, dst_key, type, extractor, evidence, source, verdict FROM {verdicts} v"), keyed)}
    confirmed = {(y["a"], y["b"], y["t"], y["x"]) for y in _confirmed_folded(s)}
    edges = _edges(s)
    # 1. Direct evidence: the record itself lists them (a thread's group chat members, its events' attendees, the
    #    people on its shared files).
    settled, forget, rest = [], [], []
    for edge in edges:
        prior = known.get(_key(edge))
        if (prior and prior[1] == "user") or _key(edge) in confirmed:
            continue  # you decided; never judged again
        if (edge["props"] or {}).get("direct"):
            if prior is None or prior[:2] != ("direct", "evidence"):
                settled.append({**_row(edge, "direct", {"verdict": "keep", "confidence": 1.0,
                                                        "reason": edge["props"].get("why") or "the record lists them"}),
                                "src": "evidence"})
            stats["settled"] += 1
            continue
        if prior and prior[1] == "evidence":
            forget.append({"a": edge["src_key"], "b": edge["dst_key"], "t": edge["type"], "x": edge["extractor"]})
            known.pop(_key(edge))
        rest.append(edge)
    # A dropped link its stage holds back, read as a live one after them: the model's drop is judged again when what it
    # was made on changed (the instructions or the records), and comes back when it no longer drops the link.
    for edge in _dropped(s):
        prior = known.get(_key(edge))
        if prior is None or prior[1] != "model" or _key(edge) in confirmed:
            continue  # yours stands, and your confirmation brings it back with no judge
        stats["dropped"] += 1
        rest.append(edge)
    if settled or forget:
        _store(settled, forget)
    sources = allowed_sources()
    if not settings.llm_enabled or not sources:
        stats["applied"] = apply_verdicts(s)
        return stats
    # 2. The model, for the rest it may read: edges whose two ends a prompt may name, with opted-in evidence.
    intros = [int(e["props"]["introducer"]) for e in rest if e["type"] == "INTRODUCED"
              and (e["props"] or {}).get("introducer") is not None]
    names = nameable(s, [e["src_id"] for e in rest] + [e["dst_id"] for e in rest] + intros, sources)
    todo: dict[tuple, list[tuple[dict, str, str]]] = {}
    strong: dict[tuple, list[tuple[dict, str, str]]] = {}
    # A dropped same-person link is named and described as the graph would be with it (`_joined`), as it was live.
    joined: dict[tuple, str | None] = {}
    for edge in rest:
        if edge.get("dropped") and edge["type"] == "SAME_AS":
            with _joined(s, edge["src_id"], edge["dst_id"]):
                ends = nameable(s, [edge["src_id"], edge["dst_id"]], sources)
                joined[_key(edge)] = (_describe_identity(s, edge, sources)
                                      if edge["src_id"] in ends and edge["dst_id"] in ends else None)
    for edge in rest:
        named = (joined[_key(edge)] is not None if _key(edge) in joined
                 else edge["src_id"] in names and edge["dst_id"] in names)
        if not named:
            stats["not_shared"] += 1  # a prompt may not name one of its ends (llm.nameable)
            continue
        evidence, unseen = ([], False) if edge["type"] == "SAME_AS" else _evidence(s, edge, sources)
        if unseen and not evidence:
            stats["not_shared"] += 1  # every record behind it is in a source the model may not read
            continue
        if evidence and not edge["items"] and not edge.get("dropped"):
            # A link proposed without records: what the judge reads becomes its evidence, so the why-view shows
            # what the verdict was made on instead of "no evidence".
            s.execute(text("""INSERT INTO edge_evidence (edge_id, source_item_id, kind, detail)
                              VALUES (:e, :s, 'verified-on', '{}')"""), [{"e": edge["id"], "s": e["id"]} for e in evidence])
        claim = claim_of(edge)
        desc = (joined[_key(edge)] if _key(edge) in joined else _describe_identity(s, edge, sources)
                if edge["type"] == "SAME_AS" else _describe(edge, evidence, unseen, names, _grounds(s, edge, sources)))
        d = digest(claim, desc)
        prior = known.get(_key(edge))
        if prior and prior[0] == f"strong:{d}":
            stats["cached"] += 1
        elif prior and prior[0] == d:
            stats["cached"] += 1
            if prior[2] == "unsure":
                strong.setdefault(claim, []).append((edge, desc, d))  # the cheap model was unsure: ask once more
        else:
            todo.setdefault(claim, []).append((edge, desc, d))
    # What people see first is judged first: who's in a thread, what sits under an org, which identities merge;
    # then the many item links, and last the records that are only a Project's evidence, which are never drawn. A run
    # that hits its budget never leaves the people lists unchecked.
    order = {"INVOLVED_IN": 0, "SAME_AS": 1, "RELATED_TO": 2, "WORKED_AT": 3, "PART_OF": 4, "INTRODUCED": 5}
    claims = sorted(set(todo) | set(strong),
                    key=lambda c: (c[2:] == ("evidence",), order.get(c[0], 9), c[1] != "hierarchy", c))
    # The calls, in that order: each claim's edges for the model that judges it (`_judge`), then those the cheap one
    # was unsure of before for the strong one; then the strong model again for what the cheap one is unsure of now. All
    # within the budget.
    first = [(claim, batch, model) for claim in claims
             for edges, model in ((todo.get(claim, []), _judge(claim)), (strong.get(claim, []), None))
             for batch in _batches(edges)][:budget]
    total = len(first)
    unsure: dict[tuple, list] = {}

    def judged(planned: list[tuple]):
        for (claim, batch, model), answers in _judged(s, planned, sources):
            stats["calls"] += 1
            if progress:
                progress(stats["calls"], total)
            yield claim, batch, model, answers

    for claim, batch, model, answers in judged(first):
        rows = []
        for j, (edge, desc, d) in enumerate(batch):
            if j not in answers:
                continue  # not answered: asked again next run
            if model is None:
                rows.append(_row(edge, f"strong:{d}", answers[j]))
                stats["strong"] += 1
                continue
            rows.append(_row(edge, d, answers[j]))
            stats["judged"] += 1
            stats[answers[j]["verdict"]] += 1
            if answers[j]["verdict"] == "unsure":
                unsure.setdefault(claim, []).append((edge, desc, d))
        if rows:
            _store(rows)
    again = [(claim, batch, None) for claim in claims for batch in _batches(unsure.get(claim, []))][:budget - total]
    total += len(again)
    for _claim, batch, _model, answers in judged(again):
        rows = [_row(edge, f"strong:{d}", answers[j]) for j, (edge, _desc, d) in enumerate(batch) if j in answers]
        stats["strong"] += len(rows)
        if rows:
            _store(rows)
    stats["applied"] = apply_verdicts(s)
    if log:
        log(json.dumps(stats))
    return stats


def _confirmed_folded(s: Session) -> list[dict]:
    """The links you said are right ('keep') whose Projects were folded since (a folder's Project that joined the thread
    it is about, a thread found to be another, a merge of yours: graph/derived.py `merges`), as the same link between
    the Projects they are now ({a, b, t, x, r}): what you confirmed about a Project holds for the one it became, as a
    rejection does."""
    from igneous.graph.derived import follow, merges

    folded = merges(s)
    out = {}
    for a, b, t, x, r in s.execute(text("""
            SELECT src_key, dst_key, type, extractor, reason FROM edge_verdicts WHERE source = 'user' AND verdict = 'keep'
            ORDER BY src_key, dst_key, type, extractor""")) if folded else []:
        key = (follow(folded, a), follow(folded, b), t, x)
        if key != (a, b, t, x):
            out[key] = {"a": key[0], "b": key[1], "t": t, "x": x, "r": r}
    return [out[k] for k in sorted(out)]


# Your confirmations through folds (`_confirmed_folded`), bound as :confirmed (JSON), as rows of a query.
CONFIRMED = "jsonb_to_recordset(CAST(:confirmed AS jsonb)) AS y(a text, b text, t text, x text, r text)"
# The records a dropped link `{d}` (a row of edges_dropped) cited when it was dropped, as rows c(source_item_id, kind,
# detail).
CITED = """SELECT * FROM jsonb_to_recordset(COALESCE({d}.props->'cited', '[]'))
           AS c(source_item_id bigint, kind text, detail jsonb)"""


# A verdict `v` that drops the link `d` (a row of edges_dropped): yours, or the model's (of a same-person link, only one
# as sure as entity resolution needs to keep the two apart).
DROPS = "({v}.verdict = 'drop' AND ({v}.source = 'user' OR {d}.type <> 'SAME_AS' OR {v}.confidence >= :sure))"


def _bring_back(s: Session, verdicts: str, keyed: dict, confirmed: str, blocked: list[str]) -> list:
    """Bring back every dropped link whose verdict, read as the graph is keyed now, no longer drops it (your 'keep', or
    the model's judging it again: a keep, an unsure, a same-person drop below the bar), or that you confirmed before a
    fold; never one you rejected, nor one with a live link in its place. Each cites the records it cited when dropped
    that remain, and comes back only while one does. A link of entity resolution dropped before its records were kept
    cites what its match reads, each identity's naming record (graph/resolve.py `naming_records`), when both have one.
    Returns the links brought back, (id, type) each."""
    from igneous.graph.derived import blocked_sql
    from igneous.graph.resolve import DROP_CONFIDENCE, NAMED, naming_records

    rows = s.execute(text(f"""
        SELECT d.id, d.src_key, d.dst_key, d.type, d.extractor, a.id AS a, b.id AS b, d.props ? 'cited' AS kept,
               d.source_item_id IS NOT NULL AS own,
               COALESCE((SELECT jsonb_agg(c ORDER BY c.source_item_id, c.kind) FROM ({CITED.format(d="d")}) c
                         WHERE EXISTS (SELECT 1 FROM source_items si WHERE si.id = c.source_item_id)), '[]') AS cited
        FROM edges_dropped d
        JOIN nodes a ON a.type || ':' || a.key = d.src_key JOIN nodes b ON b.type || ':' || b.key = d.dst_key
        LEFT JOIN {verdicts} v ON (v.src_key, v.dst_key, v.type, v.extractor) = (d.src_key, d.dst_key, d.type,
                                                                                  d.extractor)
        WHERE (v.src_key IS NULL OR NOT {DROPS.format(v="v", d="d")}
               OR EXISTS (SELECT 1 FROM {CONFIRMED} WHERE (y.a, y.b, y.t, y.x) = (d.src_key, d.dst_key, d.type,
                                                                                    d.extractor)))
          AND (d.source_item_id IS NULL OR EXISTS (SELECT 1 FROM source_items si WHERE si.id = d.source_item_id))
          AND NOT EXISTS (SELECT 1 FROM edges e WHERE e.type = d.type AND e.extractor = d.extractor
                          AND ((e.src = a.id AND e.dst = b.id) OR (e.src = b.id AND e.dst = a.id)))
          {f"AND NOT {blocked_sql('a.id', 'b.id')}" if blocked else ""}
        ORDER BY d.src_key, d.dst_key, d.type, d.extractor
    """), {"blocked": blocked, "confirmed": confirmed, "sure": DROP_CONFIDENCE, **keyed}).mappings().all()
    unkept = {r["id"]: r for r in rows if (r["type"], r["extractor"]) == ("SAME_AS", "er") and not r["kept"]
              and not r["own"]}
    named = naming_records(s, [x for r in unkept.values() for x in (r["a"], r["b"])]) if unkept else {}
    cites: dict[int, list[tuple]] = {}
    for r in rows:
        cites[r["id"]] = [(c["source_item_id"], c["kind"], c.get("detail") or {}) for c in r["cited"]]
        if r["id"] in unkept and r["a"] in named and r["b"] in named:
            cites[r["id"]] = [(named[r["a"]], NAMED, {"side": "src"}), (named[r["b"]], NAMED, {"side": "dst"})]
    keys = [r for r in rows if r["own"] or cites[r["id"]]]
    if not keys:
        return []
    back = s.execute(text("""
        INSERT INTO edges (id, src, dst, type, props, valid_from, valid_to, extractor, extractor_version, model,
                           confidence, source_item_id, span_start, span_end)
        SELECT d.id, k.a, k.b, d.type, d.props - 'verdict' - 'reason' - 'cited', d.valid_from, d.valid_to,
               d.extractor, d.extractor_version, d.model, d.confidence, d.source_item_id, d.span_start, d.span_end
        FROM edges_dropped d
        JOIN unnest(CAST(:src AS text[]), CAST(:dst AS text[]), CAST(:t AS text[]), CAST(:x AS text[]),
                    CAST(:a AS bigint[]), CAST(:b AS bigint[])) AS k(src_key, dst_key, t, x, a, b)
          ON (k.src_key, k.dst_key, k.t, k.x) = (d.src_key, d.dst_key, d.type, d.extractor)
        ON CONFLICT DO NOTHING RETURNING id, type
    """), {"src": [r["src_key"] for r in keys], "dst": [r["dst_key"] for r in keys], "t": [r["type"] for r in keys],
           "x": [r["extractor"] for r in keys], "a": [r["a"] for r in keys], "b": [r["b"] for r in keys]}).all()
    evidence = [{"e": eid, "s": sid, "k": kind, "d": json.dumps(detail)} for eid, _type in back
                for sid, kind, detail in cites[eid]]
    if evidence:
        s.execute(text("""INSERT INTO edge_evidence (edge_id, source_item_id, kind, detail)
                          VALUES (:e, :s, :k, CAST(:d AS jsonb))"""), evidence)
    return back


def apply_verdicts(s: Session) -> int:
    """Put every verdict on the graph as it is now, and return how many links changed:
      - your rejections: no derived link joins a pair you said is wrong, under any of their identities;
      - the verifier's drops (of a same-person link, only one as sure as entity resolution needs to keep the two
        apart: resolve.DROP_CONFIDENCE): the link moves to `edges_dropped` (kept for the why-view and undo, one row per
        natural key) with the records it cites (props.cited), and comes back once its verdict no longer drops it (a
        'keep' of yours, 'This is right' that lands while a rebuild drops it, or the model's judging it again) or you
        confirmed the link it was before a fold (`_confirmed_folded`), citing those records that remain, as long as
        one does (`_bring_back`); then its row goes;
      - every other verdict rides on its link (props.verdict, reason, confidence, verified_by)."""
    from igneous.graph.derived import blocked_sql, rejections
    from igneous.graph.resolve import DROP_CONFIDENCE

    blocked = rejections(s).id_pairs()
    verdicts, keyed = verdicts_now(s)
    confirmed = json.dumps(_confirmed_folded(s))
    removed = s.execute(text(f"""
        DELETE FROM edges e WHERE {inferred('e.extractor')} AND {blocked_sql('e.src', 'e.dst')} RETURNING e.type
    """), {"blocked": blocked}).scalars().all() if blocked else []
    moved = s.execute(text(f"""
        WITH doomed AS (
            SELECT e.id, a.type || ':' || a.key AS src_key, b.type || ':' || b.key AS dst_key, v.reason,
                   (SELECT jsonb_agg(jsonb_build_object('source_item_id', ev.source_item_id, 'kind', ev.kind,
                                                        'detail', ev.detail) ORDER BY ev.id)
                    FROM edge_evidence ev WHERE ev.edge_id = e.id AND ev.source_item_id IS NOT NULL) AS cited
            FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
            JOIN {verdicts} v ON v.src_key = a.type || ':' || a.key AND v.dst_key = b.type || ':' || b.key
                AND v.type = e.type AND v.extractor = e.extractor
            WHERE v.verdict = 'drop' AND v.source = 'model' AND {inferred('e.extractor')}
                AND (e.type <> 'SAME_AS' OR v.confidence >= :sure)
                AND NOT EXISTS (SELECT 1 FROM {CONFIRMED} WHERE (y.a, y.b, y.t, y.x) = (v.src_key, v.dst_key, v.type,
                                                                                         v.extractor))
        ), d AS (
            DELETE FROM edges e USING doomed WHERE e.id = doomed.id
            RETURNING e.*, doomed.src_key, doomed.dst_key, doomed.reason AS _reason, doomed.cited AS _cited)
        INSERT INTO edges_dropped (id, src, dst, type, props, valid_from, valid_to, extractor, extractor_version, model,
                                   confidence, source_item_id, span_start, span_end, src_key, dst_key)
        SELECT id, src, dst, type, props || jsonb_build_object('verdict', 'drop', 'reason', _reason)
                   || CASE WHEN _cited IS NULL THEN '{{}}'::jsonb ELSE jsonb_build_object('cited', _cited) END,
               valid_from, valid_to, extractor, extractor_version, model, confidence, source_item_id, span_start,
               span_end, src_key, dst_key FROM d
        ON CONFLICT (src_key, dst_key, type, extractor) DO UPDATE SET id = EXCLUDED.id, src = EXCLUDED.src,
            dst = EXCLUDED.dst, props = EXCLUDED.props, valid_from = EXCLUDED.valid_from, valid_to = EXCLUDED.valid_to,
            extractor_version = EXCLUDED.extractor_version, model = EXCLUDED.model,
            confidence = EXCLUDED.confidence, source_item_id = EXCLUDED.source_item_id,
            span_start = EXCLUDED.span_start, span_end = EXCLUDED.span_end
        RETURNING type
    """), {"confirmed": confirmed, "sure": DROP_CONFIDENCE, **keyed}).scalars().all()
    back = _bring_back(s, verdicts, keyed, confirmed, blocked)
    # An archived link goes when its verdict, read as the graph is keyed now, doesn't drop it, or you confirmed it
    # before a fold.
    s.execute(text(f"""
        DELETE FROM edges_dropped d WHERE NOT EXISTS (
            SELECT 1 FROM {verdicts} v
            WHERE (v.src_key, v.dst_key, v.type, v.extractor) = (d.src_key, d.dst_key, d.type, d.extractor)
              AND v.verdict = 'drop' AND v.source = 'model' AND (d.type <> 'SAME_AS' OR v.confidence >= :sure))
          OR EXISTS (SELECT 1 FROM {CONFIRMED} WHERE (y.a, y.b, y.t, y.x) = (d.src_key, d.dst_key, d.type, d.extractor))
    """), {"confirmed": confirmed, "sure": DROP_CONFIDENCE, **keyed})
    # Identities you said are not one person, still in one cluster (a trusted link joins them): split them now.
    together = s.execute(text("""
        SELECT EXISTS (SELECT 1 FROM edge_verdicts v
            JOIN nodes a ON a.type || ':' || a.key = v.src_key JOIN nodes b ON b.type || ':' || b.key = v.dst_key
            WHERE v.type = 'SAME_AS' AND v.verdict = 'drop' AND v.source = 'user' AND a.id <> b.id
              AND COALESCE((SELECT canonical_id FROM canonical WHERE node_id = a.id), a.id)
                  = COALESCE((SELECT canonical_id FROM canonical WHERE node_id = b.id), b.id))
    """)).scalar()
    if together or "SAME_AS" in [*removed, *moved, *(r.type for r in back)]:
        from igneous.graph.resolve import refresh_canonical
        refresh_canonical(s)
    # Each link's verdict as the graph is keyed now, yours first (one you gave a Project it was folded from included).
    return len(removed) + len(moved) + len(back) + s.execute(text(f"""
        WITH v AS (
            SELECT DISTINCT ON (src_key, dst_key, type, extractor) * FROM (
                SELECT kv.src_key, kv.dst_key, kv.type, kv.extractor, kv.verdict, kv.reason, kv.confidence, kv.source
                FROM {verdicts} kv
                UNION ALL SELECT y.a, y.b, y.t, y.x, 'keep', y.r, 1.0, 'user' FROM {CONFIRMED}) q
            ORDER BY src_key, dst_key, type, extractor, source = 'user' DESC)
        UPDATE edges e SET props = e.props || jsonb_build_object('verdict', v.verdict, 'reason', v.reason,
                                                                  'confidence', v.confidence, 'verified_by', v.source)
        FROM nodes a, nodes b, v
        WHERE a.id = e.src AND b.id = e.dst AND v.src_key = a.type || ':' || a.key
          AND v.dst_key = b.type || ':' || b.key AND v.type = e.type AND v.extractor = e.extractor
          AND {inferred('e.extractor')}
          AND (e.props->>'verdict' IS DISTINCT FROM v.verdict OR e.props->>'reason' IS DISTINCT FROM v.reason)
    """), {"confirmed": confirmed, **keyed}).rowcount


def record_correction(s: Session, src_key: str, dst_key: str, type_: str, extractor: str, verdict: str,
                      reason: str | None = None, override_id: int | None = None) -> None:
    """A user's correction is a verdict that wins forever and teaches the judge (few-shot): 'drop' rejects the pair
    (graph/derived.py), 'keep' confirms the link. The verdict it replaces (the verifier's, or one the link's own
    record settled) stays with it as its prior, for measuring the verifier against you (api/eval/labels_eval.py)."""
    s.execute(text("""
        INSERT INTO edge_verdicts (src_key, dst_key, type, extractor, evidence, verdict, confidence, reason, source)
        VALUES (:a, :b, :t, :x, :evidence, :v, 1.0, :r, 'user')
        ON CONFLICT (src_key, dst_key, type, extractor) DO UPDATE SET verdict = EXCLUDED.verdict,
            evidence = EXCLUDED.evidence, reason = EXCLUDED.reason, source = 'user', confidence = 1.0,
            updated_at = now(),
            prior_verdict = CASE WHEN edge_verdicts.source = 'user' THEN edge_verdicts.prior_verdict
                                 ELSE edge_verdicts.verdict END,
            prior_confidence = CASE WHEN edge_verdicts.source = 'user' THEN edge_verdicts.prior_confidence
                                    ELSE edge_verdicts.confidence END,
            prior_source = CASE WHEN edge_verdicts.source = 'user' THEN edge_verdicts.prior_source
                                ELSE edge_verdicts.source END
    """), {"a": src_key, "b": dst_key, "t": type_, "x": extractor, "v": verdict, "r": reason,
           "evidence": f"override:{override_id}" if override_id is not None else "user"})
