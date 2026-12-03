# Igneous

A creation layer for personal knowledge graphs (CSDS 395). Python/FastAPI + Postgres/pgvector in `api/`,
Next.js 16 + 3d-force-graph in `web/`. Setup, architecture and layout: `README.md`. Plan: epic #84.

## How to work

- Build toward the final state of each thing. Fix a problem at its cause, never with a workaround a later change
  would have to undo, and don't build what the end state doesn't need.
- A change isn't done until everything it affects is updated: callers, the CLI, the API, the MCP server, the web
  client, the Sources page and `GET /sources`, `api/.env.example`, the docs, the tests, and `igneous check-graph`'s
  invariants.
- Docs and comments describe the code as it is, not its history: no issue numbers, no "used to", no "now". The
  history is in git and the issues; a decision record (`docs/decisions/`) says, with its date, why something is so.
- Don't defer work the issue lays out, or work that follows from it.
- Measure what you claim, and record the conditions (the machine, its load) beside any timing.

## GitHub is the source of truth for work: keep it current as you go

Several people and agent sessions push to this repo at the same time, often several PRs an hour. Unsynced work has
already caused overlap, so:

**Before starting anything**
1. `git fetch --all` and read what landed: `git log --oneline HEAD..origin/main` and
   `gh pr list --state all --limit 15`. Rebase onto `origin/main` before building on stale code.
2. Find the issue for the work: `gh issue list --state open`. If none exists, **create one first**, with
   labels (`area:*`, `phase:*`, `P1`/`P2`), a milestone, a task checklist and a "Done when" line, linked as a
   sub-issue of its epic (`gh api -X POST repos/jasonli2446/igneous/issues/<epic>/sub_issues -F sub_issue_id=<id>`).
3. Also check active remote branches (`git branch -r --sort=-committerdate | head`): a recently pushed branch is work
   in progress even without a PR. If the issue is assigned to someone else, or another open PR or active branch touches
   the same files, stop and say so before writing code.

**While working**
- Work on a branch named for the issue, never directly on `main`.
- When you finish a task-list item, tick it in the issue body (`gh issue edit`).
- When you find something that changes the plan (a bug in shared code, a design problem, a decision for the
  user), comment on the issue. If it's new work, open a new issue instead of burying it.
- Commit messages reference the issue (`... (#85)`).
- Running agents in parallel: give each its own git worktree, its own copy of any database it writes
  (`createdb -T igneous igneous_<name>`, with nothing connected to `igneous`), and its own API and web ports. Nothing but the person building them writes
  `igneous` or `igneous_persona`.

**When finishing**
- Open a PR (`gh pr create`) that says what changed, what you verified and how, and anything the others need to
  know (shared-code changes, data migrations, removed or unrendered features). Use `Closes #N` only for issues the PR
  fully completes.
- Close an issue only after verifying its "Done when" criterion, with a comment stating what was checked.
  Partial work gets a progress comment and stays open.
- Never close or edit an issue someone else owns without saying so in the issue.

## Setup lives in the UI

A new user should only have to start the stack and follow the **Sources** page (`web/src/app/settings`). Whenever you
add or change a connector, an import format, a required permission, or a pipeline stage, update that page (and
`GET /sources`) in the same PR: what it reads, how to connect it step by step, and its status. (`/import` only
redirects to the Sources page.)

## Adding a source, a stage or a model call

