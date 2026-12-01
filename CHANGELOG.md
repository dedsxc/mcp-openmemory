# Changelog

## [1.0.0](https://github.com/dedsxc/mcp-openmemory/compare/openmemory-mcp-0.3.0...openmemory-mcp-1.0.0) (2026-12-01)


### ⚠ BREAKING CHANGES

* **mcp:** tools renamed search_memory -> openmemory_search_memory, add_memory -> openmemory_add_memory, list_memories -> openmemory_list_memories, delete_memory -> openmemory_delete_memory. search/list now return an object ({results, count, ...}) instead of a list. The openmemory-mcp-sse entry point is removed.

### Features

* **mcp:** owner-checked delete, prefixed tools, pagination and tests ([#13](https://github.com/dedsxc/mcp-openmemory/issues/13)) ([0cd5eca](https://github.com/dedsxc/mcp-openmemory/commit/0cd5ecafee2f77e2cadfb90ee8017c8744d9be9b))

## [0.3.0](https://github.com/dedsxc/mcp-openmemory/compare/openmemory-mcp-0.2.0...openmemory-mcp-0.3.0) (2026-07-19)


### Features

* **mcp:** accept multiple trusted identity headers ([#11](https://github.com/dedsxc/mcp-openmemory/issues/11)) ([3e32d1d](https://github.com/dedsxc/mcp-openmemory/commit/3e32d1dfac905a7def64979500881af53371d915))

## [0.2.0](https://github.com/dedsxc/mcp-openmemory/compare/openmemory-mcp-0.1.0...openmemory-mcp-0.2.0) (2026-07-16)


### Features

* **mcp:** optional agent_id sub-scope from trusted header ([#9](https://github.com/dedsxc/mcp-openmemory/issues/9)) ([01abd8e](https://github.com/dedsxc/mcp-openmemory/commit/01abd8eaa575cb45bc652ccc7cd1b9c265fe9b17))

## [0.1.0](https://github.com/dedsxc/mcp-openmemory/compare/openmemory-mcp-0.0.1...openmemory-mcp-0.1.0) (2026-07-13)


### Features

* **mcp:** derive memory bucket from trusted identity headers ([#7](https://github.com/dedsxc/mcp-openmemory/issues/7)) ([2b933bc](https://github.com/dedsxc/mcp-openmemory/commit/2b933bce279569496c4c3501c83c5e78b8cc2fd7))

## [0.0.1](https://github.com/dedsxc/mcp-openmemory/compare/openmemory-mcp-0.0.1...openmemory-mcp-0.0.1) (2026-07-13)


### Features

* **mcp:** use streamable HTTP transport instead of SSE ([1f500a7](https://github.com/dedsxc/mcp-openmemory/commit/1f500a73e04a4baa00e63810714ef616c34d4cb4))
* mem0-backed OpenMemory MCP server ([2e1cc0e](https://github.com/dedsxc/mcp-openmemory/commit/2e1cc0e07f5b5e688f9f9cad73afde6e60191e1c))
