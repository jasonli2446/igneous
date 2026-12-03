"""The Sources registry: every connector and export format in plain language, and how to build each connector.

The Sources page (web/src/app/settings) shows `describe()`. `igneous sync`, POST /sources/{id}/sync and the
scheduled sync all run `sync()`, which builds a source's connectors with its entry's `build`, so the three can't
construct a source differently. Adding a connector or import format? Add an entry to SOURCES and update the page
(CLAUDE.md, "Setup lives in the UI"). `model_use()` says whether a hosted model may read each source: the rule every
model call follows (igneous/llm.py).

This module stays light (the CLI imports it to list the sources): Google, the model client and the job runner load
inside the functions that use them.
"""
import glob
import os
import sqlite3
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from igneous import source_catalog
from igneous.config import settings
from igneous.connectors import ai_chats, apple_notes, imessage, mac_contacts, macos
from igneous.connectors.base import Connector, first_day_elsewhere
from igneous.connectors.ical import EXPORT, FEED
from igneous.parsers import MAX_DOCUMENT_BYTES
from igneous.persona.formats import MAILBOX as PERSONA_MAILBOX

Progress = Callable[..., None]  # progress(dict, force=False), as jobs.Progress

# The Enron demo: the mailbox `make demo`, `igneous sync email` and the Sources page's Sync now read by default.
DEMO_MAILBOXES = ("allen-p",)
# How far back a source's first sync reads when it isn't told: about a quarter of Messages, Gmail and Calendar.
FIRST_SYNC_DAYS = {"imessage": 90, "gmail": 90, "gcal": 365}

FDA_STEPS = [
    "Open System Settings, then Privacy & Security, then Full Disk Access.",
    "Turn it on for the app that runs the Igneous API (usually Terminal, iTerm, or your editor).",
    "Quit and reopen that app, restart the API, then press Check again here.",
]
GOOGLE_STEPS = [
    "One-time: create a Google OAuth client of type Desktop app and save its JSON as data/google/client_secret.json "
    "(the README's Google section walks through it). This page says when it finds the file.",
    "Press Connect a Google account and pick the account in the Google window. Igneous only asks for read-only access.",
    "Come back here. The account appears below; add more accounts the same way, and disconnect one to stop syncing it "
    "(what it synced stays).",
]
MAC_ONLY = "macOS only."


@dataclass(frozen=True)
class SyncOptions:
    """What a sync can be asked for beyond its defaults. Each source accepts only the options its entry lists."""
    path: Path | None = None             # fs: one folder; imessage, notes: another database; email: another maildir
    mailboxes: tuple[str, ...] = ()      # email: these mailboxes instead of the demo one
    since_days: int | None = None        # first sync only: how far back (gmail, gcal, imessage)
    all_mail: bool | None = None         # gmail: include Promotions/Social/Forums; None keeps the account's choice


class SetupNeeded(RuntimeError):
    """A source can't sync until something is set up; the message says what."""


class SyncFailed(RuntimeError):
    """Some accounts of a source failed. `result` holds the stats of the accounts that synced."""

    def __init__(self, message: str, result: dict):
        super().__init__(message)
        self.result = result


# ---- building connectors ----
# A builder lists a source's accounts, each with a function that makes its connector when its turn comes: making one
# can fail (an expired Google token) without stopping the others.

Builder = Callable[[Session, str | None, SyncOptions], list[tuple[str, Callable[[], Connector]]]]


def _google(make: Callable[..., Connector]) -> Builder:
    """One connector per connected Google account (or the one asked for), with fresh credentials."""
    def build(s: Session, account: str | None, opts: SyncOptions) -> list[tuple[str, Callable[[], Connector]]]:
        from igneous.connectors import google_auth, secrets

        names = [account] if account else secrets.accounts(s, "google")
        if not names:
            raise SetupNeeded("No Google account connected yet: press Connect a Google account on the Sources page "
                              "or run `igneous connect google`.")

        def connector(name: str) -> Connector:
            name, creds = google_auth.load(s, name)
            return make(creds, name, opts)
        return [(name, lambda name=name: connector(name)) for name in names]
    return build


def _gmail(creds, account: str, opts: SyncOptions) -> Connector:
    from igneous.connectors.gmail import GmailConnector
    return GmailConnector(creds, account, since_days=opts.since_days or FIRST_SYNC_DAYS["gmail"],
                          all_mail=opts.all_mail)


def _gcal(creds, account: str, opts: SyncOptions) -> Connector:
    from igneous.connectors.gcal import CalendarConnector
    return CalendarConnector(creds, account, since_days=opts.since_days or FIRST_SYNC_DAYS["gcal"])


def _gcontacts(creds, account: str, opts: SyncOptions) -> Connector:
    from igneous.connectors.gcal import ContactsConnector
    return ContactsConnector(creds, account)


def _drive(creds, account: str, opts: SyncOptions) -> Connector:
    from igneous.connectors.drive import DriveConnector
    return DriveConnector(creds, account)


def _github(s: Session, account: str | None, opts: SyncOptions) -> list[tuple[str, Callable[[], Connector]]]:
    from igneous.connectors import secrets
    from igneous.connectors.github import GithubConnector

    names = [account] if account else secrets.accounts(s, "github")
    if not names:
        raise SetupNeeded("No GitHub token saved yet: paste one on the Sources page or run `igneous connect github`.")

    def connector(name: str) -> Connector:
        name, token = secrets.load(s, "github", name)
        return GithubConnector(token, name)
    return [(name, lambda name=name: connector(name)) for name in names]


