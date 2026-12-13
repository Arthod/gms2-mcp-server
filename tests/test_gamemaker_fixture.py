"""Integration smoke test using a small GameMaker 2024.13 project fixture."""

from __future__ import annotations

import json
import os
import shutil
import wave
from pathlib import Path

import pytest
from PIL import Image

from gms2_mcp.compiler import compile_project
from gms2_mcp.metadata import read_yy
from gms2_mcp.project import GameMakerProject

FIXTURE = Path(__file__).parent / "fixtures" / "gamemaker_2024_13"


def _edited_fixture(tmp_path: Path) -> GameMakerProject:
    destination = tmp_path / "mcp_fixture"
    shutil.copytree(FIXTURE, destination)
    project = GameMakerProject(destination / "mcp_fixture.yyp")
    assert project.validate_project()["issues"] == []

    frame = tmp_path / "frame.png"
    Image.new("RGBA", (16, 16), (220, 80, 60, 255)).save(frame)
    project.create_sprite("spr_marker", [str(frame)], 1)
    assert project.replace_sprite_frames("spr_marker", [str(frame)])["cleanup_pending"] == []
    project.set_sprite_collision_mask("spr_marker", "rotated_rectangle", "manual", [1, 2, 13, 14])
    project.create_tileset("ts_fixture", "spr_marker", 8, 8)
    project.create_object("obj_base")
    project.create_object_variable("obj_base", "marker_speed", "integer", 0)
    project.create_object("obj_marker")
    project.set_object_parent("obj_marker", "obj_base")
    project.set_object_sprite("obj_marker", "spr_marker")
    project.create_object_event("obj_marker", "Create")
    project.set_object_event_code("obj_marker", "Create", "image_speed = marker_speed;\n")
    project.create_object_event("obj_marker", "Gesture", 64)
    project.set_object_event_code("obj_marker", "Gesture", "image_alpha = 1;\n", 64)

    project.create_script("scr_fixture")
    project.set_script_code("scr_fixture", "function fixture_value() { return 1; }\n")
    project.create_font("fnt_fixture", "Arial", 12)
    tone = tmp_path / "tone.wav"
    with wave.open(str(tone), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(22050)
        audio.writeframes(b"\0\0" * 2205)
    project.create_sound("snd_fixture", str(tone))
    project.set_sound_volume("snd_fixture", 0.5)
    config = tmp_path / "settings.json"
    config.write_text('{"difficulty": "normal"}', encoding="utf-8")
    project.add_included_file("config/settings.json", str(config))
    assert project.read_included_text("config/settings.json") == config.read_text()
    project.create_asset_group("folders/Sprites.yy", "Test Art")
    project.move_resource_to_group("spr_marker", "folders/Sprites/Test Art.yy")

    project.create_room_from_layout("rm_second", "rm_fixture")
    first = project.place_instance("rm_second", "obj_marker", "Instances", 32, 32)["name"]
    second = project.place_instance("rm_second", "obj_marker", "Instances", 64, 32)["name"]
    project.move_instance_in_creation_order("rm_second", second, first, "before")
    project.set_room_creation_code("rm_second", "room_speed_marker = true;\n")
    project.set_instance_creation_code("rm_second", second, "image_alpha = 0.5;\n")
    project.set_start_room("rm_fixture")
    project.set_room_size("rm_fixture", 640, 480)
    project.create_room_layer("rm_fixture", "Decor", "asset", -100)
    project.create_tile_layer("rm_fixture", "Ground", "ts_fixture", 100, 4, 4)
    plan = project.preview_tile_region("rm_fixture", "Ground", 1, 1, [[1, 2], [3, 0]])
    project.write_tile_region("rm_fixture", "Ground", 1, 1,
                              [[1, 2], [3, 0]], plan["revision"])
    project.place_sprite_element("rm_fixture", "spr_marker", "Decor", 80, 90)
    instance = project.place_instance("rm_fixture", "obj_marker", "Instances", 200, 160)
    project.move_instance("rm_fixture", instance["name"], 210, 165)
    project.set_room_background("rm_fixture", "Background", "spr_marker")

    assert project.validate_project()["issues"] == []
    assert len(project.list_instances("rm_fixture")) == 1
    assert len(project.list_sprite_elements("rm_fixture")) == 1
    room = read_yy(destination / "rooms" / "rm_fixture" / "rm_fixture.yy")
    assert room["instanceCreationOrder"][0]["name"] == instance["name"]
    assert read_yy(destination / "objects" / "obj_marker" / "obj_marker.yy")["spriteId"]["name"] == "spr_marker"
    assert (destination / "objects" / "obj_marker" / "Create_0.gml").read_text().strip() == "image_speed = marker_speed;"
    assert (destination / "objects" / "obj_marker" / "Gesture_64.gml").read_text().strip() == "image_alpha = 1;"
    assert project.inspect_sound("snd_fixture")["actual_duration"] == pytest.approx(0.1)
    return project


def test_edit_families_on_gamemaker_fixture(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    room_dir = project.root / "rooms" / "rm_second"
    room_file = room_dir / "rm_second.yy"
    room = read_yy(room_file)
    first, second = project.list_instances("rm_second")
    assert [entry["name"] for entry in room["instanceCreationOrder"]] == [second["name"], first["name"]]
    assert room["creationCodeFile"] == "${project_dir}/rooms/rm_second/RoomCreationCode.gml"
    room_source = room_dir / "RoomCreationCode.gml"
    instance_source = room_dir / f"InstanceCreationCode_{second['name']}.gml"
    assert room_source.read_text() == "room_speed_marker = true;\n"
    assert instance_source.read_text() == "image_alpha = 0.5;\n"

    project.set_room_creation_code("rm_second", None)
    project.set_instance_creation_code("rm_second", second["name"], None)
    room = read_yy(room_file)
    assert room["creationCodeFile"] == ""
    assert not room["layers"][0]["instances"][1]["hasCreationCode"]
    assert not room_source.exists() and not instance_source.exists()
    project.set_instance_creation_code("rm_second", second["name"], "image_alpha = 1;\n")
    project.remove_instance("rm_second", second["name"])
    assert not instance_source.exists()
    assert project.validate_project()["issues"] == []


def test_missing_room_and_instance_creation_code(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    room_dir = project.root / "rooms" / "rm_second"
    instance_source = next(room_dir.glob("InstanceCreationCode_*.gml"))
    (room_dir / "RoomCreationCode.gml").unlink()
    instance_source.unlink()
    issues = project.validate_project()["issues"]
    assert {(item["code"], item["field"]) for item in issues} == {
        ("missing_room_creation_source", "creationCodeFile"),
        ("missing_instance_creation_source", "layers[0].instances[1].hasCreationCode"),
    }

    room_file = room_dir / "rm_second.yy"
    room = read_yy(room_file)
    room["creationCodeFile"] = "${project_dir}/../outside.gml"
    room["layers"][0]["instances"][1]["inheritCode"] = True
    room_file.write_text(json.dumps(room), encoding="utf-8")
    assert [item["code"] for item in project.validate_project()["issues"]] == [
        "invalid_creation_code_path",
    ]


def test_copy_room_layout_omits_creation_code(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    original = project.root / "rooms" / "rm_second"
    before = {path.name: path.read_bytes() for path in original.iterdir()}
    project.create_room_from_layout("rm_copy", "rm_second")
    copy = project.root / "rooms" / "rm_copy"
    assert read_yy(copy / "rm_copy.yy")["creationCodeFile"] == ""
    assert project.list_instances("rm_copy") == []
    assert not list(copy.glob("*.gml"))
    assert {path.name: path.read_bytes() for path in original.iterdir()} == before


def test_tileset_source_sprite_keeps_its_grid(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    source = tmp_path / "frame.png"
    with pytest.raises(ValueError, match="Tileset ts_fixture"):
        project.resize_sprite("spr_marker", 8, 8)
    with pytest.raises(ValueError, match="Tileset ts_fixture"):
        project.replace_sprite_frames("spr_marker", [str(source)] * 2)
    with pytest.raises(ValueError, match="Tileset ts_fixture"):
        project.replace_sprite_frames("spr_marker", [str(source)], target_width=8, target_height=8)
    assert project.replace_sprite_frames("spr_marker", [str(source)])["cleanup_pending"] == []
    assert project.validate_project()["issues"] == []


def test_reparent_preserves_overrides_on_descendants(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    project.create_object("obj_grandchild")
    project.set_object_parent("obj_grandchild", "obj_marker")
    grandchild_path = project.root / "objects" / "obj_grandchild" / "obj_grandchild.yy"
    grandchild = read_yy(grandchild_path)
    grandchild["overriddenProperties"] = [{
        "objectId": {"name": "obj_base", "path": "objects/obj_base/obj_base.yy"},
        "propertyId": {"name": "marker_speed", "path": "objects/obj_base/obj_base.yy"},
        "value": "3",
    }]
    grandchild_path.write_text(json.dumps(grandchild), encoding="utf-8")
    marker_path = project.root / "objects" / "obj_marker" / "obj_marker.yy"
    original = marker_path.read_bytes()
    with pytest.raises(ValueError, match="orphan.*obj_grandchild"):
        project.set_object_parent("obj_marker", None)
    assert marker_path.read_bytes() == original

    project.create_object("obj_intermediate")
    project.set_object_parent("obj_intermediate", "obj_base")
    project.set_object_parent("obj_marker", "obj_intermediate")
    assert read_yy(marker_path)["parentObjectId"]["name"] == "obj_intermediate"
    assert read_yy(grandchild_path)["overriddenProperties"] == grandchild["overriddenProperties"]


def test_existing_object_inheritance_cycle_is_reported(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    base_file = project.root / "objects" / "obj_base" / "obj_base.yy"
    base = read_yy(base_file)
    base["parentObjectId"] = {"name": "obj_marker", "path": "objects/obj_marker/obj_marker.yy"}
    base_file.write_text(json.dumps(base), encoding="utf-8")
    issues = project.validate_project()["issues"]
    assert len(issues) == 1
    assert issues[0]["code"] == "object_inheritance_cycle"
    assert "obj_base" in issues[0]["message"] and "obj_marker" in issues[0]["message"]


def test_placement_and_removal_preserve_inherited_creation_order(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    room_file = project.root / "rooms" / "rm_second" / "rm_second.yy"
    room = read_yy(room_file)
    room["inheritCreationOrder"] = True
    original = json.dumps(room).encode()
    room_file.write_bytes(original)
    instance = project.list_instances("rm_second")[0]["name"]

    with pytest.raises(ValueError, match="inherited creation order"):
        project.place_instance("rm_second", "obj_marker", "Instances", 10, 10)
    with pytest.raises(ValueError, match="inherited creation order"):
        project.remove_instance("rm_second", instance)
    assert room_file.read_bytes() == original


def test_validation_finds_broken_resource_links(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    project.create_object_event("obj_marker", "Collision", collision_object="obj_marker")
    object_file = project.root / "objects/obj_marker/obj_marker.yy"
    obj = read_yy(object_file)
    obj["spriteId"] = {"name": "missing_sprite", "path": "sprites/missing_sprite/missing_sprite.yy"}
    obj["spriteMaskId"] = {"name": "spr_marker", "path": "sprites/old/old.yy"}
    collision_index = next(index for index, event in enumerate(obj["eventList"])
                           if event["eventType"] == 4)
    obj["eventList"][collision_index]["collisionObjectId"] = {
        "name": "missing_object", "path": "objects/missing_object/missing_object.yy",
    }
    object_file.write_text(json.dumps(obj), encoding="utf-8")

    room_file = project.root / "rooms/rm_fixture/rm_fixture.yy"
    room = read_yy(room_file)
    room["layers"][0]["instances"][0]["objectId"] = {
        "name": "spr_marker", "path": "sprites/spr_marker/spr_marker.yy",
    }
    room["layers"][1]["spriteId"] = {
        "name": "obj_marker", "path": "objects/obj_marker/obj_marker.yy",
    }
    room["layers"][2]["assets"][0]["spriteId"] = {
        "name": "spr_marker", "path": "sprites/old/old.yy",
    }
    room["views"][0]["objectId"] = {
        "name": "missing_object", "path": "objects/missing_object/missing_object.yy",
    }
    room["instanceCreationOrder"] = [{"name": "ghost"}, {"name": "ghost"}]
    room_file.write_text(json.dumps(room), encoding="utf-8")

    yyp = read_yy(project.file)
    yyp["RoomOrderNodes"] = [yyp["RoomOrderNodes"][0]] * 2
    project.file.write_text(json.dumps(yyp), encoding="utf-8")

    issues = project.validate_project()["issues"]
    found = {(item["code"], item.get("field")) for item in issues}
    assert ("missing_resource_reference", "spriteId") in found
    assert ("resource_path_mismatch", "spriteMaskId") in found
    assert ("missing_resource_reference", f"eventList[{collision_index}].collisionObjectId") in found
    assert ("resource_type_mismatch", "layers[0].instances[0].objectId") in found
    assert ("resource_type_mismatch", "layers[1].spriteId") in found
    assert ("resource_path_mismatch", "layers[2].assets[0].spriteId") in found
    assert ("missing_resource_reference", "views[0].objectId") in found
    assert ("duplicate_room_order", "RoomOrderNodes[1].roomId") in found
    assert ("room_missing_from_order", "RoomOrderNodes") in found
    assert ("stale_instance_order", "instanceCreationOrder[0]") in found
    assert ("duplicate_instance_order", "instanceCreationOrder[1]") in found
    assert ("instance_missing_from_order", "instanceCreationOrder") in found


def test_validation_reports_malformed_metadata_without_crashing(tmp_path: Path) -> None:
    project = _edited_fixture(tmp_path)
    object_file = project.root / "objects/obj_marker/obj_marker.yy"
    obj = read_yy(object_file)
    obj["eventList"] = 42
    object_file.write_text(json.dumps(obj), encoding="utf-8")
    room_file = project.root / "rooms/rm_fixture/rm_fixture.yy"
    room = read_yy(room_file)
    room["layers"] = {"unexpected": "object"}
    room["views"] = "not an array"
    room_file.write_text(json.dumps(room), encoding="utf-8")
    yyp = read_yy(project.file)
    yyp["RoomOrderNodes"] = "not an array"
    project.file.write_text(json.dumps(yyp), encoding="utf-8")

    issues = project.validate_project()["issues"]
    fields = {item["field"] for item in issues if item.get("code") == "invalid_metadata_shape"}
    assert {"eventList", "layers", "views", "RoomOrderNodes"} <= fields

    obj["eventList"] = [{"eventType": [], "eventNum": 0}]
    object_file.write_text(json.dumps(obj), encoding="utf-8")
    assert any(item.get("field") == "eventList[0]"
               for item in project.validate_project()["issues"])

    yyp["resources"] = "not an array"
    project.file.write_text(json.dumps(yyp), encoding="utf-8")
    assert project.validate_project()["issues"][0]["field"] == "resources"


def test_igor_compiles_edited_gamemaker_fixture(tmp_path: Path) -> None:
    keys = ("GMS2_IGOR_PATH", "GMS2_RUNTIME_PATH", "GMS2_USER_FOLDER")
    if not all(os.environ.get(key) for key in keys):
        pytest.skip("Set GMS2_IGOR_PATH, GMS2_RUNTIME_PATH, and GMS2_USER_FOLDER")
    project = _edited_fixture(tmp_path)
    result = compile_project(
        str(project.file), os.environ[keys[0]], os.environ[keys[1]],
        user_folder=os.environ[keys[2]],
    )
    if "Reason Code - 0000002A" in result["output"]:
        assert "SUCCESSFUL LOAD AND LINK" in result["output"]
        pytest.skip("GameMaker account lacks Windows packaging permission after asset load")
    assert result["status"] == "success", result["output"][-4000:]
