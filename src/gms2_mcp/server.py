"""MCP entry point for GameMaker project tools."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .compiler import compile_project as run_compile
from .object_variables import VariableType, VariableValue
from .project import GameMakerProject
from .sprites import MaskMode, MaskShape

server = MCPServer("gms2-mcp-server")
READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)
EXTERNAL_READ = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
REPLACE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False)
SET = ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                      idempotentHint=True, openWorldHint=False)
EXTERNAL_WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                 openWorldHint=True)
EXTERNAL_REPLACE = ToolAnnotations(readOnlyHint=False, destructiveHint=True,
                                   openWorldHint=True)


def project_tool(annotations: ToolAnnotations) -> Callable:
    """Expose expected project and filesystem failures as actionable MCP tool errors."""
    def decorate(fn: Callable) -> Callable:
        @wraps(fn)
        def handled(*args: Any, **kwargs: Any) -> Any:
            try:
                return fn(*args, **kwargs)
            except (ValueError, OSError) as exc:
                raise ToolError(str(exc)) from exc

        return server.tool(annotations=annotations)(handled)

    return decorate


@project_tool(annotations=READ_ONLY)
def list_resources(project_file: str, resource_type: str | None = None) -> list[dict[str, str]]:
    """List resources in a GameMaker .yyp project. Type example: GMObject or GMSprite."""
    return GameMakerProject(project_file).list_resources(resource_type)


@project_tool(annotations=READ_ONLY)
def validate_project(project_file: str) -> dict[str, Any]:
    """Find broken resource links, malformed metadata, and sprite PNG errors."""
    return GameMakerProject(project_file).validate_project()


@project_tool(annotations=EXTERNAL_REPLACE)
def compile_project(
    project_file: str, igor_path: str, runtime_path: str,
    user_folder: str | None = None, license_file: str | None = None,
    timeout_seconds: int = 300,
) -> dict[str, Any]:
    """Compile a Windows project with Igor and return errors; never launch the game."""
    return run_compile(
        project_file, igor_path, runtime_path, user_folder, license_file,
        timeout_seconds,
    )


@project_tool(annotations=READ_ONLY)
def get_resource(project_file: str, name: str) -> dict[str, Any]:
    """Get the metadata for a named GameMaker resource."""
    return GameMakerProject(project_file).get_resource(name)


@project_tool(annotations=READ_ONLY)
def list_included_files(project_file: str) -> list[dict[str, Any]]:
    """List files registered under the project's datafiles directory."""
    return GameMakerProject(project_file).list_included_files()


@project_tool(annotations=READ_ONLY)
def inspect_included_file(project_file: str, relative_path: str) -> dict[str, Any]:
    """Inspect a registered Included File by its path relative to datafiles."""
    return GameMakerProject(project_file).inspect_included_file(relative_path)


@project_tool(annotations=READ_ONLY)
def read_included_text(project_file: str, relative_path: str) -> str:
    """Read up to 128 KiB of UTF-8 text from a registered Included File."""
    return GameMakerProject(project_file).read_included_text(relative_path)


@project_tool(annotations=EXTERNAL_WRITE)
def add_included_file(project_file: str, relative_path: str, source_path: str) -> dict[str, Any]:
    """Copy a source file into datafiles and register it for every build target."""
    return GameMakerProject(project_file).add_included_file(relative_path, source_path)


@project_tool(annotations=EXTERNAL_READ)
def preview_included_file_replacement(
    project_file: str, relative_path: str, source_path: str,
) -> dict[str, Any]:
    """Compare a registered file with a source and return a revision for replacement."""
    return GameMakerProject(project_file).preview_included_file_replacement(
        relative_path, source_path
    )


@project_tool(annotations=EXTERNAL_REPLACE)
def replace_included_file(
    project_file: str, relative_path: str, source_path: str, expected_revision: str,
) -> dict[str, Any]:
    """Replace a registered file only if its previewed revision still matches."""
    return GameMakerProject(project_file).replace_included_file(
        relative_path, source_path, expected_revision
    )


