"""Entity resolution for threads and projects: one Atlas, not eighteen.

Threads are found from bursts of different words, so one real project can surface many times ("Atlas platform",
"atlas-platform (client app)", "Lab Atlas / partner firm project"), and two different but related things
(the Atlas interviews and the Atlas platform they led to) look alike. Same structure as people:

  1. Candidate pairs, cheaply and inclusively: threads that share records or people, or name each other, within
     overlapping or adjacent time spans.
  2. One judgment per pair from what each thread is (name, kind, span, people, sample records, as a prompt may
     show them): same | part_of (one was done within the other) | related (with the relation in words) | distinct.
     Eight pairs go in one call. A verdict is kept with what it was made on, and asked again only when a thread
     changes what it is (its name, kind, months or people) or the instructions change; until then it stands
     (`judge`). Without the model, or when either thread has no record a model may read, only threads with the same
     name are the same, and nothing is linked. Three structures are one thread whatever a model says, and no model
     is asked:
     - a project your resume or LinkedIn says you did for a course ("Harborline (CS 481 capstone)": its registry row
       names the course, graph/profile.py) and the class of that course, the thread its code defines: the class holds
       it as its part, before any pair is judged (`stated_parts`);
     - a shared course code within one term: two threads most of whose records name the same code, with spans that
       overlap or nearly do (a class and its capstone project or its demo day, found under their own names). Your
       resume and LinkedIn profile don't count: they name a course for each project they list, and every project
       they list holds them;
     - a named group chat or calendar series and the burst of a word of its name: a thread anchored on the chat or
       series (the trip's chat "Lisbon spring break", the "Heron field trials" series) and a thread found from a
       burst of a word of that name ("Lisbon", "Heron"), when most of the anchored thread's records happened while
       the burst did and most of the people on the smaller of the two are on the other.
  3. Complete-link merging: two clusters merge only when every judged pair across them says 'same' confidently and
     every thread shares a name word (or the course code most of its records name) with the other side. Each cluster
     keeps its class first (a thread one of whose own terms is the course code most of its records name: a class
     holds its project, one from your resume too), then a pinned thread, then one not anchored on a group chat or
     calendar series (the trip, not the chat it was planned in: graph/threads.py adds such a facet's records only
     from while the thread happened), then its biggest; the others fold into it (their links move there, their names
     become its aliases) and become its facets in the registry, so later runs build their records into it without
     judging the pair again. A class's project or demo day folded into it is its part (merged_by 'part'), not the
     class: a name you gave it doesn't name the class (graph/derived.py `merges`). A 'part_of' pair writes PART_OF
     child -> container (extractor 'hierarchy'), a 'related' one RELATED_TO with the reason, each citing the newest
     records of both threads (kind 'pair'); the verifier checks both like any other derived edge.
"""
import hashlib
import json
import re
from collections import Counter, defaultdict

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous.config import settings
from igneous.graph.derived import Writer, norm

EXTRACTOR = "thread-resolution"
VERSION = "1"
MIN_SHARED = 0.15        # Jaccard of records or people for a pair to be judged
NEAR_DAYS = 45           # spans within this many days of each other count as overlapping
MAX_PAIRS = 1500         # judgments are cached by thread identity, so a wide net costs once
SAME = 0.8               # a 'same' this confident merges
BATCH = 8                # pairs judged in one model call
REJUDGE_BUDGET = 40      # model calls a run makes for pairs whose verdict changed; the others keep theirs till later
KEY = "thread-pair:v5:"  # + the two threads' keys, hashed: where a pair's verdict is kept

