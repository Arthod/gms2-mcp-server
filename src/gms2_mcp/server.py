"""MCP entry point for GameMaker project tools."""

from __future__ import annotations

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from .compiler import compile_project as run_compile
from .project import GameMakerProject

server = MCPServer("gms2-mcp-server")
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
REPLACE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)


@server.tool(annotations=READ_ONLY)
def list_resources(project_file: str, resource_type: str | None = None) -> list[dict[str, str]]:
    """List resources in a GameMaker .yyp project. Type example: GMObject or GMSprite."""
    return GameMakerProject(project_file).list_resources(resource_type)


@server.tool(annotations=READ_ONLY)
def validate_project(project_file: str) -> dict:
    """Find missing resource metadata and inconsistent sprite PNG files."""
    return GameMakerProject(project_file).validate_project()


@server.tool(annotations=WRITE)
def compile_project(
    project_file: str, igor_path: str, runtime_path: str,
    user_folder: str | None = None, license_file: str | None = None,
    timeout_seconds: int = 300,
) -> dict:
    """Compile a Windows project with Igor and return errors; never launch the game."""
    return run_compile(
        project_file, igor_path, runtime_path, user_folder, license_file,
        timeout_seconds,
    )


@server.tool(annotations=READ_ONLY)
def get_resource(project_file: str, name: str) -> dict:
    """Get the metadata for a named GameMaker resource."""
    return GameMakerProject(project_file).get_resource(name)


@server.tool(annotations=REPLACE)
def rename_resources(
    project_file: str, renames: dict[str, str], dry_run: bool = False
) -> dict:
    """Batch rename sprites and objects, updating project links and literal GML references."""
    return GameMakerProject(project_file).rename_resources(renames, dry_run)


@server.tool(annotations=READ_ONLY)
def find_resource_references(project_file: str, name: str) -> list[dict]:
    """Find exact resource-name text in project metadata and GML, including comments."""
    return GameMakerProject(project_file).find_resource_references(name)


@server.tool(annotations=READ_ONLY)
def preview_resource_renames(project_file: str, renames: dict[str, str]) -> dict:
    """Preview the exact text diffs and directory moves for a resource rename."""
    return GameMakerProject(project_file).preview_resource_renames(renames)


@server.tool(annotations=READ_ONLY)
def list_asset_groups(project_file: str) -> list[dict[str, str]]:
    """List Asset Browser groups with their exact folder paths."""
    return GameMakerProject(project_file).list_asset_groups()


@server.tool(annotations=WRITE)
def create_asset_group(project_file: str, parent: str, name: str) -> dict:
    """Create one group below an existing group, using its exact folder path."""
    return GameMakerProject(project_file).create_asset_group(parent, name)


@server.tool(annotations=REPLACE)
def move_resource_to_group(project_file: str, resource_name: str, group_path: str) -> dict:
    """Move one resource to an existing group of the same resource type."""
    return GameMakerProject(project_file).move_resource_to_group(resource_name, group_path)


@server.tool(annotations=REPLACE)
def delete_empty_asset_group(project_file: str, path: str) -> dict:
    """Delete one group after checking that no resources or groups use it."""
    return GameMakerProject(project_file).delete_empty_asset_group(path)


@server.tool(annotations=READ_ONLY)
def inspect_sprite(project_file: str, name: str) -> dict:
    """Report sprite metadata size, actual PNG sizes, and visible pixel bounds."""
    return GameMakerProject(project_file).inspect_sprite(name)


@server.tool(annotations=WRITE)
def set_sprite_origin(project_file: str, name: str, x: int, y: int) -> dict:
    """Set a sprite's origin in native pixel coordinates, such as its map-pin tip."""
    return GameMakerProject(project_file).set_sprite_origin(name, x, y)


@server.tool(annotations=READ_ONLY)
def read_gml(project_file: str, relative_path: str) -> str:
    """Read a .gml source file in a GameMaker project."""
    return GameMakerProject(project_file).read_gml(relative_path)


@server.tool(annotations=READ_ONLY)
def read_gml_batch(project_file: str, relative_paths: list[str]) -> dict[str, str]:
    """Read several GML files in one call, keyed by project-relative path."""
    return GameMakerProject(project_file).read_gml_batch(relative_paths)


