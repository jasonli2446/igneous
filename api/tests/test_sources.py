"""The Sources registry, the one path every sync takes (CLI, API, scheduler), and the background job runner.
No network: Google and GitHub are faked, and jobs run fake connectors against the test database."""
import json
import os
import subprocess
import sys
import threading
import time

import click
import pytest
from conftest import finished_job
from fakes import refused_by_macos
from fastapi.testclient import TestClient
from sqlalchemy import text
from typer.testing import CliRunner

from igneous import jobs, schedule, sources
from igneous.cli import app as cli
from igneous.connectors import ai_exports, secrets
from igneous.connectors.base import Checkpoint, SourceItem
from igneous.connectors.email_maildir import MaildirConnector
from igneous.connectors.imessage import MessagesConnector
from igneous.db import SessionLocal
from igneous.main import app
from igneous.persona.load import Refused

KINDS = {"google", "local", "remote", "import"}


def test_registry_shape():
    ids = [s["id"] for s in sources.SOURCES]
    assert len(ids) == len(set(ids))
    assert {"gmail", "gcal", "gcontacts", "drive", "imessage", "maccontacts", "ai_chats", "fs", "email",
            "chatgpt", "takeout", "claude_ai", "github", "calendar_feed"} <= set(ids)
    for s in sources.SOURCES:
        assert s["kind"] in KINDS
        assert s["name"] and s["reads"] and s["group"] and s["cli"]
        assert isinstance(s["steps"], list) and s["steps"] and all(isinstance(x, str) for x in s["steps"])
        assert ("build" in s) == (s["kind"] != "import")  # every source you sync builds its own connector
    assert sources.SYNCABLE == ("gmail", "gcal", "gcontacts", "drive", "github", "calendar_feed", "imessage",
                                "maccontacts", "ai_chats", "fs", "notes", "email", "persona")


def test_every_local_source_builds_its_connector_with_the_shared_defaults(db, monkeypatch, tmp_path):
    monkeypatch.setattr(sources.settings, "filesystem_roots", str(tmp_path))
    for sid in sources.SYNCABLE:
        entry = sources.BY_ID[sid]
        if entry["kind"] != "local" or sid == "persona":  # one connector per export: test_persona.py
            continue
        ((account, make),) = entry["build"](db, None, sources.SyncOptions())
        connector = make()
        assert account == "default" and connector.name == sid
    ((_, make),) = sources.BY_ID["imessage"]["build"](db, None, sources.SyncOptions())
    assert make().since_days == 90  # one first-sync window, whoever asks
    ((_, make),) = sources.BY_ID["email"]["build"](db, None, sources.SyncOptions())
    assert make().mailboxes == list(sources.DEMO_MAILBOXES)


def test_account_sources_need_an_account_and_build_one_connector_per_account(db, monkeypatch):
    with pytest.raises(sources.SetupNeeded, match="connect google"):
        sources.BY_ID["gmail"]["build"](db, None, sources.SyncOptions())
    with pytest.raises(sources.SetupNeeded, match="connect github"):
        sources.BY_ID["github"]["build"](db, None, sources.SyncOptions())
    with pytest.raises(sources.SetupNeeded, match="connect calendar-feed"):
        sources.BY_ID["calendar_feed"]["build"](db, None, sources.SyncOptions())
    secrets.save(db, "google", "a@x.com", "{}")
    secrets.save(db, "google", "b@y.com", "{}")
    secrets.save(db, "github", "octo", "github_pat_" + "x" * 30)
    from igneous.connectors import google_auth
    monkeypatch.setattr(google_auth, "load", lambda s, account: (account, None))
    monkeypatch.setattr("igneous.connectors.gmail.build", lambda *a, **k: object())
    pairs = sources.BY_ID["gmail"]["build"](db, None, sources.SyncOptions(all_mail=True))
    assert [name for name, _ in pairs] == ["a@x.com", "b@y.com"]
    gmail = pairs[0][1]()
    assert (gmail.account, gmail.since_days, gmail.all_mail) == ("a@x.com", 90, True)
    ((name, make),) = sources.BY_ID["github"]["build"](db, None, sources.SyncOptions())
    assert name == "octo" and make().account == "octo"