SYSTEM = (
    "Threads were found in someone's records (projects, trips, classes, jobs). Below are some of them, then pairs of "
    "them. For each pair, decide how its two threads relate. 'same' ONLY if they are one and the same thing found "
    "twice: the same named project or product, the same trip, the same course. You must be able to name what they "
    "both are; sharing people, a time period, an organization or a topic is NOT enough (two trips in one summer are "
    "different trips; two projects of one lab are different projects). 'related': different things that belong "
    "together (one led to the other, same client or lab); give the relation in a few words. 'part_of': one was done "
    "within or for the other (a project built for a class, a sub-project of a larger project, an interview round of "
    "a job search); the records must show it, not just a shared topic. For 'part_of', `container` names the larger "
    "one by its exact name (the class, the larger project, the job search). 'distinct': not meaningfully related. "
    "When unsure between same and related, choose related. Give a confidence 0-1 and a short reason that names the "
    "thing if 'same'. Answer for every pair, by its number.")
VERDICT = {"relation": {"enum": ["same", "part_of", "related", "distinct"]}, "label": {"type": "string"},
           "container": {"type": "string"}, "shared_identity": {"type": "string"}, "confidence": {"type": "number"},
           "reason": {"type": "string"}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["pairs"], "properties": {"pairs": {
    "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["pair", *VERDICT],
                               "properties": {"pair": {"type": "integer"}, **VERDICT}}}}}
NOT_JUDGED = {"relation": "distinct", "label": "", "confidence": 0.0, "reason": "not judged"}


def _threads(s: Session) -> list[dict]:
    """The threads stage's threads, each with its records, the people in it (as identity heads), when its records
    happened, and how its registry row found it (`origin`: name, burst, profile; `anchor`: what a name seed is)."""
    rows = s.execute(text("""
        SELECT p.id, p.key, p.name, p.props->>'kind' AS kind, COALESCE((p.props->>'pinned')::bool, false) AS pinned,
               p.props->'terms' AS terms,
               (p.props->>'start')::timestamptz AS a,
               (p.props->>'end')::timestamptz AS b,
               r.origin, r.anchor, r.anchor_name,
               array_remove(array_agg(DISTINCT n.source_item_id), NULL) AS items,
               array_remove(array_agg(DISTINCT si.occurred_at), NULL) AS dates,
               array_remove(array_agg(DISTINCT COALESCE(c.canonical_id, ip.src)), NULL) AS people
        FROM nodes p
        LEFT JOIN thread_registry r ON r.key = p.key
        LEFT JOIN edges e ON e.dst = p.id AND e.type = 'PART_OF' AND e.extractor = 'threads'
        LEFT JOIN nodes n ON n.id = e.src
        LEFT JOIN source_items si ON si.id = n.source_item_id
        LEFT JOIN edges ip ON ip.dst = p.id AND ip.type = 'INVOLVED_IN'
        LEFT JOIN canonical c ON c.node_id = ip.src
        WHERE p.type = 'Project' AND p.props->>'derived' = 'threads' AND NOT COALESCE((p.props->>'umbrella')::bool, false)
        GROUP BY p.id, r.origin, r.anchor, r.anchor_name ORDER BY p.key
    """)).mappings().all()
    return [{**r, "items": set(r["items"] or []), "people": set(r["people"] or []), "dates": list(r["dates"] or [])}
            for r in rows]


def _tokens(name: str) -> set[str]:
    """Name words; a course code is one identifier ("CS 401" and "cs401" match; "EE 401" is another course).
    A bare number is never a name word: it's what different courses, rooms and years share."""
    from igneous.graph.threads import course_codes

    codes = [c.lower().split() for c in course_codes(name)]
    words = {w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if len(w) >= 3 and not w.isdigit()}
    words -= {d for _c, d in codes} | {c for c, _d in codes}
    return words | {f"course:{c}{d}" for c, d in codes}


MENTIONS_MIN = 2  # records of one thread naming another, for the pair to be judged ("CS 401" in Igneous's proposal)