def _calendar_feed(s: Session, account: str | None, opts: SyncOptions) -> list[tuple[str, Callable[[], Connector]]]:
    from igneous.connectors import calendar_feed, secrets

    names = [account] if account else secrets.accounts(s, calendar_feed.PROVIDER)
    if not names:
        raise SetupNeeded("No calendar feed saved yet: paste its link on the Sources page or run "
                          "`igneous connect calendar-feed`.")

    def connector(name: str) -> Connector:
        name, url = secrets.load(s, calendar_feed.PROVIDER, name)
        return calendar_feed.CalendarFeedConnector(url, name)
    return [(name, lambda name=name: connector(name)) for name in names]


def _local(make: Callable[[SyncOptions], Connector]) -> Builder:
    """A source on this computer: one connector, under the account "default"."""
    def build(s: Session, account: str | None, opts: SyncOptions) -> list[tuple[str, Callable[[], Connector]]]:
        return [("default", lambda: make(opts))]
    return build


def _imessage(s: Session, account: str | None, opts: SyncOptions) -> list[tuple[str, Callable[[], Connector]]]:
    """Messages on this Mac, under the account "default". Its days stored in another zone than yours are read again
    into your zone's when that changed (connectors/base.py first_day_elsewhere)."""
    return [("default", lambda: imessage.MessagesConnector(
        opts.path or imessage.DEFAULT_DB, since_days=opts.since_days or FIRST_SYNC_DAYS["imessage"],
        first_day_elsewhere=first_day_elsewhere(s, "imessage")))]


def _fs(opts: SyncOptions) -> Connector:
    from igneous.connectors.filesystem import FilesystemConnector

    configured = fs_roots()
    roots = [opts.path] if opts.path else configured
    if not roots:
        raise SetupNeeded("No folders to read: set IGNEOUS_FILESYSTEM_ROOTS, or pass --path.")
    return FilesystemConnector(roots, anchors=configured)


def _email(opts: SyncOptions) -> Connector:
    from igneous.connectors.email_maildir import MaildirConnector
    return MaildirConnector(opts.path or Path(settings.data_dir) / "maildir", list(opts.mailboxes or DEMO_MAILBOXES))


def _persona(s: Session, account: str | None, opts: SyncOptions) -> list[tuple[str, Callable[[], Connector]]]:
    """The synthetic persona's exports, each read by its own format's connector (persona/load.py), into a database
    that holds nothing else."""
    from igneous.persona import MANIFEST, load

    folder = opts.path or load.root()
    if not (folder / MANIFEST).is_file():
        raise SetupNeeded(f"No persona at {folder}: run make persona (or igneous persona generate {folder}).")
    if problem := load.mixing(s):
        raise SetupNeeded(problem)
    return load.connectors(s, folder)


