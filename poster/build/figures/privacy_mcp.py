"""The `privacy` figure's data: MCP tool answers from Igneous's own server code, in-process, read-only, model-free.

Run from the repo's api directory, once per opt-in setting (privacy.py does this):

    IGNEOUS_LLM_SOURCES=email IGNEOUS_LLM_ENABLED=false \
        uv run --offline python .../figures/privacy_mcp.py '[["why_connected", {"a": 69, "b": 4082}]]'

Prints one JSON object: the settings the process ran under, proof that its database session was read-only, and each
call's answer exactly as `mcp_server.server.call_tool` returned it (the text an MCP client receives).

Guards: every database connection opens with default_transaction_read_only=on (and each MCP read tool also runs in
`read_only_session()`); any Python-level network connection to a host other than this machine is refused; the
process refuses to start unless IGNEOUS_LLM_ENABLED=false and no model key is in its environment.
"""
import asyncio
import json
import os
import socket
import sys

DATABASE = "igneous_persona_poster"

# --- no network: only this machine (the database is local; libpq connects from C, outside this guard) -------------
_LOCAL = {"127.0.0.1", "::1", "localhost"}
_connect, _connect_ex = socket.socket.connect, socket.socket.connect_ex


def _guard(address):
    host = address[0] if isinstance(address, tuple) else address
    if isinstance(host, str) and host not in _LOCAL and not host.startswith("/"):
        raise ConnectionRefusedError(f"privacy figure: no network ({host})")


def _connect_guarded(self, address):
    _guard(address)
    return _connect(self, address)


def _connect_ex_guarded(self, address):
    _guard(address)
    return _connect_ex(self, address)


socket.socket.connect = _connect_guarded
socket.socket.connect_ex = _connect_ex_guarded

# --- no model: refuse to run with the model on or a key present --------------------------------------------------
if os.environ.get("IGNEOUS_LLM_ENABLED") != "false":
    raise SystemExit("set IGNEOUS_LLM_ENABLED=false")
if "IGNEOUS_LLM_SOURCES" not in os.environ:
    raise SystemExit("set IGNEOUS_LLM_SOURCES (empty for nothing opted in)")
for key in ("AWS_BEARER_TOKEN_BEDROCK", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
    if os.environ.get(key):
        raise SystemExit(f"unset {key}: this run makes no model call")
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from sqlalchemy import create_engine, text  # noqa: E402

import igneous.db as db  # noqa: E402


def _read_only_engine(url):
    """igneous.db's engine, with every connection read-only by default."""
    from igneous import when

    return create_engine(url, pool_pre_ping=True, connect_args={
        "options": f"-c TimeZone={when.name()} -c default_transaction_read_only=on"})


db._engine = _read_only_engine
db.use_database(DATABASE)

from igneous import llm, mcp_server  # noqa: E402
from igneous.config import settings  # noqa: E402


def call(tool: str, args: dict) -> dict:
    r = asyncio.run(mcp_server.server.call_tool(tool, args))
    body = r.content[0].text
    return {"tool": tool, "args": args, "is_error": bool(r.is_error),
            "answer": body if r.is_error else json.loads(body)}


FACTS = {
    "records": "SELECT count(*) FROM source_items",
    "records_by_source": "SELECT source, count(*) FROM source_items GROUP BY 1 ORDER BY 1",
}


def facts(s, calls: list) -> dict:
    """Read-only context for the figure's provenance: the database's size, and what each node id in the calls is,
    with the stored links between the call's two nodes and how many evidence records each stores."""
    ids = sorted({v for _, args in calls for v in args.values() if isinstance(v, int)})
    out = {"records": s.execute(text(FACTS["records"])).scalar(),
           "records_by_source": dict(s.execute(text(FACTS["records_by_source"])).all()),
           "queries": dict(FACTS)}
    out["nodes"] = [dict(r) for r in s.execute(text(
        "SELECT id, type, name, props->>'named_from' AS named_from FROM nodes WHERE id = ANY(:i) ORDER BY id"),
        {"i": ids}).mappings()]
    out["links"] = [dict(r) for r in s.execute(text(
        "SELECT e.id, e.src, e.dst, e.type, e.extractor, e.props->>'role' AS role, "
        "(SELECT count(*) FROM edge_evidence ev WHERE ev.edge_id = e.id) AS evidence_rows "
        "FROM edges e WHERE e.src = ANY(:i) AND e.dst = ANY(:i) ORDER BY e.id"), {"i": ids}).mappings()]
    out["queries"]["nodes"] = "SELECT id, type, name, props->>'named_from' FROM nodes WHERE id = ANY(<call ids>)"
    out["queries"]["links"] = ("SELECT id, src, dst, type, extractor, props->>'role', (evidence rows) FROM edges "
                               "WHERE src = ANY(<call ids>) AND dst = ANY(<call ids>)")
    return out


def main() -> None:
    calls = json.loads(sys.argv[1])
    assert settings.llm_enabled is False
    with db.read_only_session() as s:
        guard = dict(s.execute(text(
            "SELECT current_database() AS database, current_setting('default_transaction_read_only') AS "
            "default_read_only, current_setting('transaction_read_only') AS transaction_read_only, "
            "(SELECT version_num FROM alembic_version) AS migration, (SELECT max(version) FROM graph_version) AS "
            "graph_version")).mappings().one())
        context = facts(s, calls)
    assert guard["database"] == DATABASE and guard["default_read_only"] == "on" == guard["transaction_read_only"]
    out = {"settings": {"IGNEOUS_LLM_SOURCES": settings.llm_sources, "IGNEOUS_LLM_ENABLED": settings.llm_enabled,
                        "IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED": settings.local_sources_model_enabled,
                        "allowed_sources": sorted(llm.allowed_sources())},
           "session": guard, "schema_status": db.schema_status(), "facts": context,
           "calls": [call(tool, args) for tool, args in calls]}
    json.dump(out, sys.stdout, ensure_ascii=False, default=str)


if __name__ == "__main__":
    main()
