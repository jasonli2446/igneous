"""Hang your life's threads on its backbone: the organizations and schools you worked at or studied at.

Your resume (graph/profile.py) and your own mail (graph/organizations.py) say where you were; the threads stage
(graph/threads.py) finds what you did. Neither knows the other, which left "the Lab" as both an organization and a
thread, and State University with no classes under it. This stage joins them, from evidence only, for every org in your
backbone:

  1. Same thing: a thread named exactly like the org (or a shorter name of it, or a name it's also known by) IS
     the org. It becomes the org's own thread: its sub-projects, records and people show under the org, and any
     other thread with that name is marked props.same_as_org (the last step hides it). Without one, a thread named
     for the org (`_named_for`: its distinctive first word, "Northwind" for Northwind Robotics) most of whose
     conversations involve the org's email domains is the org too: how you were hired at Northwind is Northwind's own
     thread, not one beside it. An org with neither gets a thread of its own (`backbone:<org key>`, a Project under
     the correction contract: a name you give it stays).
  2. Stated: projects your resume lists under the org (`props.resume_projects`, each with the document that lists it)
     are part of it, and a lab inside a university is part of the university's thread. These are stated (extractor
     'profile'), never judged, and their record is the document that states them.
  3. Described: a thread your own description of a role there names as written (your LinkedIn says the internship
     was "Heron depth filtering"), inside that role's dates, was work you did there, under that role. A trip or a
     hobby never is.
  4. Mostly theirs, for what an org holds: a thread most of whose correspondence involves the org's email domains is
     part of it when it is the kind of thing that org holds (`_what`): a class at a school, a job's work at an
     employer, or a thread named for the org itself ("Northwind" at Northwind Robotics). What a thread is comes from
     the kind a model judged it first (graph/traversal.py placing_kind: a trip, a class, work); without one that
     says (no model, or "project", "event"), a thread most of whose records name one course code in their own words
     is a class (a capstone's demo day), and a project your resume or LinkedIn lists under no org is your own. A trip,
     a hobby or a side project with people who share a domain (classmates on a trip, a friend from class on a side
     project) is not the domain's, and neither is a thread whose kind is unknown (named without the model, with no
     course code or org name to go on): those sit under an org only by what you stated (2, 3) or a link you add.
     Only the most specific org takes a thread (a lab before its university), and an org you never wrote to doesn't.
     Your own addresses don't count. What you stated (2, 3) is placed for every org before anything is inferred.
  5. Classes: a class (as 4 tells one), inside your dates at exactly one school, was taken there (a class run in
     group chats has no school email to go on). Its records from those dates are the evidence.

Roles: an org where your resume or LinkedIn lists several roles (an internship, then the full-time job; a degree and
a TA job; graph/profile.py props.roles) shows once, with a thread for each role under its own thread
(`backbone:<org key>/<title>`, kind 'role', named by its title, stated: extractor 'profile'). A thread placed under
such an org goes under the role a description of yours names it in (3), else under the one role whose dates hold it
(a month's slack either side; a class only under a degree, anything else only under a job), else under the org: two
roles at once leave it to you. "This is wrong" on a thread under the org keeps it out of the org and its roles; on
a thread under a role, out of that role.

Inferred links (3, 4, 5) are PART_OF thread -> org's (or role's) thread with extractor 'backbone' and their evidence;
the verifier checks them like any other. A thread you hid takes no part. Rebuilt every run: the stage owns its links (both
extractors, between Projects), its flags (props.org, org_why, same_as_org on threads; props.thread on organizations)
and the org and role threads it made, which go when their org leaves your backbone or the role leaves your resume.
"""
import json
import re
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import when
from igneous.graph.derived import Writer, norm