def _mentions(s: Session, ts: list[dict]) -> set[tuple[int, int]]:
    """(a, b): a's records name b outright. Only distinctive names (a course code, or 2+ words), whole words."""
    from igneous.graph.threads import course_code

    out: set[tuple[int, int]] = set()
    for b in ts:
        name = (b["name"] or "").strip()
        code = course_code(name)
        if not code and len(name.split()) < 2:
            continue
        pat = (r"\m{}\s?{}\M".format(*code.lower().split()) if code else r"\m" + re.escape(name) + r"\M")
        for (tid,) in s.execute(text("""
            SELECT e.dst FROM edges e JOIN nodes n ON n.id = e.src JOIN source_items si ON si.id = n.source_item_id
            WHERE e.type = 'PART_OF' AND e.extractor = 'threads' AND e.dst <> :b
              AND (si.title || ' ' || coalesce(si.body_text, '')) ~* :p
            GROUP BY e.dst HAVING count(*) >= :m"""), {"b": b["id"], "p": pat, "m": MENTIONS_MIN}):
            out.add((tid, b["id"]))
    return out


def candidate_pairs(ts: list[dict], mentions: set[tuple[int, int]] = frozenset()) -> list[tuple[dict, dict]]:
    """Pairs worth judging: shared records/people or a shared name word, with spans that overlap or nearly do,
    or one naming the other in its records (a project done for a class). Strongest first, ties by key."""
    out = []
    for i, a in enumerate(ts):
        for b in ts[i + 1:]:
            # One's whole name is inside the other's ("Climbing" in "Climbing Club"): likely one contains the other.
            na, nb = f" {norm(a['name'])} ", f" {norm(b['name'])} "
            nested = len(na.strip()) >= 4 and len(nb.strip()) >= 4 and na != nb and (na in nb or nb in na)
            named = (a["id"], b["id"]) in mentions or (b["id"], a["id"]) in mentions or nested
            if not named and a["a"] and b["a"] and a["b"] and b["b"]:
                gap = max((b["a"] - a["b"]).days, (a["a"] - b["b"]).days)
                if gap > NEAR_DAYS:
                    continue
            jr = len(a["items"] & b["items"]) / max(1, len(a["items"] | b["items"]))
            jp = len(a["people"] & b["people"]) / max(1, len(a["people"] | b["people"]))
            jn = len(_tokens(a["name"]) & _tokens(b["name"])) / max(1, len(_tokens(a["name"]) | _tokens(b["name"])))
            if max(jr, jp) >= MIN_SHARED or jn >= 0.34 or named:
                out.append((max(jr, jp, jn, 0.3 if named else 0), a, b))
    out.sort(key=lambda x: (-x[0], x[1].get("key") or "", x[2].get("key") or ""))
    return [(a, b) for _, a, b in out[:MAX_PAIRS]]


def _codes(s: Session, ts: list[dict]) -> dict[int, set[str]]:
    """thread -> the course codes most of its records name (threads.MOSTLY of them), leaving out your resume and
    LinkedIn profile (graph/profile.py `documents`): they name a course for each project they list, and the thread of
    every project they list holds them, so they say nothing about which course a thread is."""
    from igneous.graph.profile import documents
    from igneous.graph.threads import MOSTLY, course_codes

    yours = {d.id for d in documents(s)}
    items = sorted(set().union(*(t["items"] for t in ts)) - yours) if ts else []
    named = {i: set(course_codes(body)) for i, body in s.execute(text("""
        SELECT id, coalesce(title, '') || ' ' || left(coalesce(body_text, ''), 4000) FROM source_items
        WHERE id = ANY(:i)"""), {"i": items})}
    out = {}
    for t in ts:
        own = t["items"] - yours
        counts = Counter(code for i in own for code in named.get(i, ()))
        out[t["id"]] = {code for code, n in counts.items() if n >= MOSTLY * len(own)}
    return out


def class_code(t: dict, codes: dict[int, set[str]]) -> str | None:
    """The course code a thread is the class of: one of its own terms, which most of its records name; None for any
    other thread."""
    from igneous.graph.threads import course_code

    return next((c for term in t.get("terms") or [] if (c := course_code(term)) and c in codes.get(t["id"], ())), None)


