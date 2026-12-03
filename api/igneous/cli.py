import json
import sys
import time
from enum import Enum
from pathlib import Path

import typer

from igneous import sources
from igneous.db import SessionLocal
from igneous.persona import DEFAULT_SEED
from igneous.pipeline import STAGES

app = typer.Typer(no_args_is_help=True)
schedule_app = typer.Typer(no_args_is_help=True, help="macOS: sync the sources you have set up and rebuild the "
                                                      "graph every 30 minutes.")
app.add_typer(schedule_app, name="schedule")


@app.callback()
def main():
    """Build and query your personal knowledge graph. Commands read the database IGNEOUS_DATABASE_URL names
    (api/.env); run `igneous COMMAND --help` for one command."""


def _require_schema() -> None:
    """Exit (code 2) with what to run when the database isn't at the code's migration head."""
    from igneous.db import schema_status

    if problem := schema_status():
        typer.echo(f"igneous: {problem}", err=True)
        raise typer.Exit(code=2)


def session():
    """A session on the database, once it is at the code's migration head. Every command opens the database through
    it or `_job`, so help and the commands that never touch the database work whatever its schema."""
    _require_schema()
    return SessionLocal()


# What a command says when the job it would start is already running.
BUSY = {"sync": "{source} is already syncing", "import": "a {source} import is already running",
        "pipeline": "the graph is already being built"}


def _job(kind: str, source: str, runner, account: str | None = None):
    """Run `runner(session, progress)` here as the job Sync now, an import or Rebuild on the Sources page starts for
    `source`: the page shows it running, and no other job for `source` starts until it ends, from the page, the
    scheduled sync or another command. Exits (code 1) while one runs. Returns what the runner returns and raises
    what it raises."""
    from igneous import jobs
    from igneous.persona.load import Refused

    _require_schema()
    try:
        return jobs.call(kind, source, runner, account)
    except jobs.JobBusy as e:
        typer.echo(f"igneous: {BUSY[kind].format(source=source)}; run this again once it finishes", err=True)
        raise typer.Exit(code=1) from e
    except Refused as e:
        typer.echo(f"igneous: {e}", err=True)
        raise typer.Exit(code=1) from e


def _both(*callbacks):
    """One progress callback that passes each report to every one of `callbacks` (the job's row, the terminal)."""
    def progress(p: dict, force: bool = False) -> None:
        for callback in callbacks:
            callback(p, force)
    return progress


@schedule_app.command("install")
def schedule_install():
    """Install the macOS LaunchAgent that, every 30 minutes, syncs each source you have set up (never the Enron demo)
    and then rebuilds the graph if anything is new."""
    from igneous import schedule
    path = schedule.install([sys.executable, "-m", "igneous.cli"])
    print(f"installed {path}; logs: ~/Library/Logs/igneous.log")


@schedule_app.command("status")
def schedule_status():
    """Show whether the macOS scheduled sync is installed."""
    from igneous import schedule
    print(json.dumps(schedule.status()))


@schedule_app.command("uninstall")
def schedule_uninstall():
    """Remove the macOS scheduled sync LaunchAgent."""
    from igneous import schedule
    print("removed" if schedule.uninstall() else "not installed")


@schedule_app.command("run", hidden=True)
def schedule_run():
    """The LaunchAgent's entry point: sync each set-up source in turn, then rebuild if anything is new. Prints each
    source's outcome as JSON."""
    from igneous import schedule

    _require_schema()
    print(json.dumps(schedule.run_now(), default=str))


def _counter(label: str = "items"):
    """A progress callback that keeps one line on a terminal up to date, at most every half second."""
    shown = [0.0]

    def progress(p: dict, force: bool = False) -> None:
        if sys.stderr.isatty() and (force or time.monotonic() - shown[0] >= 0.5) and "items" in p:
            shown[0] = time.monotonic()
            total = f" of {p['items_total']}" if p.get("items_total") else ""
            print(f"\r  {p['items']}{total} {label}", end="", file=sys.stderr, flush=True)
    return progress