EXTRACTOR = "backbone"
VERSION = "1"
DOMAIN_SHARE = 0.5     # of a thread's people-bearing records, involving the org's domain
MIN_DOMAIN_RECORDS = 3
EVIDENCE = 6
SLACK = timedelta(days=31)  # around your dates at an org or in a role: planning before, wrap-up after
COURSE_SHARE = 0.5     # of a thread's records naming one course code: it is about that class

# A record's own words: what comes before the text it quotes and before its sign-off ("Thanks,", "--"), where a
# signature names the same course on every message someone sends.
SIGN_OFF = re.compile(r"^\s*(--\s*|(best|thanks|thank you|cheers|regards|best regards|kind regards|warm regards|"
                      r"sincerely|all the best|talk soon)[,!.]?\s*)$", re.I | re.M)
# Words an organization's name starts with that say nothing about which one it is.
GENERIC_ORG_WORDS = frozenset({"the", "university", "college", "school", "institute", "academy", "state", "city",
                               "county", "national", "international", "american", "united", "first", "new", "north",
                               "south", "east", "west", "central", "saint", "san", "los", "las"})


def _orgs(s: Session) -> list[dict]:
    """Your backbone orgs: where you worked or studied (organizations.YOUR_ORGS: your resume, what you said, and what
    your own mail shows), most specific first."""
    from igneous.graph.organizations import YOUR_ORGS

    # Your dates there as you stated them (your resume, then what you said) before the ones your mail shows, and the
    # roles your resume or LinkedIn lists there.
    rows = s.execute(text("""
        SELECT DISTINCT ON (o.id) o.id, o.name, o.key, o.props, (e.props->>'school') IS NOT NULL AS school,
               e.valid_from, e.valid_to,
               (SELECT p.dst FROM edges p WHERE p.src = o.id AND p.type = 'PART_OF' ORDER BY p.id LIMIT 1) AS parent,
               (SELECT p.source_item_id FROM edges p WHERE p.src = o.id AND p.type = 'PART_OF' ORDER BY p.id LIMIT 1)
                   AS parent_record,
               (SELECT r.props->'roles' FROM edges r WHERE r.src = e.src AND r.dst = o.id AND r.type = 'WORKED_AT'
                  AND r.extractor = 'profile') AS roles,
               EXISTS (SELECT 1 FROM edges x WHERE x.src = e.src AND x.dst = o.id AND x.type = 'WORKED_AT'
                         AND x.extractor = ANY(:yours) AND (x.props->>'school') IS NULL) AS job_link
        FROM edges e JOIN nodes o ON o.id = e.dst
        JOIN nodes me ON me.id = e.src AND COALESCE((me.props->>'self')::bool, false)
        WHERE e.type = 'WORKED_AT' AND e.extractor = ANY(:yours) AND o.type = 'Organization'
        ORDER BY o.id, (e.props->>'school') IS NULL, array_position(CAST(:yours AS text[]), e.extractor), e.id
    """), {"yours": list(YOUR_ORGS)}).mappings().all()
    orgs = [dict(r) for r in rows]
    for o in orgs:  # an employer: you had a job there (a TA job at your university makes it one too)
        o["employer"] = o.pop("job_link") or any(not r.get("school") for r in o["roles"] or [])
    parents = {o["parent"] for o in orgs if o["parent"]}
    # Children before parents: a lab claims its threads before the university does.
    return sorted(orgs, key=lambda o: (o["id"] in parents, o["id"]))


def _own_words(body: str) -> str:
    """A record's text without what it quotes and its sign-off and signature."""
    from igneous.rag.chunking import QUOTE_START

    body = body[:m.start()] if (m := QUOTE_START.search(body)) else body
    return body[:m.start()] if (m := SIGN_OFF.search(body)) else body