@server.tool(annotations=REPLACE)
def replace_gml(project_file: str, relative_path: str, old: str, new: str) -> dict:
    """Replace one exact snippet in an existing GML file without rewriting its metadata."""
    return GameMakerProject(project_file).replace_gml(relative_path, old, new)


@server.tool(annotations=REPLACE)
def replace_gml_batch(
    project_file: str, edits: list[dict[str, str]], dry_run: bool = False
) -> dict:
    """Validate exact GML replacements, optionally without writing files."""
    return GameMakerProject(project_file).replace_gml_batch(edits, dry_run=dry_run)


@server.tool(annotations=WRITE)
def create_script(project_file: str, name: str) -> dict:
    """Create an empty GML script asset; set its code separately."""
    return GameMakerProject(project_file).create_script(name)


@server.tool(annotations=READ_ONLY)
def inspect_font(project_file: str, name: str) -> dict:
    """Inspect font family, size, style, ranges, and bitmap regeneration state."""
    return GameMakerProject(project_file).inspect_font(name)


@server.tool(annotations=WRITE)
def create_font(project_file: str, name: str, family: str, size: float) -> dict:
    """Create a GameMaker font using an installed font family."""
    return GameMakerProject(project_file).create_font(name, family, size)


@server.tool(annotations=REPLACE)
def set_font_family(project_file: str, name: str, family: str) -> dict:
    """Change a font's installed family and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_family(name, family)


@server.tool(annotations=REPLACE)
def set_font_size(project_file: str, name: str, size: float) -> dict:
    """Change a font's point size and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_size(name, size)


@server.tool(annotations=REPLACE)
def set_font_style(project_file: str, name: str, bold: bool, italic: bool) -> dict:
    """Set bold and italic for a font and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_style(name, bold, italic)


@server.tool(annotations=REPLACE)
def set_font_antialiasing(project_file: str, name: str, enabled: bool) -> dict:
    """Set font anti-aliasing and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_antialiasing(name, enabled)


@server.tool(annotations=REPLACE)
def set_font_character_ranges(
    project_file: str, name: str, ranges: list[dict[str, int]],
) -> dict:
    """Replace a font's Unicode ranges and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_character_ranges(name, ranges)


@server.tool(annotations=REPLACE)
def set_font_texture_group(project_file: str, name: str, group_name: str) -> dict:
    """Assign a font to an existing texture group."""
    return GameMakerProject(project_file).set_font_texture_group(name, group_name)


@server.tool(annotations=REPLACE)
def set_script_code(project_file: str, name: str, code: str) -> dict:
    """Replace reusable GML code in an existing script asset."""
    return GameMakerProject(project_file).set_script_code(name, code)


@server.tool(annotations=WRITE)
def create_object(project_file: str, name: str) -> dict:
    """Create an empty object; assign its sprite and events with separate tools."""
    return GameMakerProject(project_file).create_object(name)


@server.tool(annotations=WRITE)
def create_room_from_layout(project_file: str, name: str, template_room_name: str) -> dict:
    """Copy room settings and layers, leaving instances and background sprites empty."""
    return GameMakerProject(project_file).create_room_from_layout(name, template_room_name)


@server.tool(annotations=WRITE)
def set_start_room(project_file: str, room_name: str) -> dict:
    """Make an existing room the first room launched by a GameMaker project."""
    return GameMakerProject(project_file).set_start_room(room_name)


@server.tool(annotations=READ_ONLY)
def get_room_camera_settings(project_file: str, room_name: str) -> dict:
    """Inspect a room's dimensions, viewport settings, and camera views."""
    return GameMakerProject(project_file).get_room_camera_settings(room_name)


@server.tool(annotations=REPLACE)
def set_room_size(project_file: str, room_name: str, width: int, height: int) -> dict:
    """Set room dimensions without resizing camera views or viewports."""
    return GameMakerProject(project_file).set_room_size(room_name, width, height)


@server.tool(annotations=REPLACE)
def set_room_viewports_enabled(project_file: str, room_name: str, enabled: bool) -> dict:
    """Enable or disable the room's viewport system."""
    return GameMakerProject(project_file).set_room_viewports_enabled(room_name, enabled)


@server.tool(annotations=REPLACE)
def set_room_viewport_background_clear(project_file: str, room_name: str, clear: bool) -> dict:
    """Set whether viewports clear transparent areas before drawing."""
    return GameMakerProject(project_file).set_room_viewport_background_clear(room_name, clear)