def test_options_a_source_does_not_take_are_refused():
    sources.check_options("email", sources.SyncOptions(mailboxes=("lay-k",)))
    with pytest.raises(ValueError, match="--mailbox doesn't apply to fs"):
        sources.check_options("fs", sources.SyncOptions(mailboxes=("lay-k",)))
    with pytest.raises(ValueError, match="fs has no accounts"):
        sources.check_options("fs", sources.SyncOptions(), account="me@x.com")
    with pytest.raises(ValueError, match="not a source you can sync; choose one of gmail"):
        sources.check_options("chatgpt", sources.SyncOptions())


class Fixed:
    """A connector that stores `n` items, or fails."""

    def __init__(self, name: str, n: int, fail: str | None = None):
        self.name, self.n, self.fail = name, n, fail

    def sync(self, cursor):
        if self.fail:
            raise RuntimeError(self.fail)
        for i in range(self.n):
            yield SourceItem(self.name, f"{self.name}/{i}", f"t{i}", "x")
        yield Checkpoint({"n": self.n})


def test_one_failing_account_does_not_stop_the_others(db, monkeypatch):
    entry = {**sources.BY_ID["github"], "build": lambda s, account, opts: [
        ("bad", lambda: Fixed("github", 0, "GitHub rejected the token")), ("good", lambda: Fixed("github", 2))]}
    monkeypatch.setitem(sources.BY_ID, "github", entry)
    with pytest.raises(sources.SyncFailed, match="bad: GitHub rejected the token") as failure:
        sources.sync("github", db)
    assert failure.value.result["inserted"] == 2 and list(failure.value.result["accounts"]) == ["good"]


def test_the_cli_and_the_api_sync_through_the_registry(db, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(sources, "sync", lambda *a, **k: calls.append((a[0], a[2:], k)) or {"accounts": {}})
    assert CliRunner().invoke(cli, ["sync", "imessage", "--since-days", "30"]).exit_code == 0
    assert calls[0][0] == "imessage" and calls[0][1][1] == sources.SyncOptions(since_days=30)
    started = []
    monkeypatch.setattr(jobs, "start", lambda kind, source, runner, account=None: started.append(runner) or {
        **{k: None for k in ("id", "kind", "source", "account", "status", "started_at", "finished_at", "progress",
                             "error", "result")}})
    monkeypatch.setattr(sources, "check_requirements", lambda sid: (True, None))
    assert TestClient(app).post("/sources/imessage/sync").status_code == 200
    started[0](db, lambda *a, **k: None)
    assert calls[1][0] == "imessage" and calls[1][2]["progress"] is not None


def said(result) -> str:
    """CLI output as one line of plain words: Rich styles it (Typer forces a terminal under CI) and its error box
    wraps at the terminal's width."""
    return " ".join(click.unstyle(result.output).replace("│", " ").split())


def test_igneous_sync_validates_the_source_and_lists_the_choices(test_db):
    result = CliRunner().invoke(cli, ["sync", "contacts"])
    assert result.exit_code == 2 and "choose one of gmail, gcal" in said(result)
    assert "One of: gmail, gcal, gcontacts, drive, github" in said(CliRunner().invoke(cli, ["sync", "--help"]))
    result = CliRunner().invoke(cli, ["sync", "fs", "--mailbox", "lay-k"])
    assert result.exit_code == 2 and "--mailbox doesn't apply to fs" in said(result)


def test_igneous_sync_email_reads_the_demo_mailbox_by_default(db, tmp_path, monkeypatch):
    for box in ("allen-p", "lay-k"):
        (tmp_path / "maildir" / box / "inbox").mkdir(parents=True)
        (tmp_path / "maildir" / box / "inbox" / "1.").write_text(f"Message-ID: <{box}@x>\nSubject: hi\n\nbody\n")
    monkeypatch.setattr(sources.settings, "data_dir", str(tmp_path))
    result = CliRunner().invoke(cli, ["sync", "email"])
    assert result.exit_code == 0, result.output
    assert db.execute(text("SELECT external_id FROM source_items")).scalars().all() == ["allen-p/inbox/1."]
    assert MaildirConnector  # the default is DEMO_MAILBOXES, shared with `make demo` and the Sources page


def test_get_sync_is_gone(test_db):
    assert TestClient(app).get("/sync").status_code == 404


def test_igneous_connect_github_reads_the_token_from_stdin(db, monkeypatch):
    from igneous.connectors import github

    seen = []
    monkeypatch.setattr(github, "account_for", lambda token: seen.append(token) or "octo")
    result = CliRunner().invoke(cli, ["connect", "github"], input="github_pat_" + "t" * 30 + "\n")
    assert result.exit_code == 0 and "connected octo" in said(result)
    assert secrets.accounts(db, "github") == ["octo"] and secrets.load(db, "github", "octo")[1] == "github_pat_" + "t" * 30
    monkeypatch.setattr(github, "account_for", lambda token: (_ for _ in ()).throw(github.GithubError("rejected")))
    assert CliRunner().invoke(cli, ["connect", "github"], input="x").exit_code == 2


def test_igneous_import_ai_export(db, tmp_path):
    export = tmp_path / "conversations.json"
    export.write_text(json.dumps([{"uuid": "u1", "name": "Plan", "chat_messages": [
        {"sender": "human", "text": "hello", "created_at": "2025-04-01T10:00:00Z"}]}]))
    result = CliRunner().invoke(cli, ["import", "ai-export", str(export)])
    assert result.exit_code == 0 and "claude_ai: 1 conversations; 1 new" in said(result)
    assert db.execute(text("SELECT external_id FROM source_items")).scalars().all() == ["claude_ai/u1/2025-04-01"]
    job = jobs.latest_by_source(db)["claude_ai"]  # the job an upload on the Claude.ai entry starts
    assert (job["kind"], job["status"], job["result"]["inserted"]) == ("import", "succeeded", 1)


# ---- a command runs as the job the Sources page would start, so one runs per source, whoever starts it ----

def running_job(s, job_id: str, kind: str, source: str, pid: int) -> None:
    """A job another process on this computer runs."""
    s.execute(text("INSERT INTO jobs (id, kind, source, owner_host, owner_pid) VALUES (:i, :k, :s, :h, :p)"),
              {"i": job_id, "k": kind, "s": source, "h": jobs.HOST, "p": pid})


def job_status(s, job_id: str) -> tuple:
    return tuple(s.execute(text("SELECT status, error FROM jobs WHERE id = :i"), {"i": job_id}).one())


def dead_pid() -> int:
    """The pid of a process that has exited."""
    return int(subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True,
                              text=True, check=True).stdout)