def _course_shares(s: Session) -> dict[int, tuple[float, str]]:
    """{thread: (the share of its records that name its most named course code, that code)}, for the threads whose
    records name one at all ("CS 481" in most of the capstone's mail and documents). A record names a course in its
    title or its own words (`_own_words`), with the department written in capitals ("CS 481", never "has 300")."""
    from collections import Counter, defaultdict

    from igneous.graph.threads import COURSE_CODE, COURSE_TITLE_SQL, NOT_DEPARTMENTS

    named: dict[int, Counter] = defaultdict(Counter)
    for thread, _record, title, body in s.execute(text("""
        SELECT DISTINCT pe.dst, si.id, coalesce(si.title, ''), coalesce(si.body_text, '')
        FROM edges pe JOIN nodes n ON n.id = pe.src JOIN source_items si ON si.id = n.source_item_id
        WHERE pe.type = 'PART_OF' AND pe.extractor = 'threads'
          AND coalesce(si.title, '') || ' ' || coalesce(si.body_text, '') ~ :c
    """), {"c": COURSE_TITLE_SQL}):
        said = f"{title}\n{_own_words(body)[:4000]}"
        named[thread].update({f"{d} {n}" for d, n in COURSE_CODE.findall(said)
                              if d.isupper() and d.lower() not in NOT_DEPARTMENTS})
    totals = dict(s.execute(text("""SELECT pe.dst, count(DISTINCT n.source_item_id) FROM edges pe
                                    JOIN nodes n ON n.id = pe.src WHERE pe.type = 'PART_OF' AND pe.extractor = 'threads'
                                      AND pe.dst = ANY(:t) GROUP BY pe.dst"""), {"t": sorted(named)}).all())
    return {t: (n / totals[t], code) for t, codes in named.items() if codes and totals.get(t)
            for code, n in [min(codes.items(), key=lambda kv: (-kv[1], kv[0]))]}


def _what(t: dict, shares: dict[int, tuple[float, str]]) -> str | None:
    """What a thread is, as far as placing it goes: 'class', 'work' or 'personal' (a trip, a hobby, a side project), or
    None when that isn't known. The kind a model judged says it first (graph/traversal.py placing_kind: a trip with a
    classmate's course in the mail is still a trip). Otherwise (no model, or a kind like "project" or "event" that says
    neither): a class when most of its records name one course code (a capstone's demo day), and your own when your
    resume or LinkedIn lists it as a project under no organization."""
    from igneous.graph.traversal import placing_kind

    p = t["props"] or {}
    if judged := placing_kind(p.get("kind")):
        return judged
    if shares.get(t["id"], (0, ""))[0] >= COURSE_SHARE:
        return "class"
    return "personal" if p.get("named_from") == "profile" and t["key"].startswith("profile:") else None


def names_for(name: str, aliases: list[str] | None = None) -> set[str]:
    """The names an organization goes by, as `norm` writes them: its name, the names it is also known by, and the
    distinctive first word of its name ("northwind" for Northwind Robotics; never "state" for State University)."""
    names = {norm(name), *(norm(a) for a in aliases or [])}
    words = norm(name).split()
    if len(words) >= 2 and len(words[0]) >= 4 and words[0] not in GENERIC_ORG_WORDS:
        names.add(words[0])
    return names


def _named_for(t: dict, org: dict) -> bool:
    """The thread is named for the org: one of its defining terms is a name the org goes by (`names_for`)."""
    names = names_for(org["name"], (org["props"] or {}).get("aliases"))
    return any(norm(term) in names for term in (t["props"] or {}).get("terms") or [])


def _described(org: dict, threads: list[dict], what: dict[int, str | None]) -> dict[int, tuple[str, dict]]:
    """{thread: (the term, the role)} for each thread one of whose defining terms your description of a role at the
    org names as written (a name: "Heron", never "summer" for a thread called Summer), inside that role's dates. A
    thing of your own (a trip, a hobby) is never work a description names."""
    out = {}
    for r in org["roles"] or []:
        said = r.get("description") or ""
        if not said:
            continue
        for t in threads:
            p = t["props"] or {}
            if t["id"] in out or what.get(t["id"]) == "personal":
                continue
            term = next((x for x in p.get("terms") or [] if len(x) >= 4
                         and re.search(rf"(?<![A-Za-z0-9]){re.escape(x)}(?![A-Za-z0-9])", said)), None)
            if term and _inside(p, _from(r.get("start")), _until(r.get("end"))):
                out[t["id"]] = (term, r)
    return out