# kind: google | local | remote | import. cli: the equivalent command, shown in muted text. build: how `sync()`
# makes the source's connectors; options: the SyncOptions fields it accepts.
SOURCES: list[dict] = [
    {"id": "gmail", "kind": "google", "name": "Gmail", "group": "Connected accounts",
     "reads": "Your email: senders, recipients, subjects, bodies, and threads, from the last "
              f"{FIRST_SYNC_DAYS['gmail']} days on. Spam, drafts, Promotions, Social and Forums are skipped "
              "(igneous sync gmail --all-mail keeps Promotions, Social and Forums for that account).",
     "steps": GOOGLE_STEPS, "cli": "igneous connect google && igneous sync gmail",
     "build": _google(_gmail), "options": {"since_days", "all_mail"}},
    {"id": "gcal", "kind": "google", "name": "Google Calendar", "group": "Connected accounts",
     "reads": f"Your events from the last {FIRST_SYNC_DAYS['gcal']} days on, in every calendar on your list: titles, "
              "times, attendees, and places. Events a Google Takeout import already stored are updated, not added "
              "again, and those its first sync doesn't find are removed.",
     "steps": GOOGLE_STEPS, "cli": "igneous sync gcal", "build": _google(_gcal), "options": {"since_days"}},
    {"id": "gcontacts", "kind": "google", "name": "Google Contacts", "group": "Connected accounts",
     "reads": "Names, emails, phone numbers, and organizations on your contact cards. Helps merge duplicate people.",
     "steps": GOOGLE_STEPS, "cli": "igneous sync gcontacts", "build": _google(_gcontacts), "options": set()},
    {"id": "drive", "kind": "google", "name": "Google Drive", "group": "Connected accounts",
     "reads": "The text of your Docs, Sheets (every sheet), Slides, PDFs, and other readable files up to "
              f"{MAX_DOCUMENT_BYTES // 2**20} MB, and who owns, edits or shared each one with you (the people on a "
              "project's shared files took part in it). Anything else is never downloaded.",
     "steps": GOOGLE_STEPS, "cli": "igneous sync drive", "build": _google(_drive), "options": set()},
    {"id": "github", "kind": "remote", "name": "GitHub", "group": "Connected accounts",
     "reads": "The repositories you own or collaborate on that the token can read: their README files, issues, pull "
              "requests, comments, and daily commit activity (read-only).",
     "steps": ["On github.com open Settings, Developer settings, Fine-grained tokens, and generate a token.",
               "Give it read-only access (Contents, Issues, Pull requests: Read) to the repositories you want.",
               "Paste it below. It is stored encrypted on this computer and never shown again. When it expires, "
               "paste a new one the same way: a token for the same account replaces the old one."],
     "cli": "igneous connect github && igneous sync github", "build": _github, "options": set(),
     "provider": "github", "connect": "Save a read-only GitHub token to connect."},
    {"id": "calendar_feed", "kind": "remote", "name": "Calendar feeds", "group": "Connected accounts",
     "reads": "Every event on a calendar you subscribe to by its link: Canvas's Calendar Feed (your assignments, "
              "their due dates and your courses' events, with no API token), a school timetable, or a calendar you "
              "publish from Outlook or Apple Calendar. Titles, times, descriptions, places and each event's own link, "
              "a year ahead (read-only).",
     "steps": ["In Canvas open Calendar, choose Calendar Feed (bottom right) and copy the link. Any calendar's iCal "
               "(.ics) or webcal:// link works the same way.",
               "Paste it below with a name for it, such as Canvas. The link is stored encrypted on this computer and "
               "never shown again: anyone who has it can read the calendar. Saving a link under the same name "
               "replaces it.",
               "Sync now reads it, and every sync reads it again. A course code in an event's title (\"Homework 3 "
               "[CSDS 395]\") puts the event under its class once you Rebuild."],
     "cli": "igneous connect calendar-feed Canvas && igneous sync calendar_feed", "build": _calendar_feed,
     "options": set(), "provider": "calendar_feed", "connect": "Paste a calendar's feed link to connect."},
    {"id": "chatgpt", "kind": "import", "name": "ChatGPT export", "group": "Exports you upload",
     "reads": "Your ChatGPT conversation history from OpenAI's data export: your messages and ChatGPT's written "
              "replies (images, code runs and tool output are skipped), one entry per conversation per day (the day "
              "in your time zone).",
     "steps": ["Request the export in ChatGPT settings (Data controls, Export data).",
               "Upload the .zip you receive by email in the box below, or give its path."],
     "cli": "igneous import ai-export ~/Downloads/chatgpt-export.zip"},
    {"id": "claude_ai", "kind": "import", "name": "Claude.ai export", "group": "Exports you upload",
     "reads": "Your claude.ai conversation history from Anthropic's data export: your messages and Claude's written "
              "replies, one entry per conversation per day (the day in your time zone).",
     "steps": ["Request the export in claude.ai settings (Privacy, Export data).",
               "Upload the .zip you receive by email in the box below, or give its path."],
     "cli": "igneous import ai-export ~/Downloads/claude-export.zip"},
    {"id": "linkedin", "kind": "import", "name": "LinkedIn", "group": "Exports you upload",
     "reads": "Your LinkedIn profile (positions, education, projects, skills) and your connections with their company, "
              "position and connection date. Positions and education become your employers and schools; connections "
              "become named people linked to their companies. Login data is never read.",
     "steps": ["On linkedin.com click Me, then Settings & Privacy, then Data privacy, then Get a copy of your data.",
               "For the fast option choose Want something in particular? and tick Connections only (usually minutes). "
               "For positions, education, projects and skills choose Download larger data archive "
               "(it can take up to 24 hours).",
               "Click Request archive and confirm your password. LinkedIn emails you a download link.",
               "Download the .zip. In the box below upload it, or give its path or an extracted folder."],
     "cli": "igneous import linkedin ~/Downloads/Basic_LinkedInDataExport.zip"},
    {"id": "takeout", "kind": "import", "name": "Google Takeout", "group": "Exports you upload",
     "reads": "Your Google My Activity (Search, YouTube, Maps, Gemini and the rest), Chrome history and bookmarks, "
              "Maps places and visits, Google Chat (each space by its name, each direct message by who is in it), "
              "Tasks, Meet call history, Calendar (every event, and each occurrence of a repeating one up to the "
              "export) and Contacts. Activity, Chrome history, visits and chats are kept one entry per day (the day in "
              "your time zone). Gemini chats are part of My Activity (a Gemini-only export works too). Calendar "
              "events are stored as Google Calendar's and contacts as a contacts export's cards, so connecting Google "
              "Calendar later doesn't add the events again. Importing a newer export replaces the calendars an older "
              "one stored; a calendar Google Calendar syncs keeps the sync's events.",
     "steps": ["Go to takeout.google.com and click Deselect all.",
               "Tick My Activity, Chrome, Maps (your places), Calendar, Contacts, Google Chat, Tasks and Google Meet. "
               "If you see Location History (Timeline), tick it too.",
               "On My Activity click Multiple formats and change Activity records from HTML to JSON. HTML is not read.",
               "Click Next step, keep one-time export and .zip, then Create export. It usually takes hours and may "
               "arrive as several zips.",
               "Download every zip. In the box below choose Scan Downloads for takeout-*.zip, give a path, or upload them."],
     "cli": "igneous import takeout ~/Downloads/takeout-*.zip"},
    {"id": "vcard", "kind": "import", "name": "Contacts export (vCard)", "group": "Exports you upload",
     "reads": "The contact cards in a .vcf export from Google Contacts, Apple Contacts or iCloud: names, phone numbers, "
              "email addresses, organizations and postal addresses. Each number and address on a card becomes the "
              "person the card names, so a number in Messages and the same person's email are one person, and a "
              "card with only a name and a number joins the mail of that name. Importing a newer export updates the "
              "cards (a renamed contact too) and removes none. Syncing Google Contacts or Contacts later adds no one "
              "twice. The cards Google Takeout's Contacts holds are the same cards, and count here.",
     "steps": ["Google Contacts: open contacts.google.com, select the contacts to export (none selected exports them "
               "all), then click Export, choose vCard (for iOS Contacts), and Export.",
               "Apple: in Contacts on a Mac select All Contacts, then File, Export, Export vCard. On icloud.com open "
               "Contacts, select them, then Export vCard from the menu.",
               "In the box below upload the .vcf file, or give its path. A Google Takeout export with Contacts ticked "
               "works too: import it under Google Takeout."],
     "cli": "igneous import vcard ~/Downloads/contacts.vcf"},
    {"id": "imessage", "kind": "local", "name": "Messages", "group": "On this computer",
     "reads": "iMessage and SMS conversations on this Mac, grouped into one entry per conversation per day (the "
              "day in your time zone). " + MAC_ONLY,
     "steps": ["Messages must be signed in on this Mac so the history is on disk.", *FDA_STEPS,
               f"Press Sync now. The first sync reads the last {FIRST_SYNC_DAYS['imessage']} days; later ones read "
               "what is new, including older messages that arrive late from your other devices."],
     "cli": "igneous sync imessage",
     "build": _imessage, "options": {"path", "since_days"}},
    {"id": "maccontacts", "kind": "local", "name": "Contacts", "group": "On this computer",
     "reads": "Contacts.app cards (where iPhone contacts sync): names, phone numbers, and emails. "
              "Lets Messages show names instead of numbers. " + MAC_ONLY,
     "steps": [*FDA_STEPS, "Press Sync now. A card you delete in Contacts goes at the next sync."],
     "cli": "igneous sync maccontacts",
     "build": _local(lambda o: mac_contacts.MacContactsConnector()), "options": set()},
    {"id": "ai_chats", "kind": "local", "name": "Claude Code and Codex chats", "group": "On this computer",
     "reads": "Your prompts and the assistant's written replies from coding sessions on this computer, one entry "
              "per session per day (the day in your time zone). Tool output and file contents are skipped, and "
              "secrets are redacted.",
     "steps": ["Nothing to set up: it reads ~/.claude/projects and ~/.codex/sessions if you use those tools.",
               "Press Sync now."],
     "cli": "igneous sync ai_chats", "build": _local(lambda o: ai_chats.AIChatConnector()), "options": set()},
    {"id": "fs", "kind": "local", "name": "Local files", "group": "On this computer",
     "reads": "Name, folder and size of every file in the folders you choose, the text of documents (PDF, .docx, "
              f".xlsx, .pptx, text and code, up to {MAX_DOCUMENT_BYTES // 2**20} MB), and each git checkout with its "
              "own folder. Folders appear by name. Key "
              "and .env files are never read, and credentials in text are redacted. Search indexes the text on this "
              "computer; a hosted model reads it only if you opt it in (below).",
     "steps": ["Set IGNEOUS_FILESYSTEM_ROOTS to a comma-separated list of folders (in api/.env or the API's "
               "environment), then restart the API. With no setting, existing Documents, Desktop, Downloads, and "
               "iCloud Drive folders are used.",
               "On macOS, let the app that runs the API read those folders: System Settings, Privacy & Security, "
               "Files and Folders (or Full Disk Access), then turn on its Documents, Desktop and Downloads "
               "folders. Restart that app and the API. A folder it can't read is skipped and keeps what an earlier "
               "sync stored.",
               "Press Sync now. Each sync notices added, changed and deleted files in those folders without "
               "reopening unchanged ones. Press Rebuild to update the graph after syncing."],
     "cli": "igneous sync fs (or --path FOLDER for one folder, leaving the others as they are)",
     "build": _local(_fs), "options": {"path"}},
    {"id": "notes", "kind": "local", "name": "Apple Notes", "group": "On this computer",
     "reads": "Unlocked Notes.app titles and bodies from the local database, with credentials redacted. Search "
              "indexes them on this computer; a hosted model reads them only if you opt them in (below). " + MAC_ONLY,
     "steps": [*FDA_STEPS, "Press Sync now. Locked notes are skipped."], "cli": "igneous sync notes",
     "build": _local(lambda o: apple_notes.AppleNotesConnector(o.path or apple_notes.DEFAULT_DB)),
     "options": {"path"}},
    {"id": "email", "kind": "local", "name": "Enron demo mailbox", "group": "Demo",
     "reads": f"The public Enron email corpus: the {', '.join(DEMO_MAILBOXES)} mailbox (about 3,000 emails). For "
              "demos and evaluation only; never mix it with your own data.",
     "steps": ["Run make enron once to download the mailboxes into data/maildir.",
               f"Press Sync now to read {', '.join(DEMO_MAILBOXES)}. Other mailboxes are read from the command line "
               "(igneous sync email --mailbox lay-k)."],
     "cli": "igneous sync email", "build": _local(_email), "options": {"path", "mailboxes"}},
    {"id": "persona", "kind": "local", "name": "Synthetic persona", "group": "Demo",
     "reads": "Two invented years of Mira Castellanos, a computer science student at the fictional Lakeshore "
              "University: her mailbox, Google Takeout (chat, tasks, Meet, Maps, My Activity, Chrome, Calendar), "
              "LinkedIn, ChatGPT and contacts (vCard) exports, and a documents folder with her resumes, notes and a "
              "git checkout. Generated on this computer from a seed, so every source and the trips, classes, job and "
              "project they make can be shown without personal data. For demos and evaluation, in a database of its "
              "own.",
     "steps": ["From the repository root run make persona. It writes the exports to data/persona, creates the database "
               "igneous_persona (make persona CLEAN=1 replaces it), reads each export through its own source on "
               "this page, and builds the graph.",
               "Point the API at it: set IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/"
               "igneous_persona in api/.env (or the API's environment) and restart the API.",
               "Sync now reads data/persona into this database again. It refuses a database that holds anything "
               "else, and this database takes nothing but the persona, so the persona never mixes with your data or "
               "the Enron demo."],
     "cli": "make persona (igneous persona generate ../data/persona, then igneous sync persona)",
     "build": _persona, "options": {"path"}},
]
# The persona's records are stored under the sources its exports come through (its Takeout calendar as gcal).
PERSONA_STORED = ("email", "fs", *source_catalog.of_connector("takeout"), "gcal", "linkedin", "ai_chats", "vcard")


