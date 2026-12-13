"""Check that the registered tools work through the MCP protocol."""

import asyncio
import json
import os
import re
import sys
import wave
from pathlib import Path
from unittest.mock import patch

from mcp import Client, StdioServerParameters
from PIL import Image

from gms2_mcp.project import GameMakerProject
from gms2_mcp.server import server


def test_list_resources_over_mcp(tmp_path):
    project_file = tmp_path / "demo.yyp"
    project_file.write_text('{"resources": []}', encoding="utf-8")

    async def call_server():
        async with Client(server) as client:
            tools = await client.list_tools()
            discovered = {tool.name: tool for tool in tools.tools}
            assert len(discovered) == len(tools.tools), "MCP tool names must be unique"
            assert {"read_gml_batch", "create_sprites_from_regions"}.isdisjoint(discovered)
            assert "expected_revision" in discovered["rename_resources"].input_schema["required"]
            assert "dry_run" not in discovered["rename_resources"].input_schema["properties"]
            assert all(re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", tool.name)
                       and tool.description and tool.annotations and tool.output_schema
                       for tool in tools.tools)
            assert discovered["get_resource"].output_schema["type"] == "object"
            assert discovered["inspect_font"].annotations.read_only_hint is True
            assert discovered["create_font"].annotations.destructive_hint is False
            assert discovered["set_font_character_ranges"].annotations.destructive_hint is True
            assert discovered["inspect_sound"].annotations.read_only_hint is True
            assert discovered["create_sound"].annotations.open_world_hint is True
            assert discovered["replace_sound_file"].annotations.destructive_hint is True
            assert discovered["inspect_tileset"].annotations.read_only_hint is True
            assert discovered["preview_included_file_replacement"].annotations.open_world_hint is True
            assert discovered["replace_included_file"].annotations.destructive_hint is True
            assert discovered["preview_tile_region"].annotations.read_only_hint is True
            assert discovered["write_tile_region"].annotations.destructive_hint is True
            assert discovered["set_sound_volume"].annotations.idempotent_hint is True
            assert "ranges" in discovered["set_font_character_ranges"].input_schema["required"]
            assert discovered["list_object_events"].annotations.read_only_hint is True
            assert discovered["compile_project"].annotations.read_only_hint is False
            assert discovered["compile_project"].annotations.open_world_hint is True
            assert discovered["compile_project"].annotations.destructive_hint is True
            assert discovered["create_sprite"].annotations.open_world_hint is True
            assert discovered["replace_sprite_frames"].annotations.open_world_hint is True
            assert discovered["set_sprite_origin"].annotations.destructive_hint is True
            assert discovered["set_sprite_origin"].annotations.idempotent_hint is True
            assert discovered["set_start_room"].annotations.destructive_hint is True
            assert discovered["move_instance"].annotations.destructive_hint is True
            assert discovered["list_resources"].annotations.read_only_hint is True
            assert discovered["replace_gml"].annotations.destructive_hint is True
            assert discovered["rename_resources"].annotations.destructive_hint is True
            assert discovered["find_resource_references"].annotations.read_only_hint is True
            assert discovered["preview_resource_renames"].annotations.read_only_hint is True
            assert discovered["preview_resource_deletion"].annotations.read_only_hint is True
            assert discovered["delete_resource"].annotations.destructive_hint is True
            assert "expected_revision" in discovered["delete_resource"].input_schema["required"]
            assert discovered["list_asset_groups"].annotations.read_only_hint is True
            assert discovered["create_asset_group"].annotations.destructive_hint is False
            assert discovered["move_resource_to_group"].annotations.destructive_hint is True
            assert discovered["delete_empty_asset_group"].annotations.destructive_hint is True
            assert discovered["set_room_background_properties"].annotations.destructive_hint is True
            assert discovered["list_room_layers"].annotations.read_only_hint is True
            assert discovered["create_room_layer"].annotations.destructive_hint is False
            assert discovered["delete_empty_room_layer"].annotations.destructive_hint is True
            assert discovered["remove_instance"].annotations.destructive_hint is True
            assert discovered["list_sprite_elements"].annotations.read_only_hint is True
            assert discovered["place_sprite_element"].annotations.destructive_hint is False
            assert discovered["remove_sprite_element"].annotations.destructive_hint is True
            assert discovered["get_room_camera_settings"].annotations.read_only_hint is True
            assert discovered["set_room_size"].annotations.destructive_hint is True
            assert discovered["set_room_camera_view"].annotations.destructive_hint is True
            assert discovered["set_room_viewport_rect"].annotations.destructive_hint is True
            assert "parent_layer" in discovered["create_room_layer"].input_schema["properties"]
            assert discovered["set_sprite_playback_speed"].annotations.destructive_hint is True
            assert discovered["create_object_event"].annotations.destructive_hint is False
            assert discovered["set_object_event_code"].annotations.destructive_hint is True
            assert "set_object_event" not in discovered
            assert "create_room_from_layout" in discovered
            assert "create_room" not in discovered
            assert "layer_name" in discovered["place_instance"].input_schema["required"]
            assert "code" not in discovered["create_script"].input_schema["properties"]
            with patch("gms2_mcp.server.run_compile", return_value={
                "status": "success", "exit_code": 0, "diagnostics": [],
                "output": "Compile complete\n", "output_truncated": False,
            }):
                compiled = await client.call_tool("compile_project", {
                    "project_file": str(project_file), "igor_path": "Igor.exe",
                    "runtime_path": "runtime", "user_folder": "user",
                })
            assert not compiled.is_error
            assert json.loads(compiled.content[0].text)["status"] == "success"
            for sprite_tool in (
                "create_sprite", "create_sprite_from_sheet",
                "create_sprite_from_region",
            ):
                assert "fps" in discovered[sprite_tool].input_schema["required"]
            result = await client.call_tool(
                "list_resources", {"project_file": str(project_file)}
            )
            assert not result.is_error
            assert result.structured_content == {"result": []}
            missing = await client.call_tool("get_resource", {
                "project_file": str(project_file), "name": "missing",
            })
            assert missing.is_error
            assert "Resource not found: missing" in missing.content[0].text
            font = await client.call_tool("create_font", {
                "project_file": str(project_file), "name": "fnt_ui",
                "family": "Arial", "size": 16,
            })
            assert not font.is_error
            inspected_font = await client.call_tool("inspect_font", {
                "project_file": str(project_file), "name": "fnt_ui",
            })
            assert not inspected_font.is_error
            assert json.loads(inspected_font.content[0].text)["family"] == "Arial"
            assert inspected_font.structured_content["family"] == "Arial"
            tone = tmp_path / "tone.wav"
            with wave.open(str(tone), "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(22050)
                audio.writeframes(b"\0\0" * 2205)
            sound = await client.call_tool("create_sound", {
                "project_file": str(project_file), "name": "snd_tone",
                "source_path": str(tone),
            })
            assert not sound.is_error
            inspected = await client.call_tool("inspect_sound", {
                "project_file": str(project_file), "name": "snd_tone",
            })
            assert not inspected.is_error
            assert inspected.structured_content["channels"] == 1
            created = await client.call_tool(
                "create_object", {"project_file": str(project_file), "name": "obj_empty"}
            )
            assert not created.is_error
            metadata = GameMakerProject(project_file).get_resource("obj_empty")["metadata"]
            assert metadata["eventList"] == []
            assert metadata["spriteId"] is None
            added = await client.call_tool("create_object_event", {
                "project_file": str(project_file), "object_name": "obj_empty",
                "event_name": "Alarm", "event_number": 2,
            })
            assert not added.is_error
            listed = await client.call_tool("list_object_events", {
                "project_file": str(project_file), "object_name": "obj_empty",
            })
            assert listed.structured_content["result"][0]["source"] == (
                "objects/obj_empty/Alarm_2.gml"
            )
            gesture = await client.call_tool("create_object_event", {
                "project_file": str(project_file), "object_name": "obj_empty",
                "event_name": "Gesture", "event_number": 64,
            })
            assert not gesture.is_error
            listed = await client.call_tool("list_object_events", {
                "project_file": str(project_file), "object_name": "obj_empty",
            })
            assert any(event["source"] == "objects/obj_empty/Gesture_64.gml"
                       and event["event_name"] == "Gesture"
                       for event in listed.structured_content["result"])

    asyncio.run(call_server())


def test_stdio_entry_point_exposes_tools_and_errors(tmp_path):
    project_file = tmp_path / "demo.yyp"
    project_file.write_text('{"resources": []}', encoding="utf-8")
    package_root = Path(__file__).resolve().parents[1] / "src"
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(package_root), env.get("PYTHONPATH")))
    )
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "gms2_mcp.server"], env=env,
    )

    async def call_server():
        async with Client(params) as client:
            tools = await client.list_tools()
            assert any(tool.name == "validate_project" for tool in tools.tools)
            result = await client.call_tool(
                "validate_project", {"project_file": str(project_file)}
            )
            assert not result.is_error
            assert result.content
            error = await client.call_tool(
                "get_resource", {"project_file": str(project_file), "name": "missing"}
            )
            assert error.is_error
            assert "Resource not found: missing" in error.content[0].text

    asyncio.run(call_server())