def _inside(props: dict, start: datetime | None, end: datetime | None) -> bool:
    """The thread (its props.start and props.end) happened between `start` and `end` (open ends hold anything), a
    month's slack either side."""
    try:
        first, last = (datetime.fromisoformat(props[k]) for k in ("start", "end"))
    except (KeyError, TypeError, ValueError):
        return False
    return (start is None or first >= start - SLACK) and (end is None or last <= end + SLACK)


def _within(props: dict, org: dict) -> bool:
    """The thread happened while you were there."""
    return _inside(props, org["valid_from"], org["valid_to"])


def _from(d: str | None) -> datetime | None:
    """When a role began: the first day its start covers, as stated ('2025-01', '2022': igneous/when.py)."""
    first = when.stated_first(d)
    return datetime.combine(first, time(), UTC) if first else None


def _until(d: str | None) -> datetime | None:
    """When a role ended: the last day its end covers, as stated ('2026' ends on December 31)."""
    last = when.stated_last(d)
    return datetime.combine(last, time(), UTC) if last else None


def _span(role: dict) -> str:
    """When you held a role, as its document states it: 'Jan 2025 - May 2026', '2022 - 2026', 'since Jul 2026'."""
    start, end = when.stated_month(role.get("start")), when.stated_month(role.get("end"))
    if start and end:
        return f"{start} - {end}"
    return f"since {start}" if start else (f"until {end}" if end else "")


def _roles(w: Writer, org: dict, parent: int, hidden: set[str]) -> tuple[list[dict], list[str]]:
    """An org where you had several roles (an internship, then the full-time job; a degree and a TA job): a thread for
    each, under the org's own thread, named by its title. Stated (your resume or LinkedIn lists it): extractor
    'profile'. Returns the roles that may hold threads ({id, title, start, end, span, school}: not one you hid) and
    every role thread's key."""
    from igneous.graph.organizations import slug

    listed = org["roles"] or []
    if len(listed) < 2:
        return [], []
    titles = [slug(r["title"]) or "role" for r in listed]
    out, keys = [], []
    for r, title in zip(listed, titles, strict=True):
        # Its key is its title at the org; a title held twice (two stints) is told apart by when each began.
        key = f"backbone:{org['key']}/{title}" + (f"/{(r.get('start') or '')[:7]}" if titles.count(title) > 1 else "")
        span = _span(r)
        tid = w.project(key, r["title"] or "Role", {
            "derived": EXTRACTOR, "kind": "role", "named_from": "profile", "role_of": org["id"], "title": r["title"],
            "start": r.get("start"), "end": r.get("end"), **({"school": True} if r.get("school") else {})})
        w.edge(tid, parent, "PART_OF", {"why": f"{r.get('via') or 'your resume'}: {r['title']} at {org['name']}"
                                               + (f", {span}" if span else "")},
               confidence=1.0, source_item_id=r.get("source_item_id"), extractor="profile")
        keys.append(key)
        if f"Project:{key}" not in hidden:
            out.append({"id": tid, "title": r["title"], "start": _from(r.get("start")), "end": _until(r.get("end")),
                        "span": span, "school": bool(r.get("school"))})
    return out, keys


def _threads(s: Session, hidden: set[str]) -> list[dict]:
    """Every Project except the ones you hid (`hidden`: their natural keys), and the org and role threads this stage
    makes."""
    return [dict(r) for r in s.execute(text("""
        SELECT n.id, n.key, n.name, n.props FROM nodes n
        WHERE n.type = 'Project' AND n.props->>'derived' IS DISTINCT FROM :x AND NOT (n.type || ':' || n.key = ANY(:h))
        ORDER BY n.id
    """), {"x": EXTRACTOR, "h": sorted(hidden)}).mappings()]


