# Changelog

## 0.1.0 (unreleased)

Planned first public alpha of the local GameMaker MCP server.

### Project editing

- Inspect resources and validate project references, room order, asset links, and imported files.
- Read and replace GML; create and edit scripts, objects, events, rooms, layers, instances, cameras, and Asset Browser groups.
- Set object parents, define object variables and edit their defaults, and configure bitmap sprite collision masks.
- Edit room and instance creation code and reorder instances at startup.
- Assign or clear an object's separate collision sprite.
- Clear object display sprites and room background sprites, and detect missing room and instance creation code.
- Recalculate automatic collision bounds from the updated pixels when replacing sprite frames.
- Calculate automatic bounds on sprite import and resize, report object inheritance cycles, and protect inherited instance creation order.
- Reject sprite resizes if metadata changes during processing or the new dimensions would leave Nine Slice settings stale.
- Copy room layouts from rooms with creation code and protect descendant variable overrides during object reparenting.
- Move collision event sources when renaming their target and protect tileset source sprites from incompatible frame edits.
- Preserve line endings when reading GML so multiline snippets can be used in exact replacements.
- Bind GML and tile preview revisions to the requested edits as well as the original files.
- Bind rename and deletion previews to their targets and reject tile edits with stale tileset paths.
- Update Asset Browser ordering on renames and include tileset metadata in tile preview revisions.
- Bind Included File previews to their targets, preserve numeric sprite dimensions during resize, and reject truncated WAV files.
- Repair or remove events with missing source files, flag duplicate events and invalid room tile indices, and require a ZIP for successful Igor builds.
- Accept compact project arrays, restore missing GML script sources, and protect GML Visual sources from text code setters.
- Import and edit sprites, fonts, sounds, tile maps, and Included Files with focused tools.
- Preview resource renames and deletion, then apply them with revision checks.
- Run a selected local Windows Igor runtime and return build diagnostics without launching the game.

### Reliability and packaging

- Reject detected concurrent edits with source snapshots and preview revisions. Multi-file operations use best-effort rollback.
- Validate imported sprite data and dimensions, sound sources, tile regions, and supported object-event numbers before writing.
- Add MCP effect annotations and structured results, installed-package smoke tests, security guidance, and an Apache 2.0 license.
- Fix room-order handling for nested groups and CI lint findings from the pinned Ruff version.

Compatibility and remaining release checks are documented in the [release review](docs/release-review.md).
