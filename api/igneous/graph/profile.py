"""Your profile, from the documents that describe you (resumes, CVs, LinkedIn): the backbone of the graph.

Messages are scattered evidence; a resume says outright where you worked, what you built and when, in the names
you use. So the biggest parts of your life come from there first, and everything else attaches to them:

  1. Self-describing documents: files in Drive, local folders or Notes (400-30,000 characters) titled like a resume,
     CV or LinkedIn export, or laid out like one whatever their name: an Experience heading and an Education heading,
     each on a line of its own. Newest first. Every version is read once (cached by content), and counts only when it
     is about you and names you.
  2. One structured extraction per version: experience {org, title, start, end}, education {school, degree,
     start, end}, projects {name, description, course}. Each fact keeps the document it came from, and each date the
     precision the document gives it (a year, a month or a day: igneous/when.py `stated`): it covers every day it
     states, and reads as it was written, a degree "2022 - 2026", never "Jan 2022 - Dec 2026".
  3. Experience and education -> you WORKED_AT an Organization named as you name it ("BigCo", "Startup Studio",
     your school) and keyed as a company is (`org:<slug>`, as LinkedIn and contact cards key it, so whichever stage
     meets it first, it is one node; graph/organizations.py company_for), with the domain the document gives it
     (props.domain on the link: the organizations stage gives that domain to this organization). One link per
     organization holds every role you had there (props.roles: an internship, then the full-time job; a degree),
     each its own title and dates (and, from LinkedIn, the description you wrote for it), newest first; the link
     spans them all (valid_from, valid_to). The backbone gives an organization with several roles a thread for
     each, and places under it what your description of a role there names (graph/backbone.py). These are stated facts
     (extractor 'profile'): never judged by the verifier. Projects -> pinned rows in the thread registry (origin
     'profile'), named as you name them and found by their full name, or a name word of it that stands for the
     project in your records ("Atlas" for "Atlas Mobile App", not "Mobile"; a word the name writes in lowercase, as
     "based" in "Raft-based key-value store", is a common word, never a name). A project your document says you did
     for a course ("Harborline (CS 481 capstone)") names that course on its row (anchor 'course'): the class holds it
     as its part, one thread (graph/resolve_threads.py).
  4. A role is one title at one organization over one stretch of time: the same title in two documents, at dates
     that overlap, is one role, while a second stint is another; a degree at one school is one whatever each document
     calls it ("B.S. Computer Science", "Bachelor of Science - BS, Computer Science") at dates that overlap. A date a
     document leaves out covers any (a resume that gives only the month you graduate). Every version adds to it: an
     older version adds what the newer ones left out, and a newer one wins on title and dates, except that an end it
     leaves open ("present") gives way to an end another document states for after the newer one was written. Two names of one organization (your resume's "Northwind" and LinkedIn's "Northwind Robotics",
     the company its people name) are one organization with every role from both, named as the newest document
     names it. Each project comes from the newest version that names it the same way.

A LinkedIn export (connectors/linkedin.py) is read too, without a model: its profile item carries the same structure
in `raw_meta.profile`. It has no date of its own, so a dated resume wins on dates and LinkedIn fills in what the
resumes leave out, an end included.
"""
import hashlib
import json
import re
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import when
from igneous.config import settings
from igneous.graph import identity
from igneous.graph.derived import norm
from igneous.graph.organizations import company_for, domain_of

