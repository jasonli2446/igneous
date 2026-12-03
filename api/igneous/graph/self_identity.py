"""Work out who the owner of the graph is, from identity signals only (never from a name alone).

The owner is the Person `me`. Sources that are yours by nature create it (Messages, AI chats, Maps visits, your
LinkedIn profile: graph/spine.py), and this stage links it to every identity that is provably the same human, with
one SAME_AS edge per signal (extractor 'self', which resolve.refresh_canonical trusts):

  google_account   the Google account the user signed in with (oauth_tokens)
  gmail_sent       the From address on Gmail messages labeled SENT (send-as aliases included)
  archive_sent     a mail archive's owner: the address that sent most of each mailbox's sent folders, when every
                   mailbox in the archive has the same one (one person's mail, not several people's)
  archive_alias    another address that sent from those sent folders under the owner's name, by the name evidence
                   entity resolution requires (resolve.same_name); an assistant sending for the owner has their own
  archive_received an address that mail in the archive's other folders went to under exactly the owner's first name
                   and surname, on mail that reached none of the owner's addresses above (so not a relative or
                   namesake copied with the owner); or one no header names, the only recipient of mail there, whose
                   local part is the owner's first initial or first name and surname at the domain of one of those
                   addresses (pallen@ for phillip.allen@enron.com; never another domain, where that local part can
                   be someone else's)
  imessage_handle  the phone numbers / Apple IDs the user's own iMessages went out from
  me_card          every number and email on the Contacts card macOS marks as the owner's

Each link says which signals made it (props.signals, and `why` in words) and cites the records they read (`cited`):
the mail the identity sent (from the sent folders, for an archive's), the mail that went to it, the card that is
yours; the newest of them, as many as a participant's link cites.

With no signal, no source that created `me` and no fact you stated about yourself, there is no owner node: nothing
says whose graph this is (an archive of several people's mailboxes, say), and the explorer has no "you" to open on.

Addresses that merely carry the user's name (calendar import feeds, notifications@github.com) are not the user; they
are marked as services (props.kind='service') and never linked, and so are one-way senders of bulk mail. Links and
service marks are recomputed each run, so a mark whose reason went away is cleared.
"""
import glob
import json
import os
import re
import sqlite3

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous.connectors.mac_contacts import SOURCES as CONTACT_DBS
from igneous.connectors.mac_contacts import norm_phone
from igneous.connectors.macos import read_only
from igneous.graph import identity
from igneous.graph.derived import added_sql
from igneous.graph.identity import OWNER_KEY, OWNER_NAME, self_id
from igneous.graph.organizations import PERSONAL_DOMAINS

EXTRACTOR = "self"
CHAT_DB = os.path.expanduser("~/Library/Messages/chat.db")

# Protocol facts, not user rules: these addresses are automated senders even when they wear a person's name.
SERVICE_DOMAINS = ("import.calendar.google.com", "group.calendar.google.com", "group.v.calendar.google.com",
                   "resource.calendar.google.com")
SERVICE_LOCAL = re.compile(r"^(no-?reply|notifications?|mailer-daemon|do-?not-?reply|bounces?)([+.-].*)?$"
                           r"|(^|[-_.])no-?reply([-_.+]|$)", re.I)  # comments-noreply@, drive-shares-dm-noreply@
# Senders that relay a real person's name for a product: "Sam Lee (Google Docs)", "Alex (via Google Chat)".
RELAY_NAME = re.compile(r"\((via |Google |from )[^)]*\)\s*$", re.I)
RELAY_DOMAINS = ("docs.google.com", "drive.google.com", "calendar-server.bounces.google.com")

# Each signal in words, as a link's `why` says it.
SIGNAL_WHY = {
    "google_account": "the Google account you signed in with",
    "gmail_sent": "the address your sent Gmail went out from",
    "archive_sent": "the address that sent your mail archive's sent folders",
    "archive_alias": "an address your sent folders went out from, under your name",
    "archive_received": "an address your mail went to, under your name",
    "imessage_handle": "a number or Apple ID your Messages went out from",
    "me_card": "on the contact card your Mac marks as yours",
}

BOT_LOGIN = re.compile(r"(\[bot\]|-bot|^bot-|^dependabot|^renovate|^github-actions)$|\[bot\]", re.I)