def _stats(stats: dict) -> str:
    return (f"{stats['inserted']} new, {stats['updated']} updated, {stats['unchanged']} unchanged, "
            f"{stats['deleted']} deleted, {stats['redactions']} secrets removed")


SOURCE_HELP = f"One of: {', '.join(sources.SYNCABLE)}."
MAILBOX_HELP = f"email: read these mailboxes (repeatable; default {', '.join(sources.DEMO_MAILBOXES)})"
SINCE_HELP = ("first sync only: how many days back (default: "
              + ", ".join(f"{k} {v}" for k, v in sources.FIRST_SYNC_DAYS.items()) + ")")


@app.command()
def sync(source: str = typer.Argument(..., metavar="SOURCE", help=SOURCE_HELP),
         path: Path = typer.Option(None, help="fs: this one folder instead of the configured ones "
                                              "(IGNEOUS_FILESYSTEM_ROOTS); imessage, notes: another database; "
                                              "email: another maildir folder"),
         mailbox: list[str] = typer.Option(None, help=MAILBOX_HELP),
         limit: int = typer.Option(None, help="stop at the first checkpoint after this many items (resumable)"),
         since_days: int = typer.Option(None, help=SINCE_HELP),
         account: str = typer.Option(None, help="Google sources and github: only this connected account "
                                                "(default: every one)"),
         all_mail: bool = typer.Option(None, "--all-mail/--no-all-mail",
                                       help="gmail: include Promotions/Social/Forums (skipped by default); the "
                                            "account remembers the choice")):
    """Sync a source into the database, as Sync now on the Sources page does, and as its job: the page shows it
    syncing, and while it runs no other sync of the source starts. Each sync continues where the last one stopped;
    run `igneous pipeline` afterwards to add what is new to the graph."""
    opts = sources.SyncOptions(path=path, mailboxes=tuple(mailbox or ()), since_days=since_days, all_mail=all_mail)
    try:
        sources.check_options(source, opts, account)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    shown = _counter()
    try:
        result = _job("sync", source, lambda s, progress: sources.sync(
            source, s, account, opts, progress=_both(progress, shown), limit=limit), account)
    except sources.SetupNeeded as e:
        typer.echo(f"igneous: {e}", err=True)
        raise typer.Exit(code=2) from e
    except sources.SyncFailed as e:
        for name, stats in e.result["accounts"].items():
            print(f"{name}: {_stats(stats)} in {stats['seconds']}s")
        typer.echo(f"\nigneous: {source} sync failed: {e}", err=True)
        raise typer.Exit(code=1) from e
    if sys.stderr.isatty():
        print(file=sys.stderr)
    for name, stats in result["accounts"].items():
        print(f"{'' if name == 'default' else name + ': '}{_stats(stats)} in {stats['seconds']}s")


import_app = typer.Typer(no_args_is_help=True, help="Import exports you downloaded, each as the job an upload on the "
                                                    "Sources page starts: the page shows it, and one import of a "
                                                    "source runs at a time.")
app.add_typer(import_app, name="import")


@import_app.command("takeout")
def import_takeout(paths: list[Path] = typer.Argument(None, help="Takeout .zip file(s) (pass every part of a split "
                                                                 "export), an extracted folder, or a calendar (.ics)"),
                   downloads: bool = typer.Option(False, "--downloads", help="also use ~/Downloads/takeout-*.zip")):
    """Google Takeout: My Activity (incl. Gemini), Chrome, Maps, Location History, Google Chat, Tasks, Google Meet
    and Calendar. Re-running the same export is a no-op; a newer export of a calendar replaces what an older one
    stored."""
    from igneous.connectors import takeout

    try:
        resolved = takeout.resolve_paths([str(p) for p in paths or []], downloads)
        takeout.preflight(resolved)
    except takeout.TakeoutError as e:
        raise typer.BadParameter(str(e)) from e

    def shown(p: dict, force: bool = False) -> None:
        if "items_total" in p:
            print(f"\r  {p.get('items', 0)}/{p['items_total']} items", end="", flush=True)

    t = time.time()
    result = _job("import", "takeout", lambda s, progress: takeout.run_import(s, resolved, _both(progress, shown)))
    print()
    for note in result.pop("notes", []):
        print("note:", note)
    print(result, f"in {time.time() - t:.1f}s")