def test_a_cli_sync_is_the_job_sync_now_starts(db, monkeypatch, tmp_path):
    """While `igneous sync fs` runs, the Sources page shows fs syncing with its count, and Sync now and the
    scheduled sync are refused; then the page shows how it ended."""
    monkeypatch.setattr(sources.settings, "filesystem_roots", str(tmp_path))
    monkeypatch.setattr(sources, "run_pipeline", lambda s, progress: {})
    # Set up, so the scheduled sync reads it.
    db.execute(text("INSERT INTO source_items (source, external_id, content_hash) VALUES ('fs', 'x', 'h')"))
    client, seen = TestClient(app), {}
    stats = {"inserted": 3, "updated": 0, "unchanged": 0, "deleted": 0, "redactions": 0}

    def syncing(source_id, s, account=None, opts=None, progress=None, limit=None):
        progress({"items": 3}, True)
        fs = next(r for r in client.get("/sources").json()["sources"] if r["id"] == "fs")
        seen["page"] = (fs["status"], fs["job"]["kind"], fs["job"]["status"], fs["job"]["progress"])
        seen["sync now"] = client.post("/sources/fs/sync").status_code
        with SessionLocal() as other:
            seen["scheduled sync"] = schedule.run(other)["fs"]
        return {**stats, "accounts": {"default": {**stats, "seconds": 0.1}}}

    monkeypatch.setattr(sources, "sync", syncing)
    result = CliRunner().invoke(cli, ["sync", "fs"])
    assert result.exit_code == 0 and "3 new, 0 updated" in said(result), result.output
    assert seen == {"page": ("syncing", "sync", "running", {"items": 3}), "sync now": 409,
                    "scheduled sync": {"skipped": "already syncing"}}
    fs = next(r for r in client.get("/sources").json()["sources"] if r["id"] == "fs")
    assert (fs["status"], fs["job"]["status"], fs["job"]["result"]["inserted"]) == ("ready", "succeeded", 3)