def same_course(a: dict, b: dict, codes: dict[int, set[str]]) -> dict | None:
    """The verdict 'same', with no model call, for two threads most of whose records name one course code within one
    term (spans that overlap or lie within NEAR_DAYS of each other); None otherwise."""
    shared = sorted(codes.get(a["id"], set()) & codes.get(b["id"], set()))
    if not shared or not (a["a"] and a["b"] and b["a"] and b["b"]):
        return None
    if max((b["a"] - a["b"]).days, (a["a"] - b["b"]).days) > NEAR_DAYS:
        return None
    return {"relation": "same", "label": "", "confidence": 0.95, "shared_identity": shared[0], "container": "",
            "reason": f"most records of both name {shared[0]}, in one term"}


def same_anchor(a: dict, b: dict) -> dict | None:
    """The verdict 'same', with no model call, for a thread anchored on a named group chat or calendar series and a
    thread found from a burst of a word of its name, when most of the anchored thread's records happened while the
    burst did (PAD around it) and most of the people on the smaller of the two are on the other; None otherwise. A
    year-long club chat whose name a week's trip shares ("Portland climbing", "Portland") is neither."""
    from igneous.graph.threads import NAMED_ANCHORS, PAD

    for x, y in ((a, b), (b, a)):
        if x.get("anchor") not in NAMED_ANCHORS or y.get("origin") != "burst" or not (y["a"] and y["b"]):
            continue
        word = _tokens((y.get("terms") or [""])[0])
        if not word or not word <= _tokens(x.get("anchor_name") or x["name"]):
            continue
        inside = sum(1 for at in x["dates"] if y["a"] - PAD <= at <= y["b"] + PAD)
        if not x["dates"] or 2 * inside <= len(x["dates"]):
            continue
        small, big = sorted((x["people"], y["people"]), key=len)
        if small and 2 * len(small & big) < len(small):
            continue
        return {"relation": "same", "label": "", "confidence": 0.95, "shared_identity": y["terms"][0],
                "container": "", "reason": f"the {x['anchor']} {x['anchor_name']!r} is about {y['terms'][0]}, "
                                           "in the same weeks and with the same people"}
    return None


def stated_parts(ts: list[dict]) -> list[tuple[dict, dict]]:
    """(project, class) for each project your resume or LinkedIn says you did for a course (its registry row's anchor is
    'course', named by the code: graph/profile.py) and the one thread that course's code defines (one of its terms, as
    graph/threads.py tells a class). The class holds the project as its part, whatever a model says, and no model is
    asked. A course two threads are defined by (taken in two terms) leaves the project as it is: the entry doesn't say
    which term it was."""
    from igneous.graph.threads import course_code

    classes: dict[str, list[dict]] = defaultdict(list)
    for t in ts:
        if t.get("origin") != "profile" and (code := next(
                (c for term in t.get("terms") or [] if (c := course_code(term))), None)):
            classes[code].append(t)
    return [(t, classes[t["anchor_name"]][0]) for t in ts
            if t.get("origin") == "profile" and t.get("anchor") == "course"
            and len(classes.get(t.get("anchor_name") or "", ())) == 1]


def _readable(s: Session, ts: list[dict]) -> tuple[set[int], dict[int, str]]:
    """What the judge may read (igneous/llm.py): the threads' records in opted-in sources, and the names a prompt may use for
    the threads and the people in them (llm.nameable)."""
    from igneous.llm import allowed_sources, nameable

    sources = allowed_sources()
    items = sorted(set().union(*(t["items"] for t in ts))) if ts else []
    shown = set(s.execute(text("SELECT id FROM source_items WHERE id = ANY(:i) AND source = ANY(CAST(:src AS text[]))"),
                          {"i": items, "src": sorted(sources)}).scalars()) if sources and items else set()
    ids = {t["id"] for t in ts} | set().union(*(t["people"] for t in ts)) if ts else set()
    return shown, nameable(s, ids, sources)


