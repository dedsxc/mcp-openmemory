"""
Main FastMCP server implementation for mem0 long-term memory.

This module wires MCP tools onto an existing mem0 REST server so an agent
can persist and recall memories across sessions.

Tools:
  * openmemory_search_memory  -> recall memories relevant to a query
  * openmemory_add_memory     -> store a message / fact
  * openmemory_list_memories  -> list stored memories (paginated)
  * openmemory_delete_memory  -> forget a single memory by id (owner only)

Memory is isolated per ``user_id`` (a "bucket"). The bucket is NEVER chosen by
the calling LLM: it is derived server-side from trusted HTTP headers injected
by an authenticating layer (LibreChat, LiteLLM). This prevents one app/user
from reading another's memories by simply passing a different user_id.

Resolution (see ``_resolve_user_id``):
  * HTTP transport: the ``user_id`` from the ``x-mem0-user-id`` header.
    Missing identity -> rejected (fail-closed) when ``require_identity`` is
    true.
  * stdio transport (local agent, no HTTP headers): falls back to
    ``default_user_id``.

An optional ``agent_id`` sub-scope is derived the same way from the
``x-mem0-agent-id`` header (see ``_resolve_agent_id``). It narrows a memory
to a specific agent (e.g. koda, holmesgpt, librechat) within a user_id.
When the header is absent, behaviour is unchanged: memories are scoped by
user_id only and ``agent_id`` stays null.

mem0 deletes by id without any user filter, so ``openmemory_delete_memory``
first fetches the memory and checks it belongs to the caller's scope.
"""

import json
from typing import Annotated, Any, Literal
from urllib.parse import quote

import httpx
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from pydantic import Field

from .config import Mem0Config

# Initialize configuration
config = Mem0Config()

# Maximum size (characters of JSON) of a tool response before truncation.
CHARACTER_LIMIT = 25_000

# mem0 caps GET /memories at this many rows (server ALL_MEMORIES_LIMIT).
MEM0_LIST_MAX = 1000

# Create FastMCP server instance
mcp = FastMCP("OpenMemory (mem0)")

READ_ONLY = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": True,
}

MemoryId = Annotated[
    str,
    Field(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="Id of the memory, as returned by openmemory_search_memory "
        "or openmemory_list_memories (e.g. '3f2b8c1e-...').",
    ),
]


def _headers() -> dict[str, str]:
    """Build request headers, including the mem0 admin key when configured."""
    headers = {"content-type": "application/json"}
    if config.api_key:
        headers["X-API-Key"] = config.api_key
    return headers


def _resolve_user_id() -> str:
    """Derive the memory bucket from trusted request context.

    The bucket is taken from HTTP headers set by an authenticating layer and
    is intentionally NOT a tool argument, so the calling LLM cannot target an
    arbitrary user's memory.

    * Over HTTP: the ``user_id`` from the first present identity header
      (``identity_header`` then any ``identity_headers``). If none is present
      and ``require_identity`` is true, the call is rejected.
    * Without an HTTP request (stdio / local agent): falls back to
      ``default_user_id``.

    Raises:
        ToolError: when identity is required but absent.
    """
    # include_all=True so custom x-mem0-* headers are not stripped.
    http_headers = get_http_headers(include_all=True)

    # No HTTP context at all -> stdio/local agent mode.
    if not http_headers:
        return config.default_user_id

    user = ""
    for header in config.identity_header_candidates:
        user = (http_headers.get(header) or "").strip()
        if user:
            break

    if not user:
        if config.require_identity:
            expected = ", ".join(
                f"'{name}'" for name in config.identity_header_candidates
            )
            raise ToolError(
                "Missing identity: this memory server requires one of the "
                f"following headers ({expected}), injected by the "
                "authenticating layer. Refusing to access memory without a "
                "verified user."
            )
        return config.default_user_id

    return user


def _resolve_agent_id() -> str | None:
    """Derive the optional agent scope from a trusted request header.

    Like the user bucket, the agent identity is taken from an HTTP header set
    by the authenticating layer, never from a tool argument. It is optional:
    when absent (no header, or stdio/local agent), memories are scoped by
    user_id only and ``agent_id`` stays null.
    """
    http_headers = get_http_headers(include_all=True)
    if not http_headers:
        return None
    agent = (http_headers.get(config.agent_header.lower()) or "").strip()
    return agent or None