EXTRACTOR = "profile"
VERSION = "1"
ALIAS_SHARE = 0.5  # a word of a project's name stands for it when at least this share of its records name the project
GENERIC_WORDS = {"project", "platform", "system", "the", "app", "application", "tool", "website", "site", "service",
                 "mobile", "web", "data", "team", "group", "new", "research", "study", "design", "development"}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["is_about_owner", "person_name", "experience", "education", "projects"],
    "properties": {
        "is_about_owner": {"type": "boolean"},
        "person_name": {"type": "string"},
        "experience": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["org", "title", "start", "end", "domain_hint", "parent", "project"],
            "properties": {"org": {"type": "string"}, "title": {"type": "string"}, "start": {"type": "string"},
                           "end": {"type": "string"}, "domain_hint": {"type": "string"},
                           "parent": {"type": "string"}, "project": {"type": "string"}}}},
        "education": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["school", "degree", "start", "end", "domain_hint"],
            "properties": {"school": {"type": "string"}, "degree": {"type": "string"}, "start": {"type": "string"},
                           "end": {"type": "string"}, "domain_hint": {"type": "string"}}}},
        "projects": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["name", "description", "org", "course"],
            "properties": {"name": {"type": "string"}, "description": {"type": "string"},
                           "org": {"type": "string"}, "course": {"type": "string"}}}},
    },
}


# A resume's section headings, each a line of its own (newline-sensitive: ^ and $ match at each line).
EXPERIENCE_HEADING = (r"(?n)^[ \t]*(((work|professional|relevant)[ \t]+)?experience|employment([ \t]+history)?)"
                      r"[ \t]*:?[ \t]*$")
EDUCATION_HEADING = r"(?n)^[ \t]*education[ \t]*:?[ \t]*$"


def documents(s: Session) -> list:
    """Candidate self-describing documents, newest first: files titled like a resume or CV, or laid out like one (an
    Experience and an Education heading), then the LinkedIn profile (`given`: its structure, already extracted;
    `positions`: its positions as the export lists them, each with the description you wrote for it)."""
    return s.execute(text(r"""
        SELECT id, source, title, occurred_at, body_text, NULL::jsonb AS given, NULL::jsonb AS positions
        FROM source_items
        WHERE source IN ('fs', 'drive', 'notes') AND coalesce(body_text, '') <> ''
          AND (title ~* '(resume|résumé|\mcv\M|curriculum vitae|linkedin)'
               OR (body_text ~* :experience AND body_text ~* :education))
          AND length(body_text) BETWEEN 400 AND 30000
        UNION ALL
        SELECT id, source, title, occurred_at, body_text, raw_meta->'profile', raw_meta->'positions' FROM source_items
        WHERE source = 'linkedin' AND external_id = 'profile' AND raw_meta ? 'profile'
        ORDER BY occurred_at DESC NULLS LAST, id DESC
    """), {"experience": EXPERIENCE_HEADING, "education": EDUCATION_HEADING}).all()


def _on(value) -> str | None:
    """A role's date as its document states it ('2022', '2025-01', '2025-01-21': `when.stated`), or the day a link you
    stated starts or ends."""
    if value is None:
        return None
    return when.day(value) if isinstance(value, datetime) else when.stated(str(value))


def history(s: Session, me: int) -> list[dict]:
    """Where you worked and studied, newest first: each role your resume or LinkedIn lists (one organization's link
    holds them all, props.roles: `run`) with its own dates, and each link you stated yourself. Each is {org, title,
    start, end, school, via ('your resume', 'your LinkedIn' or 'you'), description, source_item_id (the record that
    lists it), stated (you said it)}."""
    out = []
    for r in s.execute(text("""
            SELECT e.dst AS org, e.extractor, e.props, e.valid_from, e.valid_to, e.source_item_id FROM edges e
            WHERE e.src = :me AND e.type = 'WORKED_AT' AND e.extractor IN ('profile', 'user')
              AND COALESCE(e.props->>'verdict', '') <> 'drop'
            ORDER BY e.id"""), {"me": me}).mappings():
        props, stated = r["props"] or {}, r["extractor"] == "user"
        roles = props.get("roles") or [{"title": props.get("title"), "start": r["valid_from"], "end": r["valid_to"],
                                        "school": props.get("school"), "source_item_id": r["source_item_id"]}]
        out += [{"org": r["org"], "title": role.get("title"), "start": _on(role.get("start")),
                 "end": _on(role.get("end")), "school": bool(role.get("school")),
                 "via": "you" if stated else role.get("via") or "your resume", "description": role.get("description"),
                 "source_item_id": role.get("source_item_id"), "stated": stated} for role in roles]
    return sorted(out, key=lambda h: when.stated_first(h["start"]) or date.min, reverse=True)


