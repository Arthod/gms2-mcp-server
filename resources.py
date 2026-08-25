"""
Read/write helpers for individual GMS2 resources on disk.

Layout assumed (standard GMS2 project structure):
    <project_dir>/scripts/<script_name>/<script_name>.gml
    <project_dir>/objects/<object_name>/<object_name>.yy
    <project_dir>/objects/<object_name>/<EventName>_<n>.gml

These functions only touch files that already exist — they do not create new
resources or update the .yyp manifest. Creating new resources correctly
(new GUID, .yy metadata, .yyp registration) is a separate, more involved
feature; add it once read/write on existing resources is working reliably.
"""

from pathlib import Path


def _script_path(project_dir: Path, script_name: str) -> Path:
    path = project_dir / "scripts" / script_name / f"{script_name}.gml"
    if not path.exists():
        raise FileNotFoundError(f"Script not found: {path}")
    return path


def read_script(project_dir: Path, script_name: str) -> str:
    return _script_path(project_dir, script_name).read_text(encoding="utf-8")


def write_script(project_dir: Path, script_name: str, source: str) -> None:
    _script_path(project_dir, script_name).write_text(source, encoding="utf-8")


def _object_dir(project_dir: Path, object_name: str) -> Path:
    path = project_dir / "objects" / object_name
    if not path.exists():
        raise FileNotFoundError(f"Object not found: {path}")
    return path


def list_object_events(project_dir: Path, object_name: str) -> list[str]:
    obj_dir = _object_dir(project_dir, object_name)
    return sorted(p.name for p in obj_dir.glob("*.gml"))


def _event_path(project_dir: Path, object_name: str, event_file: str) -> Path:
    if not event_file.endswith(".gml"):
        event_file += ".gml"
    path = _object_dir(project_dir, object_name) / event_file
    if not path.exists():
        raise FileNotFoundError(f"Event file not found: {path}")
    return path


def read_object_event(project_dir: Path, object_name: str, event_file: str) -> str:
    return _event_path(project_dir, object_name, event_file).read_text(encoding="utf-8")


def write_object_event(project_dir: Path, object_name: str, event_file: str, source: str) -> None:
    _event_path(project_dir, object_name, event_file).write_text(source, encoding="utf-8")
