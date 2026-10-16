# GameMaker MCP server

A Python MCP server for GameMaker projects. It can inspect resources and GML,
create basic objects, sprites, and rooms, and place or move room instances.

## Setup

Requires Python 3.10 or newer. Install from this directory:

```sh
python -m pip install -e .
```

Configure an MCP client to launch `gms2-mcp` over stdio. Each tool takes an
absolute path to the project's `.yyp` file. Available tools are
`list_resources`, `validate_project`, `get_resource`, `inspect_sprite`, `set_sprite_origin`, `read_gml`, `read_gml_batch`, `replace_gml`, `replace_gml_batch`, `create_script`, `set_script_code`, `create_object`,
`create_room`, `set_start_room`, `set_room_background`, `create_sprite`, `create_sprite_from_sheet`,
`replace_sprite_frames`, `resize_sprite`,
`set_object_sprite`, `set_object_event`,
`remove_object_event`, `list_instances`, `place_instance`, and `move_instance`.

The server reads GameMaker metadata with trailing commas and rejects resource
paths that escape the project directory. `create_object` supports optional
Create, Step, Draw, and Draw GUI event code. `place_instance` requires an existing instance
layer in the target room.
`validate_project` checks every project resource reference, including sprite
frame and layer PNG dimensions, and returns issues without changing files.
`replace_gml` changes one exact snippet in a GML file and rejects missing or
ambiguous matches, so small edits leave the rest of the file intact.
`read_gml_batch` reads related scripts and events in one project call.
`replace_gml_batch` validates every requested snippet before writing any file.
It can apply several sequential replacements to the same source file. Set
`dry_run=true` to validate a planned edit without changing project files.
It works on object Draw GUI events as well as scripts, which is useful for
small layout and tooltip fixes.
`create_script` adds a reusable GML script asset, and `set_script_code` replaces
the source of an existing script.
For sprite-based scenes, import PNGs with `create_sprite`, put placement and
hit-testing functions in a script, and update the room controller with
`replace_gml`. The imported sprites keep centered origins and their PNG alpha.
For shared GUI helpers, create a script and call its functions from an object's
Draw GUI event using `set_object_event`. Read pointer coordinates in GUI space
with `device_mouse_x_to_gui` and `device_mouse_y_to_gui` so hover regions match
drawn controls.
`create_room` copies a room's settings and layers. Set `layout_only=true` to
use a populated room as a template while clearing its instances and background sprite.
`set_start_room` moves an existing room to the front of the room order.
`create_sprite` imports same-size PNG frames with a centered origin. Optional
`target_width` and `target_height` resize the imported frames with nearest-neighbor
sampling while leaving the source PNGs unchanged.
`trim_transparent` removes shared transparent padding across frames before
resizing. It uses one crop for all frames so animation alignment stays intact.
`create_sprite_from_sheet` imports up to 32 grid cells in row-major order. It
centers equal-sized crops even when the sheet width or height is not divisible
by the grid, then optionally resizes the frames to native sprite dimensions.
`inspect_sprite` reports the metadata size, PNG size, and visible pixel bounds
of every frame to help diagnose unexpectedly small or empty sprites.
`set_sprite_origin` places a sprite's pivot in native pixels, useful for map
pins, feet, or other anchors that should stay fixed while scaling.
`resize_sprite` changes an existing sprite's actual PNG and metadata dimensions
with nearest-neighbor sampling, preserving frame IDs, layers, and alpha.
`replace_sprite_frames` updates an existing sprite while preserving references to
it. It also accepts trimming and target dimensions.
`set_room_background` stretches a sprite across a room's background layer.
`set_object_event` creates or replaces Create, Step, Draw, and Draw GUI GML events.

Sprite imports preserve the PNG's visual orientation. For a true overhead
sprite, subtract its original facing angle from `point_direction(...)` when
rotating it toward a target; GameMaker uses 0 for right, 90 for up, and 270 for
down. Keep a three-quarter or side-view full-body sprite upright instead:
mirror it with `image_xscale` to face left or right, and use only a small
`image_angle` for movement lean. Rotating that artwork through 90 degrees
makes the character appear to lie on the floor.

When replacing separate idle, attack, and guard sprites, give them the same
canvas dimensions and origin so poses do not jump. Importing with target
dimensions uses nearest-neighbor sampling and keeps the source PNGs intact.
