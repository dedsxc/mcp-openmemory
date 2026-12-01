"""Tests for the OpenMemory MCP server (mem0 API mocked with respx)."""

import httpx
import pytest
import respx
from fastmcp import Client
from fastmcp.exceptions import ToolError

from openmemory_mcp import server
from openmemory_mcp.server import config, mcp

BASE = config.base_url
OWNER = config.default_user_id  # in-memory transport has no headers -> default bucket

EXPECTED = {
    "openmemory_search_memory": (True, False, True),
    "openmemory_add_memory": (False, False, False),
    "openmemory_list_memories": (True, False, True),
    "openmemory_delete_memory": (False, True, True),
}


async def test_tools_names_and_annotations():
    async with Client(mcp) as client:
        tools = {t.name: t for t in await client.list_tools()}
    assert set(tools) == set(EXPECTED)
    for name, (read_only, destructive, idempotent) in EXPECTED.items():
        ann = tools[name].annotations
        assert ann.readOnlyHint is read_only, name
        assert ann.destructiveHint is destructive, name
        assert ann.idempotentHint is idempotent, name
        assert ann.openWorldHint is True, name


@respx.mock
async def test_delete_refused_for_other_users_memory():
    respx.get(f"{BASE}/memories/abc").mock(
        return_value=httpx.Response(200, json={"id": "abc", "memory": "x", "user_id": "mallory"})
    )
    delete = respx.delete(f"{BASE}/memories/abc").mock(return_value=httpx.Response(200))
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="does not belong to your identity"):
            await client.call_tool("openmemory_delete_memory", {"memory_id": "abc"})
    assert not delete.called


@respx.mock
async def test_delete_refused_for_other_agent_scope(monkeypatch):
    monkeypatch.setattr(
        server,
        "get_http_headers",
        lambda include_all=False: {"x-mem0-user-id": "kien", "x-mem0-agent-id": "coder"},
    )
    respx.get(f"{BASE}/memories/abc").mock(
        return_value=httpx.Response(
            200, json={"id": "abc", "user_id": "kien", "agent_id": "librechat"}
        )
    )
    delete = respx.delete(f"{BASE}/memories/abc").mock(return_value=httpx.Response(200))
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="does not belong"):
            await client.call_tool("openmemory_delete_memory", {"memory_id": "abc"})
    assert not delete.called


@respx.mock
async def test_delete_allowed_for_own_memory():
    respx.get(f"{BASE}/memories/abc").mock(
        return_value=httpx.Response(200, json={"id": "abc", "memory": "x", "user_id": OWNER})
    )
    delete = respx.delete(f"{BASE}/memories/abc").mock(
        return_value=httpx.Response(200, json={"message": "Memory deleted successfully"})
    )
    async with Client(mcp) as client:
        result = await client.call_tool("openmemory_delete_memory", {"memory_id": "abc"})
    assert delete.called
    assert result.data == {"status": "deleted", "id": "abc"}


@respx.mock
async def test_delete_missing_memory():
    respx.get(f"{BASE}/memories/nope").mock(return_value=httpx.Response(200, json=None))
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="not found"):
            await client.call_tool("openmemory_delete_memory", {"memory_id": "nope"})


@respx.mock
async def test_http_error_is_mapped_to_actionable_tool_error():
    respx.post(f"{BASE}/search").mock(return_value=httpx.Response(401))
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match=r"HTTP 401.*MEM0_API_KEY"):
            await client.call_tool("openmemory_search_memory", {"query": "deploy"})


@respx.mock
async def test_connection_error_is_mapped():
    respx.post(f"{BASE}/search").mock(side_effect=httpx.ConnectError("refused"))
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="Cannot reach mem0"):
            await client.call_tool("openmemory_search_memory", {"query": "deploy"})


@respx.mock
async def test_list_memories_pagination():
    rows = [{"id": str(i), "memory": f"m{i}", "user_id": OWNER} for i in range(5)]
    route = respx.get(f"{BASE}/memories").mock(
        return_value=httpx.Response(200, json={"results": rows})
    )
    async with Client(mcp) as client:
        first = (await client.call_tool("openmemory_list_memories", {"limit": 2})).data
        last = (
            await client.call_tool("openmemory_list_memories", {"limit": 2, "offset": 4})
        ).data
    assert [m["id"] for m in first["results"]] == ["0", "1"]
    assert first["has_more"] is True and first["next_offset"] == 2
    assert [m["id"] for m in last["results"]] == ["4"]
    assert last["has_more"] is False and last["next_offset"] is None
    assert route.calls[0].request.url.params["user_id"] == OWNER


@respx.mock
async def test_list_memories_truncated(monkeypatch):
    monkeypatch.setattr(server, "CHARACTER_LIMIT", 500)
    rows = [{"id": str(i), "memory": "x" * 100, "user_id": OWNER} for i in range(10)]
    respx.get(f"{BASE}/memories").mock(return_value=httpx.Response(200, json={"results": rows}))
    async with Client(mcp) as client:
        data = (await client.call_tool("openmemory_list_memories", {"limit": 10})).data
    assert data["truncated"] is True
    assert data["count"] < 10
    assert data["has_more"] is True and data["next_offset"] == data["count"]
    assert "truncated" in data["truncation_message"]


async def test_input_validation():
    async with Client(mcp) as client:
        with pytest.raises(ToolError):
            await client.call_tool("openmemory_search_memory", {"query": ""})
        with pytest.raises(ToolError):
            await client.call_tool("openmemory_list_memories", {"limit": 101})
