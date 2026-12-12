# Release review

This document tracks verified behavior and remaining release checks. GameMaker projects are linked collections of `.yyp`, `.yy`, source, and image files; a structurally valid edit still needs an IDE compile and game test. See GameMaker's [Project Format guide](https://manual.gamemaker.io/lts/en/Additional_Information/Project_Format.htm).

## What the alpha covers

The [README tool catalog](../README.md#tool-catalog) lists the alpha's project operations. Resource deletion has a dependency preview and requires its revision at write time. The API favors explicit steps: creating an object does not assign a sprite or code, and assigning a room background does not change its stretch or colour. Large textual changes can be previewed. Tests exercise project-file operations with disposable fixtures and exercise tool discovery through the MCP SDK.

`validate_project` checks resource metadata, script and supported object-event source files, sprite PNG data and dimensions, sound source files, room order, duplicate room layer, instance, and placed-sprite names, instance creation order, and links among supported object, sprite, tileset, and room resources. It cannot parse GML, evaluate game behavior, or validate every GameMaker resource. `compile_project` runs Igor and returns its compiler diagnostics; it requires a working local GameMaker installation and does not launch the game. The server has no project-wide lock. Multi-file rollback is best effort if a filesystem failure occurs.

The source currently carries no game-specific runtime behavior. Sprite metadata uses the imported image dimensions rather than a fixed game canvas. Documentation examples use generic resource names.

## GameMaker fixture check

`tests/fixtures/gamemaker_2024_13` is a minimal project-format-2 fixture based on GameMaker IDE 2024.13.1 metadata. It contains one empty room and no game assets. `tests/test_gamemaker_fixture.py` copies it to a temporary directory and exercises sprite import, object creation and events, script GML, font creation, nested Asset Browser groups, room creation and ordering, layer and instance edits, tile set and tile map creation, background assignment, sound import, and Included File registration. The test checks the resulting references and runs `validate_project`. It never changes the fixture itself.

To add a real Windows compile to that test, set `GMS2_IGOR_PATH`, `GMS2_RUNTIME_PATH`, and `GMS2_USER_FOLDER` to your local Igor executable, its containing runtime root, and your logged-in GameMaker user folder, then run `python -m pytest tests/test_gamemaker_fixture.py -q`. The compiler check is skipped when those paths are not supplied.

The installed 2024.13.1.242 Igor does not list `Windows Compile` among its commands. Calling it caused `System.Reflection.TargetParameterCountException`; the server now uses `Windows PackageZip` in temporary storage instead. In an October 2026 run, Igor's asset compiler loaded and linked a disposable project edited by the MCP server. That run exposed four required font metadata fields, which the font generator now supplies. The edited fixture with imported sound, tile set, and tile map assets also loads and links. Both the edited project and the untouched fixture then stopped at the same account gate: `Reason Code - 0000002A` and `Permission Error : Unable to obtain permission to execute`. This verifies asset loading, not GML compilation. Runtime 2024.6.1.208 rejects this newer project format (`IncludedFiles expected`). A successful package build and IDE open remain unverified until the account has Windows target permission.

## Remaining checks

1. **GameMaker build:** open and compile the edited 2024.13.1 fixture in a compatible IDE with Windows target permission. The earlier Igor run verified asset loading but stopped before compiling GML. Add fixture versions and record the verified compatibility range before claiming broader support.
2. **Cross-platform CI:** the full workflow passed locally on Windows with Python 3.14 and clean dependency installs. The last pushed CI run failed on pinned Ruff findings that have since been fixed locally. Rerun the Windows and Linux matrix on Python 3.10 and 3.14 before release.
3. **Validation against real builds:** compare structural issues and compiler diagnostics from successful and failing GameMaker projects. `validate_project` does not replace an IDE build.

## Candidate tool families

Add narrow read tools before writes. Keep operations general and preserve unrelated metadata.

| Family | Why it is useful | Initial scope |
| --- | --- | --- |
| Other room visual assets | Room asset layers support placed sprite graphics. | Add sequence, text, and particle elements when their metadata formats are verified. |
| Object event coverage | Gesture now has focused write coverage alongside the earlier event families. | Pre Create type-14 entries crash the tested 2024.13 asset compiler during load; verify IDE-generated metadata and a compatible runtime before supporting writes. |
| Resource lifecycle | Preview and guarded deletion cover unused resources. | Expand typed dependency analysis if text matching produces excessive false positives. |

GameMaker format references: [Rooms](https://manual.gamemaker.io/lts/en/Quick_Start_Guide/Rooms.htm), [Object Events](https://manual.gamemaker.io/lts/en/The_Asset_Editors/Object_Properties/Object_Events.htm), and [Asset Browser](https://manual.gamemaker.io/lts/en/Introduction/The_Asset_Browser.htm).