@project_tool(annotations=REPLACE)
def rename_resources(
    project_file: str, renames: dict[str, str], expected_revision: str,
) -> dict[str, Any]:
    """Rename resources; pass preview's revision to reject intervening project edits."""
    return GameMakerProject(project_file).rename_resources(renames, expected_revision)


@project_tool(annotations=READ_ONLY)
def find_resource_references(project_file: str, name: str) -> list[dict]:
    """Find exact resource-name text in project metadata and GML, including comments."""
    return GameMakerProject(project_file).find_resource_references(name)


@project_tool(annotations=READ_ONLY)
def preview_resource_renames(project_file: str, renames: dict[str, str]) -> dict[str, Any]:
    """Preview the exact text diffs and directory moves for a resource rename."""
    return GameMakerProject(project_file).preview_resource_renames(renames)


@project_tool(annotations=READ_ONLY)
def preview_resource_deletion(project_file: str, name: str) -> dict[str, Any]:
    """List asset files and every detected reference that blocks deleting a resource."""
    return GameMakerProject(project_file).preview_resource_deletion(name)


@project_tool(annotations=REPLACE)
def delete_resource(project_file: str, name: str, expected_revision: str) -> dict[str, Any]:
    """Delete an unreferenced resource using the revision from its preview."""
    return GameMakerProject(project_file).delete_resource(name, expected_revision)


@project_tool(annotations=READ_ONLY)
def list_asset_groups(project_file: str) -> list[dict[str, str]]:
    """List Asset Browser groups with their exact folder paths."""
    return GameMakerProject(project_file).list_asset_groups()


@project_tool(annotations=WRITE)
def create_asset_group(project_file: str, parent: str, name: str) -> dict[str, Any]:
    """Create one group below an existing group, using its exact folder path."""
    return GameMakerProject(project_file).create_asset_group(parent, name)


@project_tool(annotations=REPLACE)
def move_resource_to_group(project_file: str, resource_name: str, group_path: str) -> dict[str, Any]:
    """Move one resource to an existing group of the same resource type."""
    return GameMakerProject(project_file).move_resource_to_group(resource_name, group_path)


@project_tool(annotations=REPLACE)
def delete_empty_asset_group(project_file: str, path: str) -> dict[str, Any]:
    """Delete one group after checking that no resources or groups use it."""
    return GameMakerProject(project_file).delete_empty_asset_group(path)


@project_tool(annotations=READ_ONLY)
def inspect_sprite(project_file: str, name: str) -> dict[str, Any]:
    """Report sprite metadata size, actual PNG sizes, and visible pixel bounds."""
    return GameMakerProject(project_file).inspect_sprite(name)


@project_tool(annotations=READ_ONLY)
def inspect_tileset(project_file: str, name: str) -> dict[str, Any]:
    """Inspect a tile set's source sprite, cell dimensions, and tile count."""
    return GameMakerProject(project_file).inspect_tileset(name)


@project_tool(annotations=WRITE)
def create_tileset(
    project_file: str, name: str, sprite_name: str, tile_width: int, tile_height: int,
) -> dict[str, Any]:
    """Create a plain tile set from one grid-aligned sprite frame."""
    return GameMakerProject(project_file).create_tileset(
        name, sprite_name, tile_width, tile_height
    )


@project_tool(annotations=WRITE)
def create_tile_layer(
    project_file: str, room_name: str, layer_name: str,
    tileset_name: str, depth: int, width: int, height: int,
    parent_layer: str | None = None,
) -> dict[str, Any]:
    """Create an empty tile map layer with explicit cell dimensions."""
    return GameMakerProject(project_file).create_tile_layer(
        room_name, layer_name, tileset_name, depth, width, height, parent_layer
    )


@project_tool(annotations=READ_ONLY)
def read_tile_region(
    project_file: str, room_name: str, layer_name: str,
    x: int, y: int, width: int, height: int,
) -> dict[str, Any]:
    """Read up to 4096 raw tile cells from a room layer."""
    return GameMakerProject(project_file).read_tile_region(
        room_name, layer_name, x, y, width, height
    )