@import_app.command("linkedin")
def import_linkedin(paths: list[Path] = typer.Argument(..., help="LinkedIn export .zip (or Connections-only zip), "
                                                                 "or an extracted folder")):
    """LinkedIn data export: your profile (positions, education, projects, skills) and connections. Re-running is a no-op."""
    from igneous.connectors import linkedin

    try:
        resolved = linkedin.resolve_paths([str(p) for p in paths])
        linkedin.preflight(resolved)
    except linkedin.LinkedInError as e:
        raise typer.BadParameter(str(e)) from e
    t = time.time()
    result = _job("import", "linkedin", lambda s, progress: linkedin.run_import(s, resolved, progress))
    print(result, f"in {time.time() - t:.1f}s")


@import_app.command("vcard")
def import_vcard(paths: list[Path] = typer.Argument(..., help="a contacts export (.vcf) from Google Contacts, Apple "
                                                              "Contacts or iCloud, or a folder or zip of them")):
    """Contacts export (vCard 3 or 4): names, phone numbers, emails, organizations and addresses. Each number and
    address becomes the person the card names. Re-running is a no-op."""
    from igneous.connectors import vcard

    try:
        resolved = vcard.resolve_paths([str(p) for p in paths])
        vcard.preflight(resolved)
    except vcard.VCardError as e:
        raise typer.BadParameter(str(e)) from e
    t = time.time()
    result = _job("import", "vcard", lambda s, progress: vcard.run_import(s, resolved, progress))
    skipped, same = result["without_phone_or_email"], result["same_as_another"]
    print(f"contact cards: {result['cards']}, phone numbers: {result['phones']}, email addresses: {result['emails']}"
          + (f", cards without either (skipped): {skipped}" if skipped else "")
          + (f", cards with exactly another card's numbers and addresses (read as that one): {same}" if same else "")
          + f"; {_stats(result)} in {time.time() - t:.1f}s")


@import_app.command("ai-export")
def import_ai_export(path: Path = typer.Argument(..., exists=True, dir_okay=False,
                                                 help="the ChatGPT or Claude.ai export .zip as emailed, or the "
                                                      "conversations.json inside it; a Gemini Apps MyActivity.json "
                                                      "from Takeout works too"),
                     provider: str = typer.Option(None, help="chatgpt, claude_ai or gemini (default: recognised "
                                                             "from the file)")):
    """ChatGPT and Claude.ai chat history: your messages and the assistant's prose, one item per conversation per day.
    Re-running is a no-op."""
    from igneous.connectors import ai_exports

    t = time.time()
    try:
        found = ai_exports.preflight(path, provider)
        result = _job("import", sources.EXPORT_ENTRY[found],
                      lambda s, progress: ai_exports.run_import(s, path, found, progress))
    except ai_exports.ExportError as e:
        raise typer.BadParameter(str(e)) from e
    print(f"{result['provider']}: {result['conversations']} conversations; {_stats(result)} in {time.time() - t:.1f}s")


# The model keys `connect` saves on this computer: the name it takes → (the name it is stored under, what it is).
MODEL_KEYS = {"bedrock": ("bedrock", "Bedrock API key"), "claude-api": ("claude_api", "Claude API key")}
PROVIDERS = "google, github, calendar-feed, bedrock or claude-api"


