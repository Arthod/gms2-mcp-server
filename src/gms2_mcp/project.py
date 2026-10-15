"""Read GameMaker project metadata without modifying project files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _without_trailing_commas(source: str) -> str:
    """Remove commas before closing brackets, leaving quoted strings untouched."""
    result: list[str] = []
    in_string = False
    escaped = False

    for index, char in enumerate(source):
        if in_string:
            result.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        if char == ",":
            next_index = index + 1
            while next_index < len(source) and source[next_index].isspace():
                next_index += 1
            if next_index < len(source) and source[next_index] in "}]":
                continue
        result.append(char)

    return "".join(result)


def read_yy(path: Path) -> dict[str, Any]:
    """Load a .yy or .yyp file, which may contain trailing commas."""
    try:
        data = json.loads(_without_trailing_commas(path.read_text(encoding="utf-8-sig")))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read GameMaker metadata at {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object at {path}")
    return data


class GameMakerProject:
    def __init__(self, project_file: str | Path):
        self.file = Path(project_file).expanduser().resolve()
        if self.file.suffix.lower() != ".yyp" or not self.file.is_file():
            raise ValueError(f"Expected an existing .yyp project file: {self.file}")
        self.root = self.file.parent

    def _inside_project(self, relative_path: str) -> Path:
        path = (self.root / relative_path.replace("\\", "/")).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"Resource path leaves project directory: {relative_path}")
        return path

    def _resource_entries(self) -> list[dict[str, Any]]:
        resources = read_yy(self.file).get("resources", [])
        if not isinstance(resources, list):
            raise ValueError(f"Invalid resources list in {self.file}")
        return [item for item in resources if isinstance(item, dict)]

    def list_resources(self, resource_type: str | None = None) -> list[dict[str, str]]:
        """List project resources, optionally filtered by resourceType."""
        result = []
        for entry in self._resource_entries():
            reference = entry.get("id", entry)
            if not isinstance(reference, dict):
                continue
            name, relative_path = reference.get("name"), reference.get("path")
            if not isinstance(name, str) or not isinstance(relative_path, str):
                continue
            path = self._inside_project(relative_path)
            metadata = read_yy(path)
            kind = metadata.get("resourceType", "unknown")
            if resource_type is None or kind == resource_type:
                result.append({"name": name, "type": str(kind), "path": relative_path})
        return sorted(result, key=lambda item: (item["type"], item["name"]))

    def get_resource(self, name: str) -> dict[str, Any]:
        """Get the .yy metadata for exactly one named resource."""
        matches = [item for item in self.list_resources() if item["name"] == name]
        if not matches:
            raise ValueError(f"Resource not found: {name}")
        if len(matches) > 1:
            raise ValueError(f"More than one resource is named {name}")
        resource = matches[0]
        return {"path": resource["path"], "metadata": read_yy(self._inside_project(resource["path"]))}

    def read_gml(self, relative_path: str) -> str:
        """Read a GML file within the project."""
        path = self._inside_project(relative_path)
        if path.suffix.lower() != ".gml" or not path.is_file():
            raise ValueError(f"Expected an existing .gml file: {relative_path}")
        return path.read_text(encoding="utf-8-sig")