@server.tool(annotations=REPLACE)
def set_room_display_buffer_clear(project_file: str, room_name: str, clear: bool) -> dict:
    """Set whether empty window areas are cleared each frame."""
    return GameMakerProject(project_file).set_room_display_buffer_clear(room_name, clear)


@server.tool(annotations=REPLACE)
def set_room_viewport_visibility(
    project_file: str, room_name: str, view_index: int, visible: bool,
) -> dict:
    """Set visibility for one of a room's eight viewports."""
    return GameMakerProject(project_file).set_room_viewport_visibility(
        room_name, view_index, visible
    )


@server.tool(annotations=REPLACE)
def set_room_camera_view(
    project_file: str, room_name: str, view_index: int,
    x: int, y: int, width: int, height: int,
) -> dict:
    """Set the room rectangle seen by one camera view."""
    return GameMakerProject(project_file).set_room_camera_view(
        room_name, view_index, x, y, width, height
    )


@server.tool(annotations=REPLACE)
def set_room_viewport_rect(
    project_file: str, room_name: str, view_index: int,
    x: int, y: int, width: int, height: int,
) -> dict:
    """Set where one camera view is displayed in the window."""
    return GameMakerProject(project_file).set_room_viewport_rect(
        room_name, view_index, x, y, width, height
    )


@server.tool(annotations=REPLACE)
def set_room_camera_follow_target(
    project_file: str, room_name: str, view_index: int, object_name: str | None,
) -> dict:
    """Choose or clear the object followed by a camera view."""
    return GameMakerProject(project_file).set_room_camera_follow_target(
        room_name, view_index, object_name
    )


@server.tool(annotations=REPLACE)
def set_room_camera_follow_settings(
    project_file: str, room_name: str, view_index: int,
    horizontal_border: int | None = None, vertical_border: int | None = None,
    horizontal_speed: float | None = None, vertical_speed: float | None = None,
) -> dict:
    """Change supplied follow borders or speeds for one camera view."""
    return GameMakerProject(project_file).set_room_camera_follow_settings(
        room_name, view_index, horizontal_border, vertical_border,
        horizontal_speed, vertical_speed,
    )


@server.tool(annotations=REPLACE)
def set_room_background(
    project_file: str, room_name: str, layer_name: str, sprite_name: str,
) -> dict:
    """Assign a sprite to a named room background layer, preserving display settings."""
    return GameMakerProject(project_file).set_room_background(room_name, layer_name, sprite_name)


@server.tool(annotations=REPLACE)
def set_room_background_properties(
    project_file: str, room_name: str, layer_name: str,
    stretch: bool | None = None, colour: int | None = None,
) -> dict:
    """Set stretch and/or GameMaker colour on one named room background layer."""
    return GameMakerProject(project_file).set_room_background_properties(
        room_name, layer_name, stretch, colour
    )


@server.tool(annotations=READ_ONLY)
def list_room_layers(project_file: str, room_name: str) -> list[dict]:
    """List room layers, including nested layers, depth, and visibility."""
    return GameMakerProject(project_file).list_room_layers(room_name)


@server.tool(annotations=WRITE)
def create_room_layer(
    project_file: str, room_name: str, layer_name: str,
    layer_type: str, depth: int, parent_layer: str | None = None,
) -> dict:
    """Create an empty instance, background, or asset layer in a room."""
    return GameMakerProject(project_file).create_room_layer(
        room_name, layer_name, layer_type, depth, parent_layer
    )


@server.tool(annotations=REPLACE)
def delete_empty_room_layer(project_file: str, room_name: str, layer_name: str) -> dict:
    """Delete a room layer only if it has no content or child layers."""
    return GameMakerProject(project_file).delete_empty_room_layer(room_name, layer_name)


@server.tool(annotations=REPLACE)
def set_room_layer_depth(project_file: str, room_name: str, layer_name: str, depth: int) -> dict:
    """Set one room layer's drawing depth."""
    return GameMakerProject(project_file).set_room_layer_depth(room_name, layer_name, depth)


@server.tool(annotations=REPLACE)
def set_room_layer_visibility(
    project_file: str, room_name: str, layer_name: str, visible: bool,
) -> dict:
    """Set whether one room layer is visible."""
    return GameMakerProject(project_file).set_room_layer_visibility(room_name, layer_name, visible)


