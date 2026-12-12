# Changelog

## Unreleased

- Fixed CI lint findings with the pinned Ruff version, keeping `ValueError` for expected MCP tool errors.
- Validated full sprite PNG data and duplicate room layer, instance, and placed-sprite names; rejected uneven sprite-sheet grids and oversized resized output.
- Simplified tile-region reads and guarded writes to avoid throwaway grids and repeated room decoding; shared room-layer creation checks and removed a fixed tool count from the release smoke test.
- Fixed room-order validation and lifecycle edits for nested room groups; clarified that Igor permission failures do not verify GML.
- Standardized metadata updates across font settings, room camera views, and placed instance and sprite transforms with small shared write helpers.
- Consolidated duplicate room viewport validation and refreshed release and security documentation to match the current tool set.
- Removed repetitive multi-read and multi-sprite imports; use `read_gml` and `create_sprite_from_region` for each independent asset. Resource rename now requires the revision from its separate preview tool.
- Added Gesture support to focused object-event tools, including validation of instance and global subevents and source paths.
- Added Included File listing, inspection, UTF-8 reads, import, and revision-guarded replacement with safe `datafiles/` paths.
- Added plain tile set and tile layer creation, bounded tile-region reads, revision-guarded previews and writes, tile data validation, and room-template support.
- Added WAV, MP3, and OGG Vorbis sound import, inspection, replacement, volume, playback mode, and audio group tools, with source validation and replacement recovery.
- Hardened sprite imports and frame replacement with full PNG decoding, a decoded-pixel limit, atomic staging, and non-destructive cleanup reporting.
- Added required modern GameMaker font metadata fields after an Igor asset-load check; the edited fixture now loads and links before the account permission gate.
- Added dependency previews and revision-guarded deletion for unreferenced resources, including room and Asset Browser order cleanup.
- Added source-snapshot checks and preview revisions to reject detected concurrent edits.
- Consolidated repeated UTF-8 BOM and GameMaker metadata serialization code; removed stale local build and cache artifacts.
- Improved MCP tool errors, structured result schemas, and tool effect annotations; added a protocol audit.
- Added focused font creation, inspection, family, size, style, anti-aliasing, Unicode range, and texture-group tools.
- Added explicit room size, camera view, viewport, and camera-follow inspection and editing tools.
- Added sprite graphics on room asset layers with focused placement, transform, layer move, and removal tools.
- Added focused room layer creation, inspection, depth, visibility, and empty-layer deletion tools, plus instance removal, scaling, rotation, and layer moves.
- Added `compile_project` to run a selected local Windows Igor runtime and return compiler diagnostics without launching the game.
- Added object-event listing and focused editing for collision, alarms, keyboard, mouse, Other, and async events.

## 0.1.0 — public alpha preparation

- Exposed composable MCP tools for GameMaker resources, GML, sprites, rooms, and Asset Browser groups.
- Added exact GML replacement, rename previews, structural project validation, and best-effort rollback for related writes.
- Separated metadata and sprite handling, removed game-specific documentation and sprite-editor defaults, and added release packaging and security guidance.

The first public release does not claim compatibility with every GameMaker version. See [the release review](docs/release-review.md).