@project_tool(annotations=READ_ONLY)
def preview_tile_region(
    project_file: str, room_name: str, layer_name: str,
    x: int, y: int, values: list[list[int]],
) -> dict[str, Any]:
    """Preview a bounded tile rectangle and return a revision for that edit."""
    return GameMakerProject(project_file).preview_tile_region(
        room_name, layer_name, x, y, values
    )


@project_tool(annotations=SET)
def write_tile_region(
    project_file: str, room_name: str, layer_name: str,
    x: int, y: int, values: list[list[int]], expected_revision: str,
) -> dict[str, Any]:
    """Write a previewed tile rectangle if the room, tileset and requested edit still match."""
    return GameMakerProject(project_file).write_tile_region(
        room_name, layer_name, x, y, values, expected_revision
    )


@project_tool(annotations=SET)
def set_sprite_origin(project_file: str, name: str, x: int, y: int) -> dict[str, Any]:
    """Set a sprite's origin in native pixel coordinates, such as its map-pin tip."""
    return GameMakerProject(project_file).set_sprite_origin(name, x, y)


@project_tool(annotations=SET)
def set_sprite_collision_mask(
    project_file: str, name: str, shape: MaskShape, mode: MaskMode,
    bounds: list[int] | None = None, tolerance: int | None = None,
) -> dict[str, Any]:
    """Set a bitmap sprite's mask. Manual bounds are inclusive [left, top, right, bottom]."""
    return GameMakerProject(project_file).set_sprite_collision_mask(name, shape, mode, bounds, tolerance)


@project_tool(annotations=READ_ONLY)
def read_gml(project_file: str, relative_path: str) -> str:
    """Read a .gml source file in a GameMaker project."""
    return GameMakerProject(project_file).read_gml(relative_path)


@project_tool(annotations=REPLACE)
def replace_gml(project_file: str, relative_path: str, old: str, new: str) -> dict[str, Any]:
    """Replace one exact snippet in an existing GML file without rewriting its metadata."""
    return GameMakerProject(project_file).replace_gml(relative_path, old, new)


@project_tool(annotations=REPLACE)
def replace_gml_batch(
    project_file: str, edits: list[dict[str, str]], dry_run: bool = False,
    expected_revision: str | None = None,
) -> dict[str, Any]:
    """Validate exact GML edits; pass dry-run revision to reject intervening edits."""
    return GameMakerProject(project_file).replace_gml_batch(
        edits, dry_run=dry_run, expected_revision=expected_revision
    )


@project_tool(annotations=WRITE)
def create_script(project_file: str, name: str) -> dict[str, Any]:
    """Create an empty GML script asset; set its code separately."""
    return GameMakerProject(project_file).create_script(name)


@project_tool(annotations=READ_ONLY)
def inspect_font(project_file: str, name: str) -> dict[str, Any]:
    """Inspect font family, size, style, ranges, and bitmap regeneration state."""
    return GameMakerProject(project_file).inspect_font(name)


@project_tool(annotations=WRITE)
def create_font(project_file: str, name: str, family: str, size: float) -> dict[str, Any]:
    """Create a GameMaker font using an installed font family."""
    return GameMakerProject(project_file).create_font(name, family, size)


@project_tool(annotations=REPLACE)
def set_font_family(project_file: str, name: str, family: str) -> dict[str, Any]:
    """Change a font's installed family and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_family(name, family)


@project_tool(annotations=REPLACE)
def set_font_size(project_file: str, name: str, size: float) -> dict[str, Any]:
    """Change a font's point size and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_size(name, size)


@project_tool(annotations=REPLACE)
def set_font_style(project_file: str, name: str, bold: bool, italic: bool) -> dict[str, Any]:
    """Set bold and italic for a font and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_style(name, bold, italic)


@project_tool(annotations=REPLACE)
def set_font_antialiasing(project_file: str, name: str, enabled: bool) -> dict[str, Any]:
    """Set font anti-aliasing and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_antialiasing(name, enabled)