def _org_thread(w: Writer, org: dict, threads: list[dict]) -> tuple[int, str | None]:
    """The org's own thread: the one named like it, else one named for it most of whose conversations involve its
    domains (unless you said it isn't the org's), else one of its own that its children hang on (whose key is returned
    too)."""
    s = w.s
    names = {norm(org["name"]), *(norm(a) for a in (org["props"] or {}).get("aliases", []))}

    def same_name(n: str) -> bool:
        # Exactly, or a shorter name of it, word for word with 2+ words ("State University" for Western State
        # University). A single shared word ("Case") is not enough, and a name that adds words to the org's is
        # something there ("Acme Robotics standup", "State University Robotics Lab").
        return n in names or any(len(n.split()) >= 2 and f" {n} " in f" {m} " for m in names)
    same = [t for t in threads if same_name(norm(t["name"]))
            or any(same_name(norm(a)) for a in (t["props"] or {}).get("aliases", []))]
    made, named = None, []
    if not same and (ds := domains(org)):
        shares = _domain_share(s, ds)
        # "This is wrong" on its placement under the org (or its org thread) says it isn't the org's.
        org_keys = (f"Project:backbone:{org['key']}", f"Organization:{org['key']}")

        def refused(t: dict) -> bool:
            mine = w.rejected.canon.get(t["id"], f"Project:{t['key']}")
            return any(frozenset((mine, k)) in w.rejected.pairs for k in org_keys)

        named = [(t, shares[t["id"]]) for t in threads if _named_for(t, org) and t["id"] in shares
                 and shares[t["id"]][1] >= MIN_DOMAIN_RECORDS and shares[t["id"]][0] >= DOMAIN_SHARE
                 and not refused(t)]
    if named:
        t, (share, _n, _ev) = max(named, key=lambda x: (x[1][1], -x[0]["id"]))
        tid = t["id"]
        why = f"named for the organization; {round(share * 100)}% of its conversations involve {' or '.join(domains(org))}"
    elif same:
        tid = min(same, key=lambda t: (-((t["props"] or {}).get("records") or 0), t["id"]))["id"]
        why = "same name as the organization"
        # Every other thread with its name is the same thing too: its children move up to the org's thread, citing
        # the records their links to it cited, and it leaves the view (the last step hides what this flag marks).
        for t in same:
            if t["id"] != tid:
                for c, p, sid, cited in s.execute(text("""
                        SELECT e.src, e.props, e.source_item_id,
                               ARRAY(SELECT ev.source_item_id FROM edge_evidence ev WHERE ev.edge_id = e.id
                                     AND ev.source_item_id IS NOT NULL ORDER BY ev.source_item_id) AS cited
                        FROM edges e JOIN nodes c ON c.id = e.src AND c.type = 'Project'
                        WHERE e.dst = :gone AND e.type = 'PART_OF' AND e.src <> :keep ORDER BY e.src, e.id"""),
                        {"gone": t["id"], "keep": tid}):
                    w.edge(c, tid, "PART_OF", p, confidence=1.0, source_item_id=sid,
                           evidence=[(x, "backbone", {}) for x in cited])
                s.execute(text("UPDATE nodes SET props = props || jsonb_build_object('same_as_org', CAST(:o AS bigint)) "
                               "WHERE id = :t"), {"t": t["id"], "o": org["id"]})
    else:
        made = f"backbone:{org['key']}"
        tid = w.project(made, org["name"], {"derived": EXTRACTOR, "kind": "organization", "named_from": "profile"})
        why = "organization on your resume"
    # The thread stands for the org from now on: the explorer shows the org and opens to the thread's children.
    s.execute(text("UPDATE nodes SET props = props || jsonb_build_object('org', CAST(:o AS bigint), 'org_why', CAST(:w AS text)) "
                   "WHERE id = :t"), {"o": org["id"], "t": tid, "w": why})
    s.execute(text("UPDATE nodes SET props = props || jsonb_build_object('thread', CAST(:t AS bigint)) WHERE id = :o"),
              {"o": org["id"], "t": tid})
    return tid, made