@app.command()
def connect(provider: str = typer.Argument(..., metavar="PROVIDER", help=PROVIDERS),
            name: str = typer.Argument(None, metavar="NAME", help="calendar-feed: the name to save it under (Canvas)"),
            browser: bool = typer.Option(True, help="google: open the browser; --no-browser just prints the URL")):
    """Connect an account, read-only, or save the model key; everything is stored encrypted.

    calendar-feed NAME: a calendar's feed link (Canvas's Calendar Feed, any iCal or webcal:// link), typed at the
    hidden prompt or given on stdin, saved under NAME. Saving a link under the same name replaces it.

    google: sign in through the browser, once per account (run it again to add another). A Google project in Testing
    mode issues tokens that last 7 days: connect again when a sync says the token expired.

    github: a fine-grained token with Contents, Issues and Pull requests: Read, typed at the hidden prompt or given
    on stdin (`igneous connect github < token.txt`). Saving a token for the same account replaces it.

    bedrock: the Amazon Bedrock API key the hosted model calls use, typed at the hidden prompt or given on stdin. It
    is saved in the data folder, not the database, so every database and every process (the API, the CLI, the MCP
    server its client starts) finds it; AWS_BEARER_TOKEN_BEDROCK in the environment wins over it.

    claude-api: a Claude API key (from the Claude Console), saved the same way, for the same models on the Claude API;
    ANTHROPIC_API_KEY in the environment wins over it, and a Bedrock key, when there is one, wins over both."""
    if provider in MODEL_KEYS:
        from igneous.connectors import secrets

        stored, label = MODEL_KEYS[provider]
        key = typer.prompt(label, hide_input=True) if sys.stdin.isatty() else sys.stdin.read()
        if not key.strip():
            raise typer.BadParameter("no key given")
        secrets.save_local(stored, key)
        print(f"saved the {label}")
    elif provider in ("google", "github"):
        from igneous.connectors import secrets
        from igneous.persona import load as persona

        with session() as s:  # a database that stores no account (the persona's) says so before you sign in
            if why := persona.refusal(s, provider):
                typer.echo(f"igneous: {why}", err=True)
                raise typer.Exit(code=1)
            if provider == "google":
                from igneous.connectors import google_auth

                print("connected", google_auth.connect(s, open_browser=browser), flush=True)
                return
        from igneous.connectors import github

        token = typer.prompt("GitHub token", hide_input=True) if sys.stdin.isatty() else sys.stdin.read()
        try:
            login = github.account_for(token)
        except github.GithubError as e:
            raise typer.BadParameter(str(e)) from e
        with session() as s:
            secrets.save(s, "github", login, token.strip())
        print("connected", login)
    elif provider == "calendar-feed":
        from igneous.connectors import calendar_feed, secrets
        from igneous.persona.load import Refused

        if not name:
            raise typer.BadParameter("name the feed, such as Canvas", param_hint="NAME")
        url = typer.prompt("Feed link", hide_input=True) if sys.stdin.isatty() else sys.stdin.read()
        try:
            saved = calendar_feed.feed_name(name)
            with session() as s:
                secrets.save(s, calendar_feed.PROVIDER, saved, calendar_feed.link(url))
        except (calendar_feed.FeedError, Refused) as e:
            raise typer.BadParameter(str(e)) from e
        print("saved the calendar feed", saved)
    else:
        raise typer.BadParameter(f"connect {PROVIDERS}")


@app.command()
def disconnect(provider: str = typer.Argument(..., metavar="PROVIDER", help=PROVIDERS),
               account: str = typer.Argument(None, help="the account's email (google), login (github) or the feed's "
                                                        "name (calendar-feed)")):
    """Forget an account's stored token, so nothing syncs it (what it synced stays; connecting it again resumes), or
    the saved model key."""
    from igneous.connectors import secrets

    if provider in MODEL_KEYS:
        stored, label = MODEL_KEYS[provider]
        if not secrets.delete_local(stored):
            raise typer.BadParameter(f"no {label} is saved")
        print(f"forgot the {label}")
        return
    stored = {"google": "google", "github": "github", "calendar-feed": "calendar_feed"}.get(provider)
    if stored is None:
        raise typer.BadParameter(f"disconnect {PROVIDERS}")
    if not account:
        raise typer.BadParameter(f"which {provider} account?", param_hint="ACCOUNT")
    with session() as s:
        if not secrets.delete(s, stored, account):
            raise typer.BadParameter(f"no {provider} account {account} is connected")
    print("disconnected", account)


