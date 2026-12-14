"""Tile set and room tile-map edits using a disposable GameMaker fixture."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from gms2_mcp.metadata import read_yy
from gms2_mcp.project import GameMakerProject
from gms2_mcp.tilemaps import decode_tiles, encode_tiles

FIXTURE = Path(__file__).parent / "fixtures" / "gamemaker_2024_13"


def tile_project(tmp_path: Path) -> GameMakerProject:
    destination = tmp_path / "fixture"
    shutil.copytree(FIXTURE, destination)
    project = GameMakerProject(destination / "mcp_fixture.yyp")
    image = tmp_path / "tiles.png"
    Image.new("RGBA", (32, 32), "red").save(image)
    project.create_sprite("spr_tiles", [str(image)], fps=1)
    project.create_tileset("ts_tiles", "spr_tiles", 8, 8)
    project.create_tile_layer("rm_fixture", "Ground", "ts_tiles", 100, 5, 4)
    return project


def test_tile_codec_preserves_transforms_and_rejects_malformed_runs():
    cells = [0, 0, 0, 1, 2, 3, 3, 3, (1 << 30) | 4]
    assert decode_tiles(encode_tiles(3, 3, cells)) == (3, 3, cells)
    with pytest.raises(ValueError, match="exceeds"):
        decode_tiles({"TileDataFormat": 1, "SerialiseWidth": 2,
                      "SerialiseHeight": 2, "TileCompressedData": [-5, 0]})
    with pytest.raises(ValueError, match="Truncated"):
        decode_tiles({"TileDataFormat": 1, "SerialiseWidth": 2,
                      "SerialiseHeight": 2, "TileCompressedData": [4, 0]})


def test_tile_region_preview_write_and_revision(tmp_path):
    project = tile_project(tmp_path)
    assert project.inspect_tileset("ts_tiles")["tile_count"] == 16
    before = project.read_tile_region("rm_fixture", "Ground", 0, 0, 5, 4)
    assert before["values"] == [[0] * 5 for _ in range(4)]
    values = [[1, (1 << 30) | 2], [3, 4]]
    preview = project.preview_tile_region("rm_fixture", "Ground", 1, 1, values)
    assert len(preview["changes"]) == 4
    with pytest.raises(ValueError, match="requested tile edit changed"):
        project.write_tile_region("rm_fixture", "Ground", 1, 1, [[5]], preview["revision"])
    with pytest.raises(ValueError, match="requested tile edit changed"):
        project.write_tile_region("rm_fixture", "Ground", 0, 0, values, preview["revision"])
    assert project.read_tile_region("rm_fixture", "Ground", 0, 0, 5, 4)["values"] == before["values"]
    assert project.write_tile_region("rm_fixture", "Ground", 1, 1, values,
                                     preview["revision"])["changed"] == 4
    assert project.read_tile_region("rm_fixture", "Ground", 1, 1, 2, 2)["values"] == values
    assert project.validate_project()["issues"] == []
    with pytest.raises(ValueError, match="changed since"):
        project.write_tile_region("rm_fixture", "Ground", 1, 1, values, preview["revision"])


def test_tile_preview_rejects_changed_tileset_metadata(tmp_path):
    project = tile_project(tmp_path)
    room_path = project.root / "rooms/rm_fixture/rm_fixture.yy"
    original_room = room_path.read_bytes()
    preview = project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[1]])
    tileset_path = project.root / "tilesets/ts_tiles/ts_tiles.yy"
    tileset = read_yy(tileset_path)
    tileset["tilexoff"] = 1
    tileset_path.write_text(json.dumps(tileset), encoding="utf-8")

    with pytest.raises(ValueError, match="tileset or requested tile edit changed"):
        project.write_tile_region("rm_fixture", "Ground", 0, 0, [[1]], preview["revision"])
    assert room_path.read_bytes() == original_room
    refreshed = project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[1]])
    assert project.write_tile_region("rm_fixture", "Ground", 0, 0, [[1]], refreshed["revision"])["changed"] == 1


def test_validator_detects_existing_out_of_range_tile_indices(tmp_path):
    project = tile_project(tmp_path)
    values = [[(1 << 30) | 3]]
    preview = project.preview_tile_region("rm_fixture", "Ground", 0, 0, values)
    project.write_tile_region("rm_fixture", "Ground", 0, 0, values, preview["revision"])
    assert project.validate_project()["issues"] == []
    path = project.root / "tilesets/ts_tiles/ts_tiles.yy"
    tileset = read_yy(path)
    tileset["tile_count"] = 2
    path.write_text(json.dumps(tileset), encoding="utf-8")
    issues = project.validate_project()["issues"]
    assert [item["code"] for item in issues] == ["invalid_tile_data"]
    assert "outside the tile set" in issues[0]["message"]


def test_tile_edits_reject_a_stale_tileset_path(tmp_path):
    project = tile_project(tmp_path)
    preview = project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[1]])
    path = project.root / "rooms/rm_fixture/rm_fixture.yy"
    room = read_yy(path)
    layer = next(layer for layer in room["layers"] if layer["name"] == "Ground")
    layer["tilesetId"]["path"] = "tilesets/old/old.yy"
    before = json.dumps(room).encode("utf-8")
    path.write_bytes(before)

    with pytest.raises(ValueError, match="tileset path mismatch"):
        project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[1]])
    with pytest.raises(ValueError, match="tileset path mismatch"):
        project.write_tile_region("rm_fixture", "Ground", 0, 0, [[1]], preview["revision"])
    assert path.read_bytes() == before


def test_tile_region_rejects_invalid_values_without_changes(tmp_path):
    project = tile_project(tmp_path)
    path = project.root / "rooms/rm_fixture/rm_fixture.yy"
    before = path.read_bytes()
    with pytest.raises(ValueError, match="outside the tile set"):
        project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[16]])
    with pytest.raises(ValueError, match="out of bounds"):
        project.read_tile_region("rm_fixture", "Ground", 4, 3, 2, 2)
    with pytest.raises(ValueError, match="equal widths"):
        project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[1, 2], [3]])
    with pytest.raises(ValueError, match="4096 cells"):
        project.read_tile_region("rm_fixture", "Ground", 0, 0, 1000000, 1000000)
    assert path.read_bytes() == before


def test_tile_graph_validation_and_room_copy(tmp_path):
    project = tile_project(tmp_path)
    plan = project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[2]])
    project.write_tile_region("rm_fixture", "Ground", 0, 0, [[2]], plan["revision"])
    project.create_room_from_layout("rm_copy", "rm_fixture")
    assert project.read_tile_region("rm_copy", "Ground", 0, 0, 1, 1)["values"] == [[0]]
    room_file = project.root / "rooms/rm_fixture/rm_fixture.yy"
    room = json.loads(room_file.read_text())
    layer = next(item for item in room["layers"] if item["name"] == "Ground")
    layer["tilesetId"]["name"] = "missing"
    layer["tiles"]["TileCompressedData"] = [-50, 0]
    room_file.write_text(json.dumps(room), encoding="utf-8")
    codes = {issue["code"] for issue in project.validate_project()["issues"]}
    assert {"missing_resource_reference", "invalid_tile_data"} <= codes


def test_empty_tile_layer_can_be_removed_but_painted_layer_cannot(tmp_path):
    project = tile_project(tmp_path)
    plan = project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[1]])
    project.write_tile_region("rm_fixture", "Ground", 0, 0, [[1]], plan["revision"])
    with pytest.raises(ValueError, match="not empty"):
        project.delete_empty_room_layer("rm_fixture", "Ground")
    clear = project.preview_tile_region("rm_fixture", "Ground", 0, 0, [[0]])
    project.write_tile_region("rm_fixture", "Ground", 0, 0, [[0]], clear["revision"])
    project.delete_empty_room_layer("rm_fixture", "Ground")
    assert all(layer["name"] != "Ground" for layer in project.list_room_layers("rm_fixture"))
