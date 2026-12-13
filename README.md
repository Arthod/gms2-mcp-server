# GameMaker MCP Server

A local [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server for inspecting and editing GameMaker projects. It edits project metadata, GML, sprites, sounds, fonts, and Included Files without requiring the IDE to stay open. Each tool performs a focused operation that an MCP client can combine with others.

**Status:** `0.1.0` alpha, preparing for its first public release. The server supports a documented subset of GameMaker's project format. It is not affiliated with GameMaker or OpenAI. Use version control, inspect changes, and compile in GameMaker after editing. See [compatibility and known limits](docs/release-review.md).

The [MCP protocol audit](docs/mcp-audit.md) records checked transport, tool, error, and security behavior.

## Install

Requirements: Python 3.10 or newer, a local GameMaker project, and an MCP client that can launch a stdio server.

```sh
git clone https://github.com/Arthod/gms2-mcp-server.git
cd gms2-mcp-server
python -m pip install .
```

Add a stdio server entry to your MCP client. Configuration formats vary, but a typical JSON entry is:

```json
{
  "mcpServers": {
    "gamemaker": {
      "command": "gms2-mcp"
    }
  }
}
```

If the command is not on the client's `PATH`, use the absolute path to its installed executable. The server communicates over stdio; it does not open a network port. Restart the client after changing its server configuration.

Every tool takes `project_file`, the absolute path to an existing `.yyp` file. GML paths are relative to that project's directory. Sprite and Included File sources may be absolute paths outside the project; the server copies them into the project.

## First edit

1. Commit or back up the GameMaker project, then call `list_resources` and `validate_project` with its `.yyp` path.
2. Use `get_resource`, `read_gml`, `list_asset_groups`, and `list_instances` to inspect relevant files.
3. Make small edits. For GML, call `replace_gml_batch` with `dry_run=true`, then pass its `revision` as `expected_revision` when applying the same edits. To create an object, call `create_object`, then `set_object_sprite`, `create_object_event`, and `set_object_event_code` as needed.
4. Call `validate_project` again, inspect the Git diff, and use `compile_project` with an installed Igor runtime to check compiler diagnostics. Play-test in GameMaker separately. Structural validation does **not** check GML syntax or gameplay.

The server does not decide game mechanics or generate art. An MCP client can use these tools to implement those choices in a project.

`validate_project` returns issues with a stable `code`, the owning `resource`, the metadata `path`, and a `message`. Broken references also include `field` to locate the exact link. It checks resource files, room order (including nested room groups), room layer, instance, and placed-sprite names, instance creation order, object sprites and collision targets, room instances, placed sprites, backgrounds, and camera follow targets. It does not parse GML or replace an IDE build.

## Tool catalog

| Area | Tools | What they do |
| --- | --- | --- |
| Project inspection | `list_resources`, `get_resource`, `validate_project` | Read resource metadata and check linked files and resource references. |
| Included Files | `list_included_files`, `inspect_included_file`, `read_included_text`, `add_included_file`, `preview_included_file_replacement`, `replace_included_file` | Inspect, import, and replace files under `datafiles/`. |
| Build diagnostics | `compile_project` | Compile with an explicitly selected local Igor runtime and return structured errors plus build output. It does not launch the game. |
| GML | `read_gml`, `replace_gml`, `replace_gml_batch` | Read code or replace exact snippets; related edits support a dry run and one guarded write. |
| Scripts and objects | `create_script`, `set_script_code`, `create_object`, `set_object_sprite`, `set_object_collision_sprite`, `set_object_parent`, `create_object_variable`, `set_object_variable_default` | Edit scripts, assign display and collision sprites, set object parents, and define object variables. |
| Object events | `list_object_events`, `create_object_event`, `set_object_event_code`, `remove_object_event` | List, add, edit, or remove supported events independently. |
| Sprites | `create_sprite`, `create_sprite_from_sheet`, `create_sprite_from_region`, `inspect_sprite`, `set_sprite_origin`, `set_sprite_collision_mask`, `replace_sprite_frames`, `set_sprite_playback_speed`, `resize_sprite` | Import PNGs and edit sprite size, origin, playback, and collision masks. |
| Tile maps | `inspect_tileset`, `create_tileset`, `create_tile_layer`, `read_tile_region`, `preview_tile_region`, `write_tile_region` | Create plain tile sets and tile layers; read, preview, and edit bounded cell regions. |
| Sounds | `create_sound`, `inspect_sound`, `replace_sound_file`, `set_sound_volume`, `set_sound_playback_mode`, `set_sound_audio_group` | Import WAV, MP3, or OGG Vorbis; inspect sources and edit playback settings. |
| Fonts | `create_font`, `inspect_font`, `set_font_family`, `set_font_size`, `set_font_style`, `set_font_antialiasing`, `set_font_character_ranges`, `set_font_texture_group` | Create and edit font resource settings and Unicode ranges. |
| Asset Browser | `list_asset_groups`, `create_asset_group`, `move_resource_to_group`, `delete_empty_asset_group` | Manage nested Asset Browser groups without moving resource files. |
| Resource lifecycle | `find_resource_references`, `preview_resource_renames`, `rename_resources`, `preview_resource_deletion`, `delete_resource` | Inspect references, preview renames or deletion, and remove an unused resource. |
| Rooms and layers | `create_room_from_layout`, `set_start_room`, `list_room_layers`, `create_room_layer`, `delete_empty_room_layer`, `set_room_layer_depth`, `set_room_layer_visibility`, `set_room_background`, `set_room_background_properties` | Create rooms and edit their layers. |
| Room setup | `set_room_creation_code`, `set_instance_creation_code`, `move_instance_in_creation_order` | Edit startup GML and instance creation order. |
| Room instances | `list_instances`, `place_instance`, `move_instance`, `set_instance_scale`, `set_instance_rotation`, `move_instance_to_layer`, `remove_instance` | Place and edit object instances. |
| Room graphics | `list_sprite_elements`, `place_sprite_element`, `move_sprite_element`, `set_sprite_element_scale`, `set_sprite_element_rotation`, `move_sprite_element_to_layer`, `remove_sprite_element` | Place and edit decorative sprites. |
| Room cameras | `get_room_camera_settings`, `set_room_size`, `set_room_viewports_enabled`, `set_room_viewport_background_clear`, `set_room_display_buffer_clear`, `set_room_viewport_visibility`, `set_room_camera_view`, `set_room_viewport_rect`, `set_room_camera_follow_target`, `set_room_camera_follow_settings` | Inspect and edit room dimensions, camera views, viewport display, and object following. |

### Important behavior

- `create_room_from_layout` copies supported settings and layer structure. The new room starts with empty layers and no creation code.
- Sprite creation requires an explicit FPS. Imported sprites start with centered origins. PNG frames must share a size; sheet dimensions must divide evenly into their grid, and frames are imported row-major. Transparent trimming uses one shared crop. Resizing uses nearest-neighbor sampling.
- Sprite imports fully decode PNGs before publishing them and limit source and output frames to 32 million decoded pixels. Resizing uses the same output limit. `replace_sprite_frames` supports sprites with one image layer; a sprite with multiple layers is rejected without changing it. Replacement stages new frame files before switching metadata. If old files are locked or changed during cleanup, the result lists them in `cleanup_pending`; the new frames remain active.
- Tile sets use a single-frame sprite arranged in equal-size cells. When replacing its art, keep one frame and the original dimensions. Tile values include GameMaker's transform bits; index 0 is empty. Tile maps are limited to 262144 cells, and reads or writes to 4096 cells per call. Preview a tile region and pass its `revision` to `write_tile_region` to reject intervening room edits. Animated tiles, auto-tiles, custom spacing, and tile set resizing are not yet supported.
- Sound imports accept WAV, MP3, and OGG Vorbis files up to 256 MiB. `create_sound` uses GameMaker's default audio group, full volume, and uncompressed playback; use the separate setters to choose another mode or group. Playback modes are `uncompressed`, `compressed`, `uncompress_on_load`, and `streamed`. Streamed audio must use `audiogroup_default`. `replace_sound_file` preserves settings, updates duration, and reports old files it could not safely remove in `cleanup_pending`.
- Font creation requires a font family installed on the machine running GameMaker. New fonts include printable ASCII and a missing-glyph character. Font tools edit source settings and request bitmap regeneration; GameMaker generates the glyph atlas. After editing an existing font, regenerate it in the Font Editor if its cached texture has not updated. Character ranges use inclusive Unicode code points (for example, `[{"lower": 32, "upper": 126}]`).
- Included File paths are relative to `datafiles/` (for example, `config/rules.json`), may be nested, and use portable letters, digits, underscores, hyphens, and periods. Imports and replacements are limited to 32 MiB; `read_included_text` accepts UTF-8 files up to 128 KiB. `add_included_file` copies the source and registers it for all build targets. To replace one, call `preview_included_file_replacement` and pass its `revision` to `replace_included_file`; the revision covers project metadata, existing bytes, and replacement bytes. Existing export masks are preserved. Binary files can be inspected by size and SHA-256 but are not returned through MCP.
- `replace_gml` requires exactly one match. Batch edits validate all replacements before writing and attempt rollback if a later write fails. Pass the dry run's `revision` as `expected_revision` to reject an intervening edit, even when the old snippet still matches.
- `preview_resource_renames` shows the same file and directory plan used by `rename_resources`, including collision event filenames that follow an object rename. Pass its `revision` as `expected_revision` when applying the rename. Renaming replaces matching identifier text, including comments and string literals; inspect the preview. Dynamically constructed names need manual review.
- `preview_resource_deletion` lists the files that would be removed and any detected name or path references in project metadata and text files. Remove the reported references, preview again, and pass its `revision` as the required `expected_revision` to `delete_resource`. The final room cannot be deleted. The scan conservatively blocks comments and string literals containing the asset name; dynamically constructed references may still need manual review. Deletion checks that it introduces no new structural validation issues.
- Deletion moves the asset directory aside while updating the project. If Windows prevents cleanup afterward, the error names the staged directory; the asset has already been removed from the project, and you can delete that staged directory after closing the process holding it.
- `set_room_background` preserves display settings. Use `set_room_background_properties` to change stretch or colour explicitly. `place_instance` requires an instance layer; `place_sprite_element` requires an asset layer. Layers may be nested; deleting a layer requires it to be empty.
- Room camera tools use view indexes 0–7. Enabling viewports and making an individual viewport visible are separate edits. Camera view coordinates describe the room area seen; viewport coordinates describe where it appears in the window. Inherited settings must be changed in the parent room.
- Tool annotations describe read and write effects to MCP clients, and output schemas let clients consume structured results. Annotations do not restrict filesystem access.

### Object inheritance and collision masks

- Use `set_object_collision_sprite` to assign a separate sprite for collisions. Pass `null` to use the object's display sprite for collisions again.

- Use `set_object_parent` with an existing object name or `null` to clear the parent. The tool rejects inheritance cycles and changes that would leave the edited object's inherited variable overrides without a parent definition.
- Use `create_object_variable` to define a variable and `set_object_variable_default` to change its value while keeping its type and editor options. Supported types are `real`, `integer`, `string`, `boolean`, `expression`, `asset`, and `colour`. Pass strings as plain text, expressions as GML text, assets by resource name (or `"-1"` for no asset), and colours as `"$RRGGBBAA"`. Use `get_resource` to inspect definitions. Edit list variables and inherited overrides in GameMaker.
- Use `set_sprite_collision_mask` on a bitmap sprite with `automatic`, `full_image`, or `manual` bounds. Manual bounds are inclusive sprite pixels in `[left, top, right, bottom]` order. Automatic bounds enclose pixels above the alpha tolerance across all frames. Supported shapes are `rectangle`, `rotated_rectangle`, `ellipse`, `diamond`, `precise`, and `precise_per_frame`. Omitting tolerance retains the sprite's current value.

### Room setup

- Pass `null` to `set_room_background` to clear the sprite while retaining the layer settings. Pass `null` to `set_object_sprite` to clear the display sprite while retaining any separate collision sprite.
- `validate_project` checks that local room and instance creation code references point to existing GML files.

- Pass GML to `set_room_creation_code` or `set_instance_creation_code`, and pass `null` to remove local code. Instance code runs after that instance's Create event. Room code runs after the room's instances have been created. Use `read_gml` with the returned file path to inspect the code. Edit inherited code at its source.
- Use `move_instance_in_creation_order` with two instance names and `before` or `after`. Use `get_resource` to inspect the room's `instanceCreationOrder`. This order controls startup and is independent of layer order.

### Object events

Use `list_object_events` to see an object's current events, subevent numbers, collision targets, and source paths. `create_object_event`, `set_object_event_code`, and `remove_object_event` identify one event with `event_name`, an `event_number` where needed, and `collision_object` only for a Collision event. Create an event before setting its code.

| Event names | `event_number` |
| --- | --- |
| Create, Destroy, Clean Up, Collision | Fixed at 0. Collision also requires an existing target object's name. |
| Step, Draw | Defaults to 0; specify another supported subevent explicitly. `Draw GUI` selects Draw 64. |
| Alarm | 0–11. |
| Keyboard, Key Press, Key Release | GameMaker key code, 0–255; for example, 65 for A. |
| Mouse | 0–11 for local events, 50–58 for global button events, 60–61 for wheel events. |
| Gesture | 0–12 for instance gestures; 64–76 for global gestures. |
| Other, Async | Explicit number from GameMaker's supported Other events; Async accepts the documented asynchronous subevents. |

For example, create `Mouse` event 53 for a global left press, `Gesture` event 64 for a global tap, or `Collision` with `collision_object="obj_enemy"`. The corresponding GML files are `Mouse_53.gml`, `Gesture_64.gml`, and `Collision_obj_enemy.gml`. The server validates known subevent numbers and checks the collision target. Existing events of unknown types remain visible in `list_object_events`. GameMaker's [Gesture Events](https://manual.gamemaker.io/lts/en/The_Asset_Editors/Object_Properties/Gesture_Events.htm) and [event constants](https://manual.gamemaker.io/lts/en/GameMaker_Language/GML_Reference/Asset_Management/Objects/Object_Events/event_perform.htm) describe when each gesture fires. Pre Create is not exposed by these write tools: a type-14 event entry caused the tested 2024.13 asset compiler to crash during load.

### Compile a project

GameMaker's [command-line build guide](https://manual.gamemaker.io/lts/en/Settings/Building_via_Command_Line.htm) documents Igor's Windows build commands. `compile_project` uses `Windows PackageZip` because installed runtimes may not provide the documented `Windows Compile` command. Supply the `.yyp` file, `Igor.exe`, the matching runtime directory, and exactly one GameMaker account folder (`user_folder`) or licence file (`license_file`). The IDE must have been signed in at least once. For example:

```json
{
  "project_file": "C:/games/example/example.yyp",
  "igor_path": "C:/ProgramData/GameMakerStudio2/Cache/runtimes/runtime-VERSION/bin/igor/windows/x64/Igor.exe",
  "runtime_path": "C:/ProgramData/GameMakerStudio2/Cache/runtimes/runtime-VERSION",
  "user_folder": "C:/Users/USER/AppData/Roaming/GameMakerStudio2/USER_ID"
}
```

`compile_project` reports `status` (`success`, `failed`, or `timeout`), Igor's `exit_code`, parsed `diagnostics` with source and line when available, and the last 64 KB of `output`. It detects compiler errors even if Igor exits with code zero. The ZIP and other build files are created in a temporary directory and removed afterward; the game is not launched. Packaging requires the GameMaker account to have permission for the Windows target. In our 2024.13.1 test, `Permission Error` with reason code `0000002A` stopped Igor before GML compilation, so that result did not confirm GML correctness. The timeout defaults to 300 seconds and can be set from 1 to 900 seconds. This tool currently supports local Windows builds only.

## Safety and compatibility

The server writes directly to the files of the project supplied by the caller. Writes check that each file still matches the bytes read for that operation and reject a detected conflict. Preview revisions let you also detect changes between a preview and its write. There is no project-wide lock, so an editor saving in the brief interval between the final check and file replacement can still race; avoid simultaneous saves during large edits. Multi-file rollback is best effort, not an operating-system transaction, and will not overwrite a file changed by another editor after this server wrote it. Restrict which MCP clients and users can call this local server; sprite, sound, and Included File source paths can refer to files outside the project. See [SECURITY.md](SECURITY.md).

Current format checks use a fixture based on GameMaker IDE 2024.13.1. Igor runtime 2024.13.1.242 loaded and linked an edited copy, then stopped at the account's Windows-target permission check before GML compilation or packaging. No successful end-to-end GameMaker build or IDE-open check has been verified yet. A version matrix has **not** been verified, so this release does not promise compatibility with every GMS2 or newer GameMaker version. The server does not run projects. See the [release review](docs/release-review.md) for planned coverage and gates.

GameMaker format references: [Project Format](https://manual.gamemaker.io/lts/en/Additional_Information/Project_Format.htm), [Rooms](https://manual.gamemaker.io/lts/en/Quick_Start_Guide/Rooms.htm), [Object Events](https://manual.gamemaker.io/lts/en/The_Asset_Editors/Object_Properties/Object_Events.htm), and [Fonts](https://manual.gamemaker.io/monthly/en/The_Asset_Editors/Fonts.htm).

## Development and attribution

The server package is in `src/gms2_mcp/`: `server.py` exposes MCP tools, `project.py` owns project operations, `compiler.py` runs Igor, and the other modules handle metadata, sprites, sounds, fonts, tile maps, Included Files, and object events. Tests use disposable project fixtures.

```sh
python -m pip install -e ".[dev]"
ruff check src tests scripts
python -m pytest -q
python -m build
python scripts/verify_release.py dist
```

Contributions are welcome; read [CONTRIBUTING.md](CONTRIBUTING.md). Changes are recorded in [CHANGELOG.md](CHANGELOG.md).

Copyright 2026 Ahmad Mahir Othman. Licensed under [Apache 2.0](LICENSE); see [NOTICE](NOTICE) for attribution. Distributed forks must retain applicable license and NOTICE attribution. Games created with the server do not need to credit the server merely for using its tools.
