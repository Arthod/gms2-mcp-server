# MCP protocol audit

Audited against the [MCP 2026-07-28 tools specification](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), the [stdio transport rules](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports), the [Python SDK error guidance](https://py.sdk.modelcontextprotocol.io/servers/handling-errors/), and the [local server security guidance](https://modelcontextprotocol.io/docs/2025-11-25/tutorials/security/security_best_practices). Automated checks ran with Python MCP SDK 2.3.0. This is an implementation review, not a certification of every protocol revision or GameMaker release.

## Verified behavior

- The server uses the Python SDK's stdio transport. A subprocess MCP client test initializes the server, lists tools, calls a tool, and receives a tool error. The server itself does not print to stdout.
- The tools in the [README catalog](../README.md#tool-catalog) have valid, distinct names, descriptions, input schemas, output schemas, and effect annotations. The SDK handles JSON-RPC framing, schema validation, and tool result conversion.
- Expected invalid project paths, resource names, and file access failures become `isError: true` tool results with actionable text. Unexpected exceptions remain SDK-reported crashes without leaking their details to the client.
- Read tools are marked read-only and idempotent. Setters that replace existing values are marked destructive; the deterministic setters also advertise idempotence. Sprite imports and Igor compilation advertise that they reach outside the selected project.
- Each tool call constructs its own project view. There is no hidden project selection or mutable cross-request cache. The SDK runs synchronous handlers on worker threads, so a long compile does not block protocol message handling.

## Scope and remaining limits

- This is a trusted local stdio server. It accepts caller-selected project, sprite, sound, and Included File source paths, and `compile_project` executes a caller-selected local Igor binary. Run it with the filesystem and process privileges you intend to grant. It has no network listener, OAuth flow, or HTTP endpoint; HTTP-specific MCP authorization and Origin rules do not apply. See [Security](../SECURITY.md).
- File edits have no project-wide lock. Writes check the bytes read during an operation; GML, rename, and deletion previews have revision preconditions. A simultaneous IDE save can still race between the final check and replacement. Multi-file operations use best-effort rollback, not a transaction.
- Output schemas for dynamic metadata dictionaries describe an object but do not enumerate every GameMaker field. Large GML reads and rename previews can produce large results; callers should target individual files and preview narrow rename sets. Bounded or paginated output is a future improvement.
- The test suite verifies SDK discovery, stdio exchange, error reporting, and disposable project edits. It does not prove that every asset edit compiles in every GameMaker runtime. The [release review](release-review.md) tracks the version matrix and IDE validation gate.