StageName = Enum("StageName", [(st.name, st.name) for st in STAGES], type=str)


class _Printer:
    """`igneous pipeline` progress: a line per finished stage, its notes, and counts within a long stage at most
    every few seconds. Flushed, so a pipe or a log file shows it as it happens."""

    def __init__(self):
        self.printed: set[str] = set()
        self.notes: set[str] = set()
        self.counted = 0.0

    def __call__(self, state: dict, force: bool = False) -> None:
        for name, done in state["results"].items():
            if name not in self.printed:
                self.printed.add(name)
                result = done["result"]
                shown = result if isinstance(result, int) else json.dumps(result, default=str)
                print(f"{name:13s} {shown:>8}  {done['seconds']:6.1f}s", flush=True)
        if state.get("note") and (state["stage"], state["note"]) not in self.notes:
            self.notes.add((state["stage"], state["note"]))
            print(f"  {state['stage'] or 'pipeline'}: {state['note']}", flush=True)
        if state.get("count") is not None and time.monotonic() - self.counted >= 5:
            self.counted = time.monotonic()
            total = f" of {state['total']:,}" if state.get("total") else ""
            print(f"  {state['stage']}: {state['count']:,}{total}", flush=True)


def _run_stages(names: list[str] | None, extract: int = 0) -> None:
    """Run these stages as Rebuild's job: the Sources page shows each stage as it runs, and no other build starts
    meanwhile."""
    from igneous import pipeline as runner

    try:
        runner.plan(names, extract)
    except ValueError as e:
        raise typer.BadParameter(str(e), param_hint="--stage") from e
    printer = _Printer()
    _job("pipeline", "pipeline",
         lambda s, progress: runner.run(s, names, extract=extract, progress=_both(progress, printer)))


@app.command()
def pipeline(stage: list[StageName] = typer.Option(
                 None, help="run only this stage (repeatable); stages run in pipeline order, a run that reads your "
                            "sources starts with redact, and every run ends with corrections, which publishes. "
                            "Default: every stage except extract"),
             extract: int = typer.Option(0, min=0, help="also read up to N newest conversations with the model for "
                                                        "people, topics and promises (costs money; 0 = skip)")):
    """Build the graph: read what is new in your sources, then recompute everything derived from it and publish it
    at once (Rebuild on the Sources page does the same, without extract, and the page shows this run as it shows a
    Rebuild; one build runs at a time). Readers keep the previous graph until the new one is published."""
    _run_stages([st.value for st in stage] if stage else None, extract)


@app.command()
def extract(limit: int = typer.Option(200, min=1, help="max messages to read with the model this run")):
    """Read the newest conversations of opted-in sources with the model (never marketing or notifications): people
    and organizations mentioned (MENTIONS), topics (ABOUT), promises and decisions, each with the quoted span. Costs
    money."""
    _run_stages(["extract"], limit)


@app.command()
def resolve(undo: bool = typer.Option(False, help="instead, delete the merges entity resolution scored (SAME_AS "
                                                  "with extractor 'er'), recompute identity clusters from the links "
                                                  "that remain (contact cards, your accounts, merges you made) and "
                                                  "publish; the next `igneous resolve` scores them again")):
    """Entity resolution: score which people are the same human (SAME_AS, extractor 'er'), recompute identity
    clusters and publish, as a build: the Sources page shows it, and no other build runs meanwhile."""
    from igneous import pipeline as runner
    from igneous.graph import resolve as er

    def run(s, progress):
        with runner.publishing(s):
            result = {"removed": er.undo(s)} if undo else er.run(s, rescore=True)
            runner.final_step(s)  # your corrections, applied to what it publishes
        return result

    print(json.dumps(_job("pipeline", "pipeline", run)), flush=True)