@dataclass(frozen=True)
class Marked:
    """How the records an entry stores under another source's value are told apart from that source's own: by the
    product their raw_meta names ('Calendar' for Takeout's calendar, connectors/ical.py), or by the mailbox their
    external ids are under (a maildir's, `mailbox/path`)."""
    product: str | None = None
    mailbox: str | None = None

    def sql(self, param: str) -> tuple[str, dict]:
        """SQL on source_items for these records, with its parameter."""
        if self.mailbox is not None:
            return f"external_id LIKE :{param}", {param: f"{self.mailbox}/%"}
        return f"raw_meta->>'product' = :{param}", {param: self.product}


# Records an entry stores under another source's value, as that source stores them: Takeout's calendar events and a
# calendar feed's are Google Calendar's (connectors/ical.py), and the persona's mailbox is read by the connector the
# Enron demo mailbox's is (persona/load.py). entry -> {source value: how its records are told apart}. They count for
# the entry that stored them, never for the source's own (`stored_by`). Takeout's contacts are a contacts export's
# cards (vcard), the same record however a card came, and count there.
STORED_AS = {"takeout": {"gcal": Marked(product=EXPORT)}, "calendar_feed": {"gcal": Marked(product=FEED)},
             "persona": {"email": Marked(mailbox=PERSONA_MAILBOX)}}