def _http_error(exc: httpx.HTTPStatusError) -> ToolError:
    """Map a mem0 HTTP error to an actionable ToolError."""
    status = exc.response.status_code
    hints = {
        400: "The request was rejected by mem0; check the tool arguments.",
        401: "mem0 rejected the credentials; check MEM0_API_KEY on the MCP server.",
        403: "mem0 denied access; check MEM0_API_KEY permissions.",
        404: "Not found; use openmemory_list_memories to get valid memory ids.",
        422: "mem0 could not validate the request; check the tool arguments.",
        429: "mem0 is rate limiting; wait a few seconds and retry.",
    }
    if status in hints:
        hint = hints[status]
    elif status >= 500:
        hint = "mem0 server error; retry later or check the mem0 server logs."
    else:
        hint = "Unexpected mem0 response; check the tool arguments."
    return ToolError(
        f"mem0 returned HTTP {status} for {exc.request.method} "
        f"{exc.request.url.path}. {hint}"
    )


async def _mem0_request(method: str, path: str, timeout: int, **kwargs: Any) -> Any:
    """Call the mem0 REST API and return the decoded JSON body (or None).

    Raises:
        ToolError: on HTTP errors, timeouts and connection failures, with an
            actionable message instead of a raw httpx exception.
    """
    url = f"{config.base_url}{path}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(method, url, headers=_headers(), **kwargs)
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise _http_error(exc) from exc
    except httpx.TimeoutException as exc:
        raise ToolError(
            f"mem0 did not answer within {timeout}s ({method} {path}). Retry later; "
            "if it keeps failing, raise MEM0_TIMEOUT / MEM0_WRITE_TIMEOUT."
        ) from exc
    except httpx.RequestError as exc:
        raise ToolError(
            f"Cannot reach mem0 at {config.base_url} ({type(exc).__name__}). "
            "Check MEM0_MEM0_URL and that the mem0 server is running."
        ) from exc
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        return None


def _results(data: Any) -> list[dict[str, Any]]:
    """Extract the list of memories from a mem0 response."""
    if isinstance(data, dict):
        return list(data.get("results") or [])
    if isinstance(data, list):
        return data
    return []


def _truncate(payload: dict[str, Any], key: str) -> dict[str, Any]:
    """Drop trailing items of ``payload[key]`` until the JSON fits CHARACTER_LIMIT."""
    if len(json.dumps(payload, default=str)) <= CHARACTER_LIMIT:
        return payload
    items = payload[key]
    original = len(items)
    while items and len(json.dumps(payload, default=str)) > CHARACTER_LIMIT:
        items.pop()
    payload["count"] = len(items)
    payload["truncated"] = True
    payload["truncation_message"] = (
        f"Response truncated from {original} to {len(items)} memories to stay "
        f"under {CHARACTER_LIMIT} characters. Use a smaller 'limit' or a more "
        "specific query."
    )
    return payload


@mcp.tool(name="openmemory_search_memory", annotations=READ_ONLY)
async def search_memory(
    query: Annotated[
        str,
        Field(
            min_length=1,
            max_length=2000,
            description="Natural-language description of what to recall "
            "(e.g. 'preferred deployment tooling').",
        ),
    ],
    limit: Annotated[
        int | None,
        Field(ge=1, le=100, description="Maximum memories to return (default from config)."),
    ] = None,
) -> dict[str, Any]:
    """
    Search long-term memory for entries relevant to a query.

    Call this at the start of a task (or whenever prior context would help)
    to recall what was learned in earlier sessions.

    The memory bucket is determined automatically from your authenticated
    identity; you cannot and need not specify whose memory to read.

    Returns:
        {"results": [...], "count": int}. Each memory has at least ``id`` and
        ``memory`` (the remembered text) plus any relevance ``score``. When the
        response is too large, ``truncated`` and ``truncation_message`` are set.
    """
    filters: dict[str, str] = {"user_id": _resolve_user_id()}
    agent_id = _resolve_agent_id()
    if agent_id:
        filters["agent_id"] = agent_id
    payload = {"query": query, "filters": filters, "limit": limit or config.search_limit}
    data = await _mem0_request("POST", "/search", config.timeout, json=payload)
    results = _results(data)
    return _truncate({"results": results, "count": len(results)}, "results")