def test_a_cli_sync_that_fails_says_why_as_its_job_records_it(db, monkeypatch):
    result = CliRunner().invoke(cli, ["sync", "gmail"])
    assert result.exit_code == 2 and "No Google account connected yet" in said(result)
    assert jobs.latest_by_source(db)["gmail"]["error"].startswith("No Google account connected yet")
    entry = {**sources.BY_ID["github"], "build": lambda s, account, opts: [
        ("bad", lambda: Fixed("github", 0, "GitHub rejected the token")), ("good", lambda: Fixed("github", 2))]}
    monkeypatch.setitem(sources.BY_ID, "github", entry)
    result = CliRunner().invoke(cli, ["sync", "github"])
    assert result.exit_code == 1 and "good: 2 new, 0 updated" in said(result)
    assert "github sync failed: bad: GitHub rejected the token" in said(result)
    job = jobs.latest_by_source(db)["github"]  # what the page shows: the error, and what the good account stored
    assert (job["status"], job["error"], job["result"]["inserted"]) == ("failed", "bad: GitHub rejected the token", 2)


def test_a_command_is_refused_while_its_sources_job_runs(db, monkeypatch, tmp_path):
    """A sync, an import or a build from the command line, while Sync now, an upload, Rebuild, the scheduled sync or
    another command runs the same job: it says so and reads nothing. Gemini's chats are imported as Takeout's."""
    monkeypatch.setattr(sources, "sync", lambda *a, **k: pytest.fail("synced while the source was syncing"))
    claude = tmp_path / "conversations.json"
    claude.write_text(json.dumps([{"uuid": "u1", "name": "Plan", "chat_messages": [
        {"sender": "human", "text": "hello", "created_at": "2025-04-01T10:00:00Z"}]}]))
    gemini = tmp_path / "MyActivity.json"
    gemini.write_text(json.dumps([{"header": "Gemini Apps", "title": "Prompted hello",
                                   "time": "2025-05-01T15:00:00.000Z"}]))
    takeout = tmp_path / "Takeout" / "My Activity" / "Search"
    takeout.mkdir(parents=True)
    (takeout / "MyActivity.json").write_text("[]")
    linkedin = tmp_path / "linkedin"
    linkedin.mkdir()
    (linkedin / "Connections.csv").write_text("First Name,Last Name,URL\nAda,Lovelace,https://x.test/ada\n")
    card = tmp_path / "contacts.vcf"
    card.write_text("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Ada Lovelace\r\nTEL:+15550100\r\nEND:VCARD\r\n")
    cases = [(["sync", "fs"], "sync", "fs", "fs is already syncing"),
             (["sync", "gmail", "--account", "me@x.com"], "sync", "gmail", "gmail is already syncing"),
             (["import", "ai-export", str(claude)], "import", "claude_ai", "a claude_ai import is already running"),
             (["import", "ai-export", str(gemini)], "import", "takeout", "a takeout import is already running"),
             (["import", "takeout", str(tmp_path / "Takeout")], "import", "takeout", "a takeout import is"),
             (["import", "linkedin", str(linkedin)], "import", "linkedin", "a linkedin import is already running"),
             (["import", "vcard", str(card)], "import", "vcard", "a vcard import is already running"),
             (["pipeline"], "pipeline", "pipeline", "the graph is already being built"),
             (["pipeline", "--stage", "resolve"], "pipeline", "pipeline", "the graph is already being built"),
             (["extract", "--limit", "1"], "pipeline", "pipeline", "the graph is already being built"),
             (["resolve"], "pipeline", "pipeline", "the graph is already being built")]
    for command, kind, source, says in cases:
        running_job(db, "elsewhere", kind, source, os.getppid())  # a live process: the API, the scheduled sync
        result = CliRunner().invoke(cli, command)
        assert result.exit_code == 1 and says in said(result) and "run this again once it finishes" in said(result), \
            (command, result.output)
        assert job_status(db, "elsewhere") == ("running", None)
        assert db.execute(text("SELECT count(*) FROM jobs")).scalar() == 1, command  # it started no job
        db.execute(text("DELETE FROM jobs"))
    assert db.execute(text("SELECT count(*) FROM source_items")).scalar() == 0
    assert set(sources.EXPORT_ENTRY) == set(ai_exports.PROVIDERS)
    assert {sources.BY_ID[entry]["kind"] for entry in sources.EXPORT_ENTRY.values()} == {"import"}


