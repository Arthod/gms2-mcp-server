"""Inspect and edit GameMaker project resources."""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from io import BytesIO
from itertools import islice
from pathlib import Path
from typing import Any, Iterator

from PIL import Image

from .sprites import png_size, sprite_metadata


OBJECT_EVENTS = {
    "Create": (0, 0, "Create_0.gml"),
    "Step": (3, 0, "Step_0.gml"),
    "Draw": (8, 0, "Draw_0.gml"),
    "Draw GUI": (8, 64, "Draw_64.gml"),
}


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


def _atomic_write(path: Path, content: bytes) -> None:
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(content)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_many(changes: dict[Path, bytes]) -> None:
    """Apply related file edits and restore earlier files if a later write fails."""
    originals = {path: path.read_bytes() if path.exists() else None for path in changes}
    written: list[Path] = []
    try:
        for path, content in changes.items():
            _atomic_write(path, content)
            written.append(path)
    except OSError:
        for path in reversed(written):
            original = originals[path]
            if original is None:
                path.unlink(missing_ok=True)
            else:
                _atomic_write(path, original)
        raise


@contextmanager
def _creating_directory(directory: Path) -> Iterator[None]:
    """Remove an unpublished resource if creating it fails."""
    directory.mkdir(parents=True)
    try:
        yield
    except Exception:
        shutil.rmtree(directory)
        raise


def _write_gml(path: Path, code: str) -> None:
    bom = b""
    if path.exists():
        with path.open("rb") as current:
            if current.read(3) == b"\xef\xbb\xbf":
                bom = b"\xef\xbb\xbf"
    _atomic_write(path, bom + code.encode("utf-8"))


def _write_yy(path: Path, data: dict[str, Any]) -> None:
    """Replace one metadata file only after the new content is fully written."""
    content = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _atomic_write(path, content)