# The IGNEOUS_LLM_SOURCES ids that cover all of the persona.
PERSONA_IDS = "email,fs,takeout,gcal,linkedin,ai_chats,vcard"
BY_ID = {s["id"]: s for s in SOURCES}
SYNCABLE = tuple(s["id"] for s in SOURCES if "build" in s)  # in page order
# The IGNEOUS_LLM_SOURCES id that covers an entry stored under another source's records, and what that id covers.
MODEL_ID = {"chatgpt": "ai_chats", "claude_ai": "ai_chats", "calendar_feed": "gcal"}
COVERS = {"ai_chats": "all AI chat history", "gcal": "every calendar's events: Google Calendar's and your feeds'"}
# The entry whose job imports an AI chat export, by its provider: Gemini's chats are counted with Google Takeout,
# whose import stores the same items.
EXPORT_ENTRY = {"chatgpt": "chatgpt", "claude_ai": "claude_ai", "gemini": "takeout"}
_OPTION_FLAG = {"path": "--path", "mailboxes": "--mailbox", "since_days": "--since-days", "all_mail": "--all-mail"}


def refused(s: Session, source_id: str, persona_database: bool | None = None) -> str | None:
    """Why this session's database takes nothing from the source `source_id`, neither its records nor an account's
    credentials, or None: the persona never shares a database with other records (persona/load.py `refusal`)."""
    from igneous.persona import load as persona

    return persona.refusal(s, source_id, persona_database)


def labels() -> dict[str, str]:
    """What a record from each stored source value is called where it is shown (a search hit, the reader, a filter):
    its own label (source_catalog), or else the name of the entry on this page that writes it."""
    return {v.value: v.label or BY_ID[v.connector]["name"] for v in source_catalog.CATALOG}


def _owner(value: str) -> str:
    """The entry whose source value `value` is (source_catalog): what it stores under its own id."""
    return source_catalog.BY_VALUE[value].connector if value in source_catalog.BY_VALUE else value


def stored_by(s: Session) -> dict[str, dict[str, tuple[int, object]]]:
    """Every stored record under the entry that stored it: {entry: {source value: (records, last updated)}}. A record
    an entry stores under another source's value counts for that entry (STORED_AS), an AI chat export's for the entry
    whose import stores it (EXPORT_ENTRY), and every other record for the entry its source value is. Each record
    counts once, so the entries add up to the records stored."""
    whens, params = [], {}
    for i, (entry, stored) in enumerate(STORED_AS.items()):
        for j, (value, marked) in enumerate(stored.items()):
            condition, marker = marked.sql(f"marker_{i}_{j}")
            whens.append(f"WHEN source = :value_{i}_{j} AND {condition} THEN :entry_{i}_{j}")
            params.update(marker, **{f"value_{i}_{j}": value, f"entry_{i}_{j}": entry})
    out: dict[str, dict[str, tuple[int, object]]] = {}
    for entry, value, tool, n, at in s.execute(text(f"""
            SELECT CASE {' '.join(whens)} END, source, CASE WHEN source = 'ai_chats' THEN raw_meta->>'tool' END,
                   count(*), max(updated_at)
            FROM source_items GROUP BY 1, 2, 3"""), params):
        entry = entry or EXPORT_ENTRY.get(tool) or _owner(value)
        held, last = out.setdefault(entry, {}).get(value, (0, None))
        out[entry][value] = (held + n, max((t for t in (last, at) if t), default=None))
    return out