@mcp.tool(
    name="openmemory_add_memory",
    annotations={
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": True,
    },
)
async def add_memory(
    text: Annotated[
        str,
        Field(
            min_length=1,
            max_length=20000,
            description="The content to remember (e.g. 'Kien prefers Helm over Kustomize').",
        ),
    ],
    role: Annotated[
        Literal["user", "assistant"],
        Field(description="Message role to attribute the text to."),
    ] = "user",
) -> dict[str, Any]:
    """
    Store a new memory (a fact, preference, or exchange) in long-term memory.

    Use this automatically when you learn something durable about the user or
    project, or on explicit request ("remember that ..."). mem0 runs a
    server-side extraction to decide what is worth keeping, so not every call
    creates a stored entry.

    The memory bucket is determined automatically from your authenticated
    identity; you cannot and need not specify whose memory to write.

    Returns:
        The mem0 response describing what, if anything, was stored.
    """
    payload: dict[str, Any] = {
        "messages": [{"role": role, "content": text}],
        "user_id": _resolve_user_id(),
    }
    agent_id = _resolve_agent_id()
    if agent_id:
        payload["agent_id"] = agent_id
    data = await _mem0_request("POST", "/memories", config.write_timeout, json=payload)
    if isinstance(data, dict):
        return data
    return {"results": _results(data)}


@mcp.tool(name="openmemory_list_memories", annotations=READ_ONLY)
async def list_memories(
    limit: Annotated[int, Field(ge=1, le=100, description="Maximum memories to return.")] = 20,
    offset: Annotated[
        int, Field(ge=0, le=MEM0_LIST_MAX, description="Number of memories to skip.")
    ] = 0,
) -> dict[str, Any]:
    """
    List stored memories for your authenticated identity's bucket (paginated).

    Returns:
        {"results": [...], "count": int, "offset": int, "has_more": bool,
        "next_offset": int | None} plus ``total`` when mem0 reports it. Call
        again with ``offset=next_offset`` while ``has_more`` is true.
    """
    params: dict[str, Any] = {
        "user_id": _resolve_user_id(),
        # Fetch one extra row to know whether another page exists.
        "top_k": min(offset + limit + 1, MEM0_LIST_MAX),
    }
    agent_id = _resolve_agent_id()
    if agent_id:
        params["agent_id"] = agent_id
    data = await _mem0_request("GET", "/memories", config.timeout, params=params)
    rows = _results(data)
    page = rows[offset : offset + limit]
    has_more = len(rows) > offset + limit
    out: dict[str, Any] = {
        "results": page,
        "count": len(page),
        "offset": offset,
        "has_more": has_more,
        "next_offset": offset + len(page) if has_more else None,
    }
    if isinstance(data, dict) and isinstance(data.get("total"), int):
        out["total"] = data["total"]
    out = _truncate(out, "results")
    if out.get("truncated"):
        out["has_more"] = True
        out["next_offset"] = offset + out["count"]
    return out


def _owned_by_caller(memory: dict[str, Any], user_id: str, agent_id: str | None) -> bool:
    """Return True when a mem0 memory belongs to the caller's scope."""
    if memory.get("user_id") != user_id:
        return False
    if agent_id and memory.get("agent_id") != agent_id:
        return False
    return True


@mcp.tool(
    name="openmemory_delete_memory",
    annotations={
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def delete_memory(memory_id: MemoryId) -> dict[str, Any]:
    """
    Delete a single memory by its id. Only memories of your own bucket (and
    agent scope, when set) can be deleted.

    Returns:
        {"status": "deleted", "id": memory_id}.
    """
    user_id = _resolve_user_id()
    agent_id = _resolve_agent_id()
    path = f"/memories/{quote(memory_id, safe='')}"

    # mem0 deletes by id without any user filter: verify ownership first.
    memory = await _mem0_request("GET", path, config.timeout)
    if not isinstance(memory, dict) or not memory.get("id"):
        raise ToolError(
            f"Memory '{memory_id}' not found. Use openmemory_list_memories to get valid ids."
        )
    if not _owned_by_caller(memory, user_id, agent_id):
        raise ToolError(
            f"Refusing to delete memory '{memory_id}': it does not belong to your "
            "identity. Only memories returned by openmemory_search_memory or "
            "openmemory_list_memories for your own bucket can be deleted."
        )

    await _mem0_request("DELETE", path, config.timeout)
    return {"status": "deleted", "id": memory_id}


def main():
    """
    Entry point for the OpenMemory MCP server.

    Runs in stdio mode (for MCP clients like Claude Desktop).
    """
    mcp.run()


def serve_http():
    """
    Start the OpenMemory MCP server in stateless streamable-HTTP mode.

    The server exposes a single endpoint at http://{host}:{port}/mcp.
    Stateless: no session affinity is needed, so it scales horizontally.
    """
    print("🚀 Starting OpenMemory MCP server in streamable-HTTP mode...")
    print(
        f"📡 Server will be available at: "
        f"http://{config.server_host}:{config.server_port}/mcp"
    )
    print(f"🔗 mem0 instance: {config.base_url}")
    print()
    mcp.run(
        transport="http",
        host=config.server_host,
        port=config.server_port,
        stateless_http=True,
    )


if __name__ == "__main__":
    main()