def test_a_job_whose_process_died_never_holds_its_source(db, monkeypatch, tmp_path):
    """A command killed mid-sync (its terminal closed) leaves its job running: the next job for the source fails it
    first, and the page shows it failed, with what to do, never as running."""
    monkeypatch.setattr(sources.settings, "filesystem_roots", str(tmp_path))
    monkeypatch.setattr(sources, "sync", lambda *a, **k: {"accounts": {}})
    gone = dead_pid()
    running_job(db, "killed", "sync", "fs", gone)
    assert CliRunner().invoke(cli, ["sync", "fs"]).exit_code == 0
    assert job_status(db, "killed") == ("failed", jobs.INTERRUPTED["sync"])
    client = TestClient(app)
    db.execute(text("DELETE FROM jobs"))  # every job here starts at the test transaction's now(): the page shows one
    running_job(db, "killed-too", "sync", "fs", gone)
    fs = next(r for r in client.get("/sources").json()["sources"] if r["id"] == "fs")
    assert (fs["status"], fs["message"], fs["job"]["id"]) == ("needs_attention", jobs.INTERRUPTED["sync"], "killed-too")
    running_job(db, "killed-build", "pipeline", "pipeline", gone)
    build = next(j for j in client.get("/jobs").json()["jobs"] if j["source"] == "pipeline")
    assert (build["id"], build["status"], build["error"]) == ("killed-build", "failed", jobs.INTERRUPTED["pipeline"])


