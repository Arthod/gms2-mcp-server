# GameMaker MCP server

A Python MCP server for inspecting and editing GameMaker project files. It lets an MCP client create sprites, scripts, objects, and rooms; edit GML; and place room instances. The server edits `.yyp`, `.yy`, `.gml`, and PNG files directly. It does not require the GameMaker IDE to be open.

**Status:** pre-release (`0.1.0`). The supported edit surface is deliberately narrower than GameMaker's full asset model. See [the release review](docs/release-review.md) for gaps and release gates.

## Install and connect

Requires Python 3.10 or newer and a local GameMaker project. From this repository:

```sh
python -m pip install -e .
```

Configure your MCP client to launch the server over stdio. For clients with a JSON server configuration, the entry is typically:

```json
{
  "mcpServers": {
    "gamemaker": {
      "command": "gms2-mcp"
    }
  }
}
```

If `gms2-mcp` is not on the client's `PATH`, use the absolute path to the installed executable. The server has no network listener and writes no protocol messages to stdout outside MCP.

Every tool takes `project_file`: an absolute path to an existing `.yyp` file, for example `D:/Games/MyGame/MyGame.yyp`. Paths to GML files are relative to that project's directory. Sprite image inputs can be absolute paths outside the project; imported pixels are copied into the project. Keep the project under version control and commit or back up before a large edit.

## Tools

| Area | Tools | Scope |
| --- | --- | --- |
| Inspect | `list_resources`, `get_resource`, `validate_project` | List/read resource metadata and check linked files. |
| GML | `read_gml`, `read_gml_batch`, `replace_gml`, `replace_gml_batch` | Read or replace exact source snippets. Batch replacement supports `dry_run=true`. |
| Scripts | `create_script`, `set_script_code` | Create an empty script, then write or replace its GML separately. |
| Sprites | `create_sprite`, `create_sprite_from_sheet`, `create_sprite_from_region`, `create_sprites_from_regions`, `inspect_sprite`, `set_sprite_origin`, `replace_sprite_frames`, `set_sprite_playback_speed`, `resize_sprite` | Import PNG frames or atlas regions, inspect dimensions, set origin or playback speed, or update frames. |
| Objects | `create_object`, `set_object_sprite`, `create_object_event`, `set_object_event_code`, `remove_object_event` | Create an empty object, add events, and replace code in existing events. Removal currently supports Draw and Draw GUI. |
| Resource names | `find_resource_references`, `preview_resource_renames`, `rename_resources` | Find exact name text, preview every directory move and text diff, then rename sprites or objects. `rename_resources` also supports `dry_run`. |
| Asset groups | `list_asset_groups`, `create_asset_group`, `move_resource_to_group`, `delete_empty_asset_group` | Inspect groups, create one child group, move one resource to an existing group, or remove an empty group. Resource files stay in place. |
| Rooms | `create_room_from_layout`, `set_start_room`, `set_room_background`, `set_room_background_properties`, `list_instances`, `place_instance`, `move_instance` | Copy room settings and layer structure without content, choose a named background layer and sprite, change its display settings, and manage instances. |

Tools are annotated as read or write operations for MCP clients. These hints describe effects; they are not an access-control boundary.

### Typical workflow

1. Call `list_resources` and `validate_project` to understand the project.
2. Use `get_resource`, `inspect_sprite`, and `read_gml_batch` for relevant assets.
3. Create or edit assets. For precise code changes, use `replace_gml_batch` with `dry_run=true`, then repeat with `dry_run=false`.
4. Call `validate_project` again, open the project in GameMaker, and compile/run it. The validator checks project structure and linked files, not GML syntax or runtime behavior.

`replace_gml` requires exactly one match for `old`; it rejects missing or ambiguous snippets. Batch edits are validated before writing and restore earlier files if a later filesystem write fails. This is best-effort rollback, not an operating-system transaction or concurrent-edit lock. Avoid editing the same project simultaneously in GameMaker and the MCP client.

### Sprite and room details

- PNG frames in a `create_sprite` call must have the same size. Every sprite creation tool requires an explicit `fps`. New sprites use a centered origin; call `set_sprite_origin` afterward for a custom pivot. `target_width` and `target_height` resize with nearest-neighbor sampling; `trim_transparent` applies one shared crop across frames. `create_sprite_from_sheet` imports 1–32 cells in row-major order.
- `create_sprite_from_region` crops one atlas rectangle (`left`, `top`, `width`, `height`) into an independent sprite. It accepts the same optional trimming and target dimensions as other sprite imports.
  - `create_sprites_from_regions` imports several named rectangles from one atlas with one source read. Pass `regions` as objects containing `name`, `left`, `top`, `width`, and `height`. It validates the entire list before adding sprites and accepts the same optional trimming and target dimensions. Set custom origins separately with `set_sprite_origin`.