@app.command()
def export(target: str = typer.Argument(..., help="lightrag"),
           out: Path = typer.Argument(..., help="the JSON file to write"),
           limit: int = typer.Option(None, min=1, help="newest N eligible evidence records only")):
    """Export the graph for an external engine: `lightrag` writes LightRAG's custom knowledge graph (its
    insert_custom_kg format) from the opted-in sources."""
    if target != "lightrag":
        raise typer.BadParameter("the one export is 'lightrag'")
    from igneous.interop.lightrag import write
    from igneous.llm import allowed_sources

    if not allowed_sources():
        raise typer.BadParameter("LightRAG sends the export to its model, so it holds only opted-in sources and "
                                 "none is: set IGNEOUS_LLM_SOURCES (email for the Enron demo)")

    with session() as s:
        print(write(s, out, limit))


@app.command("synthetic-corpus")
def synthetic_corpus(out: Path = typer.Argument(..., help="directory for the generated fixture corpus")):
    """Create small, deterministic synthetic files and an ICS calendar fixture."""
    from igneous.synthetic_corpus import generate

    manifest = generate(out)
    print(f"wrote {manifest['document_count']} documents and "
          f"{manifest['calendar_event_count']} calendar events to {out}")


persona_app = typer.Typer(no_args_is_help=True, help="The synthetic persona: a fictional student's two years in every "
                                                      "export format the Sources page reads, for demos and evaluation. "
                                                      "make persona runs it end to end.")
app.add_typer(persona_app, name="persona")


@persona_app.command("generate")
def persona_generate(out: Path = typer.Argument(..., help="the folder to write the exports to (make persona uses "
                                                           "../data/persona); a persona already there is replaced"),
                     seed: int = typer.Option(DEFAULT_SEED, help="the seed: the same seed writes the same bytes; the "
                                                                 "gold set (igneous/persona/gold) describes the default"),
                     until: str = typer.Option(None, help="YYYY-MM-DD: only what happened up to that day (a smaller "
                                                          "persona)")):
    """Write the persona's mailbox, Google Takeout, LinkedIn, ChatGPT and contacts exports and documents folder. No
    network, no model calls. Import them with `igneous sync persona`, into a database of their own."""
    from datetime import date

    from igneous import persona

    try:
        manifest = persona.generate(out, seed, date.fromisoformat(until) if until else None)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    c = manifest["counts"]
    print(f"wrote {manifest['person']}, {manifest['first_day']} to {manifest['last_day']}, to {out}: {c['mail']} "
          f"emails, {c['chat_lines']} chat messages, {c['chatgpt_conversations']} ChatGPT conversations, "
          f"{c['documents']} documents, {c['tasks']} tasks, {c['place_visits']} place visits, "
          f"{c['calendar_events']} calendar events, {c['linkedin_connections']} LinkedIn connections, "
          f"{c['contact_cards']} contact cards")


@persona_app.command("database")
def persona_database(clean: bool = typer.Option(False, "--clean", help="drop the database first if it exists")):
    """Create the database IGNEOUS_DATABASE_URL names and migrate it. It must be a persona database (igneous_persona,
    or igneous_persona_<name>); one that exists is left alone unless --clean."""
    from igneous.persona import load

    try:
        name = load.create_database(clean)
    except (ValueError, load.DatabaseExists) as e:
        typer.echo(f"igneous: {e}", err=True)
        raise typer.Exit(code=1) from e
    print(f"created and migrated {name}")


@app.command("verify-synthetic-corpus")
def verify_synthetic_corpus(out: Path = typer.Argument(..., help="generated fixture corpus directory")):
    """Verify a synthetic corpus was generated completely and without edits."""
    from igneous.synthetic_corpus import verify

    stats = verify(out)
    print(f"verified {stats['documents']} documents and {stats['calendar_events']} calendar events")


@app.command()
def check_graph():
    """Validate persisted graph invariants without changing any data."""
    from igneous.graph.invariants import check_graph as run_checks

    with session() as s:
        violations = run_checks(s)
    if not violations:
        print("graph check passed (0 violations)")
        return
    for violation in violations:
        print(json.dumps(violation.as_dict(), sort_keys=True))
    raise typer.Exit(code=1)