def test_object_inheritance_variables_and_sprite_masks_over_mcp(tmp_path):
    project_file = tmp_path / "demo.yyp"
    project_file.write_text('{"resources": []}', encoding="utf-8")
    frame = tmp_path / "frame.png"
    image = Image.new("RGBA", (8, 8))
    image.paste((255, 255, 255, 255), (1, 2, 5, 6))
    image.putpixel((7, 7), (255, 255, 255, 12))
    image.save(frame)
    project = GameMakerProject(project_file)
    project.create_object("obj_base")
    project.create_object("obj_child")
    project.create_sprite("spr_mask", [str(frame)], 1)

    async def call_server():
        async with Client(server) as client:
            async def call(tool, **args):
                return await client.call_tool(tool, {"project_file": str(project_file), **args})

            assert not (await call("set_object_parent", object_name="obj_child",
                                   parent_name="obj_base")).is_error
            cycle = await call("set_object_parent", object_name="obj_base", parent_name="obj_child")
            assert cycle.is_error and "cycle" in cycle.content[0].text
            args = {"object_name": "obj_base", "variable_name": "enabled"}
            assert not (await call("create_object_variable", **args,
                                   variable_type="boolean", value=False)).is_error
            assert (await call("create_object_variable", object_name="obj_child", variable_name="enabled",
                               variable_type="boolean", value=False)).is_error
            changed = await call("set_object_variable_default", **args, value=True)
            assert not changed.is_error and changed.structured_content["value"] == "1"
            assert (await call("set_object_variable_default", **args, value=1)).is_error
            assert not (await call("set_object_parent", object_name="obj_child", parent_name=None)).is_error

            mask = await call("set_sprite_collision_mask", name="spr_mask", shape="precise",
                              mode="automatic", tolerance=20)
            assert not mask.is_error and mask.structured_content["bounds"] == [1, 2, 4, 5]
            assert (await call("set_sprite_collision_mask", name="spr_mask", shape="rectangle",
                               mode="manual", bounds=[0, 0, 8, 7])).is_error
            metadata = (await call("get_resource", name="spr_mask")).structured_content["metadata"]
            assert (metadata["collisionKind"], metadata["bboxMode"], metadata["bbox_right"]) == (0, 0, 4)

            project.create_sprite("spr_display", [str(frame)], 1)
            project.set_object_sprite("obj_child", "spr_display")
            assigned = await call("set_object_collision_sprite", object_name="obj_child", sprite_name="spr_mask")
            assert not assigned.is_error
            assert (await call("set_object_collision_sprite", object_name="obj_child", sprite_name="obj_base")).is_error
            obj = (await call("get_resource", name="obj_child")).structured_content["metadata"]
            assert obj["spriteId"]["name"] == "spr_display"
            assert obj["spriteMaskId"] == {"name": "spr_mask", "path": "sprites/spr_mask/spr_mask.yy"}
            cleared = await call("set_object_collision_sprite", object_name="obj_child", sprite_name=None)
            assert not cleared.is_error
            obj = (await call("get_resource", name="obj_child")).structured_content["metadata"]
            assert obj["spriteMaskId"] is None
            assert obj["spriteId"]["name"] == "spr_display"
            assert not (await call("set_object_collision_sprite", object_name="obj_child",
                                   sprite_name="spr_mask")).is_error
            assert not (await call("set_object_sprite", object_name="obj_child", sprite_name=None)).is_error
            obj = (await call("get_resource", name="obj_child")).structured_content["metadata"]
            assert obj["spriteId"] is None
            assert obj["spriteMaskId"]["name"] == "spr_mask"

    asyncio.run(call_server())