def domains(org: dict) -> list[str]:
    """The org's email domains (graph/organizations.py): its props.domains, or its key when it is a domain of its
    own."""
    return list((org["props"] or {}).get("domains") or ([org["key"]] if "." in org["key"] and ":" not in org["key"]
                                                        else []))


def _domain_share(s: Session, ds: list[str]) -> dict[int, tuple[float, int, list[int]]]:
    """{thread: (share, records, evidence items)}: how much of each thread's people-bearing records involve the
    domains `ds` (sent from or to an address there, or an event someone there attends)."""
    rows = s.execute(text("""
        WITH rec AS (
            SELECT pe.dst AS t, n.source_item_id AS sid,
                   bool_or(EXISTS (SELECT 1 FROM unnest(CAST(:d AS text[])) d
                                   WHERE p.key LIKE '%@' || d OR p.key LIKE '%.' || d)) AS hit
            FROM edges pe JOIN nodes n ON n.id = pe.src AND n.type IN ('Message', 'Event')
            JOIN edges x ON (x.src = n.id AND x.type = 'RECEIVED') OR (x.dst = n.id AND x.type IN ('SENT', 'ATTENDED'))
            JOIN nodes p ON p.id = CASE WHEN x.src = n.id THEN x.dst ELSE x.src END AND p.type = 'Person'
            LEFT JOIN canonical c ON c.node_id = p.id LEFT JOIN nodes h ON h.id = c.canonical_id
            WHERE pe.type = 'PART_OF' AND pe.extractor = 'threads'
              -- Your own addresses aren't the org's people: your school address is on everything you send.
              AND NOT COALESCE((p.props->>'self')::bool, false) AND NOT COALESCE((h.props->>'self')::bool, false)
            GROUP BY pe.dst, n.source_item_id)
        SELECT t AS thread, avg(hit::int) AS share, count(*) FILTER (WHERE hit) AS n,
               (array_agg(sid ORDER BY sid DESC) FILTER (WHERE hit))[1:6] AS ev
        FROM rec GROUP BY t ORDER BY t
    """), {"d": ds}).mappings().all()
    return {r["thread"]: (float(r["share"]), int(r["n"]), list(r["ev"] or [])) for r in rows}


def _class_evidence(s: Session, thread: int, org: dict) -> list[int]:
    """A class's records from your dates at the school, those naming the school or involving its domains first."""
    return list(s.execute(text("""
        SELECT si.id FROM edges pe JOIN nodes n ON n.id = pe.src JOIN source_items si ON si.id = n.source_item_id
        WHERE pe.dst = :t AND pe.type = 'PART_OF' AND pe.extractor = 'threads'
          AND (CAST(:a AS timestamptz) IS NULL OR si.occurred_at >= CAST(:a AS timestamptz) - interval '31 days')
          AND (CAST(:b AS timestamptz) IS NULL OR si.occurred_at <= CAST(:b AS timestamptz) + interval '31 days')
        ORDER BY (si.title || ' ' || coalesce(si.body_text, '')) ILIKE :name
                 OR EXISTS (SELECT 1 FROM unnest(CAST(:d AS text[])) d
                            WHERE CAST(si.raw_meta AS text) ILIKE '%@' || d || '%') DESC,
                 si.occurred_at DESC, si.id DESC
        LIMIT :n
    """), {"t": thread, "a": org["valid_from"], "b": org["valid_to"], "name": f"%{org['name']}%", "d": domains(org),
           "n": EVIDENCE}).scalars())