def _card(s: Session, t: dict, can_see: tuple[set[int], dict[int, str]]) -> str:
    """One thread as the judge reads it: name, kind, span and size, with people and record titles only from
    opted-in sources."""
    shown, names = can_see
    people = sorted(names[p] for p in t["people"] if p in names)[:6]
    titles = s.execute(text("""
        SELECT left(title, 90) FROM source_items WHERE id = ANY(:i) AND coalesce(title, '') <> ''
        ORDER BY occurred_at DESC NULLS LAST, id DESC LIMIT 6"""), {"i": sorted(t["items"] & shown)}).scalars().all()
    span = f"{t['a']:%Y-%m-%d} to {t['b']:%Y-%m-%d}" if t["a"] and t["b"] else "unknown span"
    return (f"'{names[t['id']]}' ({t['kind'] or 'thread'}, {span}, {len(t['items'])} records)\n"
            f"   people: {', '.join(people) or 'none recorded'}\n   records: " + " | ".join(titles))


def _identity(t: dict, names: dict[int, str]) -> str:
    """What a thread is, for keeping a verdict about it: its name as a prompt gives it, its kind, its months and the
    people a prompt may name. Records joining it change none of these."""
    people = sorted(names[p] for p in t["people"] if p in names)[:6]
    months = f"{t['a']:%Y-%m} to {t['b']:%Y-%m}" if t["a"] and t["b"] else "unknown span"
    return f"{names[t['id']]} | {t['kind'] or 'thread'} | {months} | {', '.join(people)}"


def digest(a: dict, b: dict, names: dict[int, str]) -> str:
    """What a verdict on a pair (A before B, by key) is made on: the judge's instructions and what each thread is
    (`_identity`)."""
    return hashlib.sha256("\n".join((SYSTEM, json.dumps(SCHEMA, sort_keys=True), _identity(a, names),
                                     _identity(b, names))).encode()).hexdigest()


def _newest(s: Session, t: dict, limit: int = 3) -> list[int]:
    """A thread's newest titled records: what a link between it and another thread cites."""
    return s.execute(text("""
        SELECT id FROM source_items WHERE id = ANY(:i) AND coalesce(title, '') <> ''
        ORDER BY occurred_at DESC NULLS LAST, id DESC LIMIT :n"""), {"i": sorted(t["items"]), "n": limit}).scalars().all()


def _prompt(batch: list[tuple[dict, dict]], card) -> str:
    """Pairs of threads as the judge reads them: each thread's card (`card`) once, then the pairs by number."""
    threads = {t["id"]: t for pair in batch for t in pair}
    number = {tid: n for n, tid in enumerate(threads, 1)}
    return ("Threads:\n" + "\n".join(f"T{number[tid]}: {card(t)}" for tid, t in threads.items()) + "\n\nPairs:\n"
            + "\n".join(f"Pair {j}: T{number[a['id']]} and T{number[b['id']]}" for j, (a, b) in enumerate(batch)))


def _answers(out: dict, n: int) -> dict[int, dict]:
    """The verdicts in a model's answer to `n` pairs, by pair number: none at all when it numbers a pair outside them,
    or one twice (its verdicts can't be matched to their pairs)."""
    answers = out.get("pairs") or []
    numbers = [a.get("pair") for a in answers]
    if len(set(numbers)) != len(numbers) or any(not isinstance(i, int) or not 0 <= i < n for i in numbers):
        return {}
    return {a["pair"]: {k: a.get(k) for k in VERDICT} for a in answers
            if a.get("relation") in VERDICT["relation"]["enum"]}


def _fallback(a: dict, b: dict) -> dict:
    """The verdict without a model: threads with the same name are the same; nothing is linked."""
    same_name = norm(a["name"]) == norm(b["name"])
    return {"relation": "same" if same_name else "distinct", "label": "", "confidence": 0.9 if same_name else 0.5,
            "reason": "same name" if same_name else ""}


def _pair(a: dict, b: dict) -> tuple[int, int]:
    return (min(a["id"], b["id"]), max(a["id"], b["id"]))