def _counted(sid: str, items: dict[str, int], under_id: dict[str, int], persona_database: bool) -> str | None:
    """How an entry's count is made, when it isn't the plain count of what is stored under its id: which entries
    stored records under its id, and count them; and, for the persona, where the records it brought count."""
    said = [f"{BY_ID[other]['name']} stored {n:,} {'record' if n == 1 else 'records'} under its id and counts them."
            for other, n in sorted(under_id.items(), key=lambda kv: (-kv[1], kv[0]))]
    if sid == "persona" and persona_database and items.get(sid):
        rest = sorted(((src["name"], items[src["id"]]) for src in SOURCES if src["id"] != sid and items.get(src["id"])),
                      key=lambda kv: -kv[1])
        said.append(f"Its mailbox's {items[sid]:,} records count here"
                    + (f"; the other {sum(n for _, n in rest):,} count under the sources they came through: "
                       + ", ".join(f"{name} {n:,}" for name, n in rest) if rest else "") + ".")
    return " ".join(said) or None


def _covering(model: dict) -> str:
    """The model line of an entry that holds nothing here, about the records others stored under its id."""
    if model["allowed"] == "yes":
        return f"Opted in: a hosted model may read them (IGNEOUS_LLM_SOURCES lists {model['id']})."
    if model["allowed"] == "partly":
        return f"Partly opted in: IGNEOUS_LLM_SOURCES lists some of them. Add {model['id']} to opt in all of them."
    return f"Never sent to a hosted model. To allow it, add {model['id']} to IGNEOUS_LLM_SOURCES, then restart the API."


def model_use(sid: str, allowed: frozenset[str]) -> dict:
    """Whether a hosted model may read this source (yes | partly | no), and how to change that."""
    if sid == "persona":
        n = sum(v in allowed for v in PERSONA_STORED)
        state = "yes" if n == len(PERSONA_STORED) else "partly" if n else "no"
        return {"id": PERSONA_IDS, "allowed": state, "note": (
            "Its records are stored under the sources it came through. A hosted model reads the ones IGNEOUS_LLM_SOURCES "
            f"lists: {PERSONA_IDS} for all of it, with IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true for its documents."
            + (" All of it is opted in." if state == "yes" else ""))}
    mid = MODEL_ID.get(sid, sid)
    stored = source_catalog.of_connector(mid) or (mid,)
    n = sum(v in allowed for v in stored)
    state = "yes" if n == len(stored) else "partly" if n else "no"
    if state == "yes":
        note = f"Opted in: a hosted model may read it (IGNEOUS_LLM_SOURCES lists {mid})."
    elif state == "partly":
        note = f"Partly opted in: IGNEOUS_LLM_SOURCES lists some of it. Add {mid} to opt in all of it."
    elif mid in source_catalog.CONTACTS:
        note = ("Cards are never sent to a model. Names from them label people in the records of opted-in "
                f"sources. To opt the cards in, add {mid} to IGNEOUS_LLM_SOURCES.")
    else:
        note = (f"Never sent to a hosted model. To allow it, add {mid} to IGNEOUS_LLM_SOURCES"
                + (" and set IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true" if mid in source_catalog.LOCAL_TEXT else "")
                + (f" (that covers {COVERS[mid]})" if mid != sid else "") + ", then restart the API.")
    if sid == "takeout":  # stored with the other AI chats, calendars and cards, not under a takeout_* source
        note += (" Its Gemini chats count as AI chats (ai_chats), its calendar events as Google Calendar's (gcal), its "
                 "contacts as a contacts export's (vcard).")
    return {"id": mid, "allowed": state, "note": note}


# ---- requirement checks: cheap, read-only, no network ----

def _sqlite_readable(path: str) -> str | None:
    """None if readable, else a plain-language reason (the Full Disk Access case is the usual one)."""
    try:
        with macos.read_only(path):
            pass
    except PermissionError:
        return "macOS is blocking access. Grant Full Disk Access (steps above), restart the API, and check again."
    except (FileNotFoundError, sqlite3.DatabaseError) as e:
        return str(e)
    return None