- `set_sprite_origin` uses native pixel coordinates. `resize_sprite` changes both PNG and metadata dimensions. `replace_sprite_frames` preserves the sprite's playback speed, Asset Browser group, image layer, and other settings while replacing frame IDs; origins and bounds scale if dimensions change. It currently requires one image layer and one sprite frames track. Use `set_sprite_playback_speed` separately to change FPS.
- Asset group paths use GameMaker's `folders/...yy` form. Call `list_asset_groups` first, then `create_asset_group` with an existing parent path and one group name. `move_resource_to_group` requires an existing group under the resource's own top-level category. It changes Asset Browser metadata, not PNG or resource file paths.
- `create_object` only registers an empty object. Use `set_object_sprite` to choose its appearance, `create_object_event` to add an empty Create, Step, Draw, or Draw GUI event, then `set_object_event_code` to write its GML. Creation rejects existing events; code replacement rejects missing events.
- Before renaming, use `find_resource_references` for one name or `preview_resource_renames` for an old-to-new mapping. The preview and write use the same plan and report per-file unified diffs and resource-directory moves. Matching is textual, so inspect comments and string literals in the preview; dynamically constructed names still need manual edits.
- `create_room_from_layout` copies another room's settings and supported instance/background layer structure, then leaves all instances and background sprites empty. It does not copy placement content. `place_instance` requires the exact name of an existing instance layer; inspect the room metadata with `get_resource` first.
- `set_room_background` assigns a sprite to the named background layer without changing stretch or colour. Use `set_room_background_properties` to change either setting explicitly; `colour` is GameMaker's unsigned colour integer.
- `validate_project` checks resource metadata references, script GML, supported object-event GML, and sprite frame/layer PNG dimensions. It reports issues without changing files.

### Layered character art

For equipment that changes at runtime, import body parts and wearables as separate transparent sprites. `create_sprite` can downscale large source art with nearest-neighbor sampling; use `inspect_sprite` to check visible bounds after import, and `set_sprite_origin` to place each pivot at its joint or grip. Store item identity separately from sprite placement so one loadout drives both combat rules and rendering. Compile and inspect the result in GameMaker after changing offsets or scale.

For larger gear sets, `create_sprites_from_regions` imports an atlas into independently editable low-resolution sprites. Keep the source atlas alongside the project, use one consistent sprite canvas, and define joint pivots in one shared rig. Call that rig from every game view that shows the character; market icons can remain separate from wearable art. This avoids duplicating equipment offsets across room, UI, and battle code.

For procedural character motion, model shoulders, elbows, hips, knees, wrists, and ankles in one shared rig. Animate joint angles and planted foot targets from gameplay state; solve two-bone legs toward the feet. Calibrate each sprite's proximal pivot and painted distal endpoint against the rig's bone length and angle. Neutral, straight limb art rotates more reliably than art with a bend painted into it; matching bracers and greaves need the same neutral pose. A mathematically connected skeleton can still show visible gaps when the art leans within its canvas. Measure the painted ends before adding overlap: excess limb stretch makes elbows and knees bulky, while too little can detach hands during attacks. Tune draw length and wrist position together, and keep gear origins matched to the underlying limb. Draw gear from those same joints in back-to-front order. Compute weapon tips and shield contact from the rig geometry too, so hit checks and effects follow the visible action. Keep moving foot targets within the reach of their own hips, and capture actual game frames to check facing, elbow and knee overlap, foot orientation, attack timing, guard position, and pixel alignment. The sample Gladiatora project documents a complete implementation in its `docs/fighter_art.md`.

When a rig looks wrong, prototype it with the actual imported sprites and origins before changing GML constants. Render idle, movement, attack, and both facings at a larger preview scale; compare the visible pose against joint markers. Keep the preview's transform consistent with GameMaker's [`draw_sprite_ext`](https://manual.gamemaker.io/monthly/en/GameMaker_Language/GML_Reference/Drawing/Sprites_And_Tiles/draw_sprite_ext.htm): positive angles rotate counterclockwise, and negative horizontal scale mirrors the art. Validate every face variant at the intended draw scale: heads with different transparent margins may need different scale factors, and their neck pivots should overlap the painted collar. Check each head with and without its helmet overlay. Validate the port with captures from a running game, because a plausible joint diagram can still produce poor silhouettes.

### Persistent game systems

For a new system such as character traits, create one script for the data rules and use `replace_gml_batch` to connect creation, save loading, UI, and gameplay. For alpha games, update the current save format and reject older versions instead of adding migration code. Run `validate_project` and compile the game after the edit; project validation checks linked files but cannot verify GML behavior.

Keep temporary simulation state, such as a fighter's current resolve, on the active object and keep lasting traits in saved campaign data. Put shared reactions in one GML script so both player-controlled and AI-controlled instances use the same rules, then expose a small read function for UI feedback. This makes it easier to inspect the behavior without duplicating combat logic across object events.

### Runtime visual review

For action scenes, inspect the running game at the start, during contact, and after a result. Check that poses, hit timing, equipment placement, feedback, and UI labels agree with the actual rules. A successful compile cannot establish that a scene is readable or enjoyable. GameMaker's [`screen_save`](https://manual.gamemaker.io/lts/en/GameMaker_Language/GML_Reference/Cameras_And_Display/screen_save.htm) can capture frames from a temporary Draw GUI End event; remove capture hooks before committing the project.

## Development

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
```

The implementation lives in `src/gms2_mcp/`. `server.py` defines the MCP surface; `project.py` owns project-file operations; `sprites.py` builds sprite metadata and checks PNGs. Tests use disposable project fixtures. Add a fixture from a different GameMaker version before claiming compatibility with that version.

## Limits and compatibility

This server currently targets the `.yyp`/`.yy` layout represented by its tests and the projects used during development. GameMaker's project format is documented but can change across versions; run `validate_project`, inspect the diff, and compile in the intended IDE/runtime before using an edited project for release. The server does not yet compile or run games, manage sound/font/tileset assets, edit tile or asset layers, or expose every object event. Details and proposed APIs are in [the release review](docs/release-review.md).

GameMaker format references: [Project Format](https://manual.gamemaker.io/lts/en/Additional_Information/Project_Format.htm), [Rooms](https://manual.gamemaker.io/lts/en/Quick_Start_Guide/Rooms.htm), [Object Events](https://manual.gamemaker.io/lts/en/The_Asset_Editors/Object_Properties/Object_Events.htm).