def run(s: Session, log=print) -> dict:
    # Only this stage's own rows: its links between Projects (inferred and stated), its flags.
    s.execute(text("""DELETE FROM edges e USING nodes c, nodes p WHERE c.id = e.src AND p.id = e.dst
                      AND c.type = 'Project' AND p.type = 'Project' AND e.type = 'PART_OF'
                      AND e.extractor IN (:x, 'profile')"""), {"x": EXTRACTOR})
    s.execute(text("UPDATE nodes SET props = props - 'org' - 'org_why' WHERE type = 'Project' AND props ? 'org'"))
    s.execute(text("UPDATE nodes SET props = props - 'thread' WHERE type = 'Organization' AND props ? 'thread'"))
    s.execute(text("UPDATE nodes SET props = props - 'same_as_org' WHERE type = 'Project' AND props ? 'same_as_org'"))
    from igneous.graph import overrides
    from igneous.graph.derived import rekeyed

    w = Writer(s, EXTRACTOR, VERSION)
    orgs = _orgs(s)
    hidden = overrides.plan(overrides.load(s), rekeyed(s)).hidden
    threads = _threads(s, hidden)
    # A name on your resume is the life thread of that name before any other Project (a repo folder of the same name).
    by_name: dict[str, int] = {}
    for t in sorted(threads, key=lambda t: ((t["props"] or {}).get("derived") != "threads",
                                            -((t["props"] or {}).get("records") or 0), t["id"])):
        by_name.setdefault(norm(t["name"]), t["id"])
    made = {o["id"]: _org_thread(w, o, threads) for o in orgs}
    org_thread = {o: tid for o, (tid, _key) in made.items()}
    roles: dict[int, list[dict]] = {}
    keys = [key for _tid, key in made.values() if key]
    for o in orgs:
        roles[o["id"]], role_keys = _roles(w, o, org_thread[o["id"]], hidden)
        keys += role_keys
    # Org threads of orgs no longer on your backbone (or now with a thread of their own name) go, and so do the
    # threads of roles no longer listed.
    s.execute(text("""DELETE FROM nodes WHERE type = 'Project' AND props->>'derived' = :x AND NOT (key = ANY(:k))"""),
              {"x": EXTRACTOR, "k": sorted(keys)})
    # A thread you put under an org's thread is under the one made now, which is keyed by the org's key now.
    from igneous.graph.threads import stated_hierarchy
    stated_hierarchy(s)
    by_id = {t["id"]: t for t in threads}
    shares = _course_shares(s)
    what = {t["id"]: _what(t, shares) for t in threads}

    def place(t: int, o: dict, why: str, role: dict | None = None, **edge) -> int | None:
        """Put thread `t` under org `o`: under `role` when what you wrote about that role names the thread, else under
        the one role there whose dates hold it (a class only under a degree, anything else only under a job), else
        under the org's own thread. A placement you said is wrong stays out: one under the org's thread keeps the
        thread out of the org and its roles; one under a role keeps it out of that role."""
        ot = org_thread[o["id"]]
        if w.rejected.blocks(t, ot):
            return None
        p = (by_id.get(t) or {}).get("props") or {}
        held = [r for r in roles[o["id"]] if not w.rejected.blocks(t, r["id"])]
        if role is not None:
            fits = [r for r in held if (r["title"], r["start"]) == (role["title"], _from(role.get("start")))]
        else:
            fits = [r for r in held if r["school"] == (what.get(t) == "class") and _inside(p, r["start"], r["end"])]
            if len(fits) == 1:
                why += f", while you were {fits[0]['title']} there" + (f" ({fits[0]['span']})" if fits[0]["span"] else "")
        return w.edge(t, fits[0]["id"] if len(fits) == 1 else ot, "PART_OF", {"why": why}, **edge)

    def kind_of(t: int) -> str:
        """What the thread is, for a reason: the course most of its records name, or the kind a model judged."""
        share, code = shares.get(t, (0, ""))
        if share >= COURSE_SHARE:
            return f"most of its records name {code}"
        kind = ((by_id.get(t) or {}).get("props") or {}).get("kind") or ""
        return f"a {kind}" if kind and kind != "thread" else ""

    # Threads that already have a parent you stated keep it; the backbone fills in the rest.
    has_parent = set(s.execute(text("""
        SELECT e.src FROM edges e JOIN nodes p ON p.id = e.dst AND p.type = 'Project'
        WHERE e.type = 'PART_OF' AND e.extractor = 'user'""")).scalars())
    placed: set[int] = set(org_thread.values())
    stats = {"orgs": len(orgs), "roles": sum(len(r) for r in roles.values()), "stated": 0, "described": 0,
             "by_domain": 0, "nested": 0, "classes": 0}
    # What your resume and LinkedIn state, for every org, before anything is inferred: an org inside an org, the
    # projects your resume lists under it, what your description of a role there names.
    for o in orgs:
        ot = org_thread[o["id"]]
        # An org inside an org (the Lab in State University): its thread is under the parent's.
        if o["parent"] in org_thread:
            w.edge(ot, org_thread[o["parent"]], "PART_OF", {"why": "part of it, per your resume"}, confidence=1.0,
                   extractor="profile", source_item_id=o["parent_record"])
            stats["nested"] += 1
        for listed in sorted((o["props"] or {}).get("resume_projects", []), key=lambda p: p["name"]):
            t = by_name.get(norm(listed["name"]))
            if t and t != ot and t not in placed:
                place(t, o, f"your resume lists it under {o['name']}", confidence=1.0, extractor="profile",
                      source_item_id=listed.get("source_item_id"))
                placed.add(t)
                stats["stated"] += 1
    for o in orgs:
        ot = org_thread[o["id"]]
        for t, (term, role) in sorted(_described(o, threads, what).items()):
            span, sid = _span(role), role.get("source_item_id")
            if t not in placed and t not in has_parent and t != ot and place(
                    t, o, f"what you wrote about your {role['title']} role" + (f" ({span})" if span else "")
                    + f" names {term}", role=role, confidence=0.9, evidence=[(sid, "backbone", {})] if sid else []):
                placed.add(t)
                stats["described"] += 1
    for o in orgs:
        ot = org_thread[o["id"]]
        ds = domains(o)
        if not ds:
            continue
        for t, (share, n, ev) in _domain_share(s, ds).items():
            if t in placed or t in has_parent or t == ot or t not in by_id or n < MIN_DOMAIN_RECORDS \
                    or share < DOMAIN_SHARE:
                continue
            # Only what the org holds: a class at a school, a job's work at an employer, a thread named for it.
            named = what[t] != "personal" and _named_for(by_id[t], o)
            if not (named or (what[t] == "class" and o["school"]) or (what[t] == "work" and o["employer"])):
                continue
            why = f"{round(share * 100)}% of its conversations involve {' or '.join(ds)}"
            said = f"named for {o['name']}" if named else kind_of(t)
            if place(t, o, f"{said}; {why}" if said else why, confidence=round(share, 3),
                     evidence=[(sid, "backbone", {}) for sid in ev[:EVIDENCE]]):
                placed.add(t)
                stats["by_domain"] += 1
    schools = [o for o in orgs if o.get("school")]
    for t in threads if schools else []:
        p = t["props"] or {}
        if t["id"] in placed or t["id"] in has_parent or what[t["id"]] != "class":
            continue
        inside = [o for o in schools if _within(p, o)]
        if len(inside) == 1:
            school = inside[0]
            if place(t["id"], school, f"a class you took while at {school['name']}", confidence=0.9,
                     evidence=[(sid, "backbone", {}) for sid in _class_evidence(s, t["id"], school)]):
                placed.add(t["id"])
                stats["classes"] += 1
    stats["skipped_rejected"] = w.skipped
    if log:
        log(json.dumps(stats))
    return stats