def test_a_command_stopped_with_ctrl_c_leaves_its_job_failed(db, monkeypatch):
    def stopped(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(sources, "sync", stopped)
    assert CliRunner().invoke(cli, ["sync", "fs"]).exit_code == 130  # as a shell reports Ctrl-C
    job = jobs.latest_by_source(db)["fs"]
    assert (job["status"], job["error"]) == ("failed", jobs.INTERRUPTED["sync"]) and job["id"] not in jobs._MINE


def test_requirements_report_missing_client_secret_and_why_messages_cant_be_read(monkeypatch, tmp_path):
    monkeypatch.setattr(sources.settings, "data_dir", str(tmp_path))
    ok, message = sources.check_requirements("gmail")
    assert not ok and "client_secret.json" in message
    (tmp_path / "google").mkdir()
    (tmp_path / "google" / "client_secret.json").write_text("{}")
    assert sources.check_requirements("gmail") == (True, None)

    monkeypatch.setattr(sources.sys, "platform", "linux")
    assert sources.check_requirements("notes") == (False, "Apple Notes is read on macOS only.")
    monkeypatch.setattr(sources.sys, "platform", "darwin")
    monkeypatch.setattr(sources.imessage, "DEFAULT_DB", tmp_path / "missing.db")
    ok, message = sources.check_requirements("imessage")
    assert not ok and "not found" in message

    damaged = tmp_path / "chat.db"
    damaged.write_text("not sqlite")
    monkeypatch.setattr(sources.imessage, "DEFAULT_DB", damaged)
    ok, message = sources.check_requirements("imessage")
    assert not ok and "chat.db is not a database Igneous can read" in message and "Full Disk Access" not in message
    monkeypatch.setattr(sources.macos.sqlite3, "connect", refused_by_macos)
    ok, message = sources.check_requirements("imessage")
    assert not ok and "Full Disk Access" in message


def test_fs_accepts_configured_roots(monkeypatch, tmp_path):
    monkeypatch.setattr(sources.settings, "filesystem_roots", str(tmp_path))
    assert sources.check_requirements("fs") == (True, None)


class FakeConnector:
    name = "fake"

    def __init__(self, n: int, fail: bool = False):
        self.n, self.fail = n, fail

    def sync(self, cursor):
        for i in range(self.n):
            yield SourceItem(source="fake", external_id=f"jobtest/{i}", title=f"t{i}", body_text="x")
        if self.fail:
            raise RuntimeError("boom")
        yield Checkpoint({"n": self.n})


def test_job_runs_in_background_and_records_counts(committed_db):
    job = jobs.start("sync", "jobtest-ok", lambda s, p: jobs.run_connector(s, FakeConnector(3), "default", p))
    assert job["status"] == "running"
    done = finished_job(job["id"])
    assert done["status"] == "succeeded" and done["error"] is None
    assert done["result"]["inserted"] == 3 and done["progress"] == {"items": 3}
    assert done["finished_at"] is not None


def test_a_started_job_is_answered_as_it_started_whatever_its_thread_did(committed_db, monkeypatch):
    """The thread can finish before `start` returns (a loaded machine schedules it first): the answer is still the
    job as it started, so the API's reply never depends on how threads are scheduled."""
    class FinishesFirst(threading.Thread):
        def start(self):
            super().start()
            self.join()

    monkeypatch.setattr(jobs.threading, "Thread", FinishesFirst)
    job = jobs.start("sync", "jobtest-fast", lambda s, p: {"inserted": 1, "updated": 0, "unchanged": 0})
    assert (job["status"], job["finished_at"], job["result"]) == ("running", None, None)
    assert finished_job(job["id"])["status"] == "succeeded"


def test_failed_job_keeps_error_text_and_what_did_sync(committed_db):
    job = jobs.start("sync", "jobtest-bad", lambda s, p: jobs.run_connector(s, FakeConnector(1, fail=True), "x", p))
    done = finished_job(job["id"])
    assert done["status"] == "failed" and done["error"] == "boom" and done["result"] is None

    def partly(s, p):
        raise sources.SyncFailed("b@y.com: token expired", {"inserted": 2, "accounts": {"a@x.com": {}}})
    done = finished_job(jobs.start("sync", "jobtest-partly", partly)["id"])
    assert done["error"] == "b@y.com: token expired" and done["result"]["inserted"] == 2


def test_one_running_job_per_source(committed_db):
    release = []

    def slow(s, p):
        while not release:
            time.sleep(0.02)

    first = jobs.start("sync", "jobtest-busy", slow)
    with pytest.raises(jobs.JobBusy):
        jobs.start("sync", "jobtest-busy", slow)
    release.append(1)
    finished_job(first["id"])
    again = jobs.start("sync", "jobtest-busy", lambda s, p: {})  # free again once finished
    finished_job(again["id"])


def test_interrupted_jobs_are_marked_failed_on_startup(committed_db):
    with SessionLocal() as s:
        s.execute(text("INSERT INTO jobs (id, kind, source) VALUES ('jobtest-stale', 'sync', 'jobtest-stale')"))
        s.commit()
        assert jobs.fail_interrupted(s) >= 1
        assert jobs.get(s, "jobtest-stale")["status"] == "failed"


def test_describe_lists_every_source_with_status(committed_db):
    with SessionLocal() as s:
        rows = sources.describe(s)
    assert [r["id"] for r in rows] == [s["id"] for s in sources.SOURCES]
    for r in rows:
        assert r["status"] in {"not_set_up", "ready", "syncing", "needs_attention"}
        assert isinstance(r["items"], int) and "build" not in r
    github = next(r for r in rows if r["id"] == "github")
    assert github["can_sync"] is False


def test_every_stored_source_has_the_label_the_page_names_it_by(test_db):
    """GET /sources says what a record from each stored value is called: the name of the entry that writes it, or its
    own label where that name would say less (one of Takeout's products) or the wrong thing (mail two sources store)."""
    from igneous import source_catalog

    labels = TestClient(app).get("/sources").json()["labels"]
    assert set(labels) == set(source_catalog.BY_VALUE)
    assert labels["gmail"] == "Gmail" and labels["gcal"] == "Google Calendar" and labels["fs"] == "Local files"
    assert labels["email"] == "Email" and labels["ai_chats"] == "AI chats" and labels["takeout_maps"] == "Google Maps"


def test_a_saved_github_token_is_an_account(db):
    secrets.save(db, "github", "octo", "github_pat_" + "x" * 30)
    github = next(r for r in sources.describe(db) if r["id"] == "github")
    assert [a["account"] for a in github["accounts"]] == ["octo"] and github["can_sync"] is True
    assert MessagesConnector  # imported for the build test above


def test_accounts_can_be_disconnected_from_the_page_and_the_cli(db):
    secrets.save(db, "google", "me@x.com", "{}")
    secrets.save(db, "github", "octo", "github_pat_" + "x" * 30)
    client = TestClient(app)
    assert client.delete("/sources/google/accounts/me@x.com").json() == {"removed": "me@x.com"}
    assert client.delete("/sources/google/accounts/me@x.com").status_code == 404
    rows = {r["id"]: r for r in sources.describe(db)}
    assert rows["gmail"]["accounts"] == [] and rows["gmail"]["status"] == "not_set_up"
    result = CliRunner().invoke(cli, ["disconnect", "github", "octo"])
    assert result.exit_code == 0 and secrets.accounts(db, "github") == []
    assert CliRunner().invoke(cli, ["disconnect", "github", "octo"]).exit_code == 2


def test_connecting_google_without_a_client_file_comes_back_to_the_page(monkeypatch, tmp_path):
    monkeypatch.setattr(sources.settings, "data_dir", str(tmp_path))
    response = TestClient(app).get("/sources/google/connect", follow_redirects=False)
    assert response.status_code == 307
    location = response.headers["location"]
    assert location.startswith(f"{sources.settings.web_url}/settings?connect_error=") and "client_secret.json" in location


def test_the_page_describes_what_the_build_does():
    """The copy names the same numbers the connectors use, so the two can't disagree."""
    imessage, email = sources.BY_ID["imessage"], sources.BY_ID["email"]
    assert f"reads the last {sources.FIRST_SYNC_DAYS['imessage']} days" in " ".join(imessage["steps"])
    assert all(box in email["reads"] for box in sources.DEMO_MAILBOXES)
    assert "Files and Folders" in " ".join(sources.BY_ID["fs"]["steps"])
    assert "--path" not in sources.BY_ID["fs"]["cli"].split(" (")[0]  # the default command reads the configured folders


def as_persona_database(s) -> None:
    """This test's database as the persona's: it holds the persona's mailbox."""
    from igneous.persona import formats

    s.execute(text("INSERT INTO source_items (source, external_id, content_hash) VALUES ('email', :e, 'h')"),
              {"e": f"{formats.MAILBOX}/cur/1"})


def test_a_persona_database_takes_nothing_but_the_persona(db, monkeypatch, tmp_path):
    """The persona never shares a database with other records (persona/load.py): in a persona database no other
    source's sync or import starts, from the page, a command or the scheduled sync, and no account is stored. The
    Sources page shows what came with the persona as ready, whatever this computer's own setup, and gives one reason
    for every other source."""
    from igneous.connectors import github

    as_persona_database(db)
    db.execute(text("INSERT INTO source_items (source, external_id, content_hash) VALUES ('fs', 'notes.md', 'h')"))
    monkeypatch.setattr(sources, "check_requirements", lambda sid: (True, None))  # as if your own folders were set up
    monkeypatch.setattr(sources, "sync", lambda *a, **k: pytest.fail("a source synced into the persona's database"))
    monkeypatch.setattr(sources, "run_pipeline", lambda s, progress: {})
    monkeypatch.setattr(github, "account_for", lambda token: "octo")
    rows = {r["id"]: r for r in sources.describe(db)}
    why = rows["fs"]["message"]
    assert "synthetic persona's database" in why and "point IGNEOUS_DATABASE_URL at your own database" in why
    assert (rows["fs"]["status"], rows["fs"]["refused"], rows["fs"]["can_sync"]) == ("ready", True, False)
    assert (rows["gmail"]["status"], rows["gmail"]["refused"], rows["gmail"]["message"]) == ("not_set_up", True, why)
    assert rows["takeout"]["refused"] and rows["takeout"]["message"] == why
    assert not rows["persona"]["refused"]
    # The page: Sync now, an import, a Google or GitHub account.
    card = tmp_path / "contacts.vcf"
    card.write_text("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Ada Lovelace\r\nTEL:+15550100\r\nEND:VCARD\r\n")
    client = TestClient(app)
    for answer in (client.post("/sources/fs/sync"), client.post("/import/vcard", json={"path": str(card)}),
                   client.post("/sources/github/token", json={"token": "github_pat_x"}),
                   client.post("/sources/calendar_feed/feeds", json={"name": "Canvas", "url": "https://x.test/f.ics"})):
        assert (answer.status_code, answer.json()["detail"]) == (422, why)
    google = client.get("/sources/google/connect", follow_redirects=False)
    assert google.status_code in (302, 307) and "connect_error=" in google.headers["location"]
    # A command.
    for command, given in ((["sync", "fs"], None), (["connect", "github"], "github_pat_x\n"),
                           (["import", "vcard", str(card)], None)):
        result = CliRunner().invoke(cli, command, input=given)
        assert result.exit_code == 1 and why in said(result), (command, result.output)
    with pytest.raises(Refused):
        secrets.save(db, "google", "me@x.com", "token")
    assert secrets.accounts(db, "google") == secrets.accounts(db, "github") == []
    # The scheduled sync.
    assert schedule.run(db)["fs"] == {"skipped": why}
    assert db.execute(text("SELECT count(*) FROM jobs WHERE kind <> 'pipeline'")).scalar() == 0  # none started
    assert db.execute(text("SELECT count(*) FROM source_items")).scalar() == 2
    # The persona's own sync still starts there.
    assert jobs.run("sync", "persona", lambda s, progress: {"inserted": 0})["status"] == "succeeded"


def test_every_record_counts_once_for_the_entry_that_stored_it(db, monkeypatch):
    """The persona's mailbox, read by the Enron demo's connector, counts for the persona; Takeout's calendar events for
    Takeout though they are Google Calendar's; a ChatGPT export for its import though it is AI chats. The entries add
    up to the records stored, each says which others stored records under its id, and one that holds nothing here
    claims no opt-in of its own."""
    from igneous.persona import formats

    monkeypatch.setattr(sources, "check_requirements", lambda sid: (True, None))
    monkeypatch.setattr(sources.settings, "llm_sources", "email,gcal,takeout,ai_chats,fs")
    monkeypatch.setattr(sources.settings, "local_sources_model_enabled", True)
    for source, n, meta, prefix in (("email", 3, {}, f"{formats.MAILBOX}/cur/"), ("gcal", 2, {"product": "Calendar"}, "c"),
                                    ("takeout_chat", 4, {}, "t"), ("ai_chats", 2, {"tool": "chatgpt"}, "a"),
                                    ("fs", 1, {}, "f")):
        for i in range(n):
            db.execute(text("""INSERT INTO source_items (source, external_id, content_hash, raw_meta)
                               VALUES (:s, :e, :e, CAST(:m AS jsonb))"""),
                       {"s": source, "e": f"{prefix}{i}", "m": json.dumps(meta)})
    rows = {r["id"]: r for r in sources.describe(db)}
    assert {sid: r["items"] for sid, r in rows.items() if r["items"]} == {
        "persona": 3, "takeout": 6, "chatgpt": 2, "fs": 1}
    assert sum(r["items"] for r in rows.values()) == db.execute(text("SELECT count(*) FROM source_items")).scalar()
    assert rows["email"]["counted"] == "Synthetic persona stored 3 records under its id and counts them."
    assert rows["gcal"]["counted"] == "Google Takeout stored 2 records under its id and counts them."
    assert rows["ai_chats"]["counted"] == "ChatGPT export stored 2 records under its id and counts them."
    assert rows["persona"]["counted"] == ("Its mailbox's 3 records count here; the other 9 count under the sources they "
                                          "came through: Google Takeout 6, ChatGPT export 2, Local files 1.")
    assert rows["takeout"]["counted"] is None and rows["fs"]["counted"] is None
    # Nothing here and nothing can come: no opt-in line of its own, only one for what others stored under its id.
    assert (rows["email"]["status"], rows["email"]["model"]["note"]) == (
        "not_set_up", "Opted in: a hosted model may read them (IGNEOUS_LLM_SOURCES lists email).")
    assert rows["gmail"]["model"]["note"] == rows["calendar_feed"]["model"]["note"] == ""
    assert rows["takeout"]["model"]["note"].startswith("Opted in: a hosted model may read it")


def test_the_persona_goes_only_into_a_database_of_its_own(db, monkeypatch):
    """Beside other records the persona's entry says why it can't be synced, and nothing starts it."""
    db.execute(text("INSERT INTO source_items (source, external_id, content_hash) VALUES ('gmail', 'm1', 'h')"))
    monkeypatch.setattr(sources, "check_requirements", lambda sid: (True, None))
    rows = {r["id"]: r for r in sources.describe(db)}
    assert rows["persona"]["refused"] and not rows["persona"]["can_sync"]
    assert "never beside other records" in rows["persona"]["message"]
    assert not rows["gmail"]["refused"] and not rows["takeout"]["refused"]
    answer = TestClient(app).post("/sources/persona/sync")
    assert answer.status_code == 422 and "never beside other records" in answer.json()["detail"]
    with pytest.raises(Refused):
        jobs.start("sync", "persona", lambda s, progress: pytest.fail("the persona synced beside other records"))
    assert db.execute(text("SELECT count(*) FROM jobs")).scalar() == 0