@project_tool(annotations=REPLACE)
def set_font_character_ranges(
    project_file: str, name: str, ranges: list[dict[str, int]],
) -> dict[str, Any]:
    """Replace a font's Unicode ranges and request bitmap regeneration."""
    return GameMakerProject(project_file).set_font_character_ranges(name, ranges)


@project_tool(annotations=REPLACE)
def set_font_texture_group(project_file: str, name: str, group_name: str) -> dict[str, Any]:
    """Assign a font to an existing texture group."""
    return GameMakerProject(project_file).set_font_texture_group(name, group_name)


@project_tool(annotations=READ_ONLY)
def inspect_sound(project_file: str, name: str) -> dict[str, Any]:
    """Inspect sound settings, source format, actual duration, and audio channels."""
    return GameMakerProject(project_file).inspect_sound(name)


@project_tool(annotations=EXTERNAL_WRITE)
def create_sound(project_file: str, name: str, source_path: str) -> dict[str, Any]:
    """Import a WAV, MP3, or OGG Vorbis file as a GameMaker sound asset."""
    return GameMakerProject(project_file).create_sound(name, source_path)


@project_tool(annotations=EXTERNAL_REPLACE)
def replace_sound_file(project_file: str, name: str, source_path: str) -> dict[str, Any]:
    """Replace a sound's audio file without changing its playback settings."""
    return GameMakerProject(project_file).replace_sound_file(name, source_path)


@project_tool(annotations=SET)
def set_sound_volume(project_file: str, name: str, volume: float) -> dict[str, Any]:
    """Set a sound's asset-level gain from 0 to 1."""
    return GameMakerProject(project_file).set_sound_volume(name, volume)


@project_tool(annotations=SET)
def set_sound_playback_mode(project_file: str, name: str, mode: str) -> dict[str, Any]:
    """Set uncompressed, compressed, uncompress_on_load, or streamed playback."""
    return GameMakerProject(project_file).set_sound_playback_mode(name, mode)


@project_tool(annotations=SET)
def set_sound_audio_group(project_file: str, name: str, group_name: str) -> dict[str, Any]:
    """Assign a non-streamed sound to an existing GameMaker audio group."""
    return GameMakerProject(project_file).set_sound_audio_group(name, group_name)


@project_tool(annotations=REPLACE)
def set_script_code(project_file: str, name: str, code: str) -> dict[str, Any]:
    """Replace reusable GML code in an existing script asset."""
    return GameMakerProject(project_file).set_script_code(name, code)


@project_tool(annotations=WRITE)
def create_object(project_file: str, name: str) -> dict[str, Any]:
    """Create an empty object; assign its sprite and events with separate tools."""
    return GameMakerProject(project_file).create_object(name)


@project_tool(annotations=WRITE)
def create_room_from_layout(project_file: str, name: str, template_room_name: str) -> dict[str, Any]:
    """Copy room settings and layers without creation code or placed assets."""
    return GameMakerProject(project_file).create_room_from_layout(name, template_room_name)


@project_tool(annotations=SET)
def set_start_room(project_file: str, room_name: str) -> dict[str, Any]:
    """Make an existing room the first room launched by a GameMaker project."""
    return GameMakerProject(project_file).set_start_room(room_name)


@project_tool(annotations=READ_ONLY)
def get_room_camera_settings(project_file: str, room_name: str) -> dict[str, Any]:
    """Inspect a room's dimensions, viewport settings, and camera views."""
    return GameMakerProject(project_file).get_room_camera_settings(room_name)


@project_tool(annotations=REPLACE)
def set_room_size(project_file: str, room_name: str, width: int, height: int) -> dict[str, Any]:
    """Set room dimensions without resizing camera views or viewports."""
    return GameMakerProject(project_file).set_room_size(room_name, width, height)


