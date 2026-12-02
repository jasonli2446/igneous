# Igneous

A creation layer for personal knowledge graphs (CSDS 395). Python/FastAPI + Postgres/pgvector in `api/`,
Next.js 16 + 3d-force-graph in `web/`. Setup and layout: `README.md`. Plan: epic #84.

## GitHub is the source of truth for work: keep it current as you go

Two people push to this repo in parallel (Jason and Aadhav). Unsynced work has already caused overlap, so:

**Before starting anything**
1. `git fetch --all` and read what landed: `git log --oneline HEAD..origin/main` and
   `gh pr list --state all --limit 15`. Rebase onto `origin/main` before building on stale code.
2. Find the issue for the work: `gh issue list --state open`. If none exists, **create one first**, with
   labels (`area:*`, `phase:*`, `P1`/`P2`), a milestone, a task checklist and a "Done when" line, linked as a
   sub-issue of its epic (`gh api -X POST repos/jasonli2446/igneous/issues/<epic>/sub_issues -F sub_issue_id=<id>`).
3. Both people often work at the same time, and push several PRs an hour. Also check active remote branches
   (`git branch -r --sort=-committerdate | head`); a recently pushed branch is work in progress even without a PR.
   If the issue is assigned to someone else, or another open PR or active branch touches the same files, stop and say so
   before writing code.

**While working**
- Work on a branch named for the issue, never directly on `main`.
- When you finish a task-list item, tick it in the issue body (`gh issue edit`).
- When you find something that changes the plan (a bug in shared code, a design problem, a decision for the
  user), comment on the issue. If it's new work, open a new issue instead of burying it.
- Commit messages reference the issue (`... (#85)`).

**When finishing**
- Open a PR (`gh pr create`) that says what changed, what you verified and how, and anything the other
  person needs to know (shared-code changes, data migrations, removed or unrendered features). Use
  `Closes #N` only for issues the PR fully completes.
- Close an issue only after verifying its "Done when" criterion, with a comment stating what was checked.
  Partial work gets a progress comment and stays open.
- Never close or edit an issue someone else owns without saying so in the issue.

## Setup lives in the UI

A new user should only have to start the stack and follow the **Sources** page (`web/src/app/settings`, #101).
Whenever you add or change a connector, an import format, a required permission, or a pipeline stage, update
that page (and `GET /sources`) in the same PR: what it reads, how to connect it step by step, and its status.
Export formats are sources too: add the entry to `SOURCES` and an inline form in `web/src/components/ImportForms.tsx`.
A syncable entry's `build` is the only place its connector is made: `igneous sync`, Sync now and the scheduled sync
all run `sources.sync`.
(`/import` only redirects to the Sources page.)

## Data and privacy (proposal constraints CO-1, CO-2, CO-5)

- **Two databases.** `igneous` is the Enron demo corpus: shareable, used for demos and eval.
  `igneous_personal` holds real personal data (Gmail, Calendar, iMessage, Contacts) and must **never** be
  committed, exported, pasted into issues or PRs, or shown in a demo. Select it with
  `IGNEOUS_DATABASE_URL=postgresql+psycopg://igneous:igneous@localhost:5432/igneous_personal`. The synthetic persona's
  `igneous_persona` (`make persona`) is shareable too, and takes nothing but the persona: no other source's sync or
  import, no account (`persona/load.py` `refusal`).
- When inspecting personal data, print counts and shapes, not message contents or names.
- Every source is **read-only**. Model calls go through `api/igneous/llm.py` only, and a prompt carries text only
  from sources `llm.allowed_sources()` returns and names only of nodes `llm.visible_nodes()` returns; everything
  else is a count (#179). A new model call gets a test in `api/tests/test_model_policy.py`.
- An MCP tool's answer reaches the client's model, so it follows the same rule through `api/igneous/disclosure.py`;
  a new tool gets a case in `api/tests/test_mcp_policy.py`.
- Secrets (OAuth client JSON, tokens) live in git-ignored `data/` or encrypted in Postgres. Never in the repo,
  issues, PRs or logs.

## Gotchas already paid for

- The API server must run with `--reload`, or verification hits stale code.
- A new `@theme` block in `globals.css` needs a dev-server restart (`rm -rf web/.next`).
- Don't statically import `components/Graph3D.tsx` from a page: it pulls three.js into SSR
  ("window is not defined"). Shared constants live in `web/src/lib/graph-style.ts`.
- `web/AGENTS.md`: Next.js 16 differs from training data; read `node_modules/next/dist/docs/` first.
- The shell is zsh: no `declare -A`, no `read -a`. Use Python for loops over structured data.
- psql doesn't substitute `-v` variables inside `-c`; pass SQL on stdin.
- Gmail quota on this Testing-mode Google project is about 730 units/min. The connector paces itself.
- Changing a connector's `external_id` format duplicates existing rows on resync. Ship a migration with it
  (see PR #83 for the gcal case).
- Tables and columns come only from Alembic migrations (`api/migrations/versions/`), never `CREATE`/`ALTER` in app
  code. The API, the CLI and the MCP server refuse to run on any schema but head (`db.schema_status`).
- Adding, renaming or removing a setting in `api/igneous/config.py`, or changing its default, means the same edit in
  `api/.env.example` (a one-line meaning, then the default, commented out); `tests/test_env_example.py` checks.
- Derived stages (self through corrections, `api/igneous/pipeline.py`) publish in one transaction: never commit, roll
  back or bump the graph version inside one. A correction commits its intent at once and applies now when no rebuild is
  deriving, else at that rebuild's final step; it never answers 503 (`graph/corrections.py`).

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
