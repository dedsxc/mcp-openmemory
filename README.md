# mcp-openmemory

A [FastMCP](https://github.com/jlowin/fastmcp) server that exposes
[mem0](https://github.com/mem0ai/mem0) long-term memory to MCP clients (e.g. an
AI coding agent) over stateless streamable HTTP.

It is a thin, stateless MCP layer over an **existing** mem0 REST server
(`http://mem0:8000`). It does **not** run its own vector store.

## Tools

| Tool | Purpose |
| --- | --- |
| `openmemory_search_memory(query, limit?)` | Recall memories relevant to a query. Read-only. |
| `openmemory_add_memory(text, role?)` | Store a fact/preference/exchange. |
| `openmemory_list_memories(limit=20, offset=0)` | List your memories, paginated (`has_more`, `next_offset`). Read-only. |
| `openmemory_delete_memory(memory_id)` | Forget one memory by id. Only your own memories. Destructive. |

Large responses are truncated at 25 000 characters (`truncated: true` + message).

## Identity and isolation

The memory bucket (`user_id`) is **never** a tool argument.

It comes from a trusted header injected by the authenticating layer (LiteLLM, LibreChat, Coder).

Optional agent scope: `x-mem0-agent-id`.

HTTP without identity is refused when `MEM0_REQUIRE_IDENTITY=true` (default).

stdio uses `MEM0_DEFAULT_USER_ID`.

`openmemory_delete_memory` fetches the memory first and refuses to delete it if its `user_id` (and `agent_id`, when set) is not the caller's.

## Configuration

Environment variables (prefix `MEM0_`):

| Variable | Default | Description |
| --- | --- | --- |
| `MEM0_MEM0_URL` | `http://mem0:8000` | Base URL of the mem0 REST server |
| `MEM0_API_KEY` | _(none)_ | Admin API key, sent as `X-API-Key` |
| `MEM0_DEFAULT_USER_ID` | `coder-agent` | Bucket for stdio, or HTTP without identity when not required |
| `MEM0_REQUIRE_IDENTITY` | `true` | Refuse HTTP calls without an identity header |
| `MEM0_IDENTITY_HEADER` | `x-mem0-user-id` | Primary trusted identity header |
| `MEM0_IDENTITY_HEADERS` | _(none)_ | Extra identity headers, comma-separated (e.g. `x-coder-owner-id`). First non-empty wins. |
| `MEM0_AGENT_HEADER` | `x-mem0-agent-id` | Optional agent scope header |
| `MEM0_SEARCH_LIMIT` | `5` | Default number of memories per search |
| `MEM0_TIMEOUT` | `10` | HTTP timeout (s) for reads and delete |
| `MEM0_WRITE_TIMEOUT` | `60` | HTTP timeout (s) for add (server-side LLM extraction) |
| `MEM0_SERVER_HOST` | `0.0.0.0` | Bind host |
| `MEM0_SERVER_PORT` | `8000` | Bind port |

## Run

```bash
pip install .
openmemory-mcp-http   # streamable HTTP at http://0.0.0.0:8000/mcp
openmemory-mcp        # stdio
```

## Develop

```bash
pip install '.[dev]'
ruff check .
pytest
```

## Container

Built by the `release-containers` workflow (release-please) to
`ghcr.io/dedsxc/mcp-openmemory:<version>` for `linux/amd64,linux/arm64`.

Runs as UID 1000.