def you(s: Session) -> dict | None:
    """Your profile as your own panel in the explorer shows it, or None with no owner: where you worked and studied
    (`history`, each role with its organization's name and the role's own thread when the backbone keeps one), the
    projects your resume or LinkedIn names, and the records it is read from (cards, newest first)."""
    from igneous.graph.visibility import visible
    from igneous.items import cards

    me = identity.self_id(s)
    if me is None:
        return None
    held = history(s, me)
    orgs = dict(s.execute(text("SELECT id, name FROM nodes WHERE id = ANY(:i)"),
                          {"i": sorted({h["org"] for h in held})}).all())
    threads = {(int(r.role_of), r.title, (r.start or "")[:10]): r.id for r in s.execute(text(f"""
        SELECT n.id, n.props->>'role_of' AS role_of, n.props->>'title' AS title, n.props->>'start' AS start
        FROM nodes n WHERE n.type = 'Project' AND n.props->>'kind' = 'role' AND {visible('n')}"""))}
    projects = [dict(r) for r in s.execute(text(f"""
        SELECT n.id, n.name, n.props->>'start' AS start, n.props->>'end' AS end FROM nodes n
        WHERE n.type = 'Project' AND n.key LIKE 'profile:%' AND {visible('n')}
        ORDER BY n.props->>'start' DESC NULLS LAST, n.name""")).mappings()]
    read = {h["source_item_id"] for h in held if h["source_item_id"]} | set(s.execute(text("""
        SELECT (p->>'source_item_id')::bigint FROM nodes n, jsonb_array_elements(n.props->'resume_projects') p
        WHERE n.type = 'Organization' AND p ? 'source_item_id'""")).scalars())
    found = cards(s, read)
    newest = s.execute(text("""SELECT id FROM source_items WHERE id = ANY(:i)
                               ORDER BY occurred_at DESC NULLS LAST, id DESC"""), {"i": sorted(read)}).scalars()
    return {"history": [{"org": {"id": h["org"], "name": orgs.get(h["org"])}, "title": h["title"], "start": h["start"],
                         "end": h["end"], "school": h["school"], "via": h["via"], "description": h["description"],
                         "source": h["source_item_id"],
                         "thread": threads.get((h["org"], h["title"], h["start"] or ""))} for h in held],
            "projects": projects,
            "documents": [found[i] for i in newest if i in found]}


def _described(doc, entry: dict) -> str:
    """What you wrote about a position in your LinkedIn export (its Description), '' when nothing."""
    for p in doc.positions or []:
        if (p.get("org"), p.get("title"), p.get("start") or "") == (entry.get("org"), entry.get("title"),
                                                                     entry.get("start") or ""):
            return (p.get("description") or "").strip()
    return ""


def cache_key(body: str) -> str:
    """Where the reading of a document with this text is cached (llm_cache)."""
    return "profile-extract:v4:" + hashlib.sha256(body.encode()).hexdigest()