# A mail archive's sent folders, as the maildir connector names records (`<mailbox>/<folder>/.../<file>`, see
# connectors/email_maildir.py): Enron's sent, sent_items, _sent_mail and _sent; Maildir++'s .Sent; "Sent Messages".
SENT_FOLDER = r"^[._]?sent([ _-]?(items|mail|messages))?$"

# Lowercase words between the parts of a name: Ludwig van Beethoven, Maria de la Cruz.
NAME_PARTICLES = frozenset({"van", "von", "de", "del", "della", "der", "den", "da", "di", "du", "la", "le", "ter",
                            "bin", "ibn", "al", "el", "dos", "das", "do", "y"})
NAME_WORD = re.compile(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*\.?")  # letters, inner apostrophes and hyphens, an initial's dot


def is_service_address(addr: str) -> bool:
    if addr.lower().startswith("github:"):
        return bool(BOT_LOGIN.search(addr.split(":", 1)[1]))  # vercel[bot], dependabot: automation, not people
    if "@" not in addr:
        # SMS short codes (banks, verification codes, delivery alerts) are 5-6 digits: automated, never a person.
        return bool(re.fullmatch(r"\d{3,6}", addr.strip()))
    local, domain = addr.lower().rsplit("@", 1)
    if domain.endswith("users.noreply.github.com"):
        return bool(BOT_LOGIN.search(local))  # a real person's commit address, unless it's a bot's
    return domain.endswith(SERVICE_DOMAINS + RELAY_DOMAINS) or bool(SERVICE_LOCAL.search(local))


def is_relay_name(name: str | None) -> bool:
    """A display name a product put on someone else's behalf ("Sam Lee (Google Docs)")."""
    return bool(name and RELAY_NAME.search(name))


def looks_like_person_name(name: str | None) -> bool:
    """A display name shaped like a human's: two to four capitalized words of letters ("José García", "Mary Ann
    Smith", "Jean-Luc Picard", "Siobhan O'Brien", "Mary A. Smith"), with lowercase particles allowed between them
    ("Vincent van Gogh"). Not "Adam from Bolt", "ALERTS", "Netflix" or "Team 42"."""
    words = (name or "").split()
    if not words or words[0].lower() in NAME_PARTICLES or words[-1].lower() in NAME_PARTICLES:
        return False
    core = [w for w in words if w not in NAME_PARTICLES]
    if not 2 <= len(core) <= 4:
        return False
    for word in core:
        letters = re.sub(r"\W", "", word)
        if not NAME_WORD.fullmatch(word) or not word[0].isupper() or (len(letters) > 1 and letters.isupper()):
            return False
    return True


ARCHIVE_OWNER = text("""
WITH mail AS (
    SELECT split_part(external_id, '/', 1) AS mailbox, split_part(external_id, '/', 2) AS folder,
           lower(raw_meta->'from'->0->>'email') AS sender
    FROM source_items WHERE source = 'email'),
sent AS (SELECT mailbox, sender, count(*) AS n FROM mail WHERE folder ~* :sent_folder AND sender IS NOT NULL
         GROUP BY mailbox, sender),
owners AS (SELECT s.mailbox, s.sender FROM sent s
           WHERE 2 * s.n > (SELECT sum(t.n) FROM sent t WHERE t.mailbox = s.mailbox))
SELECT (SELECT count(DISTINCT mailbox) FROM mail) AS mailboxes, count(*) AS owned,
       array_agg(DISTINCT sender) AS senders
FROM owners
""")


def archive_owner(s: Session) -> str | None:
    """The address that owns the mail archive (source 'email'): in each mailbox, the address that sent most of what
    its sent folders hold (its owner, not an assistant who sometimes sent for them), when every mailbox has one and it
    is the same address. Several people's mailboxes have no owner."""
    row = s.execute(ARCHIVE_OWNER, {"sent_folder": SENT_FOLDER}).one()
    if not row.mailboxes or row.owned != row.mailboxes or len(row.senders or []) != 1:
        return None
    owner = row.senders[0]
    return None if is_service_address(owner) else owner


ARCHIVE_SENDERS = text("""
SELECT DISTINCT lower(raw_meta->'from'->0->>'email') AS address FROM source_items
WHERE source = 'email' AND split_part(external_id, '/', 2) ~* :sent_folder AND raw_meta->'from'->0->>'email' IS NOT NULL
""")
# The mail the archive's owner received: what its other folders hold from anyone but `:mine` (the owner's addresses
# known so far). Per recipient address, counting each once per message: the messages it alone was addressed to
# (never a sender's to its own address, which is how bulk mail is copied to everyone blind) and the messages that
# reached none of `:mine`.
ARCHIVE_RECIPIENTS = text("""
WITH mail AS MATERIALIZED (
    SELECT lower(si.raw_meta->'from'->0->>'email') AS sender,
           ARRAY(SELECT DISTINCT lower(a->>'email')
                 FROM jsonb_array_elements(COALESCE(si.raw_meta->'to', '[]') || COALESCE(si.raw_meta->'cc', '[]')
                                           || COALESCE(si.raw_meta->'bcc', '[]')) a
                 WHERE a->>'email' IS NOT NULL) AS rcpt
    FROM source_items si
    WHERE si.source = 'email' AND split_part(si.external_id, '/', 2) !~* :sent_folder)
SELECT r.address,
       count(*) FILTER (WHERE cardinality(m.rcpt) = 1 AND m.sender IS DISTINCT FROM r.address) AS alone,
       count(*) FILTER (WHERE NOT m.rcpt && CAST(:mine AS text[])) AS unclaimed
FROM mail m CROSS JOIN LATERAL unnest(m.rcpt) AS r(address)
WHERE COALESCE(m.sender, '') <> ALL(CAST(:mine AS text[])) AND r.address <> ALL(CAST(:mine AS text[]))
GROUP BY r.address
""")


def _letters(value: str) -> str:
    return re.sub(r"[\W_]", "", value.split("@")[0]).lower()


def _local_name(name: str, key: str) -> bool:
    """Nothing names the address but its local part: 'Pallen' for pallen@, as the spine names an address no header
    names."""
    return _letters(name) == _letters(key)


def _spells(key: str, name: tuple[str, str]) -> bool:
    """The address's local part is the first initial or first name and the surname of `name` and nothing else:
    pallen@, phillipallen@ or p.allen@ for Phillip Allen, never pallen70@."""
    first, last = name
    return re.sub(r"[._-]", "", key.split("@")[0]) in (first[:1] + last, first + last)


def _at_your_domain(key: str, yours: set[str]) -> bool:
    """The address is at the domain of one of your addresses (`yours`), where it names one mailbox, and that is no
    personal mail domain. A subdomain is another mail system, where the same local part can be someone else's: Enron
    filed mail for Jennifer Arnold at jarnold@ees.enron.com in John Arnold's mailbox."""
    domain = key.split("@")[1]
    return domain in yours and domain not in PERSONAL_DOMAINS


def archive_aliases(s: Session, owner: str) -> list[tuple[str, str]]:
    """The archive owner's other addresses, as (signal, key) pairs: archive_alias, then archive_received (the module
    says when each holds). Empty while the owner's address has no first name and surname to match."""
    from igneous.graph.resolve import own_name, same_name, split_name  # resolve reads this module at import

    def people(keys) -> dict[str, tuple[str, tuple[str, str]]]:
        """{key: (its own name, (first, last))} for the people keyed by `keys`, never an automated sender or a product
        relaying someone else's name."""
        out = {}
        for r in s.execute(text("SELECT key, name, props FROM nodes WHERE type = 'Person' AND key = ANY(:k)"),
                           {"k": sorted(set(keys))}):
            name = own_name(r.name, r.props)
            if not is_service_address(r.key) and not is_relay_name(name):
                out[r.key] = (name, split_name(name, r.key))
        return out

    you = people([owner]).get(owner, ("", ("", "")))[1]
    if not all(you):
        return []
    senders = [a for (a,) in s.execute(ARCHIVE_SENDERS, {"sent_folder": SENT_FOLDER}) if a != owner]
    found = [("archive_alias", key) for key, (_name, theirs) in sorted(people(senders).items())
             if same_name(you, theirs)]
    mine = [owner, *(key for _signal, key in found)]
    domains = {key.split("@")[1] for key in mine}
    received = {r.address: r for r in s.execute(ARCHIVE_RECIPIENTS, {"sent_folder": SENT_FOLDER, "mine": mine})}
    for key, (name, theirs) in sorted(people(received).items()):
        r = received[key]
        by_name = theirs == you and len(you[0]) > 1 and r.unclaimed
        by_address = r.alone and _local_name(name, key) and _spells(key, you) and _at_your_domain(key, domains)
        if by_name or by_address:
            found.append(("archive_received", key))
    return found


def _signals(s: Session) -> list[tuple[str, str]]:
    """(signal, identity key) pairs. Keys match how spine keys Person nodes."""
    out: list[tuple[str, str]] = [("google_account", acct.lower()) for (acct,) in s.execute(text(
        "SELECT account FROM oauth_tokens WHERE provider = 'google'"))]
    for (addr,) in s.execute(text("""
        SELECT DISTINCT lower(raw_meta->'from'->0->>'email') FROM source_items
        WHERE source = 'gmail' AND raw_meta->'labels' @> '["SENT"]'
    """)):
        if addr:
            out.append(("gmail_sent", addr))
    if owner := archive_owner(s):
        out += [("archive_sent", owner), *archive_aliases(s, owner)]
    # The Mac's own records of you, when this process may read them; without them (no Full Disk Access, no such
    # database, or one this version can't read) the other signals still work.
    if os.path.exists(CHAT_DB):
        try:
            with read_only(CHAT_DB) as db:
                for (h,) in db.execute("""
                    SELECT DISTINCT destination_caller_id FROM message
                    WHERE is_from_me = 1 AND destination_caller_id IS NOT NULL
                """):
                    key = h.lower() if "@" in h else norm_phone(h)
                    if key:
                        out.append(("imessage_handle", key))
        except (OSError, sqlite3.Error):
            pass
    for path in glob.glob(CONTACT_DBS):
        try:
            with read_only(path) as db:
                me = [r[0] for r in db.execute(
                    "SELECT Z_PK FROM ZABCDRECORD WHERE ZCONTAINERWHERECONTACTISME IS NOT NULL")]
                for pk in me:
                    for (num,) in db.execute("SELECT ZFULLNUMBER FROM ZABCDPHONENUMBER WHERE ZOWNER = ?", (pk,)):
                        if (n := norm_phone(num)):
                            out.append(("me_card", n))
                    for (em,) in db.execute("SELECT ZADDRESS FROM ZABCDEMAILADDRESS WHERE ZOWNER = ?", (pk,)):
                        if em:
                            out.append(("me_card", em.strip().lower()))
        except (OSError, sqlite3.Error):
            continue
    return out


# A person is a human you correspond with, not an organization that emails you. A sender is a service when the
# contact is one-way (you never wrote to them, they aren't in your contacts, you share no group chat) and what
# they send is mostly notifications or marketing (item_class): airlines, banks, newsletters, "Adam from Bolt".
# Identities count as one person by trusted links only (`known`: node -> cluster), never by the last run's scoring.
ONE_WAY_SENDERS = text("""
WITH known AS (SELECT * FROM unnest(CAST(:nodes AS bigint[]), CAST(:roots AS bigint[])) AS k(node, root)),
me AS (SELECT unnest(CAST(:mine AS bigint[])) AS id
       UNION SELECT k.node FROM known k JOIN known m ON m.root = k.root WHERE m.node = ANY(CAST(:mine AS bigint[]))),
wrote AS (SELECT DISTINCT r.dst AS p FROM edges s JOIN edges r ON r.src = s.dst AND r.type = 'RECEIVED'
          WHERE s.type = 'SENT' AND s.src IN (SELECT id FROM me)),
i_wrote AS (SELECT DISTINCT COALESCE(k.root, wrote.p) AS p FROM wrote LEFT JOIN known k ON k.node = wrote.p),
-- Domains you write to people at (your school, your employers): someone there who emails you is a colleague
-- even if you never wrote to them personally, not a service.
my_domains AS (SELECT DISTINCT split_part(n.key, '@', 2) AS d FROM wrote JOIN nodes n ON n.id = wrote.p
               WHERE n.key LIKE '%@%' AND split_part(n.key, '@', 2) <> ALL(:personal)),
sent AS (SELECT e.src AS p, count(*) AS n,
                count(*) FILTER (WHERE si.item_class IN ('notification', 'marketing')) AS bulk
         FROM edges e JOIN nodes m ON m.id = e.dst JOIN source_items si ON si.id = m.source_item_id
         WHERE e.type = 'SENT' GROUP BY e.src)
SELECT p.id, p.name, sent.n, sent.bulk
FROM sent JOIN nodes p ON p.id = sent.p LEFT JOIN known k ON k.node = p.id
WHERE p.type = 'Person' AND p.key LIKE '%@%' AND sent.bulk >= 0.5 * sent.n
  AND NOT COALESCE((p.props->>'self')::bool, false)
  AND p.props->>'named_by' IS DISTINCT FROM 'contacts'
  AND COALESCE(k.root, p.id) NOT IN (SELECT p FROM i_wrote)
  AND split_part(p.key, '@', 2) NOT IN (SELECT d FROM my_domains)
""")


def one_way_senders(s: Session, mine: list[int]) -> set[int]:
    """People you (any of `mine`, your identities, and those trusted links join to them) never wrote to, at any of
    their trusted identities, outside your domains and your contacts, who send you mostly bulk mail: all of it bulk at
    80%, or at 50% when their name isn't even shaped like a person's."""
    known = identity.known(s)
    return {r.id for r in s.execute(ONE_WAY_SENDERS, {"mine": mine, "personal": sorted(PERSONAL_DOMAINS),
                                                      "nodes": list(known), "roots": list(known.values())})
            if r.bulk >= 0.8 * r.n or not looks_like_person_name(r.name)}


# What each signal read, as the records a link of yours cites: (kind, the edge from the identity to the message it
# is about, or None for the records the identity is built from, and which of those records count). A message is
# built from every copy of it (an email filed in two folders): the copy the signal read is the one cited.
_SENT_FOLDER = "split_part(si.external_id, '/', 2) ~* :sent_folder"
SIGNAL_RECORDS = {
    "google_account": ("sent", "SENT", "si.source = 'gmail'"),
    "gmail_sent": ("sent", "SENT", "si.source = 'gmail' AND si.raw_meta->'labels' @> '[\"SENT\"]'"),
    "archive_sent": ("sent", "SENT", f"si.source = 'email' AND {_SENT_FOLDER}"),
    "archive_alias": ("sent", "SENT", f"si.source = 'email' AND {_SENT_FOLDER}"),
    "archive_received": ("received", "RECEIVED", f"si.source = 'email' AND NOT {_SENT_FOLDER}"),
    "imessage_handle": ("sent", "SENT", "si.source = 'imessage'"),
    "me_card": ("card", None, "si.source = ANY(CAST(:contacts AS text[]))"),
}


def _records(kind: str, edge: str | None, where: str) -> str:
    """SQL: the newest :n records (`kind` each) of the identity :node that `edge` and `where` say a signal read."""
    if edge is None:
        source = "SELECT y.source_item_id AS sid FROM spine_node_support y WHERE y.node_id = :node"
    else:
        mine, message = ("e.src", "e.dst") if edge == "SENT" else ("e.dst", "e.src")
        source = f"""SELECT y.source_item_id AS sid FROM edges e
                     JOIN spine_node_support y ON y.node_id = {message} AND y.represents
                     WHERE {mine} = :node AND e.type = '{edge}'"""
    return f"""SELECT si.id, '{kind}' AS kind FROM ({source}) r JOIN source_items si ON si.id = r.sid
               WHERE {where} ORDER BY si.occurred_at DESC NULLS LAST, si.id DESC LIMIT :n"""


def cited(s: Session, found: dict[int, list[str]]) -> dict[int, list[tuple[int, str]]]:
    """{identity: the records a link of yours to it cites, as (record, kind)}: the newest of what its signals read
    (SIGNAL_RECORDS: the mail it sent, from your sent folders for an archive's; the mail it got; the card that is
    yours), as many as a participant's link cites (graph/threads.py PARTICIPANT_RECORDS); for one whose signals read
    no record (the account you signed in with, before any of its mail is here), the newest records it is in."""
    from igneous import source_catalog
    from igneous.graph.threads import PARTICIPANT_RECORDS

    params = {"n": PARTICIPANT_RECORDS, "sent_folder": SENT_FOLDER, "contacts": sorted(source_catalog.CONTACTS)}
    out: dict[int, list[tuple[int, str]]] = {}
    for node, signals in sorted(found.items()):
        read: dict[int, str] = {}
        for signal in dict.fromkeys(signals):
            for sid, kind in s.execute(text(_records(*SIGNAL_RECORDS[signal])), {**params, "node": node}):
                read.setdefault(sid, kind)
        if not read:
            read = {sid: kind for sid, kind in s.execute(text(_records("record", None, "true")),
                                                          {**params, "node": node})}
        when = dict(s.execute(text("SELECT id, occurred_at FROM source_items WHERE id = ANY(:i)"),
                              {"i": sorted(read)}).all()) if read else {}
        newest = sorted(read, key=lambda sid: (when.get(sid) is not None, when.get(sid), sid), reverse=True)
        out[node] = [(sid, read[sid]) for sid in newest[:PARTICIPANT_RECORDS]]
    return out


def run(s: Session) -> dict:
    """Recompute the owner's links and every service mark. A derived stage: it leaves the commit to the caller."""
    services: dict[int, str] = {}
    # Automated senders first, so a feed named "Sam Lee Calendar" can't become the user.
    for nid, key, name in s.execute(text("SELECT id, key, name FROM nodes WHERE type = 'Person' AND key <> :me"),
                                    {"me": OWNER_KEY}):
        if is_service_address(key):
            services[nid] = "automated address"
        elif is_relay_name(name):
            services[nid] = "relays another person's name"
    found = {}
    for signal, key in _signals(s):
        if key == OWNER_KEY or ("@" in key and is_service_address(key)):
            continue
        node = s.execute(text("SELECT id FROM nodes WHERE type = 'Person' AND key = :k"), {"k": key}).scalar()
        if node is not None:  # an identity that never appears in the data has nothing to merge
            found.setdefault(node, []).append(signal)

    s.execute(text("DELETE FROM edges WHERE type = 'SAME_AS' AND extractor = :ex"), {"ex": EXTRACTOR})
    me = self_id(s)
    built = me is not None and s.execute(text(f"""
        SELECT EXISTS (SELECT 1 FROM spine_node_support WHERE node_id = :me)
            OR EXISTS (SELECT 1 FROM edges WHERE (src = :me OR dst = :me) AND {added_sql('extractor')})
    """), {"me": me}).scalar()
    if found or built:
        me = s.execute(text("""
            INSERT INTO nodes (type, key, name, props) VALUES ('Person', :me, :name, '{"self": true}')
            ON CONFLICT (type, key) DO UPDATE SET props = nodes.props || '{"self": true}' RETURNING id
        """), {"me": OWNER_KEY, "name": OWNER_NAME}).scalar_one()
        records = cited(s, found)
        for node, signals in found.items():
            a, b = sorted((me, node))
            link = s.execute(text("""
                INSERT INTO edges (src, dst, type, extractor, confidence, props)
                VALUES (:a, :b, 'SAME_AS', :ex, 1.0, CAST(:p AS jsonb)) RETURNING id
            """), {"a": a, "b": b, "ex": EXTRACTOR, "p": json.dumps({
                "signals": signals, "why": "; ".join(dict.fromkeys(SIGNAL_WHY[x] for x in signals))})}).scalar_one()
            if records.get(node):
                s.execute(text("""
                    INSERT INTO edge_evidence (edge_id, source_item_id, kind, detail)
                    VALUES (:e, :r, :k, CAST(:d AS jsonb))
                """), [{"e": link, "r": sid, "k": kind, "d": json.dumps({"side": "src" if node == a else "dst"})}
                       for sid, kind in records[node]])
    elif me is not None:
        s.execute(text("DELETE FROM nodes WHERE id = :me"), {"me": me})  # nothing says whose graph this is any more
        me = None

    mine = [me, *found] if me is not None else []  # the links made now count before resolve folds them in
    services.update({nid: "one-way bulk sender" for nid in one_way_senders(s, mine) if nid not in services})
    ids, reasons = sorted(services), [services[i] for i in sorted(services)]
    s.execute(text("""
        UPDATE nodes n SET props = n.props || jsonb_build_object('kind', 'service', 'service_reason', x.why)
        FROM unnest(CAST(:ids AS bigint[]), CAST(:why AS text[])) AS x(id, why)
        WHERE n.id = x.id AND (n.props->>'kind' IS DISTINCT FROM 'service' OR n.props->>'service_reason' IS DISTINCT FROM x.why)
    """), {"ids": ids, "why": reasons})
    cleared = s.execute(text("""
        UPDATE nodes SET props = props - 'kind' - 'service_reason'
        WHERE type = 'Person' AND props->>'kind' = 'service' AND id <> ALL(CAST(:ids AS bigint[]))
    """), {"ids": ids}).rowcount
    return {"owner": me, "self_links": len(found), "signals": sum(len(v) for v in found.values()),
            "services": len(services), "services_cleared": cleared}
