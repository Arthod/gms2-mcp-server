# Release review: GameMaker MCP API

This review covers the current Python API, file safety, documentation, and missing GameMaker capabilities. It is a release plan, not a claim that all GameMaker versions or resource types are supported. The existing 25 tools remain available.

## Current API assessment

The API has a useful split between inspection, exact GML editing, asset creation, and room placement. Requiring an explicit `.yyp` path on every call keeps requests understandable when several projects are open. Exact-match GML replacement protects surrounding code, and a dry run is available for batches. Project-relative GML paths are checked against directory escape. The sprite tools cover common pixel-art imports without modifying source PNGs.

The main design constraint is that the server edits GameMaker's project files rather than asking the IDE to perform the change. A `.yyp` points to `.yy` resources and related files, so a valid-looking JSON edit can still leave the project unusable if linked files are missing or the format differs from what the server expects. GameMaker itself documents this linked-file model and Project Health checks in its [Project Format guide](https://manual.gamemaker.io/lts/en/Additional_Information/Project_Format.htm). The server therefore needs both structural checks and an actual GameMaker compile gate before a stable release.

## Work completed in this pass

| Area | Change | Remaining limit |
| --- | --- | --- |
| Multi-file writes | GML batch and sprite resize now restore earlier files if a later filesystem write fails. Temporary files have unique names, avoiding collisions between concurrent calls. | Rollback is best effort if the filesystem itself remains broken; there is no concurrent-edit lock. |
| New resources | Script, object, sprite, and room creation removes an unpublished resource directory if creation or project registration fails. | `replace_sprite_frames` and event removal still need an end-to-end staging design. |
| Event writes | Creating an object event writes source and metadata as one rollback group. | Unsupported event kinds remain outside this API. |
| Validation | Missing script GML and the four supported object-event GML files now appear in `validate_project`. | It does not parse GML, check every asset type, or verify runtime behavior. |
| MCP discovery | Tools now advertise read/write effects using MCP tool annotations. | Annotations are advisory, not permission enforcement. |
| Identity | New room instance names use a full UUID rather than eight random hex digits. | Existing projects may contain short names; they remain valid. |
| Documentation | README now explains installation, client setup, tools, workflow, and limits. | Version matrix and release artifacts still need a real IDE test run. |

## Priority 0: gates before a stable release

1. **Compile against a version matrix.** Test at least one current GameMaker release and the oldest version the package claims to support. Keep small committed fixture projects for scripts, objects, sprites with multiple frames/layers, and rooms. After each mutation, open/compile in the matching IDE or runner. The current tests use hand-built metadata and prove only the subset they model. State the exact supported GameMaker versions after this test, rather than promising generic “GMS2” compatibility.
2. **Finish transactional resource replacement.** `replace_sprite_frames` writes new frame files, rewrites metadata, then deletes old files. A failure can leave orphans or a partially cleaned resource. `remove_object_event` similarly removes metadata and file in separate steps. Stage a complete resource directory, validate it, and swap/restore with a recovery manifest. A transaction should report what it changed and whether recovery succeeded.
3. **Expand `validate_project` to the full supported graph.** Check room order entries, room instance object references, instance creation order, object sprite references, and all event source names that the API can write. Validate `.yy` shapes before field access so malformed resources yield issues rather than tracebacks. Include machine-readable issue codes and severity alongside human messages. This is a prerequisite for a dependable compile tool.
4. **Publish a security and concurrency policy.** Paths supplied for GML stay under the project, but imported images may be elsewhere by design. Document this explicitly and decide whether a client-facing allowlist should restrict readable input paths. Add a per-project lock or optimistic file-hash precondition for edits made while GameMaker or another MCP call is saving the same files. MCP annotations are hints and do not enforce filesystem authorization ([MCP tool annotation guidance](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/)).
5. **Package a reproducible release.** Add a chosen license, changelog, supported Python/GameMaker versions, wheel and source-distribution smoke tests, and a clean-environment stdio handshake test. Verify error responses for malformed tool arguments. The MCP spec expects tool execution errors to be returned as tool errors, which should be checked with an actual client ([MCP tools specification](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2026-07-28/server/tools.mdx)).

## Priority 1: tools needed for normal game production

These are proposed additions; existing tools should stay in place. Favor narrow operations that preserve unrelated `.yy` fields, plus a read-only inspection companion for each write tool.