def _append_yy_array_source(
    source: str, path: Path, key: str, item: dict[str, Any], occurrence: int,
) -> str:
    """Stage an array append without changing the metadata file."""
    if occurrence < 0:
        raise ValueError("Array occurrence must not be negative")
    matches = re.finditer(rf'"{re.escape(key)}"\s*:\s*\[', source)
    match = next(islice(matches, occurrence, None), None)
    if match is None:
        raise ValueError(f"Missing {key} array in {path}")
    opening = match.end() - 1
    depth = 1
    in_string = escaped = False
    closing = -1
    for index in range(opening + 1, len(source)):
        char = source[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                closing = index
                break
    if closing < 0:
        raise ValueError(f"Unclosed {key} array in {path}")

    encoded = json.dumps(item, separators=(",", ":"), ensure_ascii=False)
    body = source[opening + 1:closing]
    if "\n" in body:
        newline = "\r\n" if "\r\n" in source else "\n"
        line_start = source.rfind("\n", opening, closing) + 1
        closing_indent = source[line_start:closing]
        if closing_indent.strip():
            raise ValueError(f"Cannot append to compact {key} array in {path}")
        prefix = source[:line_start]
        if body.strip() and not body.rstrip().endswith(","):
            last_item_end = opening + 1 + len(body.rstrip())
            prefix = source[:last_item_end] + "," + source[last_item_end:line_start]
        insertion = closing_indent + "  " + encoded + "," + newline
        return prefix + insertion + source[line_start:]
    comma = "" if not body.strip() or body.rstrip().endswith(",") else ","
    return source[:closing] + comma + encoded + "," + source[closing:]


def _remove_yy_array_entry_source(source: str, field: str, value: str) -> str:
    """Remove one flat metadata object while preserving surrounding project formatting."""
    marker = f'"{field}"\\s*:\\s*{re.escape(json.dumps(value))}'
    matches = list(re.finditer(marker, source))
    if len(matches) != 1:
        raise ValueError(f"Expected one {field} entry for {value}")
    start = source.rfind("{", 0, matches[0].start())
    end = source.find("}", matches[0].end()) + 1
    if start < 0 or end == 0:
        raise ValueError(f"Malformed {field} entry for {value}")
    line_start = source.rfind("\n", 0, start) + 1
    if not source[line_start:start].strip():
        start = line_start
    trailing = re.match(r"[ \t]*,", source[end:])
    if trailing:
        end += trailing.end()
    else:
        prefix = source[:start].rstrip()
        if prefix.endswith(","):
            comma = source.rfind(",", 0, start)
            source = source[:comma] + source[comma + 1:]
            start -= 1
            end -= 1
    newline = re.match(r"\r?\n", source[end:])
    if newline:
        end += newline.end()
    return source[:start] + source[end:]


def _append_yy_arrays(
    path: Path, edits: list[tuple[str, dict[str, Any], int]],
) -> None:
    """Append one or more arrays with one read and one atomic write."""
    raw = path.read_bytes()
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    source = raw[len(bom):].decode("utf-8")
    for key, item, occurrence in edits:
        source = _append_yy_array_source(source, path, key, item, occurrence)
    _atomic_write(path, bom + source.encode("utf-8"))


def _append_yy_array(path: Path, key: str, item: dict[str, Any], occurrence: int = 0) -> None:
    """Append to a GameMaker array while retaining the file's layout."""
    _append_yy_arrays(path, [(key, item, occurrence)])


def _resource_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("Resource names must contain only letters, digits, and underscores")
    return name


def _event_metadata(event_type: int, event_num: int) -> dict[str, Any]:
    return {
        "$GMEvent": "v1", "%Name": "", "collisionObjectId": None,
        "eventNum": event_num, "eventType": event_type, "isDnD": False,
        "name": "", "resourceType": "GMEvent", "resourceVersion": "2.0",
    }


def _sprite_inputs(image_paths: list[str], fps: float | None) -> tuple[list[Path], int, int]:
    if not image_paths or len(image_paths) > 32:
        raise ValueError("A sprite needs 1 to 32 PNG frames")
    if fps is not None and not 0 < fps <= 60:
        raise ValueError("Sprite playback speed must be between 0 and 60 FPS")
    sources = [Path(item).expanduser().resolve() for item in image_paths]
    dimensions = {png_size(path) for path in sources}
    if len(dimensions) != 1:
        raise ValueError("All sprite frames must have the same dimensions")
    width, height = dimensions.pop()
    return sources, width, height


def _write_sprite_frames(
    directory: Path, sources: list[Path], frame_ids: list[str], layer_id: str,
    target_size: tuple[int, int] | None = None,
    crop_bounds: tuple[int, int, int, int] | None = None,
) -> None:
    for source, frame_id in zip(sources, frame_ids):
        if target_size is None and crop_bounds is None:
            content = source.read_bytes()
        else:
            with Image.open(source) as original:
                output = BytesIO()
                image = original.crop(crop_bounds) if crop_bounds else original
                if target_size is not None:
                    image = image.resize(target_size, Image.Resampling.NEAREST)
                image.save(output, format="PNG")
                content = output.getvalue()
        (directory / f"{frame_id}.png").write_bytes(content)
        layer_path = directory / "layers" / frame_id
        layer_path.mkdir(parents=True)
        (layer_path / f"{layer_id}.png").write_bytes(content)


def _sprite_alpha_bounds(sources: list[Path]) -> tuple[int, int, int, int]:
    """Find one shared opaque-content rectangle for every frame."""
    bounds = None
    for source in sources:
        with Image.open(source) as image:
            frame_bounds = image.convert("RGBA").getchannel("A").getbbox()
        if frame_bounds is None:
            continue
        if bounds is None:
            bounds = frame_bounds
        else:
            bounds = (
                min(bounds[0], frame_bounds[0]),
                min(bounds[1], frame_bounds[1]),
                max(bounds[2], frame_bounds[2]),
                max(bounds[3], frame_bounds[3]),
            )
    if bounds is None:
        raise ValueError("Sprite frames contain no visible pixels")
    return bounds


def _sprite_import_dimensions(
    sources: list[Path], width: int, height: int, trim_transparent: bool,
    target_width: int | None, target_height: int | None,
) -> tuple[int, int, tuple[int, int] | None, tuple[int, int, int, int] | None]:
    crop_bounds = _sprite_alpha_bounds(sources) if trim_transparent else None
    if crop_bounds is not None:
        width = crop_bounds[2] - crop_bounds[0]
        height = crop_bounds[3] - crop_bounds[1]
    target_size = None
    if target_width is not None or target_height is not None:
        if (type(target_width) is not int or type(target_height) is not int
                or not (1 <= target_width <= 4096)
                or not (1 <= target_height <= 4096)):
            raise ValueError("Target dimensions must be integers from 1 to 4096")
        width, height = target_width, target_height
        target_size = (width, height)
    return width, height, target_size, crop_bounds


def _scaled_sprite_geometry(data: dict[str, Any], width: int, height: int) -> dict[str, int | float]:
    old_width, old_height = data["width"], data["height"]
    return {
        "width": width, "height": height,
        "seqWidth": float(width), "seqHeight": float(height),
        "xorigin": min(width - 1, round(data["sequence"]["xorigin"] * width / old_width)),
        "yorigin": min(height - 1, round(data["sequence"]["yorigin"] * height / old_height)),
        "bbox_left": round(data["bbox_left"] * width / old_width),
        "bbox_right": min(width - 1, round((data["bbox_right"] + 1) * width / old_width) - 1),
        "bbox_top": round(data["bbox_top"] * height / old_height),
        "bbox_bottom": min(height - 1, round((data["bbox_bottom"] + 1) * height / old_height) - 1),
    }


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

    def _gml_file(self, relative_path: str) -> Path:
        path = self._inside_project(relative_path)
        if path.suffix.lower() != ".gml" or not path.is_file():
            raise ValueError(f"Expected an existing .gml file: {relative_path}")
        return path

    def _resource_references(self) -> Iterator[dict[str, Any]]:
        resources = read_yy(self.file).get("resources", [])
        if not isinstance(resources, list):
            raise ValueError(f"Invalid resources list in {self.file}")
        for entry in resources:
            if isinstance(entry, dict):
                reference = entry.get("id", entry)
                if isinstance(reference, dict):
                    yield reference

    def _resource_reference(self, name: str) -> dict[str, str] | None:
        found = None
        for reference in self._resource_references():
            if reference.get("name") == name:
                path = reference.get("path")
                if not isinstance(path, str):
                    raise ValueError(f"Resource has no path: {name}")
                self._inside_project(path)
                if found is not None:
                    raise ValueError(f"More than one resource is named {name}")
                found = {"name": name, "path": path}
        return found

    def _new_resource_directory(self, name: str, folder: str) -> Path:
        _resource_name(name)
        if self._resource_reference(name) is not None:
            raise ValueError(f"Resource already exists: {name}")
        directory = self.root / folder / name
        if directory.exists():
            raise ValueError(f"Resource directory already exists: {directory}")
        return directory

    def list_resources(self, resource_type: str | None = None) -> list[dict[str, str]]:
        """List project resources, optionally filtered by resourceType."""
        result = []
        for reference in self._resource_references():
            name, relative_path = reference.get("name"), reference.get("path")
            if not isinstance(name, str) or not isinstance(relative_path, str):
                continue
            path = self._inside_project(relative_path)
            metadata = read_yy(path)
            kind = metadata.get("resourceType", "unknown")
            if resource_type is None or kind == resource_type:
                result.append({"name": name, "type": str(kind), "path": relative_path})
        return sorted(result, key=lambda item: (item["type"], item["name"]))

    def validate_project(self) -> dict[str, Any]:
        """Report missing linked files and inconsistent sprite images."""
        issues: list[dict[str, str]] = []
        references = list(self._resource_references())
        seen: set[str] = set()
        sprites = 0
        for reference in references:
            name, relative = reference.get("name"), reference.get("path")
            if not isinstance(name, str) or not isinstance(relative, str):
                issues.append({"resource": str(name), "path": str(relative),
                               "message": "Invalid resource reference"})
                continue
            if name in seen:
                issues.append({"resource": name, "path": relative,
                               "message": "Duplicate resource name"})
            seen.add(name)
            try:
                path = self._inside_project(relative)
                metadata = read_yy(path)
            except ValueError as exc:
                issues.append({"resource": name, "path": relative,
                               "message": str(exc)})
                continue
            if metadata.get("name") != name:
                issues.append({"resource": name, "path": relative,
                               "message": "Metadata name differs from project reference"})
            kind = metadata.get("resourceType")
            if kind == "GMScript":
                source = path.with_suffix(".gml")
                if not source.is_file():
                    issues.append({"resource": name, "path": str(source.relative_to(self.root)),
                                   "message": "Missing script GML file"})
            if kind == "GMObject":
                for event in metadata.get("eventList", []):
                    for event_type, event_num, filename in OBJECT_EVENTS.values():
                        if (event.get("eventType"), event.get("eventNum")) == (event_type, event_num):
                            source = path.parent / filename
                            if not source.is_file():
                                issues.append({"resource": name,
                                               "path": str(source.relative_to(self.root)),
                                               "message": "Missing object event GML file"})
                            break
            if kind != "GMSprite":
                continue
            sprites += 1
            size = (metadata.get("width"), metadata.get("height"))
            layers = metadata.get("layers", [])
            frames = metadata.get("frames", [])
            if not isinstance(frames, list) or not frames:
                issues.append({"resource": name, "path": relative,
                               "message": "Sprite has no valid frame list"})
                continue
            if not isinstance(layers, list) or not layers:
                issues.append({"resource": name, "path": relative,
                               "message": "Sprite has no valid layer list"})
                continue
            for frame in frames:
                frame_id = frame.get("name") if isinstance(frame, dict) else None
                if not isinstance(frame_id, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", frame_id):
                    issues.append({"resource": name, "path": relative,
                                   "message": "Invalid sprite frame identifier"})
                    continue
                images = [path.parent / f"{frame_id}.png"]
                for layer in layers:
                    layer_id = layer.get("name") if isinstance(layer, dict) else None
                    if isinstance(layer_id, str) and re.fullmatch(r"[0-9a-fA-F-]{36}", layer_id):
                        images.append(path.parent / "layers" / frame_id / f"{layer_id}.png")
                    else:
                        issues.append({"resource": name, "path": relative,
                                       "message": "Invalid sprite layer identifier"})
                for image in images:
                    try:
                        actual = png_size(image)
                    except (OSError, ValueError) as exc:
                        issues.append({"resource": name, "path": str(image.relative_to(self.root)),
                                       "message": str(exc)})
                        continue
                    if actual != size:
                        issues.append({"resource": name, "path": str(image.relative_to(self.root)),
                                       "message": f"PNG size {actual} differs from metadata {size}"})
        return {"resources": len(references), "sprites": sprites, "issues": issues}

    def get_resource(self, name: str) -> dict[str, Any]:
        """Get the .yy metadata for exactly one named resource."""
        resource = self._resource_reference(name)
        if resource is None:
            raise ValueError(f"Resource not found: {name}")
        return {"path": resource["path"], "metadata": read_yy(self._inside_project(resource["path"]))}

    def _project_text_files(self) -> Iterator[Path]:
        for directory, subdirs, filenames in os.walk(self.root):
            subdirs[:] = sorted(name for name in subdirs
                                if name not in {".git", ".venv", "node_modules", "output"})
            for filename in sorted(filenames):
                path = Path(directory) / filename
                if path.suffix.lower() in {".yy", ".yyp", ".gml"}:
                    yield path

    def find_resource_references(self, name: str) -> list[dict[str, Any]]:
        """Find exact identifier text in project metadata and GML."""
        _resource_name(name)
        if self._resource_reference(name) is None:
            raise ValueError(f"Resource not found: {name}")
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])")
        references = []
        for path in self._project_text_files():
            source = path.read_text(encoding="utf-8-sig")
            relative = path.relative_to(self.root).as_posix()
            for line, content in enumerate(source.splitlines(), 1):
                for match in pattern.finditer(content):
                    references.append({"path": relative, "line": line,
                                       "column": match.start() + 1, "text": content})
        return references

    def _plan_resource_renames(
        self, renames: dict[str, str],
    ) -> tuple[list[tuple[Path, Path, Path, Path]], dict[Path, bytes], dict[str, Any]]:
        """Validate a rename and stage the same file edits used by preview and write."""
        if not isinstance(renames, dict) or not renames:
            raise ValueError("Provide at least one old-to-new resource name")
        if len(set(renames.values())) != len(renames):
            raise ValueError("Destination resource names must be unique")

        moves: list[tuple[Path, Path, Path, Path]] = []
        for old, new in renames.items():
            _resource_name(old)
            _resource_name(new)
            if old == new:
                raise ValueError(f"Resource name is unchanged: {old}")
            resource = self._resource_reference(old)
            if resource is None:
                raise ValueError(f"Resource not found: {old}")
            source = self._inside_project(resource["path"])
            kind = read_yy(source).get("resourceType")
            if kind not in ("GMSprite", "GMObject"):
                raise ValueError(f"Renaming {kind} resources is not supported")
            if source.stem != old or source.parent.name != old:
                raise ValueError(f"Unexpected resource layout: {resource['path']}")
            destination = source.parent.parent / new
            if self._resource_reference(new) is not None or destination.exists():
                raise ValueError(f"Resource already exists: {new}")
            moves.append((source.parent, destination, source, destination / f"{new}.yy"))

        names = re.compile(r"(?<![A-Za-z0-9_])(?:"
                           + "|".join(re.escape(name) for name in sorted(renames, key=len, reverse=True))
                           + r")(?![A-Za-z0-9_])")
        changes: dict[Path, bytes] = {}
        edits = []
        references = 0
        for path in self._project_text_files():
            original = path.read_bytes()
            bom = b"\xef\xbb\xbf" if original.startswith(b"\xef\xbb\xbf") else b""
            source = original[len(bom):].decode("utf-8")
            updated, count = names.subn(lambda match: renames[match.group()], source)
            references += count
            target = path
            for old_dir, new_dir, old_metadata, new_metadata in moves:
                if path == old_metadata:
                    target = new_metadata
                    break
                if path.is_relative_to(old_dir):
                    target = new_dir / path.relative_to(old_dir)
                    break
            if count or target != path:
                changes[target] = bom + updated.encode("utf-8")
                before = path.relative_to(self.root).as_posix()
                after = target.relative_to(self.root).as_posix()
                diff = "\n".join(difflib.unified_diff(
                    source.splitlines(), updated.splitlines(),
                    fromfile=before, tofile=after, lineterm="",
                ))
                edits.append({"before": before, "after": after,
                              "replacements": count, "diff": diff})

        result = {"resources": len(moves), "files": len(changes),
                  "references": references,
                  "moves": [{"before": old_dir.relative_to(self.root).as_posix(),
                             "after": new_dir.relative_to(self.root).as_posix()}
                            for old_dir, new_dir, _, _ in moves],
                  "edits": edits}
        return moves, changes, result

    def preview_resource_renames(self, renames: dict[str, str]) -> dict[str, Any]:
        """Show exact text diffs and directory moves without changing the project."""
        _, _, result = self._plan_resource_renames(renames)
        return result

    def rename_resources(self, renames: dict[str, str], dry_run: bool = False) -> dict:
        """Rename sprites and objects using the same plan exposed by preview."""
        moves, changes, result = self._plan_resource_renames(renames)
        if dry_run:
            return {**result, "dry_run": True}
        moved_dirs: list[tuple[Path, Path]] = []
        moved_files: list[tuple[Path, Path]] = []
        try:
            for old_dir, new_dir, _, _ in moves:
                old_dir.rename(new_dir)
                moved_dirs.append((old_dir, new_dir))
            for _, _, old_metadata, new_metadata in moves:
                relocated = new_metadata.parent / old_metadata.name
                relocated.rename(new_metadata)
                moved_files.append((relocated, new_metadata))
            _write_many(changes)
        except Exception:
            for old_file, new_file in reversed(moved_files):
                new_file.rename(old_file)
            for old_dir, new_dir in reversed(moved_dirs):
                new_dir.rename(old_dir)
            raise
        return {**result, "dry_run": False}

    def list_asset_groups(self) -> list[dict[str, str]]:
        """List Asset Browser groups by their exact GameMaker folder paths."""
        return sorted(
            ({"name": folder["name"], "path": folder["folderPath"]}
             for folder in read_yy(self.file).get("Folders", [])),
            key=lambda folder: folder["path"],
        )

    def _asset_group(self, path: str) -> dict[str, Any]:
        if not isinstance(path, str) or not re.fullmatch(
            r"folders/[A-Za-z][A-Za-z0-9_ ]*(?:/[A-Za-z][A-Za-z0-9_ ]*)*\.yy", path
        ):
            raise ValueError(f"Invalid asset group path: {path}")
        for folder in read_yy(self.file).get("Folders", []):
            if folder.get("folderPath") == path:
                return folder
        raise ValueError(f"Asset group not found: {path}")

    def create_asset_group(self, parent: str, name: str) -> dict[str, str]:
        """Create one child group beneath an existing Asset Browser group."""
        self._asset_group(parent)
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_ ]*", name):
            raise ValueError(f"Invalid asset group name: {name}")
        path = parent.removesuffix(".yy") + "/" + name + ".yy"
        if any(group["path"] == path for group in self.list_asset_groups()):
            raise ValueError(f"Asset group already exists: {path}")
        folder = {"$GMFolder": "", "%Name": name, "folderPath": path,
                  "name": name, "resourceType": "GMFolder", "resourceVersion": "2.0"}
        changes: dict[Path, bytes] = {}
        raw = self.file.read_bytes()
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        source = _append_yy_array_source(raw[len(bom):].decode("utf-8"), self.file,
                                         "Folders", folder, 0)
        changes[self.file] = bom + source.encode("utf-8")

        order_file = self.file.with_suffix(".resource_order")
        if order_file.exists():
            order_entries = read_yy(order_file).get("FolderOrderSettings", [])
            siblings = [item["order"] for item in order_entries
                        if item["path"].rsplit("/", 1)[0] == path.rsplit("/", 1)[0]]
            entry = {"name": name, "order": max(siblings, default=0) + 1,
                     "path": path}
            raw = order_file.read_bytes()
            bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
            source = _append_yy_array_source(raw[len(bom):].decode("utf-8"), order_file,
                                             "FolderOrderSettings", entry, 0)
            changes[order_file] = bom + source.encode("utf-8")
        _write_many(changes)
        return {"name": name, "path": path}

    def move_resource_to_group(self, resource_name: str, group_path: str) -> dict[str, str]:
        """Move one resource to an existing group of its resource type."""
        group = self._asset_group(group_path)
        resource = self._resource_reference(resource_name)
        if resource is None:
            raise ValueError(f"Resource not found: {resource_name}")
        path = self._inside_project(resource["path"])
        metadata = read_yy(path)
        current = metadata.get("parent", {}).get("path", "")
        parts = current.split("/")
        if len(parts) < 2 or not parts[1]:
            raise ValueError(f"Resource has no valid Asset Browser parent: {resource_name}")
        root = "folders/" + parts[1]
        if not root.endswith(".yy"):
            root += ".yy"
        if group_path != root and not group_path.startswith(root.removesuffix(".yy") + "/"):
            raise ValueError(f"Group does not belong to resource type: {group_path}")
        metadata["parent"] = {"name": group["name"], "path": group_path}
        if current != group_path:
            _write_yy(path, metadata)
        return {"resource": resource_name, "group": group_path}

    def delete_empty_asset_group(self, path: str) -> dict[str, str]:
        """Remove a group only when it has no child groups or resources."""
        self._asset_group(path)
        if path.count("/") < 2:
            raise ValueError("Cannot delete a top-level asset group")
        if any(group["path"].startswith(path.removesuffix(".yy") + "/")
               for group in self.list_asset_groups()):
            raise ValueError(f"Asset group has child groups: {path}")
        for resource in self._resource_references():
            metadata = read_yy(self._inside_project(resource["path"]))
            if metadata.get("parent", {}).get("path") == path:
                raise ValueError(f"Asset group contains resources: {path}")
        raw = self.file.read_bytes()
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        source = _remove_yy_array_entry_source(raw[len(bom):].decode("utf-8"),
                                               "folderPath", path)
        changes = {self.file: bom + source.encode("utf-8")}
        order_file = self.file.with_suffix(".resource_order")
        if order_file.exists():
            order = read_yy(order_file)
            if any(item.get("path") == path for item in order.get("FolderOrderSettings", [])):
                raw = order_file.read_bytes()
                bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
                source = _remove_yy_array_entry_source(raw[len(bom):].decode("utf-8"),
                                                       "path", path)
                changes[order_file] = bom + source.encode("utf-8")
        _write_many(changes)
        return {"path": path}

    def inspect_sprite(self, name: str) -> dict[str, Any]:
        """Compare sprite metadata with PNG dimensions and visible pixel bounds."""
        resource, data = self._typed_resource_data(name, "GMSprite")
        directory = self._inside_project(resource["path"]).parent
        frames = []
        for frame in data["frames"]:
            frame_id = frame["name"]
            if not re.fullmatch(r"[0-9a-fA-F-]{36}", frame_id):
                raise ValueError("Sprite contains an invalid frame identifier")
            with Image.open(directory / f"{frame_id}.png") as image:
                bounds = image.convert("RGBA").getchannel("A").getbbox()
                frames.append({
                    "frame": frame_id,
                    "pixel_size": list(image.size),
                    "visible_bounds": list(bounds) if bounds else None,
                })
        return {
            "name": name, "metadata_size": [data["width"], data["height"]],
            "origin": [data["sequence"]["xorigin"], data["sequence"]["yorigin"]],
            "frames": frames,
        }

    def set_sprite_origin(self, name: str, x: int, y: int) -> dict[str, int | str]:
        """Set a sprite's custom origin in native pixel coordinates."""
        sprite, data = self._typed_resource_data(name, "GMSprite")
        if (type(x) is not int or type(y) is not int
                or not 0 <= x < data["width"] or not 0 <= y < data["height"]):
            raise ValueError("Sprite origin must be within its pixel bounds")
        data["origin"] = 9  # GameMaker's custom origin mode.
        data["sequence"]["xorigin"] = x
        data["sequence"]["yorigin"] = y
        _write_yy(self._inside_project(sprite["path"]), data)
        return {"name": name, "x": x, "y": y}

    def read_gml(self, relative_path: str) -> str:
        """Read a GML file within the project."""
        return self._gml_file(relative_path).read_text(encoding="utf-8-sig")

    def read_gml_batch(self, relative_paths: list[str]) -> dict[str, str]:
        """Read related GML files with one project lookup."""
        return {path: self.read_gml(path) for path in relative_paths}

    def replace_gml(self, relative_path: str, old: str, new: str) -> dict[str, str]:
        """Replace one exact GML snippet, preserving its surrounding formatting."""
        self.replace_gml_batch([{
            "relative_path": relative_path, "old": old, "new": new,
        }])
        return {"path": relative_path}

    def replace_gml_batch(
        self, edits: list[dict[str, str]], dry_run: bool = False
    ) -> dict[str, Any]:
        """Validate every exact replacement before writing any GML file."""
        if not edits:
            raise ValueError("At least one GML replacement is required")
        staged: dict[Path, tuple[bytes, str]] = {}
        for edit in edits:
            relative_path = edit["relative_path"]
            old, new = edit["old"], edit["new"]
            path = self._gml_file(relative_path)
            if not old:
                raise ValueError("Old GML snippet must not be empty")
            if path not in staged:
                raw = path.read_bytes()
                bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
                staged[path] = (bom, raw.decode("utf-8-sig"))
            bom, source = staged[path]
            count = source.count(old)
            if count != 1:
                raise ValueError(
                    f"Expected one matching GML snippet in {relative_path}; found {count}"
                )
            staged[path] = (bom, source.replace(old, new, 1))
        if not dry_run:
            _write_many({path: bom + source.encode("utf-8")
                         for path, (bom, source) in staged.items()})
        return {"files": len(staged), "replacements": len(edits)}

    def create_script(self, name: str) -> dict[str, str]:
        """Create an empty script resource and its GML file."""
        directory = self._new_resource_directory(name, "scripts")
        metadata = {
            "$GMScript": "v1", "%Name": name, "isCompatibility": False,
            "isDnD": False, "name": name,
            "parent": {"name": "Scripts", "path": "folders/Scripts.yy"},
            "resourceType": "GMScript", "resourceVersion": "2.0",
        }
        relative_path = f"scripts/{name}/{name}.yy"
        with _creating_directory(directory):
            _write_yy(directory / f"{name}.yy", metadata)
            _write_gml(directory / f"{name}.gml", "")
            _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path}

    def set_script_code(self, name: str, code: str) -> dict[str, str]:
        """Replace the GML source of an existing script resource."""
        script = self._typed_resource(name, "GMScript")
        source = self._inside_project(script["path"]).with_suffix(".gml")
        if not source.is_file():
            raise ValueError(f"Script GML file not found: {name}")
        _write_gml(source, code)
        return {"name": name, "path": str(source.relative_to(self.root)).replace("\\", "/")}

    def create_object(self, name: str) -> dict[str, str]:
        """Create an empty object; sprite and events are assigned separately."""
        path = self._new_resource_directory(name, "objects")
        metadata = {
            "$GMObject": "", "%Name": name, "eventList": [], "managed": True,
            "name": name, "overriddenProperties": [],
            "parent": {"name": "Objects", "path": "folders/Objects.yy"},
            "parentObjectId": None, "persistent": False,
            "physicsAngularDamping": 0.1, "physicsDensity": 0.5,
            "physicsFriction": 0.2, "physicsGroup": 1,
            "physicsKinematic": False, "physicsLinearDamping": 0.1,
            "physicsObject": False, "physicsRestitution": 0.1,
            "physicsSensor": False, "physicsShape": 1,
            "physicsShapePoints": [], "physicsStartAwake": True,
            "properties": [], "resourceType": "GMObject", "resourceVersion": "2.0",
            "solid": False,
            "spriteId": None,
            "spriteMaskId": None, "visible": True,
        }
        relative_path = f"objects/{name}/{name}.yy"
        with _creating_directory(path):
            _write_yy(path / f"{name}.yy", metadata)
            _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path}

    def create_sprite(
        self, name: str, image_paths: list[str], fps: float = 8.0,
        target_width: int | None = None, target_height: int | None = None,
        trim_transparent: bool = False,
    ) -> dict[str, Any]:
        """Import same-size PNG frames as a centered sprite."""
        directory = self._new_resource_directory(name, "sprites")
        sources, width, height = _sprite_inputs(image_paths, fps)
        width, height, target_size, crop_bounds = _sprite_import_dimensions(
            sources, width, height, trim_transparent, target_width, target_height
        )
        frame_ids = [str(uuid.uuid4()) for _ in sources]
        metadata = sprite_metadata(name, width, height, frame_ids, fps)
        layer_id = metadata["layers"][0]["name"]
        relative_path = f"sprites/{name}/{name}.yy"
        with _creating_directory(directory):
            _write_sprite_frames(
                directory, sources, frame_ids, layer_id, target_size, crop_bounds
            )
            _write_yy(directory / f"{name}.yy", metadata)
            _append_yy_array(self.file, "resources", {"id": {"name": name, "path": relative_path}})
        return {"name": name, "path": relative_path, "width": width,
                "height": height, "frames": len(frame_ids), "origin": "center"}

    def create_sprite_from_sheet(
        self, name: str, image_path: str, columns: int, rows: int,
        fps: float = 8.0, target_width: int | None = None,
        target_height: int | None = None,
        trim_transparent: bool = False,
    ) -> dict[str, Any]:
        """Import grid cells from a PNG sheet as frames, in row-major order."""
        if (type(columns) is not int or type(rows) is not int
                or columns < 1 or rows < 1 or columns * rows > 32):
            raise ValueError("A sprite sheet needs 1 to 32 grid cells")
        source = Path(image_path).expanduser().resolve()
        width, height = png_size(source)
        cell_width, cell_height = width // columns, height // rows
        if cell_width < 1 or cell_height < 1:
            raise ValueError("Sprite sheet cells must have positive dimensions")
        with tempfile.TemporaryDirectory() as temporary, Image.open(source) as sheet:
            frames = []
            for row in range(rows):
                for column in range(columns):
                    left = round((column + 0.5) * width / columns - cell_width / 2)
                    top = round((row + 0.5) * height / rows - cell_height / 2)
                    frame_path = Path(temporary) / f"frame_{row}_{column}.png"
                    sheet.crop((left, top, left + cell_width, top + cell_height)).save(frame_path)
                    frames.append(str(frame_path))
            return self.create_sprite(
                name, frames, fps, target_width, target_height, trim_transparent
            )

    def create_sprite_from_region(
        self, name: str, image_path: str, left: int, top: int,
        width: int, height: int, target_width: int | None = None,
        target_height: int | None = None, trim_transparent: bool = False,
    ) -> dict[str, Any]:
        """Import one rectangular PNG region as a sprite."""
        if any(type(value) is not int for value in (left, top, width, height)):
            raise ValueError("Sprite region coordinates must be integers")
        source = Path(image_path).expanduser().resolve()
        source_width, source_height = png_size(source)
        if (left < 0 or top < 0 or width < 1 or height < 1
                or left + width > source_width or top + height > source_height):
            raise ValueError("Sprite region must fit within the source PNG")
        with tempfile.TemporaryDirectory() as temporary, Image.open(source) as image:
            frame = Path(temporary) / "region.png"
            image.crop((left, top, left + width, top + height)).save(frame)
            return self.create_sprite(
                name, [str(frame)], target_width=target_width,
                target_height=target_height, trim_transparent=trim_transparent,
            )

    def create_sprites_from_regions(
        self, image_path: str, regions: list[dict[str, Any]],
        target_width: int | None = None, target_height: int | None = None,
        trim_transparent: bool = False,
    ) -> dict[str, Any]:
        """Import named atlas regions as independent sprites in one operation."""
        if not regions:
            raise ValueError("At least one sprite region is required")
        source = Path(image_path).expanduser().resolve()
        source_width, source_height = png_size(source)
        _sprite_import_dimensions(
            [], source_width, source_height, False, target_width, target_height
        )
        names: set[str] = set()
        for region in regions:
            required = {"name", "left", "top", "width", "height"}
            origin_keys = {"origin_x", "origin_y"}
            if (not isinstance(region, dict) or not required <= set(region)
                    or set(region) - required not in (set(), origin_keys)):
                raise ValueError("Each region needs name, left, top, width, and height; origins must be paired")
            name = region["name"]
            if not isinstance(name, str) or name in names:
                raise ValueError("Sprite region names must be unique strings")
            self._new_resource_directory(name, "sprites")
            names.add(name)
            left, top = region["left"], region["top"]
            width, height = region["width"], region["height"]
            if any(type(value) is not int for value in (left, top, width, height)):
                raise ValueError("Sprite region coordinates must be integers")
            if (left < 0 or top < 0 or width < 1 or height < 1
                    or left + width > source_width or top + height > source_height):
                raise ValueError("Sprite region must fit within the source PNG")
            if origin_keys <= set(region):
                if trim_transparent and (target_width is None or target_height is None):
                    raise ValueError("Custom origins with trimming need target dimensions")
                final_width = target_width or width
                final_height = target_height or height
                x, y = region["origin_x"], region["origin_y"]
                if (type(x) is not int or type(y) is not int
                        or not 0 <= x < final_width or not 0 <= y < final_height):
                    raise ValueError("Sprite origin must be within its pixel bounds")
        imported = []
        with tempfile.TemporaryDirectory() as temporary, Image.open(source) as image:
            for index, region in enumerate(regions):
                frame = Path(temporary) / f"region_{index}.png"
                left, top = region["left"], region["top"]
                image.crop((left, top, left + region["width"],
                            top + region["height"])).save(frame)
                sprite = self.create_sprite(
                    region["name"], [str(frame)], target_width=target_width,
                    target_height=target_height, trim_transparent=trim_transparent,
                )
                if "origin_x" in region:
                    self.set_sprite_origin(region["name"], region["origin_x"], region["origin_y"])
                    sprite["origin"] = "custom"
                imported.append(sprite)
        return {"sprites": imported}

    def replace_sprite_frames(
        self, name: str, image_paths: list[str],
        trim_transparent: bool = False,
        target_width: int | None = None, target_height: int | None = None,
    ) -> dict[str, Any]:
        """Replace PNG frames while preserving the sprite's other settings."""
        sprite, old = self._typed_resource_data(name, "GMSprite")
        sources, width, height = _sprite_inputs(image_paths, None)
        width, height, target_size, crop_bounds = _sprite_import_dimensions(
            sources, width, height, trim_transparent, target_width, target_height
        )
        path = self._inside_project(sprite["path"])
        old_frames = [frame["name"] for frame in old.get("frames", [])]
        old_layers = [layer["name"] for layer in old.get("layers", [])]
        if len(old_layers) != 1:
            raise ValueError("Frame replacement requires exactly one image layer")
        if any(not re.fullmatch(r"[0-9a-fA-F-]{36}", value)
               for value in old_frames + old_layers):
            raise ValueError("Sprite contains an invalid frame or layer identifier")
        tracks = [track for track in old["sequence"]["tracks"]
                  if track.get("resourceType") == "GMSpriteFramesTrack"]
        if len(tracks) != 1:
            raise ValueError("Frame replacement requires exactly one sprite frames track")
        if old.get("nineSlice") is not None and (width, height) != (old["width"], old["height"]):
            raise ValueError("Resize a nine-slice sprite separately before replacing frames")
        frame_ids = [str(uuid.uuid4()) for _ in sources]
        new_frames = sprite_metadata(name, width, height, frame_ids,
                                     old["sequence"]["playbackSpeed"])
        geometry = _scaled_sprite_geometry(old, width, height)
        old.update({key: geometry[key] for key in (
            "width", "height", "bbox_left", "bbox_right", "bbox_top", "bbox_bottom"
        )})
        sequence = old["sequence"]
        sequence.update({key: geometry[key] for key in (
            "seqWidth", "seqHeight", "xorigin", "yorigin"
        )})
        old["frames"] = new_frames["frames"]
        sequence["length"] = float(len(frame_ids))
        tracks[0]["keyframes"] = new_frames["sequence"]["tracks"][0]["keyframes"]
        layer_id = old_layers[0]

        _write_sprite_frames(
            path.parent, sources, frame_ids, layer_id, target_size, crop_bounds
        )
        _write_yy(path, old)

        for frame_id in old_frames:
            (path.parent / f"{frame_id}.png").unlink(missing_ok=True)
            layer_path = path.parent / "layers" / frame_id
            for old_layer_id in old_layers:
                (layer_path / f"{old_layer_id}.png").unlink(missing_ok=True)
            if layer_path.is_dir() and not any(layer_path.iterdir()):
                layer_path.rmdir()
        return {"name": name, "path": sprite["path"], "width": width,
                "height": height, "frames": len(frame_ids),
                "origin": "custom" if old["origin"] == 9 else "preserved"}

    def set_sprite_playback_speed(self, name: str, fps: float) -> dict[str, Any]:
        """Set sprite animation speed in frames per second."""
        if type(fps) not in (int, float) or not 0 < fps <= 60:
            raise ValueError("Sprite playback speed must be between 0 and 60 FPS")
        sprite, metadata = self._typed_resource_data(name, "GMSprite")
        if metadata["sequence"].get("playbackSpeedType") != 0:
            raise ValueError("Sprite does not use frames-per-second playback")
        metadata["sequence"]["playbackSpeed"] = fps
        _write_yy(self._inside_project(sprite["path"]), metadata)
        return {"name": name, "fps": fps}

    def resize_sprite(self, name: str, width: int, height: int) -> dict[str, Any]:
        """Resize every PNG frame and layer with nearest-neighbor sampling."""
        if (type(width) is not int or type(height) is not int
                or not (1 <= width <= 4096) or not (1 <= height <= 4096)):
            raise ValueError("Sprite dimensions must be integers from 1 to 4096")
        sprite, data = self._typed_resource_data(name, "GMSprite")
        path = self._inside_project(sprite["path"])
        old_width, old_height = data["width"], data["height"]
        frame_ids = [frame["name"] for frame in data["frames"]]
        layer_ids = [layer["name"] for layer in data["layers"]]
        if not frame_ids or not layer_ids or any(
            not re.fullmatch(r"[0-9a-fA-F-]{36}", value)
            for value in frame_ids + layer_ids
        ):
            raise ValueError("Sprite frames or layers have invalid identifiers")

        images: dict[Path, bytes] = {}
        for frame_id in frame_ids:
            sources = [path.parent / f"{frame_id}.png"] + [
                path.parent / "layers" / frame_id / f"{layer_id}.png"
                for layer_id in layer_ids
            ]
            for source in sources:
                with Image.open(source) as image:
                    if image.size != (old_width, old_height):
                        raise ValueError(f"Sprite frame has unexpected size: {source}")
                    output = BytesIO()
                    image.resize((width, height), Image.Resampling.NEAREST).save(
                        output, format="PNG"
                    )
                    images[source] = output.getvalue()

        raw = path.read_bytes()
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        metadata = raw[len(bom):].decode("utf-8")
        numbers = _scaled_sprite_geometry(data, width, height)
        for key, value in numbers.items():
            pattern = rf'("{key}"\s*:\s*)-?\d+(?:\.\d+)?'
            metadata, count = re.subn(pattern, lambda match: match[1] + str(value),
                                      metadata)
            if count != 1:
                raise ValueError(f"Expected one {key} field in sprite metadata")

        _write_many({**images, path: bom + metadata.encode("utf-8")})
        return {"name": name, "width": width, "height": height,
                "frames": len(frame_ids), "layers": len(layer_ids)}

    def set_object_sprite(self, object_name: str, sprite_name: str) -> dict[str, str]:
        """Assign an existing sprite to an existing object."""
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        sprite = self._typed_resource(sprite_name, "GMSprite")
        path = self._inside_project(obj["path"])
        metadata["spriteId"] = {"name": sprite_name, "path": sprite["path"]}
        _write_yy(path, metadata)
        return {"object": object_name, "sprite": sprite_name}

    def create_object_event(self, object_name: str, event_name: str) -> dict[str, str]:
        """Add one empty object event without overwriting existing code."""
        if event_name not in OBJECT_EVENTS:
            raise ValueError("Supported editable events: Create, Step, Draw, Draw GUI")
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        path = self._inside_project(obj["path"])
        event_type, event_num, filename = OBJECT_EVENTS[event_name]
        exists = any(
            event.get("eventType") == event_type and event.get("eventNum") == event_num
            for event in metadata.get("eventList", [])
        )
        source = path.parent / filename
        if exists or source.exists():
            raise ValueError(f"Object event already exists: {object_name} {event_name}")
        metadata.setdefault("eventList", []).append(
            _event_metadata(event_type, event_num)
        )
        _write_many({
            source: b"",
            path: (json.dumps(metadata, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        })
        return {"object": object_name, "event": event_name}

    def set_object_event_code(
        self, object_name: str, event_name: str, code: str,
    ) -> dict[str, str]:
        """Replace code in one existing object event."""
        if event_name not in OBJECT_EVENTS:
            raise ValueError("Supported editable events: Create, Step, Draw, Draw GUI")
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        event_type, event_num, filename = OBJECT_EVENTS[event_name]
        matches = [event for event in metadata.get("eventList", [])
                   if event.get("eventType") == event_type and event.get("eventNum") == event_num]
        source = self._inside_project(obj["path"]).parent / filename
        if len(matches) != 1 or not source.is_file():
            raise ValueError(f"Object event not found or ambiguous: {object_name} {event_name}")
        _write_gml(source, code)
        return {"object": object_name, "event": event_name}

    def remove_object_event(self, object_name: str, event_name: str) -> dict[str, str]:
        """Remove an object's Draw or Draw GUI event."""
        if event_name not in {"Draw", "Draw GUI"}:
            raise ValueError("Only Draw and Draw GUI removal is supported")
        event_type, event_num, filename = OBJECT_EVENTS[event_name]
        obj, metadata = self._typed_resource_data(object_name, "GMObject")
        path = self._inside_project(obj["path"])
        metadata["eventList"] = [event for event in metadata.get("eventList", [])
                                 if not (event.get("eventType") == event_type and
                                         event.get("eventNum") == event_num)]
        _write_yy(path, metadata)
        (path.parent / filename).unlink(missing_ok=True)
        return {"object": object_name, "event": event_name}

    def _typed_resource(self, name: str, kind: str) -> dict[str, str]:
        resource, _ = self._typed_resource_data(name, kind)
        return resource

    def _typed_resource_data(
        self, name: str, kind: str,
    ) -> tuple[dict[str, str], dict[str, Any]]:
        resource = self._resource_reference(name)
        label = kind.removeprefix("GM")
        if resource is None:
            raise ValueError(f"{label} not found: {name}")
        metadata = read_yy(self._inside_project(resource["path"]))
        if metadata.get("resourceType") != kind:
            raise ValueError(f"{label} not found: {name}")
        return resource, metadata

    def _room(self, room_name: str) -> tuple[Path, dict[str, Any]]:
        room, metadata = self._typed_resource_data(room_name, "GMRoom")
        path = self._inside_project(room["path"])
        return path, metadata

    @staticmethod
    def _background_layer(room: dict[str, Any], layer_name: str) -> dict[str, Any]:
        matches = [layer for layer in room.get("layers", [])
                   if layer.get("resourceType") == "GMRBackgroundLayer"
                   and layer.get("name") == layer_name]
        if len(matches) != 1:
            raise ValueError(f"Background layer not found or ambiguous: {layer_name}")
        return matches[0]

    def set_room_background(
        self, room_name: str, layer_name: str, sprite_name: str,
    ) -> dict[str, str]:
        """Assign a sprite to one named background layer without changing its settings."""
        sprite = self._typed_resource(sprite_name, "GMSprite")
        path, room = self._room(room_name)
        layer = self._background_layer(room, layer_name)
        layer["spriteId"] = {"name": sprite_name, "path": sprite["path"]}
        _write_yy(path, room)
        return {"room": room_name, "layer": layer_name, "sprite": sprite_name}

    def set_room_background_properties(
        self, room_name: str, layer_name: str,
        stretch: bool | None = None, colour: int | None = None,
    ) -> dict[str, Any]:
        """Change only the specified display properties of a background layer."""
        if stretch is None and colour is None:
            raise ValueError("Specify stretch or colour")
        if stretch is not None and type(stretch) is not bool:
            raise ValueError("Stretch must be a boolean")
        if colour is not None and (type(colour) is not int or not 0 <= colour <= 0xFFFFFFFF):
            raise ValueError("Colour must be a GameMaker colour integer from 0 to 4294967295")
        path, room = self._room(room_name)
        layer = self._background_layer(room, layer_name)
        if stretch is not None:
            layer["stretch"] = stretch
        if colour is not None:
            layer["colour"] = colour
        _write_yy(path, room)
        return {"room": room_name, "layer": layer_name,
                "stretch": layer.get("stretch"), "colour": layer.get("colour")}

    def create_room_from_layout(self, name: str, template_room_name: str) -> dict[str, str]:
        """Copy room settings and layer structure without instances or background sprites."""
        path = self._new_resource_directory(name, "rooms")
        _, template = self._room(template_room_name)
        if template.get("creationCodeFile"):
            raise ValueError("Template room must have no creation code")
        if template.get("parentRoom") is not None:
            raise ValueError("Inherited rooms cannot be used as templates")
        for layer in template.get("layers", []):
            if layer.get("resourceType") not in {"GMRInstanceLayer", "GMRBackgroundLayer"}:
                raise ValueError("Template room contains an unsupported layer type")
        template["instanceCreationOrder"] = []
        for layer in template["layers"]:
            if layer["resourceType"] == "GMRInstanceLayer":
                layer["instances"] = []
            else:
                layer["spriteId"] = None

        template["name"] = name
        template["%Name"] = name
        relative_path = f"rooms/{name}/{name}.yy"
        with _creating_directory(path):
            _write_yy(path / f"{name}.yy", template)
            _append_yy_arrays(self.file, [
                ("resources", {"id": {"name": name, "path": relative_path}}, 0),
                ("RoomOrderNodes", {"roomId": {"name": name, "path": relative_path}}, 0),
            ])
        return {"name": name, "path": relative_path}

    def set_start_room(self, room_name: str) -> dict[str, str]:
        """Move an existing room to the first position in the project's room order."""
        self._room(room_name)
        project = read_yy(self.file)
        order = project.get("RoomOrderNodes", [])
        selected = None
        remaining = []
        for node in order:
            if node.get("roomId", {}).get("name") == room_name:
                if selected is not None:
                    raise ValueError(f"Room order entry not found or ambiguous: {room_name}")
                selected = node
            else:
                remaining.append(node)
        if selected is None:
            raise ValueError(f"Room order entry not found or ambiguous: {room_name}")
        project["RoomOrderNodes"] = [selected, *remaining]
        _write_yy(self.file, project)
        return {"room": room_name}

    def list_instances(self, room_name: str) -> list[dict[str, Any]]:
        """List instances on all instance layers of a room."""
        _, room = self._room(room_name)
        return [
            {"name": instance["name"], "object": instance["objectId"]["name"],
             "x": instance["x"], "y": instance["y"], "layer": layer["name"]}
            for layer in room.get("layers", [])
            if layer.get("resourceType") == "GMRInstanceLayer"
            for instance in layer.get("instances", [])
        ]

    def place_instance(
        self, room_name: str, object_name: str, layer_name: str,
        x: float, y: float,
    ) -> dict[str, Any]:
        """Place an existing object on an instance layer."""
        obj = self._typed_resource(object_name, "GMObject")
        path, room = self._room(room_name)
        instance_layers = [item for item in room.get("layers", [])
                           if item.get("resourceType") == "GMRInstanceLayer"]
        matches = [(index, item) for index, item in enumerate(instance_layers)
                   if item.get("name") == layer_name]
        if len(matches) != 1:
            raise ValueError(f"Instance layer not found or ambiguous: {layer_name}")
        layer_index, layer = matches[0]
        name = f"inst_{uuid.uuid4().hex.upper()}"
        instance = {
            "$GMRInstance": "v2", "%Name": name, "colour": 4294967295,
            "frozen": False, "hasCreationCode": False, "ignore": False,
            "imageIndex": 0, "imageSpeed": 1.0, "inheritCode": False,
            "inheritedItemId": None, "inheritItemSettings": False,
            "isDnd": False, "name": name,
            "objectId": {"name": object_name, "path": obj["path"]},
            "properties": [], "resourceType": "GMRInstance",
            "resourceVersion": "2.0", "rotation": 0.0,
            "scaleX": 1.0, "scaleY": 1.0, "x": x, "y": y,
        }
        _append_yy_arrays(path, [
            ("instances", instance, layer_index),
            ("instanceCreationOrder", {
                "name": name, "path": str(path.relative_to(self.root)).replace("\\", "/")
            }, 0),
        ])
        return {"name": name, "object": object_name, "room": room_name, "layer": layer_name, "x": x, "y": y}

    def move_instance(self, room_name: str, instance_name: str, x: float, y: float) -> dict[str, Any]:
        """Move a room instance to new coordinates."""
        path, room = self._room(room_name)
        for layer in room.get("layers", []):
            for instance in layer.get("instances", []):
                if instance.get("name") == instance_name:
                    instance["x"], instance["y"] = x, y
                    _write_yy(path, room)
                    return {"name": instance_name, "room": room_name, "x": x, "y": y}
        raise ValueError(f"Instance not found in {room_name}: {instance_name}")