def judge(s: Session, pairs: list[tuple[dict, dict]], can_see: tuple[set[int], dict[int, str]] | None = None,
          stats: dict | None = None) -> dict[tuple[int, int], dict]:
    """same | part_of | related | distinct for each pair, with the relation in words, by (lower id, higher id).

    A pair's verdict is kept under the two threads' keys, with the digest of what it was made on (`digest`): it stays
    the pair's while they are the same things. A pair without one is judged now. One whose digest changed (a thread
    was renamed or took other months or people, or the instructions changed) keeps its verdict until it is judged
    again, the strongest pairs first, REJUDGE_BUDGET calls a run, so new instructions are paid for over several runs.
    BATCH pairs go in one cheap-model call, IGNEOUS_LLM_WORKERS calls at a time, and a 'same' (a merge is hard to
    undo) is asked again of the strong model the same way. Without the model, or when either thread has no record
    (or no name) a prompt may show, a pair without a verdict gets `_fallback`'s. A failed call leaves its pairs as
    they were: a verdict stands, and a pair without one is not judged (distinct) until a later run. `stats` counts
    the calls made, the pairs judged, and the pairs whose changed verdict waits for a later run."""
    from igneous.llm import LLMDisabled, cache_lookup_many, cache_store_many, concurrently, structured

    stats = stats if stats is not None else {}
    pairs = [(a, b) if a["key"] <= b["key"] else (b, a) for a, b in pairs]  # a stable A/B
    if can_see is None:
        can_see = _readable(s, list({t["id"]: t for pair in pairs for t in pair}.values()))
    shown, names = can_see
    keys = [KEY + hashlib.sha256(f"{a['key']}|{b['key']}".encode()).hexdigest() for a, b in pairs]
    stored = cache_lookup_many(keys)
    out: dict[tuple[int, int], dict] = {}
    new, stale = [], []
    for (a, b), key in zip(pairs, keys, strict=True):
        readable = (settings.llm_enabled and a["items"] & shown and b["items"] & shown
                    and a["id"] in names and b["id"] in names)
        d = digest(a, b, names) if readable else None
        if (verdict := stored.get(key)) is not None:
            out[_pair(a, b)] = verdict
            if readable and verdict.get("digest") != d:
                stale.append((a, b, key, d))
        elif readable:
            out[_pair(a, b)] = NOT_JUDGED
            new.append((a, b, key, d))
        else:
            out[_pair(a, b)] = _fallback(a, b)
    stats["waiting"] = stats.get("waiting", 0) + max(0, len(stale) - REJUDGE_BUDGET * BATCH)
    cards: dict[int, str] = {}

    def card(t: dict) -> str:
        if t["id"] not in cards:
            cards[t["id"]] = _card(s, t, can_see)
        return cards[t["id"]]

    def ask(batch: list[tuple], model: str | None):
        prompt = _prompt([(a, b) for a, b, _key, _d in batch], card)  # read here, on the caller's thread
        return lambda: structured(SYSTEM, prompt, SCHEMA, max_tokens=200 + 200 * len(batch), model=model)[0]

    def answered(todo: list[tuple], model: str | None):
        """(pair, its verdict) for each pair of `todo` the model answered, as the answers come; False after the
        last when the model can't be used at all (off, or no key)."""
        batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
        for batch, answer in zip(batches, concurrently(ask(b, model) for b in batches), strict=True):
            stats["calls"] = stats.get("calls", 0) + 1
            if isinstance(answer, LLMDisabled):
                yield False
                return
            verdicts = {} if isinstance(answer, Exception) else _answers(answer, len(batch))
            yield from ((pair, verdicts[j]) for j, pair in enumerate(batch) if j in verdicts)

    def keep(found: list[tuple]) -> None:
        values = {key: {**v, "digest": d} for (_a, _b, key, d), v in found}
        for (a, b, key, _d), _v in found:
            out[_pair(a, b)] = values[key]
        stats["judged"] = stats.get("judged", 0) + len(found)
        cache_store_many(values, replace=True)

    confirm, found, usable = [], [], True
    for got in answered(new + stale[:REJUDGE_BUDGET * BATCH], settings.llm_cheap_model):
        if got is False:
            usable = False
            break
        (confirm if got[1]["relation"] == "same" else found).append(got)
    keep(found)
    if usable:
        found = []
        for got in answered([pair for pair, _v in confirm], None):  # the strong model
            if got is False:
                usable = False
                break
            found.append(got)
        keep(found)
    if not usable:  # the model can't be used: a pair without a verdict gets the one made without it
        for a, b, _key, _d in new:
            if out[_pair(a, b)] is NOT_JUDGED:
                out[_pair(a, b)] = _fallback(a, b)
    return out


