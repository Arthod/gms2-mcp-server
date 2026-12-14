import json
import wave
from pathlib import Path

import pytest

from gms2_mcp.project import GameMakerProject, _append_yy_arrays, read_yy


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
    (obj / "Create_0.gml").write_bytes(b"speed = 4;\n")
    return project


def make_wav(path, frames=2205):
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(22050)
        audio.writeframes(b"\0\0" * frames)


def test_sound_create_inspect_replace_and_validate(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "first.wav"
    second = tmp_path / "second.wav"
    make_wav(first)
    make_wav(second, frames=4410)
    result = project.create_sound("snd_step", str(first))
    assert result["duration"] == pytest.approx(0.1)
    assert project.list_resources("GMSound")[0]["name"] == "snd_step"
    assert project.inspect_sound("snd_step")["source_sample_rate"] == 22050
    assert project.inspect_sound("snd_step")["channels"] == 1
    assert project.validate_project()["issues"] == []

    old_file = tmp_path / "sounds/snd_step/snd_step.wav"
    assert project.set_sound_volume("snd_step", 0.4)["volume"] == 0.4
    assert project.set_sound_playback_mode("snd_step", "compressed")["playback_mode"] == "compressed"
    replaced = project.replace_sound_file("snd_step", str(second))
    assert replaced["duration"] == pytest.approx(0.2)
    assert replaced["cleanup_pending"] == []
    assert not old_file.exists()
    assert project.inspect_sound("snd_step")["volume"] == 0.4
    assert project.inspect_sound("snd_step")["playback_mode"] == "compressed"
    assert project.validate_project()["issues"] == []


def test_sound_rejects_truncated_wav_on_import_replacement_and_validation(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    sound = tmp_path / "source.wav"
    make_wav(sound)
    project.create_sound("snd_step", str(sound))
    sound.write_bytes(sound.read_bytes()[:64])
    with pytest.raises(ValueError, match="Truncated WAV"):
        project.create_sound("snd_bad", str(sound))
    with pytest.raises(ValueError, match="Truncated WAV"):
        project.replace_sound_file("snd_step", str(sound))
    assert not (tmp_path / "sounds/snd_bad").exists()
    assert project.validate_project()["issues"] == []
    (tmp_path / "sounds/snd_step/snd_step.wav").write_bytes(sound.read_bytes())
    assert [issue["code"] for issue in project.validate_project()["issues"]] == ["invalid_sound_source"]


def test_sound_rejects_invalid_sources_and_settings_without_changes(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio")
    with pytest.raises(ValueError, match="Cannot decode sound"):
        project.create_sound("snd_bad", str(bad))
    assert not (tmp_path / "sounds/snd_bad").exists()
    source = tmp_path / "step.wav"
    make_wav(source)
    project.create_sound("snd_step", str(source))
    before = project.get_resource("snd_step")["metadata"]
    with pytest.raises(ValueError, match="between 0 and 1"):
        project.set_sound_volume("snd_step", 1.5)
    with pytest.raises(ValueError, match="Playback mode"):
        project.set_sound_playback_mode("snd_step", "fast")
    with pytest.raises(ValueError, match="Audio group not found"):
        project.set_sound_audio_group("snd_step", "missing")
    assert project.get_resource("snd_step")["metadata"] == before


def test_sound_replacement_recovers_from_metadata_failure(tmp_path, monkeypatch):
    import gms2_mcp.project as project_module

    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "first.wav"
    second = tmp_path / "second.wav"
    make_wav(first)
    make_wav(second, frames=4410)
    project.create_sound("snd_step", str(first))
    directory = tmp_path / "sounds/snd_step"
    before = {path.name: path.read_bytes() for path in directory.iterdir()}

    def fail_metadata(*_args):
        raise OSError("metadata locked")

    monkeypatch.setattr(project_module, "_write_yy", fail_metadata)
    with pytest.raises(OSError, match="metadata locked"):
        project.replace_sound_file("snd_step", str(second))
    assert {path.name: path.read_bytes() for path in directory.iterdir()} == before


def test_sound_replacement_reports_old_file_changed_during_update(tmp_path, monkeypatch):
    import gms2_mcp.project as project_module

    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "first.wav"
    second = tmp_path / "second.wav"
    make_wav(first)
    make_wav(second, frames=4410)
    project.create_sound("snd_step", str(first))
    old_file = tmp_path / "sounds/snd_step/snd_step.wav"
    write_metadata = project_module._write_yy

    def external_edit(path, data):
        old_file.write_bytes(b"external edit")
        write_metadata(path, data)

    monkeypatch.setattr(project_module, "_write_yy", external_edit)
    result = project.replace_sound_file("snd_step", str(second))
    assert old_file.read_bytes() == b"external edit"
    assert result["cleanup_pending"] == ["sounds/snd_step/snd_step.wav"]
    assert project.inspect_sound("snd_step")["actual_duration"] == pytest.approx(0.2)


def test_sound_validation_reports_missing_file_and_streaming_group_rule(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "step.wav"
    make_wav(source)
    project.create_sound("snd_step", str(source))
    yyp = read_yy(project.file)
    yyp["AudioGroups"] = [{"name": "audiogroup_default"}, {"name": "ambience"}]
    project.file.write_text(json.dumps(yyp), encoding="utf-8")
    assert project.set_sound_audio_group("snd_step", "ambience")["audio_group"] == "ambience"
    with pytest.raises(ValueError, match="audiogroup_default"):
        project.set_sound_playback_mode("snd_step", "streamed")
    project.set_sound_audio_group("snd_step", "audiogroup_default")
    project.set_sound_playback_mode("snd_step", "streamed")
    with pytest.raises(ValueError, match="Streamed sounds"):
        project.set_sound_audio_group("snd_step", "ambience")
    (tmp_path / "sounds/snd_step/snd_step.wav").unlink()
    assert any(issue["code"] == "invalid_sound_source"
               for issue in project.validate_project()["issues"])


def test_lists_and_reads_resources(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    assert project.list_resources() == [
        {"name": "obj_player", "type": "GMObject", "path": "objects/obj_player/obj_player.yy"}
    ]
    assert project.list_resources("GMSprite") == []
    assert project.get_resource("obj_player")["metadata"]["note"] == "comma,} in string"
    assert project.read_gml("objects/obj_player/Create_0.gml") == "speed = 4;\n"


def test_rename_resources_updates_links_code_and_sprite_sequence(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    image = tmp_path / "source.png"
    Image.new("RGBA", (4, 4), "red").save(image)
    project.create_sprite("spr_item_1", [str(image)], fps=8)
    source = tmp_path / "objects/obj_player/Create_0.gml"
    source.write_text("sprite_index = spr_item_1;\n// spr_item_10 obj_player\n", encoding="utf-8")
    room = tmp_path / "room.yy"
    room.write_text('{"objectId":{"name":"obj_player",'
                    '"path":"objects/obj_player/obj_player.yy"}}', encoding="utf-8")
    names = {"obj_player": "obj_bout_fighter", "spr_item_1": "spr_item_open_helm"}
    order_file = tmp_path / "demo.resource_order"
    original_order = {"ResourceOrderSettings": [
        {"name": "obj_player", "path": "objects/obj_player/obj_player.yy", "order": 12},
        {"name": "obj_other", "path": "objects/obj_other/obj_other.yy", "order": 13},
    ]}
    order_file.write_text(json.dumps(original_order), encoding="utf-8")

    references = project.find_resource_references("spr_item_1")
    assert any(item["path"] == "objects/obj_player/Create_0.gml"
               and item["line"] == 1 and item["column"] == 16
               for item in references)
    assert not any(item["path"] == "objects/obj_player/Create_0.gml"
                   and item["line"] == 2 for item in references)
    details = project.preview_resource_renames(names)
    assert details["resources"] == 2
    order_edit = next(edit for edit in details["edits"] if edit["before"] == order_file.name)
    assert order_edit["after"] == order_file.name
    assert "objects/obj_bout_fighter/obj_bout_fighter.yy" in order_edit["diff"]
    assert read_yy(order_file) == original_order
    assert {move["before"] for move in details["moves"]} == {
        "objects/obj_player", "sprites/spr_item_1"}
    assert any(edit["before"] == "room.yy" and edit["after"] == "room.yy"
               and '+{"objectId":{"name":"obj_bout_fighter"' in edit["diff"]
               for edit in details["edits"])
    assert any(edit["before"] == "objects/obj_player/Create_0.gml"
               and edit["after"] == "objects/obj_bout_fighter/Create_0.gml"
               and "spr_item_open_helm" in edit["diff"]
               for edit in details["edits"])
    assert source.exists()
    result = project.rename_resources(names, expected_revision=details["revision"])
    assert result["resources"] == 2
    assert result["edits"] == details["edits"]
    assert read_yy(order_file)["ResourceOrderSettings"] == [
        {"name": "obj_bout_fighter", "path": "objects/obj_bout_fighter/obj_bout_fighter.yy", "order": 12},
        original_order["ResourceOrderSettings"][1],
    ]
    assert not (tmp_path / "objects/obj_player").exists()
    assert not (tmp_path / "sprites/spr_item_1").exists()
    code = (tmp_path / "objects/obj_bout_fighter/Create_0.gml").read_text()
    assert "spr_item_open_helm" in code and "spr_item_10" in code
    assert "obj_bout_fighter.yy" in room.read_text()
    sprite = project.get_resource("spr_item_open_helm")["metadata"]
    assert sprite["sequence"]["name"] == "spr_item_open_helm"
    assert project.validate_project()["issues"] == []


@pytest.mark.parametrize("fail_write", [False, True])
def test_rename_moves_collision_sources_with_their_owners(tmp_path, monkeypatch, fail_write):
    import gms2_mcp.project as project_module

    project = GameMakerProject(make_project(tmp_path))
    project.create_object("obj_enemy")
    for owner in ("obj_player", "obj_enemy"):
        project.create_object_event(owner, "Collision", collision_object="obj_enemy")
        project.set_object_event_code(owner, "Collision", "other.hp -= 1;\n",
                                      collision_object="obj_enemy")
    renames = {"obj_enemy": "obj_guard"}
    preview = project.preview_resource_renames(renames)
    paths = {edit["before"]: edit["after"] for edit in preview["edits"]}
    assert paths["objects/obj_player/Collision_obj_enemy.gml"] == "objects/obj_player/Collision_obj_guard.gml"
    assert paths["objects/obj_enemy/Collision_obj_enemy.gml"] == "objects/obj_guard/Collision_obj_guard.gml"
    if fail_write:
        def fail(*args):
            raise OSError("write failed")

        monkeypatch.setattr(project_module, "_write_many", fail)
        with pytest.raises(OSError, match="write failed"):
            project.rename_resources(renames, preview["revision"])
        target = "obj_enemy"
    else:
        project.rename_resources(renames, preview["revision"])
        target = "obj_guard"
    for owner in ("obj_player", target):
        events = project.list_object_events(owner)
        event = next(item for item in events if item["collision_object"] == target)
        assert event["source"] == f"objects/{owner}/Collision_{target}.gml"
        assert project.read_gml(event["source"]) == "other.hp -= 1;\n"
    assert not (tmp_path / "objects" / ("obj_guard" if fail_write else "obj_enemy")).exists()


def test_rename_resources_rejects_collisions_without_changes(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object("obj_rival")
    original = (tmp_path / "demo.yyp").read_bytes()
    with pytest.raises(ValueError, match="already exists"):
        project.preview_resource_renames({"obj_player": "obj_rival"})
    with pytest.raises(ValueError, match="already exists"):
        project.rename_resources({"obj_player": "obj_rival"}, expected_revision="unused")
    with pytest.raises(ValueError, match="Resource not found"):
        project.find_resource_references("obj_missing")
    assert (tmp_path / "demo.yyp").read_bytes() == original
    assert (tmp_path / "objects/obj_player/obj_player.yy").is_file()


def test_rename_rejects_edits_after_preview(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    preview = project.preview_resource_renames({"obj_player": "obj_fighter"})
    with pytest.raises(ValueError, match="requested renames changed"):
        project.rename_resources({"obj_player": "obj_guard"}, preview["revision"])
    assert not (tmp_path / "objects/obj_guard").exists()
    source = tmp_path / "objects/obj_player/Create_0.gml"
    source.write_text("speed = 8;\n", encoding="utf-8")
    with pytest.raises(ValueError, match="since the rename preview"):
        project.rename_resources({"obj_player": "obj_fighter"},
                                 expected_revision=preview["revision"])
    assert source.read_text(encoding="utf-8") == "speed = 8;\n"
    assert not (tmp_path / "objects/obj_fighter").exists()


def test_delete_unreferenced_resource_after_preview(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object("obj_unused")
    order_file = tmp_path / "demo.resource_order"
    order_file.write_text('{"ResourceOrderSettings":['
                          '{"name":"obj_unused","path":"objects/obj_unused/obj_unused.yy"},'
                          '{"name":"obj_player","path":"objects/obj_player/obj_player.yy"}]}',
                          encoding="utf-8")
    preview = project.preview_resource_deletion("obj_unused")
    assert preview["can_delete"] is True
    assert preview["blockers"] == []
    assert "objects/obj_unused/obj_unused.yy" in preview["files"]
    result = project.delete_resource("obj_unused", preview["revision"])
    assert result["files_deleted"] == len(preview["files"])
    assert not (tmp_path / "objects/obj_unused").exists()
    assert project.list_resources() == [{"name": "obj_player", "type": "GMObject",
                                         "path": "objects/obj_player/obj_player.yy"}]
    assert read_yy(order_file)["ResourceOrderSettings"] == [
        {"name": "obj_player", "path": "objects/obj_player/obj_player.yy"}]


def test_delete_resource_reports_external_references(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object("obj_unused")
    source = tmp_path / "objects/obj_player/Create_0.gml"
    source.write_text("instance_create_layer(0, 0, \"Instances\", obj_unused);\n",
                      encoding="utf-8")
    preview = project.preview_resource_deletion("obj_unused")
    assert preview["can_delete"] is False
    assert preview["blockers"][0]["path"] == "objects/obj_player/Create_0.gml"
    with pytest.raises(ValueError, match="still has"):
        project.delete_resource("obj_unused", preview["revision"])
    assert (tmp_path / "objects/obj_unused/obj_unused.yy").is_file()


def test_delete_resource_rejects_changed_preview(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object("obj_unused")
    preview = project.preview_resource_deletion("obj_unused")
    assert project.preview_resource_deletion("obj_player")["can_delete"]
    with pytest.raises(ValueError, match="deletion target changed"):
        project.delete_resource("obj_player", preview["revision"])
    source = tmp_path / "objects/obj_player/Create_0.gml"
    assert source.is_file()
    source.write_text("speed = 5;\n", encoding="utf-8")
    with pytest.raises(ValueError, match="since the deletion preview"):
        project.delete_resource("obj_unused", preview["revision"])
    assert (tmp_path / "objects/obj_unused/obj_unused.yy").is_file()


def test_delete_resource_restores_directory_if_project_write_fails(tmp_path, monkeypatch):
    import gms2_mcp.project as project_module

    project_file = make_project(tmp_path)
    project = GameMakerProject(project_file)
    project.create_object("obj_unused")
    preview = project.preview_resource_deletion("obj_unused")
    original = project_file.read_bytes()

    def fail_write(*_args):
        raise OSError("simulated write failure")

    monkeypatch.setattr(project_module, "_write_many", fail_write)
    with pytest.raises(OSError, match="simulated"):
        project.delete_resource("obj_unused", preview["revision"])
    assert project_file.read_bytes() == original
    assert (tmp_path / "objects/obj_unused/obj_unused.yy").is_file()
    assert not list((tmp_path / "objects").glob(".obj_unused.delete-*"))


def test_delete_resource_rolls_back_new_validation_issues(tmp_path, monkeypatch):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object("obj_unused")
    preview = project.preview_resource_deletion("obj_unused")
    checks = iter([[], [{"code": "new_issue", "resource": "another_asset"}]])
    monkeypatch.setattr(project, "validate_project", lambda: {"issues": next(checks)})
    with pytest.raises(ValueError, match="validation issues"):
        project.delete_resource("obj_unused", preview["revision"])
    assert (tmp_path / "objects/obj_unused/obj_unused.yy").is_file()
    assert project.get_resource("obj_unused")["path"] == "objects/obj_unused/obj_unused.yy"


def test_delete_room_updates_order_but_keeps_final_room(tmp_path):
    from shutil import copytree

    fixture = Path(__file__).parent / "fixtures/gamemaker_2024_13"
    copytree(fixture, tmp_path / "fixture", dirs_exist_ok=True)
    project_file = tmp_path / "fixture/mcp_fixture.yyp"
    project = GameMakerProject(project_file)
    final_room = project.preview_resource_deletion("rm_fixture")
    assert final_room["can_delete"] is False
    project.create_room_from_layout("rm_spare", "rm_fixture")
    preview = project.preview_resource_deletion("rm_spare")
    assert preview["can_delete"] is True
    project.delete_resource("rm_spare", preview["revision"])
    assert [node["roomId"]["name"] for node in read_yy(project_file)["RoomOrderNodes"]] == [
        "rm_fixture"]


def test_nested_room_order_validation_and_edits(tmp_path):
    from shutil import copytree

    fixture = Path(__file__).parent / "fixtures/gamemaker_2024_13"
    copytree(fixture, tmp_path / "fixture", dirs_exist_ok=True)
    project_file = tmp_path / "fixture/mcp_fixture.yyp"
    project = GameMakerProject(project_file)
    project.create_room_from_layout("rm_second", "rm_fixture")
    project.create_room_from_layout("rm_third", "rm_fixture")
    yyp = read_yy(project_file)
    first, second, third = yyp["RoomOrderNodes"]
    yyp["RoomOrderNodes"] = [
        first,
        {"groupName": "Scenes", "children": [
            second, {"groupName": "Later", "children": [third]},
        ]},
    ]
    project_file.write_text(json.dumps(yyp), encoding="utf-8")

    assert project.validate_project()["issues"] == []
    project.set_start_room("rm_third")
    order = read_yy(project_file)["RoomOrderNodes"]
    assert order[0]["groupName"] == "Scenes"
    assert order[0]["children"][0]["groupName"] == "Later"
    assert order[0]["children"][0]["children"][0]["roomId"]["name"] == "rm_third"

    preview = project.preview_resource_deletion("rm_second")
    assert preview["can_delete"] is True
    project.delete_resource("rm_second", preview["revision"])
    assert project.validate_project()["issues"] == []
    order = read_yy(project_file)["RoomOrderNodes"]
    assert order[0]["children"] == [{"groupName": "Later", "children": [third]}]

    order.append(third)
    yyp = read_yy(project_file)
    yyp["RoomOrderNodes"] = order
    project_file.write_text(json.dumps(yyp), encoding="utf-8")
    issues = project.validate_project()["issues"]
    assert any(item["code"] == "duplicate_room_order"
               and item["field"] == "RoomOrderNodes[2].roomId" for item in issues)


def test_nested_final_room_cannot_be_deleted(tmp_path):
    from shutil import copytree

    fixture = Path(__file__).parent / "fixtures/gamemaker_2024_13"
    copytree(fixture, tmp_path / "fixture", dirs_exist_ok=True)
    project_file = tmp_path / "fixture/mcp_fixture.yyp"
    yyp = read_yy(project_file)
    yyp["RoomOrderNodes"] = [{"groupName": "Only", "children": yyp["RoomOrderNodes"]}]
    project_file.write_text(json.dumps(yyp), encoding="utf-8")

    project = GameMakerProject(project_file)
    assert project.validate_project()["issues"] == []
    assert project.preview_resource_deletion("rm_fixture")["can_delete"] is False


def test_asset_group_primitives_keep_sprite_images_in_place(tmp_path):
    from PIL import Image

    project_file = make_project(tmp_path)
    data = read_yy(project_file)
    data["Folders"] = [
        {"folderPath": "folders/Sprites.yy", "name": "Sprites"},
        {"folderPath": "folders/Objects.yy", "name": "Objects"},
    ]
    project_file.write_text(json.dumps(data), encoding="utf-8")
    order_file = project_file.with_suffix(".resource_order")
    order_file.write_text('{"FolderOrderSettings":['
                          '{"name":"Sprites","order":1,"path":"folders/Sprites.yy"}]}',
                          encoding="utf-8")
    image = tmp_path / "source.png"
    Image.new("RGBA", (4, 4), "red").save(image)
    project = GameMakerProject(project_file)
    project.create_sprite("spr_hero", [str(image)], fps=8)
    project.create_sprite("spr_rival", [str(image)], fps=8)
    original_pngs = sorted((tmp_path / "sprites").rglob("*.png"))
    assert project.list_asset_groups() == [
        {"name": "Objects", "path": "folders/Objects.yy"},
        {"name": "Sprites", "path": "folders/Sprites.yy"},
    ]
    characters = project.create_asset_group("folders/Sprites.yy", "Characters")
    fighters = project.create_asset_group(characters["path"], "Fighters")
    body = project.create_asset_group(fighters["path"], "Body")
    assert project.move_resource_to_group("spr_hero", body["path"]) == {
        "resource": "spr_hero", "group": body["path"]}
    project.move_resource_to_group("spr_rival", body["path"])
    assert len(read_yy(project_file)["Folders"]) == 5
    assert len(read_yy(order_file)["FolderOrderSettings"]) == 4
    assert project.get_resource("spr_hero")["metadata"]["parent"] == {
        "name": "Body", "path": "folders/Sprites/Characters/Fighters/Body.yy"}
    assert sorted((tmp_path / "sprites").rglob("*.png")) == original_pngs
    assert project.validate_project()["issues"] == []
    with pytest.raises(ValueError, match="contains resources"):
        project.delete_empty_asset_group(body["path"])
    with pytest.raises(ValueError, match="child groups"):
        project.delete_empty_asset_group(fighters["path"])
    with pytest.raises(ValueError, match="resource type"):
        project.move_resource_to_group("spr_hero", "folders/Objects.yy")
    project.move_resource_to_group("spr_hero", "folders/Sprites.yy")
    project.move_resource_to_group("spr_rival", "folders/Sprites.yy")
    assert project.delete_empty_asset_group(body["path"]) == {"path": body["path"]}
    assert len(read_yy(project_file)["Folders"]) == 4
    assert len(read_yy(order_file)["FolderOrderSettings"]) == 3


def test_asset_group_primitives_reject_invalid_changes(tmp_path):
    project_file = make_project(tmp_path)
    data = read_yy(project_file)
    data["Folders"] = [
        {"folderPath": "folders/Sprites.yy", "name": "Sprites"},
        {"folderPath": "folders/Objects.yy", "name": "Objects"},
    ]
    project_file.write_text(json.dumps(data), encoding="utf-8")
    original = project_file.read_bytes()
    project = GameMakerProject(project_file)
    with pytest.raises(ValueError, match="Invalid asset group name"):
        project.create_asset_group("folders/Sprites.yy", "../Outside")
    with pytest.raises(ValueError, match="not found"):
        project.move_resource_to_group("obj_player", "folders/Sprites/Outside.yy")
    with pytest.raises(ValueError, match="no valid Asset Browser parent"):
        project.move_resource_to_group("obj_player", "folders/Sprites.yy")
    with pytest.raises(ValueError, match="top-level"):
        project.delete_empty_asset_group("folders/Sprites.yy")
    assert project_file.read_bytes() == original


def test_validate_project_reports_missing_and_mismatched_sprite_files(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "source.png"
    Image.new("RGBA", (4, 4), "red").save(source)
    project.create_sprite("spr_test", [str(source)], fps=8)
    assert project.validate_project() == {"resources": 2, "sprites": 1, "issues": []}

    sprite_dir = tmp_path / "sprites" / "spr_test"
    frame = next(sprite_dir.glob("*.png"))
    Image.new("RGBA", (2, 2), "red").save(frame)
    result = project.validate_project()
    assert len(result["issues"]) == 1
    assert "PNG size" in result["issues"][0]["message"]

    frame.unlink()
    result = project.validate_project()
    assert len(result["issues"]) == 1
    assert "source.png" not in result["issues"][0]["path"]

    (tmp_path / "objects" / "obj_player" / "obj_player.yy").unlink()
    result = project.validate_project()
    assert len(result["issues"]) == 2


def test_validate_project_rejects_truncated_sprite_png(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "source.png"
    Image.new("RGBA", (4, 4), "red").save(source)
    project.create_sprite("spr_test", [str(source)], fps=8)
    for image in (tmp_path / "sprites/spr_test").rglob("*.png"):
        image.write_bytes(image.read_bytes()[:24])

    issues = project.validate_project()["issues"]
    assert len([issue for issue in issues if issue["code"] == "unreadable_sprite_image"]) == 2


def test_named_lookup_reads_only_requested_resource(tmp_path, monkeypatch):
    import gms2_mcp.project as project_module

    project_file = make_project(tmp_path)
    data = read_yy(project_file)
    data["resources"].insert(0, {
        "id": {"name": "unrelated", "path": "objects/missing/missing.yy"}
    })
    project_file.write_text(json.dumps(data), encoding="utf-8")
    read_paths = []
    original = project_module.read_yy

    def tracked_read(path):
        read_paths.append(path)
        return original(path)

    monkeypatch.setattr(project_module, "read_yy", tracked_read)
    project = GameMakerProject(project_file)
    assert project.get_resource("obj_player")["metadata"]["name"] == "obj_player"
    assert read_paths == [project_file, tmp_path / "objects/obj_player/obj_player.yy"]
    project.create_object_event("obj_player", "Draw")
    project.set_object_event_code("obj_player", "Draw", "draw_self();")
    assert all("missing" not in str(path) for path in read_paths)

    data["resources"].append(data["resources"][1])
    project_file.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="More than one resource"):
        project.get_resource("obj_player")


def test_rejects_paths_outside_project(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    with pytest.raises(ValueError, match="leaves project directory"):
        project.read_gml("../outside.gml")


def test_replace_gml_requires_one_match_and_preserves_file_layout(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    path = tmp_path / "objects" / "obj_player" / "Create_0.gml"
    path.write_bytes(b"\xef\xbb\xbfspeed = 4;\r\nhealth = 10;\r\n")
    relative = "objects/obj_player/Create_0.gml"
    original = project.read_gml(relative)
    assert original == "speed = 4;\r\nhealth = 10;\r\n"
    project.replace_gml(relative, original, original.replace("speed = 4;", "speed = 5;"))
    assert path.read_bytes() == b"\xef\xbb\xbfspeed = 5;\r\nhealth = 10;\r\n"
    original = path.read_bytes()
    with pytest.raises(ValueError, match="found 0"):
        project.replace_gml("objects/obj_player/Create_0.gml", "missing", "other")
    with pytest.raises(ValueError, match="found 2"):
        project.replace_gml("objects/obj_player/Create_0.gml", "=", "changed")
    with pytest.raises(ValueError, match="must not be empty"):
        project.replace_gml("objects/obj_player/Create_0.gml", "", "changed")
    with pytest.raises(ValueError, match="leaves project directory"):
        project.replace_gml("../outside.gml", "x", "y")
    assert path.read_bytes() == original


def test_replace_gml_batch_validates_before_writing(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    path = tmp_path / "objects" / "obj_player" / "Create_0.gml"
    path.write_bytes(b"speed = 4;\r\nhealth = 10;\r\n")
    edits = [
        {"relative_path": "objects/obj_player/Create_0.gml",
         "old": "speed = 4;", "new": "speed = 5;"},
        {"relative_path": "objects/obj_player/Create_0.gml",
         "old": "health = 10;", "new": "health = 12;"},
    ]
    with pytest.raises(ValueError, match="found 0"):
        project.replace_gml_batch(edits + [
            {"relative_path": "objects/obj_player/Create_0.gml",
             "old": "missing", "new": "other"}
        ])
    assert path.read_bytes() == b"speed = 4;\r\nhealth = 10;\r\n"
    result = project.replace_gml_batch(edits)
    assert result["files"] == 1 and result["replacements"] == 2
    assert len(result["revision"]) == 64
    assert path.read_bytes() == b"speed = 5;\r\nhealth = 12;\r\n"


def test_replace_gml_batch_dry_run_across_files(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "objects" / "obj_player" / "Create_0.gml"
    second = tmp_path / "objects" / "obj_player" / "Step_0.gml"
    first.write_text("speed = 4;", encoding="utf-8")
    second.write_text("health = 10;", encoding="utf-8")
    edits = [
        {"relative_path": "objects/obj_player/Create_0.gml",
         "old": "speed = 4;", "new": "speed = 5;"},
        {"relative_path": "objects/obj_player/Step_0.gml",
         "old": "health = 10;", "new": "health = 12;"},
    ]
    preview = project.replace_gml_batch(edits, dry_run=True)
    assert preview["files"] == 2 and preview["replacements"] == 2
    assert first.read_text(encoding="utf-8") == "speed = 4;"
    assert second.read_text(encoding="utf-8") == "health = 10;"
    with pytest.raises(ValueError, match="requested replacements changed"):
        project.replace_gml_batch([{**edits[0], "new": "speed = 99;"}, edits[1]],
                                  expected_revision=preview["revision"])
    assert first.read_text(encoding="utf-8") == "speed = 4;"
    assert second.read_text(encoding="utf-8") == "health = 10;"
    project.replace_gml_batch(edits, expected_revision=preview["revision"])
    assert first.read_text(encoding="utf-8") == "speed = 5;"
    assert second.read_text(encoding="utf-8") == "health = 12;"


def test_replace_gml_rejects_edits_after_dry_run(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "objects/obj_player/Create_0.gml"
    edits = [{"relative_path": "objects/obj_player/Create_0.gml",
              "old": "speed = 4;", "new": "speed = 5;"}]
    preview = project.replace_gml_batch(edits, dry_run=True)
    source.write_text("// IDE change\nspeed = 4;\n", encoding="utf-8")
    with pytest.raises(ValueError, match="since the dry run"):
        project.replace_gml_batch(edits, expected_revision=preview["revision"])
    assert source.read_text(encoding="utf-8").startswith("// IDE change")


def test_metadata_write_rejects_external_change(tmp_path):
    from gms2_mcp.metadata import _write_yy

    source = make_project(tmp_path)
    data = read_yy(source)
    data["newField"] = 1
    source.write_text('{"resources":[],"ideField":true}', encoding="utf-8")
    with pytest.raises(ValueError, match="changed since it was read"):
        _write_yy(source, data)
    assert read_yy(source)["ideField"] is True


def test_batch_rolls_back_own_edit_but_preserves_external_change(tmp_path, monkeypatch):
    import gms2_mcp.metadata as metadata_module

    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "objects/obj_player/Create_0.gml"
    second = tmp_path / "objects/obj_player/Step_0.gml"
    second.write_text("health = 10;", encoding="utf-8")
    original = metadata_module._atomic_write

    def concurrent_edit(path, content, *, expected):
        if path == second:
            second.write_text("health = 99;", encoding="utf-8")
        original(path, content, expected=expected)

    monkeypatch.setattr(metadata_module, "_atomic_write", concurrent_edit)
    with pytest.raises(ValueError, match="changed since it was read"):
        project.replace_gml_batch([
            {"relative_path": "objects/obj_player/Create_0.gml",
             "old": "speed = 4;", "new": "speed = 5;"},
            {"relative_path": "objects/obj_player/Step_0.gml",
             "old": "health = 10;", "new": "health = 12;"},
        ])
    assert first.read_text(encoding="utf-8") == "speed = 4;\n"
    assert second.read_text(encoding="utf-8") == "health = 99;"


def test_batch_does_not_undo_external_edit_to_already_written_file(tmp_path, monkeypatch):
    import gms2_mcp.metadata as metadata_module

    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "objects/obj_player/Create_0.gml"
    second = tmp_path / "objects/obj_player/Step_0.gml"
    second.write_text("health = 10;", encoding="utf-8")
    original = metadata_module._atomic_write

    def concurrent_edit(path, content, *, expected):
        if path == second:
            first.write_text("// IDE saved here\n", encoding="utf-8")
            raise OSError("simulated failure")
        original(path, content, expected=expected)

    monkeypatch.setattr(metadata_module, "_atomic_write", concurrent_edit)
    with pytest.raises(ValueError, match="Could not safely roll back"):
        project.replace_gml_batch([
            {"relative_path": "objects/obj_player/Create_0.gml",
             "old": "speed = 4;", "new": "speed = 5;"},
            {"relative_path": "objects/obj_player/Step_0.gml",
             "old": "health = 10;", "new": "health = 12;"},
        ])
    assert first.read_text(encoding="utf-8") == "// IDE saved here\n"


def test_replace_gml_batch_restores_prior_files_after_write_failure(tmp_path, monkeypatch):
    import gms2_mcp.metadata as metadata_module

    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "objects/obj_player/Create_0.gml"
    second = tmp_path / "objects/obj_player/Step_0.gml"
    second.write_text("health = 10;", encoding="utf-8")
    original = metadata_module._atomic_write
    failed = False

    def fail_second_file(path, content, *, expected):
        nonlocal failed
        if path == second and not failed:
            failed = True
            raise OSError("simulated write failure")
        original(path, content, expected=expected)

    monkeypatch.setattr(metadata_module, "_atomic_write", fail_second_file)
    with pytest.raises(OSError, match="simulated"):
        project.replace_gml_batch([
            {"relative_path": "objects/obj_player/Create_0.gml",
             "old": "speed = 4;", "new": "speed = 5;"},
            {"relative_path": "objects/obj_player/Step_0.gml",
             "old": "health = 10;", "new": "health = 12;"},
        ])
    assert first.read_text(encoding="utf-8") == "speed = 4;\n"
    assert second.read_text(encoding="utf-8") == "health = 10;"


def test_validate_project_reports_missing_script_and_supported_event(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_script("scr_example")
    project.set_script_code("scr_example", "function example() {}")
    project.create_object_event("obj_player", "Draw")
    project.set_object_event_code("obj_player", "Draw", "draw_self();")
    (tmp_path / "scripts/scr_example/scr_example.gml").unlink()
    (tmp_path / "objects/obj_player/Draw_0.gml").unlink()
    issues = project.validate_project()["issues"]
    assert {issue["message"] for issue in issues} == {
        "Missing script GML file", "Missing object event GML file"
    }


def test_create_script_removes_unpublished_files_after_failure(tmp_path, monkeypatch):
    import gms2_mcp.project as project_module

    project = GameMakerProject(make_project(tmp_path))

    def fail_publish(*args, **kwargs):
        raise OSError("simulated publish failure")

    monkeypatch.setattr(project_module, "_append_yy_array", fail_publish)
    with pytest.raises(OSError, match="simulated"):
        project.create_script("scr_example")
    assert not (tmp_path / "scripts/scr_example").exists()
    assert project._resource_reference("scr_example") is None


def test_create_sprite_from_region_crops_atlas(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "atlas.png"
    image = Image.new("RGBA", (8, 4), "red")
    image.paste("blue", (4, 0, 8, 4))
    image.save(source)
    project.create_sprite_from_region("spr_blue", str(source), 4, 0, 4, 4, fps=8)
    sprite = tmp_path / "sprites/spr_blue"
    frame = next(sprite.glob("*.png"))
    with Image.open(frame) as cropped:
        assert cropped.size == (4, 4)
        assert cropped.getpixel((0, 0)) == (0, 0, 255, 255)
    with pytest.raises(ValueError, match="within the source"):
        project.create_sprite_from_region("spr_bad", str(source), 7, 0, 4, 4, fps=8)


def test_create_script(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    code = "function answer() { return 42; }\n"
    result = project.create_script("scr_example")
    assert result["path"] == "scripts/scr_example/scr_example.yy"
    assert project.get_resource("scr_example")["metadata"]["resourceType"] == "GMScript"
    assert project.read_gml("scripts/scr_example/scr_example.gml") == ""
    project.set_script_code("scr_example", code)
    assert project.read_gml("scripts/scr_example/scr_example.gml") == code
    project.set_script_code("scr_example", "function answer() { return 43; }\n")
    assert project.read_gml("scripts/scr_example/scr_example.gml") == "function answer() { return 43; }\n"
    with pytest.raises(ValueError, match="already exists"):
        project.create_script("scr_example")


def test_script_and_event_updates_preserve_bom(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_script("scr_example")
    project.create_object("obj_new")
    project.create_object_event("obj_new", "Create")
    script = tmp_path / "scripts/scr_example/scr_example.gml"
    event = tmp_path / "objects/obj_new/Create_0.gml"
    script.write_bytes(b"\xef\xbb\xbfold")
    event.write_bytes(b"\xef\xbb\xbfold")

    project.set_script_code("scr_example", "new")
    project.set_object_event_code("obj_new", "Create", "new")
    assert script.read_bytes() == b"\xef\xbb\xbfnew"
    assert event.read_bytes() == b"\xef\xbb\xbfnew"
    assert not script.with_suffix(".gml.tmp").exists()
    assert not event.with_suffix(".gml.tmp").exists()


def test_code_setters_repair_text_scripts_and_preserve_visual_sources(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_script("scr_example")
    project.create_object_event("obj_player", "Draw")
    script = tmp_path / "scripts/scr_example/scr_example.gml"
    event = tmp_path / "objects/obj_player/Draw_0.gml"
    script.unlink()
    project.set_script_code("scr_example", "function scr_example() {}")
    assert script.is_file()
    script_metadata = read_yy(script.with_suffix(".yy"))
    script_metadata["isDnD"] = True
    script.with_suffix(".yy").write_text(json.dumps(script_metadata), encoding="utf-8")
    object_file = event.parent / "obj_player.yy"
    object_metadata = read_yy(object_file)
    object_metadata["eventList"][0]["isDnD"] = True
    object_file.write_text(json.dumps(object_metadata), encoding="utf-8")
    original_script, original_event = script.read_bytes(), event.read_bytes()

    with pytest.raises(ValueError, match="GML Visual"):
        project.set_script_code("scr_example", "replacement")
    with pytest.raises(ValueError, match="GML Visual"):
        project.set_object_event_code("obj_player", "Draw", "replacement")
    assert script.read_bytes() == original_script
    assert event.read_bytes() == original_event


def test_rejects_invalid_metadata(tmp_path):
    path = tmp_path / "invalid.yy"
    path.write_text(json.dumps([1, 2]), encoding="utf-8")
    with pytest.raises(ValueError, match="Expected a JSON object"):
        read_yy(path)


def test_create_object_and_place_instance(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Room1"
    room_dir.mkdir(parents=True)
    (room_dir / "Room1.yy").write_text(json.dumps({
        "resourceType": "GMRoom",
        "layers": [{"name": "Instances", "resourceType": "GMRInstanceLayer", "instances": []}],
        "instanceCreationOrder": [],
    }), encoding="utf-8")
    project_data = read_yy(project_file)
    project_data["resources"].append({"id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}})
    project_file.write_text(json.dumps(project_data), encoding="utf-8")

    project = GameMakerProject(project_file)
    project.create_object("obj_actor")
    assert project.get_resource("obj_actor")["metadata"]["eventList"] == []
    assert project.get_resource("obj_actor")["metadata"]["spriteId"] is None
    for event in ("Create", "Draw", "Draw GUI"):
        project.create_object_event("obj_actor", event)
    with pytest.raises(ValueError, match="already exists"):
        project.create_object_event("obj_actor", "Draw")
    with pytest.raises(ValueError, match="not found"):
        project.set_object_event_code("obj_actor", "Step", "speed = 4;")
    project.set_object_event_code("obj_actor", "Create", "health = 100;\n")
    project.set_object_event_code("obj_actor", "Draw", "draw_self();\n")
    project.set_object_event_code("obj_actor", "Draw GUI", 'draw_text(4, 4, "HP");\n')
    assert project.get_resource("obj_actor")["metadata"]["eventList"][0]["eventType"] == 0
    assert project.read_gml("objects/obj_actor/Create_0.gml") == "health = 100;\n"
    assert project.read_gml("objects/obj_actor/Draw_0.gml") == "draw_self();\n"
    assert project.read_gml("objects/obj_actor/Draw_64.gml") == 'draw_text(4, 4, "HP");\n'
    assert any(event["eventType"] == 8 and event["eventNum"] == 64
               for event in project.get_resource("obj_actor")["metadata"]["eventList"])
    project.set_object_event_code("obj_actor", "Create", "health = 80;\n")
    project.remove_object_event("obj_actor", "Draw")
    assert project.read_gml("objects/obj_actor/Create_0.gml") == "health = 80;\n"
    assert not (tmp_path / "objects" / "obj_actor" / "Draw_0.gml").exists()
    assert [event["eventType"] for event in project.get_resource("obj_actor")["metadata"]["eventList"]] == [0, 8]
    with pytest.raises(ValueError, match="not found"):
        project.remove_object_event("obj_actor", "Draw")

    project.create_object_event("obj_actor", "Draw")
    project.set_object_event_code("obj_actor", "Draw", "draw_self();\n")
    project.set_object_event_code("obj_actor", "Draw", "draw_text(x, y, \"HP\");\n")
    assert [event["eventType"] for event in project.get_resource("obj_actor")["metadata"]["eventList"]] == [0, 8, 8]
    assert project.read_gml("objects/obj_actor/Draw_0.gml") == 'draw_text(x, y, "HP");\n'

    placed = project.place_instance("Room1", "obj_actor", "Instances", 32, 48)
    assert project.list_instances("Room1")[0]["name"] == placed["name"]
    project.move_instance("Room1", placed["name"], 64, 96)
    assert project.list_instances("Room1")[0]["x"] == 64
    assert read_yy(room_dir / "Room1.yy")["instanceCreationOrder"][0]["name"] == placed["name"]


def test_rejects_invalid_edits_without_changing_project(tmp_path):
    project_file = make_project(tmp_path)
    original = project_file.read_bytes()
    project = GameMakerProject(project_file)
    with pytest.raises(ValueError, match="Resource names"):
        project.create_object("../bad")
    assert project_file.read_bytes() == original


def test_missing_event_source_can_be_repaired_or_removed(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object_event("obj_player", "Draw")
    path = tmp_path / "objects/obj_player/Draw_0.gml"
    path.unlink()
    assert [item["code"] for item in project.validate_project()["issues"]] == ["missing_event_source"]
    project.set_object_event_code("obj_player", "Draw", "draw_self();\n")
    assert project.read_gml("objects/obj_player/Draw_0.gml") == "draw_self();\n"
    path.unlink()
    project.remove_object_event("obj_player", "Draw")
    assert project.list_object_events("obj_player") == []
    assert project.validate_project()["issues"] == []


def test_duplicate_object_events_are_reported(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object_event("obj_player", "Draw")
    path = tmp_path / "objects/obj_player/obj_player.yy"
    metadata = read_yy(path)
    metadata["eventList"].append(metadata["eventList"][0])
    path.write_text(json.dumps(metadata), encoding="utf-8")
    assert [item["code"] for item in project.validate_project()["issues"]] == ["duplicate_object_event"]


def test_draw_gui_event_can_be_added_and_removed(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object_event("obj_player", "Draw GUI")
    project.set_object_event_code("obj_player", "Draw GUI", "draw_text(16, 16, \"HUD\");\n")
    events = project.get_resource("obj_player")["metadata"]["eventList"]
    assert any(event["eventType"] == 8 and event["eventNum"] == 64 for event in events)
    assert project.read_gml("objects/obj_player/Draw_64.gml") == 'draw_text(16, 16, "HUD");\n'

    project.remove_object_event("obj_player", "Draw GUI")
    assert not (tmp_path / "objects" / "obj_player" / "Draw_64.gml").exists()
    assert project.get_resource("obj_player")["metadata"]["eventList"] == []


def test_gesture_event_lifecycle(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    cases = [
        ("Gesture", 0, "Gesture_0.gml", 13),
        ("Gesture", 76, "Gesture_76.gml", 13),
    ]
    for name, number, filename, event_type in cases:
        project.create_object_event("obj_player", name, number)
        project.set_object_event_code("obj_player", name, "show_debug_message(1);\n", number)
        source = f"objects/obj_player/{filename}"
        assert project.read_gml(source) == "show_debug_message(1);\n"
        assert any(item["event_name"] == name and item["event_number"] == number
                   and item["event_type"] == event_type and item["source"] == source
                   and item["source_exists"]
                   for item in project.list_object_events("obj_player"))
    assert project.validate_project()["issues"] == []
    for name, number, filename, _ in cases:
        project.remove_object_event("obj_player", name, number)
        assert not (tmp_path / "objects/obj_player" / filename).exists()
    assert project.get_resource("obj_player")["metadata"]["eventList"] == []


def test_object_event_families_and_collision_targets(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object("obj_enemy")
    project.create_object("obj_wall")
    cases = [
        ("Alarm", 3, "Alarm_3.gml", 2),
        ("Key Press", 65, "KeyPress_65.gml", 9),
        ("Mouse", 53, "Mouse_53.gml", 6),
        ("Async", 68, "Other_68.gml", 7),
        ("Draw", 72, "Draw_72.gml", 8),
        ("Clean Up", 0, "CleanUp_0.gml", 12),
    ]
    for name, number, filename, event_type in cases:
        project.create_object_event("obj_player", name, number)
        project.set_object_event_code("obj_player", name, "show_debug_message(1);\n", number)
        assert project.read_gml(f"objects/obj_player/{filename}") == "show_debug_message(1);\n"
        assert any(item["event_type"] == event_type and item["event_number"] == number
                   for item in project.list_object_events("obj_player"))

    project.create_object_event("obj_player", "Collision", collision_object="obj_enemy")
    project.create_object_event("obj_player", "Collision", collision_object="obj_wall")
    project.set_object_event_code(
        "obj_player", "Collision", "instance_destroy();\n", collision_object="obj_enemy"
    )
    events = project.get_resource("obj_player")["metadata"]["eventList"]
    targets = [item["collisionObjectId"] for item in events if item["eventType"] == 4]
    assert {item["name"] for item in targets} == {"obj_enemy", "obj_wall"}
    assert project.read_gml("objects/obj_player/Collision_obj_enemy.gml") == "instance_destroy();\n"
    assert all(item["source_exists"] for item in project.list_object_events("obj_player"))

    project.remove_object_event("obj_player", "Collision", collision_object="obj_enemy")
    assert not (tmp_path / "objects/obj_player/Collision_obj_enemy.gml").exists()
    assert (tmp_path / "objects/obj_player/Collision_obj_wall.gml").exists()
    project.remove_object_event("obj_player", "Alarm", 3)
    assert not (tmp_path / "objects/obj_player/Alarm_3.gml").exists()


def test_object_event_validation_covers_new_families(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    project.create_object_event("obj_player", "Async", 68)
    (tmp_path / "objects/obj_player/Other_68.gml").unlink()
    assert any(issue["message"] == "Missing object event GML file"
               and issue["path"].replace("\\", "/") == "objects/obj_player/Other_68.gml"
               for issue in project.validate_project()["issues"])


def test_object_event_rejects_invalid_subevents(tmp_path):
    project = GameMakerProject(make_project(tmp_path))
    for name, number in (("Alarm", 12), ("Mouse", 49), ("Async", 5),
                         ("Key Release", 300), ("Create", 1),
                         ("Gesture", 13), ("Gesture", 63), ("Gesture", 77)):
        with pytest.raises(ValueError):
            project.create_object_event("obj_player", name, number)
    with pytest.raises(ValueError, match="collision_object"):
        project.create_object_event("obj_player", "Collision")
    with pytest.raises(ValueError, match="collision_object"):
        project.create_object_event("obj_player", "Alarm", 0, "obj_player")
    with pytest.raises(ValueError, match="not found"):
        project.create_object_event("obj_player", "Collision", collision_object="missing")
    with pytest.raises(ValueError, match="resource name"):
        project.create_object_event("obj_player", "Collision", collision_object="../escape")


def test_sets_room_background(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Room1"
    sprite_dir = tmp_path / "sprites" / "spr_floor"
    room_dir.mkdir(parents=True)
    sprite_dir.mkdir(parents=True)
    (room_dir / "Room1.yy").write_text(json.dumps({
        "resourceType": "GMRoom", "layers": [
            {"name": "Background", "resourceType": "GMRBackgroundLayer",
             "spriteId": None, "stretch": False, "colour": 4278190080},
            {"name": "Sky", "resourceType": "GMRBackgroundLayer",
             "spriteId": None, "stretch": True, "colour": 4294967295},
        ],
    }), encoding="utf-8")
    (sprite_dir / "spr_floor.yy").write_text('{"resourceType":"GMSprite"}', encoding="utf-8")
    data = read_yy(project_file)
    data["resources"].extend([
        {"id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}},
        {"id": {"name": "spr_floor", "path": "sprites/spr_floor/spr_floor.yy"}},
    ])
    project_file.write_text(json.dumps(data), encoding="utf-8")

    project = GameMakerProject(project_file)
    project.set_room_background("Room1", "Background", "spr_floor")
    layer = read_yy(room_dir / "Room1.yy")["layers"][0]
    assert layer["spriteId"]["name"] == "spr_floor"
    assert layer["stretch"] is False
    assert layer["colour"] == 4278190080
    assert read_yy(room_dir / "Room1.yy")["layers"][1]["spriteId"] is None

    project.set_room_background_properties("Room1", "Background", stretch=True)
    layer = read_yy(room_dir / "Room1.yy")["layers"][0]
    assert layer["stretch"] is True
    assert layer["colour"] == 4278190080
    project.set_room_background_properties("Room1", "Background", colour=4294967295)
    assert read_yy(room_dir / "Room1.yy")["layers"][0]["colour"] == 4294967295
    project.set_room_background("Room1", "Background", None)
    cleared = read_yy(room_dir / "Room1.yy")["layers"][0]
    assert (cleared["spriteId"], cleared["stretch"], cleared["colour"]) == (None, True, 4294967295)

    original = (room_dir / "Room1.yy").read_bytes()
    with pytest.raises(ValueError, match="not found"):
        project.set_room_background("Room1", "Missing", "spr_floor")
    with pytest.raises(ValueError, match="Specify"):
        project.set_room_background_properties("Room1", "Background")
    with pytest.raises(ValueError, match="boolean"):
        project.set_room_background_properties("Room1", "Background", stretch=1)
    with pytest.raises(ValueError, match="colour integer"):
        project.set_room_background_properties("Room1", "Background", colour=-1)
    assert (room_dir / "Room1.yy").read_bytes() == original


def test_appends_to_formatted_room_without_trailing_commas(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Room1"
    room_dir.mkdir(parents=True)
    (room_dir / "Room1.yy").write_text(json.dumps({
        "resourceType": "GMRoom",
        "instanceCreationOrder": [{"name": "existing"}],
        "layers": [
            {"name": "Other", "resourceType": "GMRInstanceLayer", "instances": []},
            {"name": "Instances", "resourceType": "GMRInstanceLayer",
             "instances": [{"name": "existing"}]},
        ],
    }, indent=2), encoding="utf-8")
    data = read_yy(project_file)
    data["resources"].append({"id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}})
    project_file.write_text(json.dumps(data), encoding="utf-8")

    project = GameMakerProject(project_file)
    project.place_instance("Room1", "obj_player", "Instances", 10, 20)
    room = read_yy(room_dir / "Room1.yy")
    assert len(room["instanceCreationOrder"]) == 2
    assert room["layers"][0]["instances"] == []
    assert len(room["layers"][1]["instances"]) == 2
    before = (room_dir / "Room1.yy").read_bytes()
    with pytest.raises(ValueError, match="not found or ambiguous"):
        project.place_instance("Room1", "obj_player", "Missing", 10, 20)
    assert (room_dir / "Room1.yy").read_bytes() == before


def test_room_layers_and_instance_edits(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Room1"
    room_dir.mkdir(parents=True)
    room_file = room_dir / "Room1.yy"
    room_file.write_text(json.dumps({
        "resourceType": "GMRoom", "layers": [
            {"name": "Root", "resourceType": "GMRInstanceLayer",
             "instances": [], "layers": [], "depth": 0, "visible": True},
        ], "instanceCreationOrder": [],
    }), encoding="utf-8")
    data = read_yy(project_file)
    data["resources"].append({"id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}})
    project_file.write_text(json.dumps(data), encoding="utf-8")
    project = GameMakerProject(project_file)

    project.create_room_layer("Room1", "Actors", "instance", -10, "Root")
    project.create_room_layer("Room1", "Sky", "background", 100)
    assert project.list_room_layers("Room1") == [
        {"name": "Root", "type": "GMRInstanceLayer", "depth": 0,
         "visible": True, "parent": None},
        {"name": "Actors", "type": "GMRInstanceLayer", "depth": -10,
         "visible": True, "parent": "Root"},
        {"name": "Sky", "type": "GMRBackgroundLayer", "depth": 100,
         "visible": True, "parent": None},
    ]
    assert read_yy(room_file)["layers"][1]["spriteId"] is None
    project.set_room_layer_depth("Room1", "Actors", -20)
    project.set_room_layer_visibility("Room1", "Actors", False)
    assert project.list_room_layers("Room1")[1]["depth"] == -20
    assert project.list_room_layers("Room1")[1]["visible"] is False
    assert read_yy(room_file)["layers"][0]["layers"][0]["userdefinedDepth"] is True

    placed = project.place_instance("Room1", "obj_player", "Actors", 10, 20)
    name = placed["name"]
    project.move_instance("Room1", name, 30, 40)
    project.set_instance_scale("Room1", name, 1.5, 0.75)
    project.set_instance_rotation("Room1", name, 45)
    assert project.list_instances("Room1") == [{
        "name": name, "object": "obj_player", "x": 30, "y": 40,
        "layer": "Actors", "scaleX": 1.5, "scaleY": 0.75, "rotation": 45,
    }]
    with pytest.raises(ValueError, match="not empty"):
        project.delete_empty_room_layer("Room1", "Actors")
    with pytest.raises(ValueError, match="not empty"):
        project.delete_empty_room_layer("Room1", "Root")
    project.move_instance_to_layer("Room1", name, "Root")
    assert project.list_instances("Room1")[0]["layer"] == "Root"
    assert len(read_yy(room_file)["instanceCreationOrder"]) == 1
    project.remove_instance("Room1", name)
    assert project.list_instances("Room1") == []
    assert read_yy(room_file)["instanceCreationOrder"] == []
    project.delete_empty_room_layer("Room1", "Actors")
    project.delete_empty_room_layer("Room1", "Sky")
    assert [layer["name"] for layer in read_yy(room_file)["layers"]] == ["Root"]


def test_room_edits_reject_invalid_values_without_writing(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Room1"
    room_dir.mkdir(parents=True)
    room_file = room_dir / "Room1.yy"
    room_file.write_text(json.dumps({
        "resourceType": "GMRoom", "layers": [
            {"name": "Instances", "resourceType": "GMRInstanceLayer", "instances": [
                {"name": "inst_a", "objectId": {"name": "obj_player"}, "x": 0, "y": 0},
            ]},
        ], "instanceCreationOrder": [],
    }), encoding="utf-8")
    data = read_yy(project_file)
    data["resources"].append({"id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}})
    project_file.write_text(json.dumps(data), encoding="utf-8")
    project = GameMakerProject(project_file)
    original = room_file.read_bytes()
    with pytest.raises(ValueError, match="already exists"):
        project.create_room_layer("Room1", "Instances", "instance", 0)
    with pytest.raises(ValueError, match="conflicts"):
        project.create_room_layer("Room1", "inst_a", "instance", 0)
    with pytest.raises(ValueError, match="Layer type"):
        project.create_room_layer("Room1", "Other", "tile", 0)
    with pytest.raises(ValueError, match="depth"):
        project.set_room_layer_depth("Room1", "Instances", 20000)
    with pytest.raises(ValueError, match="Visible"):
        project.set_room_layer_visibility("Room1", "Instances", 1)
    with pytest.raises(ValueError, match="finite"):
        project.move_instance("Room1", "inst_a", float("nan"), 0)
    with pytest.raises(ValueError, match="finite"):
        project.set_instance_scale("Room1", "inst_a", 1, float("inf"))
    with pytest.raises(ValueError, match="finite"):
        project.set_instance_rotation("Room1", "inst_a", float("nan"))
    with pytest.raises(ValueError, match="creation-order"):
        project.remove_instance("Room1", "inst_a")
    assert room_file.read_bytes() == original


def test_validate_project_reports_duplicate_room_identifiers(tmp_path):
    from PIL import Image

    project_file = make_project(tmp_path)
    project = GameMakerProject(project_file)
    source = tmp_path / "source.png"
    Image.new("RGBA", (2, 2), "red").save(source)
    project.create_sprite("spr_test", [str(source)], fps=8)
    room_dir = tmp_path / "rooms/Room1"
    room_dir.mkdir(parents=True)
    reference = {"name": "obj_player", "path": "objects/obj_player/obj_player.yy"}
    sprite = {"name": "spr_test", "path": "sprites/spr_test/spr_test.yy"}
    room_file = room_dir / "Room1.yy"
    room_file.write_text(json.dumps({
        "resourceType": "GMRoom", "name": "Room1",
        "layers": [
            {"name": "Repeated", "resourceType": "GMRInstanceLayer",
             "instances": [{"name": "inst_a", "objectId": reference},
                           {"name": "inst_a", "objectId": reference}]},
            {"name": "Repeated", "resourceType": "GMRAssetLayer", "assets": [
                {"name": "graphic_a", "resourceType": "GMRSpriteGraphic", "spriteId": sprite},
                {"name": "graphic_a", "resourceType": "GMRSpriteGraphic", "spriteId": sprite},
            ]},
        ],
        "instanceCreationOrder": [{"name": "inst_a"}],
    }), encoding="utf-8")
    project_data = read_yy(project_file)
    project_data["resources"].append({
        "id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"},
    })
    project_data["RoomOrderNodes"] = [{
        "roomId": {"name": "Room1", "path": "rooms/Room1/Room1.yy"},
    }]
    project_file.write_text(json.dumps(project_data), encoding="utf-8")

    issues = GameMakerProject(project_file).validate_project()["issues"]
    assert {issue["code"] for issue in issues} == {
        "duplicate_room_layer_name", "duplicate_room_instance_name",
        "duplicate_room_sprite_name",
    }


def test_room_sprite_asset_layers(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Room1"
    room_dir.mkdir(parents=True)
    room_file = room_dir / "Room1.yy"
    room_file.write_text(json.dumps({
        "resourceType": "GMRoom", "layers": [], "instanceCreationOrder": [],
    }), encoding="utf-8")
    sprite_dir = tmp_path / "sprites" / "spr_tree"
    sprite_dir.mkdir(parents=True)
    (sprite_dir / "spr_tree.yy").write_text(
        json.dumps({"resourceType": "GMSprite", "name": "spr_tree"}), encoding="utf-8"
    )
    data = read_yy(project_file)
    data["resources"].extend([
        {"id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}},
        {"id": {"name": "spr_tree", "path": "sprites/spr_tree/spr_tree.yy"}},
    ])
    data["RoomOrderNodes"] = [
        {"roomId": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}},
    ]
    project_file.write_text(json.dumps(data), encoding="utf-8")
    project = GameMakerProject(project_file)

    project.create_room_layer("Room1", "Scenery", "asset", 100)
    project.create_room_layer("Room1", "Foreground", "asset", -100, "Scenery")
    placed = project.place_sprite_element("Room1", "spr_tree", "Scenery", 40, 60)
    name = placed["name"]
    element = read_yy(room_file)["layers"][0]["assets"][0]
    assert element["$GMRSpriteGraphic"] == "v1"
    assert element["resourceVersion"] == "2.0"
    assert element["spriteId"] == {
        "name": "spr_tree", "path": "sprites/spr_tree/spr_tree.yy",
    }
    with pytest.raises(ValueError, match="not empty"):
        project.delete_empty_room_layer("Room1", "Scenery")

    project.move_sprite_element("Room1", name, 80, 90)
    project.set_sprite_element_scale("Room1", name, 2, 0.5)
    project.set_sprite_element_rotation("Room1", name, 30)
    project.move_sprite_element_to_layer("Room1", name, "Foreground")
    assert project.list_sprite_elements("Room1") == [{
        "name": name, "sprite": "spr_tree", "layer": "Foreground",
        "x": 80, "y": 90, "scaleX": 2, "scaleY": 0.5, "rotation": 30,
    }]
    project.create_room_from_layout("RoomCopy", "Room1")
    assert project.list_sprite_elements("RoomCopy") == []
    assert [layer["type"] for layer in project.list_room_layers("RoomCopy")] == [
        "GMRAssetLayer", "GMRAssetLayer",
    ]
    with pytest.raises(ValueError, match="not empty"):
        project.delete_empty_room_layer("Room1", "Foreground")
    before = room_file.read_bytes()
    with pytest.raises(ValueError, match="finite"):
        project.move_sprite_element("Room1", name, float("nan"), 1)
    with pytest.raises(ValueError, match="finite"):
        project.set_sprite_element_scale("Room1", name, float("inf"), 1)
    with pytest.raises(ValueError, match="not found or ambiguous"):
        project.move_sprite_element_to_layer("Room1", name, "Missing")
    assert room_file.read_bytes() == before
    project.remove_sprite_element("Room1", name)
    assert project.list_sprite_elements("Room1") == []
    project.delete_empty_room_layer("Room1", "Foreground")
    project.delete_empty_room_layer("Room1", "Scenery")
    assert read_yy(room_file)["layers"] == []


def test_room_camera_and_viewport_settings(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Room1"
    room_dir.mkdir(parents=True)
    room_file = room_dir / "Room1.yy"
    view = {
        "inherit": False, "visible": False,
        "xview": 0, "yview": 0, "wview": 800, "hview": 600,
        "xport": 0, "yport": 0, "wport": 800, "hport": 600,
        "hborder": 32, "vborder": 32, "hspeed": -1,
        "vspeed": -1, "objectId": None,
    }
    room_file.write_text(json.dumps({
        "resourceType": "GMRoom",
        "roomSettings": {"Width": 800, "Height": 600,
                         "inheritRoomSettings": False, "persistent": False},
        "viewSettings": {"enableViews": False, "clearDisplayBuffer": True,
                         "clearViewBackground": False, "inheritViewSettings": False},
        "views": [view.copy() for _ in range(8)],
    }), encoding="utf-8")
    data = read_yy(project_file)
    data["resources"].append({"id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}})
    project_file.write_text(json.dumps(data), encoding="utf-8")
    project = GameMakerProject(project_file)

    project.set_room_size("Room1", 1280, 720)
    project.set_room_viewports_enabled("Room1", True)
    project.set_room_viewport_background_clear("Room1", True)
    project.set_room_display_buffer_clear("Room1", False)
    project.set_room_viewport_visibility("Room1", 0, True)
    project.set_room_camera_view("Room1", 0, 40, 50, 640, 360)
    project.set_room_viewport_rect("Room1", 0, 0, 0, 1280, 720)
    project.set_room_camera_follow_target("Room1", 0, "obj_player")
    project.set_room_camera_follow_settings(
        "Room1", 0, horizontal_border=48, vertical_border=56,
        horizontal_speed=5, vertical_speed=-1,
    )
    settings = project.get_room_camera_settings("Room1")
    assert (settings["width"], settings["height"]) == (1280, 720)
    assert settings["viewSettings"] == {
        "enableViews": True, "clearDisplayBuffer": False,
        "clearViewBackground": True, "inheritViewSettings": False,
    }
    assert settings["views"][0] == {
        "inherit": False, "visible": True,
        "xview": 40, "yview": 50, "wview": 640, "hview": 360,
        "xport": 0, "yport": 0, "wport": 1280, "hport": 720,
        "hborder": 48, "vborder": 56, "hspeed": 5,
        "vspeed": -1, "objectId": {
            "name": "obj_player", "path": "objects/obj_player/obj_player.yy",
        },
    }
    assert settings["views"][1] == view
    project.set_room_camera_follow_target("Room1", 0, None)
    assert project.get_room_camera_settings("Room1")["views"][0]["objectId"] is None

    original = room_file.read_bytes()
    with pytest.raises(ValueError, match="positive"):
        project.set_room_size("Room1", 0, 720)
    with pytest.raises(ValueError, match="integers"):
        project.set_room_camera_view("Room1", 0, 0.5, 0, 640, 360)
    with pytest.raises(ValueError, match="0 to 7"):
        project.set_room_viewport_visibility("Room1", 8, True)
    with pytest.raises(ValueError, match="boolean"):
        project.set_room_viewports_enabled("Room1", 1)
    with pytest.raises(ValueError, match="at least one"):
        project.set_room_camera_follow_settings("Room1", 0)
    with pytest.raises(ValueError, match="-1 or nonnegative"):
        project.set_room_camera_follow_settings("Room1", 0, horizontal_speed=-0.5)
    with pytest.raises(ValueError, match="nonempty"):
        project.set_room_camera_follow_target("Room1", 0, "")
    assert room_file.read_bytes() == original

    inherited = read_yy(room_file)
    inherited["views"][0]["inherit"] = True
    inherited["viewSettings"]["inheritViewSettings"] = True
    inherited["roomSettings"]["inheritRoomSettings"] = True
    room_file.write_text(json.dumps(inherited), encoding="utf-8")
    with pytest.raises(ValueError, match="inherited"):
        project.set_room_size("Room1", 1280, 720)
    with pytest.raises(ValueError, match="inherited"):
        project.set_room_viewports_enabled("Room1", True)
    with pytest.raises(ValueError, match="inherits"):
        project.set_room_camera_view("Room1", 0, 0, 0, 640, 360)


def test_font_creation_and_focused_edits(tmp_path):
    project_file = make_project(tmp_path)
    data = read_yy(project_file)
    data["TextureGroups"] = [
        {"name": "Default"}, {"name": "Interface"},
    ]
    project_file.write_text(json.dumps(data), encoding="utf-8")
    project = GameMakerProject(project_file)

    created = project.create_font("fnt_ui", "  Arial  ", 16)
    assert created["path"] == "fonts/fnt_ui/fnt_ui.yy"
    assert project.list_resources("GMFont")[0]["name"] == "fnt_ui"
    metadata = project.get_resource("fnt_ui")["metadata"]
    assert metadata["resourceType"] == "GMFont"
    assert metadata["fontName"] == "Arial"
    assert metadata["ranges"] == [
        {"lower": 32, "upper": 127}, {"lower": 9647, "upper": 9647},
    ]
    assert metadata["glyphs"] == {}
    assert metadata["ascender"] == 0
    assert metadata["lineHeight"] == 0
    assert metadata["sdfSpread"] == 0
    assert metadata["usesSDF"] is False
    assert project.inspect_font("fnt_ui")["regeneration_requested"] is True
    assert project.inspect_font("fnt_ui")["cached_atlas_exists"] is False

    project.set_font_family("fnt_ui", "Courier New")
    project.set_font_size("fnt_ui", 18.5)
    project.set_font_style("fnt_ui", True, False)
    project.set_font_antialiasing("fnt_ui", False)
    project.set_font_character_ranges("fnt_ui", [
        {"lower": 9647, "upper": 9647}, {"lower": 32, "upper": 126},
    ])
    project.set_font_texture_group("fnt_ui", "Interface")
    inspected = project.inspect_font("fnt_ui")
    assert inspected["family"] == "Courier New"
    assert inspected["size"] == 18.5
    assert inspected["bold"] is True and inspected["italic"] is False
    assert inspected["anti_alias"] == 0
    assert inspected["ranges"][0] == {"lower": 32, "upper": 126}
    assert inspected["texture_group"] == "Interface"
    assert read_yy(tmp_path / "fonts/fnt_ui/fnt_ui.yy")["styleName"] == "Bold"

    font_file = tmp_path / "fonts/fnt_ui/fnt_ui.yy"
    original = font_file.read_bytes()
    with pytest.raises(ValueError, match="already exists"):
        project.create_font("fnt_ui", "Arial", 12)
    with pytest.raises(ValueError, match="Font family"):
        project.set_font_family("fnt_ui", " ")
    with pytest.raises(ValueError, match="Font size"):
        project.set_font_size("fnt_ui", float("nan"))
    with pytest.raises(ValueError, match="booleans"):
        project.set_font_style("fnt_ui", 1, False)
    with pytest.raises(ValueError, match="Unicode"):
        project.set_font_character_ranges("fnt_ui", [{"lower": 0xD800, "upper": 0xD800}])
    with pytest.raises(ValueError, match="overlap"):
        project.set_font_character_ranges("fnt_ui", [
            {"lower": 32, "upper": 70}, {"lower": 70, "upper": 100},
        ])
    with pytest.raises(ValueError, match="Texture group"):
        project.set_font_texture_group("fnt_ui", "Missing")
    assert font_file.read_bytes() == original

    metadata = read_yy(font_file)
    metadata["canGenerateBitmap"] = False
    font_file.write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ValueError, match="cannot regenerate"):
        project.set_font_size("fnt_ui", 20)


def test_array_appends_stage_all_edits_before_writing(tmp_path):
    path = tmp_path / "demo.yyp"
    path.write_bytes(b'\xef\xbb\xbf{"resources":[],"RoomOrderNodes":[]}')
    edits = [
        ("resources", {"id": {"name": "Room1"}}, 0),
        ("RoomOrderNodes", {"roomId": {"name": "Room1"}}, 0),
    ]
    original = path.read_bytes()
    with pytest.raises(ValueError, match="Missing nonexistent array"):
        _append_yy_arrays(path, [edits[0], ("nonexistent", {}, 0)])
    assert path.read_bytes() == original

    _append_yy_arrays(path, edits)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    data = read_yy(path)
    assert data["resources"][0]["id"]["name"] == "Room1"
    assert data["RoomOrderNodes"][0]["roomId"]["name"] == "Room1"


def test_create_room_from_empty_template(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Room1"
    room_dir.mkdir(parents=True)
    (room_dir / "Room1.yy").write_text(json.dumps({
        "$GMRoom": "v1", "%Name": "Room1", "name": "Room1",
        "resourceType": "GMRoom", "parentRoom": None,
        "creationCodeFile": "", "instanceCreationOrder": [],
        "layers": [{"name": "Instances", "resourceType": "GMRInstanceLayer", "instances": []}],
        "roomSettings": {"Width": 800, "Height": 600},
    }), encoding="utf-8")
    project_data = read_yy(project_file)
    project_data["resources"].append({"id": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}})
    project_data["RoomOrderNodes"] = [{"roomId": {"name": "Room1", "path": "rooms/Room1/Room1.yy"}}]
    project_file.write_text(json.dumps(project_data), encoding="utf-8")

    project = GameMakerProject(project_file)
    created = project.create_room_from_layout("Arena", "Room1")
    assert created["path"] == "rooms/Arena/Arena.yy"
    room = project.get_resource("Arena")["metadata"]
    assert room["name"] == "Arena"
    assert room["roomSettings"] == {"Width": 800, "Height": 600}
    assert read_yy(project_file)["RoomOrderNodes"][-1]["roomId"]["name"] == "Arena"


def test_create_room_from_populated_layout_and_set_start_room(tmp_path):
    project_file = make_project(tmp_path)
    room_dir = tmp_path / "rooms" / "Arena"
    room_dir.mkdir(parents=True)
    original = {
        "resourceType": "GMRoom", "name": "Arena", "%Name": "Arena",
        "creationCodeFile": "", "parentRoom": None,
        "instanceCreationOrder": [{"name": "fighter"}],
        "layers": [
            {"resourceType": "GMRInstanceLayer", "name": "Instances",
             "instances": [{"name": "fighter"}]},
            {"resourceType": "GMRBackgroundLayer", "name": "Background",
             "spriteId": {"name": "spr_floor"}},
        ],
    }
    (room_dir / "Arena.yy").write_text(json.dumps(original), encoding="utf-8")
    project_data = read_yy(project_file)
    project_data["resources"].append({"id": {"name": "Arena", "path": "rooms/Arena/Arena.yy"}})
    project_data["RoomOrderNodes"] = [
        {"roomId": {"name": "Arena", "path": "rooms/Arena/Arena.yy"}}
    ]
    project_file.write_text(json.dumps(project_data), encoding="utf-8")

    project = GameMakerProject(project_file)
    project.create_room_from_layout("Ludus", "Arena")
    ludus = project.get_resource("Ludus")["metadata"]
    assert ludus["instanceCreationOrder"] == []
    assert ludus["layers"][0]["instances"] == []
    assert ludus["layers"][1]["spriteId"] is None
    assert read_yy(room_dir / "Arena.yy") == original

    project.set_start_room("Ludus")
    assert read_yy(project_file)["RoomOrderNodes"][0]["roomId"]["name"] == "Ludus"


def test_create_object_preserves_project_layout(tmp_path):
    project_file = tmp_path / "demo.yyp"
    original = '{\n  "resources":[\n  ],\n  "name":"demo",\n}\n'
    project_file.write_text(original, encoding="utf-8")

    GameMakerProject(project_file).create_object("obj_player")

    updated = project_file.read_text(encoding="utf-8")
    assert updated.count("\n") == original.count("\n") + 1
    assert '  "name":"demo",\n' in updated
    assert read_yy(project_file)["resources"][0]["id"]["name"] == "obj_player"


def test_create_object_accepts_shared_array_closing_line(tmp_path):
    project_file = make_project(tmp_path)
    original = project_file.read_bytes().replace(b'"resources":[', b'"resources":[\n ')
    project_file.write_bytes(original)
    project = GameMakerProject(project_file)
    project.create_object("obj_extra")
    assert {resource["name"] for resource in project.list_resources()} == {"obj_player", "obj_extra"}


def test_import_centered_sprite_and_assign_to_object(tmp_path):
    from PIL import Image

    project_file = make_project(tmp_path)
    frames = []
    for index in range(2):
        image_path = tmp_path / f"frame_{index}.png"
        Image.new("RGBA", (32, 48), (255, 0, 0, 255)).save(image_path)
        frames.append(str(image_path))

    project = GameMakerProject(project_file)
    result = project.create_sprite("spr_player", frames, fps=8)
    assert result["origin"] == "center"
    sprite = project.get_resource("spr_player")["metadata"]
    assert sprite["origin"] == 4
    assert sprite["sequence"]["xorigin"] == 16
    assert sprite["sequence"]["yorigin"] == 24
    assert sprite["sequence"]["backdropWidth"] == 32
    assert sprite["sequence"]["backdropHeight"] == 48
    assert len(sprite["frames"]) == 2
    for frame in sprite["frames"]:
        assert (tmp_path / "sprites" / "spr_player" / f"{frame['name']}.png").is_file()

    project.set_object_sprite("obj_player", "spr_player")
    assert project.get_resource("obj_player")["metadata"]["spriteId"]["name"] == "spr_player"

    old_ids = [frame["name"] for frame in sprite["frames"]]
    old_layer = sprite["layers"][0]["name"]
    sprite["edgeFiltering"] = True
    sprite["bboxMode"] = 2
    (tmp_path / "sprites/spr_player/spr_player.yy").write_text(
        json.dumps(sprite), encoding="utf-8"
    )
    replacement = tmp_path / "replacement.png"
    Image.new("RGBA", (48, 48), (0, 0, 255, 255)).save(replacement)
    project.replace_sprite_frames("spr_player", [str(replacement)])
    updated = project.get_resource("spr_player")["metadata"]
    assert updated["width"] == updated["height"] == 48
    assert len(updated["frames"]) == 1
    assert updated["sequence"]["xorigin"] == 24
    assert updated["sequence"]["playbackSpeed"] == 8
    assert updated["layers"][0]["name"] == old_layer
    assert updated["edgeFiltering"] is True and updated["bboxMode"] == 2
    assert project.set_sprite_playback_speed("spr_player", 6) == {
        "name": "spr_player", "fps": 6}
    assert project.get_resource("spr_player")["metadata"]["sequence"]["playbackSpeed"] == 6
    assert project.get_resource("obj_player")["metadata"]["spriteId"]["name"] == "spr_player"
    assert not any((tmp_path / "sprites" / "spr_player" / f"{old_id}.png").exists()
                   for old_id in old_ids)


def test_replace_sprite_frames_preserves_custom_origin(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    Image.new("RGBA", (8, 12), (255, 0, 0, 255)).save(first)
    Image.new("RGBA", (16, 24), (0, 0, 255, 255)).save(second)
    project.create_sprite("spr_helmet", [str(first)], fps=8)
    project.set_sprite_origin("spr_helmet", 3, 10)

    result = project.replace_sprite_frames("spr_helmet", [str(second)])
    sprite = project.get_resource("spr_helmet")["metadata"]
    assert result["origin"] == "custom"
    assert sprite["origin"] == 9
    assert (sprite["sequence"]["xorigin"], sprite["sequence"]["yorigin"]) == (6, 20)


@pytest.mark.parametrize(("mode", "size", "expected"), [
    ("automatic", 8, (2, 1, 6, 6)),
    ("automatic", 16, (4, 2, 13, 13)),
    ("manual", 16, (2, 2, 5, 5)),
    ("full_image", 16, (0, 0, 15, 15)),
])
def test_replace_sprite_frames_updates_mask_bounds(tmp_path, mode, size, expected):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    original = tmp_path / "original.png"
    Image.new("RGBA", (8, 8), (255, 255, 255, 255)).save(original)
    project.create_sprite("spr_mask", [str(original)], fps=8)
    project.set_sprite_collision_mask("spr_mask", "precise", mode,
                                      [1, 1, 2, 2] if mode == "manual" else None, 100)

    frames = []
    for index, box in enumerate(((2, 1, 4, 3), (5, 4, 7, 7))):
        frame = Image.new("RGBA", (8, 8))
        frame.paste((255, 255, 255, 255), box)
        frame.putpixel((0, 0), (255, 255, 255, 100))
        source = tmp_path / f"frame{index}.png"
        frame.save(source)
        frames.append(str(source))

    project.replace_sprite_frames("spr_mask", frames, target_width=size, target_height=size)
    sprite = project.get_resource("spr_mask")["metadata"]
    assert tuple(sprite[f"bbox_{edge}"] for edge in ("left", "top", "right", "bottom")) == expected
    assert sprite["collisionTolerance"] == 100
    assert sprite["collisionKind"] == 0


def test_import_and_downsample_use_actual_sprite_pixels_for_bounds(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    sheet_path = tmp_path / "sheet.png"
    sheet = Image.new("RGBA", (16, 8))
    sheet.putpixel((0, 0), (255, 255, 255, 255))
    sheet.putpixel((13, 5), (255, 255, 255, 255))
    sheet.save(sheet_path)

    def bounds():
        sprite = project.get_resource("spr_mask")["metadata"]
        return tuple(sprite[f"bbox_{edge}"] for edge in ("left", "top", "right", "bottom"))

    project.create_sprite_from_sheet("spr_mask", str(sheet_path), 2, 1, 8)
    assert bounds() == (0, 0, 5, 5)
    project.resize_sprite("spr_mask", 4, 4)
    assert bounds() == (2, 2, 2, 2)


def test_replace_sprite_frames_removes_partial_staging_on_write_failure(tmp_path, monkeypatch):
    from PIL import Image

    import gms2_mcp.sprites as sprites_module

    project = GameMakerProject(make_project(tmp_path))
    image = tmp_path / "frame.png"
    Image.new("RGBA", (8, 8), "red").save(image)
    project.create_sprite("spr_test", [str(image)], fps=8)
    directory = tmp_path / "sprites/spr_test"
    before = {path.relative_to(directory): path.read_bytes()
              for path in directory.rglob("*") if path.is_file()}
    write = sprites_module._atomic_write
    calls = 0

    def fail_second(path, content, *, expected):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("simulated interrupted PNG write")
        write(path, content, expected=expected)

    monkeypatch.setattr(sprites_module, "_atomic_write", fail_second)
    with pytest.raises(OSError, match="interrupted"):
        project.replace_sprite_frames("spr_test", [str(image)])
    assert {path.relative_to(directory): path.read_bytes()
            for path in directory.rglob("*") if path.is_file()} == before


def test_replace_sprite_frames_restores_old_sprite_if_metadata_write_fails(
    tmp_path, monkeypatch,
):
    from PIL import Image

    import gms2_mcp.project as project_module

    project = GameMakerProject(make_project(tmp_path))
    image = tmp_path / "frame.png"
    Image.new("RGBA", (8, 8), "red").save(image)
    project.create_sprite("spr_test", [str(image)], fps=8)
    directory = tmp_path / "sprites/spr_test"
    before = {path.relative_to(directory): path.read_bytes()
              for path in directory.rglob("*") if path.is_file()}

    def fail_metadata(*_args):
        raise OSError("metadata locked")

    monkeypatch.setattr(project_module, "_write_yy", fail_metadata)
    with pytest.raises(OSError, match="metadata locked"):
        project.replace_sprite_frames("spr_test", [str(image)])
    assert {path.relative_to(directory): path.read_bytes()
            for path in directory.rglob("*") if path.is_file()} == before


def test_replace_sprite_frames_reports_locked_old_file_without_undoing_new_sprite(
    tmp_path, monkeypatch,
):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    first = tmp_path / "first.png"
    second = tmp_path / "second.png"
    Image.new("RGBA", (8, 8), "red").save(first)
    Image.new("RGBA", (8, 8), "blue").save(second)
    project.create_sprite("spr_test", [str(first)], fps=8)
    directory = tmp_path / "sprites/spr_test"
    old_id = project.get_resource("spr_test")["metadata"]["frames"][0]["name"]
    old_image = directory / f"{old_id}.png"
    unlink = Path.unlink

    def locked(path, *args, **kwargs):
        if path == old_image:
            raise PermissionError("old frame locked")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", locked)
    result = project.replace_sprite_frames("spr_test", [str(second)])
    new_id = project.get_resource("spr_test")["metadata"]["frames"][0]["name"]
    assert new_id != old_id
    assert (directory / f"{new_id}.png").is_file()
    assert old_image.is_file()
    assert result["cleanup_pending"] == [f"{old_id}.png"]


def test_replace_sprite_frames_preserves_old_file_changed_during_replace(
    tmp_path, monkeypatch,
):
    from PIL import Image

    import gms2_mcp.project as project_module

    project = GameMakerProject(make_project(tmp_path))
    image = tmp_path / "frame.png"
    Image.new("RGBA", (8, 8), "red").save(image)
    project.create_sprite("spr_test", [str(image)], fps=8)
    directory = tmp_path / "sprites/spr_test"
    old_id = project.get_resource("spr_test")["metadata"]["frames"][0]["name"]
    old_image = directory / f"{old_id}.png"
    write_metadata = project_module._write_yy

    def external_edit(path, data):
        old_image.write_bytes(b"external edit")
        write_metadata(path, data)

    monkeypatch.setattr(project_module, "_write_yy", external_edit)
    result = project.replace_sprite_frames("spr_test", [str(image)])
    assert old_image.read_bytes() == b"external edit"
    assert f"{old_id}.png" in result["cleanup_pending"]


def test_sprite_import_rejects_corrupt_png_after_valid_header(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    image = tmp_path / "broken.png"
    Image.new("RGBA", (8, 8), "red").save(image)
    image.write_bytes(image.read_bytes()[:32])
    with pytest.raises(ValueError, match="Cannot decode PNG"):
        project.create_sprite("spr_broken", [str(image)], fps=8)
    assert not (tmp_path / "sprites/spr_broken").exists()


def test_sprite_import_caps_total_decoded_pixels(tmp_path, monkeypatch):
    import gms2_mcp.sprites as sprites_module

    project = GameMakerProject(make_project(tmp_path))
    monkeypatch.setattr(sprites_module, "png_size", lambda _path: (4096, 4096))
    with pytest.raises(ValueError, match="decoded pixel limit"):
        project.create_sprite("spr_huge", ["first.png", "second.png"], fps=8)
    assert not (tmp_path / "sprites/spr_huge").exists()


def test_sprite_edits_cap_output_pixels(tmp_path, monkeypatch):
    from PIL import Image

    import gms2_mcp.sprites as sprites_module

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "small.png"
    Image.new("RGBA", (2, 2), "red").save(source)
    monkeypatch.setattr(sprites_module, "_MAX_DECODED_PIXELS", 16)
    frames = [str(source), str(source)]
    with pytest.raises(ValueError, match="decoded pixel limit"):
        project.create_sprite("spr_large", frames, fps=8,
                              target_width=4, target_height=4)
    assert not (tmp_path / "sprites/spr_large").exists()

    project.create_sprite("spr_small", frames, fps=8)
    with pytest.raises(ValueError, match="decoded pixel limit"):
        project.replace_sprite_frames("spr_small", frames,
                                      target_width=4, target_height=4)
    with pytest.raises(ValueError, match="decoded pixel limit"):
        project.resize_sprite("spr_small", 4, 4)
    assert project.get_resource("spr_small")["metadata"]["width"] == 2


def test_replace_sprite_frames_rejects_multilayer_without_changes(tmp_path):
    import copy
    import uuid

    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    image = tmp_path / "frame.png"
    Image.new("RGBA", (8, 8), "red").save(image)
    project.create_sprite("spr_layers", [str(image)], fps=8)
    directory = tmp_path / "sprites/spr_layers"
    metadata_path = directory / "spr_layers.yy"
    metadata = read_yy(metadata_path)
    second = copy.deepcopy(metadata["layers"][0])
    second["name"] = second["%Name"] = str(uuid.uuid4())
    metadata["layers"].append(second)
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    frame_id = metadata["frames"][0]["name"]
    first_layer = directory / "layers" / frame_id / f"{metadata['layers'][0]['name']}.png"
    (first_layer.parent / f"{second['name']}.png").write_bytes(first_layer.read_bytes())
    before = {path.relative_to(directory): path.read_bytes()
              for path in directory.rglob("*") if path.is_file()}
    with pytest.raises(ValueError, match="exactly one image layer"):
        project.replace_sprite_frames("spr_layers", [str(image)])
    assert {path.relative_to(directory): path.read_bytes()
            for path in directory.rglob("*") if path.is_file()} == before


def test_resize_sprite_preserves_frames_layers_and_alpha(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "source.png"
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.paste((255, 0, 0, 255), (2, 2, 4, 4))
    image.save(source)
    project.create_sprite("spr_small", [str(source)], fps=8)
    sprite = project.get_resource("spr_small")["metadata"]
    frame = sprite["frames"][0]["name"]
    layer = sprite["layers"][0]["name"]
    metadata_file = tmp_path / "sprites/spr_small/spr_small.yy"
    metadata_file.write_text(metadata_file.read_text().replace('"seqWidth": 8.0', '"seqWidth": 80e-1'),
                             encoding="utf-8")

    result = project.resize_sprite("spr_small", 4, 4)
    updated = project.get_resource("spr_small")["metadata"]
    assert result["frames"] == result["layers"] == 1
    assert updated["frames"][0]["name"] == frame
    assert updated["layers"][0]["name"] == layer
    assert (updated["width"], updated["height"]) == (4, 4)
    assert updated["sequence"]["seqWidth"] == 4.0
    assert (updated["sequence"]["xorigin"], updated["sequence"]["yorigin"]) == (2, 2)
    frame_path = tmp_path / "sprites" / "spr_small" / f"{frame}.png"
    layer_path = tmp_path / "sprites" / "spr_small" / "layers" / frame / f"{layer}.png"
    with Image.open(frame_path) as resized:
        assert resized.size == (4, 4)
        assert resized.getpixel((1, 1)) == (255, 0, 0, 255)
        assert resized.getpixel((0, 0))[3] == 0
    assert frame_path.read_bytes() == layer_path.read_bytes()

    with pytest.raises(ValueError, match="dimensions"):
        project.resize_sprite("spr_small", 0, 4)
    assert project.get_resource("spr_small")["metadata"]["width"] == 4


@pytest.mark.parametrize("change", ["concurrent_edit", "nine_slice"])
def test_resize_sprite_rejects_unsafe_dimension_changes(tmp_path, monkeypatch, change):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "source.png"
    Image.new("RGBA", (8, 8), (255, 0, 0, 255)).save(source)
    resource = project.create_sprite("spr_small", [str(source)], fps=8)
    metadata_path = tmp_path / resource["path"]
    original_images = {path: path.read_bytes() for path in metadata_path.parent.rglob("*.png")}
    if change == "nine_slice":
        metadata = read_yy(metadata_path)
        metadata["nineSlice"] = {"enabled": True, "left": 3, "right": 3, "top": 3, "bottom": 3}
        metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        expected_metadata = metadata_path.read_bytes()
        error = "Nine Slice"
    else:
        resize = Image.Image.resize
        expected_metadata = None

        def resize_after_edit(image, *args, **kwargs):
            nonlocal expected_metadata
            if expected_metadata is None:
                project.set_sprite_origin("spr_small", 1, 2)
                expected_metadata = metadata_path.read_bytes()
            return resize(image, *args, **kwargs)

        monkeypatch.setattr(Image.Image, "resize", resize_after_edit)
        error = "File changed since it was read"

    with pytest.raises(ValueError, match=error):
        project.resize_sprite("spr_small", 4, 4)
    assert metadata_path.read_bytes() == expected_metadata
    assert {path: path.read_bytes() for path in original_images} == original_images


def test_create_sprite_resizes_import_without_changing_source(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "large.png"
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.putpixel((1, 1), (255, 0, 0, 255))
    image.save(source)

    result = project.create_sprite(
        "spr_native", [str(source)], fps=8, target_width=4, target_height=4
    )
    assert (result["width"], result["height"]) == (4, 4)
    sprite = project.get_resource("spr_native")["metadata"]
    frame = sprite["frames"][0]["name"]
    layer = sprite["layers"][0]["name"]
    frame_path = tmp_path / "sprites" / "spr_native" / f"{frame}.png"
    layer_path = tmp_path / "sprites" / "spr_native" / "layers" / frame / f"{layer}.png"
    with Image.open(frame_path) as imported:
        assert imported.size == (4, 4)
        assert imported.getpixel((0, 0)) == (255, 0, 0, 255)
        assert imported.getpixel((1, 1))[3] == 0
    assert frame_path.read_bytes() == layer_path.read_bytes()
    with Image.open(source) as original:
        assert original.size == (8, 8)

    with pytest.raises(ValueError, match="Target dimensions"):
        project.create_sprite("spr_invalid", [str(source)], fps=8, target_width=4)


def test_import_sprite_sheet_keeps_grid_order_and_source(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "sheet.png"
    sheet = Image.new("RGBA", (8, 4), (0, 0, 0, 0))
    colors = [(255, 0, 0, 255), (0, 255, 0, 255),
              (0, 0, 255, 255), (255, 255, 0, 255)]
    for row in range(2):
        for column in range(2):
            x = column * 4
            y = row * 2
            sheet.paste(colors[row * 2 + column], (x, y, x + 4, y + 2))
    sheet.save(source)

    result = project.create_sprite_from_sheet(
        "spr_sheet", str(source), 2, 2, fps=8, target_width=2, target_height=2
    )
    assert (result["frames"], result["width"], result["height"]) == (4, 2, 2)
    frames = project.get_resource("spr_sheet")["metadata"]["frames"]
    for index, frame in enumerate(frames):
        path = tmp_path / "sprites" / "spr_sheet" / f"{frame['name']}.png"
        with Image.open(path) as image:
            assert image.size == (2, 2)
            assert image.getpixel((0, 0)) == colors[index]
    with Image.open(source) as original:
        assert original.size == (8, 4)
    with pytest.raises(ValueError, match="1 to 32"):
        project.create_sprite_from_sheet("spr_invalid", str(source), 33, 1, fps=8)

    Image.new("RGBA", (9, 5), "red").save(source)
    with pytest.raises(ValueError, match="divide evenly"):
        project.create_sprite_from_sheet("spr_uneven", str(source), 2, 2, fps=8)
    assert not (tmp_path / "sprites/spr_uneven").exists()


def test_create_sprite_trims_shared_transparent_padding(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    sources = []
    for index, x in enumerate((2, 4)):
        source = tmp_path / f"frame_{index}.png"
        image = Image.new("RGBA", (8, 6), (0, 0, 0, 0))
        image.putpixel((x, 3), (255, 0, 0, 255))
        image.save(source)
        sources.append(str(source))

    result = project.create_sprite("spr_trimmed", sources, fps=8, trim_transparent=True)
    assert (result["width"], result["height"]) == (3, 1)
    frames = project.get_resource("spr_trimmed")["metadata"]["frames"]
    for index, frame in enumerate(frames):
        path = tmp_path / "sprites" / "spr_trimmed" / f"{frame['name']}.png"
        with Image.open(path) as image:
            assert image.size == (3, 1)
            assert image.getpixel((index * 2, 0)) == (255, 0, 0, 255)
    with Image.open(sources[0]) as original:
        assert original.size == (8, 6)

    blank = tmp_path / "blank.png"
    Image.new("RGBA", (4, 4)).save(blank)
    with pytest.raises(ValueError, match="no visible pixels"):
        project.create_sprite("spr_blank", [str(blank)], fps=8, trim_transparent=True)


def test_inspect_sprite_reports_frame_content_and_dimensions(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "portrait.png"
    image = Image.new("RGBA", (8, 6), (0, 0, 0, 0))
    image.paste((255, 0, 0, 255), (2, 1, 6, 5))
    image.save(source)
    project.create_sprite("spr_portrait", [str(source)], fps=8)

    result = project.inspect_sprite("spr_portrait")
    assert result["metadata_size"] == [8, 6]
    assert result["origin"] == [4, 3]
    assert result["frames"][0]["pixel_size"] == [8, 6]
    assert result["frames"][0]["visible_bounds"] == [2, 1, 6, 5]

    assert project.set_sprite_origin("spr_portrait", 4, 5) == {
        "name": "spr_portrait", "x": 4, "y": 5
    }
    metadata = project.get_resource("spr_portrait")["metadata"]
    assert metadata["origin"] == 9
    assert project.inspect_sprite("spr_portrait")["origin"] == [4, 5]
    with pytest.raises(ValueError, match="within its pixel bounds"):
        project.set_sprite_origin("spr_portrait", 4, 6)


def test_replace_sprite_trims_and_resizes_without_losing_reference(tmp_path):
    from PIL import Image

    project = GameMakerProject(make_project(tmp_path))
    source = tmp_path / "source.png"
    Image.new("RGBA", (8, 8), (255, 0, 0, 255)).save(source)
    project.create_sprite("spr_flag", [str(source)], fps=8)
    project.set_object_sprite("obj_player", "spr_flag")

    replacement = tmp_path / "replacement.png"
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.paste((0, 0, 255, 255), (2, 1, 6, 7))
    image.save(replacement)
    result = project.replace_sprite_frames(
        "spr_flag", [str(replacement)], trim_transparent=True,
        target_width=2, target_height=3
    )
    assert (result["width"], result["height"]) == (2, 3)
    sprite = project.get_resource("spr_flag")["metadata"]
    frame = sprite["frames"][0]["name"]
    path = tmp_path / "sprites" / "spr_flag" / f"{frame}.png"
    with Image.open(path) as imported:
        assert imported.size == (2, 3)
        assert imported.getpixel((0, 0)) == (0, 0, 255, 255)
    assert project.get_resource("obj_player")["metadata"]["spriteId"]["name"] == "spr_flag"