@server.tool(annotations=WRITE)
def create_sprite(
    project_file: str, name: str, image_paths: list[str], fps: float,
    target_width: int | None = None, target_height: int | None = None,
    trim_transparent: bool = False,
) -> dict:
    """Import centered PNG frames, optionally trimming and resizing."""
    return GameMakerProject(project_file).create_sprite(
        name, image_paths, fps, target_width, target_height, trim_transparent
    )


@server.tool(annotations=WRITE)
def create_sprite_from_sheet(
    project_file: str, name: str, image_path: str, columns: int, rows: int,
    fps: float, target_width: int | None = None,
    target_height: int | None = None,
    trim_transparent: bool = False,
) -> dict:
    """Import a PNG grid as sprite frames in row-major order."""
    return GameMakerProject(project_file).create_sprite_from_sheet(
        name, image_path, columns, rows, fps, target_width, target_height,
        trim_transparent
    )


@server.tool(annotations=WRITE)
def create_sprite_from_region(
    project_file: str, name: str, image_path: str,
    left: int, top: int, width: int, height: int, fps: float,
    target_width: int | None = None, target_height: int | None = None,
    trim_transparent: bool = False,
) -> dict:
    """Import a rectangular PNG atlas region as one sprite, with optional trimming."""
    return GameMakerProject(project_file).create_sprite_from_region(
        name, image_path, left, top, width, height, fps,
        target_width, target_height, trim_transparent,
    )


@server.tool(annotations=WRITE)
def create_sprites_from_regions(
    project_file: str, image_path: str, regions: list[dict], fps: float,
    target_width: int | None = None, target_height: int | None = None,
    trim_transparent: bool = False,
) -> dict:
    """Import named atlas rectangles as centered sprites with explicit FPS."""
    return GameMakerProject(project_file).create_sprites_from_regions(
        image_path, regions, fps, target_width, target_height, trim_transparent,
    )


@server.tool(annotations=REPLACE)
def replace_sprite_frames(
    project_file: str, name: str, image_paths: list[str],
    trim_transparent: bool = False,
    target_width: int | None = None, target_height: int | None = None,
) -> dict:
    """Replace a sprite's PNG frames while preserving playback and other settings."""
    return GameMakerProject(project_file).replace_sprite_frames(
        name, image_paths, trim_transparent, target_width, target_height
    )


@server.tool(annotations=REPLACE)
def set_sprite_playback_speed(project_file: str, name: str, fps: float) -> dict:
    """Set one sprite's frames-per-second playback speed."""
    return GameMakerProject(project_file).set_sprite_playback_speed(name, fps)


@server.tool(annotations=REPLACE)
def resize_sprite(project_file: str, name: str, width: int, height: int) -> dict:
    """Resize an existing sprite and its layers using crisp nearest-neighbor sampling."""
    return GameMakerProject(project_file).resize_sprite(name, width, height)


@server.tool(annotations=REPLACE)
def set_object_sprite(project_file: str, object_name: str, sprite_name: str) -> dict:
    """Assign a sprite resource to a GameMaker object."""
    return GameMakerProject(project_file).set_object_sprite(object_name, sprite_name)


@server.tool(annotations=WRITE)
def create_object_event(
    project_file: str, object_name: str, event_name: str,
    event_number: int | None = None, collision_object: str | None = None,
) -> dict:
    """Create one event; specify its subevent number or collision target when needed."""
    return GameMakerProject(project_file).create_object_event(
        object_name, event_name, event_number, collision_object
    )


@server.tool(annotations=READ_ONLY)
def list_object_events(project_file: str, object_name: str) -> list[dict]:
    """List an object's events, subevent numbers, collision targets, and GML paths."""
    return GameMakerProject(project_file).list_object_events(object_name)


@server.tool(annotations=REPLACE)
def set_object_event_code(
    project_file: str, object_name: str, event_name: str, code: str,
    event_number: int | None = None, collision_object: str | None = None,
) -> dict:
    """Replace the GML code of an existing object event."""
    return GameMakerProject(project_file).set_object_event_code(
        object_name, event_name, code, event_number, collision_object
    )