| Proposed tool family | Why it matters | Suggested minimum API |
| --- | --- | --- |
| Build and diagnostics | Structural validation cannot catch GML syntax or missing runtime symbols. | `compile_project(project_file, target, runtime_path?)` returns exit code and parsed diagnostics; `run_project` only after a safe, explicit local executable configuration. Keep stdio stdout clean. |
| Room layers | Current room edits handle instance and background layers only. GameMaker rooms also have tile map, asset, filter/effect, and UI layers ([Rooms guide](https://manual.gamemaker.io/lts/en/Quick_Start_Guide/Rooms.htm)). | `list_room_layers`, `create_room_layer`, `set_layer_properties`, `place_asset`, `move_asset`. Add resource-type validation and support room coordinates/depth. |
| Tilesets and tile maps | Large environments and terrain should use tiles rather than thousands of objects. | `create_tileset`, `set_tilemap_cells`, `get_tilemap_region`, with bounded rectangular edits and a dry run. Document tile encoding by GameMaker version. |
| Sound and fonts | A playable game needs audio and consistent UI typography; these are separate asset types in GameMaker's [Asset Browser](https://manual.gamemaker.io/lts/en/Introduction/The_Asset_Browser.htm). | `create_sound`, `set_sound_properties`, `create_font`, `inspect_font`. Record imported-file provenance and avoid silently copying a font without rights. |
| Object behavior | Four events do not cover collision, alarms, input, room transitions, async events, or animations ([Object Events](https://manual.gamemaker.io/lts/en/The_Asset_Editors/Object_Properties/Object_Events.htm)). | `list_object_events`, broaden `create_object_event` and `set_object_event_code` to validated event types/subtypes, then add `set_object_properties`, `set_object_parent`, `set_instance_properties`, and `set_instance_creation_code`. |
| Included data files | Games commonly need JSON dialogue, balance tables, and other bundled data; GameMaker has an [Included Files](https://manual.gamemaker.io/lts/en/Settings/Included_Files.htm) facility. | `list_included_files`, `add_included_file`, `replace_included_file` with explicit source and target paths and size limits. |
| Resource lifecycle | AI iteration needs rename and removal without dangling references. | `find_resource_references`, `rename_resource`, `remove_resource` with a dry-run dependency report. Do not offer blind deletion. |

For sprites on room asset layers, GameMaker exposes a distinct sprite-element model ([Sprite Elements](https://manual.gamemaker.io/beta/en/GameMaker_Language/GML_Reference/Asset_Management/Rooms/Sprite_Layers/Sprite_Layers.htm)). This should be a separate tool family from `place_instance`: one places visual assets, the other creates object instances with behavior.

## Priority 2: API and implementation quality

- **Batch ergonomics:** add `get_resources(names)`, `inspect_room`, and a project summary that returns counts and room order in one call. Batch reads reduce round trips; avoid returning every large `.yy` file unrequested.
- **Structured results:** return consistent `path`, resource name, changed-file list, and `dry_run` status. Keep existing response fields for compatibility. Add issue codes to validation and concise actionable errors for missing layers, bad resource types, and unsupported formats.
- **Shared metadata handling:** current named lookup rereads the `.yyp` for each lookup within a tool call. A request-scoped project index could eliminate repeated parses while still detecting external edits between calls. Do not use a long-lived cache without invalidation.
- **Bounded asset work:** limit image dimensions, frame count, and total decoded pixels before allocating/resizing images. The current sheet tool limits frames to 32, but other sprite operations need an explicit total-work budget.
- **Preserve source layout:** most append operations retain `.yyp` layout, while `set_start_room` serializes the whole project. Use a targeted room-order edit or a formatter-compatible writer so small changes yield reviewable diffs.
- **Versioned schemas:** keep representative `.yy` fixtures per supported IDE release and centralize version-specific field construction. Preserve unknown fields on edits. Refuse unsupported project versions with a clear error once a reliable version detector exists.
- **MCP tests:** exercise the stdio transport, tool schema, annotations, and tool-error behavior through an MCP client. Unit tests of Python methods are necessary but do not prove that a real agent can discover and call the API.

## Suggested release sequence

1. Finish the Priority 0 safety and compatibility gates on a dedicated release branch.
2. Add a narrow compile/diagnostics tool and room layer inspection; these give the agent feedback for subsequent editing tools.
3. Implement room asset/tile placement and the most-used object event families from actual game tasks.
4. Publish a beta with explicit GameMaker version support and examples, collect projects that fail validation/compile, then tag a stable release after a clean matrix run.
