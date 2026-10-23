# Release review

This document tracks the public alpha's limits and the work needed before a stable release. It is not a promise that every GameMaker version or asset type works. GameMaker projects are linked collections of `.yyp`, `.yy`, source, and image files; a structurally valid edit still needs an IDE compile and game test. See GameMaker's [Project Format guide](https://manual.gamemaker.io/lts/en/Additional_Information/Project_Format.htm).

## What the alpha covers

The 65 MCP tools inspect resources, compile with a supplied local Windows Igor runtime, and edit GML, scripts, objects, sprites, Asset Browser groups, room layers, instances, placed sprite graphics, room dimensions, camera views, and viewports. The API favors explicit steps: creating an object does not assign a sprite or code, and assigning a room background does not change its stretch or colour. Large textual changes can be previewed. Tests exercise project-file operations with disposable fixtures and exercise tool discovery through the MCP SDK.

`validate_project` checks resource metadata, script and supported object-event source files, and sprite PNG dimensions. It cannot parse GML, evaluate game behavior, or validate every GameMaker resource. `compile_project` runs Igor and returns its compiler diagnostics; it requires a working local GameMaker installation and does not launch the game. The server has no project-wide lock. Multi-file rollback is best effort if a filesystem failure occurs.

The source currently carries no game-specific runtime behavior. Sprite metadata uses the imported image dimensions rather than a fixed game canvas. Documentation examples use generic resource names.

## Gates before stable release

1. **Version matrix:** use committed fixture projects from explicitly named GameMaker IDE/runtime releases. Open and compile each fixture after every supported edit family. Record the oldest and newest verified versions in the README.
2. **Broader graph validation:** check room order, room instance object references, object sprite references, and malformed metadata shapes with actionable issue codes. Verify compile diagnostics against successful and failing GameMaker projects from supported runtime versions before treating them as a release gate.
3. **Safer concurrent edits:** add a project lock or optimistic file-hash precondition. Detect changes made by the IDE between preview and write. Document recovery when a Windows file lock or interrupted process prevents rollback.
4. **Complete sprite replacement recovery:** frame replacement stages new files before switching metadata, but old-frame cleanup and unusual multi-layer projects need more end-to-end testing. Validate imported PNG decoding and cap total decoded pixel work.
5. **Package verification:** test wheel and source distribution installation in clean environments and confirm stdio tool discovery and error behavior on Windows and Linux. CI covers the automated part; a GameMaker IDE test still requires a local runtime.

## Candidate tool families

Add narrow read tools before writes. Keep operations general and preserve unrelated metadata.

| Family | Why it is useful | Initial scope |
| --- | --- | --- |
| Other room visual assets | Room asset layers support placed sprite graphics. | Add sequence, text, and particle elements when their metadata formats are verified. |
| Tilesets and tile maps | Maps need bounded edits to tile cells. | Inspect a rectangular region and write a bounded region with a dry run. |
| Sounds and fonts | Normal games need imported audio and consistent typography. | Create and inspect these resource types with explicit source paths. |
| Remaining object events | Collision, alarms, keyboard, mouse, Other, Draw, and async subevents are supported. | Verify Gesture and Pre Create metadata before adding their write operations. |
| Included files | Games often ship JSON data and other files. | List, add, and replace included files with explicit paths and size limits. |
| Resource lifecycle | Renames cover sprites and objects, but removal can leave references. | Preview dependencies, then delete a resource only when the resulting project is valid. |

GameMaker format references: [Rooms](https://manual.gamemaker.io/lts/en/Quick_Start_Guide/Rooms.htm), [Object Events](https://manual.gamemaker.io/lts/en/The_Asset_Editors/Object_Properties/Object_Events.htm), and [Asset Browser](https://manual.gamemaker.io/lts/en/Introduction/The_Asset_Browser.htm).
