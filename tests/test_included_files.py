"""Included File metadata, safe paths, and revision-guarded writes."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from gms2_mcp import included_files, metadata
from gms2_mcp.metadata import read_yy
from gms2_mcp.project import GameMakerProject

FIXTURE = Path(__file__).parent / "fixtures" / "gamemaker_2024_13"


@pytest.fixture
def project(tmp_path: Path) -> GameMakerProject:
    root = tmp_path / "game"
    shutil.copytree(FIXTURE, root)
    return GameMakerProject(root / "mcp_fixture.yyp")


def test_add_list_inspect_and_read(project: GameMakerProject, tmp_path: Path) -> None:
    source = tmp_path / "config.json"
    source.write_text('{"speed": 2}\n', encoding="utf-8")
    added = project.add_included_file("config/rules.json", str(source))
    target = project.root / "datafiles/config/rules.json"
    assert target.read_bytes() == source.read_bytes()
    assert added["bytes"] == len(source.read_bytes())
    assert project.read_included_text("config/rules.json") == source.read_bytes().decode()
    assert project.inspect_included_file("CONFIG/RULES.JSON")["sha256"] == added["sha256"]
    assert project.list_included_files() == [{
        "path": "config/rules.json", "exists": True,
        "bytes": added["bytes"], "copy_to_mask": -1,
    }]
    assert read_yy(project.file)["IncludedFiles"] == [{
        "$GMIncludedFile": "", "%Name": "rules.json", "CopyToMask": -1,
        "filePath": "datafiles/config", "name": "rules.json",
        "resourceType": "GMIncludedFile", "resourceVersion": "2.0",
    }]
    assert project.validate_project()["issues"] == []
    with pytest.raises(ValueError, match="already exists"):
        project.add_included_file("CONFIG/RULES.JSON", str(source))


def test_preview_and_guarded_replace(project: GameMakerProject, tmp_path: Path) -> None:
    source = tmp_path / "config.json"
    source.write_text('{"speed": 2}\n', encoding="utf-8")
    project.add_included_file("config.json", str(source))
    project.add_included_file("other.json", str(source))
    source.write_text('{"speed": 3}\n', encoding="utf-8")
    preview = project.preview_included_file_replacement("config.json", str(source))
    assert '-{"speed": 2}' in preview["diff"]
    assert '+{"speed": 3}' in preview["diff"]
    with pytest.raises(ValueError, match="changed since"):
        project.replace_included_file("other.json", str(source), preview["revision"])
    assert json.loads(project.read_included_text("other.json")) == {"speed": 2}
    replaced = project.replace_included_file("config.json", str(source), preview["revision"])
    assert replaced["sha256"] == preview["after_sha256"]
    assert project.read_included_text("config.json") == source.read_bytes().decode()
    with pytest.raises(ValueError, match="changed since"):
        project.replace_included_file("config.json", str(source), preview["revision"])


def test_preview_rejects_changed_source_or_project(
    project: GameMakerProject, tmp_path: Path,
) -> None:
    source = tmp_path / "data.txt"
    source.write_text("first", encoding="utf-8")
    project.add_included_file("data.txt", str(source))
    source.write_text("second", encoding="utf-8")
    preview = project.preview_included_file_replacement("data.txt", str(source))
    source.write_text("third", encoding="utf-8")
    with pytest.raises(ValueError, match="changed since"):
        project.replace_included_file("data.txt", str(source), preview["revision"])
    assert project.read_included_text("data.txt") == "first"
    source.write_text("second", encoding="utf-8")
    project.create_object("obj_extra")
    with pytest.raises(ValueError, match="changed since"):
        project.replace_included_file("data.txt", str(source), preview["revision"])


@pytest.mark.parametrize("name", [
    "../outside", "/absolute", "sub/../outside", "sub\\file.txt", "CON.txt",
    "trailing.", "space name.txt", "a//b", "C:/windows", "a/" * 9 + "b",
])
def test_rejects_unsafe_paths(
    project: GameMakerProject, tmp_path: Path, name: str,
) -> None:
    source = tmp_path / "source.txt"
    source.write_text("safe", encoding="utf-8")
    with pytest.raises(ValueError):
        project.add_included_file(name, str(source))
    assert read_yy(project.file)["IncludedFiles"] == []


def test_validation_reports_missing_and_duplicate(project: GameMakerProject, tmp_path: Path) -> None:
    source = tmp_path / "data.txt"
    source.write_text("one", encoding="utf-8")
    project.add_included_file("data.txt", str(source))
    (project.root / "datafiles/data.txt").unlink()
    issues = project.validate_project()["issues"]
    assert any(issue["code"] == "invalid_included_file" for issue in issues)
    metadata = read_yy(project.file)
    metadata["IncludedFiles"].append(dict(metadata["IncludedFiles"][0]))
    project.file.write_text(json.dumps(metadata), encoding="utf-8")
    assert sum(issue["code"] == "invalid_included_file"
               for issue in project.validate_project()["issues"]) == 2


def test_add_rolls_back_file_and_directories_on_metadata_failure(
    project: GameMakerProject, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source.txt"
    source.write_bytes(b"payload")
    original = project.file.read_bytes()
    write = metadata._atomic_write

    def fail_project(path: Path, content: bytes, *, expected: bytes | None) -> None:
        if path == project.file:
            raise OSError("simulated metadata write failure")
        write(path, content, expected=expected)

    monkeypatch.setattr(metadata, "_atomic_write", fail_project)
    with pytest.raises(OSError, match="simulated"):
        project.add_included_file("nested/payload.txt", str(source))
    assert project.file.read_bytes() == original
    assert not (project.root / "datafiles").exists()


def test_rejects_oversized_import(
    project: GameMakerProject, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source.bin"
    source.write_bytes(b"1234")
    monkeypatch.setattr(included_files, "MAX_INCLUDED_BYTES", 3)
    with pytest.raises(ValueError, match="32 MiB"):
        project.add_included_file("source.bin", str(source))
    assert read_yy(project.file)["IncludedFiles"] == []