def extract(s: Session, doc) -> dict | None:
    """One cached structured read of a document. Uses the stronger model: this is the backbone, once per version.
    A version already read keeps counting with the model off; a new one is read only if its source is opted in
    (igneous/llm.py)."""
    from igneous.llm import LLMDisabled, allowed_sources, cache_lookup, cache_store, structured

    if doc.given:  # the LinkedIn export states it outright: no model call
        return doc.given
    key = cache_key(doc.body_text)
    cached = cache_lookup(key)
    if cached is not None:
        return cached
    if not settings.llm_enabled or doc.source not in allowed_sources():
        return None
    try:
        out, _ = structured(
            "Read a document and, if it describes its owner (a resume, CV or profile), extract their history as "
            "they state it. Use the organization and project names exactly as written ('BigCo', 'Startup Studio', "
            "'Robotics Lab'). An entry's org is the organization alone: when a heading combines an institution, an "
            "organization and a project or client ('State U Robotics Lab - Acme Client'), org is the organization ('Robotics Lab'), "
            "parent is the larger institution it belongs to ('State University', spelled out), and "
            "project is the project or client ('Acme Client'); otherwise parent and project are ''. Dates as YYYY-MM "
            "(or YYYY, or 'present'). domain_hint: the organization's or school's own email/web domain if you can "
            "tell (employer.com, university.edu), else ''; a lab or program inside a university has no domain of its own (''). "
            "A project's org: the employer or lab it was done for, else ''. A project's course: the course it was "
            "done for, by its code as written ('CS 481'), when the document says so, else ''. If the "
            "document isn't about its owner, is_about_owner=false and leave the lists empty. person_name: the full "
            "name of the person the document is about, exactly as written at the top.",
            doc.body_text[:12000], SCHEMA, max_tokens=3000)
    except LLMDisabled:
        return None
    except Exception:
        return None
    cache_store(key, out)
    return out


def _is_me(name: str, my_names: set[str]) -> bool:
    """The document's subject is you: first and last name match one of your own names."""
    words = [w for w in re.findall(r"[a-z]+", (name or "").lower()) if len(w) > 1]
    if len(words) < 2:
        return False
    return any(words[0] in mine.split() and words[-1] in mine.split() for mine in my_names)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _first(role: dict) -> date:
    """The first day a role may have begun: the first its start covers (`when.stated_first`)."""
    return when.stated_first(role["start"]) or date.min


def _last(role: dict) -> date:
    """The last day a role may have lasted to: the last its end covers, or none while it is open."""
    return when.stated_last(role["end"]) or date.max


def _same_role(a: dict, b: dict) -> bool:
    """Two documents' entries for one role: the same title, at dates that overlap; or, at a school, a degree at dates
    that overlap, however each spells it ("B.S. Computer Science", "Bachelor of Science - BS, Computer Science"). Two
    stints with one title are two roles. A date covers every day it states ("2026" ends in December, "2025-05" at the
    end of May), and one a document leaves out covers any: a resume that says only when you graduate ("May 2026")
    holds the same degree as a profile that says when you started."""
    overlap = _first(a) <= _last(b) and _first(b) <= _last(a)
    return overlap and (norm(a["title"]) == norm(b["title"]) or (a["school"] and b["school"]))


def _merge_role(kept: dict, older: dict) -> None:
    """An older document's entry for a role adds what the newer ones left out. The newer one wins on dates, except
    that an end it leaves open ("present") gives way to an end the other states for after the newer one was written
    (a LinkedIn export has no date of its own, so its end always counts)."""
    kept["start"] = kept["start"] or older["start"]
    if kept["end"] is None and older["end"] and (kept["at"] is None or _last(older) > date.fromisoformat(kept["at"])):
        kept["end"] = older["end"]
    kept["description"] = kept["description"] or older["description"]


def aliases(s: Session, name: str) -> list[str]:
    """Name words of a project's name that stand for it on their own: at least ALIAS_SHARE of the life-source records
    naming the word (as a whole word) name the whole project too. A name word is one the name writes with a capital
    ("Kestrel" in "Kestrel Mobile Suite"), as a thread's terms are (graph/threads.py): a word it writes in lowercase
    ("based" in "Raft-based key-value store") is a common word whatever few records hold it. A word used for other
    things ("Mobile" in your phone bills) isn't one, nor is a generic word."""
    from igneous.source_catalog import LIFE

    out = []
    for word in dict.fromkeys(re.findall(r"[A-Z][A-Za-z0-9]{3,}", name)):
        if word.lower() in GENERIC_WORDS or word.lower() == name.lower():
            continue
        named, both = s.execute(text("""
            SELECT count(*), count(*) FILTER (WHERE hay ~* :full) FROM (
                SELECT coalesce(title, '') || ' ' || left(coalesce(body_text, ''), 4000) AS hay FROM source_items
                WHERE source = ANY(:src)) q WHERE hay ~* :word
        """), {"word": r"\m" + re.escape(word) + r"\M", "full": r"\m" + re.escape(name) + r"\M",
               "src": sorted(LIFE)}).one()
        if named and both / named >= ALIAS_SHARE:
            out.append(word)
    return out