@project_tool(annotations=REPLACE)
def set_room_viewports_enabled(project_file: str, room_name: str, enabled: bool) -> dict[str, Any]:
    """Enable or disable the room's viewport system."""
    return GameMakerProject(project_file).set_room_viewports_enabled(room_name, enabled)


@project_tool(annotations=REPLACE)
def set_room_viewport_background_clear(project_file: str, room_name: str, clear: bool) -> dict[str, Any]:
    """Set whether viewports clear transparent areas before drawing."""
    return GameMakerProject(project_file).set_room_viewport_background_clear(room_name, clear)


@project_tool(annotations=REPLACE)
def set_room_display_buffer_clear(project_file: str, room_name: str, clear: bool) -> dict[str, Any]:
    """Set whether empty window areas are cleared each frame."""
    return GameMakerProject(project_file).set_room_display_buffer_clear(room_name, clear)


@project_tool(annotations=REPLACE)
def set_room_viewport_visibility(
    project_file: str, room_name: str, view_index: int, visible: bool,
) -> dict[str, Any]:
    """Set visibility for one of a room's eight viewports."""
    return GameMakerProject(project_file).set_room_viewport_visibility(
        room_name, view_index, visible
    )


@project_tool(annotations=REPLACE)
def set_room_camera_view(
    project_file: str, room_name: str, view_index: int,
    x: int, y: int, width: int, height: int,
) -> dict[str, Any]:
    """Set the room rectangle seen by one camera view."""
    return GameMakerProject(project_file).set_room_camera_view(
        room_name, view_index, x, y, width, height
    )


@project_tool(annotations=REPLACE)
def set_room_viewport_rect(
    project_file: str, room_name: str, view_index: int,
    x: int, y: int, width: int, height: int,
) -> dict[str, Any]:
    """Set where one camera view is displayed in the window."""
    return GameMakerProject(project_file).set_room_viewport_rect(
        room_name, view_index, x, y, width, height
    )


@project_tool(annotations=REPLACE)
def set_room_camera_follow_target(
    project_file: str, room_name: str, view_index: int, object_name: str | None,
) -> dict[str, Any]:
    """Choose or clear the object followed by a camera view."""
    return GameMakerProject(project_file).set_room_camera_follow_target(
        room_name, view_index, object_name
    )


@project_tool(annotations=REPLACE)
def set_room_camera_follow_settings(
    project_file: str, room_name: str, view_index: int,
    horizontal_border: int | None = None, vertical_border: int | None = None,
    horizontal_speed: float | None = None, vertical_speed: float | None = None,
) -> dict[str, Any]:
    """Change supplied follow borders or speeds for one camera view."""
    return GameMakerProject(project_file).set_room_camera_follow_settings(
        room_name, view_index, horizontal_border, vertical_border,
        horizontal_speed, vertical_speed,
    )


@project_tool(annotations=SET)
def set_room_background(
    project_file: str, room_name: str, layer_name: str, sprite_name: str | None,
) -> dict[str, Any]:
    """Set a background layer's sprite, or pass null to clear it and keep the layer settings."""
    return GameMakerProject(project_file).set_room_background(room_name, layer_name, sprite_name)


@project_tool(annotations=REPLACE)
def set_room_background_properties(
    project_file: str, room_name: str, layer_name: str,
    stretch: bool | None = None, colour: int | None = None,
) -> dict[str, Any]:
    """Set stretch and/or GameMaker colour on one named room background layer."""
    return GameMakerProject(project_file).set_room_background_properties(
        room_name, layer_name, stretch, colour
    )


@project_tool(annotations=READ_ONLY)
def list_room_layers(project_file: str, room_name: str) -> list[dict]:
    """List room layers, including nested layers, depth, and visibility."""
    return GameMakerProject(project_file).list_room_layers(room_name)


@project_tool(annotations=WRITE)
def create_room_layer(
    project_file: str, room_name: str, layer_name: str,
    layer_type: str, depth: int, parent_layer: str | None = None,
) -> dict[str, Any]:
    """Create an empty instance, background, or asset layer in a room."""
    return GameMakerProject(project_file).create_room_layer(
        room_name, layer_name, layer_type, depth, parent_layer
    )