- **A connector** is a class whose `sync(cursor)` yields `SourceItem`s, with a `Checkpoint` whenever what came before
  may be committed. It also yields:
  - a `Tombstone` for each item a change feed reports removed;
  - a `CompletedWindow` for a scope it listed completely from a date on (a calendar's first listing);
  - a final `CompletedScan`, with the scopes it listed, when it listed everything.

  `connectors/base.py` `run_sync` redacts and stores what it yields. Then add:
  - its entry in `SOURCES` (`api/igneous/sources.py`): what it reads, the steps to connect it, and the `build` that
    makes its connector. `build` is the only place the connector is made: `igneous sync`, Sync now and the scheduled
    sync all run `sources.sync`;
  - each value it stores in `source_items.source`, in `source_catalog.py`. `igneous check-graph` reports a stored value
    the catalog doesn't know. Records it stores under another source's value go in `STORED_AS`, and the opt-in id that
    covers them in `MODEL_ID`;
  - how the spine turns its items into nodes (`BUILDERS` in `graph/spine.py`; a builder that builds nothing is fine);
  - any setting it reads, in `config.py` and `api/.env.example`.
- **An export format** is a source too: its entry in `SOURCES`, an inline form in `web/src/components/ImportForms.tsx`,
  its `igneous import` command and its upload route.
- **Changing a connector's `external_id` format** duplicates the stored rows on the next sync. Ship a migration that
  rewrites the stored ids with it.
- **A pipeline stage** goes in `STAGES` (`api/igneous/pipeline.py`), after every stage whose output it reads, with the
  label the Sources page shows while it runs.
  - **A source stage** (redact, spine, chunk, embed, extract) reads only what is new and commits as it goes. It finds
    its own work and marks it done, at the version it read, in the transaction that writes the result; never by a
    timestamp, since a sync can commit records stamped before the last run. See `rag/chunking.py`: it reads the
    records whose `chunked_hash` differs from `content_hash`, and writes back the hash it read.
  - **A derived stage** runs inside the publishing transaction: it never commits, rolls back or bumps the graph
    version. It rebuilds only the rows it owns (its extractor) and writes them through the Writer in
    `graph/derived.py`, which never links a pair you said is wrong and keeps a name you gave a Project. It stores paid
    model results with `llm.cache_store` as they arrive, and leaves corrections to the last step.
  - **What keeps a node:** one rule decides (`node_held`). A node is kept by being the owner; by a record that
    supports it; or, for anything but a message, thread, event, file, folder or place, by an edge of yours or an edge
    with a record behind it (its `source_item_id`, its `edge_evidence`, or the spine's support). So set
    `source_item_id` or `edge_evidence` on what your stage writes from a record: when the record goes, so does what
    only it backed.
  - **The spine's nodes:** write only props the spine doesn't own (`SPINE_PROPS` in `graph/spine.py`), because it
    recomputes its own from the records that remain.
  - `igneous pipeline --stage NAME` runs a stage alone, then publishes.
- **A model call** goes through `api/igneous/llm.py` and gets a test in `api/tests/test_model_policy.py`. Many calls
  go through `llm.concurrently`, `IGNEOUS_LLM_WORKERS` at a time: only the call runs on a worker thread, so read what
  its prompt needs before and store its answer as it is yielded (a database session belongs to one thread). **An MCP
  tool** gets a case in `api/tests/test_mcp_policy.py`.

## Data and privacy

- **Separate databases.** `igneous` is the Enron demo corpus: shareable, used for demos and eval. The synthetic
  persona's `igneous_persona` (`make persona`) is shareable too, and takes nothing but the persona: no other source's
  sync or import, and no account (`persona/load.py` `refusal`). `igneous_personal` holds real personal data (Gmail,
  Calendar, Messages, Contacts, exports) and must **never** be committed, exported, pasted into issues or PRs, or
  shown in a demo. Select it with
  `IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal`.
- When inspecting personal data, print counts and shapes, not message contents or names.
- Every source is **read-only**.
- Model calls go through `api/igneous/llm.py` only. A prompt carries text only from sources `llm.allowed_sources()`
  returns, and names only of nodes `llm.visible_nodes()` returns; everything else is a count.
- An MCP tool's answer reaches the client's model, so it follows the same rule, through `api/igneous/disclosure.py`.
- Nothing else leaves the computer but the syncs a user starts. The README's "What leaves this computer" lists every
  outbound request; a change that adds one updates it.
- Secrets (the OAuth client JSON, tokens, the model key) live in git-ignored `data/` or encrypted in Postgres. Never
  in the repo, issues, PRs or logs.

## Gotchas already paid for

- The API server must run with `--reload`, or verification hits stale code.
- After adding a `@theme` block to `globals.css`, or removing or renaming a Next.js route, stop the dev server and
  `rm -rf web/.next`. Stale `.next/dev/types` also fail `tsc`.
- Don't statically import `components/Graph3D.tsx` from a page: it pulls three.js into SSR
  ("window is not defined"). Shared constants live in `web/src/lib/graph-style.ts`.
- `web/AGENTS.md`: Next.js 16 differs from training data; read `node_modules/next/dist/docs/` first.
- On macOS the shell is zsh: no `declare -A`, no `read -a`. Use Python for loops over structured data.
- psql doesn't substitute `-v` variables inside `-c`; pass SQL on stdin.
- Gmail quota on a Google project in Testing mode is about 730 units/min. The connector paces itself.
- Tables and columns come only from Alembic migrations (`api/migrations/versions/`), never `CREATE`/`ALTER` in app
  code. The API, the CLI and the MCP server refuse to run on any schema but head (`db.schema_status`).
- Migrations written on parallel branches all start from the same head. Whichever merges second renumbers its
  migration: the file name, `revision`, `down_revision` and docstring. `tests/test_migrations.py` checks for one head
  and a full downgrade and upgrade.
- Adding, renaming or removing a setting in `api/igneous/config.py`, or changing its default, means the same edit in
  `api/.env.example` (a one-line meaning, then the default, commented out); `tests/test_env_example.py` checks.
- Derived stages (self through corrections, `api/igneous/pipeline.py`) publish in one transaction: never commit, roll
  back or bump the graph version inside one. A correction commits its intent at once and applies now when no rebuild is
  deriving, else at that rebuild's final step; it never answers 503 (`graph/corrections.py`).
- Typer forces a Rich terminal under GitHub Actions, so a test that matches CLI output compares
  `click.unstyle(output)`. Run the suite once with `GITHUB_ACTIONS=true` before pushing such a test.

## Checks before any PR

`make check` runs them: `cd api && uv run ruff check . && uv run pytest -q` and
`cd web && npx next typegen && npx tsc --noEmit && npm run lint && npm run build`.
pytest is hermetic (`api/tests/conftest.py`): settings start from their defaults, no model credentials reach it, and
each run uses its own `igneous_test_<pid>_<key>` database, so parallel runs are safe. DB-backed tests request `db`
(an empty graph rolled back after the test; every `SessionLocal` session joins it) or `committed_db` (for code that
commits from other threads or processes). A warning fails the test that raised it (`filterwarnings = ["error"]` in
`api/pyproject.toml`): fix its cause, such as a file or connection left open; only a dependency's warning gets an
`ignore` entry there, naming it exactly, with the reason.
CI also fails on known advisories in the locked dependencies (`make audit` runs the same audit). Upgrade the affected
package (`uv lock --upgrade-package <name>`; `npm update <name>`, or its version in `web/package.json`) rather than
ignore the advisory.
For UI changes, verify in the browser with `playwright-cli`.