def run(s: Session, log=print) -> dict:
    """Build the backbone from every self-describing document, newest first (newer wins, older adds what it lacks).
    Owns WORKED_AT and Organization PART_OF edges with extractor 'profile', and the registry rows of origin
    'profile'."""
    self_id = identity.self_id(s)
    if self_id is None:
        return {"documents": 0}
    s.execute(text("""DELETE FROM edges e USING nodes a WHERE a.id = e.src AND e.extractor = :x
                      AND a.type <> 'Project'"""), {"x": EXTRACTOR})
    my_names = {n.lower() for n in s.execute(text("""
        SELECT n.name FROM nodes n WHERE n.id = :me OR n.id IN (SELECT node_id FROM canonical WHERE canonical_id = :me)
    """), {"me": self_id}).scalars() if n and "@" not in n}
    # Every entry, newest document first: a position (or a degree, at a school) is (organization, title, dates). The
    # organization's name, domain and parent come from the newest entry that gives them, per name as written.
    orgs: dict[str, dict] = {}     # org slug -> {name, domain_hint, parent, project, school}
    entries: list[tuple[str, dict]] = []  # (org slug, role)
    projects: dict[str, dict] = {}
    used = 0
    for doc in documents(s):
        out = extract(s, doc)
        if not out or not out.get("is_about_owner"):
            continue
        # A resume in your Drive may be a friend's you reviewed: only one that names YOU counts. A LinkedIn export
        # is always of the account that exported it.
        if doc.source != "linkedin" and not _is_me(out.get("person_name", ""), my_names):
            continue
        used += 1
        via = "your LinkedIn" if doc.source == "linkedin" else "your resume"
        at = when.day(doc.occurred_at) if doc.occurred_at else None
        found = [(ed.get("school") or "", ed, True) for ed in out.get("education", [])] + \
                [(e.get("org") or "", e, False) for e in out.get("experience", [])]
        for name, e, school in found:
            k = _slug(name)
            if not k:
                continue
            org = orgs.setdefault(k, {"name": name, "domain_hint": "", "parent": "", "project": "", "school": False})
            if not org["project"] and (e.get("project") or "").strip():
                org["project_doc"] = doc.id  # the document that lists the project under the organization
            for field in ("domain_hint", "parent", "project"):
                org[field] = org[field] or (e.get(field) or "").strip()
            org["school"] |= school
            entries.append((k, {"title": ((e.get("degree") if school else e.get("title")) or "").strip(),
                                "school": school, "start": when.stated(e.get("start")),
                                "end": when.stated(e.get("end")),
                                "via": via, "doc": doc.id, "at": at, "description": "" if school else _described(doc, e)}))
        for p in out.get("projects", []):
            k = _slug(p["name"])
            if k and k not in projects:
                projects[k] = {**p, "doc": doc.id}

    # An organization is keyed as a company is (`org:<slug>`, the key LinkedIn and contact cards give it), whatever
    # stage or record meets it first: by the name its domain's own people give it, else by yours, and named as you
    # name it (graph/organizations.py company_for). The domain your resume gives it is its claim, which the
    # organizations stage reads off the WORKED_AT link (props.domain). A domain names one organization: schools claim
    # theirs first, and a later entry with the same domain (a lab at the university) is part of the one that claimed
    # it, never a rename of it.
    claimed: dict[str, int] = {}   # domain -> the org that claimed it
    by_name: dict[str, int] = {}   # the names your documents give -> org
    named: set[int] = set()        # the orgs named this run: by the newest entry that names them

    def org_node(name: str, domain: str) -> tuple[int | None, int | None]:
        """(org id, the org it's part of when another one claimed its domain first); no id for a name that can't be
        an organization's."""
        d = (domain or "").lower().strip()
        d = d if domain_of(f"x@{d}") == d else ""
        nid = by_name.get(_slug(name))
        if nid is None:
            company = company_for(s, name, "" if d in claimed else d)
            if company is None:
                return None, None
            nid = s.execute(text("""
                INSERT INTO nodes (type, key, name, props) VALUES ('Organization', :k, :n, '{"named_by": "profile"}')
                ON CONFLICT (type, key) DO UPDATE SET props = nodes.props || '{"named_by": "profile"}'
                RETURNING id
            """), {"k": company[0], "n": company[1]}).scalar_one()
            if nid not in named:
                s.execute(text("UPDATE nodes SET name = :n WHERE id = :i AND name IS DISTINCT FROM :n"),
                          {"n": company[1], "i": nid})
                named.add(nid)
            by_name[_slug(name)] = nid
        if d:
            claimed.setdefault(d, nid)
        return nid, (claimed[d] if d and claimed[d] != nid else None)

    def claim(oid: int) -> dict:
        """The domain `oid` claims, for its WORKED_AT link (graph/organizations.py reads it)."""
        return next(({"domain": d} for d, n in sorted(claimed.items()) if n == oid), {})

    def edge(src: int, dst: int, type_: str, props: dict, frm=None, to=None, sid=None):
        s.execute(text("""
            INSERT INTO edges (src, dst, type, props, valid_from, valid_to, extractor, extractor_version, confidence,
                               source_item_id)
            VALUES (:a, :b, :t, CAST(:p AS jsonb), :f, :u, :x, :v, 1.0, :sid)
            ON CONFLICT (src, dst, type, extractor) DO UPDATE SET props = EXCLUDED.props,
                valid_from = EXCLUDED.valid_from, valid_to = EXCLUDED.valid_to
        """), {"a": src, "b": dst, "t": type_, "p": json.dumps(props), "f": frm, "u": to, "x": EXTRACTOR, "v": VERSION,
               "sid": sid})

    org_ids: dict[str, int] = {}
    part_of: dict[str, int] = {}  # org slug -> the org that claimed its domain first
    named_projects: dict[int, dict[str, int]] = {}  # org -> {project your resume puts under it: the document}
    # Each name's organization, schools first: they claim their domains before a lab at the same domain does.
    for k, e in sorted(orgs.items(), key=lambda kv: not kv[1]["school"]):
        oid, by_domain = org_node(e["name"], e["domain_hint"])
        if oid is not None:
            org_ids[k] = oid
            if by_domain:
                part_of[k] = by_domain
    # Every role at each organization, newest document first, under whatever name each document gives it ("Northwind"
    # on your resume, "Northwind Robotics" on LinkedIn: one organization): each entry for a role adds to the one role
    # (`_same_role`, `_merge_role`).
    roles_at: dict[int, list[dict]] = {}
    for k, role in entries:
        if k not in org_ids:
            continue
        roles = roles_at.setdefault(org_ids[k], [])
        same = next((r for r in roles if r["school"] == role["school"] and _same_role(r, role)), None)
        if same:
            _merge_role(same, role)
        else:
            roles.append(role)
    for oid, listed in roles_at.items():
        # One link per organization (edges are one per pair, type and stage), with every role you had there, newest
        # first, each with its own dates as its document states them; the link spans every day they cover.
        roles = sorted(listed, key=lambda r: (_first(r), _last(r), r["title"]), reverse=True)
        vias = {via: [r["title"] for r in roles if r["via"] == via] for via in dict.fromkeys(r["via"] for r in roles)}
        props = {"why": "; ".join(f"{via}: {', '.join(titles)}" for via, titles in vias.items()),
                 "title": roles[0]["title"],
                 "roles": [{"title": r["title"], "start": r["start"], "end": r["end"], "via": r["via"],
                            "source_item_id": r["doc"], **({"school": True} if r["school"] else {}),
                            **({"description": r["description"]} if r["description"] else {})} for r in roles],
                 **({"school": True} if any(r["school"] for r in roles) else {}), **claim(oid)}
        edge(self_id, oid, "WORKED_AT", props, min((_first(r) for r in roles if r["start"]), default=None),
             None if any(r["end"] is None for r in roles) else max(_last(r) for r in roles), roles[0]["doc"])
    for k, oid in org_ids.items():
        e, first = orgs[k], next(r for slug, r in entries if slug == k)
        parent = part_of.get(k)
        if e["parent"]:
            parent = by_name.get(_slug(e["parent"])) or org_node(e["parent"], "")[0]
        if parent and parent != oid:
            edge(oid, parent, "PART_OF", {"why": f"{first['via']}: {e['name']} is part of {e['parent'] or 'it'}"},
                 sid=first["doc"])
        if e["project"]:
            named_projects.setdefault(oid, {}).setdefault(e["project"], e["project_doc"])
    # Projects become pinned rows of the thread registry, named as you name them, each with the course your document
    # says it was done for (anchor 'course': the class holds it as its part, graph/resolve_threads.py). A row keeps its
    # state (a project folded into a thread stays its facet); a project your documents no longer list goes.
    from igneous.graph.threads import course_codes

    keys = []
    for k, p in projects.items():
        key = "profile:" + hashlib.sha256(k.encode()).hexdigest()[:16]
        keys.append(key)
        terms = list(dict.fromkeys([p["name"], *aliases(s, p["name"])]))
        course = set(course_codes(p.get("course") or ""))
        course = course.pop() if len(course) == 1 else None
        s.execute(text("""
            INSERT INTO thread_registry (key, name, kind, terms, status, pinned, origin, confidence, anchor,
                                         anchor_name)
            VALUES (:k, :n, 'project', :t, 'active', true, 'profile', 1.0, :a, :c)
            ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, terms = EXCLUDED.terms, anchor = EXCLUDED.anchor,
                anchor_name = EXCLUDED.anchor_name, pinned = true, updated_at = now()
            WHERE (thread_registry.name, thread_registry.terms, thread_registry.anchor, thread_registry.anchor_name)
                  IS DISTINCT FROM (EXCLUDED.name, EXCLUDED.terms, EXCLUDED.anchor, EXCLUDED.anchor_name)
        """), {"k": key, "n": p["name"][:80], "t": terms, "a": "course" if course else None, "c": course})
        oid = org_ids.get(_slug(p.get("org") or "")) or by_name.get(_slug(p.get("org") or ""))
        if oid:
            named_projects.setdefault(oid, {}).setdefault(p["name"], p["doc"])
    # Which projects sit under which org, each with the document that says so: read by the backbone stage once threads
    # exist (graph/backbone.py).
    s.execute(text("UPDATE nodes SET props = props - 'resume_projects' WHERE type = 'Organization' AND props ? 'resume_projects'"))
    for oid, listed in named_projects.items():
        s.execute(text("UPDATE nodes SET props = props || jsonb_build_object('resume_projects', CAST(:n AS jsonb)) WHERE id = :i"),
                  {"n": json.dumps([{"name": n, "source_item_id": listed[n]} for n in sorted(listed)]), "i": oid})
    s.execute(text("DELETE FROM thread_registry WHERE origin = 'profile' AND NOT (key = ANY(:k))"), {"k": keys})
    # Organizations an older reading of your resume made that nothing points at any more.
    s.execute(text("""DELETE FROM nodes n WHERE n.type = 'Organization' AND n.props->>'named_by' = 'profile'
                      AND NOT EXISTS (SELECT 1 FROM edges e WHERE e.src = n.id OR e.dst = n.id)
                      AND NOT EXISTS (SELECT 1 FROM spine_node_support x WHERE x.node_id = n.id)"""))
    schools = {oid for oid, roles in roles_at.items() if any(r["school"] for r in roles)}
    stats = {"documents": used, "orgs": len(roles_at) - len(schools), "schools": len(schools),
             "roles": sum(len(roles) for roles in roles_at.values()), "projects": len(projects)}
    if log:
        log(json.dumps(stats))
    return stats