@project_tool(annotations=REPLACE)
def delete_empty_room_layer(project_file: str, room_name: str, layer_name: str) -> dict[str, Any]:
    """Delete a room layer only if it has no content or child layers."""
    return GameMakerProject(project_file).delete_empty_room_layer(room_name, layer_name)


@project_tool(annotations=REPLACE)
def set_room_layer_depth(project_file: str, room_name: str, layer_name: str, depth: int) -> dict[str, Any]:
    """Set one room layer's drawing depth."""
    return GameMakerProject(project_file).set_room_layer_depth(room_name, layer_name, depth)


@project_tool(annotations=REPLACE)
def set_room_layer_visibility(
    project_file: str, room_name: str, layer_name: str, visible: bool,
) -> dict[str, Any]:
    """Set whether one room layer is visible."""
    return GameMakerProject(project_file).set_room_layer_visibility(room_name, layer_name, visible)


@project_tool(annotations=EXTERNAL_WRITE)
def create_sprite(
    project_file: str, name: str, image_paths: list[str], fps: float,
    target_width: int | None = None, target_height: int | None = None,
    trim_transparent: bool = False,
) -> dict[str, Any]:
    """Import centered PNG frames, optionally trimming and resizing."""
    return GameMakerProject(project_file).create_sprite(
        name, image_paths, fps, target_width, target_height, trim_transparent
    )


@project_tool(annotations=EXTERNAL_WRITE)
def create_sprite_from_sheet(
    project_file: str, name: str, image_path: str, columns: int, rows: int,
    fps: float, target_width: int | None = None,
    target_height: int | None = None,
    trim_transparent: bool = False,
) -> dict[str, Any]:
    """Import a PNG grid as sprite frames in row-major order."""
    return GameMakerProject(project_file).create_sprite_from_sheet(
        name, image_path, columns, rows, fps, target_width, target_height,
        trim_transparent
    )


@project_tool(annotations=EXTERNAL_WRITE)
def create_sprite_from_region(
    project_file: str, name: str, image_path: str,
    left: int, top: int, width: int, height: int, fps: float,
    target_width: int | None = None, target_height: int | None = None,
    trim_transparent: bool = False,
) -> dict[str, Any]:
    """Import a rectangular PNG atlas region as one sprite, with optional trimming."""
    return GameMakerProject(project_file).create_sprite_from_region(
        name, image_path, left, top, width, height, fps,
        target_width, target_height, trim_transparent,
    )


@project_tool(annotations=EXTERNAL_REPLACE)
def replace_sprite_frames(
    project_file: str, name: str, image_paths: list[str],
    trim_transparent: bool = False,
    target_width: int | None = None, target_height: int | None = None,
) -> dict[str, Any]:
    """Replace a sprite's PNG frames while preserving playback and other settings."""
    return GameMakerProject(project_file).replace_sprite_frames(
        name, image_paths, trim_transparent, target_width, target_height
    )


@project_tool(annotations=REPLACE)
def set_sprite_playback_speed(project_file: str, name: str, fps: float) -> dict[str, Any]:
    """Set one sprite's frames-per-second playback speed."""
    return GameMakerProject(project_file).set_sprite_playback_speed(name, fps)


@project_tool(annotations=REPLACE)
def resize_sprite(project_file: str, name: str, width: int, height: int) -> dict[str, Any]:
    """Resize an existing sprite and its layers using crisp nearest-neighbor sampling."""
    return GameMakerProject(project_file).resize_sprite(name, width, height)


@project_tool(annotations=SET)
def set_object_sprite(project_file: str, object_name: str, sprite_name: str | None) -> dict[str, Any]:
    """Set a GameMaker object's display sprite, or pass null to clear it."""
    return GameMakerProject(project_file).set_object_sprite(object_name, sprite_name)