mcp_app = typer.Typer()
app.add_typer(mcp_app, name="mcp")
DATABASE_HELP = "serve this database on the server api/.env names (its user and password too) instead of api/.env's"
SOURCES_HELP = ("the sources whose records and names the tools may share, comma-separated ids, instead of "
                "IGNEOUS_LLM_SOURCES")
WRITE_HELP = ("--write serves `remember` and `link`, which add facts tagged with the agent's name (each undone in one "
              "click); --read-only doesn't. Instead of IGNEOUS_MCP_WRITE")


@mcp_app.callback(invoke_without_command=True)
def mcp(ctx: typer.Context, database: str = typer.Option(None, help=DATABASE_HELP),
        sources: str = typer.Option(None, help=SOURCES_HELP),
        write: bool = typer.Option(None, "--write/--read-only", help=WRITE_HELP)):
    """Serve the graph over stdio: the command an MCP client runs (`igneous mcp install` registers it with Claude
    Code). Its tools share text only from the sources opted in to hosted models, and names only of what those records
    name; the rest are counts. Read-only, except that `ask` and `research` call the hosted model (`research` keeps
    its run), and that with writes on (IGNEOUS_MCP_WRITE, --write) `remember` and `link` add facts you can undo."""
    if ctx.invoked_subcommand is None:
        from igneous.mcp_server import main as serve

        serve(database, sources, write)


@mcp_app.command("install")
def mcp_install(name: str = typer.Option("igneous", help="the name Claude Code lists the server under"),
                database: str = typer.Option(None, help=DATABASE_HELP),
                sources: str = typer.Option(None, help=SOURCES_HELP),
                scope: str = typer.Option("user", help="user (every project), project or local"),
                write: bool = typer.Option(None, "--write/--read-only", help=WRITE_HELP)):
    """Register this checkout's server with Claude Code (`claude mcp add`), replacing one registered under the same
    name. No credential goes into Claude Code's configuration: the server reads the database password from api/.env
    and the model key (only `ask` and `research` need it) from the environment, or the one `igneous connect bedrock`
    or `igneous connect claude-api` saved."""
    from igneous import db, mcp_client

    if database:
        db.use_database(database)
    if problem := db.schema_status():
        typer.echo(f"igneous: {problem}", err=True)
        raise typer.Exit(code=2)
    try:
        registered = mcp_client.install(name, database, sources, scope, write)
    except RuntimeError as e:
        typer.echo(f"igneous: {e}", err=True)
        raise typer.Exit(code=1) from e
    print(f"registered {name} ({scope} scope): {' '.join(registered)}")
    print("check it with `claude mcp list`, and every tool with `igneous mcp check`")


@mcp_app.command("check")
def mcp_check(database: str = typer.Option(None, help=DATABASE_HELP),
              sources: str = typer.Option(None, help=SOURCES_HELP),
              query: str = typer.Option(None, help="a name for `find` and words for `search` (default: from `me`)"),
              paid: bool = typer.Option(False, "--paid", help="also call `ask` and `research`, which call the paid "
                                                              "hosted model"),
              write: bool = typer.Option(None, "--write/--read-only", help=WRITE_HELP)):
    """Start the server as a client would, with this shell's settings (api/.env, and any IGNEOUS_* variables over
    it), call each tool once, and report each call's time and outcome. Exits 1 if a tool fails. The paid tools run
    only when asked for; the tools that write are listed, never called."""
    from igneous import db, mcp_client

    if database:
        db.use_database(database)
    if problem := db.schema_status():
        typer.echo(f"igneous: {problem}", err=True)
        raise typer.Exit(code=2)
    calls = mcp_client.check(database=database, sources=sources, paid=paid, query=query, write=write)
    for c in calls:
        outcome = {True: "ok", False: "FAILED", None: "-"}[c.ok]
        print(f"{c.tool:15s} {c.seconds * 1000:8.0f} ms  {outcome:6s}  {c.note}")
    failed = [c.tool for c in calls if c.ok is False]
    if failed:
        typer.echo(f"igneous: {len(failed)} of {len(calls)} tools failed: {', '.join(failed)}", err=True)
        raise typer.Exit(code=1)
    readers = [c for c in calls if c.tool not in mcp_client.WRITES]
    answered = sum(1 for c in readers if c.ok)
    print(f"{answered} of {len(readers)} tools answered, none failed"
          + ("" if answered == len(readers) else "; opt a source in (--sources) to call the rest")
          + (f"; {len(calls) - len(readers)} write tools served, not called" if len(readers) < len(calls) else ""))