@server.tool(annotations=REPLACE)
def remove_object_event(
    project_file: str, object_name: str, event_name: str,
    event_number: int | None = None, collision_object: str | None = None,
) -> dict:
    """Remove one object event and its GML file."""
    return GameMakerProject(project_file).remove_object_event(
        object_name, event_name, event_number, collision_object
    )


@server.tool(annotations=READ_ONLY)
def list_instances(project_file: str, room_name: str) -> list[dict]:
    """List instances in a GameMaker room."""
    return GameMakerProject(project_file).list_instances(room_name)


@server.tool(annotations=WRITE)
def place_instance(
    project_file: str, room_name: str, object_name: str,
    layer_name: str, x: float, y: float,
) -> dict:
    """Place an object instance on one explicitly named room instance layer."""
    return GameMakerProject(project_file).place_instance(room_name, object_name, layer_name, x, y)


@server.tool(annotations=WRITE)
def move_instance(
    project_file: str, room_name: str, instance_name: str, x: float, y: float,
) -> dict:
    """Move an existing room instance."""
    return GameMakerProject(project_file).move_instance(room_name, instance_name, x, y)


@server.tool(annotations=REPLACE)
def set_instance_scale(
    project_file: str, room_name: str, instance_name: str,
    scale_x: float, scale_y: float,
) -> dict:
    """Set both scale axes of one room instance."""
    return GameMakerProject(project_file).set_instance_scale(
        room_name, instance_name, scale_x, scale_y
    )


@server.tool(annotations=REPLACE)
def set_instance_rotation(
    project_file: str, room_name: str, instance_name: str, rotation: float,
) -> dict:
    """Set one room instance's rotation in degrees."""
    return GameMakerProject(project_file).set_instance_rotation(room_name, instance_name, rotation)


@server.tool(annotations=REPLACE)
def move_instance_to_layer(
    project_file: str, room_name: str, instance_name: str, layer_name: str,
) -> dict:
    """Move an instance to another named instance layer."""
    return GameMakerProject(project_file).move_instance_to_layer(room_name, instance_name, layer_name)


@server.tool(annotations=REPLACE)
def remove_instance(project_file: str, room_name: str, instance_name: str) -> dict:
    """Remove one room instance and its creation-order entry."""
    return GameMakerProject(project_file).remove_instance(room_name, instance_name)


@server.tool(annotations=READ_ONLY)
def list_sprite_elements(project_file: str, room_name: str) -> list[dict]:
    """List sprite graphics placed on room asset layers."""
    return GameMakerProject(project_file).list_sprite_elements(room_name)


@server.tool(annotations=WRITE)
def place_sprite_element(
    project_file: str, room_name: str, sprite_name: str,
    layer_name: str, x: float, y: float,
) -> dict:
    """Place an existing sprite on a named room asset layer."""
    return GameMakerProject(project_file).place_sprite_element(
        room_name, sprite_name, layer_name, x, y
    )


@server.tool(annotations=REPLACE)
def move_sprite_element(
    project_file: str, room_name: str, element_name: str, x: float, y: float,
) -> dict:
    """Move a sprite element to new room coordinates."""
    return GameMakerProject(project_file).move_sprite_element(room_name, element_name, x, y)


@server.tool(annotations=REPLACE)
def set_sprite_element_scale(
    project_file: str, room_name: str, element_name: str,
    scale_x: float, scale_y: float,
) -> dict:
    """Set both scale axes of a placed sprite."""
    return GameMakerProject(project_file).set_sprite_element_scale(
        room_name, element_name, scale_x, scale_y
    )


@server.tool(annotations=REPLACE)
def set_sprite_element_rotation(
    project_file: str, room_name: str, element_name: str, rotation: float,
) -> dict:
    """Set a placed sprite's rotation in degrees."""
    return GameMakerProject(project_file).set_sprite_element_rotation(
        room_name, element_name, rotation
    )


@server.tool(annotations=REPLACE)
def move_sprite_element_to_layer(
    project_file: str, room_name: str, element_name: str, layer_name: str,
) -> dict:
    """Move a placed sprite to another named asset layer."""
    return GameMakerProject(project_file).move_sprite_element_to_layer(
        room_name, element_name, layer_name
    )


@server.tool(annotations=REPLACE)
def remove_sprite_element(project_file: str, room_name: str, element_name: str) -> dict:
    """Remove a placed sprite without deleting its sprite resource."""
    return GameMakerProject(project_file).remove_sprite_element(room_name, element_name)


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
