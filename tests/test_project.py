import json

import pytest

from gms2_mcp.project import GameMakerProject, read_yy


def make_project(tmp_path):
    project = tmp_path / "demo.yyp"
    project.write_text(
        '{"resources":[{"id":{"name":"obj_player","path":"objects/obj_player/obj_player.yy",}},],}',
        encoding="utf-8",
    )
    obj = tmp_path / "objects" / "obj_player"
    obj.mkdir(parents=True)
    (obj / "obj_player.yy").write_text(
        '{"resourceType":"GMObject","name":"obj_player","note":"comma,} in string",}',
        encoding="utf-8",
    )
    (obj / "Create_0.gml").write_text("speed = 4;\n", encoding="utf-8")
    return project


def test_lists_and_reads_resources(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    assert project.list_resources() == [
        {"name": "obj_player", "type": "GMObject", "path": "objects/obj_player/obj_player.yy"}
    ]
    assert project.list_resources("GMSprite") == []
    assert project.get_resource("obj_player")["metadata"]["note"] == "comma,} in string"
    assert project.read_gml("objects/obj_player/Create_0.gml") == "speed = 4;\n"


def test_rejects_paths_outside_project(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    with pytest.raises(ValueError, match="leaves project directory"):
        project.read_gml("../outside.gml")


def test_rejects_invalid_metadata(tmp_path):
    path = tmp_path / "invalid.yy"
    path.write_text(json.dumps([1, 2]), encoding="utf-8")
    with pytest.raises(ValueError, match="Expected a JSON object"):
        read_yy(path)