@project_tool(annotations=SET)
def set_object_collision_sprite(
    project_file: str, object_name: str, sprite_name: str | None,
) -> dict[str, str | None]:
    """Assign a separate collision sprite, or pass null to use the object's display sprite."""
    return GameMakerProject(project_file).set_object_collision_sprite(object_name, sprite_name)


@project_tool(annotations=SET)
def set_object_parent(project_file: str, object_name: str, parent_name: str | None) -> dict[str, Any]:
    """Set the parent object for inheritance, or pass null to clear it."""
    return GameMakerProject(project_file).set_object_parent(object_name, parent_name)


@project_tool(annotations=WRITE)
def create_object_variable(
    project_file: str, object_name: str, variable_name: str, variable_type: VariableType,
    value: VariableValue,
) -> dict[str, Any]:
    """Define one variable on an object. Use plain text for strings and GML text for expressions."""
    return GameMakerProject(project_file).create_object_variable(
        object_name, variable_name, variable_type, value
    )


@project_tool(annotations=SET)
def set_object_variable_default(
    project_file: str, object_name: str, variable_name: str, value: VariableValue,
) -> dict[str, Any]:
    """Change the default of a variable defined directly on an object, preserving its type and options."""
    return GameMakerProject(project_file).set_object_variable_default(object_name, variable_name, value)


@project_tool(annotations=WRITE)
def create_object_event(
    project_file: str, object_name: str, event_name: str,
    event_number: int | None = None, collision_object: str | None = None,
) -> dict[str, Any]:
    """Create one event; specify its subevent number or collision target when needed."""
    return GameMakerProject(project_file).create_object_event(
        object_name, event_name, event_number, collision_object
    )


@project_tool(annotations=READ_ONLY)
def list_object_events(project_file: str, object_name: str) -> list[dict]:
    """List an object's events, subevent numbers, collision targets, and GML paths."""
    return GameMakerProject(project_file).list_object_events(object_name)


@project_tool(annotations=REPLACE)
def set_object_event_code(
    project_file: str, object_name: str, event_name: str, code: str,
    event_number: int | None = None, collision_object: str | None = None,
) -> dict[str, Any]:
    """Replace the GML code of an existing object event."""
    return GameMakerProject(project_file).set_object_event_code(
        object_name, event_name, code, event_number, collision_object
    )


@project_tool(annotations=REPLACE)
def remove_object_event(
    project_file: str, object_name: str, event_name: str,
    event_number: int | None = None, collision_object: str | None = None,
) -> dict[str, Any]:
    """Remove one object event and its GML file."""
    return GameMakerProject(project_file).remove_object_event(
        object_name, event_name, event_number, collision_object
    )


@project_tool(annotations=READ_ONLY)
def list_instances(project_file: str, room_name: str) -> list[dict]:
    """List instances in a GameMaker room."""
    return GameMakerProject(project_file).list_instances(room_name)


@project_tool(annotations=SET)
def set_room_creation_code(project_file: str, room_name: str, code: str | None) -> dict[str, Any]:
    """Set a room's local creation GML, or pass null to remove it."""
    return GameMakerProject(project_file).set_room_creation_code(room_name, code)


@project_tool(annotations=SET)
def set_instance_creation_code(
    project_file: str, room_name: str, instance_name: str, code: str | None,
) -> dict[str, Any]:
    """Set creation GML for one placed instance, or pass null to remove it."""
    return GameMakerProject(project_file).set_instance_creation_code(room_name, instance_name, code)


@project_tool(annotations=SET)
def move_instance_in_creation_order(
    project_file: str, room_name: str, instance_name: str, anchor_name: str,
    position: Literal["before", "after"],
) -> dict[str, Any]:
    """Move an instance immediately before or after another in the same room's startup order."""
    return GameMakerProject(project_file).move_instance_in_creation_order(
        room_name, instance_name, anchor_name, position
    )


