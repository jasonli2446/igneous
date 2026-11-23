"""An MCP client's agent writing to the graph, for the tests of the write tools (test_facts.py) and of what every
tool discloses (test_mcp_policy.py)."""
import asyncio
import json

import pytest
from mcp import Client
from mcp_types import Implementation
from sqlalchemy import text

from igneous import mcp_server
from igneous.config import settings
from igneous.db import SessionLocal


@pytest.fixture
def writes(monkeypatch):
    """The server with writes on (IGNEOUS_MCP_WRITE)."""
    monkeypatch.setattr(settings, "mcp_write", True)
    mcp_server.serve_writes(True)
    yield
    mcp_server.serve_writes(False)


def as_agent(tool: str, agent: str = "claude-code", **args) -> dict:
    """`tool` called through the protocol by a client that calls itself `agent`, as Claude Code does: the answer, or
    {"error": its message}."""
    async def call():
        async with Client(mcp_server.server, client_info=Implementation(name=agent, version="1")) as c:
            result = await c.call_tool(tool, args)
            body = result.content[0].text
            return {"error": body} if result.is_error else json.loads(body)
    return asyncio.run(call())


def facts_recorded() -> list[tuple]:
    with SessionLocal() as s:
        return [tuple(r) for r in s.execute(text("""SELECT node_keys, value, data->>'by' FROM overrides
                                                    WHERE op = 'link' ORDER BY id"""))]