def check_requirements(source_id: str) -> tuple[bool, str | None]:
    """(ok, message-when-not-ok). Never touches the network."""
    kind = BY_ID[source_id]["kind"]
    if kind == "google":
        if not (Path(settings.data_dir) / "google" / "client_secret.json").exists():
            return False, "No Google OAuth client found. Save its JSON as data/google/client_secret.json (step 1)."
    elif source_id in ("imessage", "maccontacts", "notes") and sys.platform != "darwin":
        return False, f"{BY_ID[source_id]['name']} is read on macOS only."
    elif source_id == "imessage":
        problem = _sqlite_readable(str(imessage.DEFAULT_DB))
        return (problem is None), problem
    elif source_id == "maccontacts":
        paths = glob.glob(mac_contacts.SOURCES)
        if not paths:
            return False, "No Contacts database found on this Mac."
        problems = [p for p in map(_sqlite_readable, paths) if p]
        return (not problems), (problems[0] if problems else None)
    elif source_id == "notes":
        problem = _sqlite_readable(str(apple_notes.DEFAULT_DB))
        return (problem is None), problem
    elif source_id == "ai_chats":
        if not (os.path.isdir(ai_chats.CLAUDE_ROOT) or os.path.isdir(ai_chats.CODEX_ROOT)):
            return False, "No Claude Code or Codex sessions found on this computer."
    elif source_id == "fs":
        roots = fs_roots()
        if not roots:
            return False, "No folders configured. Set IGNEOUS_FILESYSTEM_ROOTS (step 1) and restart the API."
        if missing := [r for r in roots if not r.is_dir()]:
            return False, f"Folder not found: {missing[0]}"
    elif source_id == "email":
        if not (Path(settings.data_dir) / "maildir").is_dir():
            return False, "No mailboxes at data/maildir. Run make enron first."
    elif source_id == "persona":
        from igneous.persona import MANIFEST, load

        if not (load.root() / MANIFEST).is_file():
            return False, "No persona at data/persona yet. Run make persona from the repository root."
    return True, None


def fs_roots() -> list[Path]:
    """The Local files folders: IGNEOUS_FILESYSTEM_ROOTS, or else the Documents, Desktop, Downloads and iCloud
    Drive folders that exist."""
    configured = [Path(r.strip()).expanduser() for r in settings.filesystem_roots.split(",") if r.strip()]
    if configured:
        return configured
    defaults = [Path.home() / name for name in ("Documents", "Desktop", "Downloads")]
    defaults.append(Path.home() / "Library/Mobile Documents/com~apple~CloudDocs")
    return [path for path in defaults if path.is_dir()]


# ---- live description ----

def describe(s: Session) -> list[dict]:
    from igneous import jobs, llm
    from igneous.connectors import secrets
    from igneous.persona import load as persona

    # Every record counts once, for the entry that stored it (`stored_by`); records others stored under an entry's
    # id are said beside its count (`counted`).
    held = stored_by(s)
    items = {entry: sum(n for n, _at in by_value.values()) for entry, by_value in held.items()}
    newest = {entry: max((at for _n, at in by_value.values() if at), default=None) for entry, by_value in held.items()}
    under_id: dict[str, dict[str, int]] = {}
    for entry, by_value in held.items():
        for value, (n, _at) in by_value.items():
            if (owner := _owner(value)) != entry:
                under_id.setdefault(owner, {})[entry] = under_id.get(owner, {}).get(entry, 0) + n
    states: dict[str, list[tuple[str, object]]] = {}
    for connector, account, updated in s.execute(text("SELECT connector, account, updated_at FROM sync_state")):
        states.setdefault(connector, []).append((account, updated))
    latest = jobs.latest_by_source(s)
    persona_database = persona.is_persona_database(s)
    google_accounts = secrets.accounts(s, "google")
    connected = {src["id"]: secrets.accounts(s, src["provider"]) for src in SOURCES if "provider" in src}
    allowed = llm.allowed_sources()

    out = []
    for src in SOURCES:
        sid, kind = src["id"], src["kind"]
        row = {k: src[k] for k in ("id", "kind", "name", "group", "reads", "steps")}
        row["cli"] = src.get("cli")
        count = items.get(sid, 0)
        last = max((u for _, u in states.get(sid, [])), default=None)
        if sid == "persona":
            last = max((u for connector, label in persona.ACCOUNTS for a, u in states.get(connector, []) if a == label),
                       default=None)
        elif sid == "email":
            last = max((u for a, u in states.get(sid, []) if a != dict(persona.ACCOUNTS)["email"]), default=None)
        if kind == "import":  # imports have no sync checkpoint: last import = newest item they wrote
            last = newest.get(sid)
        ok, message = check_requirements(sid) if kind in ("google", "local") else (True, None)
        accounts = []
        if kind == "google":
            by_account = dict(states.get(sid, []))
            accounts = [{"account": a, "last_sync": by_account.get(a)} for a in google_accounts]
        elif sid in connected:
            by_account = dict(states.get(sid, []))
            accounts = [{"account": a, "last_sync": by_account.get(a)} for a in connected[sid]]
        job = latest.get(sid)
        why = refused(s, sid, persona_database)
        status = "ready"
        if why:  # this database takes nothing from it: what it holds came with the persona
            status, message = ("ready" if count else "not_set_up"), why
        elif sid in connected and not connected[sid]:
            status, message = "not_set_up", src["connect"]
        elif kind == "import":
            status = "ready" if count else "not_set_up"
        elif kind == "google" and not google_accounts:
            status, message = "not_set_up", message or "No Google account connected yet."
        elif not ok:
            status = "needs_attention" if (count or last) else "not_set_up"
        elif not (count or last or (job and job["status"] == "running")) and kind == "local":
            status, message = "not_set_up", None
        if job and job["status"] == "running":
            status, message = "syncing", None
        elif job and job["status"] == "failed" and kind in ("google", "local", "remote") and not why \
                and (kind != "google" or google_accounts):
            status, message = "needs_attention", job["error"]
        model = model_use(sid, allowed)
        if why and not count:
            # This database takes nothing from it and it holds nothing here: its model line speaks only of what other
            # entries stored under its id, if anything.
            model["note"] = _covering(model) if under_id.get(sid) else ""
        row.update(status=status, message=message, items=count, last_sync=last, accounts=accounts,
                   counted=_counted(sid, items, under_id.get(sid, {}), persona_database),
                   requirements_ok=ok, refused=why is not None,
                   can_sync=sid in SYNCABLE and ok and not why and (kind != "google" or bool(google_accounts))
                   and (sid not in connected or bool(connected[sid])),
                   job=job_view(job) if job else None, model=model)
        out.append(row)
    return out