def _clusters_agree(a: set[int], b: set[int], verdicts: dict, names: dict[int, str] | None = None,
                    codes: dict[int, set[str]] | None = None) -> bool:
    """Merge two clusters only on direct evidence: every JUDGED pair across them says 'same' confidently, at
    least half of all cross pairs were actually judged, and every thread shares a name word with the other
    side (the course code most of its records name counts as one: `codes`). Unjudged pairs can't chain unrelated
    threads together."""
    pairs = [(min(x, y), max(x, y)) for x in a for y in b]
    judged = [verdicts[p] for p in pairs if p in verdicts]
    if not judged or len(judged) < 0.5 * len(pairs):
        return False
    if any(v.get("relation") != "same" or (v.get("confidence") or 0) < 0.75 for v in judged):
        return False
    if names:
        def tokens(i: int) -> set[str]:
            return _tokens(names.get(i, "")) | {"course:" + c.lower().replace(" ", "") for c in (codes or {}).get(i, ())}

        wa, wb = set().union(*(tokens(i) for i in a)), set().union(*(tokens(i) for i in b))
        if any(not (tokens(i) & wb) for i in a) or any(not (tokens(i) & wa) for i in b):
            return False
    return True


def run(s: Session, log=print, writer: Writer | None = None) -> dict:
    from igneous.graph.overrides import fold_into
    from igneous.graph.threads import NAMED_ANCHORS, PART

    w = writer or Writer(s, EXTRACTOR, VERSION)
    ts = _threads(s)
    s.execute(text("DELETE FROM edges WHERE extractor = :x"), {"x": EXTRACTOR})
    related, stats = [], {"pairs": 0, "same": 0, "related": 0, "distinct": 0, "same_not_merged": 0, "same_course": 0,
                          "same_anchor": 0, "stated_parts": 0, "calls": 0, "judged": 0, "waiting": 0}
    codes = _codes(s, ts)
    folded_into: dict[int, int] = {}
    survivors: set[str] = set()  # the threads that gained facets
    gone: set[str] = set()  # the threads folded into others

    def fold(t: dict, keep: dict, part: bool) -> None:
        """`t` folds into `keep`: its links move there, its names become keep's aliases, and its registry row becomes
        keep's facet (merged_by 'part' for a class's part), so later runs build its records into keep."""
        folded_into[t["id"]] = keep["id"]
        survivors.add(keep["key"])
        gone.add(t["key"])
        fold_into(s, t["id"], keep["id"], f"Project:{t['key']}", mark=False)
        s.execute(text("""UPDATE thread_registry SET status = 'merged', merged_into = :keep, merged_by = :by,
                          updated_at = now() WHERE key = :gone AND status = 'active'"""),
                  {"keep": keep["key"], "gone": t["key"], "by": PART if part else None})

    # A project you did for a class is its part before any pair is judged.
    for project, whole in stated_parts(ts):
        fold(project, whole, part=True)
        stats["stated_parts"] += 1
    ts = [t for t in ts if t["id"] not in folded_into]
    root = {t["id"]: t["id"] for t in ts}

    def find(x: int) -> int:
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    verdicts: dict[tuple[int, int], dict] = {}
    can_see = _readable(s, ts)
    pairs = candidate_pairs(ts, _mentions(s, ts))
    judged = {_pair(a, b) for a, b in pairs}
    pairs += [(a, b) for i, a in enumerate(ts) for b in ts[i + 1:]
              if _pair(a, b) not in judged and (same_course(a, b, codes) or same_anchor(a, b))]
    for a, b in pairs:
        v = same_course(a, b, codes)
        stats["same_course"] += bool(v)
        if not v and (v := same_anchor(a, b)):
            stats["same_anchor"] += 1
        if v:
            verdicts[_pair(a, b)] = v
    verdicts |= judge(s, [(a, b) for a, b in pairs if _pair(a, b) not in verdicts], can_see, stats)
    for v in verdicts.values():
        stats["pairs"] += 1
        stats[v.get("relation", "distinct")] = stats.get(v.get("relation", "distinct"), 0) + 1

    def is_same(x: int, y: int) -> bool:
        v = verdicts.get((min(x, y), max(x, y)))
        return bool(v) and v.get("relation") == "same" and (v.get("confidence") or 0) >= SAME

    members_of: dict[int, set[int]] = {t["id"]: {t["id"]} for t in ts}
    names = {t["id"]: t["name"] for t in ts}
    # Complete-link merging, strongest first: two clusters merge only if EVERY pair across them was judged the
    # same thing, so one eager judgment can't chain unrelated threads together.
    for (x, y), v in sorted(verdicts.items(), key=lambda kv: (-(kv[1].get("confidence") or 0), kv[0])):
        if not is_same(x, y):
            if v.get("relation") in ("related", "part_of") and (v.get("confidence") or 0) >= 0.6:
                related.append((x, y, v))
            continue
        rx, ry = find(x), find(y)
        if rx == ry:
            continue
        if _clusters_agree(members_of[rx], members_of[ry], verdicts, names, codes):
            root[rx] = ry
            members_of[ry] |= members_of.pop(rx)
        else:
            stats["same_not_merged"] += 1
            related.append((x, y, {**v, "label": v.get("label") or "closely related"}))

    # Merge: each cluster keeps its class first (over the class's project, one your resume names too), then a pinned
    # thread, then one not anchored on a chat or series (the trip over its chat), then its biggest; the others fold in
    # and become its facets, a class's project or demo day as its part.
    clusters: dict[int, list[dict]] = defaultdict(list)
    for t in ts:
        clusters[find(t["id"])].append(t)
    for members in clusters.values():
        if len(members) < 2:
            continue
        keep = min(members, key=lambda t: (not class_code(t, codes), not t["pinned"], t["anchor"] in NAMED_ANCHORS,
                                           -len(t["items"]), -len(t["people"]), t["key"]))
        whole = class_code(keep, codes)
        for t in sorted(members, key=lambda t: t["key"]):
            if t["id"] != keep["id"]:
                fold(t, keep, bool(whole and whole in codes.get(t["id"], ()) and class_code(t, codes) != whole))
    # Link related threads (after merging, so links land on survivors), each link citing both threads' records.
    by_id = {t["id"]: t for t in ts}
    for x, y, v in related:
        ia, ib = folded_into.get(x, x), folded_into.get(y, y)
        if ia == ib:
            continue  # they ended up merged after all
        cites = [(sid, "pair", {}) for t in (by_id[x], by_id[y]) for sid in _newest(s, t)]
        if v.get("relation") == "part_of":
            # The judge names the container (not an A/B label, which models flip): match it to one of the two.
            box = norm(v.get("container") or "")
            hit = [i for i in (x, y) if box and (norm(names[i]) == box or norm(names[i]) in box or box in norm(names[i]))]
            if len(hit) != 1:
                continue  # can't tell which is the container: no link rather than a backwards one
            container = hit[0]
            child = y if container == x else x
            child, container = folded_into.get(child, child), folded_into.get(container, container)
            if child == container:
                continue  # one was merged into the other earlier in this run
            if w.edge(child, container, "PART_OF", {"why": v.get("label") or "part of it", "reason": v.get("reason")},
                      confidence=v.get("confidence"), extractor="hierarchy", evidence=cites):
                stats["part_of"] = stats.get("part_of", 0) + 1
            continue
        w.edge(min(ia, ib), max(ia, ib), "RELATED_TO", {"why": v.get("label") or "related", "reason": v.get("reason")},
               confidence=v.get("confidence"), extractor=EXTRACTOR, evidence=cites)
    stats["merged_away"] = len(folded_into)
    stats["survivors"] = sorted(survivors - gone)  # the threads that gained facets and stand
    if log:
        log(json.dumps(stats))
    return stats