@app.command()
def search(q: str = typer.Argument(..., help="what to find; -word leaves a word out"),
           k: int = typer.Option(5, min=1, max=50, help="how many passages"),
           mode: str = typer.Option("hybrid", help="hybrid | lexical | dense")):
    """Search from the terminal, as the Search page does: filters the query states ("from Jeff Skilling", "in my
    calendar", "in May 2001") apply, and a line before the results says which."""
    if mode not in ("hybrid", "lexical", "dense"):
        raise typer.BadParameter("choose hybrid, lexical or dense", param_hint="--mode")
    from igneous.rag.constraints import apply, describe
    from igneous.rag.search import hybrid

    with session() as s:
        f = apply(s, q)
        applied = describe(s, f)
        if applied["from_question"]:
            print("filters from the query:", json.dumps({name: applied[name] for name in applied["from_question"]},
                                                        default=str))
        for h in hybrid(s, q, f, k=k, mode=mode):
            print(f"{h['score']:.4f} {','.join(h['matched']):14s} {h['title']!r} [{h['external_id']}]")


def _research_step(step: dict) -> str:
    if step["kind"] == "turn":
        say = (step.get("say") or "").splitlines()
        return f"turn {step['turn']}" + (f": {say[0][:100]}" if say else "")
    if step["kind"] == "tool":
        args = ", ".join(f"{k}={v!r}" for k, v in step["args"].items())
        return f"  {step['tool']}({args}) -> {step['note']}  {step['seconds']:.1f} s"
    if step["kind"] == "stop":
        return f"stopped: {step['reason']}" + (f" ({step['detail']})" if step.get("detail") else "")
    return f"briefing: {step['kept']} statements kept of {step['statements']}"


@app.command()
def research(question: str = typer.Argument(..., help="whom or what to brief on, or a question"),
             as_json: bool = typer.Option(False, "--json", help="print the whole run (trace, briefing, usage) as "
                                                                "JSON")):
    """Brief me: the research agent reads the graph through the MCP tools (at most 12 model turns, 30 tool calls and
    two minutes), then writes who is involved and how, what happened when and what is still open, every statement
    citing records it read. It calls the paid hosted model and reads only the sources opted in to it
    (IGNEOUS_LLM_SOURCES); the same question on an unchanged graph is answered from the last briefing. Each step
    prints as it happens. A briefing the model cut short prints with why, on stderr."""
    from igneous import llm
    from igneous.agent import report
    from igneous.agent import research as agent

    if not question.strip():
        raise typer.BadParameter("ask about someone or something", param_hint="QUESTION")
    _require_schema()
    try:
        run = agent.run(question, on_step=None if as_json else lambda step: print(_research_step(step), flush=True))
    except (agent.NothingShared, llm.ProviderError) as e:
        typer.echo(f"igneous: {e}", err=True)
        raise typer.Exit(code=1) from e
    if as_json:
        print(json.dumps(run, default=str, indent=2))
    elif run["status"] in ("succeeded", "incomplete"):
        if run["cached"]:
            print(f"(made at {run['finished_at']:%Y-%m-%d %H:%M} on the graph as it is now)")
        print(report.as_text(run["report"]))
    if run["status"] == "incomplete":
        typer.echo(f"igneous: {run['error']}", err=True)
    if run["status"] == "running":
        typer.echo(f"igneous: research on this question is still running (run {run['id']}); ask again later", err=True)
        raise typer.Exit(code=1)
    if run["status"] == "failed":
        typer.echo(f"igneous: research failed: {run['error']}", err=True)
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