def job_view(j: dict) -> dict:
    return {k: j[k] for k in ("id", "kind", "source", "account", "status", "started_at", "finished_at",
                              "progress", "error", "result")}


# ---- syncing ----

def check_options(source_id: str, opts: SyncOptions, account: str | None = None) -> None:
    """ValueError naming the option a source doesn't take."""
    entry = BY_ID.get(source_id)
    if entry is None or "build" not in entry:
        raise ValueError(f"{source_id!r} is not a source you can sync; choose one of {', '.join(SYNCABLE)}.")
    for name, flag in _OPTION_FLAG.items():
        if getattr(opts, name) not in (None, ()) and name not in entry["options"]:
            raise ValueError(f"{flag} doesn't apply to {source_id}.")
    if account and entry["kind"] not in ("google", "remote"):
        raise ValueError(f"{source_id} has no accounts: it reads this computer.")


def sync(source_id: str, s: Session, account: str | None = None, opts: SyncOptions | None = None,
         progress: Progress | None = None, limit: int | None = None) -> dict:
    """Sync one source: each of its accounts (or `account`) in turn, continuing past one that fails. Returns the
    summed run_sync stats, with each account's under "accounts". Raises SetupNeeded when there is nothing to sync
    from, and SyncFailed (carrying the stats) naming every account that failed."""
    from igneous import jobs

    opts = opts or SyncOptions()
    check_options(source_id, opts, account)
    total = {"inserted": 0, "updated": 0, "unchanged": 0, "deleted": 0, "redactions": 0}
    per_account: dict[str, dict] = {}
    failed: dict[str, Exception] = {}
    done = 0
    report = progress or (lambda p, force=False: None)
    for name, make in BY_ID[source_id]["build"](s, account, opts):
        t = time.time()
        try:
            stats = jobs.run_connector(s, make(), name, lambda p, d=done, a=name: report(
                {"items": d + p["items"], "account": a}), limit)
        except Exception as e:  # one account's failure is reported, and the others still sync
            s.rollback()  # what the last checkpoint committed stays
            failed[name] = e
            continue
        per_account[name] = {**stats, "seconds": round(time.time() - t, 1)}
        for key in total:
            total[key] += stats[key]
        done += stats["inserted"] + stats["updated"] + stats["unchanged"]
    result = {**total, "accounts": per_account}
    if failed:
        reasons = {name: str(e) or type(e).__name__ for name, e in failed.items()}
        # A source on this computer has one account, "default": its reason needs no name.
        message = reasons["default"] if list(reasons) == ["default"] else \
            "; ".join(f"{name}: {why}" for name, why in reasons.items())
        raise SyncFailed(message, result) from next(iter(failed.values()))
    return result


def run_pipeline(s: Session, progress: Progress) -> dict:
    """Rebuild: what `igneous pipeline` runs, every stage but extract (it costs money), published at the end
    (igneous/pipeline.py). Progress names each stage as it starts and counts within long ones."""
    from igneous import pipeline

    return pipeline.run(s, progress=progress)


# ---- Google sign-in from the browser ----

_PENDING: dict[str, tuple[str, str]] = {}  # OAuth state -> (redirect_uri, PKCE code_verifier)


def google_authorization_url(redirect_uri: str) -> str:
    """Consent-screen URL. Desktop-type clients accept any http://localhost[:port][/path] redirect (Google's
    loopback rule), so the API's own callback works without registering it."""
    from google_auth_oauthlib.flow import Flow

    from igneous.connectors import google_auth

    flow = Flow.from_client_secrets_file(str(google_auth.client_secret_path()), google_auth.SCOPES,
                                         redirect_uri=redirect_uri)
    url, state = flow.authorization_url(prompt="consent select_account", access_type="offline")
    _PENDING[state] = (redirect_uri, flow.code_verifier)
    return url


def google_finish(s: Session, state: str, code: str) -> str:
    """Exchange the callback code for tokens, store them encrypted, return the account email."""
    from google_auth_oauthlib.flow import Flow
    from googleapiclient.discovery import build

    from igneous.connectors import google_auth

    if state not in _PENDING:
        raise ValueError("This sign-in link expired or was already used. Press Connect again.")
    redirect_uri, verifier = _PENDING.pop(state)
    flow = Flow.from_client_secrets_file(str(google_auth.client_secret_path()), google_auth.SCOPES,
                                         redirect_uri=redirect_uri, state=state)
    flow.code_verifier = verifier
    flow.fetch_token(code=code)
    email = build("oauth2", "v2", credentials=flow.credentials, cache_discovery=False).userinfo().get().execute()["email"]
    google_auth.save(s, email, flow.credentials)
    return email