@project_tool(annotations=WRITE)
def place_instance(
    project_file: str, room_name: str, object_name: str,
    layer_name: str, x: float, y: float,
) -> dict[str, Any]:
    """Place an object instance on one explicitly named room instance layer."""
    return GameMakerProject(project_file).place_instance(room_name, object_name, layer_name, x, y)


@project_tool(annotations=SET)
def move_instance(
    project_file: str, room_name: str, instance_name: str, x: float, y: float,
) -> dict[str, Any]:
    """Move an existing room instance."""
    return GameMakerProject(project_file).move_instance(room_name, instance_name, x, y)


@project_tool(annotations=REPLACE)
def set_instance_scale(
    project_file: str, room_name: str, instance_name: str,
    scale_x: float, scale_y: float,
) -> dict[str, Any]:
    """Set both scale axes of one room instance."""
    return GameMakerProject(project_file).set_instance_scale(
        room_name, instance_name, scale_x, scale_y
    )


@project_tool(annotations=REPLACE)
def set_instance_rotation(
    project_file: str, room_name: str, instance_name: str, rotation: float,
) -> dict[str, Any]:
    """Set one room instance's rotation in degrees."""
    return GameMakerProject(project_file).set_instance_rotation(room_name, instance_name, rotation)


@project_tool(annotations=REPLACE)
def move_instance_to_layer(
    project_file: str, room_name: str, instance_name: str, layer_name: str,
) -> dict[str, Any]:
    """Move an instance to another named instance layer."""
    return GameMakerProject(project_file).move_instance_to_layer(room_name, instance_name, layer_name)


@project_tool(annotations=REPLACE)
def remove_instance(project_file: str, room_name: str, instance_name: str) -> dict[str, Any]:
    """Remove one room instance and its creation-order entry."""
    return GameMakerProject(project_file).remove_instance(room_name, instance_name)


@project_tool(annotations=READ_ONLY)
def list_sprite_elements(project_file: str, room_name: str) -> list[dict]:
    """List sprite graphics placed on room asset layers."""
    return GameMakerProject(project_file).list_sprite_elements(room_name)


@project_tool(annotations=WRITE)
def place_sprite_element(
    project_file: str, room_name: str, sprite_name: str,
    layer_name: str, x: float, y: float,
) -> dict[str, Any]:
    """Place an existing sprite on a named room asset layer."""
    return GameMakerProject(project_file).place_sprite_element(
        room_name, sprite_name, layer_name, x, y
    )


@project_tool(annotations=REPLACE)
def move_sprite_element(
    project_file: str, room_name: str, element_name: str, x: float, y: float,
) -> dict[str, Any]:
    """Move a sprite element to new room coordinates."""
    return GameMakerProject(project_file).move_sprite_element(room_name, element_name, x, y)


@project_tool(annotations=REPLACE)
def set_sprite_element_scale(
    project_file: str, room_name: str, element_name: str,
    scale_x: float, scale_y: float,
) -> dict[str, Any]:
    """Set both scale axes of a placed sprite."""
    return GameMakerProject(project_file).set_sprite_element_scale(
        room_name, element_name, scale_x, scale_y
    )


@project_tool(annotations=REPLACE)
def set_sprite_element_rotation(
    project_file: str, room_name: str, element_name: str, rotation: float,
) -> dict[str, Any]:
    """Set a placed sprite's rotation in degrees."""
    return GameMakerProject(project_file).set_sprite_element_rotation(
        room_name, element_name, rotation
    )


@project_tool(annotations=REPLACE)
def move_sprite_element_to_layer(
    project_file: str, room_name: str, element_name: str, layer_name: str,
) -> dict[str, Any]:
    """Move a placed sprite to another named asset layer."""
    return GameMakerProject(project_file).move_sprite_element_to_layer(
        room_name, element_name, layer_name
    )


@project_tool(annotations=REPLACE)
def remove_sprite_element(project_file: str, room_name: str, element_name: str) -> dict[str, Any]:
    """Remove a placed sprite without deleting its sprite resource."""
    return GameMakerProject(project_file).remove_sprite_element(room_name, element_name)


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
