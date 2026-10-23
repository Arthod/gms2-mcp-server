"""Integration smoke test using a small GameMaker 2024.13 project fixture."""

from __future__ import annotations

import os
import shutil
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
    project.create_object("obj_marker")
    project.set_object_sprite("obj_marker", "spr_marker")
    project.create_object_event("obj_marker", "Create")
    project.set_object_event_code("obj_marker", "Create", "image_speed = 0;\n")

    project.create_script("scr_fixture")
    project.set_script_code("scr_fixture", "function fixture_value() { return 1; }\n")
    project.create_font("fnt_fixture", "Arial", 12)
    project.create_asset_group("folders/Sprites.yy", "Test Art")
    project.move_resource_to_group("spr_marker", "folders/Sprites/Test Art.yy")

    project.create_room_from_layout("rm_second", "rm_fixture")
    project.set_start_room("rm_fixture")
    project.set_room_size("rm_fixture", 640, 480)
    project.create_room_layer("rm_fixture", "Decor", "asset", -100)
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
    assert (destination / "objects" / "obj_marker" / "Create_0.gml").read_text().strip() == "image_speed = 0;"
    return project


def test_edit_families_on_gamemaker_fixture(tmp_path: Path) -> None:
    _edited_fixture(tmp_path)


def test_igor_compiles_edited_gamemaker_fixture(tmp_path: Path) -> None:
    keys = ("GMS2_IGOR_PATH", "GMS2_RUNTIME_PATH", "GMS2_USER_FOLDER")
    if not all(os.environ.get(key) for key in keys):
        pytest.skip("Set GMS2_IGOR_PATH, GMS2_RUNTIME_PATH, and GMS2_USER_FOLDER")
    project = _edited_fixture(tmp_path)
    result = compile_project(
        str(project.file), os.environ[keys[0]], os.environ[keys[1]],
        user_folder=os.environ[keys[2]],
    )
    assert result["status"] == "success", result["output"][-4000:]
