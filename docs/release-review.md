# Release review

This document tracks the public alpha's limits and the work needed before a stable release. It is not a promise that every GameMaker version or asset type works. GameMaker projects are linked collections of `.yyp`, `.yy`, source, and image files; a structurally valid edit still needs an IDE compile and game test. See GameMaker's [Project Format guide](https://manual.gamemaker.io/lts/en/Additional_Information/Project_Format.htm).

## What the alpha covers

The 81 MCP tools inspect resources, compile with a supplied local Windows Igor runtime, and edit GML, scripts, objects, sprites, sounds, fonts, Asset Browser groups, room layers, instances, placed sprite graphics, room dimensions, camera views, and viewports. Resource deletion has a dependency preview and requires its revision at write time. The API favors explicit steps: creating an object does not assign a sprite or code, and assigning a room background does not change its stretch or colour. Large textual changes can be previewed. Tests exercise project-file operations with disposable fixtures and exercise tool discovery through the MCP SDK.

`validate_project` checks resource metadata, script and supported object-event source files, sprite PNG dimensions, sound source files, room order, instance creation order, and links among supported object, sprite, and room resources. It cannot parse GML, evaluate game behavior, or validate every GameMaker resource. `compile_project` runs Igor and returns its compiler diagnostics; it requires a working local GameMaker installation and does not launch the game. The server has no project-wide lock. Multi-file rollback is best effort if a filesystem failure occurs.

The source currently carries no game-specific runtime behavior. Sprite metadata uses the imported image dimensions rather than a fixed game canvas. Documentation examples use generic resource names.

## GameMaker fixture check

`tests/fixtures/gamemaker_2024_13` is a minimal project-format-2 fixture based on GameMaker IDE 2024.13.1 metadata. It contains one empty room and no game assets. `tests/test_gamemaker_fixture.py` copies it to a temporary directory and exercises sprite import, object creation and events, script GML, font creation, nested Asset Browser groups, room creation and ordering, layer and instance edits, background assignment, and sound import. The test checks the resulting references and runs `validate_project`. It never changes the fixture itself.

To add a real Windows compile to that test, set `GMS2_IGOR_PATH`, `GMS2_RUNTIME_PATH`, and `GMS2_USER_FOLDER` to your local Igor executable, its containing runtime root, and your logged-in GameMaker user folder, then run `python -m pytest tests/test_gamemaker_fixture.py -q`. The compiler check is skipped when those paths are not supplied.

The installed 2024.13.1.242 Igor does not list `Windows Compile` among its commands. Calling it caused `System.Reflection.TargetParameterCountException`; the server now uses `Windows PackageZip` in temporary storage instead. In an October 2026 run, Igor's asset compiler loaded and linked a disposable project edited by the MCP server. That run exposed four required font metadata fields, which the font generator now supplies. The edited fixture with an imported sound also loads and links. Both the edited project and the untouched fixture then stopped at the same account gate: `Reason Code - 0000002A` and `Permission Error : Unable to obtain permission to execute`. Runtime 2024.6.1.208 rejects this newer project format (`IncludedFiles expected`). A successful package build and IDE open remain unverified until the account has Windows target permission.

## Gates before stable release

1. **Version matrix:** the 2024.13.1 fixture and structural edit check are committed. Open and compile it with a compatible IDE/runtime, add more fixture versions, and record the oldest and newest verified versions in the README.
2. **Broader graph validation:** supported room, object, and sprite links now receive structured issue codes. Verify compile diagnostics against successful and failing GameMaker projects from supported runtime versions before treating validation as a release gate.
3. **Safer concurrent edits:** file writes now check their source snapshot, and GML, rename, and deletion previews have revision preconditions. There is no project-wide lock, so the brief interval between the final check and replacement can still race with an IDE save. Document recovery when a Windows file lock or interrupted process prevents rollback.
4. **Sprite replacement recovery:** imports now fully decode and bound source PNGs, stage new files atomically, and report old-frame cleanup that could not finish. Failure tests cover partial staging, metadata writes, locked or changed old files, and non-destructive rejection of multi-layer replacement. A sprite with multiple image layers still needs an explicit replacement contract before this tool can support it; verify the edited fixture in the IDE when account permissions permit.
5. **Package verification:** CI now installs the wheel and source distribution into separate clean environments on Windows and Linux, then checks the installed console entry point, MCP tool discovery, a successful call, and an error response. The local Windows run passed with already installed dependencies because isolated dependency downloads are unavailable here. CI execution and a GameMaker IDE test remain to be confirmed.

## Candidate tool families

Add narrow read tools before writes. Keep operations general and preserve unrelated metadata.

| Family | Why it is useful | Initial scope |
| --- | --- | --- |
| Other room visual assets | Room asset layers support placed sprite graphics. | Add sequence, text, and particle elements when their metadata formats are verified. |
| Tilesets and tile maps | Maps need bounded edits to tile cells. | Inspect a rectangular region and write a bounded region with a dry run. |
| Remaining object events | Collision, alarms, keyboard, mouse, Other, Draw, and async subevents are supported. | Verify Gesture and Pre Create metadata before adding their write operations. |
| Included files | Games often ship JSON data and other files. | List, add, and replace included files with explicit paths and size limits. |
| Resource lifecycle | Preview and guarded deletion cover unused resources. | Expand typed dependency analysis if text matching produces excessive false positives. |

GameMaker format references: [Rooms](https://manual.gamemaker.io/lts/en/Quick_Start_Guide/Rooms.htm), [Object Events](https://manual.gamemaker.io/lts/en/The_Asset_Editors/Object_Properties/Object_Events.htm), and [Asset Browser](https://manual.gamemaker.io/lts/en/Introduction/The_Asset_Browser.htm).
